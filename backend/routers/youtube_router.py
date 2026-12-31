"""
YouTube Surgical Funnel Router
Handles processing of YouTube URLs through the surgical funnel pipeline.
"""
import logging
import sys
import os
import subprocess
import time
import asyncio
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from ..pipeline.output_size import OUTPUT_SIZES
from ..pipeline.source_window import focus_source, parse_window, parse_percent, resolve_percent
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from pydantic import BaseModel
from typing import Optional, List, Dict
from pathlib import Path

from ..models import ProcessResponse, TaskStatus
from ..utils.task_store import task_store, PIPELINE_STEPS
from ..utils.config import (
    TEMP_DIR, YTDLP_PATH, FFMPEG_PATH, FFPROBE_PATH,
    NUM_CLIPS_YOUTUBE, SURGICAL_DOWNLOAD_SECONDS,
    MAX_SURGICAL_SEGMENTS, COOKIES_PATH, MIN_CLIPS, PIPELINE_VERSION,
)
from ..pipeline.transcript_fetcher import _download_audio
from ..pipeline.edit_payload import build_edit_engine_payload
from ..database.models import ClipModel, TaskModel, UserModel
from ..database.session import get_session
from ..database.repository import TaskRepository
from .auth_router import get_current_user
from ..services import clip_diagnostics, youtube_preview as preview_service
from ..services.credits import CreditReservation, reserve_for_job, settle_job
from ..services.entitlements import concurrency_limit, effective_plan_tier, source_limit_seconds
from ..utils.admin_access import is_admin_email
from ..services.pipeline_metrics import timed

progress_logs = {}
_active_tasks = {}
_active_user_tasks: dict[str, set[str]] = {}


def _cacheable_render_settings(
    caption_font: str,
    caption_style: Optional[dict],
    *,
    is_remake: bool,
    tail_buffer_seconds: float,
    thumbnail_outro_seconds: float,
) -> bool:
    """Return whether a render can share the canonical result cache.

    ``normalize_caption_preset`` converts the product's default ``studio``
    selection to ``impact`` before this function runs. Treating only the
    literal word ``studio`` as cacheable made normal requests permanently
    bypass both cache reads and writes.
    """
    if is_remake or tail_buffer_seconds != 5.0 or thumbnail_outro_seconds != 4.0:
        return False
    if caption_font not in {"studio", "impact"}:
        return False
    style = caption_style if isinstance(caption_style, dict) else {}
    if str(style.get("preset") or caption_font).lower() not in {"studio", "impact"}:
        return False
    overrides = style.get("overrides") if isinstance(style.get("overrides"), dict) else {}
    # These values are the dashboard's default studio presentation and do not
    # represent a custom render variant.
    return all(
        key in {"colorway", "position_mode", "language"}
        and (key != "colorway" or value == "yellow")
        and (key != "position_mode" or value == "auto")
        and (key != "language" or value in (None, "", "en"))
        for key, value in overrides.items()
    )


def _release_active_task(task_id: str) -> None:
    _active_tasks.pop(task_id, None)
    for user_id, active_task_ids in list(_active_user_tasks.items()):
        active_task_ids.discard(task_id)
        if not active_task_ids:
            _active_user_tasks.pop(user_id, None)

VIRAL_KEYWORDS = [
    'insane', 'huge', 'wow', 'literally', 'never', 'amazing', 'incredible',
    'unbelievable', 'crazy', 'nuts', 'absolutely', 'totally', 'seriously',
    'actually', 'basically', 'honestly', 'truthfully', 'this is', 'listen',
    'watch', 'check', 'look', "here's", "here is", "let me", "going to",
    "quick story", "fun fact", "did you know", "most important", "key point",
    "main reason", "guess what", "wait for it", "hold on", "don't skip"
]

class YouTubeSurgicalFunnel:
    """YouTube Surgical Funnel Pipeline"""

    def __init__(self, url: str, task_id: str, progress_callback, creative_options=None):
        self.creative_options = creative_options or {}
        self.url = url
        self.task_id = task_id
        self.callback = progress_callback
        self.video_id = self._extract_video_id(url)

    def _extract_video_id(self, url: str) -> str:
        from ..utils.youtube_urls import extract_loose_youtube_id

        return extract_loose_youtube_id(url) or "unknown"

    def log(self, message: str):
        print(f"[SurgicalFunnel:{self.task_id}] {message}")
        self.callback(message)

    def run(self) -> dict:
        try:
            # STAGE 1: SCOUT
            self.log("[Stage 1/6] SCOUT - Fetching transcript and audio...")
            stage1_result = self._stage_scout()
            if not stage1_result.get("success"):
                self.log(f"Stage 1 failed: {stage1_result.get('error', 'Unknown')}")
                return stage1_result

            transcript = stage1_result["transcript"]
            audio_path = stage1_result.get("audio_path")
            self.log(f"  Scout complete: {len(transcript['segments'])} segments, audio ready")

            # STAGE 2: SIGNAL
            self.log("[Stage 2/6] SIGNAL - Analyzing audio peaks and keywords...")
            signal_data = {"peaks": [], "keywords": []}
            if audio_path and os.path.exists(audio_path):
                try:
                    signal_data = self._stage_signal(audio_path, transcript)
                except Exception as e:
                    self.log(f"  Audio analysis failed ({e}), using keywords only")
            if not signal_data.get("peaks") and not signal_data.get("keywords"):
                for segment in transcript.get("segments", []):
                    text_lower = segment["text"].lower()
                    for kw in VIRAL_KEYWORDS:
                        if kw in text_lower:
                            signal_data.setdefault("keywords", []).append({
                                "timestamp": segment["start"],
                                "keyword": kw,
                                "text": segment["text"][:100]
                            })
                            break
                signal_data["keywords"] = signal_data.get("keywords", [])[:15]
            self.log(f"  Signal complete: {len(signal_data.get('peaks', []))} peaks, {len(signal_data.get('keywords', []))} keywords")

            # STAGE 3: FUNNEL - Claude decides
            self.log("[Stage 3/6] FUNNEL - AI selecting viral timestamps...")
            timestamps = []
            try:
                timestamps = self._stage_funnel(transcript, signal_data)
            except Exception as e:
                self.log(f"  Funnel error ({e}), generating evenly-spaced clips")
            if not timestamps:
                self.log("  Using evenly-spaced clips as last resort")
                vid_dur = max(seg["end"] for seg in transcript.get("segments", [{"end": 120}]))
                for i in range(MIN_CLIPS):
                    start = i * (vid_dur / MIN_CLIPS)
                    timestamps.append({
                        "start": round(start, 2),
                        "end": round(start + SURGICAL_DOWNLOAD_SECONDS, 2),
                        "reason": f"evenly-spaced clip {i+1}"
                    })
            self.log(f"  Funnel complete: {len(timestamps)} timestamps")

            if audio_path and os.path.exists(audio_path):
                try:
                    os.remove(audio_path)
                    self.log("  Audio deleted - freeing disk space for video")
                except Exception as e:
                    self.log(f"  Could not delete audio: {e}")

            # STAGE 4: STRIKE - Download segments
            self.log("[Stage 4/6] STRIKE - Downloading video segments...")
            segments = self._stage_strike(timestamps)
            if not segments:
                return {"success": False, "error": "Failed to download video segments"}
            self.log(f"  Strike complete: {len(segments)} segments downloaded")

            # STAGE 5: CV - Face detection
            self.log("[Stage 5/6] CV - Face detection and centering...")
            segments_with_faces = segments
            try:
                segments_with_faces = self._stage_cv(segments)
            except Exception as e:
                self.log(f"  Face detection failed ({e}), using center crop")
                for s in segments_with_faces:
                    s["x_offset"] = 16
                    s["face_detected"] = False
            self.log(f"  CV complete: {len(segments_with_faces)} segments")

            # STAGE 6: RENDER
            self.log("[Stage 6/6] RENDER - FFmpeg rendering...")
            clips = []
            try:
                clips = self._stage_render(segments_with_faces)
            except Exception as e:
                self.log(f"  Render error ({e})")
            self.log(f"  Render complete: {len(clips)} clips generated")

            return {"success": True, "clips": clips, "video_segments": segments}

        except Exception as e:
            import traceback
            self.log(f"ERROR: {str(e)}")
            self.log(f"Traceback: {traceback.format_exc()}")
            return {"success": False, "error": str(e)}

    def _stage_scout(self) -> dict:
        from ..pipeline.transcript_fetcher import fetch_transcript

        self.log("[Stage 1/6] SCOUT - Fetching transcript...")
        transcript = fetch_transcript(self.url, self.task_id, self.log)

        if not transcript or not transcript.get("segments"):
            return {"success": False, "error": "No transcript could be fetched"}

        self.log(f"  Scout complete: {len(transcript['segments'])} segments from {transcript.get('source', 'unknown')}")

        audio_path = None
        if transcript.get("source") != "whisper":
            self.log("  Transcript from captions — audio not needed for pipeline")
            return {"success": True, "transcript": transcript, "audio_path": None}

        # Whisper was used, so audio already exists on disk at the temp path
        audio_path = TEMP_DIR / f"{self.task_id}_audio.wav"
        if not audio_path.exists():
            audio_path = TEMP_DIR / f"{self.task_id}_audio.m4a"
        if not audio_path.exists():
            self.log("  Audio file not found on disk, re-downloading...")
            audio_path = _download_audio(self.url, self.task_id, self.log)

        return {"success": True, "transcript": transcript, "audio_path": str(audio_path) if audio_path and os.path.exists(str(audio_path)) else None}

    def _stage_signal(self, audio_path: str, transcript: dict) -> dict:
        peaks = []
        keywords = []

        for segment in transcript.get("segments", []):
            text_lower = segment["text"].lower()
            for kw in VIRAL_KEYWORDS:
                if kw in text_lower:
                    keywords.append({
                        "timestamp": segment["start"],
                        "keyword": kw,
                        "text": segment["text"][:100]
                    })
                    break

        return {"peaks": peaks, "keywords": keywords[:15]}

    def _stage_funnel(self, transcript: dict, signal_data: dict) -> list:
        from ..utils.config import ANTHROPIC_API_KEY
        from ..llm.claude_client import select_clips_with_claude, CLAUDE_AVAILABLE

        if CLAUDE_AVAILABLE:
            self.log("  Calling Claude 3.5 Sonnet for viral clip selection...")
            try:
                result = select_clips_with_claude(
                    transcript,
                    {"peaks": signal_data.get("peaks", []), "_video_duration": 0},
                    [],
                    self.task_id,
                    lambda m: self.log(f"    {m}")
                )
                clips = result.get("clips", [])
                if clips:
                    timestamps = []
                    for clip in clips[:NUM_CLIPS_YOUTUBE]:
                        start = max(0, clip.get("start", 0) - 15)
                        end = start + SURGICAL_DOWNLOAD_SECONDS
                        timestamps.append({
                            "start": round(start, 2),
                            "end": round(end, 2),
                            "copy": {key: clip.get(key, "") for key in ("description", "hashtags", "caption", "viral_title")},
                            "reason": clip.get("reason", clip.get("caption", ""))
                        })
                    if timestamps:
                        self.log(f"  AI selected {len(timestamps)} timestamps")
                        return timestamps
            except Exception as e:
                self.log(f"  Claude error ({e}), using fallback")
        else:
            self.log("  Claude API key not configured, using energy-peak fallback")

        timestamps = []
        used_starts = []
        for peak in signal_data.get("peaks", []):
            start = max(0, peak.get("timestamp", 0) - 15)
            is_duplicate = any(abs(start - used) < SURGICAL_DOWNLOAD_SECONDS for used in used_starts)
            if is_duplicate:
                continue
            used_starts.append(start)
            timestamps.append({
                "start": round(start, 2),
                "end": round(start + SURGICAL_DOWNLOAD_SECONDS, 2),
                "reason": f"energy peak at {peak.get('timestamp', 0)}s"
            })
            if len(timestamps) >= NUM_CLIPS_YOUTUBE:
                break

        if len(timestamps) < MIN_CLIPS:
            self.log(f"  Padding clips to minimum {MIN_CLIPS}")
            for kw_data in signal_data.get("keywords", [])[:MIN_CLIPS]:
                if len(timestamps) >= MIN_CLIPS:
                    break
                start = max(0, kw_data.get("timestamp", 0) - 15)
                is_duplicate = any(abs(start - used) < SURGICAL_DOWNLOAD_SECONDS for used in used_starts)
                if is_duplicate:
                    continue
                used_starts.append(start)
                timestamps.append({
                    "start": round(start, 2),
                    "end": round(start + SURGICAL_DOWNLOAD_SECONDS, 2),
                    "reason": f"keyword '{kw_data.get('keyword', '')}' at {kw_data.get('timestamp', 0)}s"
                })
            if len(timestamps) < MIN_CLIPS:
                video_duration = 300
                if transcript and transcript.get("segments"):
                    video_duration = max(seg.get("end", 0) for seg in transcript["segments"])
                for i in range(MIN_CLIPS - len(timestamps)):
                    start = i * (video_duration / MIN_CLIPS)
                    timestamps.append({
                        "start": round(start, 2),
                        "end": round(start + SURGICAL_DOWNLOAD_SECONDS, 2),
                        "reason": f"evenly distributed clip {i+1}"
                    })

        self.log(f"  Final timestamps: {len(timestamps)} clips")
        return timestamps

    def _stage_strike(self, timestamps: list) -> list:
        from ..pipeline.ingestion import surgical_segment_download

        segments = []
        self.downloaded_segments = []

        for i, ts in enumerate(timestamps):
            self.log(f"  Downloading segment {i+1}/{len(timestamps)}: {ts['start']}s - {ts['end']}s")

            result = surgical_segment_download(self.url, ts["start"], ts["end"], self.task_id, i + 1, self.log)
            if not result["success"]:
                self.log(f"  Warning: Segment {i+1} download failed")
                continue
            segment = {"path": result["video_path"], "start": ts["start"], "end": ts["end"],
                       "copy": ts.get("copy", {}), "reason": ts.get("reason", "")}
            segments.append(segment)
            self.downloaded_segments.append(segment)

        return segments

    def _stage_cv(self, segments: list) -> list:
        if not segments:
            return []

        clips = []
        for seg in segments:
            clips.append({
                "start": seg.get("start", 0),
                "end": seg.get("end", SURGICAL_DOWNLOAD_SECONDS),
                "caption": seg.get("reason", "Viral moment"),
                "viral_title": "Viral Clip",
                "hashtags": "",
                **seg.get("copy", {}),
            })
        try:
            from ..utils.social_copy import ensure_clips_social_copy
            from ..taste.staged_selection import director_generate
            ensure_clips_social_copy(clips, llm_callable=lambda p: director_generate(p)[0])
        except Exception:
            try:
                from ..utils.social_copy import ensure_clips_social_copy
                ensure_clips_social_copy(clips)
            except Exception:
                pass

        try:
            from ..pipeline.face_detection import get_batch_face_data

            for i, seg in enumerate(segments):
                video_path = seg["path"]
                if os.path.exists(video_path) and i < len(clips):
                    self.log(f"  Running face detection on segment {i+1}...")
                    face_data = get_batch_face_data(video_path, [clips[i]],
                        lambda m: self.log(f"    {m}"))
                    if face_data:
                        clips[i]["x_offset"] = face_data[0].get("x_offset", 16)
                        clips[i]["face_detected"] = face_data[0].get("face_detected", False)
                        clips[i]["face_tracking"] = face_data[0]
                        self.log(f"  Segment {i+1}: face detected={face_data[0].get('face_detected', False)}, x_offset={clips[i]['x_offset']}")
                    else:
                        clips[i]["x_offset"] = 16
                        clips[i]["face_detected"] = False
                        self.log(f"  Segment {i+1}: No face data, using default center x_offset=16")
        except Exception as e:
            import traceback
            self.log(f"  CV error: {e}")
            self.log(f"  CV traceback: {traceback.format_exc()}")
            for clip in clips:
                clip["x_offset"] = 16
                clip["face_detected"] = False

        return clips

    def _stage_render(self, clips: list) -> list:
        rendered_clips = []
        downloaded = self.downloaded_segments if hasattr(self, 'downloaded_segments') else []

        if not clips and downloaded:
            self.log("  WARNING: No clips from CV stage, creating default center-crop clips")
            for i, seg in enumerate(downloaded):
                clips.append({
                    "start": 0,
                    "end": SURGICAL_DOWNLOAD_SECONDS,
                    "x_offset": 16,
                    "face_detected": False,
                    "caption": "Viral moment",
                    "viral_title": "Viral Clip"
                })

        if not clips:
            self.log("  ERROR: No clips to render")
            return []

        try:
            from ..pipeline.renderer import render_all_clips

            for i, seg in enumerate(downloaded):
                if not os.path.exists(seg["path"]):
                    self.log(f"  Skipping segment {i+1}: file not found")
                    continue

                if i < len(clips):
                    clip_data = clips[i].copy()
                else:
                    clip_data = clips[-1].copy() if clips else {"start": 0, "end": SURGICAL_DOWNLOAD_SECONDS, "x_offset": 16}

                clip_data["creative_options"] = self.creative_options
                seg_start = seg.get("start", 0)
                seg_end = seg.get("end", 0)
                clip_data["start"] = max(0, clip_data.get("start", 0) - seg_start)
                clip_data["end"] = min(seg_end - seg_start, clip_data.get("end", SURGICAL_DOWNLOAD_SECONDS) - seg_start)

                if "x_offset" not in clip_data:
                    clip_data["x_offset"] = 16

                self.log(f"  Rendering clip {i+1}/{len(downloaded)}: {clip_data['start']:.1f}s-{clip_data['end']:.1f}s")

                video_id = f"surgical_{self.task_id[:8]}_{i+1}"
                task_id = f"{self.task_id}_{i+1}"

                result = render_all_clips(
                    seg["path"],
                    [clip_data],
                    video_id,
                    task_id,
                    lambda m: self.log(f"    {m}")
                )

                if result:
                    rendered_clips.extend(result)
        except Exception as e:
            self.log(f"  Render error: {e}")

        if not rendered_clips and clips:
            self.log("  ERROR: Rendering failed")

        return rendered_clips


def _step_progress_range(step_number: int) -> tuple[int, int, int, str]:
    """Return (step_number, progress_start, progress_end, step_name) for a step.
    Used to fill sub-step progress within the step's allocated range."""
    for s in PIPELINE_STEPS:
        if s["number"] == step_number:
            return s["number"], s["progress_start"], s["progress_end"], s["name"]
    return step_number, 0, 100, "Processing"


def create_progress_callback(task_id: str):
    """Build a progress callback that:
    - Sets step_number + step_name when step changes
    - Computes progress% from step_number, and refines it within the step's
      range using a sub_progress value (0-1) so "downloading segment 2/3"
      visually advances the bar instead of looping
    - Records the message as current_step
    """
    last_step = {"value": 0}
    sub_counter = {"value": 0.0, "step": 0, "denominator": 1}

    def callback(message: str, step: int = None, sub_progress: float = None, progress: int = None):
        print(f"[YouTubePipeline:{task_id[:8]}] {message}", flush=True)
        # Backward-compat: legacy callers (v1 funnel + orchestrator completion
        # notifications) pass `progress=N` as a literal 0-100 value. Map that
        # to a direct progress override so old code keeps working.
        if progress is not None and 0 <= int(progress) <= 100:
            if task_id not in progress_logs:
                progress_logs[task_id] = []
            progress_logs[task_id].append({
                "timestamp": __import__('datetime').datetime.now().isoformat(),
                "message": message,
            })
            return task_store.update_task(
                task_id, current_step=message, progress=int(progress),
            )

        if task_id not in progress_logs:
            progress_logs[task_id] = []
        progress_logs[task_id].append({
            "timestamp": __import__('datetime').datetime.now().isoformat(),
            "message": message
        })

        updates = {"current_step": message}

        # Explicit progress override via step=N where N > 100 (legacy hack)
        if isinstance(step, (int, float)) and step > 100:
            updates["progress"] = int(step)
            return task_store.update_task(task_id, **updates)

        if step is not None:
            step_num, p_start, p_end, step_name = _step_progress_range(int(step))
            updates["step_number"] = step_num
            updates["step_name"] = step_name
            if sub_progress is None:
                updates["progress"] = p_start
            last_step["value"] = int(step)

        if sub_progress is not None and 0.0 <= float(sub_progress) <= 1.0:
            step_num, p_start, p_end, _ = _step_progress_range(last_step["value"] or 1)
            fill = p_start + (p_end - p_start) * float(sub_progress)
            updates["progress"] = int(fill)

        task_store.update_task(task_id, **updates)
    return callback


async def run_youtube_orchestrator(
    task_id: str,
    url: str,
    callback,
    platform: str = "tiktok",
    caption_font: str = "studio",
    caption_style: Optional[dict] = None,
    requested_clip_count: Optional[int] = None,
    max_source_duration_s: Optional[int] = None,
    llm_provider_preference: Optional[str] = None,
    hyperframes_offset: int = 0,
    tail_buffer_seconds: float = 0.0,
    thumbnail_outro_seconds: float = 4.0,
    enable_editing: Optional[bool] = None,
    creative_options: Optional[dict] = None,
    rights_context: Optional[dict] = None,
    on_clip=None,
    consume_settings=None,
    durable_task_id: Optional[str] = None,
):
    """New pipeline path (PIPELINE_VERSION=2) — transcript-first selection.

    Flow (the "v3" pipeline):
      1. Try YouTube captions via yt-dlp (FREE, no audio download)
      2. If captions succeed: build candidate moments from word density + pauses
      3. If captions fail: transcribe audio with Whisper and build the same
         transcript-driven candidates
      4. Run the rest of the pipeline (surgical, render) on top moments
      5. LLM (claude/deepseek) picks 2-5 with strict JSON, low token cost
      6. Apply platform-specific duration + caption style (NEW 2026-06-15)

    The LLM receives timestamped transcript text. Audio is downloaded only when
    captions are unavailable and Whisper must produce that transcript.

    `platform` is one of "tiktok" | "reels" | "shorts". Default = "tiktok".
    """
    def _bridge(stage: str, msg: str) -> None:
        try:
            step = int(stage) if str(stage).isdigit() else None
        except Exception:
            step = None
        try:
            callback(msg, step=step)
        except Exception:
            pass

    if rights_context is not None:
        creative_options = {**(creative_options or {}), "copyright_check": True, "rights_context": rights_context}

    # --- STAGE 1 + 2 (combined): caption-first signal extraction ---
    # Try captions first; if they fail, Whisper supplies a transcript.
    callback("Fetching captions and source metadata...", step=1, sub_progress=0.0)

    creative_options = creative_options or {}
    if creative_options.get("source_window") and not creative_options.get("window_fetch"):
        from ..pipeline import window_fetch
        creative_options["window_fetch"] = window_fetch.mode_for(
            task_id, None, creative_options["source_window"],
        )

    def _detect_source_moments():
        # Import and run in a worker. yt-dlp and transcript parsing
        # are synchronous and must never block FastAPI's status/health loop.
        from ..pipeline.moment_detector import detect_moments

        def duration_lookup():
            from ..pipeline.source_window import youtube_id
            video_id = youtube_id(url)
            if not video_id:
                return 0
            return _lookup_duration_sync(video_id)

        return detect_moments(
            source=url,
            duration_lookup=duration_lookup,
            task_id=task_id,
            max_source_duration_s=max_source_duration_s,
            source_window=(creative_options or {}).get("source_window"),
            source_percent=(creative_options or {}).get("source_percent"),
            log=lambda m: callback(m, step=1, sub_progress=0.5),
        )

    moments, info = await asyncio.to_thread(_detect_source_moments)
    info["creative_options"] = creative_options or {}
    if (creative_options or {}).get("niche"):
        info["niche"] = creative_options["niche"]

    source_duration = float(info.get("duration_s") or 0)
    window = (creative_options or {}).get("source_window")
    if creative_options and creative_options.get("source_percent"):
        window = resolve_percent(creative_options["source_percent"], source_duration)
        creative_options["source_window"] = window
    # Keep absolute source timestamps for downloads, but budget only the selection.
    if window:
        effective_end = min(window[1], source_duration) if source_duration > 0 else window[1]
        selected_duration = max(0.0, effective_end - window[0])
    else:
        selected_duration = source_duration
    task_store.update_task(task_id, source_duration_s=selected_duration)
    if max_source_duration_s and selected_duration > max_source_duration_s:
        subject = "Selected range" if window else "Video"
        raise RuntimeError(
            f"SOURCE_TOO_LONG: {subject} exceeds your plan limit. "
            f"Select up to {max_source_duration_s // 60} minutes and try again."
        )
    if window and (moments or info.get("transcript")):
        moments, info = focus_source(moments, info, window)
    if not moments:
        # Check if this is a cookie/auth error by looking at info
        auth_error = info.get("auth_error") or (
            "sign in" in str(info.get("error", "")).lower()
            if info.get("error") else False
        )
        if auth_error:
            raise RuntimeError(
                "YOUTUBE_AUTH_EXPIRED: YouTube requested sign-in. Please retry later or upload the video file."
            )
        if info.get("failure_stage") == "audio_download":
            raise RuntimeError(
                "YouTube captions were unavailable and we couldn't download the audio. "
                "Please retry later or upload the video file."
            )
        if info.get("failure_stage") == "transcription":
            raise RuntimeError("We couldn't transcribe the downloaded audio. Please retry later.")
        raise RuntimeError(
            "No usable speech or clip moments could be extracted from this video. "
            "Please retry or try a different video."
        )

    if consume_settings:
        selected = await consume_settings("selection")
        niche = (selected.get("creative_options") or {}).get("niche")
        if niche:
            creative_options = {**(creative_options or {}), "niche": niche}
            info["creative_options"] = creative_options
            info["niche"] = niche
    callback("Source analyzed", step=1, sub_progress=1.0)
    from ..pipeline.clip_count import resolve_target_clip_count
    target_clip_count = resolve_target_clip_count(
        selected_duration,
        requested_clip_count,
    )
    callback(
        f"Selecting the best {target_clip_count} clip(s) "
        f"({'user choice' if requested_clip_count is not None else 'automatic by video length'})",
        step=2,
        sub_progress=0.9,
    )
    callback(
        f"Built {len(moments)} candidate moments from "
        f"{'captions (no audio download)' if info['source'] == 'captions' else 'Whisper transcript'}",
        step=2,
        sub_progress=1.0,
    )

    # --- STAGE 3: download the source video so we can extract audio per moment
    # (PIPELINE_STEPS slot 3 is "Transcribing audio" — collapsed with stage 1
    # since we read captions first; we still update the slot so the bar moves
    # smoothly through the 20-60% range).
    callback("Preparing source media for clip extraction...", step=3, sub_progress=0.5)

    # --- STAGE 3-5: surgical download of top moments ---
    # Intelligently filter out intro banter for long videos (>180s)
    INTRO_FILLER_PHRASES = (
        "welcome back", "welcome to", "today's episode", "today we are", "today we have",
        "sponsored by", "hit subscribe", "in this video", "leave a comment", "let's get into it",
        "before we begin", "before we start", "hey guys", "make sure to subscribe"
    )
    is_long_form = float(info.get("duration_s", 0)) > 180.0
    filtered_moments = []
    for m in moments:
        if is_long_form and m.start < 45.0:
            snippet_lower = (m.snippet or "").lower()
            if any(phrase in snippet_lower for phrase in INTRO_FILLER_PHRASES):
                continue
        filtered_moments.append(m)

    active_moments = filtered_moments if len(filtered_moments) >= 3 else moments
    # The LLM chooses from a richer shortlist than before: the deterministic
    # pre-filter (added in _run_moment_pipeline) keeps at most 12 clean windows.
    from ..pipeline.clip_count import director_candidate_cap
    top_for_surgery = active_moments[:director_candidate_cap(target_clip_count)]
    surgical_candidates = []
    for m in top_for_surgery:
        surgical_candidates.append({
            "start": m.start,
            "end": m.end,
            "hook_score": m.score,
            "components": {"signal": m.score, "type": m.signal_type},
            "reason": m.snippet,
            "surgical_padding_s": 2.0,  # 2s extra context on each side
            "source_url": url,
        })

    # --- STAGE 6: LLM taste select (strict JSON, low token) ---
    callback("Asking LLM to pick the 2-5 most viral moments...", step=6)
    video_meta = {
        "title": (
            info.get("title")
            or (info.get("transcript") or {}).get("title")
            or None
        ),
        "channel": (
            info.get("channel")
            or (info.get("transcript") or {}).get("channel")
            or None
        ),
        "description": info.get("video_description") or None,
        "duration_s": info.get("duration_s", 0),
        "source": info.get("source", "unknown"),
        "niche": info.get("niche", "general"),
        "content_type": info.get("content_type", "story"),
        "story_plan": info.get("story_plan") or {},
    }
    # Build the prompt. Use the new archetype-aware prompt (2026-06-15) when
    # we have enough moments to give the LLM context. Fall back to the legacy
    # moment prompt for edge cases.
    # SIMPLIFIED 2026-06-15: dropped per-platform prompt guidance. All platforms
    # (TikTok/Reels/Shorts) now share the same selection policy.
    try:
        import random
        from ..taste.icl import build_relativsauce_prompt
        orig_transcript_segs = info.get("transcript", {}).get("segments") if info.get("transcript") else None

        # 5% exploration policy
        is_experiment_run = (random.random() < 0.05)
        if is_experiment_run:
            _bridge("taste", "🎲 RelatiVSauce: 5% exploration active — testing high-variance wildcard hook")
        else:
            from ..taste.icl import RELATIVSAUCE_PROMPT_SHA256
            _bridge(
                "taste",
                "🎯 RelatiVSauce V2 loaded from backend/taste/RelatiVSauce.md "
                f"(sha256={RELATIVSAUCE_PROMPT_SHA256[:12]})",
            )

        prompt = build_relativsauce_prompt(
            transcript_segments=orig_transcript_segs or [],
            moments=moments,
            video_meta=video_meta,
            is_experiment=is_experiment_run,
            max_picks=target_clip_count,
        )
    except Exception as e:
        _bridge("taste", f"RelatiVSauce prompt fallback: {e}")
        from ..taste.icl import build_moment_prompt
        prompt = build_moment_prompt(moments, video_meta, max_picks=target_clip_count)
    # NOTE: selection runs on the fixed provider chain (Anthropic Haiku 5.5 ->
    # OpenRouter Haiku 5.5 -> Jarvislabs DeepSeek -> OpenRouter DeepSeek). When
    # no key is configured the chain logs one clear line and the energy/moment
    # fallback below is used; the provider name is logged and stored either way.

    loop = asyncio.get_event_loop()

    def render_settings(phase):
        return asyncio.run_coroutine_threadsafe(consume_settings(phase), loop).result(timeout=30)

    from ..services.jarvis_render import with_warmup
    final_clips = await loop.run_in_executor(
        None,
        lambda: with_warmup(
            _run_moment_pipeline,
            **({"render_settings": render_settings} if consume_settings else {}),
            url=url,
            task_id=task_id,
            moments=moments,
            top_for_surgery=top_for_surgery,
            prompt=prompt,
            video_meta=video_meta,
            video_duration_s=info.get("duration_s", 0),
            callback=callback,
            info=info,
            platform=platform,
            caption_font=caption_font,
            caption_style=caption_style,
            target_clip_count=target_clip_count,
            explicit_clip_request=requested_clip_count,
            durable_task_id=durable_task_id,
            tail_buffer_seconds=tail_buffer_seconds,
            thumbnail_outro_seconds=thumbnail_outro_seconds,
            llm_provider_preference=llm_provider_preference,
            hyperframes_offset=hyperframes_offset,
            enable_editing=enable_editing,
            creative_options=creative_options,
            on_clip=on_clip,
        ),
    )
    return final_clips


def _public_clip(c: dict, info: dict, task_id: str, clip_index: int) -> dict:
    """Strip non-serializable / circular fields from a rendered clip.

    Single helper for both the progressive ``/status`` payload and the final
    completion payload, so a clip shown while the batch is still running is
    byte-identical to the one delivered at the end.
    """
    payload = c.get("edit_engine") or _build_edit_engine_payload(
        c, info or {}, task_id, clip_index + 1
    )
    clean = {k: v for k, v in c.items() if k not in ("face_data", "transcript")}
    if "creative_options" in clean:
        clean["creative_options"] = {k: v for k, v in (clean["creative_options"] or {}).items() if k not in {"library_media", "rights_context"}}
    if payload:
        clean["edit_engine"] = payload
    # SIMPLIFIED 2026-06-15: `platform` is now cosmetic/analytics-only.
    # All clips are the same selection policy.
    clean["platform"] = "universal"
    return clean


def _build_edit_engine_payload(
    clip: dict,
    info: dict,
    task_id: str,
    clip_index: int,
) -> Optional[dict]:
    """Translate a product clip into the payload the edit-engine bridge reads.

    Contract: docs/MULTI_AGENT_PLAN.md 2.3. Delegates to
    ``backend.pipeline.edit_payload`` so the builder is importable (and testable)
    without FastAPI. Caption-only transcripts get estimated word timings there,
    clearly logged, instead of returning ``None`` and silently disabling the
    Hyperframes bridge.
    """
    return build_edit_engine_payload(clip, info, task_id, clip_index)


def _run_moment_pipeline(
    url: str,
    task_id: str,
    moments,
    top_for_surgery,
    prompt: str,
    video_meta: dict,
    video_duration_s: float,
    callback,
    info: dict,
    platform: str = "tiktok",
    caption_font: str = "studio",
    caption_style: Optional[dict] = None,
    target_clip_count: int = 2,
    explicit_clip_request: Optional[int] = None,
    tail_buffer_seconds: float = 0.0,
    thumbnail_outro_seconds: float = 4.0,
    llm_provider_preference: Optional[str] = None,
    hyperframes_offset: int = 0,
    enable_editing: Optional[bool] = None,
    creative_options: Optional[dict] = None,
    on_clip=None,
    gpu_lease=None,
    durable_task_id: Optional[str] = None,
    render_settings=None,
) -> dict:
    """Run the surgical download + LLM select + render in a thread.

    Selection is: deterministic pre-filter (word snapping, IoU dedupe, hook
    density/payoff/novelty/energy/pause scoring) -> V3 prompt -> provider chain.
    When no provider is configured or every provider fails, the chain logs why
    and this falls back to the top-N moments by score; the provider used is
    stored as `llm_provider` on the task result and on every clip.
    """
    from ..pipeline import surgical as surgical_stage
    from ..pipeline import renderer as renderer_module
    from ..pipeline.platforms import (
        adjust_clip_to_format as adjust_clip_for_platform,
        apply_finishing_window, style_caption, limit_hashtags,
    )
    from datetime import datetime
    from ..taste.staged_selection import director_generate
    call_with_fallback = timed("llm")(director_generate)
    from ..taste.selector import story_metadata
    from ..taste.staged_selection import scout_candidates
    import engine_config
    from ..taste.icl import parse_moment_response

    if creative_options:
        info["creative_options"] = dict(creative_options)

    # SIMPLIFIED 2026-06-15: All platforms (TikTok/Reels/Shorts) now share the
    # same selection policy. The `platform` param is kept for
    # analytics logging but doesn't change output. The functions above are
    # aliased to the universal format variants.

    INTRO_FILLER_PHRASES = (
        "welcome back", "welcome to", "today's episode", "today we are", "today we have",
        "sponsored by", "hit subscribe", "in this video", "leave a comment", "let's get into it",
        "before we begin", "before we start", "hey guys", "make sure to subscribe"
    )
    is_long_form = (video_duration_s > 180.0) if video_duration_s else (float(info.get("duration_s", 0)) > 180.0 if info else False)

    def _bridge(stage_or_msg: str, msg: str = None, step: int = None, sub_progress: float = None) -> None:
        """Bridge accepts (stage, msg) or just (msg) — the renderer uses a
        single-arg progress callback, but the orchestrator stages use
        (stage, msg). Pass through to the main callback with step/sub_progress
        so the progress bar advances within the step's range.
        """
        try:
            if msg is not None and os.getenv("PIPELINE_ROLE") in {"free", "premium"}:
                if stage_or_msg in {"render", "video_dl"}:
                    step = 8
                elif step == 4:
                    step = 6
            if msg is None:
                callback(stage_or_msg, step=step, sub_progress=sub_progress)
            else:
                callback(msg, step=step, sub_progress=sub_progress)
        except Exception:
            pass

    # Candidate selection is transcript-first. Do not download and analyze the
    # same moments as audio before the LLM: the full timestamped transcript is
    # already in the prompt and the video pass below supplies render media.
    #
    # Candidates carry the signal-layer features the V3 prompt promises
    # (hook_score, energy, replay, narrative_unit, words_per_second,
    # pause_before/after) instead of a bare timestamp list.
    def _words_per_second(text: str, duration: float) -> float:
        words = [w for w in str(text or "").split() if w.strip()]
        return round(len(words) / duration, 2) if duration > 0 else 0.0

    moment_dicts = []
    for m in top_for_surgery:
        duration = max(0.001, float(m.end) - float(m.start))
        moment_dicts.append({
            "index": m.index,
            "start": m.start,
            "end": m.end,
            "hook_score": m.score,
            "energy": m.score,
            "replay": None,
            "narrative_unit": 1.0 if "density" in str(m.signal_type or "") else 0.6,
            "words_per_second": _words_per_second(m.snippet, duration),
            "pause_before": None,
            "pause_after": None,
            "snippet": m.snippet,
            "signal_type": m.signal_type,
            "components": {"signal": m.score, "type": m.signal_type},
            "reason": m.snippet,
        })
    segments = []
    _bridge(
        "surgical",
        "Transcript candidates ready; optional audio cues run in the signal stage",
        step=4,
        sub_progress=0.8,
    )

    # 2. Engagement Signal Layer + Narrative Unit Segmentation + LLM Discovery
    _bridge("taste", "Analyzing engagement signals & narrative units...")
    import time
    from ..signals import (
        fetch_youtube_replay_signal,
        extract_transcript_density_signal,
        fuse_signals,
    )
    from ..segmentation import build_narrative_units
    from ..segmentation.recovery import select_checked_stories
    from ..taste.icl import (
        build_selection_prompt_v3,
        parse_moment_response_with_retry,
    )
    from ..taste.prefilter import extract_words, prefilter_candidates
    from ..utils.config import LONG_VIDEO_THRESHOLD_S

    active_window = (creative_options or {}).get("source_window")
    dur_s = float(video_duration_s or 0)
    if dur_s > 0:
        from ..utils.task_store import task_store as _ts
        from ..utils.time_estimate import estimate_initial_task_seconds as _est_init
        _ts.update_task(
            task_id,
            base_estimate_seconds=_est_init(
                target_clip_count,
                enable_editing=bool(enable_editing if enable_editing is not None else True),
                video_duration_s=active_window[1] - active_window[0] if active_window else dur_s,
            ),
        )
    orig_transcript = info.get("transcript") or {}
    all_orig_segs = orig_transcript.get("segments") or []

    # 2a. Fetch signals in parallel/safe execution
    sig_start_t = time.time()
    raw_signals = {
        "youtube_replay": fetch_youtube_replay_signal(url),
        "transcript_density": extract_transcript_density_signal(orig_transcript, dur_s),
    }
    # The full source can be hours long. Reuse Whisper audio by default, but
    # require an explicit opt-in to fetch it solely for optional scout cues.
    energy_enabled = engine_config.env_bool("AUDIO_ENERGY_ENABLED", True)
    if (energy_enabled and not info.get("audio_path") and not active_window
            and engine_config.env_bool("SCOUT_DOWNLOAD_AUDIO", False)):
        try:
            with timed("download"):
                audio = _download_audio(url, task_id, lambda message: _bridge("audio", message))
            if audio:
                info["audio_path"] = str(audio)
        except Exception as exc:
            _bridge("audio", f"Audio cues unavailable: {type(exc).__name__}; transcript-only scouting")
    if energy_enabled and info.get("audio_path"):
        try:
            from ..signals.audio_energy import extract_audio_energy_signal
            with timed("audio_cues"):
                raw_signals["audio_energy"] = extract_audio_energy_signal(info["audio_path"])
        except Exception as exc:
            _bridge("signals", f"Optional audio cues unavailable: {type(exc).__name__}")
    fusion_res = fuse_signals(raw_signals, dur_s)
    sig_elapsed_s = time.time() - sig_start_t

    # 2b. Build narrative units
    narrative_units = build_narrative_units(orig_transcript)

    # Stage 1 scouts every overlapping window, including quiet middle/late stories.
    is_long_video = dur_s >= LONG_VIDEO_THRESHOLD_S
    hot_regions = None
    compressed_summary = None
    transcript_segs_for_prompt = all_orig_segs
    # Start accounting before scouting, so both selection stages are included.
    from ..llm.cost_control import cost_status
    selection_cost_before = float(cost_status().get("spent_today_usd", 0.0))
    backfill_reserves = max(0, min(3, engine_config.env_int("RENDER_BACKFILL_RESERVES", 2)))
    max_backfills_per_slot = max(0, engine_config.env_int("RENDER_MAX_BACKFILLS_PER_SLOT", 2))
    backfill_timeout = engine_config.env_float("RENDER_BACKFILL_TIMEOUT_SECONDS", 300)
    if (not engine_config.env_bool("RENDER_BACKFILL_ENABLED", True)
            or not max_backfills_per_slot or backfill_timeout <= 0):
        backfill_reserves = 0
    from ..pipeline.copyright_check import BUDGET
    budget = BUDGET if (creative_options or {}).get("copyright_check") is True else None
    with timed("selection"), timed("scout"):
        scouts = scout_candidates(
            all_orig_segs, raw_signals.get("audio_energy") or [],
            requested_count=target_clip_count, alternate_count=backfill_reserves, max_duration=budget,
            video_meta=video_meta,
            compressed_summary=compressed_summary,
            report=lambda message: _bridge("taste", message),
        )
    if scouts:
        moment_dicts = [{**c, "index": i + 1, "hook_score": c.get("score", .4),
                        "reason": c.get("snippet", ""), "signal_type": "narrative"}
                       for i, c in enumerate(scouts)] + moment_dicts
    _bridge("taste", f"Scout covered {len(all_orig_segs)} segments; {len(scouts)} story candidates")

    # 2d. Deterministic pre-filter, then the V3 selection prompt.
    #
    # The pre-filter snaps every window to word boundaries, drops mid-word
    # cuts, dead/duplicate windows and windows with >40% silence, and ranks by
    # 0.35*hook_density(3s) + 0.25*payoff + 0.20*novelty + 0.10*energy +
    # 0.10*pause_quality. The LLM chooses taste from at most 12 clean windows.
    prefilter_words = extract_words(orig_transcript)

    def _boundary_pause(candidate: dict, before: bool) -> Optional[float]:
        start = float(candidate.get("start", 0))
        end = float(candidate.get("end", 0))
        if before:
            previous = [w for w in prefilter_words if float(w["end"]) <= start]
            if previous:
                return round(start - max(float(w["end"]) for w in previous), 2)
        else:
            upcoming = [w for w in prefilter_words if float(w["start"]) >= end]
            if upcoming:
                return round(min(float(w["start"]) for w in upcoming) - end, 2)
        return None

    def _narrative_unit_score(candidate: dict) -> float:
        start = float(candidate.get("start", 0))
        end = float(candidate.get("end", 0))
        overlapping = [u for u in narrative_units if u.end > start and u.start < end]
        if not overlapping:
            return 0.0
        fully_inside = [
            u for u in overlapping
            if u.start >= start - 0.05 and u.end <= end + 0.05
        ]
        return round(len(fully_inside) / len(overlapping), 3)

    for cand in moment_dicts:
        # Real boundary pauses and narrative completeness from the transcript;
        # `hook_score`/`energy` come from the fused moment score (the only
        # per-moment scalar the signal layer exposes today).
        cand["pause_before"] = _boundary_pause(cand, before=True)
        cand["pause_after"] = _boundary_pause(cand, before=False)
        cand["narrative_unit"] = _narrative_unit_score(cand)
        try:
            heat_idx = min(
                len(fusion_res.heat_scores) - 1,
                max(0, int(float(cand.get("start", 0)) // 5.0)),
            )
            if fusion_res.heat_scores:
                cand["replay"] = float(fusion_res.heat_scores[heat_idx])
        except (TypeError, ValueError, IndexError):
            pass

    # The director should rate a wide field, not a fixed dozen. Scale the
    # shortlist with the requested count (6 candidates per clip, floor 12,
    # cap 24) so a 4-clip request can rank four strong moments out of more of
    # the video instead of choosing from whatever the top 12 happened to hold.
    from ..pipeline.clip_count import director_candidate_cap
    director_candidate_limit = director_candidate_cap(target_clip_count, backfill_reserves)

    filtered_candidates = prefilter_candidates(
        moment_dicts, words=prefilter_words, top_k=director_candidate_limit
    )
    if moment_dicts and not filtered_candidates:
        # Older transcripts without word timings can trip the 6-words-in-3s
        # gate on short snippets. Keep the ranked/deduped set rather than send
        # an empty prompt, and say so in the log.
        filtered_candidates = prefilter_candidates(
            moment_dicts,
            words=prefilter_words,
            top_k=director_candidate_limit,
            min_words_first_3s=1,
            max_silence_ratio=1.0,
        )
        _bridge(
            "taste",
            "Pre-filter kept 0 strict candidates; relaxed the word/silence gate "
            "(transcript has no usable word timings)",
        )
    _bridge(
        "taste",
        f"Pre-filter: {len(moment_dicts)} moments -> {len(filtered_candidates)} clean candidates "
        f"(word-snapped, IoU<=0.5, scored)",
        step=4,
        sub_progress=0.82,
    )

    prompt = build_selection_prompt_v3(
        filtered_candidates,
        video_meta,
        max_picks=target_clip_count, alternate_picks=backfill_reserves,
        compressed_summary=compressed_summary,
        hot_regions=hot_regions, max_duration=budget,
    )

    picks = []
    ordered_picks = []
    provider_used = None
    _bridge("taste", "Calling LLM with narrative micro-story prompt...", step=4, sub_progress=0.85)

    cost_before_usd = 0.0
    try:
        from ..llm.cost_control import cost_status
        cost_before_usd = selection_cost_before
    except Exception:
        pass

    try:
        try:
            with timed("selection"):
                text, provider_used = call_with_fallback(prompt, provider_override=llm_provider_preference)
            # Parse once, preserving any complete picks recovered from partial JSON.
            picks = parse_moment_response(
                text, transcript_segments=transcript_segs_for_prompt,
                max_picks=target_clip_count, alternate_picks=backfill_reserves,
            ) if text else None
        except Exception as exc:
            # Keep validation and render errors outside this recovery boundary.
            _bridge("taste", f"Director unavailable ({type(exc).__name__})", step=4, sub_progress=0.86)
            picks = None

        if not picks:
            provider_used = None
            _bridge("taste", "Checking transcript reserves without a paid retry", step=4, sub_progress=0.87)
            # No director assessment. Only consider prefiltered transcript spans
            # through the same boundary, length, overlap and rights checks.
            from ..segmentation.recovery import transcript_reserves
            picks = select_checked_stories(
                transcript_reserves(filtered_candidates), narrative_units,
                target=target_clip_count, window=active_window, duration=dur_s,
                max_duration=budget, reserve_count=backfill_reserves,
                report=lambda msg: _bridge("taste", msg),
            )
            ordered_picks = list(picks)
        else:
            _bridge("taste", f"Selection provider: {provider_used}", step=4, sub_progress=0.86)
            _bridge("taste", f"LLM ({provider_used}) suggested {len(picks)} candidate story arcs",
                    step=4, sub_progress=0.92)

            from ..taste.staged_selection import recover_omitted_candidates
            try:
                picks = recover_omitted_candidates(
                    picks, filtered_candidates, target_clip_count,
                    lambda recovery: call_with_fallback(recovery, provider_override=llm_provider_preference),
                    lambda raw: parse_moment_response(raw, transcript_segments=transcript_segs_for_prompt),
                    prompt, report=lambda msg: _bridge("taste", msg),
                )
            except Exception as exc:
                _bridge("taste", f"Omitted candidate recovery skipped ({type(exc).__name__})")

            # 2e. Boundary refinement + Length policy + Dedup + Check pass
            chosen_count = sum(1 for p in picks if p.get("chosen") is not False)
            if picks:
                _bridge(
                    "taste",
                    f"Director picks: {len(picks)} assessed, {chosen_count} chosen; "
                    f"{len(picks) - chosen_count} rejected candidates",
                )
            # Chosen stories win first; rejected-but-assessed candidates are a
            # reserve when the director rejected too aggressively. Deterministic
            # boundary/length/check passes still decide whether a reserve is
            # usable, so this never fabricates filler.
            ordered_picks = sorted(
                picks,
                key=lambda p: (
                    p.get("chosen") is False,
                    -float(p.get("score", p.get("final_score", 0.0)) or 0.0),
                ),
            )

            for p in ordered_picks:
                candidate_index = int(p.get("moment_index", 0)) - 1
                if 0 <= candidate_index < len(filtered_candidates):
                    candidate = filtered_candidates[candidate_index]
                    p.setdefault("start", float(candidate["start"]) + float(p.get("trim_start", 0)))
                    p.setdefault("end", float(candidate["end"]) + float(p.get("trim_end", 0)))
                    for key, value in story_metadata(candidate).items():
                        if not p.get(key) or p[key] in ("general", "story"):
                            p[key] = value
                c_start = float(p.get("start", 0))
                idx = min(len(fusion_res.heat_scores) - 1, max(0, int(c_start // 5.0)))
                p["heat_score"] = float(fusion_res.heat_scores[idx]) if len(fusion_res.heat_scores) > 0 else 0.5
                # The director's calibrated 0-100 rating is the ranking signal;
                # heat only breaks near-ties. Without this the composite scored
                # every pick as 5/10 editorial and ranked by replay heat alone.
                raw_director_score = p.get("score")
                if raw_director_score in (None, ""):
                    # Recovered/legacy picks may only carry confidence (0-1).
                    raw_director_score = p.get("confidence")
                    if raw_director_score not in (None, ""):
                        try:
                            raw_director_score = float(raw_director_score) * 100.0
                        except (TypeError, ValueError):
                            raw_director_score = None
                if raw_director_score not in (None, ""):
                    try:
                        p["llm_score"] = max(0.0, min(100.0, float(raw_director_score)))
                    except (TypeError, ValueError):
                        pass

            picks = select_checked_stories(
                ordered_picks, narrative_units, target=target_clip_count, window=active_window,
                duration=dur_s, max_duration=budget, report=lambda msg: _bridge("taste", msg),
                reserve_count=backfill_reserves,
            )
            # A user who explicitly asked for N clips should receive N clips.
            # The director's chosen flags are unreliable across response
            # formats (the V2 clip schema has none), so top up on the real
            # outcome: if validation kept fewer than N, add candidates the
            # director never scored and let the same boundary, length, overlap
            # and check passes accept or reject them. Nothing is invented.
            if explicit_clip_request is not None and len(picks) < target_clip_count:
                from ..segmentation.recovery import selection_top_up
                spare = selection_top_up(
                    picks, ordered_picks, filtered_candidates, target_clip_count,
                )
                if spare:
                    _bridge(
                        "taste",
                        f"Requested {explicit_clip_request} clips: validation kept "
                        f"{len(picks)}; adding {len(spare)} best-effort reserve(s)",
                    )
                    picks = select_checked_stories(
                        ordered_picks + spare, narrative_units, target=target_clip_count,
                        reserve_count=backfill_reserves,
                        window=active_window, duration=dur_s, max_duration=budget,
                        report=lambda msg: _bridge("taste", msg),
                    )
        def recover_unused(occupied, missing):
            from ..segmentation.recovery import unused_transcript_stories
            # A shortlisted window can be too long or too short. Its unused
            # sentences remain eligible unless the director rejected that beat.
            rejected = [p for p in ordered_picks if p.get("chosen") is False
                        and p.get("role") != "alternate" and "start" in p and "end" in p]
            rejected_indices = {int(p.get("moment_index") or 0) for p in rejected}
            rejected.extend(c for i, c in enumerate(filtered_candidates, 1) if i in rejected_indices)
            return unused_transcript_stories(
                narrative_units, rejected + occupied, missing=missing, window=active_window,
                duration=dur_s, max_duration=budget, skip_phrases=INTRO_FILLER_PHRASES,
            )

        if len(picks) < target_clip_count and narrative_units:
            extra = recover_unused(picks, target_clip_count - len(picks))
            picks.extend(extra)
            _bridge("taste", f"Recovered {len(extra)} unused transcript stories, "
                             f"{len(picks)} of {target_clip_count} requested")
        if not picks and filtered_candidates:
            # Last resort for a total miss. Never reuse a weak reject to pad a partial set.
            from ..segmentation.recovery import transcript_reserves
            picks = select_checked_stories(
                transcript_reserves(filtered_candidates), narrative_units,
                target=1, window=active_window, duration=dur_s,
                max_duration=budget, report=lambda msg: _bridge("taste", msg),
            )
    except Exception as e:
        _bridge("taste", f"Story selection failed: {type(e).__name__}; no automatic paid retry",
                step=4, sub_progress=0.95)
        clip_diagnostics.record(-1, "selection", "STORY_SELECTION_FAILED")
        raise RuntimeError("STORY_SELECTION_FAILED: Haiku could not return valid stories. No clips rendered.") from e

    # Compute per-run LLM cost
    cost_after_usd = cost_before_usd
    try:
        from ..llm.cost_control import cost_status
        cost_after_usd = float(cost_status().get("spent_today_usd", 0.0))
    except Exception:
        pass
    run_cost_usd = max(0.0, cost_after_usd - cost_before_usd)
    _bridge("taste", f"LLM cost this run: ${run_cost_usd:.4f} (provider: {provider_used or 'none'})",
            step=4, sub_progress=0.95)

    # The prompt numbers candidates 1..N; map that position back to the
    # original Moment so titles/signal types still resolve.
    from types import SimpleNamespace
    moment_by_prompt_index = {
        position: SimpleNamespace(**{**candidate, "snippet": candidate.get("snippet", ""),
                                      "signal_type": candidate.get("signal_type", "narrative")})
        for position, candidate in enumerate(filtered_candidates, 1)
    }

    from ..segmentation.dedup_rank import calculate_overlap_ratio
    all_checked_clips: List[Dict] = []
    if picks:
        for p in picks:
            idx = int(p.get("moment_index", 0)) - 1
            if 0 <= idx < len(filtered_candidates):
                p = {**story_metadata(filtered_candidates[idx]), **p}
            m = moment_by_prompt_index.get(int(p.get("moment_index", 0)))
            conf = float(p.get("confidence", 0.0))
            is_reserve = bool((p.get("chosen") is False and p.get("role") != "alternate") or p.get("best_effort"))
            clip_start, clip_end = p["start"], p["end"]

            # Find matching segment or use clip bounds
            matching_seg = max(
                (
                    s for s in segments
                    if min(clip_end, float(s.get("source_end", -1)))
                    > max(clip_start, float(s.get("source_start", -1)))
                ),
                key=lambda s: min(clip_end, float(s.get("source_end", clip_end)))
                - max(clip_start, float(s.get("source_start", clip_start))),
                default=None,
            )
            from ..utils.social_copy import clean_clip_title
            title = clean_clip_title(
                str(p.get("title") or p.get("viral_title") or ""),
                hook=str(p.get("hook") or p.get("hook_text") or p.get("retention_bridge") or ""),
                description=str(p.get("description") or ""),
                reason="" if is_reserve else str(p.get("reason") or ""),
                fallback=p.get("snapped_text") or (m.snippet if m else ""),
            )
            caption = p.get("retention_bridge") or p.get("caption") or ""
            clip_dur = round(clip_end - clip_start, 2)

            # Match original transcript segments inside [clip_start, clip_end]
            clip_segs = [
                s for s in all_orig_segs
                if float(s.get("end", 0)) >= clip_start and float(s.get("start", 0)) <= clip_end
            ]
            raw_score = p.get("score", p.get("final_score", conf))
            computed_score = int(round(raw_score * 100)) if raw_score <= 1.0 else int(round(raw_score))
            computed_score = min(100, max(0, computed_score))

            all_checked_clips.append({
                "start": round(clip_start, 2),
                "end": round(clip_end, 2),
                "duration_s": clip_dur,
                "fits_shorts": bool(clip_dur <= 180.0),
                "fits_reels_ideal": bool(clip_dur <= 90.0),
                "source_start": matching_seg.get("source_start") if matching_seg else round(clip_start, 2),
                "source_end": matching_seg.get("source_end") if matching_seg else round(clip_end, 2),
                "audio_path": matching_seg.get("audio_path") if matching_seg else None,
                "transcript": {"segments": clip_segs} if clip_segs else None,
                "viral_title": title,
                "caption": caption,
                "description": p.get("description", ""),
                "hashtags": p.get("hashtags", ""),
                "reason": "" if is_reserve else p.get("reason", m.snippet[:60] if m else "Story-driven narrative arc"),
                "signal_type": m.signal_type if m else "narrative_arc",
                "llm_provider": provider_used or "fallback",
                "confidence": round(conf, 3),
                "score": computed_score,
                "hook_score": computed_score,
                "story_score": int(p.get("story_score") or computed_score),
                "verified": bool(p.get("verified", True)),
                "is_experiment": bool(p.get("is_experiment", False)),
                "best_effort": is_reserve,
                "hook_type": p.get("hook_type", "none"),
                "broad_angle": p.get("broad_angle", "none"),
                **story_metadata(p),
                "arc_type": p.get("arc_type", "story"),
                "hook_text": p.get("hook_text", ""),
                "payoff_text": p.get("payoff_text", ""),
                "callbacks": p.get("callbacks", []),
                "heat_score": p.get("heat_score", 0.5),
                "rubric_ver": p.get("rubric_ver", "sauce-v2"),
            })

    # Final invariant: a source range is rendered at most once, even if a
    # future selector or fallback accidentally emits it more than once.
    from ..segmentation import deduplicate_preserving_order
    selected_count = len(all_checked_clips)
    all_checked_clips = deduplicate_preserving_order(all_checked_clips, max_overlap_ratio=0.20)
    final_clips = all_checked_clips[:target_clip_count]
    reserve_clips = all_checked_clips[target_clip_count:target_clip_count + backfill_reserves]
    # A director may return only the requested stories. Keep additional
    # transcript spans behind the same length, range and overlap checks.
    reserve_goal = backfill_reserves + max(0, target_clip_count - len(final_clips))
    if ordered_picks and final_clips and len(reserve_clips) < reserve_goal:
        from ..segmentation.recovery import unassessed_reserves
        from ..utils.social_copy import clean_clip_title
        assessed = {int(p.get("moment_index", 0)) for p in ordered_picks}
        covered = [(c["start"], c["end"]) for c in final_clips + reserve_clips]
        spare = unassessed_reserves(filtered_candidates, assessed, exclude_ranges=covered)
        for candidate in select_checked_stories(
            spare, narrative_units, target=target_clip_count, window=active_window,
            duration=dur_s, max_duration=budget, reserve_count=backfill_reserves,
            report=lambda msg: _bridge("taste", msg),
        ):
            if any(calculate_overlap_ratio(candidate, other) > 0.20
                   for other in final_clips + reserve_clips):
                continue
            snippet = candidate["snapped_text"]
            reserve_clips.append({
                **candidate, "verified": False, "confidence": 0.0,
                "viral_title": clean_clip_title("", hook=snippet, fallback=snippet),
                "caption": snippet[:140], "description": snippet[:280],
                "hashtags": "", "llm_provider": provider_used or "fallback",
            })
            if len(reserve_clips) >= reserve_goal:
                break
    for reserve in reserve_clips:
        reserve["backfill_reserve"] = True
    used_reserve = any(c.get("best_effort") for c in final_clips)
    if used_reserve:
        _bridge(
            "taste",
            f"Using {sum(bool(c.get('best_effort')) for c in final_clips)} checked reserve candidate(s)",
        )
    if reserve_clips:
        _bridge(
            "taste",
            f"Retaining {len(reserve_clips)} qualified reserve candidate(s) for render-time backfill",
        )
    if not final_clips:
        clip_diagnostics.record(-1, "selection", "NO_COMPLETE_STORIES")
        raise RuntimeError("NO_COMPLETE_STORIES: No candidates passed story validation; no filler clips rendered.")
    if len(final_clips) < target_clip_count:
        _bridge("taste", f"Only {len(final_clips)} complete stories met quality checks out of {target_clip_count} requested")
    if len(all_checked_clips) != selected_count:
        _bridge(
            "filter",
            f"Removed {selected_count - len(all_checked_clips)} duplicate clip range(s) before render",
        )

    if render_settings:
        latest = render_settings("segments")
        tail_buffer_seconds = latest.get("tail_buffer_seconds", tail_buffer_seconds)
        thumbnail_outro_seconds = latest.get("thumbnail_outro_seconds", thumbnail_outro_seconds)

    # 3a. Validate format bounds & natural variable durations
    window = (creative_options or {}).get("source_window")
    try:
        all_orig_segs = info.get("transcript", {}).get("segments", []) if info.get("transcript") else []
        min_bound = float(window[0]) if window else 0.0
        max_bound = min(float(video_duration_s), float(window[1])) if (window and video_duration_s) else (float(window[1]) if window else float(video_duration_s))

        from ..utils.config import CLIP_DURATION_HARD_MAX

        def _apply_format_bounds(clips_in: List[Dict]) -> List[Dict]:
            adjusted_out = []
            # Extra context must never turn two chosen stories into duplicates.
            primary_starts = [float(c["start"]) for c in clips_in if not c.get("backfill_reserve")]
            for clip in clips_in:
                c_start = float(clip.get("start", 0))
                c_end = float(clip.get("end", 0))

                new_start, new_end = max(min_bound, c_start), min(max_bound, c_end)
                if new_end <= new_start:
                    continue
                reason = "Narrative boundaries preserved"
                clip.update(story_metadata(clip))
                calibrated_end = new_end
                next_story = min((t for t in primary_starts if t > new_start), default=max_bound)
                tail_room = min(max_bound, next_story, new_start + (budget or CLIP_DURATION_HARD_MAX)) - new_end
                new_end, applied_tail = apply_finishing_window(
                    new_start,
                    calibrated_end,
                    video_duration=max_bound,
                    tail_buffer_s=max(0, min(tail_buffer_seconds, tail_room)),
                )
                new_end = min(max_bound, new_end)
                if applied_tail:
                    reason = f"{reason}; +{applied_tail:.1f}s natural tail"
                clip["start"] = round(new_start, 2)
                clip["end"] = round(new_end, 2)
                clip["duration_s"] = round(new_end - new_start, 2)
                clip["fits_shorts"] = bool(clip["duration_s"] <= 180.0)
                clip["fits_reels_ideal"] = bool(clip["duration_s"] <= 90.0)
                clip["source_start"] = round(new_start, 2)
                clip["source_end"] = round(new_end, 2)
                clip_segs = [
                    seg for seg in all_orig_segs
                    if float(seg.get("end", 0)) >= new_start
                    and float(seg.get("start", 0)) <= new_end
                ]
                clip["transcript"] = {"segments": clip_segs} if clip_segs else None
                clip["_platform_adjustment"] = reason
                clip["narrative_end"] = round(calibrated_end, 2)
                clip["tail_buffer_seconds"] = round(applied_tail, 2)
                clip["thumbnail_outro_seconds"] = round(max(0.0, min(4.0, thumbnail_outro_seconds)), 2)
                clip["caption"] = style_caption(clip.get("caption", ""))
                clip["hashtags"] = " ".join(limit_hashtags(clip.get("hashtags", "")))
                adjusted_out.append(clip)
            return adjusted_out

        combined_adjusted = _apply_format_bounds(final_clips + reserve_clips)
        # Platform-bound adjustments can make previously distinct candidates
        # converge onto the same source range. Enforce uniqueness at the last
        # possible point before any downloads or renders are scheduled.
        adjusted_count = len(combined_adjusted)
        combined_adjusted = deduplicate_preserving_order(combined_adjusted, max_overlap_ratio=0.20)
        final_clips = [c for c in combined_adjusted if not c.get("backfill_reserve")]
        reserve_clips = [c for c in combined_adjusted if c.get("backfill_reserve")]
        if len(combined_adjusted) != adjusted_count:
            clip_diagnostics.record(-1, "dedupe", "DUPLICATE_CLIP")
            _bridge(
                "filter",
                f"Removed {adjusted_count - len(combined_adjusted)} duplicate range(s) after format adjustment",
            )

        # Bounds and final deduplication can still lose slots after selection.
        # Keep existing reserves first and avoid resurrecting a discarded range.
        missing = target_clip_count - len(final_clips) - len(reserve_clips)
        if missing > 0 and narrative_units:
            from ..utils.social_copy import clean_clip_title
            for candidate in recover_unused(picks + combined_adjusted, missing):
                snippet = candidate["snapped_text"]
                candidate.update(
                    backfill_reserve=True, confidence=0.0, llm_provider="fallback",
                    viral_title=clean_clip_title("", hook=snippet, fallback=snippet),
                    caption=snippet[:140], description=snippet[:280], hashtags="",
                )
                reserve_clips.extend(_apply_format_bounds([candidate]))

        final_durations = [round(c["duration_s"], 1) for c in final_clips]
        _bridge("platform", f"Final clips approved for render: {len(final_clips)} (+{len(reserve_clips)} reserve) | Durations: {final_durations}")
    except Exception as e:
        _bridge("platform", f"Format adjustment skipped: {e}")

    try:
        from ..utils.social_copy import ensure_clips_social_copy
        final_clips = ensure_clips_social_copy(
            final_clips,
            video_meta=video_meta,
            llm_callable=(
                (lambda p: call_with_fallback(p, provider_override=llm_provider_preference)[0])
                if provider_used else None
            ),
        )
        if reserve_clips:
            reserve_clips = ensure_clips_social_copy(reserve_clips, video_meta=video_meta)
    except Exception as exc:
        _bridge("taste", f"Social copy safeguard skipped: {type(exc).__name__}")
        try:
            from ..utils.social_copy import ensure_clips_social_copy
            final_clips = ensure_clips_social_copy(final_clips, video_meta=video_meta)
            if reserve_clips:
                reserve_clips = ensure_clips_social_copy(reserve_clips, video_meta=video_meta)
        except Exception:
            pass

    window = (creative_options or {}).get("source_window")
    if window:
        final_clips = [c for c in final_clips if window[0] <= c["start"] < c["end"] <= window[1]]
        reserve_clips = [c for c in reserve_clips if window[0] <= c["start"] < c["end"] <= window[1]]
    # Bounds and deduplication can remove only some primaries. Fill those
    # slots before scheduling, without consuming a GPU retry or reusing a span.
    while len(final_clips) < target_clip_count and reserve_clips:
        candidate = reserve_clips.pop(0)
        if any(calculate_overlap_ratio(candidate, c) > 0.20 for c in final_clips):
            continue
        candidate.pop("backfill_reserve", None)
        final_clips.append(candidate)

    reserve_gap = backfill_reserves - len(reserve_clips)
    recover_fn = locals().get("recover_unused")
    apply_bounds = locals().get("_apply_format_bounds")
    selected_picks = locals().get("picks") or []
    adjusted_picks = locals().get("combined_adjusted") or []
    if reserve_gap > 0 and final_clips and recover_fn is not None and narrative_units:
        from ..utils.social_copy import clean_clip_title
        occupied = list(selected_picks) + list(adjusted_picks) + list(final_clips) + list(reserve_clips)
        for candidate in recover_fn(occupied, reserve_gap):
            if any(calculate_overlap_ratio(candidate, c) > 0.20 for c in final_clips + reserve_clips):
                continue
            snippet = candidate["snapped_text"]
            candidate.update(
                backfill_reserve=True, confidence=0.0, llm_provider="fallback",
                viral_title=clean_clip_title("", hook=snippet, fallback=snippet),
                caption=snippet[:140], description=snippet[:280], hashtags="",
            )
            bounded = apply_bounds([candidate]) if apply_bounds is not None else [candidate]
            for item in bounded:
                if any(calculate_overlap_ratio(item, c) > 0.20 for c in final_clips + reserve_clips):
                    continue
                item["backfill_reserve"] = True
                reserve_clips.append(item)
                if len(reserve_clips) >= backfill_reserves:
                    break
            if len(reserve_clips) >= backfill_reserves:
                break
    logging.getLogger(__name__).info(
        "task=%s story selection requested=%d scouts=%d shortlisted=%d assessed=%d "
        "selected=%d best_effort=%d reserves=%d",
        task_id, target_clip_count, len(scouts), len(filtered_candidates), len(ordered_picks),
        len(final_clips), sum(bool(c.get("best_effort")) for c in final_clips), len(reserve_clips),
    )
    for missing in range(len(final_clips), target_clip_count):
        clip_diagnostics.record(missing, "selection", "NO_COMPLETE_STORIES")
    if not final_clips:
        if active_window:
            raise RuntimeError("No complete clips in the selected time range.")
        raise RuntimeError("NO_COMPLETE_STORIES: No standalone clip passed the checks.")

    # 3b. Re-fetch VIDEO for the LLM-picked moments. The audio-only surgical
    # pass above is great for cheap LLM scoring, but the renderer needs
    # real video frames to make a watchable clip (otherwise it falls back
    # to a still+audio composition which looks like static text).
    _bridge("video_dl", f"Downloading {len(final_clips)} video segment(s) for rendering...",
            step=4, sub_progress=0.97)

    import threading
    _vid_lock = threading.Lock()
    _vid_done = {"n": 0}

    def _on_vid_done(idx: int, total: int, ok: bool) -> None:
        with _vid_lock:
            if ok:
                _vid_done["n"] += 1
            completed = _vid_done["n"]
        # Each independent surgical request reports a local total of one.
        total = max(len(final_clips), completed)
        # The video download happens after step 4 is done; we just push
        # the message and let the bar hover near 70% until we move to step 5.
        # Count only successes so the log can't claim 2/1 downloads.
        _bridge(
            "video_dl",
            f"Video segment {'downloaded' if ok else 'FAILED'} ({completed}/{total} ok)",
            step=4,
            sub_progress=0.99,
        )

    video_candidates = [
        {
            "start": c.get("start", c.get("source_start")),
            "end": c.get("end", c.get("source_end")),
        }
        for c in final_clips
    ]

    # Check segment cache for each LLM pick. If hit, reuse; if miss, download once.
    from ..pipeline.cache import get_cached_segment
    from ..utils.config import SURGICAL_BUFFER_SECONDS as _PAD

    n_cached = 0
    n_need_download = 0
    for i, c in enumerate(final_clips):
        c_start = float(c.get("start", c.get("source_start", 0)))
        c_end = float(c.get("end", c.get("source_end", c_start + 15)))
        cached = get_cached_segment(url, c_start, c_end)
        if cached is not None:
            c["video_path"] = str(cached)
            c["video_source_start"] = max(0.0, c_start - _PAD)
            c["video_source_end"] = c_end + _PAD
            n_cached += 1
            _bridge("video_dl", f"  segment {i+1} cache hit [{c_start:.1f}-{c_end:.1f}]",
                    step=4, sub_progress=(i + 0.5) / len(final_clips))
            _on_vid_done(0, len(final_clips), True)
        else:
            c["_needs_video_download"] = True
            n_need_download += 1

    if n_cached > 0:
        _bridge("video_dl", f"Segment cache: {n_cached} hit, {n_need_download} to download",
                step=4, sub_progress=0.5)

    # All clips either have video_path now, or are about to be downloaded.
    # NEW 2026-06-16: STREAMING RENDER. Instead of downloading ALL segments
    # then rendering all, do download+face+render as a per-clip pipeline.
    # Each clip is fully independent — the slowest download no longer blocks
    # the fastest render. Expected saving: 30-90s on a 3-clip run.
    _bridge("render", f"Streaming {len(final_clips)} clip(s) — download+face+render in parallel...",
            step=6, sub_progress=0.0)
    rendered_by_rank: Dict[int, Dict] = {}

    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait as wait_futures
    from ..utils.config import SURGICAL_BUFFER_SECONDS
    video_id = (
        info.get("transcript", {}).get("video_id")
        if info.get("transcript")
        else None
    )
    if not video_id:
        try:
            from ..pipeline.transcript_fetcher import _extract_video_id
            video_id = _extract_video_id(url)
        except Exception:
            video_id = None
    video_id = video_id or f"yt_{task_id[:12]}"

    check_rights = (creative_options or {}).get("copyright_check") is True
    metadata = {"title": info.get("title") or video_meta.get("title")}
    if check_rights:
        from ..pipeline.copyright_check import prepare, validate_export
        _bridge("render", "Checking source channel and clip rights…")
        try:
            from ..pipeline.source_window import youtube_id
            source_id = youtube_id(url)
            if source_id:
                preview = _source_preview(source_id)
                if preview.get("video_id") == source_id:
                    metadata.update(preview)
        except (OSError, subprocess.SubprocessError, ValueError, TypeError):
            _bridge("render", "Channel unavailable. Applying conservative review.")

    clip_failure_reasons: Dict[int, str] = {}
    clip_download_codes: Dict[int, str] = {}

    def record_clip_error(slot, exc):
        from ..captioning.output_language import CaptionLanguageError
        if isinstance(exc, CaptionLanguageError):
            clip_diagnostics.record(slot, "translation", "CAPTION_TRANSLATION_UNAVAILABLE")
        elif "GPU_RENDER_UNAVAILABLE" in str(exc):
            clip_diagnostics.record(slot, "render", "GPU_RENDER_UNAVAILABLE")
        else:
            clip_diagnostics.record(slot, "render", "TIMEOUT" if isinstance(exc, TimeoutError) else "EXCEPTION")
        clip_failure_reasons[slot] = f"exception:{type(exc).__name__}: {str(exc)[:160]}"


    from threading import Event, Semaphore
    stopped = Event()
    retries_expired = Event()
    backfill_cancel = Event()
    download_slots: Optional[Semaphore] = None

    def _cancelled(clip):
        return stopped.is_set() or (retries_expired.is_set() and bool(clip.get("backfilled")))

    def _acquire_download_slot(clip) -> bool:
        slots = download_slots
        if slots is None:
            return not _cancelled(clip)
        wait_step = 0.05 if clip.get("backfilled") else 0.25
        while not _cancelled(clip):
            if slots.acquire(timeout=wait_step):
                if _cancelled(clip):
                    slots.release()
                    return False
                return True
        return False

    def _download_clip(clip, rank):
        if _cancelled(clip):
            return
        if clip.get("_needs_video_download") or not clip.get("video_path"):
            if not _acquire_download_slot(clip):
                return
            cand = {"start": clip.get("start", clip.get("source_start")),
                    "end": clip.get("end", clip.get("source_end"))}
            cancel_token = backfill_cancel if clip.get("backfilled") else stopped
            try:
                dl_result = None
                with timed("download"), timed("video_download"), timed(f"segment_{rank + 1}"):
                    dl_result = surgical_stage.surgical_download_video_youtube(
                        url, [cand], task_id,
                        log_fn=_bridge,
                        on_segment_done=_on_vid_done,
                        cancel_event=cancel_token,
                    )
                    err_info = dl_result[0] if dl_result else {}
                    if (
                        not (dl_result and dl_result[0].get("video_path"))
                        and err_info.get("retryable")
                        and not _cancelled(clip)
                    ):
                        err_code = err_info.get("error_code") or "DOWNLOAD_FAILED"
                        _bridge("render", f"Clip {rank + 1} download ({err_code}) — retrying once...")
                        if not cancel_token.wait(2.0) and not _cancelled(clip):
                            dl_result = surgical_stage.surgical_download_video_youtube(
                                url, [cand], task_id,
                                log_fn=_bridge,
                                on_segment_done=_on_vid_done,
                                cancel_event=cancel_token,
                            )
                if dl_result and dl_result[0].get("video_path"):
                    clip.pop("_download_error_code", None)
                    clip.pop("_download_error", None)
                    clip["video_path"] = dl_result[0]["video_path"]
                    clip["video_source_start"] = dl_result[0].get("source_start")
                    clip["video_source_end"] = dl_result[0].get("source_end")
                    from ..pipeline.cache import save_segment_cache
                    seg_path = Path(clip["video_path"])
                    if seg_path.exists():
                        save_segment_cache(url, cand["start"], cand["end"], seg_path)
                else:
                    import logging as _logging
                    err_info = dl_result[0] if dl_result else {}
                    err_code = err_info.get("error_code") or "DOWNLOAD_UNAVAILABLE"
                    err_detail = err_info.get("error") or ""
                    clip["_download_error_code"] = err_code
                    clip["_download_error"] = err_detail
                    _logging.getLogger(__name__).warning(
                        "task=%s clip_download failed rank=%d code=%s retryable=%s err=%s",
                        task_id, rank + 1, err_code, bool(err_info.get("retryable")), err_detail or "unavailable",
                    )
            finally:
                if download_slots is not None:
                    download_slots.release()

    # Freeze one caption/framing snapshot for parallel clips and all retries.
    settings_lock = threading.Lock()
    batch_options = None

    def _process_clip(i: int, clip: dict, *, render_index: int) -> Optional[Dict]:
        """Full per-clip pipeline: download (if needed) → face → render.
        Each clip runs independently in its own thread. ``i`` is the output rank
        slot (0..target-1); ``render_index`` uniquely names temp artifacts across
        render-time backfill attempts.
        """
        nonlocal batch_options
        clip_num = render_index + 1
        try:
            # Backfill reserves have no prefetch future; download them inline.
            if render_index == i and downloads:
                downloads[i].result()
            else:
                _download_clip(clip, i)

            if _cancelled(clip):
                return None

            # The dynamic framing engine performs its own YuNet tracking. The
            # old face_stage pass duplicated that work for every selected clip
            # and its result was never consumed by the dynamic renderer.
            clip["face_data"] = None

            # 2. Render
            if not clip.get("video_path") and os.getenv("PIPELINE_ROLE") in {"premium", "free"}:
                raw_code = str(
                    clip.get("_download_error_code")
                    or ("CANCELLED" if _cancelled(clip) else "DOWNLOAD_UNAVAILABLE")
                )
                valid_codes = {
                    "DOWNLOAD_FAILED",
                    "DOWNLOAD_UNAVAILABLE",
                    "SEGMENT_UNAVAILABLE",
                    "MEDIA_MISSING",
                    "VIDEO_UNAVAILABLE",
                    "YOUTUBE_AUTH_EXPIRED",
                    "YOUTUBE_MEDIA_FORBIDDEN",
                    "YOUTUBE_FORMAT_UNAVAILABLE",
                    "RATE_LIMITED",
                    "TIMEOUT",
                    "CANCELLED",
                }
                err_code = raw_code if raw_code in valid_codes else "DOWNLOAD_UNAVAILABLE"
                clip_download_codes[i] = err_code
                clip_diagnostics.record(i, "download", err_code)
                clip_failure_reasons[i] = err_code.lower()
                err_detail = clip.get("_download_error") or "unavailable"
                _bridge("render", f"Video segment {i+1} failed ({err_code}): {str(err_detail)[:120]}")
                return None
            source_for_renderer = (
                clip.get("video_path")
                or clip.get("audio_path")
                or info.get("audio_path")
            )
            if not source_for_renderer or not Path(str(source_for_renderer)).exists():
                clip_diagnostics.record(i, "download", "MEDIA_MISSING")
                clip_failure_reasons[i] = "media_missing"
                _bridge("render", f"  clip {i+1} failed: media file not found on disk for rendering")
                return None

            if not clip.get("video_path") and not clip.get("audio_path") and info.get("audio_path"):
                _vsrc = 0.0
                clip["video_source_start"] = 0.0
                clip["video_source_end"] = float(info.get("duration_s", 999999))
            else:
                _vsrc = clip.get("video_source_start")
            # FIX 2026-06-16: use video_source_start (padded) not source_start (audio, unpadded).
            # video_source_start is set when video segment is attached to clip.
            # If not set (e.g. video downloaded inline below), compute it now.
            if _vsrc is None:
                # Video was just downloaded inline — surgical uses padded boundaries.
                _vsrc = max(0.0, float(clip.get("source_start", clip.get("start", 0))) - SURGICAL_BUFFER_SECONDS)
                clip["video_source_start"] = _vsrc
                clip["video_source_end"] = float(clip.get("source_end", clip.get("end", 0))) + SURGICAL_BUFFER_SECONDS
            if check_rights:
                report = prepare(clip, source_for_renderer, float(_vsrc), metadata, creative_options)
            # Pass absolute start/end to render_clip — it computes rel_start/rel_end internally.
            # Only set video_source_start so render_clip knows where the file actually starts.
            with settings_lock:
                if batch_options is None:
                    batch_options = render_settings("render") if render_settings else {}
            if _cancelled(clip):
                return None
            updates = batch_options.get("creative_options") or {}
            for key in ("aspect_ratio", "enable_motion_graphics", "enable_auto_sfx"):
                if key in updates:
                    clip["creative_options"][key] = updates[key]
            render_clip = {**clip, **story_metadata(clip)}
            render_clip["caption_font"] = batch_options.get("caption_font", caption_font)
            render_clip["style"] = batch_options.get("caption_style", caption_style) or {
                "preset": render_clip["caption_font"], "overrides": {},
            }
            render_clip["video_path"] = str(source_for_renderer)
            render_clip["video_source_start"] = _vsrc
            render_clip["video_source_end"] = clip.get("video_source_end", float(clip.get("source_end", clip.get("end", 0))) + SURGICAL_BUFFER_SECONDS)
            render_clip["url"] = url
            source_title = str(info.get("title") or video_meta.get("title") or "").strip()
            source_channel = str(info.get("channel") or video_meta.get("channel") or "").strip()
            if source_title and not render_clip.get("source_title"):
                render_clip["source_title"] = source_title
            if source_channel and not render_clip.get("source_channel"):
                render_clip["source_channel"] = source_channel
            if "transcript" in clip:
                render_clip["transcript"] = clip["transcript"]
            source_lang = (info.get("language") or (info.get("transcript") or {}).get("language") or "").strip().lower()
            if source_lang and not render_clip.get("language"):
                render_clip["language"] = source_lang
            from ..captioning.sync import _explicit_caption_language
            from ..captioning.output_language import contains_urdu_script, localize_clip, needs_localization
            target = _explicit_caption_language(render_clip)
            if not target and contains_urdu_script(render_clip):
                target = "en"
            if target and needs_localization(render_clip, target, source_language=source_lang):
                localize_clip(render_clip, target, source_for_renderer, task_id, clip_num)
                for key in (
                    "viral_title", "title", "caption_title", "description", "caption",
                    "suggested_caption", "hashtags", "transcript", "language",
                    "words", "caption_words", "caption_words_relative", "_captions_localized",
                ):
                    if key in render_clip:
                        clip[key] = render_clip[key]
            else:
                # Already clean in the target language (or legacy omitted English source).
                if target:
                    render_clip["language"] = target
                    clip["language"] = target
                try:
                    from ..captioning.proofread import proofread_clip_captions
                    proofread_clip_captions(render_clip)
                    if "transcript" in render_clip:
                        clip["transcript"] = render_clip["transcript"]
                except Exception:
                    pass
            # Contract 2.3 — build the bridge payload BEFORE render. This used to
            # run only after the render loop, so renderer.py's Hyperframes gate
            # always read an empty clip["edit_engine"] and fell through to the
            # legacy framing engine on every production run.
            edit_payload = _build_edit_engine_payload(clip, info or {}, task_id, clip_num)
            if edit_payload:
                clip["edit_engine"] = render_clip["edit_engine"] = edit_payload
                _bridge(
                    "render",
                    f"  clip {i+1}: Hyperframes payload ready — "
                    f"{len(edit_payload['transcript']['words'])} words "
                    f"({edit_payload.get('word_timing_source')})",
                )
            else:
                _bridge(
                    "render",
                    f"  clip {i+1}: no Hyperframes payload — clip has no usable word timings",
                )
            from ..pipeline.critic import run_critic_loop
            if _cancelled(clip):
                return None
            out = timed("render")(run_critic_loop)(
                video_path=source_for_renderer,
                clip=render_clip,
                clip_index=clip_num,
                video_id=video_id or "local",
                task_id=task_id,
                progress_callback=lambda m: _bridge("render", m),
                render_fn=runpod_render.renderer_for(
                    jarvis_render.renderer_for(
                        gpu_lease, renderer_module.render_clip, gpu_only=use_runpod,
                    ),
                    selected=use_runpod,
                ),
                # Paid visual reviews are opt-in, outside the two-stage budget.
                enabled=engine_config.env_bool("PAID_CLIP_CRITIC_ENABLED", False),
            )
            if out:
                if check_rights:
                    validate_export(out, render_clip, report)
                    clip.update(duration_s=out["duration_s"], narrative_end=render_clip["end"])
                for caption_key in ("caption_words", "caption_style", "caption_layout", "subject_track"):
                    if render_clip.get(caption_key) is not None:
                        out[caption_key] = render_clip[caption_key]
                out["start"] = render_clip.get("start")
                out["end"] = render_clip.get("end")
                out["source_start"] = render_clip.get("source_start")
                out["source_end"] = render_clip.get("source_end")
                return {**clip, **out}
            clip_diagnostics.record(i, "qa", "CRITIC_REJECTED")
            clip_failure_reasons[i] = "critic_rejected"
        except Exception as e:
            record_clip_error(i, e)
            _bridge("render", f"  clip {i+1} failed: {e}")
        return None

    # Run all clips as independent streaming pipelines. as_completed yields
    # results in the order they finish — so the fastest clip's render can
    # complete and be returned before the slowest download even finishes.
    # Guard: ThreadPoolExecutor rejects max_workers=0, which surfaced to users
    # as "max_workers must be greater than 0" instead of the real problem
    # (zero clips survived selection).
    if not final_clips:
        raise RuntimeError(
            "No clips were extracted from this video. "
            "Selection rejected every candidate segment — try a different video, "
            "or check the download/transcript steps above for the root cause."
        )
    try:
        parallel = max(1, min(3, int(os.getenv("PIPELINE_CLIP_PARALLELISM", "3"))))
    except ValueError:
        parallel = 3
    pool = ThreadPoolExecutor(max_workers=min(parallel, len(final_clips)), thread_name_prefix="stream")
    from ..utils.task_store import task_store
    from ..utils.time_estimate import build_padded_clip_estimates
    # Progressive delivery: tell the UI how many clips are coming before the
    # first one lands, then publish each clip the moment it finishes.
    editing_on = bool(enable_editing) if enable_editing is not None else True
    padded_estimates = build_padded_clip_estimates(final_clips, enable_editing=editing_on)
    for _est_clip, _padded_s in zip(final_clips, padded_estimates):
        _est_clip.setdefault("estimated_render_seconds", _padded_s)
    task_store.update_task(
        task_id,
        clips_requested=target_clip_count,
        clips_selected=len(final_clips),
        enable_editing=editing_on,
        clip_render_estimates=padded_estimates,
        llm_estimated_seconds=sum(padded_estimates),
    )
    try:
        callback("", clips_selected=len(final_clips))
    except TypeError:
        pass
    task_store.set_partial_clips(task_id, [], target_clip_count)
    from ..services import jarvis_render, runpod_render
    # Cohort routing keys on the durable task id; task_id here is a per-attempt
    # execution id that changes on every retry.
    use_runpod = runpod_render.enabled(durable_task_id or task_id)
    if use_runpod:
        print(f"[runpod] task={durable_task_id or task_id} render transport: runpod")
    # with_warmup closes its own lease even if selection fails early.
    owns_lease = gpu_lease is None
    prefetch = None
    downloads = []
    try:
        # Compute budget: HyperFrames motion graphics on ~10% of clips per user
        # (HYPERFRAMES_CLIP_RATIO, env-tunable). First clip is premium, then
        # every 10th — predictable GPU cost while scaling to more users.
        for _hf_idx, _hf_clip in enumerate(final_clips):
            use_editing = (
                bool(enable_editing)
                if enable_editing is not None
                else _hyperframes_quota_enabled(hyperframes_offset + _hf_idx + 1)
            )
            _hf_clip["creative_options"] = dict(info.get("creative_options") or {})
            _hf_clip["enable_editing"] = use_editing
            _hf_clip["enable_hyperframes"] = use_editing
        if not use_runpod and gpu_lease is None and any(jarvis_render.eligible(c) for c in final_clips):
            gpu_lease = jarvis_render.acquire(through_publication=False)
        # Prepare queued clips while all render threads are occupied. Each
        # consumer waits only for its own complete segment.
        download_slots = Semaphore(max(1, parallel))
        if len(final_clips) > parallel:
            prefetch = ThreadPoolExecutor(max_workers=parallel, thread_name_prefix="segment")
            downloads = [prefetch.submit(_download_clip, clip, i) for i, clip in enumerate(final_clips)]
        active_futures = {
            pool.submit(_process_clip, i, c, render_index=i): (i, c)
            for i, c in enumerate(final_clips)
        }
        pending_reserves = list(reserve_clips)
        slot_backfills: Dict[int, int] = {i: 0 for i in range(len(final_clips))}
        next_render_index = len(final_clips)
        backfill_count = 0
        backfill_deadline = None

        def _pop_next_reserve(exclude_slot: int) -> Optional[dict]:
            in_flight_clips = [
                clip_obj for (_, (s_idx, clip_obj)) in active_futures.items() if s_idx != exclude_slot
            ]
            occupied = list(rendered_by_rank.values()) + in_flight_clips
            for idx_r, cand in enumerate(pending_reserves):
                if any(calculate_overlap_ratio(cand, existing) > 0.20 for existing in occupied):
                    continue
                return pending_reserves.pop(idx_r)
            return None

        completed_count = 0
        total_submitted = len(final_clips)
        deadline = time.monotonic() + engine_config.env_float("RENDER_BATCH_TIMEOUT_SECONDS", 900)
        try:
            while active_futures:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Render batch timeout reached")
                if backfill_deadline is not None:
                    retry_remaining = backfill_deadline - time.monotonic()
                    if retry_remaining <= 0:
                        retries_expired.set()
                        backfill_cancel.set()
                        pending_reserves.clear()
                        for future, (_, candidate) in list(active_futures.items()):
                            if candidate.get("backfilled") and not future.done():
                                future.cancel()
                                active_futures.pop(future)
                        backfill_deadline = None
                        _bridge("render", "Backfill deadline reached — keeping completed clips.")
                        continue
                    remaining = min(remaining, retry_remaining)
                done, _pending = wait_futures(
                    list(active_futures.keys()),
                    timeout=remaining,
                    return_when=FIRST_COMPLETED,
                )
                if not done:
                    continue
                for fut in done:
                    i, attempted_clip = active_futures.pop(fut)
                    out = None
                    try:
                        out = fut.result()
                    except Exception as e:
                        record_clip_error(i, e)
                        _bridge("render", f"  clip {i+1} worker crashed: {e}")
                    if out:
                        rendered_by_rank[i] = out
                        if on_clip is not None:
                            on_clip(i, _public_clip(out, info or {}, task_id, i))
                        task_store.set_partial_clips(
                            task_id,
                            [_public_clip(rendered_by_rank[k], info or {}, task_id, k) for k in sorted(rendered_by_rank)],
                            target_clip_count,
                        )
                        _bridge(
                            "render",
                            f"Clip {i + 1} ready — {len(rendered_by_rank)} of "
                            f"{target_clip_count} requested available to preview",
                            step=6,
                            sub_progress=len(rendered_by_rank) / max(1, target_clip_count),
                        )
                        try:
                            from ..pipeline.events import event_bus
                            event_bus().emit(
                                task_id,
                                "clip_ready",
                                {
                                    "index": i,
                                    "clip_id": str(out.get("clip_id") or ""),
                                    "ready": len(rendered_by_rank),
                                    "total": target_clip_count,
                                    "selected": len(final_clips),
                                },
                            )
                        except Exception:
                            pass
                    elif (
                        len(rendered_by_rank) + len(active_futures) < target_clip_count
                        and slot_backfills.get(i, 0) < max_backfills_per_slot
                        and clip_download_codes.get(i) not in {
                            "YOUTUBE_AUTH_EXPIRED",
                            "VIDEO_UNAVAILABLE",
                            "YOUTUBE_FORMAT_UNAVAILABLE",
                        }
                    ):
                        replacement = _pop_next_reserve(i)
                        if replacement is not None:
                            c_start = float(replacement.get("start", replacement.get("source_start", 0)))
                            c_end = float(replacement.get("end", replacement.get("source_end", c_start + 15)))
                            cached = get_cached_segment(url, c_start, c_end)
                            if cached is not None:
                                replacement["video_path"] = str(cached)
                                replacement["video_source_start"] = max(0.0, c_start - _PAD)
                                replacement["video_source_end"] = c_end + _PAD
                            else:
                                replacement["_needs_video_download"] = True
                            replacement["creative_options"] = dict(attempted_clip.get("creative_options") or info.get("creative_options") or {})
                            replacement["enable_editing"] = bool(attempted_clip.get("enable_editing", editing_on))
                            replacement["enable_hyperframes"] = bool(attempted_clip.get("enable_hyperframes", editing_on))
                            replacement["backfilled"] = True
                            replacement["backfill_for_slot"] = i + 1
                            if not use_runpod and gpu_lease is None and jarvis_render.eligible(replacement):
                                gpu_lease = jarvis_render.acquire(through_publication=False)
                            if backfill_deadline is None:
                                backfill_deadline = time.monotonic() + backfill_timeout
                            slot_backfills[i] = slot_backfills.get(i, 0) + 1
                            backfill_count += 1
                            render_idx = next_render_index
                            next_render_index += 1
                            total_submitted += 1
                            drop_reason = clip_failure_reasons.get(i, "render_dropped")
                            _bridge(
                                "render",
                                f"Clip {i + 1} dropped ({drop_reason}) — backfilling slot {i + 1} "
                                f"with reserve candidate [{c_start:.1f}-{c_end:.1f}]",
                                step=6,
                            )
                            active_futures[pool.submit(_process_clip, i, replacement, render_index=render_idx)] = (i, replacement)
                    completed_count += 1
                    _bridge(
                        "render",
                        f"{len(rendered_by_rank)}/{target_clip_count} requested clips ready; "
                        f"{completed_count}/{total_submitted} render attempts finished",
                        step=6,
                        sub_progress=min(1.0, completed_count / max(1, total_submitted)),
                    )
        except TimeoutError:
            clip_diagnostics.record(-1, "render", "RENDER_TIMEOUT")
            _bridge("render", f"Render deadline reached — keeping {len(rendered_by_rank)} completed clip(s)")
            if not rendered_by_rank:
                raise RuntimeError("All clip render tasks timed out")

    finally:
        stopped.set()
        backfill_cancel.set()
        pool.shutdown(wait=False, cancel_futures=True)
        if prefetch:
            prefetch.shutdown(wait=False, cancel_futures=True)
        if owns_lease and gpu_lease is not None:
            gpu_lease.close()

    # Parallel workers finish in duration/hardware order. Restore the original
    # LLM rank so clip 1 and cache slices always mean "best clip", not
    # "fastest render".
    rendered = [rendered_by_rank[i] for i in sorted(rendered_by_rank)]
    _bridge("done", f"Pipeline complete: {len(rendered)} clip(s)")
    from ..segmentation import deduplicate_preserving_order
    rendered_count = len(rendered)
    rendered = deduplicate_preserving_order(rendered)
    if len(rendered) != rendered_count:
        clip_diagnostics.record(-1, "dedupe", "DUPLICATE_CLIP")
        _bridge(
            "filter",
            f"Removed {rendered_count - len(rendered)} duplicate rendered output(s)",
        )
    if not rendered:
        reasons = [clip_failure_reasons.get(idx, "unknown") for idx in range(len(final_clips))]
        reason_summary = ", ".join(f"clip {idx + 1}={r}" for idx, r in enumerate(reasons))
        _bridge("render", f"Zero playable clips produced ({reason_summary})")
        if any("CaptionLanguageError" in reason for reason in reasons):
            from ..captioning.output_language import CaptionLanguageError
            raise CaptionLanguageError()
        if any("GPU_RENDER_UNAVAILABLE" in reason for reason in reasons):
            raise RuntimeError("GPU_RENDER_UNAVAILABLE: GPU rendering unavailable")
        codes = set(clip_download_codes.values())
        for code, msg in (
            ("YOUTUBE_AUTH_EXPIRED", "YouTube session expired while fetching video segments"),
            ("VIDEO_UNAVAILABLE", "Video became unavailable while fetching video segments"),
            ("YOUTUBE_FORMAT_UNAVAILABLE", "Requested video format is unavailable"),
            ("YOUTUBE_MEDIA_FORBIDDEN", "YouTube rejected segment media requests"),
        ):
            if code in codes:
                raise RuntimeError(f"{code}: {msg} ({reason_summary})")
        download_fail_reasons = {"download_unavailable", "download_failed", "rate_limited", "timeout", "cancelled"}
        if reasons and all(r in download_fail_reasons for r in reasons):
            raise RuntimeError(
                f"Video segment download unavailable ({reason_summary})."
            )
        raise RuntimeError(
            f"Rendering produced zero playable clips ({reason_summary}). "
            "The task is failed and will not be reported as successful."
        )
    # Strip non-serializable / circular fields before returning
    clean_rendered = [
        _public_clip(c, info or {}, task_id, clip_index)
        for clip_index, c in enumerate(rendered)
    ]
    used_reserve = any(bool(c.get("best_effort")) for c in clean_rendered)
    n_clips = max(1, len(clean_rendered))  # always show per-pick cost
    return {
        "clips": clean_rendered,
        "hooks": [m.__dict__ for m in moments],  # serialize dataclasses
        "video_meta": video_meta,
        "stages_run": [1, 2, 4, 5, 6, 7, 8],
        "task_id": task_id,
        "llm_provider": provider_used or "fallback",
        "llm_cost_usd": round(run_cost_usd, 6),
        "cost_per_clip_usd": round(run_cost_usd / n_clips, 6),
        "clips_requested": target_clip_count,
        "clips_selected": len(final_clips),
        "clips_suggested_by_llm": len(ordered_picks),
        "clips_verified": sum(1 for c in clean_rendered if c.get("verified")),
        "clips_unverified": sum(1 for c in clean_rendered if not c.get("verified")),
        "best_effort_count": sum(1 for c in clean_rendered if c.get("best_effort")),
        "backfill_count": backfill_count,
        "honest_result": bool(used_reserve),
        "honest_message": (
            f"{len(clean_rendered)} of {target_clip_count} requested clips ready. "
            "The director rejected some stories, but they passed deterministic story checks."
        ) if used_reserve else None,
        "platform": "universal",  # SIMPLIFIED 2026-06-15
        "target_clip_count": target_clip_count,
        "duration": float(video_duration_s or 0.0),
    }


async def run_youtube_pipeline_async(
    task_id: str,
    url: str,
    callback,
    platform: str = "tiktok",
    caption_font: str = "studio",
    caption_style: Optional[dict] = None,
    requested_clip_count: Optional[int] = None,
    credit_reservation: Optional[CreditReservation] = None,
    is_remake: bool = False,
    max_source_duration_s: Optional[int] = None,
    llm_provider_preference: Optional[str] = None,
    tail_buffer_seconds: float = 0.0,
    thumbnail_outro_seconds: float = 4.0,
    hyperframes_offset: int = 0,
    enable_editing: Optional[bool] = None,
    creative_options: Optional[dict] = None,
):
    resolved_editing: Optional[bool] = (
        bool(enable_editing)
        if enable_editing is not None
        else (bool(credit_reservation.enable_editing) if credit_reservation is not None else None)
    )

    def _stamp_clip_editing_flag(items: list) -> list:
        if resolved_editing is None:
            return items
        stamped = []
        for item in items:
            if isinstance(item, dict):
                copy_item = dict(item)
                copy_item["enable_editing"] = bool(resolved_editing)
                copy_item["enable_hyperframes"] = bool(resolved_editing)
                stamped.append(copy_item)
            else:
                stamped.append(item)
        return stamped
    async def settle_credits(output_clips: int = 0, *, edited_clips: int = 0, failed: bool = False):
        if credit_reservation is None:
            return
        try:
            from ..database.session import async_session
            async with async_session() as credit_session:
                await settle_job(
                    credit_session,
                    credit_reservation,
                    output_clips=output_clips,
                    edited_clips=edited_clips,
                    failed=failed,
                )
        except Exception as credit_error:
            # Accounting failures must be visible, but must not replace the
            # pipeline's original result or make a successful clip disappear.
            print(f"[CREDITS] Settlement failed for {task_id}: {credit_error}")

    cacheable_settings = False
    # Unified Database Cache Check (Supabase / PostgreSQL with local file fallback)
    # Checks by canonical 11-char video ID so all URL variants share the same entry.
    try:
        from ..caching.service import get_cached_video
        from ..database.session import async_session, _DB_AVAILABLE
        cached = None
        cacheable_settings = not any((creative_options or {}).get(k) for k in (
            "aspect_ratio", "library_media", "source_window", "source_percent", "copyright_check"
        )) and _cacheable_render_settings(
            caption_font,
            caption_style,
            is_remake=is_remake,
            tail_buffer_seconds=tail_buffer_seconds,
            thumbnail_outro_seconds=thumbnail_outro_seconds,
        )
        if not cacheable_settings:
            cached = None
        elif _DB_AVAILABLE:
            async with async_session() as session:
                cached = await get_cached_video(session, url, verify_media=True)
        else:
            cached = await get_cached_video(None, url, verify_media=True)

        if creative_options and any(v != "general" for v in creative_options.values()):
            cached = None
            cacheable_settings = False
        if cached and cached.get("clips"):
            from ..segmentation import deduplicate_preserving_order
            from ..pipeline.clip_count import resolve_target_clip_count
            cached_duration = float(cached.get("duration_s") or cached.get("duration") or 0.0)
            if max_source_duration_s and cached_duration > max_source_duration_s:
                raise RuntimeError(
                    f"SOURCE_TOO_LONG: this plan accepts source videos up to {max_source_duration_s // 60} minutes."
                )
            cached_target = (
                resolve_target_clip_count(cached_duration, requested_clip_count)
                if requested_clip_count is not None or cached_duration > 0
                else None
            )
            from ..captioning.output_language import contains_urdu_script, needs_localization
            clips = deduplicate_preserving_order(cached.get("clips", []))
            if cached_target is None or len(clips) < cached_target:
                cached = None
            elif resolved_editing is True and not all(c.get("hyperframes_rendered") for c in clips):
                cached = None
            elif any(contains_urdu_script(c) or needs_localization(c, "en", source_language=c.get("language") or "en") for c in clips):
                cached = None
            else:
                clips = _stamp_clip_editing_flag(clips[:cached_target])

        if cached and cached.get("clips"):
            savings = cached.get("_cache_savings_usd", 0.0)
            age_h = cached.get("_cache_age_hours", 0.0)
            task_store.update_task(
                task_id,
                status=TaskStatus.COMPLETE,
                progress=100,
                step_number=6,
                step_name="Complete",
                clips=clips,
                clips_requested=requested_clip_count or len(clips),
                clips_selected=len(clips),
                current_step=(
                    f"Cache hit · {len(clips)} clips · "
                    f"${savings:.4f} saved · age {age_h:.1f}h"
                ),
            )
            callback(
                f"CACHE HIT: {len(clips)} clips returned from database cache "
                f"(${savings:.4f} saved, age {age_h:.1f}h)",
                step=6, progress=100,
            )
            task_store.update_task(
                task_id,
                llm_cost_usd=0.0,
                cost_per_clip_usd=0.0,
                llm_provider=cached.get("llm_provider", "database_cache"),
                cache_hit=True,
                cache_age_hours=age_h,
                cache_savings_usd=savings,
            )
            await settle_credits(len(clips), edited_clips=sum(c.get("hyperframes_rendered") is True for c in clips))
            _release_active_task(task_id)
            task_store.try_promote_queued()
            return
    except Exception as e:
        # Cache must never break the pipeline — log and continue
        print(f"[CACHE] Database cache check failed (continuing): {e}")

    if PIPELINE_VERSION == 2 or any(k in (creative_options or {}) for k in ("source_window", "source_percent", "library_media", "copyright_check")):
        # Delegate to the new orchestrator.
        try:
            result = await run_youtube_orchestrator(
                task_id,
                url,
                callback,
                platform=platform,
                caption_font=caption_font,
                caption_style=caption_style,
                requested_clip_count=requested_clip_count,
                max_source_duration_s=max_source_duration_s,
                llm_provider_preference=llm_provider_preference,
                hyperframes_offset=hyperframes_offset,
                tail_buffer_seconds=tail_buffer_seconds,
                thumbnail_outro_seconds=thumbnail_outro_seconds,
                enable_editing=resolved_editing,
                creative_options=creative_options,
            )
            clips = _stamp_clip_editing_flag(result.get("clips", []))
            cost_usd = result.get("llm_cost_usd", 0.0)
            cpp = result.get("cost_per_clip_usd", 0.0)
            llm_prov = result.get("llm_provider", "fallback")
            task_store.update_task(task_id, clips_selected=result.get("clips_selected", len(clips)))
            task_store.update_task(
                task_id,
                status=TaskStatus.COMPLETE,
                progress=100,
                step_number=6,
                step_name="Complete",
                clips=clips,
                current_step=(
                    f"{len(clips)} of {requested_clip_count or result.get('clips_requested', len(clips))} requested clips ready · "
                    f"${cost_usd:.4f} LLM (${cpp:.4f}/clip) · {llm_prov}"
                ),
            )
            callback(
                f"SUCCESS: {len(clips)} clips · ${cost_usd:.4f} LLM · ${cpp:.4f}/clip",
                step=6, progress=100,
            )
            # Persist cost data in the task for the status endpoint
            task_store.update_task(
                task_id,
                llm_cost_usd=cost_usd,
                cost_per_clip_usd=cpp,
                llm_provider=llm_prov,
                clips_verified=result.get("clips_verified"),
                clips_unverified=result.get("clips_unverified"),
                clips_requested=requested_clip_count or result.get("clips_requested"),
                clips_selected=result.get("clips_selected", len(clips)),
                honest_result=result.get("honest_result", False),
                honest_message=result.get("honest_message"),
            )
            # Save to Database Cache (Supabase PostgreSQL + local file backup)
            # Universal cache key (canonical video_id) so all formats share the entry.
            from ..captioning.output_language import contains_urdu_script
            if cacheable_settings and clips and clips[0].get("file_path") and not contains_urdu_script(clips):
                try:
                    from ..caching.service import save_cached_video
                    from ..database.session import async_session, _DB_AVAILABLE
                    if _DB_AVAILABLE:
                        async with async_session() as session:
                            await save_cached_video(session, url, result)
                    else:
                        await save_cached_video(None, url, result)
                except Exception as e:
                    print(f"[CACHE] Database cache save failed (continuing): {e}")
            await settle_credits(len(clips), edited_clips=sum(c.get("hyperframes_rendered") is True for c in clips))
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            print(f"[PIPELINE ERROR TRACEBACK]:\n{tb}")
            task_store.update_task(
                task_id, status=TaskStatus.FAILED, error=str(e),
            )
            callback(f"FAILED: {e}", step=6, progress=0)
            await settle_credits(failed=True)
        _release_active_task(task_id)
        task_store.try_promote_queued()
        return

    # Legacy 6-stage path (PIPELINE_VERSION=1)
    funnel = YouTubeSurgicalFunnel(url, task_id, callback, creative_options)

    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, funnel.run)

    if result.get("success"):
        clips = _stamp_clip_editing_flag(result.get("clips", []))
        task_store.update_task(
            task_id,
            status=TaskStatus.COMPLETE,
            progress=100,
            step_number=6,
            step_name="Complete",
            clips=clips,
            current_step=f"Complete - {len(clips)} clips generated"
        )
        callback(f"SUCCESS: {len(clips)} clips generated!", step=6, progress=100)
        await settle_credits(len(clips), edited_clips=sum(c.get("hyperframes_rendered") is True for c in clips))
    else:
        task_store.update_task(
            task_id,
            status=TaskStatus.FAILED,
            error=result.get("error", "Unknown error")
        )
        await settle_credits(failed=True)

    _release_active_task(task_id)
    task_store.try_promote_queued()


import re
import urllib.request
import json

from ..utils.youtube_urls import YOUTUBE_URL_REGEX, is_valid_youtube_url


def _hyperframes_quota_enabled(position_1based: int) -> bool:
    """Compute budget gate for HyperFrames motion graphics.

    HYPERFRAMES_CLIP_RATIO=0.1 -> first clip, then every 10th clip per user
    (1, 11, 21, ...): new users get the premium look on their first clip while
    GPU cost stays ~10% of renders. Set to 1.0 to enable everywhere, 0 to
    disable motion graphics entirely. No schema change needed.
    """
    try:
        ratio = float(os.getenv("HYPERFRAMES_CLIP_RATIO", "0.1"))
    except (TypeError, ValueError):
        ratio = 0.1
    if ratio <= 0:
        return False
    if ratio >= 1:
        return True
    step = max(2, round(1.0 / ratio))
    return (max(1, int(position_1based)) - 1) % step == 0


def _get_youtube_video_title(video_id: str) -> Optional[str]:
    """Fetch official YouTube video title using YouTube oEmbed (fast, unauthenticated, zero-quota)."""
    if not video_id:
        return None
    try:
        oembed_url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={video_id}&format=json"
        req = urllib.request.Request(
            oembed_url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"}
        )
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            title = (data.get("title") or "").strip()
            return title or None
    except Exception:
        return None


router = APIRouter(prefix="/process/youtube", tags=["YouTube"])


def _source_preview(video_id: str) -> dict:
    # Only return thumbnails and timing, never direct media URLs or request headers.
    from ..utils.config import BGUTIL_POT_BASE_URL, preview_cookie_args
    cmd = [
        YTDLP_PATH, "--ignore-config", "--no-playlist", "--skip-download",
        "--no-warnings", "--retries", "0", "--socket-timeout", "5", "-J",
    ]
    if BGUTIL_POT_BASE_URL:
        cmd.extend(["--extractor-args", f"youtubepot-bgutilhttp:base_url={BGUTIL_POT_BASE_URL}"])
    with preview_cookie_args() as cookie_args:
        cmd.extend(cookie_args)
        cmd.append(f"https://www.youtube.com/watch?v={video_id}")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=8, check=True)
    data = json.loads(result.stdout)
    duration = int(data.get("duration") or 0)
    if duration <= 0 or data.get("is_live"):
        raise ValueError("Duration unavailable")
    frames = []
    for fmt in data.get("formats") or []:
        if fmt.get("protocol") != "mhtml" or not fmt.get("fragments"):
            continue
        rows, cols = int(fmt.get("rows") or 0), int(fmt.get("columns") or 0)
        if rows < 1 or cols < 1:
            continue
        fragments = fmt["fragments"]
        for i in range(10):
            frame = int((i + 0.5) * duration * (fmt.get("fps") or 0) / 10)
            sheet, cell = divmod(frame, rows * cols)
            image = fragments[min(sheet, len(fragments) - 1)].get("url", "")
            if re.match(r"^https://[a-z0-9.-]+\.ytimg\.com/", image):
                frames.append({"url": image, "cols": cols, "rows": rows,
                               "x": cell % cols, "y": cell // cols})
        if frames:
            break
    return {"duration": duration, "title": data.get("title"), "frames": frames, "video_id": data.get("id"),
            "channel_id": data.get("channel_id"), "channel": data.get("channel"), "license": data.get("license")}


_preview_cache = preview_service.PreviewCache()


@router.get("/preview")
async def youtube_preview(video_id: str, user: UserModel = Depends(get_current_user)):
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise HTTPException(422, "Invalid video ID.")
    data = await _preview_cache.get(video_id, _lookup_preview)
    if not data:
        raise HTTPException(503, "Video duration unavailable.")
    return data


def _lookup_duration_sync(video_id: str) -> int:
    """Resolve source video duration synchronously for worker trim/percent jobs."""
    try:
        res = preview_service.residential_preview_sync(video_id)
        if res and res.get("duration"):
            return int(res["duration"])
    except Exception:
        pass
    try:
        data = _source_preview(video_id)
        if data and data.get("duration"):
            return int(data["duration"])
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        pass
    try:
        fallback = preview_service.watch_page(video_id)
        if fallback and fallback.get("duration"):
            return int(fallback["duration"])
    except Exception:
        pass
    try:
        from ..services.monid_client import monid_enabled, youtube_metadata
        if monid_enabled():
            meta = youtube_metadata(video_id)
            if meta and meta.get("duration_s"):
                return int(meta["duration_s"])
    except Exception:
        pass
    return 0


async def _lookup_preview(video_id: str):
    preview = await preview_service.residential_preview(video_id)
    if preview:
        return preview
    try:
        return await asyncio.to_thread(_source_preview, video_id)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        try:
            fallback = await asyncio.to_thread(preview_service.watch_page, video_id)
            if fallback:
                return fallback
        except Exception:
            pass
        from ..services.monid_client import monid_enabled, youtube_metadata
        if monid_enabled():
            try:
                meta = await asyncio.wait_for(
                    asyncio.to_thread(youtube_metadata, video_id),
                    timeout=6.0,
                )
            except (asyncio.TimeoutError, Exception):
                meta = None
            if meta and meta.get("duration_s"):
                return {"duration": int(meta["duration_s"]), "title": meta.get("title"), "frames": []}
        return None


@router.get("/title")
async def get_youtube_title_endpoint(video_id: Optional[str] = None, url: Optional[str] = None):
    """Return formatted YouTube video title."""
    from ..pipeline.transcript_fetcher import _extract_video_id
    vid = video_id or (_extract_video_id(url) if url else None)
    if not vid:
        raise HTTPException(400, "Missing video_id or url parameter")
    title = _get_youtube_video_title(vid)
    formatted = f'Youtube Video : "{title}"' if title else f'Youtube Video : "{vid}"'
    return {"video_id": vid, "title": title, "formatted": formatted}


@router.post("/checked", response_model=ProcessResponse)
async def process_checked_youtube_url(
    request: dict,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    # Older APIs should reject this request instead of silently ignoring the switch.
    return await process_youtube_url({**request, "copyright_check": True}, user, session)


@router.post("", response_model=ProcessResponse)
async def process_youtube_url(
    request: dict,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    url = (request.get("url") or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL is required")
    if not is_valid_youtube_url(url):
        raise HTTPException(status_code=400, detail="Invalid YouTube URL format. Must be a valid youtube.com or youtu.be link.")
    if request.get("brief") is not None:
        from ..services.edit_jobs import submit_edit
        return await submit_edit(request, user, session)
    # SIMPLIFIED 2026-06-15: `platform` is now cosmetic/analytics-only.
    # Output size is controlled by aspect_ratio, independently of platform. We keep the param for downstream analytics/logging, but no longer
    # differentiate output. Default = "universal" for clarity.
    platform = (request.get("platform") or "universal").lower().strip() or "universal"
    from ..pipeline.captions import normalize_caption_preset
    caption_font = normalize_caption_preset(request.get("caption_font"))
    raw_caption_style = request.get("caption_style") if isinstance(request.get("caption_style"), dict) else None
    caption_style = raw_caption_style or {"preset": caption_font, "overrides": {}}
    from ..captioning.output_language import TARGETS
    overrides = caption_style.get("overrides") or {}
    if not isinstance(overrides, dict) or not isinstance(overrides.get("language", "en"), str) or overrides.get("language", "en") not in TARGETS:
        raise HTTPException(422, "Choose English, Hindi or Hinglish for captions.")
    is_remake = bool(request.get("is_remake", False))
    raw_enable_editing = request.get("enable_editing")
    if raw_enable_editing is None:
        enable_editing = True
    elif isinstance(raw_enable_editing, bool):
        enable_editing = raw_enable_editing
    elif isinstance(raw_enable_editing, str):
        enable_editing = raw_enable_editing.strip().lower() not in {"0", "false", "no", "off", ""}
    else:
        enable_editing = bool(raw_enable_editing)
    try:
        tail_buffer_seconds = min(5.0, max(0.0, float(request.get("tail_buffer_seconds", 0.0))))
        thumbnail_outro_seconds = min(4.0, max(0.0, float(request.get("thumbnail_outro_seconds", 4.0))))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Finishing durations must be numeric") from None
    creative_options = {"niche": str(request.get("niche") or "general")[:80]}
    if not isinstance(request.get("copyright_check", False), bool):
        raise HTTPException(422, "copyright_check must be a boolean")
    if request.get("copyright_check"):
        from ..pipeline.source_window import youtube_id
        source_id = youtube_id(url)
        if not source_id:
            raise HTTPException(422, "Choose a valid YouTube video for copyright checking.")
        url = f"https://www.youtube.com/watch?v={source_id}"
        creative_options["copyright_check"] = True
    for option in ("enable_motion_graphics", "enable_auto_sfx"):
        if isinstance(request.get(option), bool):
            creative_options[option] = request[option]
    if "aspect_ratio" in request:
        ratio = request["aspect_ratio"]
        if not isinstance(ratio, str) or ratio not in OUTPUT_SIZES:
            raise HTTPException(422, "aspect_ratio must be 9:16, 16:9, 1:1 or 4:5")
        creative_options["aspect_ratio"] = ratio
    try:
        window = parse_window(request)
        percent = parse_percent(request)
        if percent:
            creative_options["source_percent"] = percent
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if window:
        creative_options["source_window"] = window
    folder_id = request.get("folder_task_id")
    if folder_id is not None:
        if not isinstance(folder_id, str) or not 1 <= len(folder_id) <= 36:
            raise HTTPException(422, "Invalid destination folder.")
        parent = await session.scalar(select(TaskModel).where(
            TaskModel.task_id == folder_id, TaskModel.user_id == user.id,
            TaskModel.status == "complete", TaskModel.folder_task_id.is_(None),
        ))
        if not parent:
            raise HTTPException(422, "Choose an available folder in your Clip Vault.")
        creative_options["folder_task_id"] = folder_id
    if "asset_ids" in request:
        from ..pipeline.library_media import resolve_assets
        assets = resolve_assets(user.id, request["asset_ids"])
        if assets:
            creative_options["library_media"] = assets
    raw_clip_count = request.get("clip_count")
    # Two clips is the default first run and exactly matches the two starter
    # credits granted during onboarding. Users may explicitly request 1..4.
    requested_clip_count = 1 if is_remake else 2
    if raw_clip_count not in (None, "", "auto"):
        try:
            requested_clip_count = int(raw_clip_count)
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="clip_count must be an integer from 1 to 4, or omitted for Auto")
        if requested_clip_count < 1 or requested_clip_count > 4:
            raise HTTPException(status_code=422, detail="clip_count must be between 1 and 4")

    if creative_options.get("copyright_check"):
        from ..services.rights_review import source_context
        creative_options["rights_context"] = await source_context(session, user.id, url)

    if window:
        from ..pipeline import window_fetch
        creative_options["window_fetch"] = window_fetch.mode_for(
            str(request.get("idempotency_key") or f"{user.id}:{url}:{window}"),
            getattr(user, "email", None),
            window,
        )

    from ..services.dispatch import admit, role
    if role() == "api":
        return await admit(
            session, user.id, kind="youtube", source=url, clip_count=requested_clip_count,
            duration_s=window[1] - window[0] if window else None,
            submission_key=request.get("idempotency_key"),
            options={
                "platform": platform, "caption_font": caption_font, "caption_style": caption_style,
                "requested_clip_count": requested_clip_count, "is_remake": is_remake,
                "tail_buffer_seconds": tail_buffer_seconds, "thumbnail_outro_seconds": thumbnail_outro_seconds,
                "enable_editing": enable_editing, "creative_options": creative_options,
            },
        )
    max_dur = source_limit_seconds(
        effective_plan_tier(user),
        is_admin=user.is_admin or is_admin_email(user.email),
    )
    if window and max_dur and window[1] - window[0] > max_dur:
        raise HTTPException(413, f"Select a range of up to {max_dur // 60} minutes.")
    plan_concurrency = concurrency_limit(effective_plan_tier(user))
    conflict_detail = {
        "code": "ACTIVE_JOB_LIMIT",
        "message": f"Your plan allows {plan_concurrency} active processing task(s) at a time.",
    }
    from ..utils.task_queue import admit_user_task, fcfs_queue, persist_task_and_reserve
    await admit_user_task(
        session,
        user_id=user.id,
        plan_concurrency=plan_concurrency,
        conflict_detail=conflict_detail,
    )

    task = task_store.create_task(f"YouTube [{platform}]: {url}", user_id=user.id, persist=False)
    task["folder_task_id"] = folder_id
    from ..pipeline.transcript_fetcher import _extract_video_id
    video_id = _extract_video_id(url)
    video_title = await asyncio.to_thread(_get_youtube_video_title, video_id) if video_id else None
    if video_title:
        source_name = f'Youtube Video : "{video_title}"'
    elif video_id:
        source_name = f'Youtube Video : "{video_id}"'
    else:
        source_name = "Youtube Video"

    from ..utils.time_estimate import estimate_initial_task_seconds
    initial_estimate_s = estimate_initial_task_seconds(
        requested_clip_count,
        enable_editing=enable_editing,
        video_duration_s=window[1] - window[0] if window else None,
    )
    task_store.update_task(
        task["task_id"],
        persist=False,
        clips_requested=requested_clip_count,
        enable_editing=enable_editing,
        base_estimate_seconds=initial_estimate_s,
        source_name=source_name,
        source_thumbnail_url=f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg" if video_id else None,
    )
    _active_user_tasks.setdefault(user.id, set()).add(task["task_id"])

    reservation = await persist_task_and_reserve(
        session,
        task=task,
        user_id=user.id,
        clips_requested=requested_clip_count,
        is_remake=is_remake,
        enable_editing=enable_editing,
        conflict_detail=conflict_detail,
        on_cleanup=_release_active_task,
        log_label="YouTube",
    )

    # Compute budget: count this user's previously rendered clips so the
    # HyperFrames 10% quota continues across tasks (no schema change).
    try:
        prior_clips = int((await session.execute(
            select(func.count(ClipModel.id))
            .join(TaskModel, ClipModel.task_id == TaskModel.task_id)
            .where(TaskModel.user_id == user.id)
        )).scalar() or 0)
    except Exception:
        await session.rollback()
        prior_clips = 0
    llm_pref = "claude" if effective_plan_tier(user) in {"go", "creator_go"} else None
    await fcfs_queue.enqueue(
        task["task_id"],
        task["created_at"],
        lambda: run_youtube_pipeline_async(
            task["task_id"],
            url,
            create_progress_callback(task["task_id"]),
            platform=platform,
            caption_font=caption_font,
            caption_style=caption_style,
            requested_clip_count=requested_clip_count,
            credit_reservation=reservation,
            is_remake=is_remake,
            max_source_duration_s=max_dur,
            llm_provider_preference=llm_pref,
            hyperframes_offset=prior_clips,
            tail_buffer_seconds=tail_buffer_seconds,
            thumbnail_outro_seconds=thumbnail_outro_seconds,
            enable_editing=enable_editing,
            creative_options=creative_options,
        ),
    )

    return ProcessResponse(
        task_id=task["task_id"],
        request_label=task.get("request_label"),
        status=task["status"],
        credits_reserved=reservation.reserved,
        credits_remaining=reservation.balance_after,
    )
