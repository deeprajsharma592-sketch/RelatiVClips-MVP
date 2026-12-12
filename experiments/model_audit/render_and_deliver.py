"""Isolated downstream rendering (identical LLM2 + HyperFrames) and Clip Vault delivery."""
from __future__ import annotations

import logging
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .ingest import SharedIngest
from .models import AuditModelSpec
from .sandbox import AuditSandbox
from .selector_runner import SelectionAuditResult


@dataclass
class RenderedAuditClip:
    clip_index: int
    clip_id: str
    start: float
    end: float
    duration_s: float
    viral_title: str
    story_score: int
    hook_type: str
    hook_text: str
    render_path: str
    hyperframes_rendered: bool
    style_name: str | None
    director_skills: list[str]
    file_path: str
    storage_url: str | None = None
    thumb_storage_url: str | None = None
    storage_key: str | None = None


@dataclass
class ModelDeliveryResult:
    model: AuditModelSpec
    task_id: str
    rendered_clips: list[RenderedAuditClip] = field(default_factory=list)
    render_errors: list[str] = field(default_factory=list)
    vault_persisted: bool = False
    vault_error: str | None = None


def _tag_benchmark_title(spec: AuditModelSpec, raw_title: str) -> str:
    prefix = f"[BENCHMARK · {spec.label}] "
    clean = (raw_title or "Untitled Clip").strip()
    return f"{prefix}{clean}"[:200]


def _tag_benchmark_hashtags(spec: AuditModelSpec, raw_tags: str) -> str:
    base = (raw_tags or "").strip()
    extra = f"#benchmark #{spec.short_id}"
    combined = f"{base} {extra}".strip() if base else extra
    return combined[:500]


def _download_segments_isolated(
    url: str,
    clips: list[dict[str, Any]],
    task_id: str,
    sandbox: AuditSandbox,
    log: logging.Logger,
) -> None:
    from backend.pipeline.cache import get_cached_segment, save_segment_cache
    from backend.pipeline.surgical import surgical_download_video_youtube
    from backend.utils.config import SURGICAL_BUFFER_SECONDS

    need_dl: list[tuple[int, dict[str, Any]]] = []
    for idx, c in enumerate(clips):
        c_start = float(c["start"])
        c_end = float(c["end"])
        cached = get_cached_segment(url, c_start, c_end)
        if cached is not None and Path(cached).is_file():
            c["video_path"] = str(cached)
            c["video_source_start"] = max(0.0, c_start - SURGICAL_BUFFER_SECONDS)
            c["video_source_end"] = c_end + SURGICAL_BUFFER_SECONDS
            log.info("  [segment %d] experimental segment cache hit [%.1f-%.1fs]", idx + 1, c_start, c_end)
        else:
            need_dl.append((idx, {"start": c_start, "end": c_end}))

    if need_dl:
        dl_results = surgical_download_video_youtube(
            url,
            [item for _, item in need_dl],
            task_id,
            log_fn=lambda msg: log.info("  [dl] %s", msg),
        )
        for (orig_idx, cand), seg_meta in zip(need_dl, dl_results):
            vpath = seg_meta.get("video_path")
            if vpath and Path(vpath).is_file():
                clips[orig_idx]["video_path"] = vpath
                clips[orig_idx]["video_source_start"] = seg_meta.get("source_start")
                clips[orig_idx]["video_source_end"] = seg_meta.get("source_end")
                save_segment_cache(url, cand["start"], cand["end"], Path(vpath))


async def lookup_user_id_by_email(email: str) -> str:
    """Resolve user ID from Postgres without deducting or modifying credits."""
    import asyncio
    from sqlalchemy import select
    from backend.database.models import UserModel
    from backend.database.session import async_session, engine

    async def _query() -> str:
        needle = (email or "").strip().lower()
        async with async_session() as session:
            if needle:
                row = (await session.execute(select(UserModel).where(UserModel.email == needle))).scalar_one_or_none()
                if row is not None:
                    return str(row.id)
                raise RuntimeError(f"No user found with email {email!r} in Postgres")
            rows = (await session.execute(select(UserModel).order_by(UserModel.created_at.asc()))).scalars().all()
            if len(rows) == 1:
                return str(rows[0].id)
            admins = [r for r in rows if getattr(r, "is_admin", False)]
            if len(admins) == 1:
                return str(admins[0].id)
            raise RuntimeError(
                "Pass --user-email <your_relativ_email> so benchmark clips are delivered to the right Clip Vault"
            )

    try:
        return await asyncio.wait_for(_query(), timeout=25.0)
    finally:
        await engine.dispose()


async def _persist_benchmark_task_to_vault(
    *,
    task_id: str,
    user_id: str,
    url: str,
    spec: AuditModelSpec,
    clips_selected: int,
    clips_requested: int,
    rendered: list[RenderedAuditClip],
    cost_usd: float,
    error_note: str | None,
) -> tuple[bool, str | None]:
    """Write benchmark TaskModel + ClipModel rows to Clip Vault without deducting any credits."""
    import asyncio
    from backend.database.models import TaskStatus
    from backend.database.repository import ClipRepository, TaskRepository
    from backend.database.session import async_session, engine
    from backend.services.clip_storage import is_clip_storage_configured, upload_clip_bundle

    vault_url = f"{url}#benchmark={spec.short_id}"
    clip_rows: list[dict[str, Any]] = []

    if is_clip_storage_configured():
        for rc in rendered:
            upload_payload = {
                "clip_id": rc.clip_id,
                "file_path": rc.file_path,
                "thumbnail_path": str(Path(rc.file_path).with_name(f"{rc.clip_id}_thumb.jpg")),
            }
            try:
                uploaded = upload_clip_bundle(upload_payload, task_id=task_id)
                rc.storage_url = uploaded.get("storage_url")
                rc.thumb_storage_url = uploaded.get("thumb_storage_url")
                rc.storage_key = uploaded.get("storage_key")
            except Exception as exc:
                return False, f"Cloud upload failed for {rc.clip_id}: {exc}"

    for rc in rendered:
        fp = Path(rc.file_path)
        size_mb = round(fp.stat().st_size / (1024 * 1024), 2) if fp.is_file() else 0.0
        clip_rows.append(
            {
                "clip_id": rc.clip_id,
                "task_id": task_id,
                "start": rc.start,
                "end": rc.end,
                "duration_s": rc.duration_s,
                "caption": rc.hook_text or "",
                "viral_title": rc.viral_title,
                "hashtags": _tag_benchmark_hashtags(spec, ""),
                "file_path": rc.file_path,
                "file_size_mb": size_mb,
                "story_score": rc.story_score,
                "storage_url": rc.storage_url,
                "thumb_storage_url": rc.thumb_storage_url,
                "storage_key": rc.storage_key,
            }
        )

    status = TaskStatus.COMPLETE.value if rendered else TaskStatus.FAILED.value
    step_text = (
        f"[BENCHMARK · {spec.label}] {len(rendered)}/{clips_requested} clips · ${cost_usd:.4f} LLM"
        if rendered
        else f"[BENCHMARK · {spec.label}] 0 clips · {(error_note or 'failed')[:100]}"
    )

    async def _write_rows() -> None:
        async with async_session() as session:
            await TaskRepository.create(session, vault_url, task_id, user_id=user_id, status=status)
            await TaskRepository.update(
                session,
                task_id,
                status=status,
                progress=100 if rendered else 0,
                step_number=6 if rendered else 4,
                step_name="Complete" if rendered else "Selection Failed",
                current_step=step_text[:200],
                error=(error_note[:500] if not rendered and error_note else None),
                clips_requested=clips_requested,
                clips_selected=clips_selected,
            )
            if clip_rows:
                await ClipRepository.bulk_create(session, clip_rows)

    try:
        # Reset stale pooled TCP connections that waited through multi-minute LLM/render stages.
        await engine.dispose()
        await asyncio.wait_for(_write_rows(), timeout=30.0)
        return True, None
    except Exception as exc:
        return False, f"DB persist failed: {type(exc).__name__}: {exc}"
    finally:
        try:
            await engine.dispose()
        except Exception:
            pass


async def render_and_deliver_model_clips(
    *,
    selection: SelectionAuditResult,
    ingest: SharedIngest,
    sandbox: AuditSandbox,
    log: logging.Logger,
    run_id: str,
    user_id: str | None = None,
    enable_editing: bool = True,
    requested_clip_count: int = 3,
    deliver_to_vault: bool = True,
) -> ModelDeliveryResult:
    """Render up to 3 clips using identical downstream LLM2/HyperFrames pipeline & push to Vault."""
    from backend.pipeline import renderer as renderer_module
    from backend.pipeline.edit_payload import build_edit_engine_payload
    from backend.taste.selector import story_metadata

    spec = selection.model
    task_id = f"audit-{run_id[:8]}-{spec.short_id[:16]}-{uuid.uuid4().hex[:6]}"
    delivery = ModelDeliveryResult(model=spec, task_id=task_id)

    total_cost = sum(t.cost_usd for t in selection.telemetry)
    if not selection.selected_clips:
        if deliver_to_vault and user_id:
            ok, err = await _persist_benchmark_task_to_vault(
                task_id=task_id,
                user_id=user_id,
                url=ingest.url,
                spec=spec,
                clips_selected=0,
                clips_requested=requested_clip_count,
                rendered=[],
                cost_usd=total_cost,
                error_note=selection.selection_error,
            )
            delivery.vault_persisted = ok
            delivery.vault_error = err
        return delivery

    info = ingest.info
    with sandbox.isolated_paths(spec.short_id) as (_, out_dir):
        _download_segments_isolated(ingest.url, selection.selected_clips, task_id, sandbox, log)
        render_video_id = f"audit_{ingest.video_id}_{spec.short_id[:12]}"

        for idx, clip in enumerate(selection.selected_clips):
            src_media = clip.get("video_path")
            if not src_media or not Path(str(src_media)).is_file():
                msg = f"Clip {idx + 1}: media segment download missing"
                delivery.render_errors.append(msg)
                log.error("[%s] %s", spec.label, msg)
                continue

            render_clip_in = {**clip, **story_metadata(clip)}
            render_clip_in["caption_font"] = "studio"
            render_clip_in["style"] = {"preset": "studio", "overrides": {}}
            render_clip_in["enable_editing"] = bool(enable_editing)
            render_clip_in["enable_hyperframes"] = bool(enable_editing)
            render_clip_in["creative_options"] = dict(info.get("creative_options") or {"niche": "general"})
            render_clip_in["url"] = ingest.url

            edit_payload = build_edit_engine_payload(render_clip_in, info or {}, task_id, idx + 1)
            if edit_payload:
                render_clip_in["edit_engine"] = edit_payload

            log.info(
                "[%s] Rendering clip %d/%d [%.1f-%.1fs] (enable_editing=%s)...",
                spec.label,
                idx + 1,
                len(selection.selected_clips),
                float(clip["start"]),
                float(clip["end"]),
                enable_editing,
            )
            try:
                out = renderer_module.render_clip(
                    str(src_media),
                    render_clip_in,
                    idx + 1,
                    render_video_id,
                    task_id,
                    lambda m, s=spec.label, k=idx + 1: log.info("  [%s clip %d] %s", s, k, m),
                )
            except Exception as exc:
                msg = f"Clip {idx + 1} render error: {type(exc).__name__}: {exc}"
                delivery.render_errors.append(msg)
                log.error("[%s] %s", spec.label, msg)
                continue

            if not out or not out.get("file_path") or not Path(out["file_path"]).is_file():
                msg = f"Clip {idx + 1}: render returned no playable MP4"
                delivery.render_errors.append(msg)
                log.error("[%s] %s", spec.label, msg)
                continue

            raw_title = str(clip.get("viral_title") or out.get("viral_title") or "Clip")
            tagged_title = _tag_benchmark_title(spec, raw_title)
            delivery.rendered_clips.append(
                RenderedAuditClip(
                    clip_index=idx + 1,
                    clip_id=str(out["clip_id"]),
                    start=float(clip["start"]),
                    end=float(clip["end"]),
                    duration_s=float(out.get("duration_s") or clip["duration_s"]),
                    viral_title=tagged_title,
                    story_score=int(clip.get("story_score") or 0),
                    hook_type=str(clip.get("hook_type") or "none"),
                    hook_text=str(clip.get("hook_text") or ""),
                    render_path=str(out.get("render_path") or ""),
                    hyperframes_rendered=bool(out.get("hyperframes_rendered")),
                    style_name=out.get("style_name"),
                    director_skills=list(out.get("director_skills") or []),
                    file_path=str(out["file_path"]),
                )
            )
            # Keep sandboxed outputs directory organized even if local playback is needed.
            if Path(out["file_path"]).parent != out_dir:
                shutil.copy2(out["file_path"], out_dir / Path(out["file_path"]).name)

    if deliver_to_vault and user_id:
        ok, err = await _persist_benchmark_task_to_vault(
            task_id=task_id,
            user_id=user_id,
            url=ingest.url,
            spec=spec,
            clips_selected=len(selection.selected_clips),
            clips_requested=requested_clip_count,
            rendered=delivery.rendered_clips,
            cost_usd=total_cost,
            error_note="; ".join(delivery.render_errors) or selection.selection_error,
        )
        delivery.vault_persisted = ok
        delivery.vault_error = err

    return delivery
