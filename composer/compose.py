"""Compose an EDL into a renderable Hyperframes project.

Pipeline: schema-validate the EDL, clamp each effect's params against its block
schema, run the safety rules, then write ``index.html`` (source video + one
timed element per block + the mixed audio) plus a vendored GSAP.

The output depends only on (EDL, source video, transcript) - no timestamps, no
random names, no absolute paths - so composing twice gives byte-identical HTML
and rendering twice gives identical decoded frames.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import engine_config
from blocks import registry as blocks
from composer import media, safety
from composer.assets import AssetLibrary, copy_source_video
from schemas.models import SCHEMA_VERSION
from schemas.validate import validate_document

REPO_ROOT = engine_config.REPO_ROOT
GSAP_LOCAL = (
    REPO_ROOT / "hyperframes" / "node_modules" / "gsap" / "dist" / "gsap.min.js",
    REPO_ROOT / "blocks" / "_sandbox" / "node_modules" / "gsap" / "dist" / "gsap.min.js",
)
GSAP_CDN = "https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"
CANVAS_W, CANVAS_H = 1080, 1920
CLIP_NAME = "source.mp4"


@dataclass
class ComposeResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    project_dir: str = ""
    html_path: str = ""
    edl: dict[str, Any] = field(default_factory=dict)
    blocks: list[dict[str, Any]] = field(default_factory=list)
    source_path: str = ""
    duration_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "errors": self.errors,
            "warnings": self.warnings,
            "project_dir": self.project_dir,
            "html_path": self.html_path,
            "blocks": self.blocks,
            "duration_s": self.duration_s,
        }


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return json.loads(json.dumps(value, default=str))
    if hasattr(value, "model_dump"):
        return json.loads(json.dumps(value.model_dump(mode="json"), default=str))
    raise TypeError(f"expected an EDL mapping or model, got {type(value).__name__}")


def edl_hash(edl: Mapping[str, Any]) -> str:
    payload = json.dumps(edl, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def _vendor_gsap(project_dir: Path) -> str:
    rel = Path("assets") / "vendor" / "gsap.min.js"
    dst = project_dir / rel
    for candidate in GSAP_LOCAL:
        if candidate.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists() or dst.stat().st_size != candidate.stat().st_size:
                shutil.copy2(candidate, dst)
            return rel.as_posix()
    return GSAP_CDN


def _project_dir_for(edl: Mapping[str, Any], out_dir: Path | None) -> Path:
    if out_dir is not None:
        return Path(out_dir)
    settings = engine_config.settings()
    clip = str(edl.get("clip_id") or "clip")
    return settings.renders_dir / clip / f"proj_{edl_hash(edl)}"


def _base_project_files(project_dir: Path, clip_id: str) -> None:
    project_dir.mkdir(parents=True, exist_ok=True)
    hyperframes_json = {
        "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
        "registry": "https://raw.githubusercontent.com/heygen-com/hyperframes/main/registry",
        "paths": {"blocks": "compositions", "components": "compositions/components", "assets": "assets"},
        "media": {"autoProxy": False},
    }
    (project_dir / "hyperframes.json").write_text(
        json.dumps(hyperframes_json, indent=2) + "\n", encoding="utf-8"
    )
    package = {
        "name": "relativ-edit",
        "private": True,
        "type": "module",
        "scripts": {"render": "npx --yes hyperframes@0.9.104 render"},
    }
    (project_dir / "package.json").write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")
    (project_dir / "meta.json").write_text(
        json.dumps({"id": f"relativ-{clip_id}"}, indent=2) + "\n", encoding="utf-8"
    )


_CAP_MIN_GROUP_DUR = 0.14
_CAP_GROUP_GAP = 0.01
_CAP_MERGE_MAX_WORDS = 4
_CAP_MERGE_MAX_CHARS = 28
_TAG_RE = re.compile(r"<[^>]+>")


def _sanitize_word_timings(words: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Return sorted, strictly non-overlapping word timings."""
    cleaned: list[dict[str, Any]] = []
    for raw in sorted(words, key=lambda w: (float(w.get("start", 0.0)), float(w.get("end", 0.0)))):
        text = str(raw.get("w") or raw.get("word") or raw.get("text") or "").strip()
        if not text:
            continue
        start = round(max(0.0, float(raw.get("start", 0.0))), 3)
        end = round(float(raw.get("end", start + 0.2)), 3)
        if end <= start:
            end = round(start + 0.05, 3)
        if cleaned:
            prev = cleaned[-1]
            if start < prev["end"]:
                if start > prev["start"] + 0.02:
                    prev["end"] = start
                else:
                    start = prev["end"]
                    end = round(max(start + 0.04, end), 3)
        cleaned.append({"w": text, "start": start, "end": end})
    return [w for w in cleaned if w["end"] > w["start"]]


def _span_plain_text(span_html: str) -> str:
    return html.unescape(_TAG_RE.sub("", span_html)).strip()


def _deoverlap_caption_block(
    result: blocks.BlockResult,
    *,
    effect_end: float,
    min_start: float = 0.0,
) -> blocks.BlockResult:
    """Guarantee consecutive caption groups in hyperframes_edl never overlap."""
    raw_groups = list((result.meta or {}).get("groups") or [])
    if not raw_groups:
        return result

    groups: list[dict[str, Any]] = [json.loads(json.dumps(g)) for g in raw_groups]
    raw_html = result.html or ""
    style_prefix = ""
    body_html = raw_html
    first_div = raw_html.find("<div")
    if first_div > 0:
        style_prefix = raw_html[:first_div].rstrip()
        body_html = raw_html[first_div:]

    # Parse per-group outer blocks rendered by blocks.registry._render_captions.
    group_divs: dict[str, str] = {}
    group_spans: dict[str, list[str]] = {}
    for g in groups:
        gid = str(g.get("id") or "")
        if not gid:
            continue
        pat = re.compile(
            rf'(<div\s+id="{re.escape(gid)}"(?=\s|>)[^>]*>.*?</div>\s*</div>)',
            re.DOTALL,
        )
        m = pat.search(body_html)
        if m:
            div_html = m.group(1)
            group_divs[gid] = div_html
            group_spans[gid] = re.findall(r"<span\b[^>]*>.*?</span>", div_html, re.DOTALL)

    can_merge_html = len(group_divs) == len(groups) and all(
        group_spans.get(str(g.get("id"))) for g in groups
    )

    # Step 1: Coalesce ultra-short consecutive chunks that would collide under
    # the 0.14s minimum display window so rapid words remain readable without ghosting.
    if can_merge_html and len(groups) > 1:
        merged: list[dict[str, Any]] = [groups[0]]
        for nxt in groups[1:]:
            cur = merged[-1]
            cur_id = str(cur["id"])
            nxt_id = str(nxt["id"])
            cur_words = list(cur.get("words") or [])
            nxt_words = list(nxt.get("words") or [])
            cur_text = " ".join(_span_plain_text(s) for s in group_spans[cur_id])
            nxt_text = " ".join(_span_plain_text(s) for s in group_spans[nxt_id])
            combined_text = f"{cur_text} {nxt_text}".strip()
            tight_gap = (float(nxt["start"]) - float(cur["start"])) < (
                _CAP_MIN_GROUP_DUR + _CAP_GROUP_GAP
            )
            if (
                tight_gap
                and len(cur_words) + len(nxt_words) <= _CAP_MERGE_MAX_WORDS
                and len(combined_text) <= _CAP_MERGE_MAX_CHARS
            ):
                offset = len(cur_words)
                cur_words.extend(nxt_words)
                cur["words"] = cur_words
                cur_emph = list(cur.get("emphasis") or [])
                for idx in nxt.get("emphasis") or []:
                    shifted = int(idx) + offset
                    if shifted not in cur_emph:
                        cur_emph.append(shifted)
                cur["emphasis"] = cur_emph
                nxt_end = float(nxt["start"]) + float(nxt["duration"])
                cur_end = max(float(cur["start"]) + float(cur["duration"]), nxt_end)
                cur["duration"] = round(max(_CAP_MIN_GROUP_DUR, cur_end - float(cur["start"])), 3)
                group_spans[cur_id].extend(group_spans[nxt_id])
                # Inject merged spans into cur's inner container.
                cur_div = group_divs[cur_id]
                inner_close = cur_div.rfind("</div>")
                if inner_close > 0:
                    prev_close = cur_div.rfind("</div>", 0, inner_close)
                    if prev_close > 0:
                        group_divs[cur_id] = (
                            cur_div[:prev_close]
                            + "".join(group_spans[nxt_id])
                            + cur_div[prev_close:]
                        )
                group_divs.pop(nxt_id, None)
            else:
                merged.append(nxt)
        groups = merged

    # Step 2: Strict non-overlapping schedule: prev_end + _CAP_GROUP_GAP <= next_start
    # and duration >= _CAP_MIN_GROUP_DUR (exceeding presets.js's 0.12s floor).
    for idx, group in enumerate(groups):
        g_start = round(max(min_start, float(group.get("start", 0.0))), 3)
        g_dur = round(max(_CAP_MIN_GROUP_DUR, float(group.get("duration", _CAP_MIN_GROUP_DUR))), 3)
        g_end = round(g_start + g_dur, 3)

        if idx > 0:
            prev = groups[idx - 1]
            prev_start = float(prev["start"])
            prev_end = round(prev_start + float(prev["duration"]), 3)
            if g_start < prev_end + _CAP_GROUP_GAP:
                max_prev_end = round(g_start - _CAP_GROUP_GAP, 3)
                if max_prev_end - prev_start >= _CAP_MIN_GROUP_DUR:
                    prev["duration"] = round(max_prev_end - prev_start, 3)
                else:
                    prev_dur = round(
                        max(_CAP_MIN_GROUP_DUR, min(float(prev["duration"]), max_prev_end - prev_start)),
                        3,
                    )
                    prev["duration"] = prev_dur
                    g_start = round(prev_start + prev_dur + _CAP_GROUP_GAP, 3)
                    g_end = round(max(g_start + _CAP_MIN_GROUP_DUR, g_end), 3)

        group["start"] = g_start
        group["duration"] = round(max(_CAP_MIN_GROUP_DUR, g_end - g_start), 3)

    # Trim final group against effect_end without shrinking below _CAP_MIN_GROUP_DUR.
    if groups and effect_end > 0:
        last = groups[-1]
        max_last_dur = round(effect_end - float(last["start"]), 3)
        if max_last_dur >= _CAP_MIN_GROUP_DUR:
            last["duration"] = round(min(float(last["duration"]), max_last_dur), 3)

    # Clamp word timings inside each group's final [start, start + duration] window.
    for group in groups:
        g_start = float(group["start"])
        g_end = round(g_start + float(group["duration"]), 3)
        prev_w_end = g_start
        for word in group.get("words") or []:
            w_start = round(max(g_start, prev_w_end, min(g_end - 0.02, float(word.get("start", g_start)))), 3)
            w_end = round(max(w_start + 0.02, min(g_end, float(word.get("end", w_start + 0.02)))), 3)
            word["start"] = w_start
            word["end"] = w_end
            prev_w_end = w_end

    # Rewrite HTML data-start / data-duration for kept groups.
    if can_merge_html:
        rebuilt_divs: list[str] = []
        for group in groups:
            gid = str(group["id"])
            div_html = group_divs.get(gid, "")
            if not div_html:
                continue
            start_str = f"{round(float(group['start']), 3):g}"
            dur_str = f"{round(float(group['duration']), 3):g}"
            div_html = re.sub(r'data-start="[^"]*"', f'data-start="{start_str}"', div_html, count=1)
            div_html = re.sub(r'data-duration="[^"]*"', f'data-duration="{dur_str}"', div_html, count=1)
            rebuilt_divs.append(div_html)
        new_html = (style_prefix + "\n" if style_prefix else "") + "\n".join(rebuilt_divs)
    else:
        new_html = body_html
        for group in groups:
            gid = str(group["id"])
            start_str = f"{round(float(group['start']), 3):g}"
            dur_str = f"{round(float(group['duration']), 3):g}"
            pat = re.compile(
                rf'(<div\s+id="{re.escape(gid)}"(?=\s|>)[^>]*?\bdata-start=")[^"]*("[^>]*?\bdata-duration=")[^"]*(")',
                re.DOTALL,
            )
            new_html = pat.sub(rf"\g<1>{start_str}\g<2>{dur_str}\g<3>", new_html, count=1)
        if style_prefix:
            new_html = style_prefix + "\n" + new_html

    new_meta = {**dict(result.meta or {}), "groups": groups}
    if groups:
        new_meta["start"] = float(groups[0]["start"])
        new_meta["duration"] = round(
            float(groups[-1]["start"]) + float(groups[-1]["duration"]) - float(groups[0]["start"]),
            3,
        )
    return blocks.BlockResult(html=new_html, meta=new_meta, warnings=list(result.warnings))


def compose(
    edl: Mapping[str, Any] | Any,
    video_path: str | Path,
    transcript: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None = None,
    *,
    out_dir: str | Path | None = None,
    duration_s: float | None = None,
    fps: int | None = None,
    asset_library: AssetLibrary | None = None,
) -> ComposeResult:
    """Build a Hyperframes project for ``edl``. Never raises for bad input."""
    raw = _as_dict(edl)
    errors: list[str] = []
    warnings: list[str] = []

    errors.extend(validate_document(raw, "EDL"))
    if errors:
        return ComposeResult(ok=False, errors=errors, warnings=warnings, edl=raw)

    src = Path(video_path).expanduser()
    if not src.exists():
        return ComposeResult(
            ok=False,
            errors=[f"source video not found: {src}"],
            warnings=warnings,
            edl=raw,
        )

    try:
        probed = duration_s or media.duration_s(src)
    except media.MediaError as exc:
        return ComposeResult(ok=False, errors=[str(exc)], warnings=warnings, edl=raw)
    if probed <= 0:
        return ComposeResult(
            ok=False, errors=[f"could not read a duration from {src}"], warnings=warnings, edl=raw
        )

    words = _transcript_words(transcript)
    library = asset_library or AssetLibrary.load()
    settings = engine_config.settings()
    project_dir = _project_dir_for(raw, Path(out_dir) if out_dir else None)

    # Install assets only after validation succeeds, so a bad EDL leaves no mess.
    # An unknown asset id is downgraded to a warning with a deterministic
    # same-kind substitute: the editor inventing "sfx_boom" must not kill the
    # whole render when a perfectly good boom exists under another id.
    def resolve_asset(asset_id: str, kind: str) -> str | None:
        try:
            return library.install(asset_id, kind, project_dir)
        except (KeyError, FileNotFoundError):
            sub = library.fallback(kind, str(asset_id))
            if sub is None:
                errors.append(
                    f"asset: no '{kind}' asset in the manifest (requested '{asset_id}')"
                )
                return None
            try:
                rel = library.install(sub.id, kind, project_dir)
            except (KeyError, FileNotFoundError) as exc:
                errors.append(f"asset: {exc}")
                return None
            warnings.append(
                f"asset: '{asset_id}' is not in the manifest; substituted '{sub.id}'"
            )
            return rel

    clamped_effects: list[dict[str, Any]] = []
    rendered: list[blocks.BlockResult] = []
    block_calls: list[dict[str, Any]] = []
    ctx = blocks.RenderContext(
        source=f"assets/{CLIP_NAME}",
        duration_s=probed,
        words=words,
        resolve_asset=resolve_asset,
        canvas_w=CANVAS_W,
        canvas_h=CANVAS_H,
    )

    prev_caption_end = 0.0
    for index, effect in enumerate(raw.get("effects") or []):
        eff_id = effect.get("id", f"effect_{index}")
        try:
            block = blocks.canonical_type(str(effect.get("type", "")))
        except KeyError as exc:
            errors.append(f"{eff_id}: {exc}")
            continue
        params, clamp_warnings, param_errors = blocks.clamp_params(block, effect.get("params") or {})
        warnings.extend(f"{eff_id}: {w}" for w in clamp_warnings)
        errors.extend(f"{eff_id}: {e}" for e in param_errors)
        clamped = {
            **{k: v for k, v in effect.items() if k != "params"},
            "params": params,
        }
        clamped_effects.append(clamped)
        if param_errors:
            continue
        try:
            result = blocks.render_block(clamped, ctx)
        except (KeyError, ValueError) as exc:
            errors.append(f"{eff_id}: {exc}")
            continue
        if block == "caption_style":
            min_cap_start = round(prev_caption_end + _CAP_GROUP_GAP, 3) if prev_caption_end > 0 else 0.0
            result = _deoverlap_caption_block(
                result,
                effect_end=float(effect.get("end", probed)),
                min_start=min_cap_start,
            )
            groups = (result.meta or {}).get("groups") or []
            if groups:
                last_g = groups[-1]
                prev_caption_end = float(last_g["start"]) + float(last_g["duration"])
        rendered.append(result)
        block_calls.append(
            {
                "block": block,
                "id": str(eff_id),
                "type": str(effect.get("type")),
                "start": float(effect.get("start", 0.0)),
                "end": float(effect.get("end", 0.0)),
                "params": params,
                "meta": result.meta,
            }
        )
        warnings.extend(result.warnings)

    if errors:
        return ComposeResult(ok=False, errors=errors, warnings=warnings, edl=raw, duration_s=probed)

    clamped_edl = {**raw, "effects": clamped_effects, "schema_version": raw.get("schema_version", SCHEMA_VERSION)}
    safety_errors = safety.check_edl(clamped_edl, duration_s=probed, transcript=transcript)
    if safety_errors:
        return ComposeResult(
            ok=False, errors=safety_errors, warnings=warnings, edl=clamped_edl, duration_s=probed
        )

    # --- write the project -------------------------------------------------
    _base_project_files(project_dir, str(raw.get("clip_id", "clip")))
    copy_source_video(src, project_dir, name=CLIP_NAME)
    gsap_src = _vendor_gsap(project_dir)

    try:
        has_audio = media.has_audio(src)
    except media.MediaError:
        has_audio = False

    markup = "\n".join(r.html for r in rendered if r.html.strip())
    anim_blocks = sorted({c["block"] for c in block_calls})
    anim_js = "\n".join(blocks.load_anim(b) for b in anim_blocks)
    calls = []
    for call in sorted(block_calls, key=lambda c: (c["start"], c["id"])):
        params_js = json.dumps(call["params"], sort_keys=True, separators=(",", ":"))
        meta_js = json.dumps(call["meta"], sort_keys=True, separators=(",", ":"))
        calls.append(
            f'HF_BLOCKS[{json.dumps(call["block"])}](tl, {json.dumps(call["id"])}, '
            f"{params_js}, {meta_js});"
        )

    motion_blur = max(
        (
            float(c["params"].get("motion_blur", 0) or 0)
            for c in block_calls
            if c["block"] == "shake"
        ),
        default=0.0,
    )
    index_html = _render_index(
        clip_id=str(raw.get("clip_id", "clip")),
        duration=probed,
        gsap_src=gsap_src,
        markup=markup,
        anim_js=anim_js,
        calls="\n".join(calls),
        has_audio=has_audio,
        fps=fps or engine_config.settings().fps,
        motion_blur=motion_blur,
    )
    html_path = project_dir / "index.html"
    html_path.write_text(index_html, encoding="utf-8")

    (project_dir / "render.config.json").write_text(
        json.dumps(
            {
                "clip_id": raw.get("clip_id"),
                "edl_sha1": edl_hash(raw),
                "schema_version": clamped_edl.get("schema_version"),
                "duration_s": round(probed, 3),
                "warnings": warnings,
                "blocks": [
                    {k: c[k] for k in ("id", "type", "block", "start", "end")} for c in block_calls
                ],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    return ComposeResult(
        ok=True,
        errors=[],
        warnings=warnings,
        project_dir=str(project_dir),
        html_path=str(html_path),
        edl=clamped_edl,
        blocks=[
            {k: c[k] for k in ("id", "type", "block", "start", "end")}
            for c in sorted(block_calls, key=lambda c: (c["start"], c["id"]))
        ],
        source_path=str(src),
        duration_s=probed,
    )


def _transcript_words(
    transcript: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None,
) -> list[dict[str, Any]]:
    if transcript is None:
        return []
    if isinstance(transcript, Mapping):
        raw = transcript.get("words") or []
    else:
        raw = list(transcript)
    normalized_input: list[Any] = []
    for item in raw:
        if isinstance(item, Mapping) and ("t0" in item or "t1" in item) and "start" not in item:
            copy_item = dict(item)
            if "t0" in copy_item:
                copy_item["start"] = copy_item["t0"]
            if "t1" in copy_item:
                copy_item["end"] = copy_item["t1"]
            normalized_input.append(copy_item)
        else:
            normalized_input.append(item)
    return _sanitize_word_timings(blocks.normalize_words(normalized_input))


def _render_index(
    *,
    clip_id: str,
    duration: float,
    gsap_src: str,
    markup: str,
    anim_js: str,
    calls: str,
    has_audio: bool,
    fps: int,
    motion_blur: float = 0.0,
) -> str:
    duration_attr = f"{duration:.3f}".rstrip("0").rstrip(".")
    audio_attr = ' data-has-audio="true"' if has_audio else " muted"
    blur_attr = ""
    if motion_blur > 0:
        shutter = int(round(120 + 200 * min(1.0, motion_blur)))
        blur_attr = (
            f' data-motion-blur="on" data-motion-blur-shutter="{shutter}"'
            ' data-motion-blur-tier="filter"'
        )
    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width={CANVAS_W}, height={CANVAS_H}" />
    <title>{html.escape(clip_id)}</title>
    <script src="{gsap_src}"></script>
    <style>
      html, body {{
        margin: 0;
        padding: 0;
        width: {CANVAS_W}px;
        height: {CANVAS_H}px;
        overflow: hidden;
        background: #000;
        font-family: Inter, sans-serif;
      }}
      #a-roll-zoom, #a-roll-shake, #a-roll {{
        position: absolute;
        inset: 0;
        width: 100%;
        height: 100%;
        object-fit: cover;
        z-index: 1;
      }}
    </style>
  </head>
  <body>
    <div
      id="root"
      data-composition-id="main"
      data-start="0"
      data-duration="{duration_attr}"
      data-width="{CANVAS_W}"
      data-height="{CANVAS_H}"
      data-fps="{fps}"{blur_attr}
    >
      <div id="a-roll-zoom"><div id="a-roll-shake">
      <video
        id="a-roll"
        class="clip"
        src="assets/{CLIP_NAME}"
        playsinline
        data-start="0"
        data-duration="{duration_attr}"
{audio_attr}
      ></video>
      </div></div>
{_indent(markup, 6)}
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      window.HF_BLOCKS = window.HF_BLOCKS || {{}};
{_indent(anim_js, 6)}
      const tl = gsap.timeline({{ paused: true }});
{_indent(calls, 6)}
      window.__timelines["main"] = tl;
    </script>
  </body>
</html>
"""


def _indent(text: str, spaces: int) -> str:
    pad = " " * spaces
    return "\n".join(pad + line if line.strip() else line for line in text.splitlines())
