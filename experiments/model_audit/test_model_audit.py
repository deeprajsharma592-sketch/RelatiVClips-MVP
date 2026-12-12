"""Offline unit & isolation contract tests for experiments/model_audit."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from experiments.model_audit import AUDIT_MODELS, resolve_audit_models
from experiments.model_audit.ingest import SharedIngest
from experiments.model_audit.openrouter_client import AuditBudgetExceeded, OpenRouterAuditClient, extract_json_payload
from experiments.model_audit.render_and_deliver import render_and_deliver_model_clips
from experiments.model_audit.report import write_audit_reports
from experiments.model_audit.sandbox import AuditSandbox, capture_env_openrouter_key, load_infra_dotenv
from experiments.model_audit.selector_runner import run_model_selection


def test_audit_catalog_contains_exact_seven_competitors() -> None:
    slugs = [m.slug for m in AUDIT_MODELS]
    assert slugs == [
        "deepseek/deepseek-v4.1-flash-1017",
        "thinkingmachines/inkling-2-mini",
        "xiaomi/mimo-v2.6-pro",
        "z-ai/glm-5.4",
        "minimax/minimax-m4",
        "stepfun/step-5",
        "anthropic/claude-haiku-5.5",
    ]
    assert sum(1 for m in AUDIT_MODELS if m.is_baseline) == 1
    assert len(resolve_audit_models(["glm_5_4", "stepfun/step-5"])) == 2
    with pytest.raises(ValueError, match="Unsupported audit model"):
        resolve_audit_models(["openai/gpt-4o"])


def test_production_allowlist_and_fallback_chain_remain_untouched() -> None:
    from backend.llm import chain, openrouter_client

    assert openrouter_client.ALLOWED_MODELS == frozenset(
        {"anthropic/claude-haiku-5.5", "deepseek/deepseek-v4.1-flash-1017"}
    )
    assert [m for m in chain.tier_names() if "mimo" in m or "glm" in m or "step" in m] == [] if hasattr(chain, "tier_names") else True


def test_sandbox_isolates_paths_and_refuses_dotenv_openrouter_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_AUDIT_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("OPENROUTER_API_KEY=sk-stale-dotenv\nDATABASE_URL=sqlite:///ok.db\n", encoding="utf-8")

    load_infra_dotenv(env_file)
    key, src = capture_env_openrouter_key()
    assert key == "" and src == ""
    assert "DATABASE_URL" in env_file.read_text(encoding="utf-8")

    from backend.pipeline import renderer
    from backend.utils import config

    orig_out = renderer.OUTPUTS_DIR
    orig_temp = renderer.TEMP_DIR
    sb = AuditSandbox.create("testrun", base_dir=tmp_path)
    with sb.isolated_paths("glm_5_4") as (temp_dir, out_dir):
        assert renderer.OUTPUTS_DIR == out_dir
        assert renderer.TEMP_DIR == temp_dir
        assert config.OUTPUTS_DIR == out_dir
    assert renderer.OUTPUTS_DIR == orig_out
    assert renderer.TEMP_DIR == orig_temp


def test_openrouter_client_no_fallback_think_strip_and_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    client = OpenRouterAuditClient("sk-rotated-test", max_budget_usd=0.05, retries=1)
    monkeypatch.setattr(client, "_session", Mock())

    ok_resp = Mock()
    ok_resp.status_code = 200
    ok_resp.json.return_value = {
        "choices": [{"message": {"content": '<think>reasoning</think>\n```json\n{"clips": []}\n```'}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 1000, "completion_tokens": 200, "cost": 0.01},
    }
    client._session.post.return_value = ok_resp

    cleaned = client.generate("z-ai/glm-5.4", "Return JSON: {}", stage="scout")
    assert cleaned == '{"clips": []}'
    tel = client.telemetry_for("z-ai/glm-5.4")[0]
    assert tel.had_think_block is True and tel.had_code_fence is True
    assert tel.strict_json_ok is False and tel.extracted_json_ok is True
    assert client.spent_usd() == pytest.approx(0.01)

    fail_resp = Mock()
    fail_resp.status_code = 502
    fail_resp.text = "upstream error"
    fail_resp.headers = {}
    client._session.post.return_value = fail_resp
    with pytest.raises(RuntimeError, match="failed without fallback"):
        client.generate("stepfun/step-5", "Return JSON: {}", stage="director")

    client._spent_usd = 0.05
    with pytest.raises(AuditBudgetExceeded):
        client.generate("z-ai/glm-5.4", "Return JSON: {}", stage="director")


def test_extract_json_payload_handles_clean_vs_wrapped() -> None:
    s1, e1, t1, f1, out1 = extract_json_payload('{"picks": []}')
    assert (s1, e1, t1, f1, out1) == (True, True, False, False, '{"picks": []}')
    s2, e2, t2, f2, out2 = extract_json_payload("note before {\"ok\": 1} after")
    assert (s2, e2, t2, f2, out2) == (False, True, False, False, '{"ok": 1}')


@pytest.mark.asyncio
async def test_selector_injects_stage1_and_stage2_and_delivers_no_credits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.segmentation import build_narrative_units

    segs = [
        {
            "start": 0.0,
            "end": 18.0,
            "text": "Nobody at the company told us the main database server had completely crashed right at midnight during peak traffic.",
            "words": [
                {"word": w, "start": round(i * 0.8, 2), "end": round((i + 1) * 0.8, 2)}
                for i, w in enumerate(
                    "Nobody at the company told us the main database server had completely crashed right at midnight during peak traffic.".split()
                )
            ],
        },
        {
            "start": 18.0,
            "end": 38.0,
            "text": "We lost nearly half our paying customers before anyone even noticed the broken deploy script that caused the outage.",
            "words": [
                {"word": w, "start": round(18.0 + i * 0.9, 2), "end": round(18.0 + (i + 1) * 0.9, 2)}
                for i, w in enumerate(
                    "We lost nearly half our paying customers before anyone even noticed the broken deploy script that caused the outage.".split()
                )
            ],
        },
    ]
    transcript = {"segments": segs, "title": "Test Video", "language": "en"}
    units = build_narrative_units(transcript)
    ingest = SharedIngest(
        url="https://youtu.be/i0dfntgO7dc",
        video_id="i0dfntgO7dc",
        duration_s=38.0,
        source_kind="captions",
        transcript=transcript,
        segments=segs,
        moments=[SimpleNamespace(index=1, start=0.0, end=38.0, score=0.8, signal_type="density", snippet="Nobody at the company...")],
        raw_signals={"audio_energy": [[0.0, 38.0, 1.5]]},
        heat_scores=[0.8] * 8,
        narrative_units=units,
        video_meta={"title": "Test Video", "duration_s": 38.0, "source": "captions", "language": "en", "niche": "general"},
        info={"transcript": transcript, "duration_s": 38.0},
        ingest_elapsed_s=1.0,
    )

    stages_called: list[str] = []

    class FakeClient:
        def generate(self, slug: str, prompt: str, *, stage: str) -> str:
            stages_called.append(f"{slug}:{stage}")
            if stage == "scout":
                return json.dumps({
                    "clips": [{
                        "start": 0.0, "end": 38.0, "score": 84,
                        "hook": "Nobody at the company told us the main database server crashed.",
                        "payoff": "We lost half our customers before noticing the broken script.",
                        "reason": "Clear stakes and payoff",
                        "story_plan": {"hook": "Crash", "arc": "Loss", "payoff": "Realization"},
                        "edit_context": {"cold_open": "Nobody at the company"},
                    }]
                })
            return json.dumps({
                "picks": [{
                    "moment_index": 1, "start": 0.0, "end": 38.0,
                    "title": "MIDNIGHT SERVER CRASH", "caption": "How we lost half our customers",
                    "hook_text": "Nobody at the company told us the server crashed.",
                    "payoff_text": "We lost half our customers before noticing why.",
                    "hashtags": "#tech", "reason": "Complete hook and payoff", "score": 82, "chosen": True,
                }]
            })

        def telemetry_for(self, slug: str):
            return []

    sb = AuditSandbox.create("audit1", base_dir=tmp_path)
    log = sb.setup_logging("audit1")
    spec = resolve_audit_models(["minimax/minimax-m4"])[0]
    sel = run_model_selection(spec, ingest, FakeClient(), log, requested_clip_count=3)  # type: ignore[arg-type]
    assert stages_called == ["minimax/minimax-m4:scout", "minimax/minimax-m4:director"]
    assert len(sel.selected_clips) == 1
    assert sel.selected_clips[0]["llm_provider"] == "minimax/minimax-m4"

    mp4 = tmp_path / "rendered.mp4"
    mp4.write_bytes(b"mp4bytes")
    seg = tmp_path / "seg.mp4"
    seg.write_bytes(b"segbytes")

    monkeypatch.setattr("experiments.model_audit.render_and_deliver._download_segments_isolated", lambda url, clips, tid, sb_, lg: clips[0].update({"video_path": str(seg), "video_source_start": 0.0, "video_source_end": 38.0}))
    monkeypatch.setattr("backend.pipeline.renderer.render_clip", lambda vp, clip, idx, vid, tid, cb=None: {"clip_id": f"{vid}_{idx}_0s", "file_path": str(mp4), "duration_s": 38.0, "render_path": "hyperframes_edit_document", "hyperframes_rendered": True, "style_name": "p3", "director_skills": ["storytelling"]})

    persisted: list[dict] = []

    async def fake_persist(**kwargs):
        persisted.append(kwargs)
        return True, None

    monkeypatch.setattr("experiments.model_audit.render_and_deliver._persist_benchmark_task_to_vault", fake_persist)
    deliv = await render_and_deliver_model_clips(
        selection=sel, ingest=ingest, sandbox=sb, log=log, run_id="audit1",
        user_id="user-1", enable_editing=True, requested_clip_count=3, deliver_to_vault=True,
    )
    assert deliv.vault_persisted is True
    assert len(deliv.rendered_clips) == 1
    assert deliv.rendered_clips[0].viral_title.startswith("[BENCHMARK · MiniMax M4]")
    assert persisted[0]["user_id"] == "user-1"

    jp, mp = write_audit_reports(run_id="audit1", ingest=ingest, results=[(sel, deliv)], reports_dir=sb.reports_dir)
    assert jp.is_file() and "MiniMax M4" in mp.read_text(encoding="utf-8")


def test_run_shared_ingest_handles_numpy_heat_scores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import numpy as np
    from experiments.model_audit.ingest import run_shared_ingest

    segs = [{"start": 0.0, "end": 12.0, "text": "Testing numpy heat score handling cleanly."}]
    transcript = {"segments": segs, "title": "Ingest Test", "language": "en"}
    moments = [SimpleNamespace(index=1, start=0.0, end=12.0, score=0.9, signal_type="density", snippet="Testing")]

    monkeypatch.setattr("backend.pipeline.moment_detector.detect_moments", lambda **kw: (moments, {"transcript": transcript, "duration_s": 12.0, "source": "captions", "language": "en", "audio_path": "fake.wav"}))
    monkeypatch.setattr("backend.signals.fetch_youtube_replay_signal", lambda url: None)
    monkeypatch.setattr("backend.signals.extract_transcript_density_signal", lambda tr, dur: [(0.0, 12.0, 0.7)])
    monkeypatch.setattr("backend.signals.audio_energy.extract_audio_energy_signal", lambda p: None)
    monkeypatch.setattr("backend.signals.fuse_signals", lambda raw, dur: SimpleNamespace(heat_scores=np.array([0.2, 0.8, 0.6], dtype=float)))

    sb = AuditSandbox.create("audit_np", base_dir=tmp_path)
    log = sb.setup_logging("audit_np")
    ing = run_shared_ingest("https://youtu.be/i0dfntgO7dc", sb, log, run_id="audit_np")
    assert ing.heat_scores == [0.2, 0.8, 0.6]
    assert isinstance(ing.heat_scores, list)
