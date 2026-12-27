from __future__ import annotations

from datetime import datetime
from typing import Optional, List
from sqlalchemy import select, func, update, delete
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from .models import TaskModel, ClipModel, TaskStatus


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
        is_clip = TaskModel.job_kind.is_distinct_from("edit")
        recent = (select(folder).where(TaskModel.user_id == user_id, is_clip)
                  .group_by(folder).order_by(func.max(TaskModel.created_at).desc()).limit(limit))
        result = await session.execute(
            select(TaskModel)
            .options(selectinload(TaskModel.clips))
            .where(TaskModel.user_id == user_id, is_clip, folder.in_(recent))
            .order_by(TaskModel.created_at.desc())
        )
        return list(result.scalars().all())


class ClipRepository:

    @staticmethod
    async def bulk_create(session: AsyncSession, clips_data: list[dict]) -> list[ClipModel]:
        clips = []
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

        # Commit each upload with its new clip. Repeated completion callbacks
        # update existing clips. YouTube uploads are never queued here: each one
        # needs a preview and an explicit per-clip approval from the creator.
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
