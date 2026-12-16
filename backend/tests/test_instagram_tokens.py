"""Instagram token discovery must not confuse a Facebook profile with an IG account."""
import pytest

from backend.services import social_publishing as sp


class FakeResponse:
    def __init__(self, status_code, data):
        self.status_code = status_code
        self._data = data
        self.is_success = 200 <= status_code < 300

    def json(self):
        return self._data


class FakeClient:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def _reply(self, url):
        self.calls.append(url)
        if "me/accounts" in url:
            return self.routes.get("pages", FakeResponse(404, {}))
        if "graph.instagram.com" in url and url.rstrip("/").endswith("/me"):
            return self.routes.get("ig_me", FakeResponse(404, {}))
        if "17841400000000000" in url:
            return self.routes.get("profile", FakeResponse(404, {}))
        return FakeResponse(404, {})

    async def get(self, url, params=None):
        return self._reply(url)


def _install(monkeypatch, routes):
    client = FakeClient(routes)
    monkeypatch.setattr(sp.httpx, "AsyncClient", lambda **kwargs: client)
    return client


@pytest.mark.asyncio
async def test_facebook_token_discovers_page_linked_account(monkeypatch):
    _install(monkeypatch, {
        "pages": FakeResponse(200, {"data": [{"instagram_business_account": {"id": "17841400000000000"}}]}),
        "profile": FakeResponse(200, {"id": "17841400000000000", "username": "creator",
                                      "followers_count": 1234, "media_count": 8}),
    })
    info = await sp.fetch_instagram_account_info(access_token="fb-token")
    assert info["platform_account_id"] == "17841400000000000"
    assert info["account_handle"] == "@creator"
    assert info["extra_metadata"] == {"auth": "facebook"}


@pytest.mark.asyncio
async def test_facebook_profile_without_ig_account_is_rejected(monkeypatch):
    _install(monkeypatch, {"pages": FakeResponse(200, {"data": []})})
    with pytest.raises(ValueError, match="No Instagram professional account"):
        await sp.fetch_instagram_account_info(access_token="personal-fb-token")


@pytest.mark.asyncio
async def test_instagram_login_token_uses_instagram_host(monkeypatch):
    _install(monkeypatch, {
        "pages": FakeResponse(400, {"error": {"message": "Invalid token"}}),
        "ig_me": FakeResponse(200, {"user_id": "17841400000000000", "username": "igcreator",
                                    "followers_count": 99, "media_count": 3}),
    })
    info = await sp.fetch_instagram_account_info(access_token="ig-token")
    assert info["platform_account_id"] == "17841400000000000"
    assert info["account_handle"] == "@igcreator"
    assert info["extra_metadata"] == {"auth": "instagram_login"}


def test_graph_host_follows_token_kind():
    class Account:
        def __init__(self, auth):
            self.extra_metadata = {"auth": auth} if auth else None

    assert sp._instagram_graph_base(Account("instagram_login")).startswith("https://graph.instagram.com/")
    assert sp._instagram_graph_base(Account(None)) == sp.META_GRAPH_BASE
