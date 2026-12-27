"""Cross-layer regressions for automatic Edit jobs. No network or model calls."""

from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

from backend.pipeline import renderer, edit_stages


@pytest.mark.parametrize("engine", ["remotion", "ffmpeg"])
def test_automatic_clip_uses_requested_engine_with_timed_captions(tmp_path, monkeypatch, engine):
    """Freshly framed footage must stay clean until the selected motion pass."""
    from backend.captioning import sync

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("EDIT_RENDER_ENGINE", engine)
    monkeypatch.setenv("HYPERFRAMES_ENABLED", "1")
    monkeypatch.setattr(renderer, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setattr(renderer, "TEMP_DIR", tmp_path)
    monkeypatch.setattr(renderer, "CTA_OUTRO_ENABLED", False)
    monkeypatch.setattr(renderer, "_is_audio_only", lambda _: False)
    monkeypatch.setattr(renderer, "_hyperframes_cli_problem", lambda: None)
    monkeypatch.setattr(sync, "sync_clip_captions_to_audio", lambda *a, **kw: "original")
    subs = tmp_path / "captions.ass"
    subs.write_text("[Events]\n")
    monkeypatch.setattr(renderer, "generate_viral_ass_subtitles", lambda *args: str(subs))
    source = tmp_path / "input.mp4"
    source.write_bytes(b"a" * 50000)
    calls = []

    def trim(command, **kwargs):
        Path(command[-1]).write_bytes(source.read_bytes())
        return SimpleNamespace(returncode=0)

    def frame(**kwargs):
        calls.append(("frame", kwargs["subtitles_path"]))
        Path(kwargs["output_path"]).write_bytes(source.read_bytes())
        return {}

    def motion(clip, clip_id, duration, framed, output, project):
        calls.append(("motion", clip_id))
        output.write_bytes(b"b" * 50000)
        clip.update(remotion_rendered=True, render_path="remotion")

    monkeypatch.setattr(renderer, "subprocess", SimpleNamespace(run=trim))
    monkeypatch.setitem(sys.modules, "framing.run", SimpleNamespace(run_pipeline=frame))
    monkeypatch.setitem(sys.modules, "cv2", None)
    monkeypatch.setattr(renderer, "_render_framed_remotion", motion)
    monkeypatch.setattr(renderer, "_render_framed_hyperframes", lambda *a: pytest.fail("unexpected HyperFrames"))
    clip = {"start": 0, "end": 5, "caption_baked_zones": [], "edit_document": {"duration": 5},
            "creative_options": {"brief": {"prompt": "Keep the hook"}}}
    result = renderer.render_clip(str(source), clip, 1, "local", "task")
    if engine == "remotion":
        assert calls == [("frame", None), ("motion", result["clip_id"])]
        assert result["render_path"] == "remotion"
    else:
        assert calls == [("frame", str(subs))]
        assert result["framed_has_subtitles"]


def test_untimed_cutaways_share_the_clip_and_leave_some_a_roll():
    brief = {"broll": [{"asset_id": ch * 32 + ".video"} for ch in "abc"]}
    cuts = edit_stages.brief_cutaways(brief, 15)
    assert len(cuts) == 3
    assert 0 <= cuts[0]["t0"] < cuts[0]["t1"] <= cuts[1]["t0"]
    assert cuts[1]["t0"] < cuts[1]["t1"] <= cuts[2]["t0"] < cuts[2]["t1"] <= 15
    assert sum(c["t1"] - c["t0"] for c in cuts) < 15
