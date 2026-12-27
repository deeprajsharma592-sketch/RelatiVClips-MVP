"""
Local Video Router
Handles processing of local video files through the async pipeline.
"""
from __future__ import annotations

import sys
import os
import re
from pathlib import Path
from typing import Literal
import asyncio
import traceback
import uuid

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, StrictInt
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import ProcessResponse, TaskStatus
from ..utils.task_store import task_store
from ..utils.config import PIPELINE_VERSION, OUTPUTS_DIR, TEMP_DIR
from ..database.models import TaskModel, UserModel
from ..database.session import get_session
from ..database.repository import TaskRepository
from ..services.credits import CreditReservation, reserve_for_job, settle_job
from ..services.entitlements import concurrency_limit, effective_plan_tier, source_limit_seconds
from ..utils.admin_access import is_admin_email
from .auth_router import get_current_user

progress_logs = {}
_active_tasks = {}
_active_user_tasks: dict[str, set[str]] = {}


def _track_user_task(user_id: str, task_id: str) -> None:
    _active_user_tasks.setdefault(user_id, set()).add(task_id)


def _release_user_task(user_id: str, task_id: str) -> None:
    task_ids = _active_user_tasks.get(user_id)
    if not task_ids:
        return
    task_ids.discard(task_id)
    if not task_ids:
        _active_user_tasks.pop(user_id, None)


class LocalProcessRequest(BaseModel):
    brief: dict | None = None
    file_path: str
    file_name: str | None = None
    caption_language: Literal["en", "hi", "hinglish"] | None = None
    start_sec: StrictInt | None = None
    end_sec: StrictInt | None = None
    idempotency_key: str | None = None


def _create_source_thumbnail(task_id: str, file_path: str) -> None:
    """Save a small cover image from the original uploaded video."""
    try:
        import cv2
        capture = cv2.VideoCapture(file_path)
        capture.set(cv2.CAP_PROP_POS_MSEC, 500)
        ok, frame = capture.read()
        if not ok:
            capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = capture.read()
        capture.release()
        if ok and frame is not None:
            height, width = frame.shape[:2]
            scale = min(1.0, 1280 / max(width, height))
            if scale < 1:
                frame = cv2.resize(frame, (int(width * scale), int(height * scale)))
            cv2.imwrite(str(OUTPUTS_DIR / f"{task_id}_source.jpg"), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    except Exception as exc:
        print(f"[LocalPipeline:{task_id}] Source thumbnail unavailable: {exc}")


def create_progress_callback(task_id: str):
    def callback(message: str, step: int = None, progress: int = None):
        print(f"[LocalPipeline:{task_id}] {message}")
        if task_id not in progress_logs:
            progress_logs[task_id] = []
        progress_logs[task_id].append({
            "timestamp": __import__('datetime').datetime.now().isoformat(),
            "message": message
        })
        updates = {"current_step": message}
        if step is not None:
            updates["step_number"] = step
        if progress is not None:
            updates["progress"] = progress
        task_store.update_task(task_id, **updates)
    return callback


async def run_local_orchestrator(task_id: str, file_path: str, callback, on_clip=None, source_window=None, caption_language=None, creative_options=None):
    """New 9-stage pipeline path (PIPELINE_VERSION=2) for local uploads.

    The orchestrator handles URL analysis (stage 1 detects local file),
    energy peaks (2), hooks (3), surgical extract (4 — cuts segments from
    the local file), per-segment transcription (5), taste/Claude (6),
    face (7), render (8), and captions (9).
    """
    from ..pipeline.orchestrator import run_new_pipeline

    def _bridge(stage: str, msg: str) -> None:
        steps = {"analyze": 1, "energy": 2, "hooks": 3, "surgical": 4, "transcribe": 5,
                 "taste": 6, "faces": 7, "render": 8, "captions": 9}
        step = int(stage) if str(stage).isdigit() else steps.get(stage)
        try:
            callback(msg, step=step)
        except Exception:
            pass

    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        None,
        lambda: run_new_pipeline(
            source=file_path,  # orchestrator stage 1 detects "local" automatically
            audio_path=file_path,
            source_window=source_window,
            caption_language=caption_language,
            creative_options=creative_options,
            progress=_bridge,
            task_id=task_id,
            on_clip=on_clip,
        ),
    )


async def run_local_pipeline(
    task_id: str,
    file_path: str,
    reservation: CreditReservation | None = None,
    user_id: str | None = None,
    source_window=None,
    caption_language=None,
    creative_options=None,
):
    callback = create_progress_callback(task_id)

    async def settle(output_clips: int = 0, *, failed: bool = False):
        if reservation is None:
            return
        from ..database.session import async_session
        async with async_session() as credit_session:
            await settle_job(credit_session, reservation, output_clips=output_clips, failed=failed)

    if PIPELINE_VERSION == 2 or source_window or caption_language or creative_options:
        try:
            result = await run_local_orchestrator(task_id, file_path, callback, source_window=source_window, caption_language=caption_language, creative_options=creative_options)
            clips = result.get("clips", [])
            task_store.update_task(
                task_id,
                status=TaskStatus.COMPLETE,
                progress=100,
                step_number=9,
                step_name="Complete",
                clips=clips,
                current_step=f"Complete - {len(clips)} clips generated",
            )
            callback(f"SUCCESS: {len(clips)} clips generated!", step=9, progress=100)
            await settle(len(clips))
        except Exception as e:
            task_store.update_task(
                task_id, status=TaskStatus.FAILED, error=str(e),
            )
            callback(f"FAILED: {e}", step=9, progress=0)
            await settle(failed=True)
        finally:
            _active_tasks.pop(task_id, None)
            if user_id:
                _release_user_task(user_id, task_id)
            task_store.try_promote_queued()
        return

    try:
        callback("Starting local pipeline...", step=1, progress=5)

        # Step 1: Load local video
        callback("Loading local video file...", step=1, progress=10)
        from ..pipeline.ingestion import load_local_video

        try:
            download_result = await asyncio.to_thread(
                load_local_video, file_path, task_id,
                lambda m: callback(m, step=1, progress=15)
            )
        except Exception as e:
            callback(f"Error loading video: {str(e)}", step=1, progress=5)
            task_store.update_task(task_id, status=TaskStatus.FAILED, error=str(e))
            return

        video_path = download_result["video_path"]
        audio_path = download_result["audio_path"]
        video_id = download_result["video_id"]

        callback(f"Video loaded: {video_id}", step=1, progress=20)

        # Step 2: Audio Analysis
        callback("Analyzing audio peaks...", step=2, progress=25)
        from ..pipeline.audio_analysis import analyze_audio_peaks, estimate_speech_segments

        audio_analysis = {"peaks": [], "_video_duration": 0}
        speech_segments = []
        try:
            audio_analysis = await asyncio.to_thread(
                analyze_audio_peaks, audio_path,
                lambda m: callback(m, step=2, progress=30)
            )
            speech_segments = await asyncio.to_thread(estimate_speech_segments, audio_path)
            callback(f"Found {len(speech_segments)} speech segments", step=2, progress=35)
        except Exception as e:
            callback(f"Audio analysis error: {str(e)}", step=2, progress=30)

        # Step 3: Transcription
        callback("Transcribing audio...", step=3, progress=40)
        from ..services.transcription import transcribe

        try:
            transcript = await asyncio.to_thread(
                transcribe, audio_path, task_id,
                lambda m: callback(m, step=3, progress=55)
            )
            callback("Transcription complete!", step=3, progress=60)
        except Exception as e:
            callback(f"Transcription error: {str(e)}", step=3, progress=50)
            task_store.update_task(task_id, status=TaskStatus.FAILED, error=f"Transcription failed: {str(e)}")
            return

        # Clear VRAM before AI
        try:
            from ..utils.vram_manager import clear_gpu
            await asyncio.to_thread(clear_gpu)
        except:
            pass

        # Step 4: Clip Selection with Claude
        callback("Selecting clips with AI...", step=4, progress=65)
        from ..pipeline.clip_selector import select_clips_with_claude_wrapper

        try:
            clip_result = await asyncio.to_thread(
                select_clips_with_claude_wrapper,
                transcript,
                audio_analysis,
                speech_segments,
                task_id,
                lambda m: callback(m, step=4, progress=70)
            )
            clips = clip_result.get("clips", [])
            try:
                from ..utils.social_copy import ensure_clips_social_copy
                from ..taste.staged_selection import director_generate
                await asyncio.to_thread(
                    ensure_clips_social_copy,
                    clips,
                    video_meta={"title": Path(file_path).stem},
                    llm_callable=lambda p: director_generate(p)[0],
                )
            except Exception:
                from ..utils.social_copy import ensure_clips_social_copy
                ensure_clips_social_copy(clips, video_meta={"title": Path(file_path).stem})
            from ..utils.time_estimate import build_padded_clip_estimates
            padded_estimates = build_padded_clip_estimates(clips, enable_editing=True)
            task_store.update_task(
                task_id,
                clips_selected=len(clips),
                clip_render_estimates=padded_estimates,
                llm_estimated_seconds=sum(padded_estimates),
            )
            callback(f"AI selected {len(clips)} clips", step=4, progress=75)
        except Exception as e:
            callback(f"Clip selection error: {str(e)}", step=4, progress=70)
            task_store.update_task(task_id, status=TaskStatus.FAILED, error=f"Clip selection failed: {str(e)}")
            return

        if len(clips) == 0:
            callback("No clips selected - processing complete", step=4, progress=75)
            task_store.update_task(
                task_id,
                status=TaskStatus.FAILED,
                progress=100,
                step_number=6,
                step_name="Failed",
                clips=[],
                current_step="Failed - No clips selected by AI"
            )
            return

        # Clear VRAM before face detection
        try:
            from ..utils.vram_manager import clear_gpu
            await asyncio.to_thread(clear_gpu)
        except:
            pass

        # Step 5: Face Detection
        callback("Detecting faces for centered cropping...", step=5, progress=80)
        from ..pipeline.face_detection import get_batch_face_data

        try:
            clips_with_faces = await asyncio.to_thread(
                get_batch_face_data,
                video_path,
                clips,
                lambda m: callback(m, step=5, progress=85)
            )
            callback("Face detection complete", step=5, progress=88)
        except Exception as e:
            callback(f"Face detection error: {str(e)}", step=5, progress=85)
            clips_with_faces = clips

        # Step 6: Rendering
        callback("Rendering clips...", step=6, progress=92)
        from ..pipeline.renderer import render_all_clips

        try:
            rendered_clips = await asyncio.to_thread(
                render_all_clips,
                video_path,
                clips_with_faces,
                video_id,
                task_id,
                lambda m: callback(m, step=6, progress=98)
            )
            if len(rendered_clips) == 0:
                callback("Render produced no clips", step=6, progress=95)
                task_store.update_task(task_id, status=TaskStatus.FAILED, progress=100, error="All clips failed to render")
                return
            callback(f"SUCCESS: {len(rendered_clips)} clips generated!", step=6, progress=100)
        except Exception as e:
            callback(f"Render error: {str(e)}", step=6, progress=95)
            task_store.update_task(task_id, status=TaskStatus.FAILED, error=f"Render failed: {str(e)}")
            return

        # Clear VRAM
        try:
            from ..utils.vram_manager import clear_gpu
            await asyncio.to_thread(clear_gpu)
        except:
            pass

        # Update task status
        task_store.update_task(
            task_id,
            status=TaskStatus.COMPLETE,
            progress=100,
            step_number=6,
            step_name="Complete",
            clips=rendered_clips,
            current_step="Complete"
        )

        # Cleanup
        try:
            from ..pipeline.ingestion import cleanup_temp_files
            await asyncio.to_thread(cleanup_temp_files, task_id)
        except:
            pass

    except Exception as e:
        error_msg = f"Pipeline error: {str(e)}"
        print(f"[LocalPipeline:{task_id}] ERROR: {error_msg}")
        print(traceback.format_exc())
        callback(f"ERROR: {error_msg}", step=1, progress=0)
        task_store.update_task(
            task_id,
            status=TaskStatus.FAILED,
            error=error_msg
        )
    finally:
        _active_tasks.pop(task_id, None)
        if user_id:
            _release_user_task(user_id, task_id)
        task_store.try_promote_queued()


router = APIRouter(prefix="/process/local", tags=["Local Video"])


# Download the residential download server script (for user's Windows laptop)
@router.get("/ytdlp-server", include_in_schema=False)
async def download_ytdlp_server():
    """Download the yt-agent residential download server for Windows."""
    script_path = Path("/app/backend/ytdlp-server-windows.py")
    if script_path.exists():
        return FileResponse(
            path=script_path,
            filename="ytdlp-server.py",
            media_type="text/plain",
        )
    raise HTTPException(404, "Script not found")


async def _discard_duplicate_source(task_id: str, key: str) -> None:
    from ..services.worker_media import delete_source

    try:
        await asyncio.to_thread(delete_source, task_id, key)
    except Exception as exc:
        print(f"Source cleanup deferred for {task_id}: {type(exc).__name__}")


@router.post("", response_model=ProcessResponse)
async def process_local_video(
    request: LocalProcessRequest,
    user: UserModel = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    if not request.file_path or not Path(request.file_path).exists():
        raise HTTPException(status_code=400, detail="Invalid file path")

    # Only process files this user uploaded through /upload. Without this,
    # an authenticated caller could point the pipeline at any host file.
    uploads_root = (TEMP_DIR / "uploads").resolve()
    resolved_path = Path(request.file_path).resolve()
    owner = re.sub(r"[^A-Za-z0-9]", "", str(user.id))[:12] or "user"
    if (
        not resolved_path.is_relative_to(uploads_root)
        or not resolved_path.name.startswith(f"{owner}_")
    ):
        raise HTTPException(
            status_code=403,
            detail="file_path must reference a video you uploaded",
        )

    from ..pipeline.ingestion import get_video_duration
    duration_s = await asyncio.to_thread(get_video_duration, str(resolved_path))
    from ..pipeline.source_window import parse_window
    try:
        window = parse_window(request.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if window:
        if not duration_s or window[1] > duration_s:
            raise HTTPException(422, "Select timestamps within the uploaded video.")
        duration_s = window[1] - window[0]
    limit_s = source_limit_seconds(
        effective_plan_tier(user),
        is_admin=user.is_admin or is_admin_email(user.email),
    )
    if limit_s and duration_s > limit_s:
        raise HTTPException(413, f"This plan accepts source videos up to {limit_s // 60} minutes.")
    from ..services.edit_access import submission_options
    creative = submission_options(user, request.brief)
    count = 1 if creative else 2
    from ..services.dispatch import admit, role
    if role() == "api":
        from ..services.worker_media import stage_source

        task_id = str(uuid.uuid4())
        user_id = user.id
        await session.commit()
        try:
            key = await asyncio.to_thread(stage_source, task_id, str(resolved_path))
        except Exception as exc:
            raise HTTPException(503, "Upload storage is unavailable. Please retry.") from exc
        try:
            response = await admit(
                session, user_id, kind="local", source=f"Local: {resolved_path.name}",
                options={**({"creative_options": creative} if creative else {}),
                         **({"source_window": window} if window else {}),
                         **({"caption_language": request.caption_language} if request.caption_language else {})},
                clip_count=count, task_id=task_id, source_key=key, duration_s=duration_s,
                submission_key=request.idempotency_key,
            )
        except HTTPException:
            await session.rollback()
            await _discard_duplicate_source(task_id, key)
            raise
        if response.task_id != task_id:
            await _discard_duplicate_source(task_id, key)
        else:
            await asyncio.to_thread(_create_source_thumbnail, task_id, str(resolved_path))
        resolved_path.unlink(missing_ok=True)
        return response
    plan_concurrency = concurrency_limit(effective_plan_tier(user))
    conflict_detail = f"Your plan allows {plan_concurrency} active processing task(s) at a time."
    from ..utils.task_queue import admit_user_task, fcfs_queue, persist_task_and_reserve
    await admit_user_task(
        session,
        user_id=user.id,
        plan_concurrency=plan_concurrency,
        conflict_detail=conflict_detail,
    )

    from ..utils.time_estimate import estimate_initial_task_seconds
    initial_estimate_s = estimate_initial_task_seconds(count, video_duration_s=duration_s, is_local=True)
    task = task_store.create_task(f"Local: {Path(request.file_path).name}", user_id=user.id, persist=False)
    task_store.update_task(
        task["task_id"],
        persist=False,
        clips_requested=count,
        enable_editing=True,
        source_duration_s=float(duration_s or 0),
        base_estimate_seconds=initial_estimate_s,
        source_name=Path(request.file_name or request.file_path).stem,
        source_thumbnail_url=f"/source-thumbnail/{task['task_id']}",
    )
    await asyncio.to_thread(_create_source_thumbnail, task["task_id"], str(resolved_path))
    _track_user_task(user.id, task["task_id"])
    reservation = await persist_task_and_reserve(
        session,
        task=task,
        user_id=user.id,
        clips_requested=count,
        is_remake=False,
        enable_editing=True,
        conflict_detail=conflict_detail,
        on_cleanup=lambda tid: _release_user_task(user.id, tid),
        log_label="Local",
    )

    await fcfs_queue.enqueue(
        task["task_id"],
        task["created_at"],
        lambda: run_local_pipeline(task["task_id"], str(resolved_path), reservation, user.id, window, request.caption_language, creative),
    )

    return ProcessResponse(
        task_id=task["task_id"],
        status=task["status"],
        credits_reserved=reservation.reserved,
        credits_remaining=reservation.balance_after,
    )
