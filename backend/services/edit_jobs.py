"""Edit intake and durable admission. Shares the upload store with Clips."""
import asyncio
from pathlib import Path
import re
import uuid
from fastapi import HTTPException

from .edit_access import submission_options
from . import dispatch, worker_media
from ..utils.config import TEMP_DIR
from ..pipeline.source_window import parse_window, youtube_id


async def submit_edit(data, user, session):
    creative = submission_options(user, data.get("brief"))
    if not creative:
        raise HTTPException(422, "Add an edit direction.")
    if dispatch.role() != "api":
        raise HTTPException(503, "Edit requires a connected Edit worker.")
    try:
        window = parse_window(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    options = dict(creative_options=creative, enable_editing=True, source_window=window)
    if data.get("url"):
        video_id = youtube_id(data["url"])
        if not video_id or data.get("copyright_check") or data.get("start_percent") is not None:
            raise HTTPException(422, "Choose a YouTube video or an exact time range for Edit.")
        return await dispatch.admit(session, user.id, kind="edit", clip_count=1,
            source=f"https://www.youtube.com/watch?v={video_id}", options={**options, "youtube": True},
            duration_s=window[1]-window[0] if window else None, submission_key=data.get("idempotency_key"))

    from ..pipeline.ingestion import get_video_duration
    path = Path(data.get("file_path") or "").resolve()
    owner = re.sub(r"[^A-Za-z0-9]", "", str(user.id))[:12] or "user"
    if not path.is_relative_to((TEMP_DIR / "uploads").resolve()) or not path.name.startswith(owner+"_") or not path.is_file():
        raise HTTPException(403, "Choose your own uploaded recording.")
    length = await asyncio.to_thread(get_video_duration, str(path))
    if window and window[1] > length:
        raise HTTPException(422, "Select timestamps inside the recording.")
    task_id, owner_id = str(uuid.uuid4()), user.id
    await session.commit()
    key = await asyncio.to_thread(worker_media.stage_source, task_id, str(path))
    try:
        result = await dispatch.admit(session, owner_id, kind="edit", clip_count=1,
            source=f"Edit recording: {path.name}", options=options, source_key=key, task_id=task_id,
            duration_s=window[1]-window[0] if window else length, submission_key=data.get("idempotency_key"))
    except HTTPException:
        await session.rollback()
        await asyncio.to_thread(worker_media.delete_source, task_id, key)
        raise
    if result.task_id != task_id:
        await asyncio.to_thread(worker_media.delete_source, task_id, key)
    path.unlink(missing_ok=True)
    return result
