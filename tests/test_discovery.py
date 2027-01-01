"""Discovery tests use isolated paths. No registry or live installation is required."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from hpr import discovery as d


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(d, "_fixed_drives", lambda: [])
    monkeypatch.setattr(d, "_known_documents", lambda: None)
    for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)", "USERPROFILE", "OneDrive",
                "OneDriveConsumer", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA"):
        monkeypatch.delenv(key, raising=False)
    registry = {}

    def fake(key, *names, user_only=False):
        for name in names:
            yield from registry.get((key, name), ())

    monkeypatch.setattr(d, "_registry", fake)
    return registry


def write(path: Path, text="") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def game_at(root: Path, movies="MOVIES") -> Path:
    write(root / d.GAME_EXE, "exe")
    for sub in ("DECALLIBRARY", "UI/LOADING", f"UI/{movies}"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root.resolve()


def manifest(library: Path, folder: str, app=d.APP_ID, extra=""):
    return write(library / "steamapps" / f"appmanifest_{d.APP_ID}.acf",
                 f'"AppState" {{ "AppId" "{app}" "InstallDir" "{folder}" {extra} }}')


def test_exact_steam_manifest_and_stale_registry(tmp_path, isolated):
    client = tmp_path / "Steam Client"
    library = tmp_path / "游戏库"
    game = game_at(library / "steamapps/common/重制赛车")
    isolated[r"SOFTWARE\Valve\Steam", "SteamPath"] = [str(client), str(client)]
    isolated[rf"{d._UNINSTALL}\Steam App {d.APP_ID}", "InstallLocation"] = [str(tmp_path / "old")]
    isolated[rf"SOFTWARE\EA Games\{d.TITLE}", "Install Dir"] = [str(game)]
    write(client / "steamapps/libraryfolders.vdf", '\ufeff"libraryfolders"\n{\n// newer format\n'
          '"0" {"path" ' + json.dumps(str(library), ensure_ascii=False) + ' "apps" {"1328660" "42"}}\n}')
    manifest(library, game.name, extra='"buildid" "101" "StateFlags" "4" "LastUpdated" "123" '
             '"InstalledDepots" {"foo" {"buildid" "other"}}')
    assert d.discover() == [game]
    build = d.game_build(game)
    assert (build["platform"], build["appid"], build["state"]) == ("Steam", d.APP_ID, 4)
    assert build["buildid"] == "101" and build["last_updated"] == 123
    assert build["exe_bytes"] == 3 and build["exe_mtime_ns"] > 0
    assert build["ea_version"] is None


def test_legacy_steam_client_library(tmp_path, isolated):
    client, library = tmp_path / "portable", tmp_path / "second"
    isolated[r"SOFTWARE\Valve\Steam", "SteamExe"] = [f'"{client / "steam.exe"}"']
    write(client / "config/libraryfolders.vdf", f'"LibraryFolders" {{ "1" "{library}" }}')
    game = game_at(library / "steamapps/common/Custom", "MOVIES_4K")
    manifest(library, game.name)
    assert d.discover() == [game]
    assert d.validate_install(game / d.GAME_EXE) == game


def test_fixed_drives_only_check_recognized_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(d, "_fixed_drives", lambda: [tmp_path])
    first = game_at(tmp_path / "SteamLibrary/steamapps/common" / d.TITLE)
    second = game_at(tmp_path / "EA Games" / d.TITLE)
    game_at(tmp_path / "Unrelated" / d.TITLE)
    assert d.discover() == [first, second]


@pytest.mark.parametrize("key,value", [
    (rf"SOFTWARE\EA Games\{d.TITLE}", "Install Dir"),
    (rf"{d._UNINSTALL}\{d._EA_GUID}", "InstallLocation"),
    (r"SOFTWARE\Origin Games\198281", "Install Dir")
])
def test_ea_install_and_version(tmp_path, isolated, key, value):
    game = game_at(tmp_path / "EA custom")
    isolated[key, value] = [str(game)]
    write(game / "__Installer/installerdata.xml",
          "<DiPManifest><buildMetaData><gameVersion version='1.0.0.23891'/></buildMetaData></DiPManifest>")
    assert d.discover() == [game]
    assert d.game_build(game)["ea_version"] == "1.0.0.23891"
    assert d.game_build(game)["platform"] == "EA"


def test_do_not_associate_foreign_manifest(tmp_path):
    library = tmp_path / "lib"
    game = game_at(library / "steamapps/common/This Game")
    manifest(library, "Another Game", extra='"buildid" "32"')
    assert d.game_build(game)["platform"] == "unknown"
    manifest(library, game.name, "100", '"buildid" "32"')
    write(game / "steam_appid.txt", d.APP_ID + "\r\n\0")
    info = d.game_build(game)
    assert info["platform"] == "Steam" and info["buildid"] is None
    manifest(library, game.name, extra='"buildid" "xx" "stateflags" "-1" "lastupdated" "unknown"')
    assert all(d.game_build(game)[key] is None for key in ("buildid", "state", "last_updated"))


@pytest.mark.parametrize("folder", ("", ".", "..", "../outside", "C:\\outside", "\\\\share\\remote"))
def test_reject_nonlocal_or_traversing_manifest_path(tmp_path, folder):
    manifest(tmp_path, folder)
    assert not d._manifest(tmp_path / "steamapps")


def test_malformed_metadata_does_not_break_detection(tmp_path, isolated):
    client = tmp_path / "Steam"
    game = game_at(client / "steamapps/common" / d.TITLE)
    isolated[r"SOFTWARE\Valve\Steam", "InstallPath"] = [str(client)]
    write(client / "steamapps/libraryfolders.vdf", '"libraryfolders" { "1" { "path" "oops"')
    write(client / "steamapps/appmanifest_1328660.acf", '"AppState" { "BuildID" {"x" "y"} }')
    xml = write(game / "__Installer/installerdata.xml", "<DiPManifest><")
    assert d.discover() == [game]
    assert d.game_build(game)["ea_version"] is None
    write(xml, '<!DOCTYPE bad><DiPManifest/>')
    assert d.game_build(game)["ea_version"] is None
    lib = write(tmp_path / "truncated.vdf", '"ok" "value" ' + "x" * 50)
    assert d._read(lib, 16) == ""


@pytest.mark.parametrize("name", ("backup/2027-01-01/game", "Backups/game", "快照/首次备份/game", "snapshot/game"))
def test_backup_not_an_install(tmp_path, isolated, name):
    game = game_at(tmp_path / name)
    isolated[rf"SOFTWARE\EA Games\{d.TITLE}", "Install Dir"] = [str(game)]
    with pytest.raises(ValueError, match="备份"):
        d.validate_install(game)
    assert d.discover() == []


def test_renamed_snapshot_and_alias(tmp_path, monkeypatch):
    copy = game_at(tmp_path / "archive" / "game")
    write(copy.parent / "verified.json", "{}")
    alias = tmp_path / "redirected"
    original = Path.resolve
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: copy if self == alias else original(self, strict=strict))
    with pytest.raises(ValueError, match="备份"):
        d.validate_install(copy)
    with pytest.raises(ValueError, match="备份"):
        d.validate_install(alias)


@pytest.mark.parametrize("missing", (d.GAME_EXE, "DECALLIBRARY", "UI/LOADING", "UI/MOVIES"))
def test_incomplete_install(tmp_path, missing):
    game = game_at(tmp_path / "Install")
    (game / missing).rename(game / "missing")
    with pytest.raises(ValueError):
        d.validate_install(game)


def test_reject_redirected_child_even_if_other_movie_folder_works(tmp_path, monkeypatch):
    game = game_at(tmp_path / "Install")
    (game / "UI/MOVIES_4K").mkdir()
    monkeypatch.setattr(d, "_linked", lambda p: p == game / "UI/MOVIES_4K")
    with pytest.raises(ValueError, match="链接"):
        d.validate_install(game)


def test_missing_profile_creates_nothing(tmp_path, monkeypatch):
    game = game_at(tmp_path / "Install")
    docs = tmp_path / "No Documents"
    monkeypatch.setattr(d, "_known_documents", lambda: docs)
    assert d.sources_for(game) == {"game": game}
    assert not docs.exists()


def test_redirected_and_prior_profiles_are_distinct(tmp_path, monkeypatch):
    game = game_at(tmp_path / "Install")
    prior = tmp_path / "home" / "Documents" / d.SAVE_PATH
    active = tmp_path / "drive" / "Documents" / d.SAVE_PATH
    monkeypatch.setattr(d, "_known_documents", lambda: prior.parent.parent)
    monkeypatch.setattr(d, "_fixed_drives", lambda: [tmp_path / "drive"])
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    for folder, ts in ((prior, 1_700_000_000), (active, 1_750_000_000)):
        file = write(folder / "config.NFS11Save", "settings")
        os.utime(file, (ts, ts))
    before = {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*")}
    assert d.sources_for(game) == {"game":game, "profile":active, "prior_profile":prior}
    assert before == {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*")}


def test_only_hpr_account_and_program_directories(tmp_path, monkeypatch, isolated):
    client = tmp_path / "client"
    isolated[r"SOFTWARE\Valve\Steam", "InstallPath"] = [str(client)]
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "data"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    game = game_at(client / "steamapps/common" / d.TITLE)
    folders = {
        "steam_screens": client / "userdata/101/760/remote" / d.APP_ID,
        "steam_screens_2": client / "userdata/202/760/remote" / d.APP_ID,
        "steam_app": client / "userdata/101" / d.APP_ID,
        "local_config": tmp_path / "local" / d.SAVE_PATH,
        "origin_local": tmp_path / "data/Origin/LocalContent" / d.TITLE,
    }
    for folder in (*folders.values(), client / "userdata/101/760/remote/OTHER",
                   client / "userdata/any/760/remote" / d.APP_ID):
        folder.mkdir(parents=True)
    sources = d.sources_for(game)
    assert sources == {"game":game, **folders}
    assert all(key.isidentifier() and value.is_dir() for key,value in sources.items())


def test_save_metadata_outranks_an_older_redirected_configuration(tmp_path, monkeypatch, isolated):
    game = game_at(tmp_path / "Install")
    saved = tmp_path / "local" / "Documents" / d.SAVE_PATH
    stale = tmp_path / "redirected" / d.SAVE_PATH
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "local"))
    isolated[r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders", "Personal"] = [
        str(tmp_path / "redirected")]
    old = write(stale / "config.NFS11Save")
    os.utime(old, (1_700_000_000, 1_700_000_000))
    write(saved / "Save/Default/123.NFS11Save")
    assert d.sources_for(game) == {"game":game, "profile":saved, "prior_profile":stale}


def test_optional_data_never_overlaps_an_existing_source(tmp_path, monkeypatch):
    game = game_at(tmp_path / "Install")
    monkeypatch.setenv("USERPROFILE", str(game))
    (game / "Documents" / d.SAVE_PATH).mkdir(parents=True)
    assert d.sources_for(game) == {"game":game}


def test_registrations_without_installed_game_are_not_returned(tmp_path, isolated):
    isolated[rf"{d._UNINSTALL}\Steam App {d.APP_ID}", "InstallLocation"] = [
        str(tmp_path / "Missing"), "relative", r"\\network\share\game", "", "\0"]
    assert d.discover() == []
