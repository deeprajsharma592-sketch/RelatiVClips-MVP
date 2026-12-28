import json
import pytest
import riv


@pytest.mark.parametrize("style", riv.TALK)
def test_select(monkeypatch, style):
    monkeypatch.setattr(riv, "decide", lambda *_: {"style": style, "reason": "fixture"})
    lines = [{"text": "Test speech"}]
    assert riv.choose(lines) == style
    assert lines[0]["direction"].startswith(style.upper())


def test_invalid_choice(monkeypatch):
    monkeypatch.setattr(riv, "decide", lambda *_: {"style": "invalid"})
    with pytest.raises(ValueError):
        riv.choose([{"text": "Test"}])


@pytest.mark.parametrize("mode", sorted(riv.MODES))
@pytest.mark.parametrize("script", ["", "My own script."])
def test_voice(monkeypatch, tmp_path, mode, script):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "source"
    source.write_text(json.dumps({"script": script, "topic": "waves"}))

    def generate(prompt, data):
        assert not script and data == {"topic": "waves", "mode": mode}
        return {"script": "Listen. Here come the waves."}

    monkeypatch.setattr(riv, "decide", generate)
    monkeypatch.setattr(riv.subprocess, "check_output", lambda *a, **kw: bytes(48000))
    lines = riv.narration(mode, source)
    assert source.read_bytes().startswith(b"RIFF")
    assert [line["start"] for line in lines] == list(range(len(lines)))
    assert " ".join(line["text"] for line in lines) == (script or "Listen. Here come the waves.")
