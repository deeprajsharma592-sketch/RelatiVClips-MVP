"""Offline checks for reusing verified pretrim/caption work across clip retries."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.pipeline import render_reuse


def _touch(path: Path, payload: bytes, *, mtime_ns: int | None = None) -> Path:
    path.write_bytes(payload)
    if mtime_ns is not None:
        os.utime(path, ns=(mtime_ns, mtime_ns))
    return path


def _pretrim_key(**overrides):
    values = {
        "task_id": "task_a",
        "clip_index": 1,
        "source_path": "/media/source.mp4",
        "rel_start": 12.5,
        "duration": 20.0,
        "crf": 14,
        "preset": "veryfast",
    }
    values.update(overrides)
    return render_reuse.pretrim_fingerprint(**values)


def _clip(start: float = 10.0, end: float = 30.0, **overrides):
    clip = {
        "start": start,
        "end": end,
        "caption_font": "impact",
        "style": {"preset": "impact", "overrides": {}},
        "viral_title": "The hook",
        "description": "A short description",
        "words": [
            {"w": "source", "start": start + 0.2, "end": start + 0.6},
            {"w": "words", "start": start + 0.7, "end": start + 1.1},
        ],
    }
    clip.update(overrides)
    return clip


def _caption_key(media: Path, clip: dict, **overrides):
    values = {
        "task_id": "task_a",
        "clip_index": 1,
        "media_path": media,
        "sync_start_s": 0.0,
        "duration": 20.0,
        "subtitle_offset_s": 0.0,
        "clip": clip,
    }
    values.update(overrides)
    return render_reuse.caption_fingerprint(**values)


def test_pretrim_fingerprint_is_stable_per_job_and_invalidated_by_window(
    tmp_path: Path,
) -> None:
    source = _touch(tmp_path / "source.mp4", b"a" * 4096, mtime_ns=1_700_000_000_000_000_000)
    base = {
        "task_id": "task_a",
        "clip_index": 1,
        "source_path": source,
        "rel_start": 12.5,
        "duration": 20.0,
        "crf": 14,
        "preset": "veryfast",
    }
    first = render_reuse.pretrim_fingerprint(**base)

    # A retry uses the same inputs and must produce the same key.
    assert first == render_reuse.pretrim_fingerprint(**base)

    # Another job, clip or window never shares a pretrim.
    assert first != render_reuse.pretrim_fingerprint(**{**base, "task_id": "task_b"})
    assert first != render_reuse.pretrim_fingerprint(**{**base, "clip_index": 2})
    assert first != render_reuse.pretrim_fingerprint(**{**base, "rel_start": 13.0})
    assert first != render_reuse.pretrim_fingerprint(**{**base, "duration": 18.0})
    assert first != render_reuse.pretrim_fingerprint(**{**base, "crf": 18})

    # A replaced source file (same name) invalidates the encode.
    _touch(source, b"b" * 4096, mtime_ns=1_700_000_100_000_000_000)
    assert first != render_reuse.pretrim_fingerprint(**base)


def test_pretrim_reuse_requires_a_matching_sidecar_and_intact_artefact(
    tmp_path: Path,
) -> None:
    pretrim = _touch(tmp_path / "pretrim.mp4", b"v" * 4096)
    fingerprint = _pretrim_key(source_path=tmp_path / "source.mp4")
    probe = lambda _path: 20.0  # noqa: E731 - tiny stub keeps the test offline

    # No verified sidecar yet.
    assert not render_reuse.pretrim_reusable(pretrim, fingerprint, probe=probe)

    render_reuse.mark_pretrim_verified(pretrim, fingerprint, 20.0, probe=probe)
    assert render_reuse.pretrim_reusable(pretrim, fingerprint, probe=probe)

    # A different window/job must not reuse this file.
    assert not render_reuse.pretrim_reusable(pretrim, "other-fingerprint", probe=probe)
    # A changed duration means the artefact underneath no longer matches.
    assert not render_reuse.pretrim_reusable(pretrim, fingerprint, probe=lambda _p: 19.0)
    # A file that cannot be probed is never treated as verified.
    assert not render_reuse.pretrim_reusable(pretrim, fingerprint, probe=lambda _p: None)

    # Truncation invalidates the recorded size.
    pretrim.write_bytes(b"v" * 2048)
    assert not render_reuse.pretrim_reusable(pretrim, fingerprint, probe=probe)

    # A pretrim whose measured length misses the requested window is never marked.
    long_trim = _touch(tmp_path / "long.mp4", b"w" * 4096)
    render_reuse.mark_pretrim_verified(long_trim, fingerprint, 20.0, probe=lambda _p: 25.0)
    assert not render_reuse.pretrim_reusable(long_trim, fingerprint, probe=lambda _p: 25.0)


def test_caption_fingerprint_survives_first_attempt_mutation_but_not_recut(
    tmp_path: Path,
) -> None:
    media = _touch(tmp_path / "pretrim.mp4", b"m" * 4096, mtime_ns=1_700_000_000_000_000_000)
    clip = _clip()
    first = _caption_key(media, clip)

    # The first attempt replaces source words with synced, clip-relative words.
    clip["words"] = [{"w": "synced", "start": 0.1, "end": 0.5}]
    clip["caption_words_relative"] = True
    clip["caption_sync_source"] = "energy_aligned"
    assert first == _caption_key(media, clip)

    # Another job, window, media, language or localization never reuses captions.
    assert first != _caption_key(media, clip, task_id="task_b")
    assert first != _caption_key(media, _clip(start=12.0))
    assert first != _caption_key(media, _clip(caption_language="hi"))
    assert first != _caption_key(media, _clip(_captions_localized=True))
    assert first != _caption_key(media, _clip(viral_title="A different hook"))
    _touch(media, b"n" * 4096, mtime_ns=1_700_000_100_000_000_000)
    assert first != _caption_key(media, clip)


def test_caption_snapshot_round_trips_words_flags_and_edit_mirror(
    tmp_path: Path,
) -> None:
    words = [
        {"w": "Hello", "start": 0.1, "end": 0.4, "emph": 1},
        {"w": "world", "start": 0.5, "end": 0.9, "emph": 0},
    ]
    clip = {
        "words": words,
        "caption_words_relative": True,
        "caption_sync_source": "whisper_audio",
        "_captions_proofread": True,
        "caption_proofread_fixes": 2,
        "edit_engine": {
            "transcript": {
                "words": [
                    {"word": "Hello", "start": 0.1, "end": 0.4},
                    {"word": "world", "start": 0.5, "end": 0.9},
                ]
            }
        },
    }
    snapshot = render_reuse.caption_snapshot(
        clip,
        fingerprint="fingerprint",
        sync_mode="whisper_audio",
        proofread_fixes=2,
        proofread_done=True,
    )
    assert render_reuse.store_reusable_captions(tmp_path, snapshot)
    loaded = render_reuse.load_reusable_captions(tmp_path, "fingerprint")
    assert loaded is not None

    # Only aligned, proofread state is ever persisted.
    assert not render_reuse.store_reusable_captions(
        tmp_path, {**snapshot, "fingerprint": "unaligned", "sync_mode": "original"}
    )
    assert not render_reuse.store_reusable_captions(
        tmp_path, {**snapshot, "fingerprint": "unproofread", "proofread_done": False}
    )
    assert render_reuse.load_reusable_captions(tmp_path, "missing") is None

    target = {
        "start": 40.0,
        "end": 60.0,
        "words": [{"w": "raw", "start": 40.4, "end": 40.9}],
        "edit_engine": {
            "transcript": {
                "words": [
                    {"word": "raw", "start": 40.4, "end": 40.9},
                    {"word": "guess", "start": 41.0, "end": 41.5},
                ]
            }
        },
    }
    render_reuse.restore_caption_state(target, loaded)

    assert [word["w"] for word in target["words"]] == ["Hello", "world"]
    assert [(w["start"], w["end"]) for w in target["words"]] == [(0.1, 0.4), (0.5, 0.9)]
    assert target["caption_words_relative"] is True
    assert target["caption_sync_source"] == "whisper_audio"
    assert target["caption_proofread_fixes"] == 2
    assert target["_captions_proofread"] is True
    # Proofread text still mirrors into the aligned editor transcript.
    assert [w["word"] for w in target["edit_engine"]["transcript"]["words"]] == ["Hello", "world"]


def test_render_clip_retry_reuses_pretrim_and_verified_captions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not available")

    from backend.captioning import proofread as proofread_mod
    from backend.captioning import sync as sync_mod
    from backend.pipeline import renderer

    source = tmp_path / "source.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=navy:s=640x360:r=30:d=6",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(source),
        ],
        check=True,
    )

    monkeypatch.setattr(renderer, "TEMP_DIR", tmp_path / "temp")
    monkeypatch.setattr(renderer, "OUTPUTS_DIR", tmp_path / "outputs")
    renderer.TEMP_DIR.mkdir(parents=True, exist_ok=True)
    renderer.OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    # The trim window is 4s; do not shell out to ffprobe in an offline test.
    monkeypatch.setattr(renderer, "_pretrim_probe", lambda _path: 4.0)

    framing_calls: list[str] = []

    def _fake_frame(clip, clip_index, start, duration, **kwargs):
        framing_calls.append(str(kwargs["clip_path"]))
        output = Path(kwargs["output_path"])
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(kwargs["clip_path"], output)
        return {"layout_decision": {"mode": "fit", "context_position": "top"}}

    monkeypatch.setattr(renderer, "_frame_trimmed_clip", _fake_frame)

    sync_calls: list[str] = []
    proofread_calls: list[bool] = []

    def _fake_sync(clip, media, **kwargs):
        sync_calls.append(str(media))
        clip["words"] = [
            {"w": "Synced", "start": 0.10, "end": 0.45},
            {"w": "caption", "start": 0.50, "end": 0.95},
        ]
        clip["caption_words_relative"] = True
        clip["caption_sync_source"] = "energy_aligned"
        return "energy_aligned"

    def _fake_proofread(clip, *, llm_callable=None, force=False):
        proofread_calls.append(bool(force))
        clip["_captions_proofread"] = True
        clip["caption_proofread_fixes"] = 0
        return 0

    monkeypatch.setattr(sync_mod, "sync_clip_captions_to_audio", _fake_sync)
    monkeypatch.setattr(proofread_mod, "proofread_clip_captions", _fake_proofread)
    monkeypatch.setattr(proofread_mod, "is_proofread_enabled", lambda: True)

    trim_calls: list[str] = []
    real_run = renderer._run_encoded_ffmpeg

    def _counting_run(build_cmd, **kwargs):
        command = build_cmd([])
        if any(str(tmp_path / "temp" / "pretrim_") in str(part) for part in command):
            trim_calls.append("pretrim")
        return real_run(build_cmd, **kwargs)

    monkeypatch.setattr(renderer, "_run_encoded_ffmpeg", _counting_run)

    clip = {
        "start": 1.0,
        "end": 5.0,
        "enable_editing": False,
        "caption_font": "studio",
        "words": [
            {"w": "source", "start": 1.2, "end": 1.6},
            {"w": "words", "start": 1.7, "end": 2.1},
        ],
    }
    first = renderer.render_clip(str(source), clip, 1, "local", "task_retry")
    assert first is not None
    assert first["render_path"] in {"framed_ass", "framed_passthrough"}
    assert len(trim_calls) == 1
    assert len(sync_calls) == 1
    assert len(proofread_calls) == 1
    pretrim = tmp_path / "temp" / "pretrim_task_retry_1.mp4"
    assert pretrim.is_file()
    pretrim_mtime = pretrim.stat().st_mtime_ns
    assert pretrim.with_suffix(".json").is_file()
    assert list((tmp_path / "temp").glob("caption_reuse_*.json"))
    captions = tmp_path / "temp" / "task_retry_1_captions.ass"
    first_captions = captions.read_text(encoding="utf-8")

    # A critic reframe re-renders the same window with a new layout.
    clip.pop("framed_video_path", None)
    clip["force_reframe"] = True
    clip["layout_mode"] = "fit"
    second = renderer.render_clip(str(source), clip, 1, "local", "task_retry")
    assert second is not None
    assert second["render_path"] in {"framed_ass", "framed_passthrough"}

    # The retrim and the Whisper/proofread pass ran only once.
    assert len(trim_calls) == 1
    assert len(sync_calls) == 1
    assert len(proofread_calls) == 1
    assert pretrim.stat().st_mtime_ns == pretrim_mtime
    # Rebuilt captions keep the verified timestamps and style byte-for-byte.
    assert captions.read_text(encoding="utf-8") == first_captions
    assert [w["w"] for w in clip["words"]] == ["Synced", "caption"]
    assert clip["caption_words_relative"] is True
    assert [(w["start"], w["end"]) for w in clip["words"]] == [(0.10, 0.45), (0.50, 0.95)]

    # A different job must never inherit this clip's pretrim or captions.
    other_clip = {
        "start": 1.0,
        "end": 5.0,
        "enable_editing": False,
        "caption_font": "studio",
        "words": [{"w": "source", "start": 1.2, "end": 1.6}],
    }
    other = renderer.render_clip(str(source), other_clip, 1, "local", "task_other")
    assert other is not None
    assert len(trim_calls) == 2
    assert len(sync_calls) == 2
    assert len(proofread_calls) == 2


def test_render_all_clips_runs_concurrently_and_preserves_order(monkeypatch):
    import threading
    from backend.pipeline import renderer

    monkeypatch.delenv("PIPELINE_CLIP_PARALLELISM", raising=False)
    assert renderer.clip_parallelism() == 1
    monkeypatch.setenv("PIPELINE_CLIP_PARALLELISM", "2")
    assert renderer.clip_parallelism() == 2

    barrier = threading.Barrier(2, timeout=3)

    def _fake_render_clip(video_path, clip, clip_index, video_id, task_id, progress_callback=None):
        barrier.wait()
        return {"clip_id": f"c_{clip_index}", "file_path": f"{clip_index}.mp4"}

    monkeypatch.setattr(renderer, "render_clip", _fake_render_clip)
    out = renderer.render_all_clips("v.mp4", [{"start": 0, "end": 5}, {"start": 6, "end": 11}], "vid", "task")
    assert [c["clip_id"] for c in out] == ["c_1", "c_2"]
