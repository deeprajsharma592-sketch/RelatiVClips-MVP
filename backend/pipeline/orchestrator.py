"""
Pipeline orchestrator — runs the 9-stage new pipeline end-to-end.

This is the "configured and works" entrypoint. It glues together:
  1. URL analysis
  2. Audio energy peaks
  3. Hook detection
  4. Surgical segment download
  5. Per-segment transcription
  6. Taste/Niche selection (LLM with energy-peak fallback)
  7. Face detection
  8. Render
  9. Captions

Designed to be:
  - Testable: every stage is pluggable (smoke test injects fakes).
  - Resilient: each stage's failure is caught; the pipeline continues
    with a sensible fallback (no-LLM → energy fallback, etc).
  - Observable: each stage emits a progress callback.

Usage:
    from backend.pipeline.orchestrator import run_new_pipeline

    result = run_new_pipeline(
        source="https://youtube.com/watch?v=...",
        creator_id="creator_123",
        task_id="task_abc",
        progress=lambda step, msg: print(f"[{step}] {msg}"),
    )
"""
from typing import List, Dict, Optional, Callable
import logging
import time
from pathlib import Path
import uuid

from ..utils.config import TEMP_DIR, OUTPUTS_DIR
from . import audio_analysis
from . import hooks as hook_stage
from . import surgical as surgical_stage
from ..database import rag_store  # ChromaDB-backed RAG (2026-06-25)
from . import transcription as transcription_module
from . import face_detection as face_stage
from . import renderer as renderer_module
from . import url_analyzer
from ..taste import icl as taste_icl
from ..taste import selector as taste_selector
from ..taste import store as taste_store
from ..taste.providers import select_provider as _select_provider  # noqa: E402

from ..services import transcription as transcription_service
from ..services.pipeline_metrics import timed

log = logging.getLogger(__name__)

ProgressCallback = Optional[Callable[[str, str], None]]


def get_default_llm_callable() -> Callable[[str], str]:
    """Return a callable that uses the auto-selected LLM provider.

    Used when the orchestrator's `llm_callable` arg is not provided.
    Uses only the fixed chain: Anthropic Haiku 5.5, OpenRouter Haiku 5.5,
    then OpenRouter DeepSeek V4.1 Flash 1017.
    """
    provider = _select_provider()
    log.info(f"Default LLM callable using provider: {provider.name}")
    return provider.generate


def _emit(progress: ProgressCallback, stage: str, msg: str) -> None:
    """Fire a progress event. Never raises (UI must not break the pipeline)."""
    try:
        if progress:
            progress(stage, msg)
    except Exception as e:
        log.warning(f"progress callback failed: {e}")


def _publish(task_id: Optional[str], stage: str, **payload) -> None:
    """Publish a real completed-stage event for SSE; polling is unaffected."""
    if not task_id:
        return
    try:
        from .events import emit_stage

        emit_stage(task_id, stage, **payload)
    except Exception:
        pass


def _detect_source_type(source: str) -> str:
    if "youtube.com" in source or "youtu.be" in source:
        return "youtube"
    return "local"


def _run_stage_1_url_analyze(source: str, progress: ProgressCallback) -> Dict:
    """Stage 1: analyze URL/path and extract metadata (no full download)."""
    _emit(progress, "analyze", f"Analyzing source: {source[:80]}")
    return url_analyzer.analyze_url(source)


def _run_stage_2_energy(audio_path: str, progress: ProgressCallback) -> Dict:
    """Stage 2: extract RMS energy peaks from the audio."""
    _emit(progress, "energy", "Analyzing audio energy peaks...")
    return audio_analysis.analyze_audio_peaks(audio_path)


def _run_stage_3_hooks(
    peaks: Dict,
    transcript: Optional[Dict],
    progress: ProgressCallback,
    *,
    min_hook_score: float = 0.3,
    top_n: int = 10,
) -> Dict:
    """Stage 3: turn peaks into ranked hook candidates."""
    _emit(progress, "hooks", f"Scoring hooks from {len(peaks.get('peaks', []))} energy peaks...")
    return hook_stage.detect_hooks(
        peaks,
        transcript=transcript,
        min_hook_score=min_hook_score,
        top_n=top_n,
    )


@timed("extraction")
def _run_stage_4_surgical(
    source: str, candidates: List[Dict], source_type: str,
    task_id: str, progress: ProgressCallback,
) -> List[Dict]:
    """Stage 4: download only the segments around each hook candidate."""
    _emit(progress, "surgical", f"Fetching {len(candidates)} segment(s)...")
    log_fn = lambda m: _emit(progress, "surgical", m)
    if source_type == "youtube":
        return surgical_stage.surgical_download_youtube(
            source, candidates, task_id, log_fn=log_fn,
        )
    return surgical_stage.surgical_extract_local(
        source, candidates, task_id, log_fn=log_fn,
    )


@timed("transcription")
def _run_stage_5_transcribe_segments(
    segments: List[Dict], task_id: str, progress: ProgressCallback,
    precomputed_transcript: Optional[Dict] = None,
) -> List[Dict]:
    """Stage 5: transcribe each segment individually.

    If `precomputed_transcript` is provided (e.g. YouTube captions via
    transcript_fetcher), skip RunPod entirely and attach the pre-built
    segments to each surgical segment. This is the cost-saver path: when
    YouTube already has captions, we pay nothing for transcription.
    """
    if precomputed_transcript and precomputed_transcript.get("segments"):
        _emit(progress, "transcribe", f"Using pre-built transcript ({len(precomputed_transcript['segments'])} segments) — skipping cloud transcription")
        for seg in segments:
            seg["transcript"] = precomputed_transcript
        return segments

    results = []
    for i, seg in enumerate(segments):
        path = seg.get("audio_path")
        if not path or not Path(path).exists():
            log.warning(f"segment {i} has no audio_path, skipping transcription")
            continue
        _emit(progress, "transcribe", f"Transcribing segment {i+1}/{len(segments)}...")
        try:
            tr = transcription_service.transcribe(
                path, task_id=f"{task_id}_seg{i}",
                progress=lambda msg: _emit(progress, "transcribe", f"  seg{i}: {msg}"),
            )
            seg["transcript"] = tr
            results.append(seg)
        except Exception as exc:
            log.error("Transcription failed for segment %d: %s", i, type(exc).__name__)
            if transcription_service.transcription_mode() != "auto":
                raise RuntimeError(f"Transcription failed for segment {i + 1}") from None
    return results


@timed("selection")
def _run_stage_6_taste_select(
    candidates: List[Dict],
    transcript: Optional[Dict],
    creator_id: Optional[str],
    video_meta: Dict,
    progress: ProgressCallback,
    llm_callable: Optional[Callable[[str], str]] = None,
    audio_features: Optional[Dict] = None,
    taste_profile: Optional[Dict] = None,
) -> List[Dict]:
    """Stage 6: build ICL prompt, call LLM, parse, rank, filter.

    COST CONTROL — three layers, in order:
      1. Smart-skip: if we have 3+ high-confidence moments, skip the LLM
         entirely. Saves the ~$0.003 per call on "obvious" requests.
      2. Budget check: if daily budget is exhausted, skip the LLM and use
         lexical fallback. Prevents a runaway prompt from blowing the cap.
      3. Normal LLM call with strict token caps.

    audio_features (NEW 2026-06-15): dict with {peaks, valleys} from
    stage 2. Used by retention scoring + clip design.

    taste_profile (2026-06-21): creator's DB taste preferences. If not
    provided, loaded from the DB using creator_id. This drives the ICL
    prompt's hard constraints (niche, hook style, audience, avoid topics).
    """
    from ..llm import cost_control

    _emit(progress, "taste", "Selecting clips with taste-aware AI...")

    # ── LAYER 1: smart-skip ────────────────────────────────────────────
    # If we have 3+ moments with score >= SMART_SKIP_MIN_SCORE, the detection
    # has done its job and the LLM is not needed for selection. We still use
    # the orchestrator's rank_candidates to produce the final shape.
    smart_skip, skip_reason = cost_control.should_smart_skip(candidates)
    if smart_skip:
        cost_control.record_skipped_smart()
        _emit(progress, "taste",
              f"Smart-skip: {skip_reason}. Using top-3 by score (LLM not called).")
        # Use top-N by score as the "picks" — no LLM, no cost
        sorted_c = sorted(candidates, key=lambda c: c.get("score", 0), reverse=True)
        # Build a synthetic llm_response so rank_candidates does the right thing
        synthetic_picks = []
        for i, c in enumerate(sorted_c[:3], 1):
            snippet = (c.get("snippet") or c.get("text") or c.get("reason") or "").strip()
            words = snippet.split()[:5] if snippet else ["WATCH", "THIS"]
            default_title = " ".join(w.upper() for w in words if w.isalnum())[:40] or "WATCH THIS"
            synthetic_picks.append({
                "moment_index": i,
                "trim_start": 0.0,
                "trim_end": 0.0,
                "viral_title": default_title,
                "caption": snippet[:100] or "(no caption)",
                "hashtags": "#shorts #viral",
                "reason": f"Smart-skip: score={c.get('score', 0):.2f} (LLM not called)",
            })
        return taste_selector.rank_candidates(
            candidates, synthetic_picks, video_duration=video_meta.get("duration_s", 0),
            transcript=transcript,
        )

    # ── LAYER 2: budget check ──────────────────────────────────────────
    if cost_control.budget_exceeded():
        cost_control.record_skipped_budget()
        _emit(progress, "taste",
              f"LLM daily budget (${cost_control.LLM_DAILY_BUDGET_USD:.2f}) "
              f"exhausted. Using energy-peak fallback.")
        return taste_selector.rank_candidates(
            candidates, None, video_duration=video_meta.get("duration_s", 0),
            transcript=transcript,
        )

    # ── LAYER 2.5: pick model tier (smart / calibration / budget / fallback) ──
    from ..llm import model_router
    model_name, tier, cost_per_pick = model_router.pick_model()
    _emit(progress, "taste",
          f"LLM tier: {tier} ({model_name}, ${cost_per_pick:.6f}/pick)")

    history = []
    if creator_id and taste_store.creator_exists(creator_id):
        history = taste_store.load_history(creator_id, limit=10)

    # ── TASTE PROFILE: load from DB if not provided (2026-06-21) ──────
    # This is the creator's onboarding preferences that drive ICL constraints.
    if taste_profile is None and creator_id:
        try:
            import asyncio
            # run_new_pipeline is sync; use a fresh loop to await the DB call
            taste_profile = asyncio.get_event_loop().run_until_complete(
                taste_store.load_taste_profile_db(creator_id)
            )
        except Exception:
            taste_profile = {}
    if not taste_profile:
        taste_profile = {}

    # ── NEW (2026-06-15): Archetype + retention scoring pre-pass ─────────
    # 0 LLM tokens. ~50ms. Gives the LLM structured context so it can
    # write archetype-specific copy instead of guessing.
    # NOTE: 'transcript' is the function parameter, not video_meta._transcript.
    # 'audio_features' is the new function parameter.
    _af = audio_features or {}

    archetype: str = "general"
    arch_confidence: float = 0.0
    retention_scores: Optional[Dict[int, Dict[str, float]]] = None

    try:
        from .archetype import detect_archetype, archetype_specific_guidance
        from .retention import score_window, ARCHETYPE_WEIGHTS
        from .postcheck import post_check_picks
        from .clip_design import design_clip

        arch_result = detect_archetype(transcript) if transcript else None
        archetype = arch_result.primary if arch_result else "general"
        arch_confidence = arch_result.confidence if arch_result else 0.0

        # Score each candidate's retention features
        retention_scores = {}
        for i, c in enumerate(candidates, 1):
            s = float(c.get("start", 0))
            e = float(c.get("end", 0))
            f = score_window(transcript or {}, _af, s, e, archetype=archetype)
            retention_scores[i] = {
                "composite": f.composite(ARCHETYPE_WEIGHTS.get(archetype, ARCHETYPE_WEIGHTS["general"])),
                "energy_peak": f.energy_peak,
                "power_words": f.power_words,
                "question": f.question,
                "numbers": f.numbers,
                "first_person": f.first_person,
                "speech_rate": f.speech_rate,
            }
        _emit(progress, "taste",
              f"Archetype: {archetype} ({arch_confidence:.2f}) — "
              f"scored {len(retention_scores)} candidate(s)")
    except Exception as e:
        log.warning(f"Archetype/retention pre-pass failed: {e}")

    # Build moments list for the new prompt with expanded narrative context
    moment_list = []
    all_segs = (transcript.get("segments") or []) if transcript else []
    for i, c in enumerate(candidates, 1):
        c_start = float(c.get("start", 0))
        c_end = float(c.get("end", 0))

        # Build expanded narrative context from surrounding transcript segments if available
        context_snippet = ""
        if all_segs:
            overlapping_texts = [
                s.get("text", "").strip() for s in all_segs
                if float(s.get("end", 0)) >= c_start - 2.0 and float(s.get("start", 0)) <= c_end + 25.0
                and s.get("text", "").strip()
            ]
            if overlapping_texts:
                context_snippet = " ".join(overlapping_texts)[:600]

        if not context_snippet:
            context_snippet = (c.get("snippet") or c.get("reason") or c.get("text") or "")[:500]

        moment_list.append(taste_icl.Moment(
            index=i,
            start=c_start,
            end=c_end,
            signal_type=c.get("signal_type", "peak"),
            score=float(c.get("score", c.get("hook_score", 0.5))),
            snippet=context_snippet,
            source=c.get("source", "pre_scored"),
            story_position=float(c.get("story_position", 0.5)),
        ))

    # ── RAG retrieval (2026-06-25): ChromaDB vector search ───────────────
    # Build the context block before calling the LLM.
    # Uses the transcript as the query to retrieve the most relevant
    # hit/miss/hook chunks from the creator's taste collection.
    # Non-fatal: if RAG fails, pipeline continues without it.
    rag_context: Optional[dict] = None
    if creator_id and candidates:
        try:
            # Build a representative transcript snippet from the candidates
            snippet = " ".join(
                c.get("snippet", "") or c.get("reason", "") or ""
                for c in candidates[:5]
            )[:600]

            # ── Fetch hits, misses, and taste in separate queries ────────
            # ChromaDB 1.x `where` only supports ONE condition at a time.
            # We run three queries instead of one to work around this.
            hits, misses, taste_chunks, hooks = [], [], [], []
            try:
                hits = rag_store.retrieve(creator_id, snippet, top_k=3,
                    chunk_types=["hit"], archetype_filter=None)
            except Exception: pass
            try:
                misses = rag_store.retrieve(creator_id, snippet, top_k=2,
                    chunk_types=["miss"], archetype_filter=None)
            except Exception: pass
            try:
                taste_chunks = rag_store.retrieve(creator_id, snippet, top_k=1,
                    chunk_types=["taste"], archetype_filter=None)
            except Exception: pass
            try:
                hooks = rag_store.retrieve(creator_id, snippet, top_k=2,
                    chunk_types=["hook"], archetype_filter=None)
            except Exception: pass

            # Post-filter by archetype (ChromaDB 1.x limitation workaround)
            if archetype:
                for lst in [hits, misses, taste_chunks, hooks]:
                    lst[:] = [c for c in lst if c.get("archetype") == archetype]

            rag_context = {
                "hits": hits,
                "misses": misses,
                "taste": taste_chunks[0] if taste_chunks else None,
                "hooks": hooks,
                "total_tokens_approx": int(
                    sum(len(c["content"].split()) for c in hits + misses + hooks) * 1.33
                ),
            }

            n_hits = len(rag_context["hits"])
            n_misses = len(rag_context["misses"])
            if n_hits or rag_context.get("taste"):
                _emit(progress, "rag",
                      f"RAG: {n_hits} hits, {n_misses} misses retrieved "
                      f"(~{rag_context.get('total_tokens_approx', 0)} tokens)")
        except Exception as e:
            import logging
            logging.getLogger("orchestrator").warning(f"RAG retrieval failed: {e}")

    # Use the NEW archetype-aware prompt when we have candidates + retention
    if moment_list and retention_scores:
        prompt = taste_icl.build_archetype_aware_prompt(
            moments=moment_list,
            video_meta=video_meta,
            archetype=archetype,
            archetype_confidence=arch_confidence,
            retention_scores=retention_scores,
            max_picks=3,
            creator_history=history,
            taste_profile=taste_profile,
            rag_context=rag_context,  # 2026-06-25: ChromaDB RAG injection
        )
    else:
        # Fallback to legacy prompt
        hook_dataclasses = [
            taste_icl.HookCandidate(
                start=c.get("start", 0),
                end=c.get("end", 0),
                hook_score=c.get("hook_score", 0),
                components=c.get("components", {}),
                reason=c.get("reason", ""),
                surgical_padding_s=float(c.get("surgical_padding_s", 0) or 0),
                source_start=c.get("source_start"),
                source_end=c.get("source_end"),
                source_url=c.get("source_url"),
            )
            for c in candidates
        ]
        prompt = taste_icl.build_prompt(
            creator_history=history,
            hook_candidates=hook_dataclasses,
            video_meta=video_meta,
        )

    # Auto-default to the highest-priority LLM provider if none was passed in.
    # The user typically wants Claude to run hook selection when a key is set.
    if llm_callable is None:
        try:
            llm_callable = get_default_llm_callable()
        except Exception as e:
            log.warning(f"Could not init default LLM callable: {e}")

    llm_response: Optional[List[Dict]] = None
    if llm_callable is not None:
        try:
            raw = llm_callable(prompt)
            llm_response = taste_icl.parse_moment_response(raw)
            # NEW (2026-06-15): Post-check + clip design on the LLM picks
            try:
                # 1. Source-side clip design (sentence boundaries, rehook)
                designed_picks = []
                for p in llm_response or []:
                    mid = p.get("moment_index")
                    cand = next((c for i, c in enumerate(candidates, 1) if i == mid), None)
                    if not cand:
                        designed_picks.append(p)
                        continue
                    bounds = design_clip(
                        start=float(cand.get("start", 0)),
                        end=float(cand.get("end", 0)),
                        transcript=transcript or {},
                        audio_features=_af,
                        video_duration=video_meta.get("duration_s", 0),
                    )
                    p["start"] = bounds.start
                    p["end"] = bounds.end
                    p["source_start"] = cand.get("source_start", bounds.start)
                    p["source_end"] = cand.get("source_end", bounds.end)
                    p["_snap_reasons"] = {
                        "start": bounds.snap_start_reason,
                        "end": bounds.snap_end_reason,
                    }
                    designed_picks.append(p)
                # 2. Post-check (hook quality, title rewrite, time overlap)
                llm_response, _post_results = post_check_picks(
                    designed_picks, archetype=archetype, min_confidence=0.3,
                )
                rewrites = sum(len(r.rewrites_applied) for r in _post_results)
                _emit(progress, "taste",
                      f"Post-check: {rewrites} rewrite(s) applied for archetype={archetype}")
            except Exception as e:
                log.warning(f"Post-check failed (non-fatal): {e}")
        except Exception as e:
            log.warning(f"LLM call failed, falling back to energy: {e}")
    else:
        _emit(progress, "taste", "No LLM configured — using energy-peak fallback")

    ranked = taste_selector.rank_candidates(
        candidates, llm_response, video_duration=video_meta.get("duration_s", 0),
        transcript=transcript,
    )
    # Carry the zero-token content classification into the framing engine. This
    # is a hint, not a hard override: the visual policy still verifies that a
    # landscape context layout is appropriate for the actual clip.
    for clip in ranked:
        clip.setdefault("archetype", archetype)
        clip.setdefault("archetype_confidence", arch_confidence)
    return ranked


@timed("tracking")
def _run_stage_7_face_data(
    source: str, segments: List[Dict], progress: ProgressCallback,
) -> List[Dict]:
    """Stage 7: face data for the renderer (one pass per segment)."""
    for seg in segments:
        path = seg.get("audio_path")  # the audio segment we already have
        if not path or not Path(path).exists():
            seg["face_data"] = None
            continue
        try:
            # get_batch_face_data takes clips list, returns face tracking
            face_data = face_stage.get_batch_face_data(path, [seg])
            seg["face_data"] = face_data[0] if face_data else None
        except Exception as e:
            log.warning(f"face detection failed for segment, center-cropping: {e}")
            seg["face_data"] = None
    return segments


@timed("render")
def _run_stage_8_render(
    clips: List[Dict], source: str, video_id: str, task_id: str,
    progress: ProgressCallback,
    on_clip=None,
) -> List[Dict]:
    """Stage 8: render each final clip, concurrently when configured."""
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime
    import threading

    def _render_one(i: int, clip: Dict):
        _emit(progress, "render", f"Rendering clip {i+1}/{len(clips)}...")
        # Use video_path (full H.264 video) over audio_path.
        clip_input = (
            clip.get("video_path")
            or clip.get("audio_path")
            or clip.get("file_path")
            or source
        )
        try:
            out = renderer_module.render_clip(
                video_path=clip_input,
                clip=clip,
                clip_index=i + 1,
                video_id=video_id or "local",
                task_id=task_id,
                progress_callback=lambda m: _emit(progress, "render", m),
            )
            if not out:
                return None
            # The renderer returns a NEW clip_id; rebuild the clip dict
            # so the download endpoint can find the file by clip_id.
            duration = round(clip.get("end", 0) - clip.get("start", 0), 2)
            return {
                **clip,
                **out,
                "caption": clip.get("suggested_caption") or clip.get("caption") or "",
                "clip_id": out.get("clip_id"),
                "file_path": out.get("file_path"),  # was "output_path"
                "file_size_mb": out.get("file_size_mb", 0),
                "duration_s": duration,
                "created_at": datetime.utcnow().isoformat() + "Z",
            }
        except Exception as e:
            log.error(f"render failed for clip {i}: {e}")
            return None

    workers_fn = getattr(renderer_module, "clip_parallelism", None)
    workers = min(workers_fn() if callable(workers_fn) else 1, len(clips)) if clips else 1
    rendered = []
    if workers <= 1:
        for i, clip in enumerate(clips):
            item = _render_one(i, clip)
            if item:
                rendered.append(item)
                if on_clip is not None:
                    on_clip(len(rendered) - 1, rendered[-1])
        return rendered

    callback_lock = threading.Lock()

    def _run_parallel(pair):
        idx, item_clip = pair
        item = _render_one(idx, item_clip)
        if item and on_clip is not None:
            with callback_lock:
                on_clip(idx, item)
        return item

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for item in pool.map(_run_parallel, enumerate(clips)):
            if item:
                rendered.append(item)
    return rendered


def _run_stage_9_captions(clips: List[Dict], progress: ProgressCallback) -> List[Dict]:
    """Stage 9: pass through captions (generation wiring is Day 2)."""
    _emit(progress, "captions", f"Preparing captions for {len(clips)} clip(s)...")
    for clip in clips:
        clip["caption"] = clip.get("suggested_caption") or clip.get("caption") or ""
    return clips


def run_new_pipeline(
    source: str,
    creator_id: Optional[str] = None,
    audio_path: Optional[str] = None,
    video_duration_s: float = 0.0,
    progress: ProgressCallback = None,
    llm_callable: Optional[Callable[[str], str]] = None,
    stages: Optional[List[int]] = None,
    task_id: Optional[str] = None,
    precomputed_transcript: Optional[Dict] = None,
    on_clip=None,
    source_window=None,
    caption_language=None,
    creative_options=None,
) -> Dict:
    """Run the 9-stage pipeline. Returns a result dict.

    Args:
        source: Video URL or local file path.
        creator_id: Optional creator ID for ICL history lookup.
        audio_path: Optional pre-extracted audio path (skips extraction).
        video_duration_s: Source video duration, for bounds checking.
        progress: Optional (stage_name, message) callback.
        llm_callable: Optional LLM provider. None = energy fallback.
        stages: Optional list of stage numbers to run (default: all).
        task_id: Optional task ID; auto-generated if absent.

    Returns:
        {
          "clips": [...],            # final rendered clips
          "hooks": [...],            # hook candidates
          "transcript": {...},       # stitched transcript from segments
          "video_meta": {...},       # stage 1 output
          "stages_run": [1, 2, ...]  # which stages actually ran
        }
    """
    if stages is None:
        stages = [1, 2, 3, 4, 5, 6, 7, 8, 9]
    run_set = set(stages)
    task_id = task_id or f"orch_{uuid.uuid4().hex[:8]}"

    _emit(progress, "start", f"Running pipeline stages {stages} for {source[:60]}")

    result: Dict = {"clips": [], "stages_run": [], "task_id": task_id}

    # ── RAG init (lazy, once per process lifetime) ────────────────────
    # ChromaDB + sentence-transformers loaded here on first pipeline call.
    # RagStoreError is non-fatal — pipeline continues without RAG if it fails.
    try:
        rag_store.init_rag_store()
    except Exception as e:
        import logging
        logging.getLogger("orchestrator").warning(f"RAG init failed: {e}")

    # Stage 1: URL analyze (always runs — cheap, sets source_type)
    video_meta: Dict = {}
    if 1 in run_set:
        video_meta = _run_stage_1_url_analyze(source, progress)
        result["video_meta"] = video_meta
        result["stages_run"].append(1)
    else:
        video_meta = {
            "source": source,
            "source_type": _detect_source_type(source),
            "video_id": None,
            "duration_s": video_duration_s,
        }

    # Stage 2: Energy peaks
    peaks = None
    if 2 in run_set:
        if not audio_path:
            log.warning("Stage 2 needs audio_path; skipping")
        else:
            if source_window:
                import subprocess
                import tempfile
                from ..utils.config import FFMPEG_PATH
                start, end = source_window
                with tempfile.TemporaryDirectory(dir=TEMP_DIR) as directory:
                    excerpt = str(Path(directory) / "selection.wav")
                    subprocess.run([
                        FFMPEG_PATH, "-nostdin", "-v", "error", "-ss", str(start),
                        "-i", audio_path, "-t", str(end - start), "-vn",
                        "-ac", "1", "-ar", "16000", excerpt,
                    ], check=True, timeout=300)
                    peaks = _run_stage_2_energy(excerpt, progress)
                # The original video remains the render source. Keep absolute bounds.
                video_duration_s = video_meta["duration_s"] = float(end)
            else:
                peaks = _run_stage_2_energy(audio_path, progress)
            result["stages_run"].append(2)
            if video_duration_s == 0 and peaks.get("duration"):
                video_duration_s = peaks["duration"]
                video_meta["duration_s"] = video_duration_s

    # Stage 3: Hook detection
    # Accepts peaks from stage 2 (preferred) OR a precomputed transcript
    # (the YouTube-captions cost-saver path). When transcript is available,
    # the hook detector will run a transcript-only scoring pass.
    hook_candidates: List[Dict] = []
    effective_transcript = precomputed_transcript
    editing_take = bool((creative_options or {}).get("brief"))
    if 3 in run_set and editing_take:
        start, end = source_window or (0, video_duration_s or video_meta.get("duration_s"))
        if not end or end <= start:
            raise ValueError("Missing duration for Edit upload")
        hook_candidates = [{"start": start, "end": end, "duration": end - start,
                            "creative_options": creative_options, "enable_editing": True}]
        result["hooks"] = hook_candidates
        result["stages_run"].append(3)
    elif 3 in run_set:
        if peaks is None and not effective_transcript:
            log.warning("Stage 3 needs peaks or precomputed_transcript; skipping")
        else:
            # If we have peaks from stage 2 but no transcript yet, that's
            # the local-file path. The stage-5 transcription will supply
            # the transcript for stage-6's taste select.
            hook_result = _run_stage_3_hooks(
                peaks or {"peaks": [], "duration": 0.0},
                transcript=effective_transcript,
                progress=progress,
            )
            hook_candidates = hook_result["candidates"]
            # Local uploads have no captions before stage 5, so the first pass
            # is energy-only. If a quiet source yields no candidates at the
            # normal threshold, retry once at a lower sensitivity with a small
            # cap; the stage-6 LLM still rejects weak moments.
            if not hook_candidates and effective_transcript is None:
                _emit(progress, "hooks", "No hooks at default sensitivity; retrying at 0.10...")
                hook_result = _run_stage_3_hooks(
                    peaks or {"peaks": [], "duration": 0.0},
                    transcript=None,
                    progress=progress,
                    min_hook_score=0.10,
                    top_n=6,
                )
                hook_candidates = hook_result["candidates"]
            if source_window:
                from .source_window import local_candidates
                hook_candidates = local_candidates(hook_candidates, source_window, relative=True)
                for peak in peaks["peaks"]:
                    peak["timestamp"] += source_window[0]
            result["hooks"] = hook_candidates
            result["stages_run"].append(3)

    # Stage 4: Surgical download
    segments: List[Dict] = []
    if 4 in run_set:
        if not hook_candidates:
            log.warning("Stage 4 needs hook candidates; skipping")
        else:
            segments = _run_stage_4_surgical(
                source, hook_candidates,
                video_meta.get("source_type", "youtube"),
                task_id, progress,
            )
            result["segments"] = segments
            result["stages_run"].append(4)

    # Stage 5: Per-segment transcription (or use precomputed YouTube captions)
    if 5 in run_set and segments:
        segments = _run_stage_5_transcribe_segments(
            segments, task_id, progress,
            precomputed_transcript=precomputed_transcript,
        )
        result["stages_run"].append(5)
        # YouTube subtitles already use source-video timestamps. Stitching
        # them as if they were local segment transcripts duplicates and shifts
        # every cue by each downloaded segment's offset.
        result["transcript"] = (
            precomputed_transcript
            if precomputed_transcript and precomputed_transcript.get("segments")
            else _stitch_transcripts(segments)
        )
        _publish(
            task_id,
            "transcribed",
            source="precomputed" if precomputed_transcript else "whisper",
            segments=len((result.get("transcript") or {}).get("segments") or []),
            words=sum(
                len(segment.get("words") or [])
                for segment in (result.get("transcript") or {}).get("segments") or []
            ),
        )

    # Stage 6: Taste/Niche select (LLM or fallback)
    final_clips: List[Dict] = []
    if 6 in run_set and hook_candidates:
        final_clips = hook_candidates if editing_take else _run_stage_6_taste_select(
            hook_candidates, result.get("transcript"),
            creator_id, video_meta, progress, llm_callable=llm_callable,
            audio_features=peaks,  # NEW 2026-06-15: pass stage 2 peaks
        )
        if source_window and not editing_take:
            from .source_window import local_candidates
            final_clips = local_candidates(final_clips, source_window)
            for clip in final_clips:
                clip["creative_options"] = {**(clip.get("creative_options") or {}), "source_window": source_window}
        # Enrich each taste pick with the audio_path from the matching
        # surgical segment. The taste selector doesn't know about the
        # local audio files; stage 8's renderer needs them.
        # Enrich each taste pick with audio_path, video_path, transcript from segments
        is_local_source = (video_meta.get("source_type") == "local") or Path(source).exists()
        for clip in final_clips:
            clip_start = float(clip.get("start", -1))
            clip_end = float(clip.get("end", clip_start))
            # Selection may move clip boundaries slightly from the original
            # hook. Match the downloaded segment by interval overlap instead
            # of requiring an almost exact start-time match.
            matching = max(
                (
                    s for s in segments
                    if min(clip_end, float(s.get("source_end", -1)))
                    > max(clip_start, float(s.get("source_start", -1)))
                ),
                key=lambda s: min(clip_end, float(s.get("source_end", clip_end)))
                - max(clip_start, float(s.get("source_start", clip_start))),
                default=None,
            )
            if matching:
                if not clip.get("audio_path") and matching.get("audio_path"):
                    clip["audio_path"] = matching["audio_path"]
                # The stitched transcript is on the source video's timeline;
                # per-segment transcripts are local and must not be compared
                # directly with the clip's source timestamps.
                clip["source_start"] = matching.get("source_start", clip_start)
                clip["source_end"] = matching.get("source_end", float(clip.get("end", clip_start + 15)))
                clip["video_source_start"] = matching.get("video_source_start")
                clip["video_source_end"] = matching.get("video_source_end")
                if matching.get("video_path"):
                    clip["video_path"] = matching["video_path"]
            
            # If local file, source is the original high-res video!
            if is_local_source:
                clip["video_path"] = source
                clip["video_source_start"] = 0.0
                clip["video_source_end"] = float(video_meta.get("duration_s", 0) or 999999)

            if result.get("transcript"):
                clip["transcript"] = result["transcript"]
        result["stages_run"].append(6)
        _publish(
            task_id,
            "clip_selected",
            clips=[
                {
                    "clip_id": clip.get("clip_id"),
                    "start": clip.get("start"),
                    "end": clip.get("end"),
                }
                for clip in final_clips
            ],
            count=len(final_clips),
        )

    # Stage 7: Face detection
    if 7 in run_set and final_clips:
        # Run face detection on candidate clips
        detect_target = source if is_local_source else None
        if not detect_target and final_clips:
            detect_target = final_clips[0].get("specvid_path") or final_clips[0].get("audio_path")
        if detect_target:
            final_clips = _run_stage_7_face_data(detect_target, final_clips, progress)
        result["stages_run"].append(7)
        _publish(
            task_id,
            "layout_ready",
            clips=len(final_clips),
            faces=sum(1 for clip in final_clips if clip.get("face_detected")),
            source="face_detection",
        )

    # Stage 8: Render — uses the LOCAL segment files downloaded in stage 4
    # (their audio_path), not the source URL. FFmpeg can't open a YouTube
    # URL as a video source; it needs a real local file. The segments
    # carry the audio. When the renderer is enhanced to produce
    # video+audio (e.g. with a still image), this becomes the audio
    # input; for now it just verifies the audio path is reachable.
    rendered_clips: List[Dict] = []
    if 8 in run_set and final_clips:
        final_clips = _prepare_render_languages(final_clips, caption_language, source, task_id)
        rendered_clips = _run_stage_8_render(
            final_clips, source, video_meta.get("video_id") or "local",
            task_id, progress, **({"on_clip": on_clip} if on_clip else {}),
        )
        result["stages_run"].append(8)
        _publish(
            task_id,
            "render_done",
            rendered=len(rendered_clips),
            clips=[
                {"clip_id": clip.get("clip_id"), "file_path": clip.get("file_path")}
                for clip in rendered_clips
            ],
            reused=False,
        )

    # Stage 9: Captions — applies to whatever we have (rendered if available,
    # else the unrendered final_clips with at least caption metadata attached).
    if 9 in run_set:
        clips_to_caption = rendered_clips or final_clips
        if clips_to_caption:
            clips_to_caption = _run_stage_9_captions(clips_to_caption, progress)
            if rendered_clips:
                rendered_clips = clips_to_caption
            else:
                # No rendered clips — caption the raw final_clips so user
                # still gets the caption metadata even if render failed.
                final_clips = clips_to_caption
            result["stages_run"].append(9)
            _publish(
                task_id,
                "captions_ready",
                clips=len(clips_to_caption),
                captions=sum(1 for clip in clips_to_caption if clip.get("caption")),
                source="caption_pass",
            )

    from ..utils.residential_downloader import pipeline_role
    result["clips"] = rendered_clips if pipeline_role() in {"free", "premium"} else rendered_clips or final_clips
    _emit(progress, "done", f"Pipeline complete: {len(result['clips'])} clip(s)")
    return result


def _stitch_transcripts(segments: List[Dict]) -> Dict:
    """Combine per-segment transcripts into one timeline."""
    all_segments = []
    for seg in segments:
        tr = seg.get("transcript", {})
        offset = seg.get("source_start", 0)
        for s in tr.get("segments", []):
            words = []
            for word in s.get("words", []):
                words.append({
                    **word,
                    "start": round(float(word.get("start", 0)) + offset, 3),
                    "end": round(float(word.get("end", word.get("start", 0))) + offset, 3),
                })
            all_segments.append({
                "start": round(float(s["start"]) + offset, 3),
                "end": round(float(s["end"]) + offset, 3),
                "text": s.get("text", ""),
                **({"speaker": s["speaker"]} if s.get("speaker") else {}),
                "words": words,
            })
    all_segments.sort(key=lambda item: item["start"])
    language = next(
        (seg.get("transcript", {}).get("language") for seg in segments
         if seg.get("transcript", {}).get("language")),
        "en",
    )
    return {
        "segments": all_segments,
        "language": language,
        "source": "surgical",
    }


def _prepare_render_languages(final_clips, caption_language, source, task_id):
    from ..captioning.output_language import CaptionLanguageError, contains_urdu_script, localize_clip, needs_localization
    ready = []
    for index, clip in enumerate(final_clips, 1):
        effective_lang = caption_language or ("en" if contains_urdu_script(clip) else None)
        if effective_lang:
            style = dict(clip.get("style") or {})
            style["overrides"] = {**(style.get("overrides") or {}), "language": effective_lang}
            clip["style"] = style
            if needs_localization(clip, effective_lang):
                try:
                    localize_clip(clip, effective_lang, source, task_id, index)
                except CaptionLanguageError:
                    log.warning("Skipping untranslated clip task=%s clip=%s", task_id, index)
                    continue
        ready.append(clip)
    if not ready:
        raise CaptionLanguageError()
    return ready
