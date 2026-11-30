from types import SimpleNamespace
from backend.services.download_tokens import backend_public_base


def test_frontend_forwarded_host_is_not_a_media_origin(monkeypatch):
    monkeypatch.delenv("PUBLIC_BACKEND_URL", raising=False)
    request = SimpleNamespace(headers={"x-forwarded-host": "relativclips.com"})
    assert backend_public_base(request) == ""


def test_explicit_media_origin(monkeypatch):
    monkeypatch.setenv("PUBLIC_BACKEND_URL", "https://media.example.com/")
    assert backend_public_base(SimpleNamespace(headers={})) == "https://media.example.com"
