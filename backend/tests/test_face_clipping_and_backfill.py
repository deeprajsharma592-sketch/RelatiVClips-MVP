"""Regression tests for 9-face group-shot framing, critic escalation, and render-time backfill."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import numpy as np
import pytest

from backend.pipeline.critic import deterministic_qa, run_critic_loop
from backend.pipeline.render_integrity import RenderIntegrity
from framing.config import load_config
from framing.layout_engine import build_edit_segments, edit_json_segments
from framing.s9_render import render_fit_blur_frame
from framing.s10_qa import (
    compute_forehead_clipped_pct,
    compute_m1_face_margin,
    generate_qa_report,
)

OK_RENDER = RenderIntegrity(True)


def _group_track(tid: int, x: float, y: float, w: float = 110.0, h: float = 130.0, duration_s: float = 4.0):
    fps = 8.0
    n = int(duration_s * fps) + 1
    samples = [
        {
            "t": round(i / fps, 4),
            "box": [x, y, w, h],
            "score": 0.92,
            "bridge": False,
            "mouth": 0.02,
            "mar": 0.02,
        }
        for i in range(n)
    ]
    return {
        "track_id": tid,
        "identity_id": tid,
        "panel_label": f"P{tid}",
        "shot_id": 0,
        "start_s": 0.0,
        "end_s": duration_s,
        "samples": samples,
    }


def _nine_face_group_tracks(duration_s: float = 4.0):
    """Realistic 1920x1080 9-person group shot: back row near top border (y=12) + front row."""
    back_row = [_group_track(i + 1, 120 + i * 380, 12.0, 120.0, 140.0, duration_s) for i in range(5)]
    front_row = [_group_track(i + 6, 260 + i * 420, 440.0, 135.0, 155.0, duration_s) for i in range(4)]
    return back_row + front_row


def _plan_frames_from_planned(planned, tracks, fps=30.0, duration_s=4.0, src_w=1920, src_h=1080):
    total_frames = int(round(duration_s * fps))
    frames = []
    for f_idx in range(total_frames):
        t = f_idx / fps
        item = planned[0]
        for candidate in planned:
            if candidate["segment"].t0 <= t + 1e-6:
                item = candidate
        seg = item["segment"]
        local_idx = max(0, int(round((t - seg.t0) * fps)))
        if seg.type == "blur_fit":
            fit_faces = []
            for trk in tracks:
                fit_faces.append(list(trk["samples"][0]["box"]))
            frames.append({
                "frame_idx": f_idx,
                "t": round(t, 6),
                "state": "FIT_BLUR",
                "layout_type": "blur_fit",
                "fit_reason": seg.reason,
                "content_box": item.get("content_box"),
                "faces": fit_faces,
                "face_present": bool(fit_faces),
                "face_valid": True,
                "contains_face": True,
                "contains_face_margin": True,
                "is_unsafe": False,
            })
        elif seg.type in {"stack_2", "stack_n"}:
            panels_out = []
            contains = True
            margin_ok = True
            for idx, p in enumerate(item["panels"]):
                pf = p["frames"][min(local_idx, len(p["frames"]) - 1)]
                c = pf["crop"]
                panels_out.append({
                    "panel": f"cell_{idx}",
                    "crop": {"x1": c[0], "y1": c[1], "w": c[2], "h": c[3]},
                    "face_box": pf["face_box"],
                })
                contains = contains and bool(pf.get("contains_face", True))
                margin_ok = margin_ok and bool(pf.get("contains_margin", True))
            frames.append({
                "frame_idx": f_idx,
                "t": round(t, 6),
                "state": "STACK",
                "layout_type": seg.type,
                "panels": panels_out,
                "faces": [p["face_box"] for p in panels_out if p["face_box"]],
                "face_present": True,
                "face_valid": True,
                "contains_face": contains,
                "contains_face_margin": margin_ok,
                "is_unsafe": False,
            })
        else:
            p = item["panels"][0]
            pf = p["frames"][min(local_idx, len(p["frames"]) - 1)]
            c = pf["crop"]
            frames.append({
                "frame_idx": f_idx,
                "t": round(t, 6),
                "state": "SINGLE",
                "layout_type": "single_face",
                "crop": [c[0], c[1], c[0] + c[2], c[1] + c[3]],
                "faces": [pf["face_box"]] if pf.get("face_box") else [],
                "face_present": bool(pf.get("face_present", True)),
                "face_valid": bool(pf.get("face_fully_visible", True)),
                "contains_face": bool(pf.get("contains_face", True)),
                "contains_face_margin": bool(pf.get("contains_margin", True)),
                "is_unsafe": False,
            })
    return frames


def test_nine_face_group_shot_degrades_to_group_fit_with_zero_clipping(tmp_path):
    tracks = _nine_face_group_tracks(duration_s=4.0)
    shots = [{"shot_id": 0, "start_s": 0.0, "end_s": 4.0}]
    cfg = load_config()
    plan = build_edit_segments(
        tracks, shots, 1920, 1080, 30.0, cfg,
        content_hints={"by_shot": {0: {"mode": "auto", "analyze_hosts": True}}},
    )
    segs = edit_json_segments(plan["planned"])
    assert segs[0]["type"] == "blur_fit"
    assert plan["planned"][0]["segment"].reason == "group_fit"
    assert plan["planned"][0].get("content_box") is None

    plan_frames = _plan_frames_from_planned(plan["planned"], tracks, fps=30.0, duration_s=4.0)
    qa = generate_qa_report(
        plan_frames=plan_frames,
        layout_segments=plan["legacy"],
        zoom_events=[],
        tracks=tracks,
        duration_s=4.0,
        fps=30.0,
        total_source_frames=len(plan_frames),
        frames_rendered=len(plan_frames),
        render_time_s=0.5,
        workdir=tmp_path,
        config=cfg,
    )
    qa["layout_decision"] = {"mode": "fit", "requested_mode": "auto", "reason": "group_fit"}

    assert qa["status"] == "pass"
    assert qa["face_clipped_pct"] == 0.0
    assert qa["forehead_clipped_pct"] == 0.0
    assert qa["max_simultaneous_faces"] == 9
    assert qa["group_frame_pct"] == 100.0
    assert qa["metrics"]["M10_unnecessary_fallback_pct"] == 0.0
    assert deterministic_qa({"framing_qa": qa}) is None

    # Verify rendered 1080x1920 output frame keeps the full 16:9 canvas intact
    src_img = np.zeros((1080, 1920, 3), dtype=np.uint8)
    src_img[12:152, 120:240] = (0, 255, 0)  # back-row forehead/face marker
    out_img = render_fit_blur_frame(src_img, target_w=1080, target_h=1920)
    assert out_img.shape == (1920, 1080, 3)
    # Green marker must remain visible inside the fitted foreground region
    assert int(np.count_nonzero(out_img[:, :, 1] > 200)) > 200


def test_explicit_layout_modes_enforced_in_planner():
    tracks = _nine_face_group_tracks(duration_s=3.0)
    shots = [{"shot_id": 0, "start_s": 0.0, "end_s": 3.0}]
    cfg = load_config()

    fit_plan = build_edit_segments(
        tracks, shots, 1920, 1080, 30.0, cfg,
        content_hints={"by_shot": {0: {"mode": "fit", "analyze_hosts": True}}},
    )
    assert fit_plan["legacy"][0]["layout_type"] == "blur_fit"
    assert fit_plan["legacy"][0]["reason"] == "explicit_fit"

    portrait_plan = build_edit_segments(
        tracks, shots, 1920, 1080, 30.0, cfg,
        content_hints={"by_shot": {0: {"mode": "portrait", "analyze_hosts": True}}},
    )
    assert portrait_plan["legacy"][0]["layout_type"] == "single_face"
    assert len(portrait_plan["planned"][0]["panels"]) == 1

    conv_plan = build_edit_segments(
        tracks, shots, 1920, 1080, 30.0, cfg,
        content_hints={"by_shot": {0: {"mode": "conversation", "analyze_hosts": True}}},
    )
    assert conv_plan["legacy"][0]["layout_type"] in {"stack_2", "blur_fit"}


def test_s10_qa_distinguishes_zero_margin_clipping_from_five_pct_margin_miss():
    # Frames where face is fully inside crop (contains_face=True) but lacks 5% margin
    plan_frames = [
        {
            "state": "SINGLE",
            "layout_type": "single_face",
            "crop": [0.0, 0.0, 607.0, 1080.0],
            "faces": [[100.0, 10.0, 120.0, 140.0]],
            "face_present": True,
            "face_valid": True,
            "contains_face": True,
            "contains_face_margin": False,
        }
        for _ in range(10)
    ]
    assert compute_m1_face_margin(plan_frames, 0.0) == 100.0
    assert compute_m1_face_margin(plan_frames, 0.05) == 0.0
    assert compute_forehead_clipped_pct(plan_frames) == 0.0

    # Actual forehead clipping (fy1=10 < cy1=50)
    clipped_frames = [
        {
            "state": "SINGLE",
            "layout_type": "single_face",
            "crop": [0.0, 50.0, 607.0, 1080.0],
            "faces": [[100.0, 10.0, 120.0, 140.0]],
            "face_present": True,
            "face_valid": True,
            "contains_face": False,
            "contains_face_margin": False,
        }
        for _ in range(10)
    ]
    assert compute_m1_face_margin(clipped_frames, 0.0) == 0.0
    assert compute_forehead_clipped_pct(clipped_frames) == 100.0


def test_critic_routes_nine_face_clipping_directly_to_fit_and_approves():
    seen_calls = []

    def render(**kwargs):
        clip = kwargs["clip"]
        mode = clip.get("layout_mode")
        drop = clip.get("drop_secondary_track")
        seen_calls.append((mode, drop))
        if mode == "fit":
            return {
                "file_path": "clip2_fit.mp4",
                "framing_qa": {
                    "status": "pass",
                    "fallback_pct": 100.0,
                    "faces_detected": 9,
                    "max_simultaneous_faces": 9,
                    "group_frame_pct": 100.0,
                    "has_detected_faces": True,
                    "face_clipped_pct": 0.0,
                    "forehead_clipped_pct": 0.0,
                    "M10_unnecessary_fallback_pct": 0.0,
                    "layout_decision": {"mode": "fit", "requested_mode": "fit", "reason": "explicit_fit"},
                },
            }
        # Reproduces the exact production 9-face failure (21.62% clipping)
        return {
            "file_path": "clip2_initial.mp4",
            "framing_qa": {
                "status": "review",
                "fallback_pct": 0.0,
                "faces_detected": 9,
                "max_simultaneous_faces": 9,
                "group_frame_pct": 100.0,
                "has_detected_faces": True,
                "face_clipped_pct": 21.62,
                "layout_decision": {"mode": "conversation", "reason": "group"},
            },
        }

    result = run_critic_loop(
        "src.mp4",
        {"start": 0, "end": 35},
        2,
        "vid9",
        "task9",
        render_fn=render,
        integrity_fn=lambda _p: OK_RENDER,
        enabled=False,
        max_loops=2,
    )
    assert result is not None
    assert result["file_path"] == "clip2_fit.mp4"
    # Attempt 1 was default (None); Attempt 2 escalated directly to fit without dropping P2
    assert seen_calls == [(None, None), ("fit", False)]


def test_critic_escalates_distinct_layouts_for_two_face_and_single_face_clipping():
    # Two-face clip: conversation -> fit
    seen_2 = []

    def render_two(**kwargs):
        mode = kwargs["clip"].get("layout_mode")
        seen_2.append((mode, kwargs["clip"].get("drop_secondary_track")))
        if mode == "fit":
            return {
                "file_path": "two_fit.mp4",
                "framing_qa": {
                    "status": "pass",
                    "fallback_pct": 100.0,
                    "faces_detected": 2,
                    "max_simultaneous_faces": 2,
                    "face_clipped_pct": 0.0,
                    "layout_decision": {"mode": "fit", "requested_mode": "fit", "reason": "explicit_fit"},
                },
            }
        return {
            "file_path": f"two_{len(seen_2)}.mp4",
            "framing_qa": {
                "status": "review",
                "faces_detected": 2,
                "max_simultaneous_faces": 2,
                "face_clipped_pct": 18.5,
                "layout_decision": {"mode": mode or "portrait", "reason": "two_faces"},
            },
        }

    res2 = run_critic_loop(
        "src.mp4", {"start": 0, "end": 30}, 1, "v", "t",
        render_fn=render_two, integrity_fn=lambda _p: OK_RENDER, enabled=False, max_loops=2,
    )
    assert res2 is not None and res2["file_path"] == "two_fit.mp4"
    assert [m for m, _ in seen_2] == [None, "conversation", "fit"]
    assert all(drop is not True for _, drop in seen_2)

    # Single-face clip: portrait -> fit (clears drop_secondary_track on fit)
    seen_1 = []

    def render_one(**kwargs):
        mode = kwargs["clip"].get("layout_mode")
        seen_1.append((mode, kwargs["clip"].get("drop_secondary_track")))
        if mode == "fit":
            return {
                "file_path": "one_fit.mp4",
                "framing_qa": {
                    "status": "pass",
                    "fallback_pct": 100.0,
                    "faces_detected": 1,
                    "face_clipped_pct": 0.0,
                    "layout_decision": {"mode": "fit", "requested_mode": "fit", "reason": "explicit_fit"},
                },
            }
        return {
            "file_path": f"one_{len(seen_1)}.mp4",
            "framing_qa": {
                "status": "review",
                "faces_detected": 1,
                "face_clipped_pct": 14.0,
                "layout_decision": {"mode": mode or "auto", "reason": "one_face"},
            },
        }

    res1 = run_critic_loop(
        "src.mp4", {"start": 0, "end": 30}, 1, "v", "t",
        render_fn=render_one, integrity_fn=lambda _p: OK_RENDER, enabled=False, max_loops=2,
    )
    assert res1 is not None and res1["file_path"] == "one_fit.mp4"
    assert seen_1 == [(None, None), ("portrait", True), ("fit", False)]


def test_context_mode_with_zero_unnecessary_fallback_passes_without_retry():
    qa = {
        "status": "review",
        "fallback_pct": 54.23,
        "faces_detected": 16,
        "max_simultaneous_faces": 5,
        "group_frame_pct": 60.0,
        "has_detected_faces": True,
        "face_inside_crop_pct": 100.0,
        "face_clipped_pct": 0.0,
        "forehead_clipped_pct": 0.0,
        "M10_unnecessary_fallback_pct": 0.0,
        "layout_decision": {
            "mode": "context",
            "requested_mode": "auto",
            "reason": "group, no_face, one_face, overlapping_pair, screen_and_hosts",
        },
    }
    assert deterministic_qa({"framing_qa": qa}) is None


def test_critic_never_publishes_unresolved_face_clipping_above_five_percent():
    renders = []

    def always_clipped(**kwargs):
        renders.append(kwargs["clip"].get("layout_mode"))
        return {
            "file_path": f"clipped_{len(renders)}.mp4",
            "framing_qa": {
                "status": "review",
                "faces_detected": 9,
                "max_simultaneous_faces": 9,
                "face_clipped_pct": 24.59,
                "layout_decision": {"mode": kwargs["clip"].get("layout_mode") or "conversation", "reason": "group"},
            },
        }

    result = run_critic_loop(
        "src.mp4", {"start": 0, "end": 30}, 2, "v", "t",
        render_fn=always_clipped, integrity_fn=lambda _p: OK_RENDER, enabled=False, max_loops=2,
    )
    # Must drop instead of silently publishing 24.59% clipping
    assert result is None
    assert renders == [None, "fit"]


def _setup_moment_pipeline_mocks(monkeypatch, tmp_path, moments_spec, critic_fn):
    from backend.pipeline.moment_detector import Moment
    from backend.routers import youtube_router
    import backend.pipeline.cache as cache_mod
    import backend.pipeline.critic as critic_mod
    import backend.segmentation as seg_mod
    import backend.signals as signals_mod
    import backend.taste.selector as selector_mod
    import backend.taste.staged_selection as staged_mod

    fake_video = tmp_path / "segment.mp4"
    fake_video.write_bytes(b"mp4data")

    picks_json = [
        {
            "moment_index": idx + 1,
            "start": s,
            "end": e,
            "score": score,
            "chosen": True,
            "title": f"Story {idx + 1}",
            "hook": f"Hook for story {idx + 1}",
            "payoff": f"Payoff for story {idx + 1}",
        }
        for idx, (s, e, score) in enumerate(moments_spec)
    ]

    import json
    monkeypatch.setattr(signals_mod, "fetch_youtube_replay_signal", lambda _url: None)
    monkeypatch.setattr(selector_mod, "scout_transcript", lambda segs, **kw: [])
    monkeypatch.setattr(staged_mod, "scout_generate", lambda _prompt: '{"clips": []}')
    monkeypatch.setattr(
        staged_mod,
        "director_generate",
        lambda _prompt, provider_override=None: (json.dumps({"status": "ok", "picks": picks_json}), "mock_haiku"),
    )
    monkeypatch.setattr(seg_mod, "refine_clip_candidate", lambda p, _nu: (p, None))
    monkeypatch.setattr(seg_mod, "run_clip_check_pass", lambda cand, _nu, llm_callable=None: (True, cand))
    monkeypatch.setattr(cache_mod, "get_cached_segment", lambda *_a, **_kw: fake_video)
    monkeypatch.setattr(critic_mod, "run_critic_loop", critic_fn)

    moments = [
        Moment(
            index=idx + 1,
            start=s,
            end=e,
            signal_type="density",
            score=score / 100.0,
            snippet=f"Story {idx + 1} has enough clear words to form a full clip narrative.",
        )
        for idx, (s, e, score) in enumerate(moments_spec)
    ]
    info = {
        "duration_s": 300.0,
        "source": "captions",
        "transcript": {
            "video_id": "vid_backfill",
            "title": "Group Podcast Episode",
            "language": "en",
            "segments": [
                {"start": s, "end": e, "text": f"Story {idx + 1} has enough clear words to form a full clip narrative."}
                for idx, (s, e, _score) in enumerate(moments_spec)
            ],
        },
    }
    return youtube_router, moments, info, fake_video


def test_render_time_backfill_delivers_two_of_two_when_clip2_dropped(monkeypatch, tmp_path):
    """2 requested -> Clip 2 dropped for >5% face clipping -> backfilled with reserve -> 2 delivered."""
    moments_spec = [
        (10.0, 42.0, 88),   # Primary 1 (ok)
        (60.0, 94.0, 84),   # Primary 2 (9-face fails QA)
        (120.0, 154.0, 79), # Reserve 1 (backfills slot 1)
        (180.0, 214.0, 72), # Reserve 2 (unused)
    ]
    attempted_starts = []

    def fake_critic(**kw):
        start = kw["clip"]["start"]
        attempted_starts.append(start)
        if abs(start - 60.0) < 1.0:
            # Simulates unresolved >5% face clipping dropped by critic
            return None
        return {
            "file_path": str(tmp_path / f"clip_{int(start)}.mp4"),
            "clip_id": f"c_{int(start)}",
            "duration_s": kw["clip"]["end"] - start,
            "start": start,
            "end": kw["clip"]["end"],
            "framing_qa": {"status": "pass", "face_clipped_pct": 0.0},
        }

    youtube_router, moments, info, _ = _setup_moment_pipeline_mocks(monkeypatch, tmp_path, moments_spec, fake_critic)
    streamed_ranks = []

    result = youtube_router._run_moment_pipeline(
        url="https://youtu.be/abcdefghijk",
        task_id="task-backfill-2of2",
        moments=moments,
        top_for_surgery=moments,
        prompt="unused",
        video_meta={"title": "Group Podcast Episode", "duration_s": 300.0},
        video_duration_s=300.0,
        callback=lambda *a, **kw: None,
        info=info,
        target_clip_count=2,
        enable_editing=False,
        on_clip=lambda rank, clip: streamed_ranks.append((rank, clip["start"])),
    )

    assert len(result["clips"]) == 2
    assert result["backfill_count"] == 1
    assert [c["start"] for c in result["clips"]] == [10.0, 120.0]
    # Progressive callback must receive valid slots within 0..requested-1
    assert sorted(r for r, _ in streamed_ranks) == [0, 1]
    assert 60.0 in attempted_starts and 120.0 in attempted_starts
    # Reserve 2 was not unnecessarily rendered
    assert 180.0 not in attempted_starts


def test_render_time_backfill_delivers_three_of_three_when_clip2_and_clip3_dropped(monkeypatch, tmp_path):
    """3 requested -> Clip 2 and Clip 3 dropped -> both backfilled -> 3 delivered."""
    moments_spec = [
        (10.0, 42.0, 90),   # Primary 1 (ok)
        (60.0, 92.0, 86),   # Primary 2 (dropped)
        (110.0, 142.0, 83), # Primary 3 (dropped)
        (160.0, 192.0, 78), # Reserve 1 (ok)
        (210.0, 242.0, 74), # Reserve 2 (ok)
    ]

    def fake_critic(**kw):
        start = kw["clip"]["start"]
        if start in (60.0, 110.0):
            return None
        return {
            "file_path": str(tmp_path / f"clip_{int(start)}.mp4"),
            "clip_id": f"c_{int(start)}",
            "duration_s": kw["clip"]["end"] - start,
            "start": start,
            "end": kw["clip"]["end"],
            "framing_qa": {"status": "pass", "face_clipped_pct": 0.0},
        }

    youtube_router, moments, info, _ = _setup_moment_pipeline_mocks(monkeypatch, tmp_path, moments_spec, fake_critic)
    streamed_ranks = []

    result = youtube_router._run_moment_pipeline(
        url="https://youtu.be/abcdefghijk",
        task_id="task-backfill-3of3",
        moments=moments,
        top_for_surgery=moments,
        prompt="unused",
        video_meta={"title": "Group Podcast Episode", "duration_s": 300.0},
        video_duration_s=300.0,
        callback=lambda *a, **kw: None,
        info=info,
        target_clip_count=3,
        enable_editing=False,
        on_clip=lambda rank, _clip: streamed_ranks.append(rank),
    )

    assert len(result["clips"]) == 3
    assert result["backfill_count"] == 2
    assert sorted(streamed_ranks) == [0, 1, 2]
    assert set(c["start"] for c in result["clips"]) == {10.0, 160.0, 210.0}


@pytest.mark.asyncio
async def test_credit_settlement_after_backfill_vs_exhausted_reserves():
    from backend.services.credits import CreditReservation, settle_job

    class _FakeSession:
        def __init__(self, user):
            self.user = user
            self.ledger = []

        async def execute(self, stmt):
            sql = str(stmt)
            if "credit_transactions" in sql:
                return SimpleNamespace(scalar_one_or_none=lambda: None)
            return SimpleNamespace(scalar_one_or_none=lambda: self.user)

        def add(self, obj):
            self.ledger.append(obj)

        async def flush(self):
            pass

        async def commit(self):
            pass

    # Case 1: 2 requested, clip 2 backfilled -> 2 delivered -> 400 billed, 0 refunded
    user_ok = SimpleNamespace(id="u1", credit_balance=600)  # 1000 - 400 reserved
    res_ok = CreditReservation(
        user_id="u1", task_id="t-ok", reserved=400, requested_clips=2,
        is_remake=False, balance_after=600, enable_editing=False, base_clip_cost=200,
    )
    sess_ok = _FakeSession(user_ok)
    bal_ok = await settle_job(sess_ok, res_ok, output_clips=2, edited_clips=0, failed=False)
    assert bal_ok == 600
    assert sess_ok.ledger[0].details["charged"] == 400
    assert sess_ok.ledger[0].details["refunded"] == 0

    # Case 2: 2 requested, reserves exhausted -> 1 delivered -> 200 billed, 200 refunded
    user_partial = SimpleNamespace(id="u2", credit_balance=600)
    res_partial = CreditReservation(
        user_id="u2", task_id="t-partial", reserved=400, requested_clips=2,
        is_remake=False, balance_after=600, enable_editing=False, base_clip_cost=200,
    )
    sess_partial = _FakeSession(user_partial)
    bal_partial = await settle_job(sess_partial, res_partial, output_clips=1, edited_clips=0, failed=False)
    assert bal_partial == 800
    assert sess_partial.ledger[0].details["charged"] == 200
    assert sess_partial.ledger[0].details["refunded"] == 200


def test_autoflip_stationary_tripod_lock_eliminates_micro_jitter():
    from framing.crop_planner import ASPECT_SINGLE, plan_segment_crop_path, simplify_keyframes
    from framing.s10_qa import compute_crop_jitter_m6

    cfg = load_config()
    times = [i / 30.0 for i in range(90)]
    # Seated speaker fidgets +/- 12px horizontally (well inside 8% of ~607px crop width)
    boxes = [[860.0 + 12.0 * np.sin(i * 0.3), 300.0 + 5.0 * np.cos(i * 0.2), 180.0, 210.0] for i in range(90)]
    plan = plan_segment_crop_path(
        boxes, times, 1920, 1080, ASPECT_SINGLE, cfg,
        face_height_frac=0.30, min_height_frac=0.90, safe_margin_frac=0.05, fps=30.0,
    )
    assert plan["feasible"]
    kfs = simplify_keyframes(plan["frames"], 1920, 1080)
    # Tripod lock emits only start + end keyframes (zero mid-shot camera drift)
    assert len(kfs) == 2
    assert all(f["contains_face"] and f["contains_margin"] for f in plan["frames"])
    qa_frames = [
        {"state": "SINGLE", "crop": [f["crop"][0], f["crop"][1], f["crop"][0] + f["crop"][2], f["crop"][1] + f["crop"][3]]}
        for f in plan["frames"]
    ]
    assert compute_crop_jitter_m6(qa_frames, 30.0) == 0.0


def test_darkened_vignetted_fit_blur_and_ffmpeg_fast_path_gate(tmp_path):
    from framing.s9_render import _can_use_fit_blur_ffmpeg_fast_path

    # Bright studio window background (240 luminance) gets darkened in bars while foreground stays crisp
    src = np.full((1080, 1920, 3), 240, dtype=np.uint8)
    out = render_fit_blur_frame(src, 1080, 1920)
    assert out.shape == (1920, 1080, 3)
    top_bar_mean = float(out[:200, :, :].mean())
    fg_mean = float(out[760:1160, :, :].mean())
    assert fg_mean > 235.0
    assert 40.0 < top_bar_mean < 145.0  # visibly darkened backdrop, never pure black

    fake_mp4 = tmp_path / "norm.mp4"
    fake_mp4.write_bytes(b"0" * 1024)
    pure_fit = [{"state": "FIT_BLUR", "content_box": None} for _ in range(30)]
    mixed = [{"state": "SINGLE"}] + pure_fit[1:]
    cfg = load_config()
    assert _can_use_fit_blur_ffmpeg_fast_path(
        fake_mp4, pure_fit, cfg, debug_overlay=False, progress_cb=None, total_frames=30, target_w=1080, target_h=1920
    ) is True
    assert _can_use_fit_blur_ffmpeg_fast_path(
        fake_mp4, mixed, cfg, debug_overlay=False, progress_cb=None, total_frames=30, target_w=1080, target_h=1920
    ) is False
    assert _can_use_fit_blur_ffmpeg_fast_path(
        fake_mp4, pure_fit, cfg, debug_overlay=True, progress_cb=None, total_frames=30, target_w=1080, target_h=1920
    ) is False


def test_four_person_call_grid_does_not_duplicate_faces_in_scene_panel():
    """2x2 webcam call (4 corner-quadrant speakers, no reaction inset) -> clean stack_n group, no scene panel."""
    tracks = [
        _group_track(1, 360, 120, 130, 150, duration_s=3.0),   # top-left
        _group_track(2, 1380, 120, 130, 150, duration_s=3.0),  # top-right
        _group_track(3, 360, 680, 130, 150, duration_s=3.0),   # bottom-left
        _group_track(4, 1380, 680, 130, 150, duration_s=3.0),  # bottom-right
    ]
    shots = [{"shot_id": 0, "start_s": 0.0, "end_s": 3.0}]
    plan = build_edit_segments(
        tracks, shots, 1920, 1080, 30.0, load_config(),
        content_hints={"by_shot": {0: {"mode": "auto", "analyze_hosts": True}}},
    )
    seg = edit_json_segments(plan["planned"])[0]
    assert seg["type"] == "stack_n"
    assert len(seg["crops"]) == 4
    # Must NOT attach a duplicate full-frame scene panel on top of the 4-person grid
    assert "scene" not in seg
    assert plan["planned"][0]["segment"].reason == "group"


def test_caption_safe_subtitle_pins_seam_only_during_context_segments(tmp_path):
    from framing.run import _caption_safe_subtitle

    ass = tmp_path / "in.ass"
    ass.write_text(
        "[Script Info]\nPlayResX: 1080\nPlayResY: 1920\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Montserrat ExtraBold,64,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,2,60,60,340,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,{\\an5\\pos(540,1480)}IN CONTEXT SEGMENT\n"
        "Dialogue: 0,0:00:08.00,0:00:10.00,Default,,0,0,0,,{\\an5\\pos(540,1480)}IN PORTRAIT CLOSEUP\n",
        encoding="utf-8",
    )
    out = _caption_safe_subtitle(
        ass, tmp_path, "context", "top", seam_y=608, context_intervals=[(0.0, 5.0)]
    )
    text = Path(out).read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if ln.startswith("Dialogue:")]
    assert len(lines) == 2
    # Segment inside [0, 5] pinned cleanly to seam_y=608 without duplicate \pos tags
    assert r"\pos(540,608)" in lines[0]
    assert lines[0].count(r"\pos(") == 1
    # Portrait close-up at 8-10s keeps its original lower placement (1480), NOT 608 across eyes
    assert r"\pos(540,1480)" in lines[1]
    assert r"\pos(540,608)" not in lines[1]



