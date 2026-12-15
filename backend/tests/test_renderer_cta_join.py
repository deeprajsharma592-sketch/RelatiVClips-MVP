from backend.pipeline import renderer


def test_cta_join_accepts_matching_stream_durations(monkeypatch):
    monkeypatch.setattr(
        renderer,
        "_media_profile",
        lambda _path: {"duration": 36.6, "video_duration": 36.6, "audio_duration": 36.62},
    )
    assert renderer._cta_join_matches("joined.mp4", 36.6)


def test_cta_join_rejects_frozen_video_gap(monkeypatch):
    # Observed on a real 32.6s clip + 4s CTA: the concat copy kept video at
    # 58.16s while audio stopped at 36.62s, freezing the final frame in the gap.
    monkeypatch.setattr(
        renderer,
        "_media_profile",
        lambda _path: {"duration": 58.16, "video_duration": 58.16, "audio_duration": 36.62},
    )
    assert not renderer._cta_join_matches("joined.mp4", 36.6)


def test_build_ffmpeg_command_pins_output_duration(monkeypatch):
    import cv2

    class _Capture:
        def get(self, prop):
            return 25.0 if prop == cv2.CAP_PROP_FPS else 0

        def release(self):
            return None

    monkeypatch.setattr("cv2.VideoCapture", lambda _path: _Capture())
    cmd = renderer.build_ffmpeg_command("input.mp4", "output.mp4", 10.0, 42.6, 0)
    assert "-t" in cmd
    assert cmd[cmd.index("-t") + 1] == "32.600"
    vf = cmd[cmd.index("-vf") + 1]
    assert "fps=25" in vf
