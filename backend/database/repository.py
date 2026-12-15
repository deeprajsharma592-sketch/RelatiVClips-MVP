from __future__ import annotations

from datetime import datetime
from typing import Optional, List
from sqlalchemy import select, func, update, delete
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from .models import TaskModel, ClipModel, TaskStatus, ScheduledPostModel, SocialAccountModel


class TaskRepository:

    @staticmethod
    async def create(
        session: AsyncSession,
        url: str,
        task_id: str,
        user_id: str | None = None,
        status: str = TaskStatus.QUEUED.value,
        clips_requested: int | None = None,
        commit: bool = True,
        folder_task_id: str | None = None,
    ) -> TaskModel:
        task = TaskModel(
            task_id=task_id,
            url=url,
            user_id=user_id,
            status=status,
            clips_requested=clips_requested,
            folder_task_id=folder_task_id,
        )
        session.add(task)
        if commit:
            await session.commit()
            await session.refresh(task)
        else:
            await session.flush()
        return task

    @staticmethod
    async def get(session: AsyncSession, task_id: str) -> Optional[TaskModel]:
        result = await session.execute(select(TaskModel).where(TaskModel.task_id == task_id))
        return result.scalar_one_or_none()

    @staticmethod
    async def update(session: AsyncSession, task_id: str, **kwargs) -> Optional[TaskModel]:
        task = await TaskRepository.get(session, task_id)
        if not task:
            return None
        _TASK_STR_LIMITS = {
            "status": 20,
            "current_step": 200,
            "step_name": 100,
        }
        for key, value in kwargs.items():
            if hasattr(task, key):
                if key in _TASK_STR_LIMITS and isinstance(value, str):
                    value = value[:_TASK_STR_LIMITS[key]]
                setattr(task, key, value)
        task.updated_at = datetime.now()
        await session.commit()
        await session.refresh(task)
        return task

    @staticmethod
    async def get_queue_info(session: AsyncSession) -> dict:
        counts = {}
        for status in TaskStatus:
            result = await session.execute(
                select(func.count(TaskModel.task_id)).where(TaskModel.status == status.value)
            )
            counts[status.value] = result.scalar() or 0
        return {
            "active": counts.get("processing", 0),
            "queued": counts.get("queued", 0),
            "completed": counts.get("complete", 0),
            "failed": counts.get("failed", 0),
            "max_concurrent": 2,
        }

    @staticmethod
    async def count_by_status(session: AsyncSession, status: TaskStatus) -> int:
        result = await session.execute(
            select(func.count(TaskModel.task_id)).where(TaskModel.status == status.value)
        )
        return result.scalar() or 0

    @staticmethod
    async def promote_queued(session: AsyncSession, max_concurrent: int = 2) -> Optional[str]:
        active = await TaskRepository.count_by_status(session, TaskStatus.PROCESSING)
        if active < max_concurrent:
            result = await session.execute(
                select(TaskModel).where(TaskModel.status == TaskStatus.QUEUED.value)
                .order_by(TaskModel.created_at).limit(1)
            )
            task = result.scalar_one_or_none()
            if task:
                task.status = TaskStatus.PROCESSING
                task.position = None
                task.step_number = 1
                task.step_name = "Starting..."
                await session.commit()
                return task.task_id
        return None

    @staticmethod
    async def remove(session: AsyncSession, task_id: str) -> bool:
        task = await TaskRepository.get(session, task_id)
        if task and task.status in (TaskStatus.COMPLETE.value, TaskStatus.FAILED.value):
            await session.delete(task)
            await session.commit()
            return True
        return False

    @staticmethod
    async def get_vault_for_user(
        session: AsyncSession,
        user_id: str,
        limit: int = 50,
    ) -> list[TaskModel]:
        """Return recent tasks and eagerly loaded clips for a user's Clip Vault."""
        # Limit folders, not batches, so a recent append includes its older parent.
        folder = func.coalesce(TaskModel.folder_task_id, TaskModel.task_id)
        recent = (select(folder).where(TaskModel.user_id == user_id)
                  .group_by(folder).order_by(func.max(TaskModel.created_at).desc()).limit(limit))
        result = await session.execute(
            select(TaskModel)
            .options(selectinload(TaskModel.clips))
            .where(TaskModel.user_id == user_id, folder.in_(recent))
            .order_by(TaskModel.created_at.desc())
        )
        return list(result.scalars().all())


async def enqueue_youtube_auto_uploads(
    session: AsyncSession,
    new_clips: dict[str, list[ClipModel]],
) -> None:
    """Queue automatic YouTube uploads for newly created complete clips."""
    from ..services.rights_review import automatic_upload_allowed
    from ..utils.social_copy import (
        _heuristic_social_copy,
        build_post_caption,
        clean_clip_title,
        social_copy,
    )

    flush = getattr(session, "flush", None)
    if callable(flush) and any(new_clips.values()):
        res = flush()
        if hasattr(res, "__await__"):
            await res

    for task_id, batch in new_clips.items():
        if not batch:
            continue
        accounts = (await session.execute(
            select(SocialAccountModel)
            .join(TaskModel, TaskModel.user_id == SocialAccountModel.user_id)
            .where(TaskModel.task_id == task_id, TaskModel.status == TaskStatus.COMPLETE.value,
                   SocialAccountModel.platform == "youtube")
        )).scalars().all()
        if len(accounts) != 1:
            continue
        account = accounts[0]
        if not account.access_token or not account.platform_account_id:
            continue
        settings = account.youtube_auto_upload or {}
        if (not settings.get("grant") or settings.get("channel_id") != account.platform_account_id
                or settings.get("visibility") not in {"private", "unlisted", "public"}):
            continue
        for clip in batch:
            if not await automatic_upload_allowed(session, clip, account.user_id, account.platform_account_id):
                continue
            clean_title = clean_clip_title(
                clip.viral_title or "",
                hook=clip.caption or "",
                description=clip.description or "",
            )
            post_caption = build_post_caption(clip.description or "", clip.caption or "", clean_title)
            parsed_tags = social_copy({"hashtags": clip.hashtags}).get("hashtags", "")
            if not post_caption or not parsed_tags:
                fallback_copy = _heuristic_social_copy({
                    "viral_title": clean_title,
                    "caption": clip.caption or "",
                    "description": clip.description or "",
                    "hashtags": clip.hashtags or "",
                })
                post_caption = post_caption or fallback_copy["description"]
                parsed_tags = parsed_tags or fallback_copy["hashtags"]
            session.add(ScheduledPostModel(
                user_id=account.user_id, clip_id=clip.clip_id, platforms=["youtube"],
                target_accounts={"youtube": account.platform_account_id},
                auto_upload_grant=settings["grant"], privacy_status=settings["visibility"],
                title=(clean_title or "RelatiV Short")[:100],
                caption=post_caption,
                hashtags=parsed_tags or clip.hashtags,
                status="queued", scheduled_at=datetime.utcnow(),
            ))


class ClipRepository:

    @staticmethod
    async def bulk_create(session: AsyncSession, clips_data: list[dict]) -> list[ClipModel]:
        clips = []
        new_clips: dict[str, list[ClipModel]] = {}
        for data in clips_data:
            clip_id = data.get("clip_id")
            existing = None
            if clip_id:
                existing = await ClipRepository.get_by_clip_id(session, clip_id)
            if existing is not None:
                for key, value in data.items():
                    if hasattr(existing, key) and key != "id":
                        if value is not None or key in {"storage_url", "thumb_storage_url", "storage_key"}:
                            if value is not None:
                                setattr(existing, key, value)
                clips.append(existing)
            else:
                clip = ClipModel(**data)
                session.add(clip)
                clips.append(clip)
                new_clips.setdefault(clip.task_id, []).append(clip)

        # Commit each upload with its new clip. Repeated completion callbacks
        # update existing clips and cannot enqueue a second copy.
        await enqueue_youtube_auto_uploads(session, new_clips)
        await session.commit()
        for clip in clips:
            await session.refresh(clip)
        return clips

    @staticmethod
    async def get_by_task(session: AsyncSession, task_id: str) -> list[ClipModel]:
        result = await session.execute(
            select(ClipModel).where(ClipModel.task_id == task_id).order_by(ClipModel.start)
        )
        return list(result.scalars().all())

    @staticmethod
    async def get_by_clip_id(session: AsyncSession, clip_id: str) -> Optional[ClipModel]:
        result = await session.execute(select(ClipModel).where(ClipModel.clip_id == clip_id))
        return result.scalar_one_or_none()

    @staticmethod
    async def update_storage_urls(
        session: AsyncSession,
        clip_id: str,
        *,
        storage_url: Optional[str] = None,
        thumb_storage_url: Optional[str] = None,
        storage_key: Optional[str] = None,
    ) -> Optional[ClipModel]:
        clip = await ClipRepository.get_by_clip_id(session, clip_id)
        if clip is None:
            return None
        if storage_url is not None:
            clip.storage_url = storage_url
        if thumb_storage_url is not None:
            clip.thumb_storage_url = thumb_storage_url
        if storage_key is not None:
            clip.storage_key = storage_key
        await session.commit()
        await session.refresh(clip)
        return clip
