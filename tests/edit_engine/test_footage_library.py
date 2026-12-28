"""Footage manifest cache, path-root guard and rights gate tests."""

from __future__ import annotations

import json

import pytest

from backend.services.footage_library import (
    ALLOW_UNCONFIRMED_ENV,
    DEFAULT_LICENSE_NOTE,
    FootageLibraryError,
    FootagePathError,
    confirm_rights,
    dumps_manifest,
    env_allow_unconfirmed,
    filter_usable,
    get_asset,
    list_assets,
    load_manifest,
    make_asset_id,
    register_asset,
    usable_in_render,
    validate_asset_path,
)


def _make_file(path, payload=b"fake-media-bytes"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


@pytest.fixture
def base(tmp_path):
    root = tmp_path / "repo"
    (root / "temp").mkdir(parents=True)
    (root / "uploads").mkdir(parents=True)
    (root / "outputs").mkdir(parents=True)
    return root


def test_register_list_load_manifest(base):
    clip = _make_file(base / "temp" / "monid_footage" / "clips" / "owned_2_5.mp4")
    manifest_path = base / "temp" / "monid_footage" / "manifest.json"

    asset = register_asset(
        manifest_path,
        source_url="https://www.youtube.com/watch?v=jNQXAC9IVRw",
        provider="local_authorized",
        endpoint="local_authorized:ffmpeg_clip",
        attribution="Caller-provided authorized source: owned.mp4",
        local_path=clip,
        t0=2.0,
        t1=5.0,
        kind="clip",
        base_dir=base,
        sha256="a" * 64,
        fetched_at="2026-12-28T00:00:00Z",
        updated_at="2026-12-28T00:00:00Z",
        title="Owned test clip",
    )

    assert asset["asset_id"].startswith("ft_")
    assert asset["local_path"] == "temp/monid_footage/clips/owned_2_5.mp4"
    assert asset["t0"] == 2.0 and asset["t1"] == 5.0
    assert asset["license_note"] == DEFAULT_LICENSE_NOTE
    assert asset["rights_confirmed"] is False
    assert asset["size_bytes"] == len(b"fake-media-bytes")
    assert asset["attribution"] == "Caller-provided authorized source: owned.mp4"

    loaded = load_manifest(manifest_path)
    assert loaded["schema_version"] == 1
    assert loaded["assets"] == [asset]
    assert list_assets(manifest_path) == [asset]
    assert get_asset(manifest_path, asset["asset_id"]) == asset
    assert get_asset(loaded, asset["asset_id"]) == asset
    assert get_asset(manifest_path, "missing") is None

    # registering the same identity upserts instead of duplicating
    register_asset(
        manifest_path,
        source_url="https://www.youtube.com/watch?v=jNQXAC9IVRw",
        provider="local_authorized",
        endpoint="local_authorized:ffmpeg_clip",
        attribution="Caller-provided authorized source: owned.mp4",
        local_path=clip,
        t0=2.0,
        t1=5.0,
        kind="clip",
        base_dir=base,
        sha256="b" * 64,
        fetched_at="2026-12-28T00:00:00Z",
    )
    rows = list_assets(manifest_path)
    assert len(rows) == 1
    assert rows[0]["sha256"] == "b" * 64


def test_register_accepts_all_three_default_roots(base):
    manifest_path = base / "temp" / "manifest.json"
    ids = set()
    for root_name in ("temp", "uploads", "outputs"):
        path = _make_file(base / root_name / "media.bin", root_name.encode())
        asset = register_asset(
            manifest_path,
            source_url=f"https://www.youtube.com/watch?v=video{root_name}",
            provider="sft",
            endpoint="/free/youtube/video",
            attribution="YouTube — channel — title",
            local_path=path,
            kind="thumbnail",
            base_dir=base,
            fetched_at="2026-12-28T00:00:00Z",
        )
        assert asset["local_path"] == f"{root_name}/media.bin"
        ids.add(asset["asset_id"])
    assert len(ids) == 3
    assert len(list_assets(manifest_path)) == 3


def test_path_root_guard_rejects_outside_paths(base, tmp_path):
    outside = _make_file(tmp_path / "outside" / "clip.mp4")

    for bad in (
        str(outside),
        outside,
        "../outside/clip.mp4",
        "temp/../../outside/clip.mp4",
        str(base / "temp" / ".." / ".." / "outside" / "clip.mp4"),
        base,
        base / "temp",
        "",
        "temp/bad\x00name.mp4",
    ):
        with pytest.raises(FootagePathError):
            validate_asset_path(bad, base_dir=base)

    # Scripts/docs at repo root are not allowed media roots.
    with pytest.raises(FootagePathError):
        validate_asset_path(base / "scripts" / "clip.mp4", base_dir=base)

    # Symlink inside an allowed root must not redirect outside it.
    link = base / "temp" / "escape_link"
    link.symlink_to(outside.parent, target_is_directory=True)
    with pytest.raises(FootagePathError):
        validate_asset_path("temp/escape_link/clip.mp4", base_dir=base)

    # Existing file check and allowed path resolution.
    good = _make_file(base / "outputs" / "good.mp4")
    assert validate_asset_path("outputs/good.mp4", base_dir=base, must_exist=True) == good.resolve()
    with pytest.raises(FootagePathError):
        validate_asset_path("outputs/missing.mp4", base_dir=base, must_exist=True)

    # register_asset enforces the same guard before writing anything.
    manifest_path = base / "temp" / "manifest.json"
    with pytest.raises(FootagePathError):
        register_asset(
            manifest_path,
            source_url="https://www.youtube.com/watch?v=bad",
            provider="sft",
            endpoint="/free/youtube/video",
            attribution="x",
            local_path=outside,
            base_dir=base,
        )
    assert not manifest_path.exists()

    # Explicit extra roots are honoured only when passed.
    asset = register_asset(
        manifest_path,
        source_url="https://www.youtube.com/watch?v=extra",
        provider="sft",
        endpoint="/free/youtube/video",
        attribution="x",
        local_path=outside,
        base_dir=base,
        allowed_roots=[outside.parent],
    )
    assert asset["local_path"] == str(outside.resolve())


def test_rights_gate_blocks_unconfirmed_by_default(base, monkeypatch):
    monkeypatch.delenv(ALLOW_UNCONFIRMED_ENV, raising=False)
    thumb = _make_file(base / "temp" / "thumb.jpg", b"jpg")
    manifest_path = base / "temp" / "manifest.json"
    asset = register_asset(
        manifest_path,
        source_url="https://www.youtube.com/watch?v=jNQXAC9IVRw",
        provider="sft",
        endpoint="/free/youtube/video",
        attribution="YouTube — jawed — Me at the zoo",
        local_path=thumb,
        kind="thumbnail",
        base_dir=base,
        fetched_at="2026-12-28T00:00:00Z",
    )
    assert asset["rights_confirmed"] is False
    assert usable_in_render(asset) is False
    assert usable_in_render(asset, allow_unconfirmed=False) is False
    assert usable_in_render(asset, allow_unconfirmed=True) is True
    assert usable_in_render(None) is False
    assert usable_in_render({}) is False
    assert usable_in_render({"rights_confirmed": True}) is False  # no local path
    assert filter_usable([asset]) == []
    assert filter_usable([asset], allow_unconfirmed=True) == [asset]

    # Explicit env opt-in is honoured; falsy/absent values are not.
    assert env_allow_unconfirmed({}) is False
    monkeypatch.setenv(ALLOW_UNCONFIRMED_ENV, "1")
    assert env_allow_unconfirmed() is True
    assert usable_in_render(asset) is True
    monkeypatch.setenv(ALLOW_UNCONFIRMED_ENV, "0")
    assert usable_in_render(asset) is False

    # Human confirmation flips the gate persistently in the manifest.
    confirmed = confirm_rights(
        manifest_path,
        asset["asset_id"],
        confirmed=True,
        confirmed_by="creator@example.com",
        confirmed_at="2026-12-28T01:00:00Z",
    )
    assert confirmed["rights_confirmed"] is True
    assert confirmed["rights_confirmed_by"] == "creator@example.com"
    assert confirmed["rights_confirmed_at"] == "2026-12-28T01:00:00Z"
    assert usable_in_render(confirmed) is True
    assert usable_in_render(list_assets(manifest_path)[0]) is True

    # Revoking confirmation blocks again, even if someone asks nicely in data.
    revoked = confirm_rights(
        manifest_path,
        asset["asset_id"],
        confirmed=False,
        confirmed_at="2026-12-28T02:00:00Z",
    )
    assert revoked["rights_confirmed"] is False
    assert usable_in_render(revoked) is False
    assert usable_in_render({"local_path": "temp/x.mp4", "rights_confirmed": "yes"}) is False

    with pytest.raises(FootageLibraryError):
        confirm_rights(manifest_path, "ft_does_not_exist")


def test_deterministic_json(base, tmp_path):
    fetched = "2026-12-28T00:00:00Z"
    updated = "2026-12-28T00:05:00Z"

    def build(root):
        _make_file(root / "temp" / "b.jpg", b"bb")
        _make_file(root / "outputs" / "a.mp4", b"aaaa")
        manifest_path = root / "temp" / "manifest.json"
        register_asset(
            manifest_path,
            source_url="https://www.youtube.com/watch?v=bbbbbbbbbbb",
            provider="sft",
            endpoint="/free/youtube/video",
            attribution="YouTube — channel — B",
            local_path=root / "temp" / "b.jpg",
            kind="thumbnail",
            base_dir=root,
            fetched_at=fetched,
            updated_at=updated,
        )
        register_asset(
            manifest_path,
            source_url="https://www.youtube.com/watch?v=aaaaaaaaaaa",
            provider="local_authorized",
            endpoint="local_authorized:ffmpeg_clip",
            attribution="Caller-provided authorized source: a.mp4",
            local_path=root / "outputs" / "a.mp4",
            t0=0.0,
            t1=2.5,
            kind="clip",
            base_dir=root,
            fetched_at=fetched,
            updated_at=updated,
        )
        return manifest_path

    first = build(base)
    second = build(tmp_path / "other_repo")
    first_text = first.read_text(encoding="utf-8")
    second_text = second.read_text(encoding="utf-8")

    assert first_text == second_text
    assert first_text.endswith("\n")
    assert json.loads(first_text) == json.loads(second_text)
    # Keys are sorted recursively, assets ordered by asset_id.
    parsed = json.loads(first_text)
    asset_ids = [row["asset_id"] for row in parsed["assets"]]
    assert asset_ids == sorted(asset_ids)
    first_asset = parsed["assets"][0]
    assert list(first_asset.keys()) == sorted(first_asset.keys())

    # Re-saving the same manifest is byte-identical; the stored file already
    # equals dumps_manifest output.
    manifest = load_manifest(first)
    assert first_text == dumps_manifest(manifest)

    # make_asset_id is stable and identity-sensitive.
    assert make_asset_id("https://youtu.be/x", "clip", 0, 2.5) == make_asset_id(
        "https://youtu.be/x", "clip", 0.0, 2.5
    )
    assert make_asset_id("https://youtu.be/x", "clip", 0, 2.5) != make_asset_id(
        "https://youtu.be/x", "clip", 0, 3.0
    )
    assert make_asset_id("https://youtu.be/x", "thumbnail") != make_asset_id(
        "https://youtu.be/x", "clip"
    )
