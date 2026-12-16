import pytest
from types import SimpleNamespace

from backend.pipeline.transcript_fetcher import (
    _extract_video_id,
    _parse_vtt,
    _parse_srt,
)


class TestExtractVideoId:
    def test_standard_url(self):
        assert _extract_video_id("https://youtube.com/watch?v=abc123") == "abc123"

    def test_short_url(self):
        assert _extract_video_id("https://youtu.be/xyz789") == "xyz789"

    def test_shorts_url(self):
        assert _extract_video_id("https://youtube.com/shorts/short1") == "short1"

    def test_url_with_params(self):
        assert _extract_video_id("https://youtube.com/watch?v=abc123&t=30s") == "abc123"

    def test_invalid_url(self):
        assert _extract_video_id("https://example.com") == ""


SAMPLE_VTT = """WEBVTT

00:00:01.000 --> 00:00:04.000
Hello world

00:00:05.000 --> 00:00:08.500
This is a test
with multiple lines
"""

SAMPLE_SRT = """1
00:00:01,000 --> 00:00:04,000
Hello world

2
00:00:05,000 --> 00:00:08,500
This is a test
with multiple lines
"""


class TestParseVtt:
    def test_parses_segments(self, tmp_path):
        path = tmp_path / "test.vtt"
        path.write_text(SAMPLE_VTT)
        segments = _parse_vtt(str(path))
        assert len(segments) == 2
        assert segments[0]["start"] == 1.0
        assert segments[0]["end"] == 4.0
        assert segments[0]["text"] == "Hello world"

    def test_parses_youtube_rolling_karaoke_vtt(self, tmp_path):
        rolling_vtt = """WEBVTT
Kind: captions
Language: en

00:00:01.120 --> 00:00:03.510 align:start position:0%
 
65%<00:00:02.120><c> of</c><00:00:02.320><c> startups</c><00:00:02.760><c> shut</c><00:00:03.000><c> down</c>

00:00:03.510 --> 00:00:03.520 align:start position:0%
65% of startups shut down
 

00:00:03.520 --> 00:00:06.030 align:start position:0%
65% of startups shut down
founders<00:00:03.960><c> fight</c>
"""
        path = tmp_path / "rolling.vtt"
        path.write_text(rolling_vtt)
        segments = _parse_vtt(str(path))
        assert len(segments) == 1
        assert "65% of startups shut down" in segments[0]["text"]
        assert "founders fight" in segments[0]["text"]

    def test_empty_file(self, tmp_path):
        path = tmp_path / "empty.vtt"
        path.write_text("")
        assert _parse_vtt(str(path)) == []

    def test_nonexistent_file(self):
        assert _parse_vtt("/nonexistent/file.vtt") == []


class TestParseSrt:
    def test_parses_segments(self, tmp_path):
        path = tmp_path / "test.srt"
        path.write_text(SAMPLE_SRT)
        segments = _parse_srt(str(path))
        assert len(segments) == 2
        assert segments[1]["start"] == 5.0
        assert segments[1]["end"] == 8.5
        assert "multiple lines" in segments[1]["text"]

    def test_empty_file(self, tmp_path):
        path = tmp_path / "empty.srt"
        path.write_text("")
        assert _parse_srt(str(path)) == []

    def test_nonexistent_file(self):
        assert _parse_srt("/nonexistent/file.srt") == []


class TestFetchTranscriptContract:
    """Verify the empty-result contract: if everything fails, return
    a well-formed empty transcript dict so callers don't crash."""

    def test_empty_result_shape(self, monkeypatch):
        from backend.pipeline.transcript_fetcher import fetch_transcript

        # Stub out both fetcher paths so no network is touched.
        monkeypatch.setattr(
            "backend.pipeline.transcript_fetcher._try_ytdlp_transcript",
            lambda url, task_id, log: None,
        )
        monkeypatch.setattr(
            "backend.pipeline.transcript_fetcher._try_whisper_transcript",
            lambda audio_path, task_id, log: None,
        )
        monkeypatch.setattr(
            "backend.pipeline.transcript_fetcher._download_audio",
            lambda url, task_id, log: None,
        )

        result = fetch_transcript("https://example.com/whatever", "test_task_1")
        assert result == {"segments": [], "language": "en", "source": None}


class TestYouTubeAudioFallback:
    def test_ytagent_source_is_used_for_local_audio(self, monkeypatch, tmp_path):
        from backend.pipeline import transcript_fetcher as fetcher
        from backend.utils import ytagent_downloader

        source_path = tmp_path / "verified.mp4"
        source_path.write_bytes(b"verified source")
        monkeypatch.setattr(fetcher, "TEMP_DIR", tmp_path)
        monkeypatch.setattr(
            ytagent_downloader,
            "download_high_quality_source",
            lambda url, log=None: {"path": str(source_path), "method": "cache"},
        )

        def fake_run(command, **kwargs):
            # Simulate FFmpeg creating the 16 kHz mono WAV requested by the adapter.
            if command[0] == fetcher.FFMPEG_PATH:
                (tmp_path / "audio_task_audio.wav").write_bytes(b"0" * 2048)
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        monkeypatch.setattr(fetcher.subprocess, "run", fake_run)
        result = fetcher._download_audio("https://youtu.be/abc", "audio_task", lambda _: None)

        assert result == str(tmp_path / "audio_task_audio.wav")

    def test_authenticated_audio_prefers_verified_cache(self, monkeypatch, tmp_path):
        from backend.pipeline import transcript_fetcher as fetcher
        from backend.utils import ytagent_downloader

        cached = tmp_path / "verified.mp4"
        cached.write_bytes(b"verified source")
        audio = tmp_path / "cached_audio.wav"
        monkeypatch.setattr(fetcher, "TEMP_DIR", tmp_path)
        monkeypatch.setenv("COOKIES_PATH", str(tmp_path / "cookies.txt"))
        monkeypatch.setattr(
            ytagent_downloader,
            "download_high_quality_source",
            lambda url, log=None: {"path": str(cached), "method": "cache"},
        )

        def extract(command, **kwargs):
            assert command[0] == fetcher.FFMPEG_PATH
            assert command[command.index("-i") + 1] == str(cached)
            audio.write_bytes(b"0" * 2048)
            return SimpleNamespace(returncode=0)

        monkeypatch.setattr(fetcher.subprocess, "run", extract)
        assert fetcher._download_audio("https://youtu.be/abc", "cached", lambda _: None) == str(audio)

    def test_ytagent_captions_runs_before_innertube_and_ytdlp(self, monkeypatch, tmp_path):
        from backend.pipeline import transcript_fetcher as fetcher
        from backend.utils import ytagent_downloader

        vtt_path = tmp_path / "cap_task_ytagent_subs.en.vtt"
        vtt_path.write_text(
            "WEBVTT\n\n00:00:01.000 --> 00:00:03.500\nHello from ytagent\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(fetcher, "TEMP_DIR", tmp_path)
        monkeypatch.setattr(
            ytagent_downloader,
            "extract_captions",
            lambda url, dest_dir, task_id, log=None: {"files": [vtt_path], "method": "ytdlp_default"},
        )
        monkeypatch.setattr(
            fetcher,
            "_try_innertube_transcript",
            lambda *args, **kwargs: pytest.fail("InnerTube should not run when ytagent captions succeed"),
        )
        monkeypatch.setattr(
            fetcher.subprocess,
            "run",
            lambda *args, **kwargs: pytest.fail("direct yt-dlp should not run when ytagent captions succeed"),
        )

        res = fetcher._try_ytdlp_transcript("https://youtu.be/abc", "cap_task", lambda _: None)
        assert res is not None
        assert res["source"] == "ytagent_vtt"
        assert res["language"] == "en"
        assert res["segments"][0]["text"] == "Hello from ytagent"


def test_segments_are_sorted_deduped_and_repaired():
    from backend.pipeline.transcript_fetcher import normalize_transcript_segments

    segments = [
        {"start": 10.0, "end": 12.0, "text": "second"},
        {"start": 0.0, "end": 2.0, "text": "first"},
        {"start": 0.0, "end": 2.0, "text": "first"},
        {"start": 4.0, "end": 4.0, "text": "zero length"},
        {"start": 20.0, "end": 21.0, "text": "   "},
    ]
    out = normalize_transcript_segments(segments)

    assert [seg["text"] for seg in out] == ["first", "zero length", "second"]
    assert [seg["start"] for seg in out] == sorted(seg["start"] for seg in out)
    assert out[1]["end"] > out[1]["start"]


def test_ytagent_captions_run_even_when_browser_cookies_exist(monkeypatch, tmp_path):
    from backend.pipeline import transcript_fetcher as fetcher
    from backend.utils import ytagent_downloader

    calls = []

    def fake_extract(url, dest_dir, task_id, log=None):
        calls.append(url)
        vtt = tmp_path / "clip.en.vtt"
        vtt.write_text("WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nhello world\n")
        return {"files": [vtt], "method": "ytdlp_jsless"}

    monkeypatch.setattr(ytagent_downloader, "extract_captions", fake_extract)
    monkeypatch.setenv("COOKIES_PATH", str(tmp_path / "cookies.txt"))
    monkeypatch.setattr(fetcher, "TEMP_DIR", tmp_path)
    monkeypatch.delenv("TRANSCRIPT_SKIP_YTAGENT", raising=False)

    result = fetcher._try_caption_transcript("https://youtu.be/abc", "task1", lambda _m: None)

    assert calls == ["https://youtu.be/abc"]
    assert result is not None and result["segments"][0]["text"] == "hello world"
    assert result["source"] == "ytagent_vtt"
