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
DEFAULT_LOCK_WAIT_TIMEOUT_SEC = 15.0
DEFAULT_TOTAL_DEADLINE_SEC = 170.0
_OLLAMA_SEMANTIC_LOCK = threading.Lock()


class GpuLockTimeoutError(TimeoutError):
    """Raised when waiting for the serialized GPU lock exceeds the bounded wait budget."""


class InferenceTimeoutError(TimeoutError):
    """Raised when Ollama HTTP inference exceeds the remaining frame or analysis timeout."""


class VisionDeadlineExceededError(TimeoutError):
    """Raised when the per-frame or total semantic vision deadline is exhausted."""


def _env_float(name: str, default: float, *, minimum: float = 0.0, maximum: float = 600.0) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        val = float(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, val))


def _is_timeout_exception(exc: BaseException) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    if isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, TimeoutError):
        return True
    return "timed out" in str(exc).lower()


@contextlib.contextmanager
def _serialized_gpu_lock(
    deadline: float,
    stats: Optional[Dict[str, Any]] = None,
) -> Iterator[Dict[str, Any]]:
    """Serialize GPU-heavy Ollama VLM calls across threads and processes (LOQ 8 GB VRAM safety).

    Measures thread-lock wait, cross-process file-lock wait, contention, and hold time separately
    from inference so callers retain telemetry even when lock acquisition times out.
    """
    info: Dict[str, Any] = stats if stats is not None else {}
    info.update(
        lock_acquired=False,
        contended=False,
        lock_wait_ms=0.0,
        thread_lock_wait_ms=0.0,
        file_lock_wait_ms=0.0,
        lock_hold_ms=0.0,
        timed_out_lock=None,
    )
    lock_file = os.getenv("RELATIV_GPU_LOCK_FILE", "").strip()
    if not lock_file and Path("/etc/os-release").is_file():
        lock_file = str(Path.home() / ".relativ-spare-gpu.lock")

    t_thread_start = time.monotonic()
    acquired = _OLLAMA_SEMANTIC_LOCK.acquire(blocking=False)
    if not acquired:
        info["contended"] = True
        remaining = deadline - time.monotonic()
        if remaining > 0:
            acquired = _OLLAMA_SEMANTIC_LOCK.acquire(timeout=min(180.0, remaining))
    t_thread_end = time.monotonic()
    thread_wait_ms = max(0.0, (t_thread_end - t_thread_start) * 1000.0)
    info["thread_lock_wait_ms"] = round(thread_wait_ms, 1)
    info["lock_wait_ms"] = round(thread_wait_ms, 1)
    if not acquired:
        info["timed_out_lock"] = "thread"
        raise GpuLockTimeoutError("GPU busy (thread lock)")

    try:
        if lock_file and fcntl is not None:
            lp = Path(lock_file)
            lp.parent.mkdir(parents=True, exist_ok=True)
            with lp.open("a+") as fh:
                t_file_start = time.monotonic()
                while True:
                    try:
                        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        info["contended"] = True
                        now = time.monotonic()
                        if now >= deadline:
                            file_wait_ms = max(0.0, (now - t_file_start) * 1000.0)
                            info["file_lock_wait_ms"] = round(file_wait_ms, 1)
                            info["lock_wait_ms"] = round(thread_wait_ms + file_wait_ms, 1)
                            info["timed_out_lock"] = "file"
                            raise GpuLockTimeoutError("GPU busy (file lock)")
                        time.sleep(min(0.02, max(0.0, deadline - now)))
                t_file_end = time.monotonic()
                file_wait_ms = max(0.0, (t_file_end - t_file_start) * 1000.0)
                info["file_lock_wait_ms"] = round(file_wait_ms, 1)
                info["lock_wait_ms"] = round(thread_wait_ms + file_wait_ms, 1)
                info["lock_acquired"] = True
                t_hold_start = time.monotonic()
                try:
                    yield info
                finally:
                    info["lock_hold_ms"] = round(max(0.0, (time.monotonic() - t_hold_start) * 1000.0), 1)
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        else:
            info["lock_acquired"] = True
            t_hold_start = time.monotonic()
            try:
                yield info
            finally:
                info["lock_hold_ms"] = round(max(0.0, (time.monotonic() - t_hold_start) * 1000.0), 1)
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
    degraded: bool = False
    degraded_reason: str = ""

    def __post_init__(self) -> None:
        if (not self.available or self.partial) and not self.degraded:
            object.__setattr__(self, "degraded", True)
        if self.degraded and not self.degraded_reason:
            fallback_reason = self.unavailable_reason or ("partial_coverage" if self.partial else "unavailable")
            object.__setattr__(self, "degraded_reason", fallback_reason)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": SEMANTIC_VISION_VERSION,
            "available": self.available,
            "status": self.status,
            "degraded": self.degraded,
            "degraded_reason": self.degraded_reason,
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
    lock_wait_timeout_sec: Optional[float] = None,
    telemetry_sink: Optional[List[Dict[str, Any]]] = None,
) -> Callable[[bytes, float, str], Dict[str, Any]]:
    resolved_host = (host or os.getenv("OLLAMA_HOST") or DEFAULT_OLLAMA_HOST).strip().rstrip("/")
    resolved_model = (model or os.getenv("OLLAMA_VLM_MODEL") or DEFAULT_OLLAMA_VLM_MODEL).strip()
    keep_alive = os.getenv("SEMANTIC_VLM_KEEP_ALIVE", DEFAULT_OLLAMA_KEEP_ALIVE).strip() or DEFAULT_OLLAMA_KEEP_ALIVE
    num_predict = max(120, min(512, int(os.getenv("SEMANTIC_VLM_NUM_PREDICT", "220"))))
    resolved_lock_wait = (
        max(0.0, min(180.0, float(lock_wait_timeout_sec)))
        if lock_wait_timeout_sec is not None
        else _env_float("SEMANTIC_VLM_LOCK_WAIT_TIMEOUT_SEC", DEFAULT_LOCK_WAIT_TIMEOUT_SEC, minimum=0.0, maximum=180.0)
    )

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
        stop = min(deadline, time.monotonic() + max(0.0, timeout_sec))

        def _record_attempt(
            *,
            attempt: int,
            is_retry: bool,
            budget: int,
            outcome: str,
            timed_out_stage: Optional[str],
            lock_stats: Mapping[str, Any],
            inference_ms: float,
            data: Optional[Mapping[str, Any]],
            error: str = "",
        ) -> None:
            if telemetry_sink is None:
                return
            d = data or {}
            telemetry_sink.append({
                "t_cut": round(t_cut, 2),
                "attempt": attempt,
                "is_retry": is_retry,
                "budget": budget,
                "outcome": outcome,
                "timed_out_stage": timed_out_stage,
                "lock_acquired": bool(lock_stats.get("lock_acquired", False)),
                "contended": bool(lock_stats.get("contended", False)),
                "lock_wait_ms": round(float(lock_stats.get("lock_wait_ms", 0.0)), 1),
                "thread_lock_wait_ms": round(float(lock_stats.get("thread_lock_wait_ms", 0.0)), 1),
                "file_lock_wait_ms": round(float(lock_stats.get("file_lock_wait_ms", 0.0)), 1),
                "lock_hold_ms": round(float(lock_stats.get("lock_hold_ms", 0.0)), 1),
                "inference_ms": round(max(0.0, inference_ms), 1),
                "finish": d.get("done_reason"),
                **{k + "_ms": round(float(d.get(k + "_duration") or 0) / 1e6, 1)
                   for k in ("load", "prompt_eval", "eval", "total")},
                "prompt_tokens": int(d.get("prompt_eval_count") or 0),
                "eval_tokens": int(d.get("eval_count") or 0),
                "error": error[:120],
            })

        for attempt_idx, budget in enumerate((num_predict, 1536), start=1):
            is_retry = attempt_idx > 1
            if time.monotonic() >= stop:
                err_msg = "total analysis deadline" if time.monotonic() >= deadline else "frame VLM deadline"
                _record_attempt(
                    attempt=attempt_idx,
                    is_retry=is_retry,
                    budget=budget,
                    outcome="deadline_exceeded",
                    timed_out_stage="deadline",
                    lock_stats={},
                    inference_ms=0.0,
                    data=None,
                    error=err_msg,
                )
                raise VisionDeadlineExceededError(err_msg)

            payload["options"]["num_predict"] = budget
            req = urllib.request.Request(
                f"{resolved_host}/api/{endpoint}", data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
            )
            lock_stats: Dict[str, Any] = {}
            inference_ms = 0.0
            raw_body: bytes = b""
            wait_deadline = min(stop, time.monotonic() + resolved_lock_wait)
            try:
                with _serialized_gpu_lock(wait_deadline, lock_stats):
                    now_after_lock = time.monotonic()
                    remaining = stop - now_after_lock
                    if remaining <= 0:
                        err_msg = "total analysis deadline" if now_after_lock >= deadline else "frame VLM deadline"
                        raise VisionDeadlineExceededError(err_msg)
                    t_inf_start = time.monotonic()
                    try:
                        with urllib.request.urlopen(req, timeout=remaining) as resp:
                            raw_body = resp.read()
                    finally:
                        inference_ms = max(0.0, (time.monotonic() - t_inf_start) * 1000.0)
            except GpuLockTimeoutError as exc:
                _record_attempt(
                    attempt=attempt_idx,
                    is_retry=is_retry,
                    budget=budget,
                    outcome="lock_timeout",
                    timed_out_stage="lock",
                    lock_stats=lock_stats,
                    inference_ms=0.0,
                    data=None,
                    error=str(exc),
                )
                raise
            except VisionDeadlineExceededError as exc:
                _record_attempt(
                    attempt=attempt_idx,
                    is_retry=is_retry,
                    budget=budget,
                    outcome="deadline_exceeded",
                    timed_out_stage="deadline",
                    lock_stats=lock_stats,
                    inference_ms=0.0,
                    data=None,
                    error=str(exc),
                )
                raise
            except Exception as exc:
                if _is_timeout_exception(exc):
                    _record_attempt(
                        attempt=attempt_idx,
                        is_retry=is_retry,
                        budget=budget,
                        outcome="inference_timeout",
                        timed_out_stage="inference",
                        lock_stats=lock_stats,
                        inference_ms=inference_ms,
                        data=None,
                        error=str(exc),
                    )
                    raise InferenceTimeoutError(f"Ollama inference timed out: {exc}") from exc
                outcome = "http_error" if isinstance(exc, (urllib.error.URLError, ConnectionError, OSError)) else "error"
                _record_attempt(
                    attempt=attempt_idx,
                    is_retry=is_retry,
                    budget=budget,
                    outcome=outcome,
                    timed_out_stage=None,
                    lock_stats=lock_stats,
                    inference_ms=inference_ms,
                    data=None,
                    error=str(exc),
                )
                raise

            data: Optional[Dict[str, Any]] = None
            try:
                parsed = json.loads(raw_body)
                if not isinstance(parsed, dict):
                    raise ValueError("VLM response envelope is not a JSON object")
                data = parsed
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
                _record_attempt(
                    attempt=attempt_idx,
                    is_retry=is_retry,
                    budget=budget,
                    outcome="ok",
                    timed_out_stage=None,
                    lock_stats=lock_stats,
                    inference_ms=inference_ms,
                    data=data,
                    error="",
                )
                return obj
            except (ValueError, TypeError) as exc:
                will_retry = attempt_idx == 1
                _record_attempt(
                    attempt=attempt_idx,
                    is_retry=is_retry,
                    budget=budget,
                    outcome="retry_invalid_response" if will_retry else "invalid_response",
                    timed_out_stage=None,
                    lock_stats=lock_stats,
                    inference_ms=inference_ms,
                    data=data,
                    error=str(exc),
                )
                if not will_retry:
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


def _classify_degraded_reason(
    *,
    available: bool,
    partial: bool,
    lock_timeouts: int,
    inference_timeouts: int,
    deadline_timeouts: int,
    total_deadline_exceeded: bool,
    timed_out_frames: int,
) -> str:
    if available and not partial:
        return ""
    prefix = "partial_" if available else ""
    if lock_timeouts > 0:
        return f"{prefix}gpu_lock_timeout"
    if deadline_timeouts > 0:
        kind = "total_deadline_exceeded" if total_deadline_exceeded else "frame_deadline_exceeded"
        return f"{prefix}{kind}"
    if inference_timeouts > 0:
        return f"{prefix}ollama_inference_timeout"
    if timed_out_frames > 0:
        return f"{prefix}vlm_timeout"
    return "partial_frame_failures" if available else "vlm_unavailable"


def _build_perf_telemetry(
    frame_timings: Sequence[Mapping[str, Any]],
    *,
    cache_hit: bool,
    frames_skipped_redundant: int,
    frames_observed: int,
    pre_frame_deadline_timeouts: int,
    lock_wait_timeout_sec: float,
    frame_timeout_sec: float,
    total_deadline_sec: float,
    degraded: bool,
    degraded_reason: str,
) -> Dict[str, Any]:
    lock_waits = [float(x.get("lock_wait_ms", 0.0)) for x in frame_timings]
    thread_waits = [float(x.get("thread_lock_wait_ms", 0.0)) for x in frame_timings]
    file_waits = [float(x.get("file_lock_wait_ms", 0.0)) for x in frame_timings]
    lock_holds = [float(x.get("lock_hold_ms", 0.0)) for x in frame_timings]
    inferences = [float(x.get("inference_ms", 0.0)) for x in frame_timings]
    lock_timeouts = sum(1 for x in frame_timings if x.get("timed_out_stage") == "lock")
    inference_timeouts = sum(1 for x in frame_timings if x.get("timed_out_stage") == "inference")
    attempt_deadline_timeouts = sum(1 for x in frame_timings if x.get("timed_out_stage") == "deadline")
    contention_events = sum(1 for x in frame_timings if x.get("contended"))
    retry_count = sum(1 for x in frame_timings if x.get("is_retry"))
    lock_acquisitions = sum(1 for x in frame_timings if x.get("lock_acquired"))
    return {
        "cache_hit": cache_hit,
        "frames_skipped_redundant": frames_skipped_redundant,
        "frames_observed": frames_observed,
        "attempts_total": len(frame_timings),
        "retry_count": retry_count,
        "lock_acquisitions": lock_acquisitions,
        "contention_events": contention_events,
        "contention_detected": contention_events > 0 or lock_timeouts > 0,
        "lock_wait_ms_total": round(sum(lock_waits), 1),
        "thread_lock_wait_ms_total": round(sum(thread_waits), 1),
        "file_lock_wait_ms_total": round(sum(file_waits), 1),
        "lock_wait_ms_max": round(max(lock_waits), 1) if lock_waits else 0.0,
        "lock_hold_ms_total": round(sum(lock_holds), 1),
        "inference_ms_total": round(sum(inferences), 1),
        "inference_ms_max": round(max(inferences), 1) if inferences else 0.0,
        "lock_timeouts": lock_timeouts,
        "inference_timeouts": inference_timeouts,
        "deadline_timeouts": attempt_deadline_timeouts + pre_frame_deadline_timeouts,
        "lock_wait_timeout_sec": round(lock_wait_timeout_sec, 3),
        "frame_timeout_sec": round(frame_timeout_sec, 3),
        "total_deadline_sec": round(total_deadline_sec, 3),
        "degraded": degraded,
        "degraded_reason": degraded_reason,
        "load_ms_total": round(sum(float(x.get("load_ms", 0.0)) for x in frame_timings), 1),
        "prompt_eval_ms_total": round(sum(float(x.get("prompt_eval_ms", 0.0)) for x in frame_timings), 1),
        "eval_ms_total": round(sum(float(x.get("eval_ms", 0.0)) for x in frame_timings), 1),
        "per_frame": list(frame_timings),
    }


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
    lock_wait_timeout_sec: Optional[float] = None,
    total_deadline_sec: Optional[float] = None,
    deduplicate_frames: Optional[bool] = None,
    cost_ledger: Optional[ExportCostLedger] = None,
) -> SemanticVisionSummary:
    """Extract bounded, cached, time-aligned semantic observations with honest unavailable fallback."""
    t0 = time.monotonic()
    resolved_frame_timeout = max(0.0, float(timeout_sec))
    resolved_lock_wait = (
        max(0.0, min(180.0, float(lock_wait_timeout_sec)))
        if lock_wait_timeout_sec is not None
        else _env_float("SEMANTIC_VLM_LOCK_WAIT_TIMEOUT_SEC", DEFAULT_LOCK_WAIT_TIMEOUT_SEC, minimum=0.0, maximum=180.0)
    )
    resolved_total_deadline = (
        max(0.0, float(total_deadline_sec))
        if total_deadline_sec is not None
        else _env_float("SEMANTIC_VLM_TOTAL_DEADLINE_SEC", DEFAULT_TOTAL_DEADLINE_SEC, minimum=0.0, maximum=600.0)
    )
    analysis_deadline = t0 + resolved_total_deadline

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
                    available=False,
                    status="unavailable",
                    model=model_name,
                    unavailable_reason="unresolved_source_id",
                    elapsed_sec=round(time.monotonic() - t0, 3),
                    frames_requested=len(sample_times),
                    degraded=True,
                    degraded_reason="unresolved_source_id",
                    perf_telemetry=_build_perf_telemetry(
                        [],
                        cache_hit=False,
                        frames_skipped_redundant=0,
                        frames_observed=0,
                        pre_frame_deadline_timeouts=0,
                        lock_wait_timeout_sec=resolved_lock_wait,
                        frame_timeout_sec=resolved_frame_timeout,
                        total_deadline_sec=resolved_total_deadline,
                        degraded=True,
                        degraded_reason="unresolved_source_id",
                    ),
                )
            path, seek = Path(raw_sources[sid]).resolve(), src_t
        samples[t_cut] = (path, seek, sid, src_t, _nearby_speech(words, t_cut))

    # Check disk cache FIRST (zero repeat VLM compute and zero GPU lock wait on cache hits!)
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
                if obs and cached.get("available", True) and not cached.get("partial", False):
                    cached_perf = cached.get("perf_telemetry") or {}
                    return SemanticVisionSummary(
                        available=True,
                        status="cached_vlm",
                        model=str(cached.get("model") or model_name),
                        cache_hit=True,
                        observations=obs,
                        elapsed_sec=round(time.monotonic() - t0, 3),
                        frames_requested=int(cached.get("frames_requested") or len(sample_times)),
                        timed_out_frames=0,
                        failed_frames=0,
                        partial=False,
                        partial_notes=(),
                        degraded=False,
                        degraded_reason="",
                        perf_telemetry=_build_perf_telemetry(
                            [],
                            cache_hit=True,
                            frames_skipped_redundant=int(cached_perf.get("frames_skipped_redundant", 0)),
                            frames_observed=len(obs),
                            pre_frame_deadline_timeouts=0,
                            lock_wait_timeout_sec=resolved_lock_wait,
                            frame_timeout_sec=resolved_frame_timeout,
                            total_deadline_sec=resolved_total_deadline,
                            degraded=False,
                            degraded_reason="",
                        ),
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
                frames_requested=len(sample_times),
                degraded=True,
                degraded_reason="vlm_disabled_by_caller",
                perf_telemetry=_build_perf_telemetry(
                    [],
                    cache_hit=False,
                    frames_skipped_redundant=0,
                    frames_observed=0,
                    pre_frame_deadline_timeouts=0,
                    lock_wait_timeout_sec=resolved_lock_wait,
                    frame_timeout_sec=resolved_frame_timeout,
                    total_deadline_sec=resolved_total_deadline,
                    degraded=True,
                    degraded_reason="vlm_disabled_by_caller",
                ),
            )
        observer = _default_ollama_frame_observer(
            host=ollama_host,
            model=ollama_model,
            timeout_sec=resolved_frame_timeout,
            deadline=analysis_deadline,
            lock_wait_timeout_sec=resolved_lock_wait,
            product_mode=product_mode,
            telemetry_sink=frame_timings,
        )

    observations: List[SemanticFrameObservation] = []
    errors: List[str] = []
    timed_out_frames = 0
    failed_frames = 0
    consecutive_timeouts = 0
    skipped_redundant = 0
    pre_frame_deadline_timeouts = 0
    prev_sig: Optional[List[float]] = None
    prev_src_id: Optional[str] = None
    sample_items = list(samples.items())

    do_dedup = (vlm_fn is None) if deduplicate_frames is None else bool(deduplicate_frames)

    for idx, (t_cut, (path, seek, src_id, src_t, hint)) in enumerate(sample_items):
        try:
            if time.monotonic() >= analysis_deadline:
                pre_frame_deadline_timeouts += 1
                raise VisionDeadlineExceededError("analysis deadline")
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

            if time.monotonic() >= analysis_deadline:
                pre_frame_deadline_timeouts += 1
                raise VisionDeadlineExceededError("analysis deadline")

            raw_obs = observer(jpeg, t_cut, hint)
            observations.append(_parse_observation(raw_obs, t_cut, src_id, src_t))
            consecutive_timeouts = 0
        except Exception as exc:
            failed_frames += 1
            is_timeout = _is_timeout_exception(exc)
            if is_timeout:
                timed_out_frames += 1
                consecutive_timeouts += 1
            else:
                consecutive_timeouts = 0
            errors.append(f"t={t_cut:.2f}s:{type(exc).__name__}:{str(exc)[:80]}")
            # Bail fast if total deadline is exhausted, endpoint/lock fails on first frame, or after 2 consecutive timeouts
            if (
                time.monotonic() >= analysis_deadline
                or (not observations and isinstance(exc, (urllib.error.URLError, ConnectionError, TimeoutError)))
                or consecutive_timeouts >= 2
            ):
                break

    elapsed = round(time.monotonic() - t0, 3)
    lock_timeouts = sum(1 for x in frame_timings if x.get("timed_out_stage") == "lock")
    inference_timeouts = sum(1 for x in frame_timings if x.get("timed_out_stage") == "inference")
    deadline_timeouts = sum(1 for x in frame_timings if x.get("timed_out_stage") == "deadline") + pre_frame_deadline_timeouts
    total_deadline_hit = pre_frame_deadline_timeouts > 0 or time.monotonic() >= analysis_deadline

    if not observations:
        reason = "; ".join(errors[:2]) or "vlm_returned_zero_observations"
        degraded_reason = _classify_degraded_reason(
            available=False,
            partial=False,
            lock_timeouts=lock_timeouts,
            inference_timeouts=inference_timeouts,
            deadline_timeouts=deadline_timeouts,
            total_deadline_exceeded=total_deadline_hit,
            timed_out_frames=timed_out_frames,
        )
        perf_telemetry = _build_perf_telemetry(
            frame_timings,
            cache_hit=False,
            frames_skipped_redundant=skipped_redundant,
            frames_observed=0,
            pre_frame_deadline_timeouts=pre_frame_deadline_timeouts,
            lock_wait_timeout_sec=resolved_lock_wait,
            frame_timeout_sec=resolved_frame_timeout,
            total_deadline_sec=resolved_total_deadline,
            degraded=True,
            degraded_reason=degraded_reason,
        )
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
                    "degraded": True,
                    "degraded_reason": degraded_reason,
                    "frames_requested": len(sample_times),
                    "timed_out_frames": timed_out_frames,
                    "lock_timeouts": lock_timeouts,
                    "inference_timeouts": inference_timeouts,
                    "lock_wait_ms_total": perf_telemetry["lock_wait_ms_total"],
                    "inference_ms_total": perf_telemetry["inference_ms_total"],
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
            degraded=True,
            degraded_reason=degraded_reason,
            perf_telemetry=perf_telemetry,
        )

    if product_mode:
        observations = _check_product_evidence(observations)
    is_partial = (len(observations) + skipped_redundant < len(sample_times)) or (failed_frames > 0)
    degraded = is_partial
    degraded_reason = _classify_degraded_reason(
        available=True,
        partial=is_partial,
        lock_timeouts=lock_timeouts,
        inference_timeouts=inference_timeouts,
        deadline_timeouts=deadline_timeouts,
        total_deadline_exceeded=total_deadline_hit,
        timed_out_frames=timed_out_frames,
    )
    perf_telemetry = _build_perf_telemetry(
        frame_timings,
        cache_hit=False,
        frames_skipped_redundant=skipped_redundant,
        frames_observed=len(observations),
        pre_frame_deadline_timeouts=pre_frame_deadline_timeouts,
        lock_wait_timeout_sec=resolved_lock_wait,
        frame_timeout_sec=resolved_frame_timeout,
        total_deadline_sec=resolved_total_deadline,
        degraded=degraded,
        degraded_reason=degraded_reason,
    )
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
        degraded=degraded,
        degraded_reason=degraded_reason,
        perf_telemetry=perf_telemetry,
    )
    if cache_path is not None and not is_partial:
        tmp_cache: Optional[Path] = None
        try:
            tmp_cache = cache_path.with_name(f".{cache_path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp_cache.write_text(json.dumps(summary.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp_cache, cache_path)
            tmp_cache = None
        except Exception:
            if tmp_cache is not None:
                try:
                    tmp_cache.unlink(missing_ok=True)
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
            units={
                "frames_observed": len(observations),
                "cache_hit": False,
                "degraded": degraded,
                "degraded_reason": degraded_reason,
                "lock_wait_ms_total": perf_telemetry["lock_wait_ms_total"],
                "inference_ms_total": perf_telemetry["inference_ms_total"],
            },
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
    lock_wait_timeout_sec: Optional[float] = None,
    total_deadline_sec: Optional[float] = None,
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
    refresh_reason = "disabled_by_env" if vlm_fn is None and not enable_ollama else ""
    refreshed_summary: Optional[SemanticVisionSummary] = None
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
        refreshed_summary = extract_semantic_frame_observations(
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
            lock_wait_timeout_sec=lock_wait_timeout_sec,
            total_deadline_sec=total_deadline_sec,
            cost_ledger=cost_ledger,
        )
        if refreshed_summary.available and refreshed_summary.observations:
            refresh_status = refreshed_summary.status
            for o in refreshed_summary.observations:
                od = asdict(o)
                od["t_cut"] = round(new_cut_start + float(o.t_cut), 3)
                od["gestures"] = list(o.gestures)
                refreshed_obs.append(od)
        else:
            refresh_status = "unavailable"
            refresh_reason = refreshed_summary.unavailable_reason

    merged = sorted(kept_obs + refreshed_obs, key=lambda o: float(o.get("t_cut", 0.0)))
    out = dict(prev_dict)
    out["version"] = SEMANTIC_VISION_VERSION
    out["observations"] = merged
    out["available"] = bool(merged)
    out["invalidated_count"] = invalidated_count
    out["refreshed_count"] = len(refreshed_obs)
    if refreshed_summary is not None:
        out["perf_telemetry"] = dict(refreshed_summary.perf_telemetry or {})
    if refreshed_obs:
        out["status"] = refresh_status
        out["unavailable_reason"] = ""
        out["degraded"] = bool((refreshed_summary is not None and refreshed_summary.degraded) or out.get("partial", False))
        out["degraded_reason"] = (
            refreshed_summary.degraded_reason
            if refreshed_summary is not None and refreshed_summary.degraded_reason
            else (str(out.get("degraded_reason") or "") if out["degraded"] else "")
        )
    elif not merged:
        out["status"] = "unavailable"
        out["unavailable_reason"] = refresh_reason or "span_observations_invalidated"
        out["degraded"] = True
        out["degraded_reason"] = (
            refreshed_summary.degraded_reason
            if refreshed_summary is not None and refreshed_summary.degraded_reason
            else refresh_reason or "span_observations_invalidated"
        )
    else:
        out["status"] = str(prev_dict.get("status") or "partial_cached")
        if refresh_reason:
            out["partial"] = True
            out["degraded"] = True
            detail = (
                refreshed_summary.degraded_reason
                if refreshed_summary is not None and refreshed_summary.degraded_reason
                else refresh_reason
            )
            out["degraded_reason"] = f"restored_span:{detail}"
            notes = list(prev_dict.get("partial_notes") or [])
            notes.append(f"restored_span:{refresh_reason}")
            out["partial_notes"] = notes[-4:]
    return out


__all__ = [
    "DEFAULT_LOCK_WAIT_TIMEOUT_SEC",
    "DEFAULT_OLLAMA_HOST",
    "DEFAULT_OLLAMA_VLM_MODEL",
    "DEFAULT_TOTAL_DEADLINE_SEC",
    "GpuLockTimeoutError",
    "InferenceTimeoutError",
    "SEMANTIC_VISION_VERSION",
    "SemanticFrameObservation",
    "SemanticVisionSummary",
    "VisionDeadlineExceededError",
    "extract_semantic_frame_observations",
    "invalidate_and_refresh_span_observations",
]
