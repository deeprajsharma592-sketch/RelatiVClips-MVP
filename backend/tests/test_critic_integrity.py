from backend.pipeline.critic import CriticDecision, run_critic_loop
from backend.pipeline.render_integrity import RenderIntegrity

BAD = RenderIntegrity(
    False,
    ["a damaged frame (missing packet in the render)"],
    broken_at_s=32.0,
    decode_errors=1,
)
GOOD = RenderIntegrity(True)


def test_broken_render_rerenders_and_tells_the_user():
    renders = []
    messages = []

    def render(**kwargs):
        renders.append(kwargs["clip"].get("force_reframe"))
        return {"file_path": f"render-{len(renders)}.mp4"}

    reports = iter([BAD, GOOD])
    result = run_critic_loop(
        "src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=render,
        progress_callback=messages.append,
        integrity_fn=lambda _path: next(reports),
        enabled=False,
        max_loops=2,
    )

    assert result["file_path"] == "render-2.mp4"
    assert len(renders) == 2
    # First retry re-encodes, second would rebuild the framed source.
    assert renders[0] is None
    assert any("Mishap" in m and "32.0s" in m and "re-rendering" in m for m in messages)


def test_second_retry_rebuilds_the_framed_source():
    renders = []

    def render(**kwargs):
        renders.append({"force": kwargs["clip"].get("force_reframe"),
                        "framed": kwargs["clip"].get("framed_video_path")})
        return {"file_path": f"render-{len(renders)}.mp4"}

    reports = iter([BAD, BAD, GOOD])
    result = run_critic_loop(
        "src", {"start": 0, "end": 40, "framed_video_path": "framed.mp4"}, 1, "v", "t",
        render_fn=render,
        integrity_fn=lambda _path: next(reports),
        enabled=False,
        max_loops=2,
    )

    assert result["file_path"] == "render-3.mp4"
    # attempt 1 reuses the cached framing, attempt 2 forces a rebuild
    assert renders[1]["force"] is None
    assert renders[2]["force"] is True
    assert renders[2]["framed"] is None


def test_clip_that_stays_broken_is_never_published():
    messages = []

    def render(**_kwargs):
        return {"file_path": "render.mp4"}

    reports = iter([BAD, BAD, BAD])
    result = run_critic_loop(
        "src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=render,
        progress_callback=messages.append,
        integrity_fn=lambda _path: next(reports),
        enabled=False,
        max_loops=2,
    )

    assert result is None
    assert any("not publishing" in m for m in messages)


def test_approved_clip_carries_the_integrity_and_critic_reports():
    result = run_critic_loop(
        "src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=lambda **_: {"file_path": "render.mp4"},
        critique_fn=lambda *_: CriticDecision("approve", score=88),
        integrity_fn=lambda _path: GOOD,
        enabled=True,
        max_loops=1,
    )

    assert result["critic_report"]["score"] == 88
    assert result["integrity_report"]["ok"] is True


def test_rejection_is_reported_to_the_user():
    messages = []
    result = run_critic_loop(
        "src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=lambda **_: {"file_path": "render.mp4"},
        progress_callback=messages.append,
        critique_fn=lambda *_: CriticDecision("reject", reasons=["frozen face"]),
        integrity_fn=lambda _path: GOOD,
        enabled=True,
        max_loops=0,
    )

    assert result is None
    assert any("rejected this clip" in m and "frozen face" in m for m in messages)


def test_probe_failure_never_blocks_rendering():
    def exploding(_path):
        raise RuntimeError("ffprobe blew up")

    messages = []
    result = run_critic_loop(
        "src", {"start": 0, "end": 40}, 1, "v", "t",
        render_fn=lambda **_: {"file_path": "render.mp4"},
        progress_callback=messages.append,
        integrity_fn=exploding,
        enabled=False,
        max_loops=1,
    )

    assert result["file_path"] == "render.mp4"
    assert any("Render check skipped" in m for m in messages)


def test_persistent_source_freeze_with_zero_decode_errors_retries_once_then_publishes():
    renders = []
    source_freeze = RenderIntegrity(
        False,
        ["frozen frame at 14.0s"],
        broken_at_s=14.0,
        decode_errors=0,
    )

    def render(**kwargs):
        renders.append(kwargs["clip"].get("force_reframe"))
        return {"file_path": f"render-{len(renders)}.mp4"}

    result = run_critic_loop(
        "src", {"start": 0, "end": 40, "framed_video_path": "framed.mp4"}, 1, "v", "t",
        render_fn=render,
        integrity_fn=lambda _path: source_freeze,
        enabled=False,
        max_loops=2,
    )

    assert result is not None and result["file_path"] == "render-2.mp4"
    assert renders == [None, True]
    assert result["integrity_report"]["ok"] is False
    assert result["integrity_report"]["decode_errors"] == 0
