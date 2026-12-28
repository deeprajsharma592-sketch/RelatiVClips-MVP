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


@pytest.mark.parametrize("winner", [0, 1, 2, 3])
def test_free_order(monkeypatch, winner):
    calls = []
    pcm = b"\x02\x00" * 44100
    words = [{"word":"Test","start":0,"end":1}]
    def heygen(text, voice):
        calls.append(riv.MODEL)
        if winner:
            raise riv.PrivacyBlocked()
        return {"audio":riv.base64.b64encode(pcm),"words":words}
    def inworld(model, text, voice):
        calls.append(model)
        assert voice == "Dennis"
        if len(calls) <= winner:
            return b"", []
        return pcm, words
    monkeypatch.setattr(riv,"speak",heygen)
    monkeypatch.setattr(riv,"realtime",inworld)
    if winner == 3:
        with pytest.raises(riv.VoiceUnavailable):
            riv.synthesize("Test","bram")
    else:
        result = riv.synthesize("Test","bram")
        assert result[0] == pcm
        assert riv.PROVIDERS[winner][1] in result[-1]
    assert calls == ["heygen/heygen-voice-1-turbo:free",
                     "inworld/inworld-tts-2-flash-realtime:free",
                     "inworld/inworld-tts-2-realtime:free"][:winner+1]


def test_context_chunking_and_flush():
    sent = []
    packets = iter([{"result":{"audioChunk":{"audioContent":"AQI=","timestampInfo":{"wordAlignment":{
        "words":["Hello"," ","."],"wordStartTimeSeconds":[0,0.4,0.4],"wordEndTimeSeconds":[.4,.4,.5]}}}}},
        {"result":{"flushCompleted":{}}}])
    class Socket:
        def send(self,msg):sent.append(json.loads(msg))
        def recv(self,timeout):return json.dumps(next(packets))
    text="A sentence. "*260
    pcm,words=riv.stream_context(Socket(),text,"Dennis")
    assert pcm==b"\x01\x02" and words[0]["word"]=="Hello."
    assert sent[-1]=={"flushContext":{}}
    assert "".join(x["sendText"]["text"] for x in sent[1:-1])==text
    assert all(len(x["sendText"]["text"])<=2000 for x in sent[1:-1])
