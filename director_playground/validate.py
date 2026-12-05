"""Independent validation for playground compositions.

Two layers:

* **Static** (always on, no browser, no network): HTML structure, the root
  composition contract, clip windows, local media/assets, SVG/GSAP presence,
  inline JavaScript syntax via ``node --check``, GSAP timeline registration and
  simple selector targets.
* **Runtime** (``--runtime``): HyperFrames' own ``check`` (lint + headless
  Chrome + layout) and ``timeline`` commands, run against a staged copy inside
  the playground workspace.

The static layer intentionally does not import ``composer`` or ``backend`` so it
can never reach the product database or routers.
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import unquote, urlparse

from . import hyperframes
from .workspace import ProjectRef, Workspace, resolve_project, stage_project

_MEDIA_TAGS = {"video", "audio", "img", "image", "source", "track"}
_MEDIA_EXTENSIONS = {
    ".mp4",
    ".mov",
    ".m4v",
    ".webm",
    ".mkv",
    ".mp3",
    ".wav",
    ".m4a",
    ".aac",
    ".ogg",
    ".flac",
}
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".svg"}
_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
_EXTERNAL_PREFIXES = ("http://", "https://", "//")
_SAFE_PREFIXES = ("data:", "blob:", "#", "mailto:", "tel:", "about:", "javascript:")
_CSS_URL_RE = re.compile(r"url\(\s*(['\"]?)([^)'\"]+)\1\s*\)", re.IGNORECASE)
_TIMELINE_KEY_RE = re.compile(
    r"__timelines\s*(?:\[\s*(['\"])(.+?)\1\s*\]|\.\s*([A-Za-z_$][\w$]*))\s*="
)
_GSAP_TIMELINE_RE = re.compile(r"gsap\s*\.\s*timeline\s*\(")
_GSAP_API_RE = re.compile(r"\bgsap\s*\.")
_TWEEN_RE = re.compile(r"\.(?:to|from|fromTo|set)\(\s*(['\"])([^'\"]+)\1")
_BAD_DURATION_RE = re.compile(r"\bduration\s*:\s*(NaN|-?Infinity)\b")


@dataclass(frozen=True)
class Finding:
    severity: str
    code: str
    message: str
    line: int | None = None
    file: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "line": self.line,
            "file": self.file,
        }


@dataclass
class AssetRef:
    kind: str
    src: str
    line: int | None = None
    path: str = ""
    exists: bool = False
    bytes: int = 0
    duration_s: float = 0.0
    codecs: list[str] = field(default_factory=list)
    external: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "src": self.src,
            "line": self.line,
            "path": self.path,
            "exists": self.exists,
            "bytes": self.bytes,
            "duration_s": round(self.duration_s, 3),
            "codecs": self.codecs,
            "external": self.external,
        }


@dataclass
class ValidationResult:
    ok: bool
    project: str
    entry: str
    composition: dict[str, Any] | None
    clips: list[dict[str, Any]]
    media: list[dict[str, Any]]
    assets: list[dict[str, Any]]
    timeline: dict[str, Any]
    findings: list[Finding]
    runtime: dict[str, Any] | None = None
    command: list[str] = field(default_factory=list)

    @property
    def errors(self) -> list[str]:
        return [f"{item.code}: {item.message}" for item in self.findings if item.severity == "error"]

    @property
    def warnings(self) -> list[str]:
        return [f"{item.code}: {item.message}" for item in self.findings if item.severity == "warning"]

    @property
    def info(self) -> list[str]:
        return [f"{item.code}: {item.message}" for item in self.findings if item.severity == "info"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "project": self.project,
            "entry": self.entry,
            "composition": self.composition,
            "clips": self.clips,
            "media": self.media,
            "assets": self.assets,
            "timeline": self.timeline,
            "findings": [item.to_dict() for item in self.findings],
            "errors": self.errors,
            "warnings": self.warnings,
            "info": self.info,
            "runtime": self.runtime,
            "command": self.command,
        }


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[dict[str, Any]] = []
        self.scripts: list[dict[str, Any]] = []
        self.styles: list[dict[str, Any]] = []
        self._capture: str | None = None
        self._capture_line = 0
        self._buffer: list[str] = []
        self._stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        values = {key.lower(): (value if value is not None else "") for key, value in attrs}
        line = self.getpos()[0]
        self.elements.append({"tag": tag, "attrs": values, "line": line})
        if tag in {"script", "style"}:
            if tag == "style" or not values.get("src"):
                self._capture = tag
                self._capture_line = line
                self._buffer = []
        if tag not in _VOID_TAGS:
            self._stack.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag.lower() in _VOID_TAGS:
            self._stack.pop()

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self._capture == tag:
            text = "".join(self._buffer)
            if tag == "script":
                self.scripts.append({"line": self._capture_line, "text": text})
            else:
                self.styles.append({"line": self._capture_line, "text": text})
            self._capture = None
            self._buffer = []
        if tag in self._stack:
            while self._stack:
                if self._stack.pop() == tag:
                    break

    def handle_data(self, data: str) -> None:
        if self._capture is not None:
            self._buffer.append(data)


def validate_project(
    project: str | Path,
    *,
    entry: str | None = None,
    workspace: Workspace | None = None,
    runtime: bool = False,
    offline: bool = False,
    probe_media: bool = True,
    timeout: float = 300.0,
) -> ValidationResult:
    """Validate a composition and return structured findings.

    Static validation always runs.  ``runtime=True`` additionally stages the
    project inside the workspace and runs HyperFrames ``check`` and ``timeline``.
    """
    ref = resolve_project(project, workspace=workspace, entry=entry)
    parsed = _parse(ref)
    findings: list[Finding] = []
    composition = _check_composition(ref, parsed, findings)
    clips = _check_clips(ref, parsed, composition, findings)
    assets, media = _check_assets(ref, parsed, offline, probe_media, findings)
    timeline = _check_scripts(ref, parsed, composition, findings)

    runtime_payload: dict[str, Any] | None = None
    command: list[str] = []
    if runtime:
        runtime_payload, runtime_findings = _runtime_validate(
            ref, workspace or Workspace.resolve(), composition, timeout
        )
        findings.extend(runtime_findings)
        command = list((runtime_payload.get("check") or {}).get("command") or [])

    ok = not any(item.severity == "error" for item in findings)
    return ValidationResult(
        ok=ok,
        project=str(ref.directory),
        entry=str(ref.entry),
        composition=composition,
        clips=clips,
        media=[item.to_dict() for item in media],
        assets=[item.to_dict() for item in assets],
        timeline=timeline,
        findings=findings,
        runtime=runtime_payload,
        command=command,
    )


def _parse(ref: ProjectRef) -> dict[str, Any]:
    parser = _Parser()
    try:
        parser.feed(ref.entry.read_text(encoding="utf-8"))
        parser.close()
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"could not read {ref.entry}: {exc}") from exc
    return {
        "elements": parser.elements,
        "scripts": parser.scripts,
        "styles": parser.styles,
    }


def _finding(
    findings: list[Finding],
    severity: str,
    code: str,
    message: str,
    *,
    line: int | None = None,
    file: str = "",
) -> None:
    findings.append(Finding(severity=severity, code=code, message=message, line=line, file=file))


def _check_composition(
    ref: ProjectRef, parsed: Mapping[str, Any], findings: list[Finding]
) -> dict[str, Any] | None:
    elements = parsed["elements"]
    candidates = [
        item for item in elements if str(item["attrs"].get("data-composition-id", "")).strip()
    ]
    if not candidates:
        _finding(
            findings,
            "error",
            "composition_missing",
            "no element has data-composition-id; HyperFrames cannot mount this document",
            file=str(ref.entry),
        )
        return None

    chosen = next(
        (item for item in candidates if item["attrs"].get("data-composition-id") == "main"),
        candidates[0],
    )
    attrs = chosen["attrs"]
    comp_id = str(attrs.get("data-composition-id", "")).strip()
    line = chosen["line"]
    if len(candidates) > 1:
        _finding(
            findings,
            "info",
            "nested_compositions",
            f"{len(candidates)} compositions found; validating '{comp_id}'",
            line=line,
            file=str(ref.entry),
        )

    start = _float(attrs.get("data-start"), default=0.0)
    duration = _float(attrs.get("data-duration"))
    width = _int(attrs.get("data-width"))
    height = _int(attrs.get("data-height"))
    fps = _float(attrs.get("data-fps"), default=30.0)

    if duration is None or not math.isfinite(duration) or duration <= 0:
        _finding(
            findings,
            "error",
            "composition_duration",
            "root composition needs a finite positive data-duration",
            line=line,
            file=str(ref.entry),
        )
    elif duration < 0.1:
        _finding(
            findings,
            "warning",
            "composition_too_short",
            f"composition duration is {duration:g}s; previews under 0.1s are usually accidental",
            line=line,
            file=str(ref.entry),
        )
    if start < 0:
        _finding(
            findings,
            "error",
            "composition_start",
            "data-start cannot be negative",
            line=line,
            file=str(ref.entry),
        )
    if width is None or width <= 0 or height is None or height <= 0:
        _finding(
            findings,
            "warning",
            "composition_size",
            "root composition should declare positive data-width and data-height",
            line=line,
            file=str(ref.entry),
        )
    if fps is None or fps <= 0 or fps > 240:
        _finding(
            findings,
            "warning",
            "composition_fps",
            "data-fps should be a number between 1 and 240",
            line=line,
            file=str(ref.entry),
        )

    return {
        "id": comp_id,
        "start": start,
        "duration": duration,
        "width": width,
        "height": height,
        "fps": fps,
        "line": line,
    }


def _check_clips(
    ref: ProjectRef,
    parsed: Mapping[str, Any],
    composition: Mapping[str, Any] | None,
    findings: list[Finding],
) -> list[dict[str, Any]]:
    comp_id = composition.get("id") if composition else None
    comp_duration = composition.get("duration") if composition else None
    clips: list[dict[str, Any]] = []
    seen_ids: dict[str, int | None] = {}

    for item in parsed["elements"]:
        attrs = item["attrs"]
        element_id = str(attrs.get("id", "")).strip()
        if element_id:
            if element_id in seen_ids:
                _finding(
                    findings,
                    "warning",
                    "duplicate_id",
                    f"id '{element_id}' is repeated; GSAP selectors will hit the first match",
                    line=item["line"],
                    file=str(ref.entry),
                )
            else:
                seen_ids[element_id] = item["line"]

        if attrs.get("data-composition-id") == comp_id:
            continue
        if "data-start" not in attrs and "data-duration" not in attrs:
            continue

        start = _float(attrs.get("data-start"), default=0.0)
        duration = _float(attrs.get("data-duration"))
        line = item["line"]
        code = element_id or f"<{item['tag']}>"

        if start is None or not math.isfinite(start):
            _finding(
                findings,
                "error",
                "clip_start",
                f"{code}: data-start must be a finite number",
                line=line,
                file=str(ref.entry),
            )
            start = 0.0
        elif start < 0:
            _finding(
                findings,
                "error",
                "clip_start_negative",
                f"{code}: data-start ({start:g}) is before the composition",
                line=line,
                file=str(ref.entry),
            )
        if duration is None:
            _finding(
                findings,
                "warning",
                "clip_duration_missing",
                f"{code}: timed element has no data-duration; the runtime has to infer it",
                line=line,
                file=str(ref.entry),
            )
        elif not math.isfinite(duration) or duration <= 0:
            _finding(
                findings,
                "error",
                "clip_duration",
                f"{code}: data-duration must be a finite positive number",
                line=line,
                file=str(ref.entry),
            )
        elif duration < 0.1:
            _finding(
                findings,
                "warning",
                "clip_too_short",
                f"{code}: clip lasts {duration:g}s (< 0.1s) and will read as a flicker",
                line=line,
                file=str(ref.entry),
            )

        end = start + duration if duration is not None else None
        if comp_duration and end is not None and end > comp_duration + 0.05:
            _finding(
                findings,
                "warning",
                "clip_overruns_composition",
                f"{code}: ends at {end:g}s, past the composition duration {comp_duration:g}s",
                line=line,
                file=str(ref.entry),
            )
        if comp_duration and start >= comp_duration:
            _finding(
                findings,
                "warning",
                "clip_starts_after_end",
                f"{code}: starts at {start:g}s, after the {comp_duration:g}s composition",
                line=line,
                file=str(ref.entry),
            )
        classes = str(attrs.get("class", "")).split()
        if "clip" not in classes:
            _finding(
                findings,
                "warning",
                "clip_missing_class",
                f"{code}: timed element lacks class=\"clip\"; Studio and clip ownership "
                "rules use it to recognise clips",
                line=line,
                file=str(ref.entry),
            )

        clips.append(
            {
                "id": element_id,
                "tag": item["tag"],
                "start": start,
                "duration": duration,
                "end": end,
                "line": line,
            }
        )
    return clips


def _check_assets(
    ref: ProjectRef,
    parsed: Mapping[str, Any],
    offline: bool,
    probe_media: bool,
    findings: list[Finding],
) -> tuple[list[AssetRef], list[AssetRef]]:
    assets: list[AssetRef] = []
    seen: set[tuple[str, str, int | None]] = set()

    def scan(reference: str, kind: str, line: int | None, base: Path) -> None:
        reference = reference.strip()
        if not reference or reference.startswith(_SAFE_PREFIXES):
            return
        if reference.startswith(_EXTERNAL_PREFIXES):
            if offline:
                _finding(
                    findings,
                    "error",
                    "external_reference_offline",
                    f"{kind}: external reference is not available offline: {reference}",
                    line=line,
                    file=str(ref.entry),
                )
            else:
                _finding(
                    findings,
                    "info",
                    "external_reference",
                    f"{kind}: external reference needs network access: {reference}",
                    line=line,
                    file=str(ref.entry),
                )
            assets.append(
                AssetRef(kind=kind, src=reference, line=line, external=True)
            )
            return

        parsed_ref = urlparse(reference)
        if parsed_ref.scheme and parsed_ref.scheme != "file":
            return
        raw_path = unquote(parsed_ref.path if parsed_ref.scheme == "file" else reference)
        raw_path = raw_path.split("?", 1)[0].split("#", 1)[0]
        if not raw_path:
            return
        if raw_path.startswith("/"):
            raw_path = raw_path.lstrip("/")
            base = ref.directory
        candidate = (base / raw_path).resolve()

        key = (kind, str(candidate), line)
        if key in seen:
            return
        seen.add(key)

        exists = candidate.is_file()
        size = candidate.stat().st_size if exists else 0
        item = AssetRef(
            kind=kind,
            src=reference,
            line=line,
            path=str(candidate),
            exists=exists,
            bytes=size,
        )
        assets.append(item)

        if not candidate.is_relative_to(ref.directory.resolve()):
            _finding(
                findings,
                "error",
                "asset_outside_project",
                f"{kind}: reference escapes the project: {reference}",
                line=line,
                file=str(ref.entry),
            )
            return
        if not exists:
            _finding(
                findings,
                "error",
                "asset_missing",
                f"{kind}: referenced file does not exist: {reference}",
                line=line,
                file=str(ref.entry),
            )
            return
        if size == 0:
            _finding(
                findings,
                "warning",
                "asset_empty",
                f"{kind}: referenced file is empty: {reference}",
                line=line,
                file=str(ref.entry),
            )

        suffix = candidate.suffix.lower()
        if probe_media and suffix in _MEDIA_EXTENSIONS:
            probe = _probe(candidate)
            if probe is None:
                _finding(
                    findings,
                    "info",
                    "media_probe_skipped",
                    f"{kind}: ffprobe is unavailable; skipped media probe for {reference}",
                    line=line,
                    file=str(ref.entry),
                )
            elif not probe.get("ok"):
                _finding(
                    findings,
                    "warning",
                    "media_probe_failed",
                    f"{kind}: ffprobe could not read {reference}: {probe.get('error', '')}",
                    line=line,
                    file=str(ref.entry),
                )
            else:
                item.duration_s = float(probe.get("duration_s") or 0.0)
                item.codecs = list(probe.get("codecs") or [])
                if item.duration_s <= 0:
                    _finding(
                        findings,
                        "warning",
                        "media_no_duration",
                        f"{kind}: no duration could be read from {reference}",
                        line=line,
                        file=str(ref.entry),
                    )
                if kind in {"video", "audio"} and not item.codecs:
                    _finding(
                        findings,
                        "warning",
                        "media_no_stream",
                        f"{kind}: no {kind} stream found in {reference}",
                        line=line,
                        file=str(ref.entry),
                    )

    for item in parsed["elements"]:
        tag = item["tag"]
        attrs = item["attrs"]
        line = item["line"]
        if tag == "script" and attrs.get("src"):
            scan(str(attrs["src"]), "script", line, ref.directory)
        if tag == "link" and attrs.get("href"):
            rel = str(attrs.get("rel", "")).lower()
            kind = "stylesheet" if "stylesheet" in rel else "link"
            scan(str(attrs["href"]), kind, line, ref.directory)
        if tag in _MEDIA_TAGS:
            source = attrs.get("src") or (attrs.get("href") if tag == "image" else "")
            if source:
                kind = "image" if tag in {"img", "image"} else tag
                scan(str(source), kind, line, ref.directory)
            if tag == "video" and attrs.get("poster"):
                scan(str(attrs["poster"]), "image", line, ref.directory)
        style = attrs.get("style")
        if style:
            for match in _CSS_URL_RE.finditer(style):
                scan(match.group(2), "asset", line, ref.directory)

    for style_block in parsed["styles"]:
        for match in _CSS_URL_RE.finditer(style_block["text"]):
            scan(match.group(2), "asset", style_block["line"], ref.directory)

    for asset in list(assets):
        if asset.kind == "stylesheet" and asset.exists and asset.path:
            css_path = Path(asset.path)
            try:
                css = css_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            for match in _CSS_URL_RE.finditer(css):
                scan(match.group(2), "asset", asset.line, css_path.parent)

    media = [
        item
        for item in assets
        if item.kind in {"video", "audio", "img", "image", "source"} and not item.external
    ]
    return assets, media


def _check_scripts(
    ref: ProjectRef,
    parsed: Mapping[str, Any],
    composition: Mapping[str, Any] | None,
    findings: list[Finding],
) -> dict[str, Any]:
    inline = parsed["scripts"]
    combined = "\n".join(script["text"] for script in inline)
    external_srcs = [
        str(item["attrs"].get("src", ""))
        for item in parsed["elements"]
        if item["tag"] == "script" and item["attrs"].get("src")
    ]
    gsap_sources = [src for src in external_srcs if "gsap" in src.lower()]
    uses_gsap = bool(_GSAP_API_RE.search(combined)) or bool(gsap_sources)
    has_timeline = bool(_GSAP_TIMELINE_RE.search(combined))
    paused = bool(re.search(r"paused\s*:\s*true", combined))
    registered = sorted({match.group(2) or match.group(3) for match in _TIMELINE_KEY_RE.finditer(combined)})
    selectors = sorted({match.group(2) for match in _TWEEN_RE.finditer(combined)})
    syntax_ok = True

    for index, script in enumerate(inline, start=1):
        error = _check_js_syntax(script["text"], bool(re.search(r"^\s*import\s", script["text"], re.M)))
        if error:
            syntax_ok = False
            _finding(
                findings,
                "error",
                "javascript_syntax",
                f"inline script {index}: {error}",
                line=script["line"],
                file=str(ref.entry),
            )

    if uses_gsap and not gsap_sources and not re.search(r"\bgsap\s*=", combined):
        _finding(
            findings,
            "warning",
            "gsap_not_loaded",
            "inline JavaScript calls gsap but no GSAP script tag was found",
            file=str(ref.entry),
        )
    if has_timeline:
        if not paused:
            _finding(
                findings,
                "warning",
                "timeline_not_paused",
                "gsap.timeline() should be created with { paused: true } for HyperFrames",
                file=str(ref.entry),
            )
        if not registered:
            _finding(
                findings,
                "warning",
                "timeline_not_registered",
                "timeline is created but never registered on window.__timelines",
                file=str(ref.entry),
            )
        elif composition and composition.get("id") not in registered:
            _finding(
                findings,
                "warning",
                "timeline_id_mismatch",
                f"registered timeline ids {registered} do not include the composition id "
                f"'{composition.get('id')}'",
                file=str(ref.entry),
            )
        for match in _BAD_DURATION_RE.finditer(combined):
            _finding(
                findings,
                "error",
                "gsap_nonfinite_duration",
                f"GSAP tween uses {match.group(1)} as a duration",
                file=str(ref.entry),
            )

    ids = {
        str(item["attrs"].get("id", "")).strip()
        for item in parsed["elements"]
        if str(item["attrs"].get("id", "")).strip()
    }
    classes: set[str] = set()
    for item in parsed["elements"]:
        classes.update(str(item["attrs"].get("class", "")).split())
    for selector in selectors:
        if not selector or any(char in selector for char in " >+~,:["):
            continue
        if selector.startswith("#") and selector[1:] not in ids:
            _finding(
                findings,
                "warning",
                "gsap_target_missing",
                f"GSAP targets '{selector}', but no element has that id",
                file=str(ref.entry),
            )
        elif selector.startswith(".") and selector[1:] not in classes:
            _finding(
                findings,
                "warning",
                "gsap_target_missing",
                f"GSAP targets '{selector}', but no element has that class",
                file=str(ref.entry),
            )

    return {
        "gsap": uses_gsap,
        "gsap_sources": gsap_sources,
        "timeline": has_timeline,
        "paused": paused,
        "registered_ids": registered,
        "selectors": selectors,
        "inline_scripts": len(inline),
        "syntax_ok": syntax_ok,
    }


def _runtime_validate(
    ref: ProjectRef,
    workspace: Workspace,
    composition: Mapping[str, Any] | None,
    timeout: float,
) -> tuple[dict[str, Any], list[Finding]]:
    findings: list[Finding] = []
    if ref.entry.name != "index.html" or ref.entry.parent != ref.directory:
        message = (
            "runtime check skipped: HyperFrames check/timeline expect the project "
            f"entry to be index.html, got {ref.entry_relative}"
        )
        findings.append(Finding("warning", "runtime_skipped", message, file=str(ref.entry)))
        return {"ok": None, "skipped": True, "reason": message}, findings

    try:
        staged = stage_project(ref, workspace)
    except Exception as exc:  # noqa: BLE001 - surfaced as a finding, never a crash
        findings.append(
            Finding("error", "runtime_stage_failed", f"could not stage project: {exc}")
        )
        return {"ok": False, "error": str(exc)}, findings

    checked = hyperframes.check(staged.directory, timeout=timeout)
    inspected = hyperframes.timeline(staged.directory, timeout=min(timeout, 180.0))
    payload: dict[str, Any] = {
        "ok": bool(checked.ok),
        "staged_project": str(staged.directory),
        "check": checked.to_dict(),
        "timeline": inspected.to_dict(),
    }

    for message in checked.errors:
        findings.append(Finding("error", "runtime_check", message))
    for message in checked.warnings:
        findings.append(Finding("warning", "runtime_check", message))
    if checked.browser_skipped:
        findings.append(
            Finding("info", "runtime_browser_skipped", "HyperFrames skipped the headless browser")
        )
    if not checked.ok and not checked.errors:
        findings.append(
            Finding("error", "runtime_check", checked.error or "HyperFrames check failed")
        )

    if not inspected.ok:
        findings.append(
            Finding("warning", "runtime_timeline", inspected.error or "timeline inspection failed")
        )
    else:
        timeline = inspected.timeline
        runtime_duration = _float(timeline.get("duration"))
        comp_duration = _float(composition.get("duration")) if composition else None
        if (
            runtime_duration is not None
            and comp_duration is not None
            and abs(runtime_duration - comp_duration) > 0.06
        ):
            findings.append(
                Finding(
                    "warning",
                    "runtime_timeline_duration",
                    f"runtime timeline is {runtime_duration:g}s but the composition "
                    f"declares {comp_duration:g}s",
                )
            )
        for row in _timeline_rows(timeline):
            row_end = _float(row.get("absEnd"), _float(row.get("end")))
            row_start = _float(row.get("absStart"), _float(row.get("start")))
            label = str(row.get("id") or row.get("ref") or "?")
            if comp_duration and row_end is not None and row_end > comp_duration + 0.05:
                findings.append(
                    Finding(
                        "warning",
                        "runtime_timeline_overrun",
                        f"timeline row {label} ends at {row_end:g}s, past "
                        f"{comp_duration:g}s",
                    )
                )
            if row_start is not None and row_start < -0.01:
                findings.append(
                    Finding(
                        "error",
                        "runtime_timeline_start",
                        f"timeline row {label} starts at {row_start:g}s",
                    )
                )
    return payload, findings


def _timeline_rows(timeline: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
    for track in timeline.get("tracks") or []:
        if not isinstance(track, Mapping):
            continue
        for row in track.get("rows") or []:
            if isinstance(row, Mapping):
                yield row


def _check_js_syntax(source: str, module: bool) -> str:
    node = shutil.which("node")
    if not node:
        return ""
    attempts = [["--input-type=module", "--check"]] if module else []
    attempts.append(["--check"])
    last = ""
    for extra in attempts:
        try:
            proc = subprocess.run(
                [node, *extra],
                input=source,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"node --check could not run: {exc}"
        if proc.returncode == 0:
            return ""
        last = "\n".join((proc.stderr or proc.stdout or "").strip().splitlines()[-4:])
    return last or "JavaScript syntax error"


def _probe(path: Path) -> dict[str, Any] | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": str(exc)}
    if proc.returncode != 0:
        return {"ok": False, "error": "\n".join((proc.stderr or "").strip().splitlines()[-4:])}
    try:
        payload = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        return {"ok": False, "error": f"ffprobe returned invalid JSON: {exc}"}
    codecs = [
        str(stream.get("codec_type"))
        for stream in payload.get("streams") or []
        if stream.get("codec_type") in {"video", "audio"}
    ]
    try:
        duration = float((payload.get("format") or {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    return {"ok": True, "duration_s": duration, "codecs": codecs}


def _float(value: Any, default: float | None = None) -> float | None:
    if value is None or value == "":
        return default
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _int(value: Any) -> int | None:
    number = _float(value)
    return int(number) if number is not None else None
