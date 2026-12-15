from backend.routers.youtube_router import _cacheable_render_settings


def test_interrupted_segment_write_never_replaces_previous_file(tmp_path, monkeypatch):
    from backend.pipeline import cache
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path)
    source = tmp_path / "render.mp4"
    source.write_bytes(b"original")
    assert cache.save_segment_cache("video", 1, 2, source)
    target = cache.segment_cache_path("video", 1, 2)

    def interrupted(source, dest):
        dest.write_bytes(b"partial")
        raise OSError("out of space")

    monkeypatch.setattr(cache.shutil, "copyfile", interrupted)
    assert not cache.save_segment_cache("video", 1, 2, source)
    assert target.read_bytes() == b"original"
    assert list(target.parent.iterdir()) == [target]


def eligible(font="impact", style=None, *, remake=False, tail=5.0, outro=4.0):
    return _cacheable_render_settings(
        font,
        style or {"preset": font, "overrides": {}},
        is_remake=remake,
        tail_buffer_seconds=tail,
        thumbnail_outro_seconds=outro,
    )


def test_normalized_default_studio_render_is_cacheable():
    assert eligible("impact", {"preset": "impact", "overrides": {"colorway": "yellow", "position_mode": "auto"}})


def test_custom_render_variants_bypass_canonical_cache():
    assert not eligible(style={"preset": "impact", "overrides": {"colorway": "red"}})
    assert not eligible(font="stack")
    assert not eligible(remake=True)
    assert not eligible(tail=0.0)
    assert not eligible(outro=0.0)
