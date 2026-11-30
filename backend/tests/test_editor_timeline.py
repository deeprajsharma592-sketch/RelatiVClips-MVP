from backend.routers.editor_router import CaptionStylePayload, ClipRemakeRequest, WordEdit, _edit_timeline


def request(*words: WordEdit) -> ClipRemakeRequest:
    return ClipRemakeRequest(
        start=2.0,
        end=8.0,
        caption_style=CaptionStylePayload(),
        words=list(words),
        layout="auto_face",
    )


def test_deleted_words_are_removed_from_media_and_caption_timeline():
    kept, words, duration = _edit_timeline(request(
        WordEdit(w="keep", start=2.0, end=3.0),
        WordEdit(w="cut", start=3.0, end=4.0, deleted=True),
        WordEdit(w="shift", start=4.0, end=5.0),
    ))
    assert kept == [(2.0, 3.0), (4.0, 8.0)]
    assert duration == 5.0
    assert [word["w"] for word in words] == ["keep", "shift"]
    assert words[1]["start"] == 1.0


def test_adjacent_deleted_words_form_one_clean_cut():
    kept, _, duration = _edit_timeline(request(
        WordEdit(w="a", start=3.0, end=3.5, deleted=True),
        WordEdit(w="b", start=3.51, end=4.0, deleted=True),
    ))
    assert kept == [(2.0, 3.0), (4.0, 8.0)]
    assert duration == 5.0


def test_split_stack_remake_routes_to_framing_pipeline(tmp_path, monkeypatch):
    import types
    import sys
    from backend.routers import editor_router

    seen = {}

    def fake_run_pipeline(clip_path, output_path, workdir, **kwargs):
        seen.update(clip_path=clip_path, output_path=output_path, workdir=workdir, **kwargs)
        return {"layout_decision": {"mode": "conversation"}}

    fake_mod = types.ModuleType("framing.run")
    fake_mod.run_pipeline = fake_run_pipeline
    monkeypatch.setitem(sys.modules, "framing.run", fake_mod)
    monkeypatch.setattr(editor_router, "_run", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("ffmpeg fallback must not clone split_stack")))

    src = tmp_path / "src.mp4"
    dst = tmp_path / "dst.mp4"
    ass = tmp_path / "subs.ass"
    editor_router._render(src, dst, ass, "split_stack")

    assert seen["clip_path"] == src
    assert seen["output_path"] == dst
    assert seen["layout_mode"] == "conversation"
    assert seen["subtitles_path"] == ass
