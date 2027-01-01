"""Isolated collision diagnostics. No installation, account or game bundle required."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess

import pytest

from hpr import overrides


INDEX = Path(__file__).resolve().parents[1] / "RESOURCE_MAP"
IMAGE = "UI/LOADING/1259204.BNDL"
CHALLENGES = "GAMELOGIC/CHALLENGEINSTANCES.BNDL"
EMPTY = dict(files=[], warnings=[], event_map=False, layouts=False, uncertain=False)


def put(root, relative):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"fixture")
    return path


def pair(root, relative):
    put(root, relative)
    return put(root / "UpDate", relative.lower())


def test_missing_empty_irrelevant_and_unpaired(tmp_path):
    assert overrides.inspect(tmp_path) == EMPTY
    put(tmp_path, IMAGE)
    assert overrides.inspect(tmp_path) == EMPTY
    (tmp_path / "UpDate").mkdir()
    assert overrides.inspect(tmp_path) == EMPTY
    for item in ("UI/LOADING/1259204.BNDL.off", "UI/LOADING/cloud.BNDL",
                 "UI/LOADING/sub/1.BNDL", "UI/MOVIES/asset.BIK", "UI/MOVIES_4K/123.SPS",
                 "GAMELOGIC/unrelated.BNDL", "UI/SCREENS/unrelated.BNDL",
                 "UI/LANGUAGE/0019.BNDL", "UI/LAYOUTS/123.BNDL",
                 "DECALLIBRARY/TEX_123_DL.BIN", "mods/" + IMAGE, "docs/private.txt"):
        pair(tmp_path, item)
    put(tmp_path / "UpDate", CHALLENGES)
    put(tmp_path / "UpDate", "UI/LOADING/123.BNDL")
    assert overrides.inspect(tmp_path) == EMPTY


def test_read_only_pairs_sorted_and_not_cached(tmp_path, monkeypatch):
    names = [IMAGE, "UI/MOVIES/1254891.BIK", "UI/MOVIES_4K/1254891.BIK",
             "UI/MOVIES/275140.SPS", "DECALLIBRARY/TEX_1285535_1285536_DL.BIN",
             "DECALLIBRARY/ICO_X_1.BIN", "DECALLIBRARY/CAT_1.BIN",
             "UI/SCREENS/MAIN_MENU.BNDL"]
    paths = [pair(tmp_path, name) for name in names]
    with monkeypatch.context() as m:
        m.setattr(Path, "open", lambda *a, **k: pytest.fail("payload access"))
        m.setattr(Path, "resolve", lambda *a, **k: pytest.fail("link resolution"))
        result = overrides.inspect(tmp_path)
    assert result["files"] == sorted(names)
    assert not result["event_map"] and not result["layouts"] and not result["uncertain"]
    assert len(result["warnings"]) == 1 and "读取顺序未核实" in result["warnings"][0]
    assert str(tmp_path) not in str(result)
    assert all(p.read_bytes() == b"fixture" for p in paths)
    paths[0].unlink()
    (tmp_path / names[1]).unlink()
    assert overrides.inspect(tmp_path)["files"] == sorted(names[2:])


@pytest.mark.parametrize("item", sorted(overrides._EVENT))
def test_one_event_dependency_is_enough(tmp_path, item):
    pair(tmp_path, item)
    result = overrides.inspect(tmp_path)
    assert result["files"] == [item] and result["event_map"]
    assert result["layouts"] == (item in overrides._LAYOUTS)
    assert result["warnings"] and not result["uncertain"]


@pytest.mark.parametrize("item", sorted(overrides._LAYOUTS))
def test_visual_reference_is_distinct_from_event_map(tmp_path, item):
    upload = put(tmp_path / "UpDate", item.lower())
    assert overrides.inspect(tmp_path) == EMPTY
    put(tmp_path, item)
    info = overrides.inspect(tmp_path)
    assert info["files"] == [item] and info["layouts"]
    assert not info["uncertain"] and info["event_map"] == (item in overrides._EVENT)
    assert any("遮挡" in notice for notice in info["warnings"])
    upload.unlink()
    assert overrides.inspect(tmp_path) == EMPTY


def test_runtime_list_covers_bundled_indices():
    events = json.loads((INDEX / "events.json").read_bytes())
    videos = json.loads((INDEX / "videos.json").read_bytes())
    guides = json.loads((INDEX / "guides.json").read_bytes())
    assert set(events["source_sha256"]) <= overrides._EVENT
    assert set(overrides._LAYOUTS) == {
        f"UI/LAYOUTS/{i}.BNDL" for i in set(guides["layouts"]) | {"1254268"}}
    assert {row["path"].upper() for row in videos["screens"].values()} == overrides._SCREENS
    assert all(overrides._RESOURCE.fullmatch(row["path"].upper()) for row in videos["sps"].values())


@pytest.mark.parametrize("bad", ["UpDate", "UpDate/ui/loading", "UI/LOADING"])
def test_permission_failure_preserves_independent_pairs(tmp_path, monkeypatch, bad):
    pair(tmp_path, IMAGE)
    pair(tmp_path, CHALLENGES)
    original = os.scandir

    def restricted(path):
        if path == tmp_path / bad:
            raise PermissionError("sensitive absolute path omitted")
        return original(path)

    with monkeypatch.context() as m:
        m.setattr(os, "scandir", restricted)
        info = overrides.inspect(tmp_path)
    assert info["uncertain"] and info["warnings"]
    assert "sensitive" not in str(info)
    assert info["files"] == ([] if bad == "UpDate" else [CHALLENGES])
    assert info["event_map"] == bool(info["files"])


@pytest.mark.parametrize("where", ["base", "update"])
def test_hardlink_is_not_a_confirmed_pair(tmp_path, where):
    candidate = pair(tmp_path, IMAGE)
    (tmp_path / "copy").hardlink_to(candidate if where == "update" else tmp_path / IMAGE)
    info = overrides.inspect(tmp_path)
    assert info["uncertain"] and info["warnings"] and not info["files"]


def redirect(link, target):
    if os.name == "nt":
        # Scoped NTFS junctions need no developer mode or system privilege.
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                        "$ErrorActionPreference='Stop'; New-Item -ItemType Junction "
                        "-Path $env:HPR_TEST_LINK -Target $env:HPR_TEST_TARGET | Out-Null"],
                       env=dict(os.environ, HPR_TEST_LINK=str(link), HPR_TEST_TARGET=str(target)),
                       check=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        link.symlink_to(target, target_is_directory=True)


@pytest.mark.parametrize("where", ["update", "update/UI", "UI", "game", "ancestor", "unrelated"])
def test_never_scans_redirected_folders(tmp_path, monkeypatch, where):
    folder = tmp_path / "physical"
    folder.mkdir()
    game = tmp_path / "test" / "game"
    game.parent.mkdir()
    if where == "ancestor":
        game = tmp_path / "redirected" / "game"
        link = game.parent
        pair(folder / "game", IMAGE)
    elif where == "game":
        link = game
        pair(folder, IMAGE)
    elif where == "unrelated":
        pair(game, IMAGE)
        link = game / "UpDate" / "other"
    else:
        link = game / where
        link.parent.mkdir(parents=True, exist_ok=True)
        put(folder, IMAGE if where == "update" else "LOADING/1259204.BNDL")
        put(game / "update" if where == "UI" else game, IMAGE)
    redirect(link, folder)
    original = os.scandir

    def guard(path):
        assert path != link and link not in path.parents
        return original(path)

    try:
        with monkeypatch.context() as m:
            m.setattr(os, "scandir", guard)
            info = overrides.inspect(game)
        if where == "unrelated":
            assert not info["uncertain"] and info["files"] == [IMAGE]
        else:
            assert info["uncertain"] and info["warnings"] and not info["files"]
    finally:
        link.rmdir() if os.name == "nt" else link.unlink()


def test_malformed_inputs_not_silently_clean(tmp_path):
    missing = tmp_path / "NoGame"
    assert overrides.inspect(missing)["uncertain"] and not missing.exists()
    put(tmp_path, "update")
    assert overrides.inspect(tmp_path)["uncertain"]
