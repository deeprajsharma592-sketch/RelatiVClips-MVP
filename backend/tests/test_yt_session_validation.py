"""Offline tests for scripts.yt_session_validation.

Every fixture is synthetic. Nothing here reads real cookies, starts a browser,
or touches the network.
"""

from __future__ import annotations

from typing import Any

import pytest

from scripts.yt_session_validation import (
    PRIMARY_AUTH_COOKIES,
    RECOGNIZED_AUTH_COOKIES,
    SIGNING_AUTH_COOKIES,
    auth_names,
    valid_auth,
    valid_domain,
)

FUTURE = 4102444800  # 2100-01-01, comfortably unexpired
PAST = 1  # 1970-01-01, always expired


def cookie(cookie_name: str, **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "name": cookie_name,
        "value": f"{cookie_name}-synthetic-value",
        "domain": ".youtube.com",
        "expires": FUTURE,
        "path": "/",
    }
    data.update(overrides)
    return data


def base_bundle() -> list[dict[str, Any]]:
    """A bundle with four recognized names, a primary and a signing cookie."""

    return [
        cookie("SID"),
        cookie("SAPISID", domain="youtube.com"),
        cookie("HSID", domain="www.youtube.com"),
        cookie("SSID"),
    ]


def base_names() -> set[str]:
    return {"SID", "SAPISID", "HSID", "SSID"}


def test_valid_bundle_is_accepted() -> None:
    assert valid_auth(base_bundle()) is True
    assert auth_names(base_bundle()) == base_names()


def test_tuple_and_generator_inputs_are_supported() -> None:
    assert valid_auth(tuple(base_bundle())) is True
    assert valid_auth(iter(base_bundle())) is True
    assert auth_names(iter(base_bundle())) == base_names()


@pytest.mark.parametrize(
    "domain",
    [
        "youtube.com",
        ".youtube.com",
        "www.youtube.com",
    ],
)
def test_valid_domain_accepts_youtube_scopes(domain: str) -> None:
    assert valid_domain(domain) is True


@pytest.mark.parametrize(
    "domain",
    [
        "",
        "   ",
        "m.youtube.com",
        "music.youtube.com",
        "youtube.co",
        ".youtube.co",
        "youtube.com.evil.com",
        ".youtube.com.evil.com",
        "evil-youtube.com",
        "www.youtube.com.",
        "youtube.com:443",
        "https://www.youtube.com",
        "www.YouTube.com",
        "  .YOUTUBE.COM  ",
        " youtube.com",
        None,
        123,
        b".youtube.com",
        [".youtube.com"],
    ],
)
def test_valid_domain_rejects_other_domains(domain: Any) -> None:
    assert valid_domain(domain) is False


@pytest.mark.parametrize("primary", sorted(PRIMARY_AUTH_COOKIES))
def test_each_primary_cookie_satisfies_requirement(primary: str) -> None:
    bundle = [cookie(primary), cookie("SAPISID"), cookie("HSID"), cookie("SSID")]
    assert valid_auth(bundle) is True


@pytest.mark.parametrize("signing", sorted(SIGNING_AUTH_COOKIES))
def test_each_signing_cookie_satisfies_requirement(signing: str) -> None:
    bundle = [cookie("SID"), cookie(signing), cookie("HSID"), cookie("SSID")]
    assert valid_auth(bundle) is True


def test_requires_at_least_four_distinct_recognized_names() -> None:
    three = [cookie("SID"), cookie("SAPISID"), cookie("HSID")]
    assert valid_auth(three) is False
    assert auth_names(three) == {"SID", "SAPISID", "HSID"}

    four = [*three, cookie("SSID")]
    assert valid_auth(four) is True


def test_requires_a_primary_cookie() -> None:
    four_without_primary = [
        cookie("SAPISID"),
        cookie("HSID"),
        cookie("SSID"),
        cookie("APISID"),
    ]
    assert valid_auth(four_without_primary) is False

    assert valid_auth([*four_without_primary, cookie("__Secure-1PSID")]) is True


def test_requires_a_signing_cookie() -> None:
    four_without_signing = [
        cookie("SID"),
        cookie("HSID"),
        cookie("SSID"),
        cookie("LOGIN_INFO"),
    ]
    assert valid_auth(four_without_signing) is False

    assert valid_auth([*four_without_signing, cookie("__Secure-3PAPISID")]) is True


def test_all_recognized_names_still_pass() -> None:
    bundle = [cookie(name) for name in sorted(RECOGNIZED_AUTH_COOKIES)]
    assert valid_auth(bundle) is True
    assert auth_names(bundle) == set(RECOGNIZED_AUTH_COOKIES)


def test_duplicate_names_count_once() -> None:
    bundle = [cookie("SID"), cookie("SID"), cookie("SAPISID"), cookie("HSID")]
    assert valid_auth(bundle) is False
    assert auth_names(bundle) == {"SID", "SAPISID", "HSID"}

    assert valid_auth([*bundle, cookie("SSID")]) is True


def test_session_cookies_are_accepted() -> None:
    bundle = [cookie(name, expires=-1) for name in sorted(base_names())]
    assert valid_auth(bundle) is True
    assert auth_names(bundle) == base_names()


def test_float_session_expiry_is_accepted() -> None:
    assert valid_auth([cookie(name, expires=-1.0) for name in base_names()]) is True


def test_expired_cookie_does_not_count() -> None:
    bundle = [
        cookie("SID", expires=PAST),
        cookie("SAPISID"),
        cookie("HSID"),
        cookie("SSID"),
    ]
    assert valid_auth(bundle) is False
    assert auth_names(bundle) == {"SAPISID", "HSID", "SSID"}

    assert valid_auth([*bundle, cookie("__Secure-3PSID")]) is True


@pytest.mark.parametrize("expires", [0, -2, -100, PAST])
def test_non_positive_non_session_expiry_is_expired(expires: int) -> None:
    bundle = [cookie("SID", expires=expires), *base_bundle()[1:]]
    assert valid_auth(bundle) is False
    assert "SID" not in auth_names(bundle)


@pytest.mark.parametrize(
    "path", ["", "/watch", "watch", "/feed/subscriptions", "/ /", " / "]
)
def test_non_root_path_is_rejected(path: str) -> None:
    bundle = [cookie("SID", path=path), *base_bundle()[1:]]
    assert valid_auth(bundle) is False
    assert "SID" not in auth_names(bundle)


@pytest.mark.parametrize("value", ["", "   ", "\t\n"])
def test_empty_or_whitespace_value_is_rejected(value: str) -> None:
    bundle = [cookie("SID", value=value), *base_bundle()[1:]]
    assert valid_auth(bundle) is False
    assert "SID" not in auth_names(bundle)


def test_non_empty_padded_value_is_accepted() -> None:
    bundle = [cookie("SID", value=" token "), *base_bundle()[1:]]
    assert valid_auth(bundle) is True


def test_non_youtube_cookie_does_not_count() -> None:
    bundle = [
        cookie("SID", domain=".google.com"),
        cookie("SAPISID"),
        cookie("HSID"),
        cookie("SSID"),
    ]
    assert valid_auth(bundle) is False
    assert auth_names(bundle) == {"SAPISID", "HSID", "SSID"}


def test_extra_google_cookies_do_not_invalidate_a_valid_youtube_bundle() -> None:
    bundle = [
        *base_bundle(),
        cookie("SID", domain=".google.com"),
        cookie("SAPISID", domain="accounts.google.com"),
    ]
    assert valid_auth(bundle) is True
    assert auth_names(bundle) == base_names()


def test_unknown_cookie_names_are_ignored() -> None:
    bundle = [
        *base_bundle(),
        cookie("PREF"),
        cookie("VISITOR_INFO1_LIVE"),
        cookie("YSC"),
    ]
    assert valid_auth(bundle) is True
    assert auth_names(bundle) == base_names()


def test_only_non_youtube_cookies_is_not_auth() -> None:
    bundle = [
        cookie(name, domain=".google.com")
        for name in sorted(RECOGNIZED_AUTH_COOKIES)
    ]
    assert valid_auth(bundle) is False
    assert auth_names(bundle) == set()


MALFORMED_ENTRIES = [
    None,
    "SID",
    42,
    3.5,
    [],
    {},
    {"value": "v", "domain": ".youtube.com", "expires": FUTURE, "path": "/"},
    {"name": "SID", "domain": ".youtube.com", "expires": FUTURE, "path": "/"},
    {"name": "SID", "value": "v", "expires": FUTURE, "path": "/"},
    {"name": "SID", "value": "v", "domain": ".youtube.com", "path": "/"},
    {"name": "SID", "value": "v", "domain": ".youtube.com", "expires": FUTURE},
    cookie("SID", name=None),
    cookie("SID", name=""),
    cookie("SID", name=123),
    cookie("SID", value=None),
    cookie("SID", value=b"bytes"),
    cookie("SID", domain=None),
    cookie("SID", domain=123),
    cookie("SID", expires="4102444800"),
    cookie("SID", expires=None),
    cookie("SID", expires=True),
    cookie("SID", expires=False),
    cookie("SID", expires=float("nan")),
    cookie("SID", expires=float("inf")),
    cookie("SID", expires=float("-inf")),
    cookie("SID", path=None),
    cookie("SID", path=123),
]


@pytest.mark.parametrize("bad_entry", MALFORMED_ENTRIES)
def test_malformed_entry_fails_closed(bad_entry: Any) -> None:
    assert valid_auth([*base_bundle(), bad_entry]) is False


@pytest.mark.parametrize("bad_entry", MALFORMED_ENTRIES[:6])
def test_auth_names_ignores_malformed_entries(bad_entry: Any) -> None:
    assert auth_names([*base_bundle(), bad_entry]) == base_names()


def test_malformed_entry_before_valid_entries_still_fails_closed() -> None:
    assert valid_auth([{"name": "SID"}, *base_bundle()]) is False


@pytest.mark.parametrize("cookies", [None, 42, "", "abc", [], (), {}])
def test_invalid_containers_fail_closed(cookies: Any) -> None:
    assert valid_auth(cookies) is False
    assert auth_names(cookies) == set()


def test_single_cookie_dict_is_not_a_bundle() -> None:
    single = cookie("SID")
    assert valid_auth(single) is False
    assert auth_names(single) == set()


def test_broken_iterable_fails_closed() -> None:
    class Broken:
        def __iter__(self):
            raise ValueError("boom")

    assert valid_auth(Broken()) is False
    assert auth_names(Broken()) == set()


def test_helpers_do_not_mutate_input() -> None:
    bundle = base_bundle()
    snapshot = [dict(entry) for entry in bundle]
    valid_auth(bundle)
    auth_names(bundle)
    assert bundle == snapshot
