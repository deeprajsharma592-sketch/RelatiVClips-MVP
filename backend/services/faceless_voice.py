"""Multi-language voice resolution for RelatiV Edits Faceless videos.

Resolution priority:
1. Creator uploaded audio (``recording``) — $0, highest authenticity.
2. OpenRouter ``heygen/heygen-voice-1-turbo:free`` — primary $0 beta TTS.
3. OpenRouter ``inworld/inworld-tts-2-flash-realtime:free`` — $0 low-latency fallback.
4. ``edge-tts`` (with native ``WordBoundary`` ms timings) — offline/rate-limit safety fallback.
"""

from __future__ import annotations

import base64
import json
import os
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

OPENROUTER_HEYGEN_MODEL = "heygen/heygen-voice-1-turbo:free"
OPENROUTER_INWORLD_MODEL = "inworld/inworld-tts-2-flash-realtime:free"
DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

LANGUAGE_SPECS: dict[str, dict[str, Any]] = {
    "en": {
        "label": "English",
        "edge_voice": "en-US-AndrewMultilingualNeural",
        "heygen_voice": "bram",
        "fonts": ["Inter", "Playfair Display"],
        "rtl": False,
    },
    "hi": {
        "label": "Hindi (Devanagari)",
        "edge_voice": "hi-IN-MadhurNeural",
        "heygen_voice": "bram",
        "fonts": ["Noto Sans Devanagari", "Inter"],
        "rtl": False,
    },
    "hi-en": {
        "label": "Hinglish",
        "edge_voice": "en-IN-PrabhatNeural",
        "heygen_voice": "bram",
        "fonts": ["Inter", "Noto Sans Devanagari"],
        "rtl": False,
    },
    "es": {
        "label": "Spanish",
        "edge_voice": "es-ES-AlvaroNeural",
        "heygen_voice": "bram",
        "fonts": ["Inter", "Playfair Display"],
        "rtl": False,
    },
    "fr": {
        "label": "French",
        "edge_voice": "fr-FR-HenriNeural",
        "heygen_voice": "bram",
        "fonts": ["Inter", "Playfair Display"],
        "rtl": False,
    },
    "pt": {
        "label": "Portuguese",
        "edge_voice": "pt-BR-AntonioNeural",
        "heygen_voice": "bram",
        "fonts": ["Inter", "Playfair Display"],
        "rtl": False,
    },
    "de": {
        "label": "German",
        "edge_voice": "de-DE-ConradNeural",
        "heygen_voice": "bram",
        "fonts": ["Inter", "Playfair Display"],
        "rtl": False,
    },
    "ar": {
        "label": "Arabic",
        "edge_voice": "ar-SA-HamedNeural",
        "heygen_voice": "bram",
        "fonts": ["Noto Sans Arabic", "Inter"],
        "rtl": True,
    },
    "ja": {
        "label": "Japanese",
        "edge_voice": "ja-JP-KeitaNeural",
        "heygen_voice": "bram",
        "fonts": ["Noto Sans JP", "Inter"],
        "rtl": False,
    },
}


@dataclass(frozen=True)
class VoiceSynthesisResult:
    audio_path: str
    provider: str
    model: str
    language: str
    word_timings: list[dict[str, Any]]
    duration_s: float
    fallback_reasons: list[str]

    def as_dict(self) -> dict[str, Any]:
        return {
            "audio_path": self.audio_path,
            "provider": self.provider,
            "model": self.model,
            "language": self.language,
            "word_timings": self.word_timings,
            "duration_s": self.duration_s,
            "fallback_reasons": self.fallback_reasons,
        }


def normalize_language(language: str | None) -> str:
    code = (language or "en").strip().lower().replace("_", "-")
    return code if code in LANGUAGE_SPECS else "en"


def language_font_stack(language: str | None) -> dict[str, Any]:
    code = normalize_language(language)
    spec = LANGUAGE_SPECS[code]
    return {"language": code, "fonts": list(spec["fonts"]), "rtl": bool(spec["rtl"])}


def estimate_word_timings(script: str, duration_s: float) -> list[dict[str, Any]]:
    """Fallback proportional word timings when only raw audio duration is known."""
    tokens = [tok for tok in (script or "").split() if tok.strip()]
    if not tokens:
        return []
    total = max(0.5, float(duration_s))
    weights = [max(1, len(tok.strip(".,!?;:\"'"))) for tok in tokens]
    weight_sum = sum(weights)
    cursor = 0.0
    out: list[dict[str, Any]] = []
    for idx, (tok, w) in enumerate(zip(tokens, weights)):
        span = (w / weight_sum) * total
        end = total if idx == len(tokens) - 1 else min(total, cursor + span)
        out.append({"id": f"w_{idx}", "w": tok, "t0": round(cursor, 4), "t1": round(max(cursor + 0.05, end), 4)})
        cursor = end
    return out


def _write_pcm_wav(pcm_bytes: bytes, dest: Path, sample_rate: int = 44100) -> float:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return len(pcm_bytes) / float(sample_rate * 2)


def _call_openrouter_tts(
    *,
    model: str,
    text: str,
    voice: str,
    api_key: str,
    base_url: str,
    timeout: float = 45.0,
) -> bytes:
    import httpx

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "input": text,
        "voice": voice,
        "response_format": "pcm",
    }
    url = base_url.rstrip("/") + "/audio/speech"
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(url, headers=headers, json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"OpenRouter TTS {model} HTTP {resp.status_code}: {resp.text[:240]}")
        ct = (resp.headers.get("content-type") or "").lower()
        if "application/json" in ct:
            data = resp.json()
            audio_b64 = data.get("audio") or ((data.get("choices") or [{}])[0].get("message", {}).get("audio", {}) or {}).get("data")
            if not audio_b64:
                raise RuntimeError(f"OpenRouter TTS {model} returned JSON without audio payload")
            return base64.b64decode(audio_b64)
        return resp.content


def _run_edge_tts_sync(text: str, voice: str, dest: Path) -> tuple[float, list[dict[str, Any]]]:
    import asyncio
    import edge_tts  # type: ignore[import-not-found]

    async def _run() -> list[dict[str, Any]]:
        comm = edge_tts.Communicate(text, voice)
        timings: list[dict[str, Any]] = []
        with dest.open("wb") as audio_file:
            idx = 0
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    audio_file.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    t0 = float(chunk["offset"]) / 10_000_000.0
                    dur = float(chunk["duration"]) / 10_000_000.0
                    timings.append({
                        "id": f"w_{idx}",
                        "w": str(chunk["text"]),
                        "t0": round(t0, 4),
                        "t1": round(max(t0 + 0.04, t0 + dur), 4),
                    })
                    idx += 1
        return timings

    dest.parent.mkdir(parents=True, exist_ok=True)
    timings = asyncio.run(_run())
    duration_s = timings[-1]["t1"] if timings else max(1.0, len(text.split()) / 3.0)
    return duration_s, timings


def resolve_faceless_voice(
    script: str,
    *,
    output_dir: Path,
    language: str = "en",
    uploaded_audio_path: str | Path | None = None,
    uploaded_word_timings: Sequence[Mapping[str, Any]] | None = None,
    openrouter_fn: Callable[[str, str, str], bytes] | None = None,
    edge_tts_fn: Callable[[str, str, Path], tuple[float, list[dict[str, Any]]]] | None = None,
    align_fn: Callable[[Path, str], tuple[float, list[dict[str, Any]]]] | None = None,
) -> VoiceSynthesisResult:
    """Synthesize or ingest a Faceless narration track with millisecond word timings."""
    lang = normalize_language(language)
    spec = LANGUAGE_SPECS[lang]
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    fallbacks: list[str] = []

    # 1. Creator uploaded audio
    if uploaded_audio_path:
        src = Path(uploaded_audio_path)
        if not src.is_file():
            raise FileNotFoundError(f"Uploaded voice file not found: {src}")
        if uploaded_word_timings:
            timings = [dict(item) for item in uploaded_word_timings]
            dur = float(timings[-1]["t1"]) if timings else 1.0
        elif align_fn is not None:
            dur, timings = align_fn(src, lang)
        else:
            dur = max(1.0, len(script.split()) / 3.0)
            timings = estimate_word_timings(script, dur)
        return VoiceSynthesisResult(
            audio_path=str(src),
            provider="recording",
            model="creator_upload",
            language=lang,
            word_timings=timings,
            duration_s=round(dur, 4),
            fallback_reasons=fallbacks,
        )

    # 2 & 3. OpenRouter free TTS (HeyGen Voice Turbo -> Inworld Realtime TTS-2 Flash)
    api_key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
    base_url = (os.getenv("OPENROUTER_BASE_URL") or DEFAULT_OPENROUTER_BASE_URL).strip()
    offline = os.getenv("RELATIV_EDIT_OFFLINE", "").strip().lower() in {"1", "true", "yes"}
    or_caller = openrouter_fn
    if or_caller is None and api_key and not offline:
        or_caller = lambda model, text, voice: _call_openrouter_tts(
            model=model, text=text, voice=voice, api_key=api_key, base_url=base_url
        )

    if or_caller is not None:
        for provider_name, model_id in (
            ("openrouter_heygen", OPENROUTER_HEYGEN_MODEL),
            ("openrouter_inworld", OPENROUTER_INWORLD_MODEL),
        ):
            try:
                audio_bytes = or_caller(model_id, script, spec["heygen_voice"])
                if not audio_bytes or len(audio_bytes) < 64:
                    raise RuntimeError(f"{model_id} returned empty audio")
                wav_path = output_dir / "voice.wav"
                if audio_bytes[:4] == b"RIFF":
                    wav_path.write_bytes(audio_bytes)
                    dur = max(1.0, (len(audio_bytes) - 44) / float(44100 * 2))
                else:
                    dur = _write_pcm_wav(audio_bytes, wav_path)
                if align_fn is not None:
                    dur, timings = align_fn(wav_path, lang)
                else:
                    timings = estimate_word_timings(script, dur)
                return VoiceSynthesisResult(
                    audio_path=str(wav_path),
                    provider=provider_name,
                    model=model_id,
                    language=lang,
                    word_timings=timings,
                    duration_s=round(dur, 4),
                    fallback_reasons=fallbacks,
                )
            except Exception as exc:
                fallbacks.append(f"{provider_name}:{type(exc).__name__}:{exc}")

    # 4. edge-tts fallback (with native WordBoundary timings)
    mp3_path = output_dir / "voice.mp3"
    edge_caller = edge_tts_fn or _run_edge_tts_sync
    try:
        dur, timings = edge_caller(script, spec["edge_voice"], mp3_path)
        return VoiceSynthesisResult(
            audio_path=str(mp3_path),
            provider="edge_tts",
            model=spec["edge_voice"],
            language=lang,
            word_timings=timings or estimate_word_timings(script, dur),
            duration_s=round(dur, 4),
            fallback_reasons=fallbacks,
        )
    except Exception as exc:
        fallbacks.append(f"edge_tts:{type(exc).__name__}:{exc}")
        raise RuntimeError("All faceless voice providers failed: " + "; ".join(fallbacks)) from exc
