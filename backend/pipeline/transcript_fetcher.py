import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Optional, Callable

from ..services.pipeline_metrics import timed
from ..utils.config import TEMP_DIR, YTDLP_PATH, FFMPEG_PATH, COOKIES_PATH, get_proxy, get_cookie_args, BGUTIL_POT_BASE_URL


_YOUTUBE_AUTH_MARKERS = (
    "sign in to confirm you're not a bot",
    "sign in to confirm you’re not a bot",
    "use --cookies-from-browser",
    "use --cookies for the authentication",
    "youtube said: sign in",
)


def _is_youtube_auth_error(message: str) -> bool:
    """Return True for deterministic YouTube authentication/bot challenges."""
    normalized = (message or "").lower()
    return any(marker in normalized for marker in _YOUTUBE_AUTH_MARKERS)


def _is_non_retryable_youtube_error(message: str) -> bool:
    """Challenges and rate limits do not recover during a short retry loop."""
    normalized = (message or "").lower()
    return _is_youtube_auth_error(normalized) or any(marker in normalized for marker in (
        "http error 429",
        "too many requests",
        "rate limit",
    ))


def _extract_video_id(url: str) -> str:
    if "watch?v=" in url:
        return url.split("watch?v=")[-1].split("&")[0]
    elif "youtu.be/" in url:
        return url.split("youtu.be/")[-1].split("?")[0]
    elif "shorts/" in url:
        return url.split("shorts/")[-1].split("?")[0]
    return ""


def _parse_vtt(vtt_path: str) -> list:
    """Parse VTT file from path."""
    try:
        with open(vtt_path, "r", encoding="utf-8") as f:
            content = f.read()
    except Exception:
        return []
    return _parse_vtt_content(content)


def _parse_vtt_content(content: str) -> list:
    """Parse VTT string. Handles both standard WebVTT and YouTube rolling karaoke captions.
    Deduplicates overlapping rolling lines and merges words into clean speech chunks.
    """
    if not content or not content.strip():
        return []

    has_karaoke = bool(re.search(r"<\d{2}:\d{2}:\d{2}", content))
    # Split by timestamp cue lines (never splits blank line between timestamp and text)
    cue_blocks = re.split(r"\n(?=(?:\d{1,2}:)?\d{2}:\d{2}[\.,]\d{3}\s*-->)", content)

    raw_segments = []
    for block in cue_blocks:
        lines = [l.strip() for l in block.strip().split("\n") if l.strip()]
        if not lines or any(lines[0].startswith(x) for x in ("WEBVTT", "Kind:", "Language:")):
            continue
        timing_line = None
        text_lines = []
        for i, line in enumerate(lines):
            if "-->" in line:
                timing_line = line
                text_lines = lines[i + 1:]
                break
        if not timing_line or not text_lines:
            continue
        try:
            start_str = timing_line.split("-->")[0].strip().replace(",", ".")
            end_str = timing_line.split("-->")[1].split()[0].strip().replace(",", ".")
            start = sum(float(x) * mult for x, mult in zip(start_str.split(":"), [3600, 60, 1]))
            end = sum(float(x) * mult for x, mult in zip(end_str.split(":"), [3600, 60, 1]))
        except Exception:
            continue

        if end <= start:
            continue

        if has_karaoke:
            # YouTube rolling karaoke: last line is the newest spoken text; skip near-zero transitions
            if (end - start) < 0.08:
                continue
            text = re.sub(r"<[^>]+>", "", text_lines[-1]).strip()
        else:
            text = re.sub(r"<[^>]+>", "", " ".join(text_lines)).strip()

        if text:
            raw_segments.append({"start": round(start, 3), "end": round(end, 3), "text": text})

    if not has_karaoke or not raw_segments:
        return raw_segments

    # Merge rolling cues into natural sentences (~4-8s or pause >= 0.6s)
    merged = []
    curr = None
    for cue in raw_segments:
        if curr is None:
            curr = dict(cue)
            continue
        if cue["text"] == curr["text"]:
            curr["end"] = max(curr["end"], cue["end"])
            continue
        gap = cue["start"] - curr["end"]
        dur = curr["end"] - curr["start"]
        if gap >= 0.6 or dur >= 7.0:
            merged.append(curr)
            curr = dict(cue)
        else:
            curr["text"] += " " + cue["text"]
            curr["end"] = cue["end"]

    if curr:
        merged.append(curr)

    return merged


def _parse_srt(srt_path: str) -> list:
    segments = []
    try:
        with open(srt_path, "r", encoding="utf-8") as f:
            content = f.read()
    except Exception:
        return []
    blocks = re.split(r"\n\s*\n", content.strip())
    for block in blocks:
        lines = block.strip().split("\n")
        if len(lines) < 2:
            continue
        time_match = re.match(
            r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})",
            lines[1],
        )
        if not time_match:
            continue
        parts = [int(x) for x in time_match.groups()]
        start = parts[0] * 3600 + parts[1] * 60 + parts[2] + parts[3] / 1000
        end = parts[4] * 3600 + parts[5] * 60 + parts[6] + parts[7] / 1000
        text = re.sub(r"<[^>]+>", "", " ".join(lines[2:]).strip())
        if text:
            import html as _html
            text = _html.unescape(text).replace(">>", "").strip()
            if text:
                segments.append({"start": round(start, 3), "end": round(end, 3), "text": text})
    return segments


def _try_innertube_transcript(url: str, log: Callable) -> Optional[dict]:
    """Instant InnerTube transcript API (<1s, free, immune to player challenge / 429)."""
    vid = _extract_video_id(url)
    if not vid:
        return None
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        api = YouTubeTranscriptApi()
        if hasattr(api, "fetch"):
            fetched = api.fetch(vid)
        elif hasattr(YouTubeTranscriptApi, "get_transcript"):
            fetched = YouTubeTranscriptApi.get_transcript(vid)
        else:
            return None

        import html as _html
        segments = []
        for s in fetched:
            text = getattr(s, "text", None) if not isinstance(s, dict) else s.get("text")
            start = getattr(s, "start", None) if not isinstance(s, dict) else s.get("start")
            duration = getattr(s, "duration", None) if not isinstance(s, dict) else s.get("duration")
            txt = _html.unescape(str(text or "")).replace(">>", "").strip()
            if txt and txt != "[Music]":
                segments.append({
                    "start": round(float(start or 0), 3),
                    "end": round(float((start or 0) + (duration or 0)), 3),
                    "text": txt,
                    "speaker": "A",
                })
        if segments:
            log(f"  InnerTube captions: {len(segments)} segments fetched in <1s")
            return {"segments": segments, "language": "en", "source": "innertube_api"}
    except Exception as e:
        log(f"  InnerTube captions not available ({e}); trying yt-dlp fallback...")
    return None


def _direct_ytdlp_transcript_allowed() -> bool:
    """Direct server-side yt-dlp subtitle fetches are opt-in.

    Transcript requests should go through ytagent / InnerTube / the residential
    agent. Set TRANSCRIPT_ALLOW_DIRECT_YTDLP=1 to restore the old direct
    yt-dlp subtitle fallback.
    """
    return os.getenv("TRANSCRIPT_ALLOW_DIRECT_YTDLP", "").strip().lower() in {
        "1", "true", "yes", "on",
    }


def normalize_transcript_segments(segments) -> list:
    """Sort cues by start time and drop unusable or duplicate lines.

    VTT/SRT files and rolling-caption merges are usually chronological but not
    guaranteed. Every later stage (scout windows, prefilter, narrative units,
    caption sync) assumes monotonic timings, so the order is enforced once here.
    """
    clean = []
    for seg in segments or []:
        try:
            start = float(seg.get("start") or 0)
            end = float(seg.get("end") or 0)
        except (TypeError, ValueError):
            continue
        text = str(seg.get("text") or "").strip()
        if not text or start < 0:
            continue
        if end <= start:
            end = start + 0.05
        clean.append({**seg, "start": round(start, 3), "end": round(end, 3), "text": text})

    clean.sort(key=lambda s: (s["start"], s["end"]))
    deduped = []
    seen = set()
    for seg in clean:
        key = (seg["start"], seg["end"], seg["text"].lower())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(seg)
    return deduped


def _try_caption_transcript(url: str, task_id: str, log: Callable) -> Optional[dict]:
    """
    Try to get transcript via ytagent (with BGutil PO-token), InnerTube API,
    or the laptop residential agent.

    Direct yt-dlp subtitle downloads are disabled unless
    TRANSCRIPT_ALLOW_DIRECT_YTDLP=1. Returns segments dict or None.
    """
    from ..utils.residential_downloader import pipeline_role

    role = pipeline_role()
    if role == "premium":
        log("  Skipping direct YouTube captions on premium; using transcript fallback or LOQ audio")
        return None
    cookie_args = get_cookie_args()

    # --- Step 0: ytagent caption extraction, always first ---
    # Browser cookies only matter to the fallback downloaders below, so the
    # ytagent path must not be skipped when cookies are configured.
    if os.getenv("TRANSCRIPT_SKIP_YTAGENT", "").strip().lower() not in {"1", "true", "yes", "on"}:
        try:
            from ..utils.ytagent_downloader import extract_captions as ytagent_extract_captions
            yt_res = ytagent_extract_captions(url, TEMP_DIR, task_id, log=lambda m: log(f"  {m}"))
            files = yt_res.get("files") or []
            en_vtts = sorted([p for p in files if p.suffix.lower() == ".vtt" and ".en" in p.name], key=lambda p: p.stat().st_size, reverse=True)
            en_srts = sorted([p for p in files if p.suffix.lower() == ".srt" and ".en" in p.name], key=lambda p: p.stat().st_size, reverse=True)
            other_vtts = sorted([p for p in files if p.suffix.lower() == ".vtt"], key=lambda p: p.stat().st_size, reverse=True)
            other_srts = sorted([p for p in files if p.suffix.lower() == ".srt"], key=lambda p: p.stat().st_size, reverse=True)
            chosen = None
            segments = []
            source_tag = None
            if en_vtts:
                chosen = en_vtts[0]; segments = _parse_vtt(str(chosen)); source_tag = "ytagent_vtt"
            elif en_srts:
                chosen = en_srts[0]; segments = _parse_srt(str(chosen)); source_tag = "ytagent_srt"
            elif other_vtts:
                chosen = other_vtts[0]; segments = _parse_vtt(str(chosen)); source_tag = "ytagent_vtt"
            elif other_srts:
                chosen = other_srts[0]; segments = _parse_srt(str(chosen)); source_tag = "ytagent_srt"
            if segments:
                lang = "en"
                if chosen and len(chosen.name.split(".")) >= 3:
                    lang = chosen.name.split(".")[-2]
                log(f"  ytagent captions: {len(segments)} segments ({lang}, via {yt_res.get('method')})")
                return {"segments": segments, "language": lang, "source": source_tag}
        except Exception as exc:
            log(f"  ytagent captions unavailable ({str(exc)[:160]}); trying InnerTube/yt-dlp fallback...")

    # --- Step 1: Try InnerTube transcript API (fastest, ~1s, immune to yt-dlp 429) ---
    innertube_res = _try_innertube_transcript(url, log)
    if innertube_res and innertube_res.get("segments"):
        return innertube_res

    import requests as _requests
    from ..utils.config import (
        RESIDENTIAL_DOWNLOAD_URL,
        RESIDENTIAL_DOWNLOAD_TIMEOUT,
        RESIDENTIAL_DOWNLOAD_TOKEN,
        ytdlp_supports_js_runtimes,
    )

    # --- Step 1: Try laptop proxy only if configured and valid ---
    if role != "free" and RESIDENTIAL_DOWNLOAD_URL and "overbid-unleaded-pencil" not in RESIDENTIAL_DOWNLOAD_URL:
        try:
            laptop_url = f"{RESIDENTIAL_DOWNLOAD_URL.rstrip('/')}/subtitles"
            log(f"  Fetching subtitles via laptop proxy: {laptop_url}")
            resp = _requests.get(
                laptop_url,
                params={"url": url, "lang": "en"},
                headers={"X-RelatiV-Proxy-Token": RESIDENTIAL_DOWNLOAD_TOKEN} if RESIDENTIAL_DOWNLOAD_TOKEN else None,
                timeout=min(15, RESIDENTIAL_DOWNLOAD_TIMEOUT),
                allow_redirects=False,
            )
            if resp.status_code == 200:
                data = resp.json()
                vtt = data.get("vtt", "")
                if vtt and len(vtt) > 50:
                    segments = _parse_vtt_content(vtt)
                    if segments:
                        log(f"  Laptop proxy subtitles: {len(segments)} segments")
                        return {"segments": segments, "language": "en", "source": "ytdlp_vtt"}
            elif resp.status_code == 404:
                log("  Laptop proxy: no subtitles for this video")
            else:
                log(f"  Laptop proxy error {resp.status_code}: {resp.text[:100]}")
        except _requests.exceptions.ConnectionError:
            log("  Laptop proxy unreachable — trying direct download")
        except Exception as e:
            log(f"  Laptop proxy error: {e}")

    if not _direct_ytdlp_transcript_allowed():
        log("  Direct yt-dlp subtitles disabled (TRANSCRIPT_ALLOW_DIRECT_YTDLP=0); falling back to transcription")
        return None

    # --- Step 2: Fall back to direct server download ---
    subs_base = TEMP_DIR / f"{task_id}_subs"
    subs_vtt = subs_base.with_suffix(".en.vtt")
    subs_srt = subs_base.with_suffix(".en.srt")

    for p in [subs_vtt, subs_srt]:
        if p.exists():
            try:
                p.unlink()
            except Exception:
                pass

    cookie_args = get_cookie_args()
    cmd = [
        YTDLP_PATH,
        "--write-subs",
        "--write-auto-subs",
        "--sub-langs", "en.*,en,en-orig,en-US,en-GB",
        "--sub-format", "vtt/srt/best",
        "--skip-download",
        "-o", str(subs_base) + ".%(ext)s",
        "--no-warnings",
        "--no-check-certificates",
        "--user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    ]
    # Authenticated browser cookies work best with yt-dlp's default client
    # selection. Forcing embedded/mobile clients can turn a valid session into
    # a misleading "video unavailable" response.
    if not cookie_args:
        cmd.extend(["--extractor-args", "youtube:player_client=tv_embedded,web_creator,mweb,web,android"])
    if BGUTIL_POT_BASE_URL:
        cmd.extend(["--extractor-args", f"youtubepot-bgutilhttp:base_url={BGUTIL_POT_BASE_URL}"])
    if FFMPEG_PATH:
        cmd.extend(["--ffmpeg-location", str(FFMPEG_PATH)])
    import shutil
    if shutil.which("node") and ytdlp_supports_js_runtimes():
        cmd.extend(["--js-runtimes", "node", "--remote-components", "ejs:github"])

    cmd.extend(cookie_args)
    _proxy = get_proxy()
    if _proxy:
        cmd.extend(["--proxy", _proxy])

    cmd.extend(["--", url])

    last_stderr = ""
    success = False
    max_attempts = 4
    timeout = 180
    for attempt in range(1, max_attempts + 1):
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            last_stderr = result.stderr or ""
            if result.returncode == 0:
                success = True
                break
            err_snippet = last_stderr[:150].replace("\n", " ")
            log(f"  [subtitle direct] attempt {attempt}/{max_attempts} failed (rc={result.returncode}): {err_snippet}")
            if _is_non_retryable_youtube_error(last_stderr):
                log("  YouTube auth/rate-limit response is non-transient; skipping identical subtitle retries")
                break
        except subprocess.TimeoutExpired:
            log(f"  [subtitle direct] attempt {attempt}/{max_attempts} timed out after {timeout}s")
        except Exception as e:
            log(f"  [subtitle direct] attempt {attempt}/{max_attempts} crashed: {e}")
        if attempt < max_attempts:
            time.sleep(3 * attempt)

    if not success:
        combined = last_stderr.lower()
        if _is_youtube_auth_error(combined) or "cookies" in combined:
            log("  Auth/cookie error — returning auth_error flag")
            return {"segments": [], "auth_error": True}
        log("  yt-dlp subtitle download failed after retries")
        return None

    segments = []
    source = None
    sub_file = None

    vtt_candidates = list(TEMP_DIR.glob(f"{task_id}_subs*.vtt"))
    srt_candidates = list(TEMP_DIR.glob(f"{task_id}_subs*.srt"))

    # Strictly prioritize English subtitles (.en.vtt or .en.srt)
    en_vtts = sorted([p for p in vtt_candidates if ".en" in p.name and p.stat().st_size > 50], key=lambda p: p.stat().st_size, reverse=True)
    en_srts = sorted([p for p in srt_candidates if ".en" in p.name and p.stat().st_size > 50], key=lambda p: p.stat().st_size, reverse=True)

    other_vtts = sorted([p for p in vtt_candidates if p.stat().st_size > 50], key=lambda p: p.stat().st_size, reverse=True)
    other_srts = sorted([p for p in srt_candidates if p.stat().st_size > 50], key=lambda p: p.stat().st_size, reverse=True)

    if en_vtts:
        sub_file = en_vtts[0]
        log(f"  English VTT subtitles found: {sub_file.name} ({sub_file.stat().st_size} bytes)")
        segments = _parse_vtt(str(sub_file))
        source = "ytdlp_vtt"
    elif en_srts:
        sub_file = en_srts[0]
        log(f"  English SRT subtitles found: {sub_file.name} ({sub_file.stat().st_size} bytes)")
        segments = _parse_srt(str(sub_file))
        source = "ytdlp_srt"
    elif other_vtts:
        sub_file = other_vtts[0]
        log(f"  VTT subtitles found (non-English): {sub_file.name} ({sub_file.stat().st_size} bytes)")
        segments = _parse_vtt(str(sub_file))
        source = "ytdlp_vtt"
    elif other_srts:
        sub_file = other_srts[0]
        log(f"  SRT subtitles found (non-English): {sub_file.name} ({sub_file.stat().st_size} bytes)")
        segments = _parse_srt(str(sub_file))
        source = "ytdlp_srt"

    if segments:
        lang = "en"
        if sub_file:
            parts = sub_file.name.split(".")
            if len(parts) >= 3:
                lang = parts[-2]
        log(f"  Parsed {len(segments)} subtitle segments ({lang})")
        return {"segments": segments, "language": lang, "source": source}

    log("  Subtitles file empty or unparseable")
    return None


class _PremiumYouTubeAudio(str):
    """Carry download provenance through detect_moments without trusting filenames."""


@timed("transcription")
def _try_whisper_transcript(audio_path: str, task_id: str, log: Callable) -> Optional[dict]:
    """Use the same worker policy for whole sources, edits and segments."""
    from ..services.transcription import transcribe

    try:
        options = {"youtube_source": True} if isinstance(audio_path, _PremiumYouTubeAudio) else {}
        return transcribe(audio_path, task_id, progress=log,
                          local_transcriber=_transcribe_local_source, **options)
    except Exception as exc:
        log(f"  Whisper failed: {type(exc).__name__}")
        return None


def _transcribe_local_source(audio_path: str, task_id: str, log: Optional[Callable]) -> dict:
    """Auto-detect source language and retry lazy CUDA failures on CPU."""
    if log is None:
        log = lambda message: None
    log("  Running faster-whisper on audio...")
    try:
        import av
        if not hasattr(av, "_patched_metadata_errors"):
            _orig_av_open = av.open
            def _safe_av_open(*args, **kwargs):
                kwargs.pop("metadata_errors", None)
                return _orig_av_open(*args, **kwargs)
            av.open = _safe_av_open
            av._patched_metadata_errors = True
    except Exception:
        pass

    from faster_whisper import WhisperModel
    from ..utils.config import WHISPER_MODEL, WHISPER_COMPUTE_TYPE
    from ..utils.vram_manager import get_vram_usage, clear_gpu

    vram = get_vram_usage()
    device = "cuda" if vram.get("cuda_available") else "cpu"
    compute_type = WHISPER_COMPUTE_TYPE if device == "cuda" else "int8"
    try:
        model = WhisperModel(WHISPER_MODEL, device=device, compute_type=compute_type)
    except Exception as init_err:
        log(f"  Whisper {device} init failed ({type(init_err).__name__}), running on CPU...")
        device = "cpu"
        model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")

    def transcribe(vad_filter):
        segments, info = model.transcribe(
            audio_path,
            beam_size=5,
            word_timestamps=True,
            vad_filter=vad_filter,
            vad_parameters=dict(min_silence_duration_ms=500),
        )
        # Inference is lazy: CUDA can fail when consuming the generator.
        return list(segments), info

    try:
        try:
            segments, info = transcribe(True)
        except Exception as vad_err:
            log(f"  Whisper attempt failed ({type(vad_err).__name__}), retrying without VAD...")
            segments, info = transcribe(False)
    except Exception:
        if device != "cuda":
            raise
        log("  Whisper GPU inference failed, retrying transcription on CPU...")
        del model
        clear_gpu()
        model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
        segments, info = transcribe(False)

    segment_list = []
    for seg in segments:
        seg_dict = {
            "start": round(seg.start, 3),
            "end": round(seg.end, 3),
            "text": seg.text.strip(),
        }
        if getattr(seg, "words", None):
            seg_dict["words"] = [
                {
                    "word": w.word.strip(),
                    "start": round(w.start, 3),
                    "end": round(w.end, 3),
                }
                for w in seg.words
                if w.word.strip()
            ]
        segment_list.append(seg_dict)

    clear_gpu()
    log(f"  Whisper transcribed: {len(segment_list)} segments in {info.language}")
    return {"segments": segment_list, "language": info.language or "en", "source": "whisper"}


def _download_audio(
    url: str,
    task_id: str,
    log: Callable,
    *,
    start: Optional[float] = None,
    end: Optional[float] = None,
) -> Optional[str]:
    """Build transcription audio, preferring ytagent's verified cached source.

    When `start` and `end` are supplied for a trimmed source range, premium
    workers fetch only that window from LOQ so >60 min videos never download
    the entire source just to transcribe a selected chapter.
    """
    audio_path = TEMP_DIR / f"{task_id}_audio.wav"

    if audio_path.exists():
        try:
            audio_path.unlink()
        except Exception:
            pass

    from ..utils.residential_downloader import pipeline_role

    section = start is not None and end is not None
    bounds = dict(start=start, end=end) if section else {}
    if pipeline_role() == "premium":
        return _residential_audio_fallback(url, audio_path, log, **bounds)

    cookie_args = get_cookie_args()

    try:
        from ..utils.ytagent_downloader import download_high_quality_source, get_cached_source

        if cookie_args or section:
            source_path = get_cached_source(url)
            method = "cache"
        else:
            log("  Fetching a verified source through ytagent for transcription...")
            source = download_high_quality_source(url, log=lambda message: log(f"  {message}"))
            source_path = source["path"]
            method = source["method"]
        if source_path:
            extract_cmd = [
                FFMPEG_PATH,
                "-y",
                "-hide_banner",
                "-loglevel", "error",
                *(["-ss", str(start)] if section else []),
                "-i", str(source_path),
                *(["-t", str(end - start)] if section else []),
                "-map", "0:a:0",
                "-vn",
                "-ac", "1",
                "-ar", "16000",
                "-c:a", "pcm_s16le",
                str(audio_path),
            ]
            extracted = subprocess.run(extract_cmd, capture_output=True, text=True, timeout=900)
            if extracted.returncode == 0 and audio_path.exists() and audio_path.stat().st_size > 1024:
                log(
                    f"  Audio extracted locally from ytagent source "
                    f"({audio_path.stat().st_size / 1024 / 1024:.1f}MB; source={method})"
                )
                return str(audio_path)
            audio_path.unlink(missing_ok=True)
            error = (extracted.stderr or "FFmpeg did not create audio")[:180].replace("\n", " ")
            log(f"  ytagent source audio extraction failed: {error}")
    except Exception as exc:
        log(f"  ytagent audio source unavailable: {str(exc)[:220]}")
    if cookie_args:
        log("  Authenticated YouTube cookies found; using direct audio download")

    cmd = [
        YTDLP_PATH,
        "-f", "ba/b/bestaudio/best",
        "--extract-audio",
        "--audio-format", "wav",
        "--audio-quality", "0",
        "-o", str(audio_path),
        "--no-warnings",
        "--no-check-certificates",
        "--user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    ]
    if not cookie_args:
        cmd.extend(["--extractor-args", "youtube:player_client=tv_embedded,web_creator,mweb,web,android"])
    if BGUTIL_POT_BASE_URL:
        cmd.extend(["--extractor-args", f"youtubepot-bgutilhttp:base_url={BGUTIL_POT_BASE_URL}"])
    if FFMPEG_PATH:
        cmd.extend(["--ffmpeg-location", str(FFMPEG_PATH)])

    if section:
        cmd.extend(["--download-sections", f"*{start}-{end}"])
    cmd.extend(cookie_args)
    _proxy = get_proxy()
    if _proxy:
        cmd.extend(["--proxy", _proxy])

    cmd.extend(["--", url])

    try:
        log("  Downloading audio...")
        log("  Falling back to direct yt-dlp audio...")
        result = _run_with_retry(cmd, log, label="audio download", max_attempts=4, timeout=600)
        if result is None or result.returncode != 0:
            log("  Audio download failed after retries")
            return _residential_audio_fallback(url, audio_path, log, **bounds)

        if audio_path.exists() and audio_path.stat().st_size > 0:
            log(f"  Audio downloaded ({audio_path.stat().st_size / 1024 / 1024:.1f}MB)")
            return str(audio_path)

        log("  Audio file not created")
        return _residential_audio_fallback(url, audio_path, log, **bounds)
    except subprocess.TimeoutExpired:
        log("  Audio download timed out")
        return _residential_audio_fallback(url, audio_path, log, **bounds)
    except Exception as e:
        log(f"  Audio download error: {str(e)[:100]}")

    return None


def _residential_audio_fallback(
    url: str,
    audio_path: Path,
    log: Callable,
    *,
    start: Optional[float] = None,
    end: Optional[float] = None,
) -> Optional[str]:
    """Only source for premium; last resort for legacy local downloads."""
    from ..utils import residential_downloader

    if residential_downloader.pipeline_role() == "free":
        return None
    try:
        if start is not None and end is not None:
            log(f"  Fetching selected transcription audio [{start:.0f}s - {end:.0f}s] via LOQ...")
        else:
            log("  Fetching transcription audio via LOQ...")
        downloaded = residential_downloader.download_audio(url, audio_path, start=start, end=end)
        if downloaded and residential_downloader.pipeline_role() == "premium":
            return _PremiumYouTubeAudio(downloaded)
        return downloaded
    except Exception as exc:
        log(f"  LOQ audio download failed: {str(exc)[:220]}")
        return None


def _try_monid_transcript(url: str, log: Callable) -> Optional[dict]:
    """Free Monid transcript fallback (network). Returns dict or None.

    Called only after local caption extraction fails. Quality is validated in
    ``monid_client.transcript_quality``; the caller decides whether non-English
    output is acceptable (Whisper is preferred there when available).
    """
    try:
        from ..services.monid_client import monid_enabled, transcript_quality, youtube_transcript

        if not monid_enabled():
            return None
        if (os.getenv("MONID_TRANSCRIPT_FALLBACK", "1") or "1").strip().lower() in {"0", "false", "no", "off"}:
            return None
        log("  Trying Monid free transcript fallback...")
        transcript = youtube_transcript(url)
        if transcript and transcript_quality(transcript):
            log(f"  Monid transcript: {len(transcript['segments'])} segments ({transcript.get('language')})")
            return transcript
        if transcript:
            log("  Monid transcript failed quality checks")
    except Exception as exc:
        log(f"  Monid transcript skipped: {type(exc).__name__}")
    return None


def fetch_transcript(
    url: str,
    task_id: str,
    log: Optional[Callable] = None
) -> dict:
    """
    Fetch transcript for a video URL with automatic fallback.

    Priority:
    1. ytagent captions (BGutil PO-token + multi-client)
    2. InnerTube transcript API
    3. Laptop residential agent `/subtitles`
    4. Monid transcript (free, English)
    5. Worker-selected Whisper provider on downloaded audio

    Direct server-side yt-dlp subtitles only run when
    TRANSCRIPT_ALLOW_DIRECT_YTDLP=1. Every result is sorted by start time.

    Returns dict with keys: segments, language, source
    """
    if log is None:
        log = lambda m: None

    def _finish(payload):
        if payload and payload.get("segments"):
            return {**payload, "segments": normalize_transcript_segments(payload["segments"])}
        return payload

    transcript = _try_ytdlp_transcript(url, task_id, log)

    if transcript and transcript.get("segments"):
        return _finish(transcript)

    # Free network fallback before paying GPU time on Whisper.
    from ..utils.residential_downloader import pipeline_role
    monid_transcript = None if pipeline_role() == "premium" else _try_monid_transcript(url, log)
    if monid_transcript and str(monid_transcript.get("language", "en")).startswith("en"):
        return _finish(monid_transcript)

    log("  Captions unavailable, falling back to audio transcription...")
    audio_path = _download_audio(url, task_id, log)

    if not audio_path:
        return {"segments": [], "language": "en", "source": None}

    try:
        transcript = _try_whisper_transcript(audio_path, task_id, log)
    finally:
        try:
            Path(audio_path).unlink(missing_ok=True)
        except OSError:
            log("  Could not remove temporary transcription audio")

    if transcript:
        return _finish(transcript)

    # Whisper unavailable/failed — a non-English Monid transcript beats nothing.
    if monid_transcript:
        return _finish(monid_transcript)

    return {"segments": [], "language": "en", "source": None}


def _run_with_retry(cmd, log_fn, label: str = "yt-dlp", max_attempts: int = 4, timeout: int = 120):
    """Run a yt-dlp command with retries on transient failures."""
    for attempt in range(1, max_attempts + 1):
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            if result.returncode == 0:
                return result
            err_snippet = (result.stderr or "")[:150].replace("\n", " ")
            if log_fn:
                log_fn(f"  [{label}] attempt {attempt}/{max_attempts} failed (rc={result.returncode}): {err_snippet}")
            if _is_non_retryable_youtube_error(result.stderr or ""):
                if log_fn:
                    log_fn(f"  [{label}] YouTube auth/rate-limit response is not transient; stopping retries")
                return result
        except subprocess.TimeoutExpired:
            if log_fn:
                log_fn(f"  [{label}] attempt {attempt}/{max_attempts} timed out after {timeout}s")
        except Exception as e:
            if log_fn:
                log_fn(f"  [{label}] attempt {attempt}/{max_attempts} crashed: {e}")
        if attempt < max_attempts:
            time.sleep(3 * attempt)
    return None


# Backward-compatible alias: caption fetch now prefers ytagent/InnerTube and
# only falls back to direct yt-dlp when TRANSCRIPT_ALLOW_DIRECT_YTDLP=1.
_try_ytdlp_transcript = _try_caption_transcript
