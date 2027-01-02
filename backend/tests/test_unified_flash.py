import io
import json
import urllib.error

import pytest

from backend.pipeline.unified_edit import director as d


@pytest.mark.parametrize("codes,expected", [
    ([200], "1214"), ([503, 503, 200], "1017"), ([503, 503, 503], None),
    ([400], None), ([401], None), ([402], None), ([429], None),
])
def test_flash_gateway(monkeypatch, codes, expected):
    calls = []
    def send(req, timeout):
        if req.full_url.endswith("/models"):
            return io.BytesIO(json.dumps({"data": [{"id": m} for m in d.DEFAULT_AUTHORIZED_MODELS]}).encode())
        calls.append(json.loads(req.data)["model"][-4:])
        code = codes[len(calls)-1]
        if code != 200:
            raise urllib.error.HTTPError(req.full_url, code, "", {}, None)
        return io.BytesIO(b'{"choices":[{"message":{"content":"{}"}}]}')

    monkeypatch.setattr(d.urllib.request, "urlopen", send)
    monkeypatch.setattr(d.time, "sleep", lambda _: None)
    ledger = d.ExportCostLedger(job_id="test")
    def run():
        return d._call_flash("test", d.UnifiedDirectorConfig(api_key="test"), ledger)
    if expected:
        result = run()
        assert result.model.endswith(expected)
        assert result.transport_retries == len(codes)-1
    else:
        with pytest.raises(d.ProviderFailure):
            run()
    assert calls == ["1214", "1214", "1017"][:len(codes)]


def test_budget_error_wrapped_as_service_outage(monkeypatch):
    calls = []
    def send(req, timeout):
        calls.append(req)
        raise urllib.error.HTTPError(req.full_url, 503, "", {}, io.BytesIO(b'{"error":"insufficient credits"}'))
    monkeypatch.setattr(d.urllib.request, "urlopen", send)
    with pytest.raises(d.ProviderFailure):
        d._call_flash("test", d.UnifiedDirectorConfig(api_key="test"), d.ExportCostLedger(job_id="budget"))
    assert len(calls) == 1
