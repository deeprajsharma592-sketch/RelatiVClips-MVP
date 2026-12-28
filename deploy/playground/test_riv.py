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
    def synth(text, voice):
        assert voice == "bram"
        assert text == (script or "Listen. Here come the waves.")
        return {"audio": riv.base64.b64encode(b"\x11\x00" * 88200),
                "words": [{"word": w,"start": i*.2,"end": i*.2+.17} for i,w in enumerate(text.split())]}
    monkeypatch.setattr(riv, "speak", synth)
    lines = riv.narration(mode, source)
    assert source.read_bytes().startswith(b"RIFF")
    assert lines[0]["start"] == 0
    with riv.wave.open(str(source)) as audio:
        assert audio.getframerate() == 44100
    assert json.loads((tmp_path/"timings.json").read_text())[1]["t0"] == .2
    assert " ".join(line["text"] for line in lines) == (script or "Listen. Here come the waves.")


def test_free_only(monkeypatch):
    import dotenv
    import httpx
    monkeypatch.setattr(dotenv, "dotenv_values", lambda *_: {"OPENROUTER_TTS_API_KEY": "fixture"})
    def request(url, headers, json, timeout):
        assert headers["Authorization"] == "Bearer fixture"
        assert json["model"] == "heygen/heygen-voice-1-turbo:free"
        assert json["provider"] == {"allow_fallbacks": False}
        assert json["timestamp_granularities"] == ["word"]
        return httpx.Response(404, text="ZDR violation")
    monkeypatch.setattr(httpx, "post", request)
    with pytest.raises(riv.PrivacyBlocked):
        riv.speak("Hello.", "bram")


def test_bad_timing():
    with pytest.raises(ValueError):
        riv.align([{"word":"bad","start":4,"end":2}], 6)
