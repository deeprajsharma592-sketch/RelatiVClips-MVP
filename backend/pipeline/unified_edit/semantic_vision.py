"""Time-aligned semantic VLM observations from actual footage (Upgrade #3).

Extracts bounded, cached semantic visual observations tied to BOTH cut-relative time
AND original source_id/source_t (via Phase 2.5 source_map):
  - visible product / object held or shown
  - speaker gestures & hand emphasis
  - facial expressions (smiling, laughing, focused, reflective)
  - active physical demonstration
  - framing & crop-safety notes
  - protected_moment_candidate flags (so StoryPlan never buries real proof/laughter under B-roll)
  - explicit confidence & uncertainty notes

Strict guarantees:
  - Bounded workload on LOQ (`max_frames <= 6`, resized to `<= 640px` JPEG, serialized Ollama lock).
  - Disk cache keyed by `(video_sha256, sample_times, model)` so repeat runs/revisions incur ZERO repeat VLM work.
  - Honest fallback when VLM is unavailable/times out (`available=False`, zero fabricated observations).
"""
from __future__ import annotations

import base64
import contextlib
from dataclasses import asdict, dataclass, field, replace
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple
import urllib.error
import urllib.request

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None  # type: ignore[assignment]

from .cost_ledger import ExportCostLedger

SEMANTIC_VISION_VERSION = "1.4"
DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_VLM_MODEL = "qwen3-vl:4b"
DEFAULT_OLLAMA_KEEP_ALIVE = "10m"
_OLLAMA_SEMANTIC_LOCK = threading.Lock()


@contextlib.contextmanager
def _serialized_gpu_lock(deadline: float) -> Iterator[None]:
    """Serialize GPU-heavy Ollama VLM calls across threads and processes (LOQ 8 GB VRAM safety)."""
    lock_file = os.getenv("RELATIV_GPU_LOCK_FILE", "").strip()
    if not lock_file and Path("/etc/os-release").is_file():
        lock_file = str(Path.home() / ".relativ-spare-gpu.lock")
    if not _OLLAMA_SEMANTIC_LOCK.acquire(timeout=max(0, min(180, deadline - time.monotonic()))):
        raise TimeoutError("GPU busy")
    try:
        if lock_file and fcntl is not None:
            lp = Path(lock_file)
            lp.parent.mkdir(parents=True, exist_ok=True)
            with lp.open("a+") as fh:
                while True:
                    try:
                        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= deadline:
                            raise TimeoutError("GPU busy")
                        time.sleep(0.05)
                try:
                    yield
                finally:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        else:
            yield
    finally:
        _OLLAMA_SEMANTIC_LOCK.release()


@dataclass(frozen=True)
class SemanticFrameObservation:
    """One time-aligned semantic observation anchored to cut time AND raw source time."""

    t_cut: float
    source_id: str
    source_t: float
    visible_product: Optional[str] = None
    gestures: Tuple[str, ...] = ()
    expression: str = "neutral"
    demonstration_active: bool = False
    important_action: str = ""
    framing_note: str = ""
    protected_moment_candidate: bool = False
    confidence: float = 0.0
    uncertainty_note: str = ""


@dataclass(frozen=True)
class SemanticVisionSummary:
    """Aggregated semantic observation packet with explicit availability, timeout & cache telemetry."""

    available: bool
    status: str  # "live_vlm" | "cached_vlm" | "injected_vlm" | "unavailable"
    model: str = ""
    unavailable_reason: str = ""
    cache_hit: bool = False
    observations: Tuple[SemanticFrameObservation, ...] = ()
    elapsed_sec: float = 0.0
    frames_requested: int = 0
    timed_out_frames: int = 0
    failed_frames: int = 0
    partial: bool = False
    partial_notes: Tuple[str, ...] = ()
    perf_telemetry: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": SEMANTIC_VISION_VERSION,
            "available": self.available,
            "status": self.status,
            "model": self.model,
            "unavailable_reason": self.unavailable_reason,
            "cache_hit": self.cache_hit,
            "elapsed_sec": round(self.elapsed_sec, 3),
            "frames_requested": self.frames_requested,
            "timed_out_frames": self.timed_out_frames,
            "failed_frames": self.failed_frames,
            "partial": self.partial,
            "partial_notes": list(self.partial_notes),
            "perf_telemetry": dict(self.perf_telemetry or {}),
            "observations": [asdict(o) for o in self.observations],
        }


def _bin(name: str, env_var: str) -> str:
    val = os.getenv(env_var, "").strip()
    return val or shutil.which(name) or name


def _video_fingerprint(video_path: Path) -> str:
    """Content-based fingerprint (size + head/tail 64KB) so re-uploads/copies hit VLM cache cleanly."""
    h = hashlib.sha256()
    st = video_path.stat()
    h.update(f"v2:{st.st_size}:".encode("utf-8"))
    with video_path.open("rb") as fh:
        h.update(fh.read(65536))
        if st.st_size > 65536:
            fh.seek(max(0, st.st_size - 65536))
            h.update(fh.read(65536))
    return h.hexdigest()[:16]


def _choose_sample_times(
    duration: float,
    source_map: Optional[Mapping[str, Any]],
    *,
    max_frames: int = 5,
) -> List[float]:
    """Pick bounded, well-spaced sample timestamps covering opening, middle spans, and closing."""
    cap = max(1, min(8, int(max_frames)))
    if duration <= 0.4:
        return [round(duration * 0.5, 2)]

    # Anchor evenly across [0.10*dur .. 0.92*dur] so opening, climax, and closing expression are always seen
    if cap == 1:
        return [round(duration * 0.5, 2)]
    pts: List[float] = []
    start_t = min(0.6, duration * 0.08)
    end_t = max(start_t + 0.2, duration - min(0.6, duration * 0.08))
    for i in range(cap):
        frac = i / float(cap - 1)
        pts.append(round(start_t + frac * (end_t - start_t), 2))

    # Deduplicate points within 0.35s
    dedup: List[float] = []
    for t in pts:
        if not dedup or (t - dedup[-1]) >= 0.35:
            dedup.append(t)
    return dedup[:cap]


def _map_cut_to_source(cut_t: float, source_map: Optional[Mapping[str, Any]]) -> Tuple[str, float]:
    if not source_map:
        return ("primary", round(cut_t, 3))
    for sp in source_map.get("spans") or []:
        c0 = float(sp.get("cut_start", 0.0))
        c1 = float(sp.get("cut_end", 0.0))
        if c0 <= cut_t < c1:
            s0 = float(sp.get("source_start", 0.0))
            s1 = float(sp.get("source_end", s0 + c1 - c0))
            off = max(0.0, min(max(0.0, s1 - s0), cut_t - c0))
            return (str(sp.get("source_id") or "primary"), round(s0 + off, 3))
    return ("primary", round(cut_t, 3))


def _extract_jpeg_frame(video_path: Path, t_sec: float, *, max_edge: int = 320, flip_x: bool = False) -> bytes:
    ffmpeg = _bin("ffmpeg", "FFMPEG_PATH")
    vf = f"scale='if(gte(iw,ih),min({max_edge},iw),-2)':'if(gte(iw,ih),-2,min({max_edge},ih))',format=yuvj420p"
    if flip_x:
        vf = "hflip," + vf
    return subprocess.check_output(
        [
            ffmpeg, "-nostdin", "-v", "error",
            "-ss", f"{max(0.0, t_sec):.3f}",
            "-i", str(video_path),
            "-frames:v", "1",
            "-vf", vf,
            "-strict", "-1",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "5", "-",
        ],
        timeout=20,
    )


def _extract_json_obj(raw: str) -> Dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(raw or "").strip(), flags=re.I | re.S)
    a = cleaned.find("{")
    b = cleaned.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("VLM response missing JSON object")
    return json.loads(cleaned[a : b + 1])


def _frame_visual_signature(jpeg_bytes: bytes) -> Optional[List[float]]:
    """Cheap 16x16 grayscale signature used to skip visually redundant frames before VLM inference."""
    try:
        from PIL import Image

        im = Image.open(io.BytesIO(jpeg_bytes)).convert("L").resize((16, 16), Image.Resampling.BILINEAR)
        return [float(px) for px in im.getdata()]
    except Exception:
        return None


def _is_redundant_frame(
    prev_sig: Optional[List[float]],
    cur_sig: Optional[List[float]],
    *,
    threshold: float = 5.5,
) -> bool:
    if not prev_sig or not cur_sig or len(prev_sig) != len(cur_sig):
        return False
    mae = sum(abs(a - b) for a, b in zip(prev_sig, cur_sig)) / float(len(prev_sig))
    return mae < threshold


def _qualify_product(obj: Dict[str, Any]) -> None:
    """Separate a physical demonstration from uncertain object and label claims."""
    label = obj.pop("label_text").strip()
    interaction = obj.pop("interaction")
    category = obj["visible_product"]
    if interaction == "none" or category in ("none", "other", "unclear") or obj["confidence"] < .65:
        obj["visible_product"] = None
        obj["uncertainty_note"] = "Object identity unconfirmed"
        if interaction != "none" and category != "none":
            obj["protected_moment_candidate"] = True
        return
    obj.update(demonstration_active=True, protected_moment_candidate=True)
    if label.lower() in ("", "null", "none", "unknown", "unreadable") or obj["confidence"] < .85:
        obj["uncertainty_note"] = "Object type only. Label and contents unconfirmed."
    else:
        obj["important_action"] = f"{interaction} {category}. Possible label: {label[:64]}"
        obj["uncertainty_note"] = "Unverified packaging text. Use speech for factual claims."


def _check_product_evidence(frames: List[SemanticFrameObservation]) -> List[SemanticFrameObservation]:
    """A lone conflicting guess within a take is not proof of a product change."""
    from collections import Counter

    counts = Counter((o.source_id, o.visible_product) for o in frames if o.visible_product)
    repeated = {sid for (sid, _), count in counts.items() if count >= 2}
    checked = []
    for o in frames:
        if o.source_id in repeated and counts[o.source_id, o.visible_product] == 1:
            o = replace(o, visible_product=None, important_action="", framing_note="",
                        uncertainty_note="Conflicting object types in this take. Keep the demonstration.")
        checked.append(o)
    return checked


def _default_ollama_frame_observer(
    *,
    host: Optional[str] = None,
    model: Optional[str] = None,
    timeout_sec: float = 80.0,
    product_mode: bool = False,
    deadline: float = float("inf"),
    telemetry_sink: Optional[List[Dict[str, Any]]] = None,
) -> Callable[[bytes, float, str], Dict[str, Any]]:
    resolved_host = (host or os.getenv("OLLAMA_HOST") or DEFAULT_OLLAMA_HOST).strip().rstrip("/")
    resolved_model = (model or os.getenv("OLLAMA_VLM_MODEL") or DEFAULT_OLLAMA_VLM_MODEL).strip()
    keep_alive = os.getenv("SEMANTIC_VLM_KEEP_ALIVE", DEFAULT_OLLAMA_KEEP_ALIVE).strip() or DEFAULT_OLLAMA_KEEP_ALIVE
    num_predict = max(120, min(512, int(os.getenv("SEMANTIC_VLM_NUM_PREDICT", "220"))))

    schema = {
        "type": "object",
        "properties": {
            "expression": {"enum": ["neutral", "focused", "smiling", "laughing", "serious", "excited"]},
            "visible_product": {"type": ["string", "null"]},
            "gestures": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
            "demonstration_active": {"type": "boolean"},
            "protected_moment_candidate": {"type": "boolean"},
            "framing_note": {"type": "string"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "additionalProperties": False,
    }
    if product_mode:
        schema["properties"] = {
            "expression": schema["properties"]["expression"],
            "interaction": {"enum": ["none", "holding", "pointing at", "using"]},
            "visible_product": {"enum": ["none", "can", "bottle", "box", "bag", "tube", "jar",
                                        "device", "book", "tool", "other", "unclear"]},
            "label_text": {"type": "string"},
            **{k: v for k, v in schema["properties"].items() if k not in ("expression", "visible_product")},
        }
    schema["required"] = list(schema["properties"])
    prompt = ("Describe only visible evidence in short phrases. No explanation. "
              "Protect gestures, smiles and products. Return JSON.")

    if product_mode:
        prompt = ("Identify type of object held up, and copy text on it if readable. "
                  "Protect gestures, smiles and products. Return JSON.")

    def _observe(jpeg_bytes: bytes, t_cut: float, transcript_hint: str) -> Dict[str, Any]:
        b64 = base64.b64encode(jpeg_bytes).decode("ascii")
        user_msg = prompt + (f" Speech: {transcript_hint[:80]}" if transcript_hint else "")
        payload = {
            "model": resolved_model,
            "stream": False,
            "think": False,
            "keep_alive": keep_alive,
            "format": schema,
            "options": {"temperature": 0.0, "num_predict": num_predict},
            "messages": [{"role": "user", "content": user_msg, "images": [b64]}],
        }
        # The LOQ thinking build exhausts chat budgets before emitting content.
        # Supply a completed, empty thinking turn and constrain only the answer.
        generate = resolved_model == DEFAULT_OLLAMA_VLM_MODEL
        if generate:
            del payload["messages"], payload["think"]
            payload.update(raw=True, images=[b64], prompt=(
                "<|im_start|>user\n[img-0]" + prompt +
                (" Use short nouns, no materials. No object: null." if product_mode
                 else " Ordinary clothing is not a product.") + " <|im_end|>\n"
                "<|im_start|>assistant\n<think>\n\n</think>\n\n"
            ))
        endpoint = "generate" if generate else "chat"
        stop = min(deadline, time.monotonic() + timeout_sec)
        for budget in (num_predict, 1536):
            payload["options"]["num_predict"] = budget
            req = urllib.request.Request(
                f"{resolved_host}/api/{endpoint}", data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
            )
            with _serialized_gpu_lock(stop):
                remaining = stop - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("VLM deadline")
                with urllib.request.urlopen(req, timeout=remaining) as resp:
                    data = json.loads(resp.read())
            if telemetry_sink is not None:
                telemetry_sink.append({
                    "t_cut": round(t_cut, 2), "budget": budget,
                    "finish": data.get("done_reason"),
                    **{k + "_ms": round(float(data.get(k + "_duration") or 0) / 1e6, 1)
                       for k in ("load", "prompt_eval", "eval", "total")},
                    "prompt_tokens": int(data.get("prompt_eval_count") or 0),
                    "eval_tokens": int(data.get("eval_count") or 0),
                })
            try:
                if data.get("done_reason") == "length" or data.get("done") is False:
                    raise ValueError("truncated VLM response")
                content = data.get("response") if generate else (data.get("message") or {}).get("content")
                obj = json.loads(content or "")
                if not isinstance(obj, dict) or obj.get("expression") not in schema["properties"]["expression"]["enum"]:
                    raise ValueError("invalid visual expression")
                score = obj.get("confidence")
                if type(score) not in (float, int) or not 0 <= score <= 1:
                    raise ValueError("invalid confidence")
                if any(type(obj.get(k, False)) is not bool for k in ("demonstration_active", "protected_moment_candidate")):
                    raise ValueError("invalid visual flags")
                gestures = obj.get("gestures", [])
                if not isinstance(gestures, list) or not all(isinstance(g, str) for g in gestures):
                    raise ValueError("invalid gestures")
                if obj.get("visible_product") is not None and not isinstance(obj["visible_product"], str):
                    raise ValueError("invalid product")
                if generate and (set(obj) != set(schema["required"]) or not isinstance(obj["framing_note"], str)):
                    raise ValueError("incomplete observation")
                if product_mode:
                    if obj["visible_product"] not in schema["properties"]["visible_product"]["enum"]:
                        raise ValueError("invalid object category")
                    if obj["interaction"] not in schema["properties"]["interaction"]["enum"]:
                        raise ValueError("invalid object interaction")
                    if not isinstance(obj["label_text"], str):
                        raise ValueError("invalid label")
                    _qualify_product(obj)
                    # Free-form framing often repeats speculative packaging OCR.
                    obj["framing_note"] = ""
                    if "Possible label: " in obj.get("important_action", ""):
                        action, label = obj["important_action"].split("Possible label: ", 1)
                        tokens = re.findall(r"\w+", label.casefold())
                        speech = re.findall(r"\w+", transcript_hint.casefold())
                        if not tokens or not any(speech[i:i+len(tokens)] == tokens for i in range(len(speech))):
                            obj.update(important_action=action.strip(),
                                       uncertainty_note="Packaging text not corroborated by nearby speech.")
                elif not gestures and not obj.get("demonstration_active") and obj.get("visible_product"):
                    obj.update(visible_product=None, uncertainty_note="No interaction observed")
                return obj
            except (ValueError, TypeError):
                if budget != num_predict:
                    raise

    return _observe


def _nearby_speech(words: Sequence[Mapping[str, Any]], t_cut: float, window_sec: float = 1.4) -> str:
    hits = [
        str(w.get("word") or "")
        for w in words
        if abs(float(w.get("start", 0.0)) - t_cut) <= window_sec
    ]
    return " ".join(hits[:14])


def _parse_observation(raw: Mapping[str, Any], t_cut: float, source_id: str, source_t: float) -> SemanticFrameObservation:
    vp = raw.get("visible_product")
    vp_str = str(vp).strip() if vp not in (None, "", "none", "None", "null") else None
    gest_raw = raw.get("gestures") or []
    gestures = tuple(str(g).strip()[:60] for g in gest_raw if str(g).strip())[:4]
    expr = str(raw.get("expression") or "neutral").strip().lower()[:32]
    demo = bool(raw.get("demonstration_active", False)) or bool(vp_str)
    action = str(raw.get("important_action") or "").strip()[:100]
    framing = str(raw.get("framing_note") or "").strip()[:120]
    conf = max(0.0, min(1.0, float(raw.get("confidence", 0.7))))
    unc = str(raw.get("uncertainty_note") or "").strip()[:120]
    prot = bool(raw.get("protected_moment_candidate", False)) or demo or expr in ("laughing", "smiling", "excited")
    return SemanticFrameObservation(
        t_cut=round(t_cut, 2),
        source_id=source_id,
        source_t=round(source_t, 2),
        visible_product=vp_str,
        gestures=gestures,
        expression=expr,
        demonstration_active=demo,
        important_action=action,
        framing_note=framing,
        protected_moment_candidate=prot,
        confidence=round(conf, 2),
        uncertainty_note=unc,
    )


def extract_semantic_frame_observations(
    video_path: str | Path,
    *,
    duration: float,
    source_map: Optional[Mapping[str, Any]] = None,
    raw_sources: Optional[Mapping[str, str]] = None,
    product_mode: bool = False,
    flip_x: bool = False,
    words: Sequence[Mapping[str, Any]] = (),
    max_frames: int = 5,
    cache_dir: Optional[str | Path] = None,
    vlm_fn: Optional[Callable[[bytes, float, str], Mapping[str, Any]]] = None,
    enable_ollama: bool = True,
    ollama_host: Optional[str] = None,
    ollama_model: Optional[str] = None,
    timeout_sec: float = 80.0,
    deduplicate_frames: Optional[bool] = None,
    cost_ledger: Optional[ExportCostLedger] = None,
) -> SemanticVisionSummary:
    """Extract bounded, cached, time-aligned semantic observations with honest unavailable fallback."""
    t0 = time.monotonic()
    vpath = Path(video_path).resolve()
    model_name = (
        "injected_vlm"
        if vlm_fn is not None
        else (ollama_model or os.getenv("OLLAMA_VLM_MODEL") or DEFAULT_OLLAMA_VLM_MODEL)
    )
    sample_times = _choose_sample_times(duration, source_map, max_frames=max_frames)

    # The standalone input is a cut master. With raw uploads, resolve only
    # trusted media IDs supplied by the router, never paths from the edit JSON.
    samples = {}
    for t_cut in sample_times:
        sid, src_t = _map_cut_to_source(t_cut, source_map)
        if raw_sources is None:
            path, seek = vpath, t_cut
        else:
            if not raw_sources.get(sid):
                return SemanticVisionSummary(
                    available=False, status="unavailable", model=model_name,
                    unavailable_reason="unresolved_source_id",
                )
            path, seek = Path(raw_sources[sid]).resolve(), src_t
        samples[t_cut] = (path, seek, sid, src_t, _nearby_speech(words, t_cut))

    # Check disk cache FIRST (zero repeat VLM compute on revisions / re-runs!)
    cache_path: Optional[Path] = None
    if cache_dir is not None and all(sample[0].is_file() for sample in samples.values()):
        cdir = Path(cache_dir).resolve()
        cdir.mkdir(parents=True, exist_ok=True)
        fingerprints = {path: _video_fingerprint(path) for path in {s[0] for s in samples.values()}}
        # Re-uploads may have new media IDs. Key by what the model sees and
        # rebind cached observations to this session's source IDs below.
        key_raw = json.dumps([SEMANTIC_VISION_VERSION, model_name, product_mode, flip_x, [
            (t, fingerprints[path], seek, hint)
            for t, (path, seek, _, _, hint) in samples.items()
        ]])
        cache_key = hashlib.sha256(key_raw.encode("utf-8")).hexdigest()[:20]
        cache_path = cdir / f"semantic_vlm_{cache_key}.json"
        if cache_path.is_file():
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                obs = tuple(
                    SemanticFrameObservation(
                        t_cut=float(o["t_cut"]),
                        source_id=samples[float(o["t_cut"])][2],
                        source_t=samples[float(o["t_cut"])][3],
                        visible_product=o.get("visible_product"),
                        gestures=tuple(o.get("gestures") or ()),
                        expression=str(o.get("expression") or "neutral"),
                        demonstration_active=bool(o.get("demonstration_active", False)),
                        important_action=str(o.get("important_action") or ""),
                        framing_note=str(o.get("framing_note") or ""),
                        protected_moment_candidate=bool(o.get("protected_moment_candidate", False)),
                        confidence=float(o.get("confidence", 0.0)),
                        uncertainty_note=str(o.get("uncertainty_note") or ""),
                    )
                    for o in (cached.get("observations") or [])
                )
                if obs:
                    return SemanticVisionSummary(
                        available=True,
                        status="cached_vlm",
                        model=str(cached.get("model") or model_name),
                        cache_hit=True,
                        observations=obs,
                        elapsed_sec=round(time.monotonic() - t0, 3),
                        frames_requested=int(cached.get("frames_requested") or len(sample_times)),
                        timed_out_frames=int(cached.get("timed_out_frames") or 0),
                        failed_frames=int(cached.get("failed_frames") or 0),
                        partial=bool(cached.get("partial", len(obs) < len(sample_times))),
                        partial_notes=tuple(str(x) for x in (cached.get("partial_notes") or ())),
                        perf_telemetry=dict(cached.get("perf_telemetry") or {}),
                    )
            except Exception:
                pass

    frame_timings: List[Dict[str, Any]] = []
    observer = vlm_fn
    if observer is None:
        if not enable_ollama:
            return SemanticVisionSummary(
                available=False,
                status="unavailable",
                model=model_name,
                unavailable_reason="vlm_disabled_by_caller",
                elapsed_sec=round(time.monotonic() - t0, 3),
            )
        observer = _default_ollama_frame_observer(
            host=ollama_host,
            model=ollama_model,
            timeout_sec=timeout_sec,
            deadline=t0 + 170,
            product_mode=product_mode,
            telemetry_sink=frame_timings,
        )

    observations: List[SemanticFrameObservation] = []
    errors: List[str] = []
    timed_out_frames = 0
    failed_frames = 0
    consecutive_timeouts = 0
    skipped_redundant = 0
    prev_sig: Optional[List[float]] = None
    prev_src_id: Optional[str] = None
    sample_items = list(samples.items())

    do_dedup = (vlm_fn is None) if deduplicate_frames is None else bool(deduplicate_frames)

    for idx, (t_cut, (path, seek, src_id, src_t, hint)) in enumerate(sample_items):
        try:
            if time.monotonic() >= t0 + 170:
                raise TimeoutError("analysis deadline")
            if path.is_file():
                if product_mode:
                    jpeg = _extract_jpeg_frame(path, seek, max_edge=640, flip_x=flip_x)
                else:
                    jpeg = _extract_jpeg_frame(path, seek)
            elif vlm_fn is not None:
                # Allow unit tests with synthetic/non-existent paths to pass injected vlm_fn cleanly
                jpeg = b"\xff\xd8\xff\xd9"
            else:
                raise FileNotFoundError("Source media is missing")

            # Selective frame analysis: skip visually redundant middle frames within the same source take
            cur_sig = _frame_visual_signature(jpeg) if (do_dedup and path.is_file()) else None
            is_middle = 0 < idx < len(sample_items) - 1
            if (
                do_dedup
                and is_middle
                and prev_src_id == src_id
                and _is_redundant_frame(prev_sig, cur_sig)
            ):
                skipped_redundant += 1
                continue
            prev_sig = cur_sig
            prev_src_id = src_id

            raw_obs = observer(jpeg, t_cut, hint)
            observations.append(_parse_observation(raw_obs, t_cut, src_id, src_t))
            consecutive_timeouts = 0
        except Exception as exc:
            failed_frames += 1
            is_timeout = isinstance(exc, TimeoutError) or "timed out" in str(exc).lower()
            if is_timeout:
                timed_out_frames += 1
                consecutive_timeouts += 1
            else:
                consecutive_timeouts = 0
            errors.append(f"t={t_cut:.2f}s:{type(exc).__name__}:{str(exc)[:80]}")
            # Bail fast if endpoint is unreachable on first frame OR after 2 consecutive timeouts
            if (not observations and isinstance(exc, (urllib.error.URLError, ConnectionError, TimeoutError))) or consecutive_timeouts >= 2:
                break

    elapsed = round(time.monotonic() - t0, 3)
    perf_telemetry = {
        "frames_skipped_redundant": skipped_redundant,
        "load_ms_total": round(sum(float(x.get("load_ms", 0.0)) for x in frame_timings), 1),
        "prompt_eval_ms_total": round(sum(float(x.get("prompt_eval_ms", 0.0)) for x in frame_timings), 1),
        "eval_ms_total": round(sum(float(x.get("eval_ms", 0.0)) for x in frame_timings), 1),
        "per_frame": frame_timings,
    }
    if not observations:
        reason = "; ".join(errors[:2]) or "vlm_returned_zero_observations"
        if cost_ledger is not None:
            cost_ledger.record(
                stage="visual_analysis",
                provider="ollama_local" if vlm_fn is None else "injected_vlm",
                model_or_op=model_name,
                actual_spend_usd=0.0,
                commercial_cost_usd=0.0,
                success=False,
                elapsed_sec=elapsed,
                units={
                    "status": "unavailable",
                    "frames_requested": len(sample_times),
                    "timed_out_frames": timed_out_frames,
                    "reason": reason[:140],
                },
            )
        return SemanticVisionSummary(
            available=False,
            status="unavailable",
            model=model_name,
            unavailable_reason=reason,
            elapsed_sec=elapsed,
            frames_requested=len(sample_times),
            timed_out_frames=timed_out_frames,
            failed_frames=failed_frames,
            partial=False,
            partial_notes=tuple(errors[:3]),
            perf_telemetry=perf_telemetry,
        )

    if product_mode:
        observations = _check_product_evidence(observations)
    is_partial = (len(observations) + skipped_redundant < len(sample_times)) or (failed_frames > 0)
    status = "injected_vlm" if vlm_fn is not None else "live_vlm"
    summary = SemanticVisionSummary(
        available=True,
        status=status,
        model=model_name,
        cache_hit=False,
        observations=tuple(observations),
        elapsed_sec=elapsed,
        frames_requested=len(sample_times),
        timed_out_frames=timed_out_frames,
        failed_frames=failed_frames,
        partial=is_partial,
        partial_notes=tuple(errors[:3]),
        perf_telemetry=perf_telemetry,
    )
    if cache_path is not None and not is_partial:
        try:
            cache_path.write_text(json.dumps(summary.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    if cost_ledger is not None:
        cost_ledger.record(
            stage="visual_analysis",
            provider="ollama_local" if vlm_fn is None else "injected_vlm",
            model_or_op=model_name,
            actual_spend_usd=0.0,
            commercial_cost_usd=round(elapsed * 0.00035, 6),
            elapsed_sec=elapsed,
            units={"frames_observed": len(observations), "cache_hit": False},
        )
    return summary


def invalidate_and_refresh_span_observations(
    existing_summary: Optional[Mapping[str, Any]],
    *,
    affected_cut_start: float,
    affected_cut_end: float,
    new_cut_start: float,
    new_cut_end: float,
    new_source_id: str,
    new_source_start: float,
    new_source_end: float,
    raw_sources: Mapping[str, str],
    words: Sequence[Mapping[str, Any]] = (),
    cache_dir: Optional[str | Path] = None,
    vlm_fn: Optional[Callable[[bytes, float, str], Mapping[str, Any]]] = None,
    enable_ollama: bool = True,
    ollama_host: Optional[str] = None,
    ollama_model: Optional[str] = None,
    timeout_sec: float = 12.0,
    product_mode: bool = False,
    flip_x: bool = False,
    cost_ledger: Optional[ExportCostLedger] = None,
) -> Dict[str, Any]:
    """Invalidate ONLY observations inside a replaced span, shift later observations by delta,
    and selectively refresh the restored span from its trusted raw_sources path."""
    prev_dict = dict(existing_summary) if isinstance(existing_summary, Mapping) else {}
    prev_obs = list(prev_dict.get("observations") or [])
    delta = (new_cut_end - new_cut_start) - (affected_cut_end - affected_cut_start)

    kept_obs: List[Dict[str, Any]] = []
    invalidated_count = 0
    for item in prev_obs:
        if not isinstance(item, Mapping):
            continue
        t_cut = float(item.get("t_cut", 0.0))
        if affected_cut_start - 0.01 <= t_cut <= affected_cut_end + 0.01:
            invalidated_count += 1
            continue
        copy_item = dict(item)
        if t_cut > affected_cut_end + 0.01 and abs(delta) > 1e-6:
            copy_item["t_cut"] = round(max(0.0, t_cut + delta), 3)
        kept_obs.append(copy_item)

    span_dur = max(0.0, new_cut_end - new_cut_start)
    refreshed_obs: List[Dict[str, Any]] = []
    refresh_status = "invalidated_only"
    refresh_reason = ""
    src_path = raw_sources.get(new_source_id)
    if src_path and span_dur > 0.05 and (vlm_fn is not None or enable_ollama):
        span_map = {
            "spans": [
                {
                    "cut_start": 0.0,
                    "cut_end": round(span_dur, 3),
                    "source_id": new_source_id,
                    "source_start": round(new_source_start, 3),
                    "source_end": round(new_source_end, 3),
                }
            ]
        }
        # Localize word hints to [0 .. span_dur] for this span only
        span_words = [
            {
                "word": str(w.get("word") or ""),
                "start": max(0.0, float(w.get("start", 0.0)) - new_cut_start),
                "end": max(0.0, float(w.get("end", 0.0)) - new_cut_start),
            }
            for w in words
            if isinstance(w, Mapping)
            and float(w.get("end", 0.0)) >= new_cut_start
            and float(w.get("start", 0.0)) <= new_cut_end
        ]
        refreshed = extract_semantic_frame_observations(
            src_path,
            duration=span_dur,
            source_map=span_map,
            product_mode=product_mode,
            flip_x=flip_x,
            raw_sources={new_source_id: src_path},
            words=span_words,
            max_frames=1,
            cache_dir=cache_dir,
            vlm_fn=vlm_fn,
            enable_ollama=enable_ollama,
            ollama_host=ollama_host,
            ollama_model=ollama_model,
            timeout_sec=timeout_sec,
            cost_ledger=cost_ledger,
        )
        if refreshed.available and refreshed.observations:
            refresh_status = refreshed.status
            for o in refreshed.observations:
                od = asdict(o)
                od["t_cut"] = round(new_cut_start + float(o.t_cut), 3)
                od["gestures"] = list(o.gestures)
                refreshed_obs.append(od)
        else:
            refresh_status = "unavailable"
            refresh_reason = refreshed.unavailable_reason

    merged = sorted(kept_obs + refreshed_obs, key=lambda o: float(o.get("t_cut", 0.0)))
    out = dict(prev_dict)
    out["version"] = SEMANTIC_VISION_VERSION
    out["observations"] = merged
    out["available"] = bool(merged)
    out["invalidated_count"] = invalidated_count
    out["refreshed_count"] = len(refreshed_obs)
    if refreshed_obs:
        out["status"] = refresh_status
        out["unavailable_reason"] = ""
    elif not merged:
        out["status"] = "unavailable"
        out["unavailable_reason"] = refresh_reason or "span_observations_invalidated"
    else:
        out["status"] = str(prev_dict.get("status") or "partial_cached")
        if refresh_reason:
            out["partial"] = True
            notes = list(prev_dict.get("partial_notes") or [])
            notes.append(f"restored_span:{refresh_reason}")
            out["partial_notes"] = notes[-4:]
    return out


__all__ = [
    "DEFAULT_OLLAMA_HOST",
    "DEFAULT_OLLAMA_VLM_MODEL",
    "SEMANTIC_VISION_VERSION",
    "SemanticFrameObservation",
    "SemanticVisionSummary",
    "extract_semantic_frame_observations",
    "invalidate_and_refresh_span_observations",
]
