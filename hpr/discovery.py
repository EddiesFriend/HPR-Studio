"""Read-only discovery of local Hot Pursuit Remastered installs and takeover sources.

Only consult known registry values, Steam library metadata and HPR-specific paths.
No process launch, recursive drive scan, or creation of missing profile directories.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import re
from typing import Iterable, Iterator
import uuid
from xml.etree import ElementTree as ET

from .snapshot import GAME_EXE, SAVE_PATH

APP_ID = "1328660"
TITLE = "Need For Speed Hot Pursuit Remastered"
_NAMES = (TITLE, SAVE_PATH.name, TITLE.replace("Speed", "Speed™"))
_UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
_EA_GUID = "{F28231EF-0D0C-41AD-9020-2B993F797F7A}"
_BACKUP = re.compile(r"(?:backups?|snapshots?|备份|首次备份|接管前版本)(?:[ ._-].*)?", re.I)
_PATH_ERRORS = (OSError, ValueError, RuntimeError)


def _registry(key: str, *values: str, user_only: bool = False) -> Iterator[str]:
    if os.name != "nt":
        return
    import winreg

    hives = (winreg.HKEY_CURRENT_USER,) if user_only else (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)
    for hive in hives:
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, key, 0, winreg.KEY_QUERY_VALUE | view) as handle:
                    for value in values:
                        try:
                            text, kind = winreg.QueryValueEx(handle, value)
                            if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and text:
                                yield winreg.ExpandEnvironmentStrings(text)
                        except OSError:
                            continue
            except OSError:
                continue


def _known_documents() -> Path | None:
    """Ask the shell for redirected Documents without creating or verifying it."""
    if os.name != "nt":
        return None
    folder_id = uuid.UUID("fdd39ad0-238f-46af-adb4-6c85480369c7").bytes_le
    result = ctypes.c_void_p()
    get = ctypes.WinDLL("shell32").SHGetKnownFolderPath
    get.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
    get.restype = ctypes.c_long
    try:
        if get(folder_id, 0x4000, None, ctypes.byref(result)) == 0 and result.value:
            return Path(ctypes.wstring_at(result))
    finally:
        if result.value:
            release = ctypes.WinDLL("ole32").CoTaskMemFree
            release.argtypes = (ctypes.c_void_p,)
            release.restype = None
            release(result)
    return None


def _fixed_drives() -> Iterator[Path]:
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32")
        mask = kernel.GetLogicalDrives()
        for n in range(26):
            drive = chr(ord("A") + n) + ":\\"
            if mask & (1 << n) and kernel.GetDriveTypeW(ctypes.c_wchar_p(drive)) == 3:
                yield Path(drive)


def _local(value: str) -> Path | None:
    value = value.strip().strip('"')
    if not value or "\0" in value or value.startswith(("\\\\", "//")):
        return None
    path = Path(value)
    return path if path.is_absolute() else None


def _locations(values: Iterable[str]) -> Iterator[Path]:
    seen = set()
    for value in values:
        path = _local(value)
        if path and path not in seen:
            seen.add(path)
            yield path


def _program_roots() -> Iterator[Path]:
    yield from _locations(os.environ.get(key, "") for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"))


def _steam_clients() -> Iterator[Path]:
    for path in _locations(_registry(r"SOFTWARE\Valve\Steam", "SteamPath", "InstallPath", "SteamExe")):
        yield path.parent if path.name.casefold() == "steam.exe" else path
    for root in (*_program_roots(), *_fixed_drives()):
        yield root / "Steam"


def _ea_registrations() -> Iterator[Path]:
    keys = [rf"SOFTWARE\EA Games\{TITLE}", r"SOFTWARE\Origin Games\198281",
            rf"{_UNINSTALL}\{_EA_GUID}", rf"{_UNINSTALL}\Steam App {APP_ID}"]
    for key in keys:
        yield from _locations(_registry(key, "Install Dir", "InstallLocation"))
    yield from _locations(_registry(rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{GAME_EXE}", ""))


def _read(path: Path, limit: int) -> str:
    try:
        if path.is_symlink() or not path.is_file():
            return ""
        with path.open("rb") as f:
            value = f.read(limit + 1)
        return value.decode("utf-8-sig") if len(value) <= limit else ""
    except (OSError, UnicodeError):
        return ""


_TOKEN = re.compile(r'//[^\r\n]*|"(?:[^"\\]|\\.)*"|[{}]|[^\s"{}]+')


def _vdf(path: Path) -> dict:
    """Small bounded KeyValues reader for Steam's text manifests and library lists."""
    text = _read(path, 4 * 1024 * 1024)
    stack: list[dict] = [{}]
    pending = None
    end = 0
    for match in _TOKEN.finditer(text):
        if text[end:match.start()].strip():
            return {}
        end = match.end()
        token = match.group()
        if token.startswith("//"):
            continue
        if token == "{":
            if pending is None or len(stack) >= 24:
                return {}
            child = stack[-1][pending] = {}
            stack.append(child)
            pending = None
        elif token == "}":
            if pending is not None or len(stack) == 1:
                return {}
            stack.pop()
        else:
            if token.startswith('"'):
                token = re.sub(r'\\(["\\])', r'\1', token[1:-1])
            if pending is None:
                pending = token.casefold()
            else:
                stack[-1][pending] = token
                pending = None
    if pending is not None or len(stack) != 1 or text[end:].strip():
        return {}
    return stack[0]


def _libraries() -> Iterator[Path]:
    for client in dict.fromkeys(_steam_clients()):
        yield client
        for subdir in ("steamapps", "config"):
            folders = _vdf(client / subdir / "libraryfolders.vdf").get("libraryfolders")
            if isinstance(folders, dict):
                for key, entry in folders.items():
                    if key.isascii() and key.isdigit():
                        value = entry.get("path") if isinstance(entry, dict) else entry
                        if isinstance(value, str) and (location := _local(value)):
                            yield location
    for drive in _fixed_drives():
        yield drive / "SteamLibrary"


def _manifest(steamapps: Path) -> dict:
    record = _vdf(steamapps / f"appmanifest_{APP_ID}.acf").get("appstate")
    if not isinstance(record, dict) or record.get("appid") != APP_ID:
        return {}
    folder = record.get("installdir")
    if not isinstance(folder, str) or not folder.strip(" .") or re.search(r'[\x00-\x1f\\/:*?"<>|]', folder):
        return {}
    return record


def _candidates() -> Iterator[Path]:
    libraries = list(dict.fromkeys(_libraries()))
    for library in libraries:
        apps = library / "steamapps"
        if record := _manifest(apps):
            yield apps / "common" / record["installdir"]
    yield from _ea_registrations()
    for library in libraries:
        for name in _NAMES:
            yield library / "steamapps" / "common" / name
    for root in (*_program_roots(), *_fixed_drives()):
        for label in ("EA Games", "Origin Games"):
            for name in _NAMES:
                yield root / label / name


def _backup(path: Path) -> bool:
    if any(_BACKUP.fullmatch(part) for part in path.parts):
        return True
    return path.name.casefold() == "game" and any(
        (path.parent / file).is_file() for file in ("manifest.json", "verified.json")
    )


def _linked(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def validate_install(game: Path) -> Path:
    """Resolve a selected directory (or executable) and reject snapshots and linked targets."""
    path = Path(game).expanduser()
    if path.name.casefold() == GAME_EXE.casefold():
        path = path.parent
    if _backup(path):
        raise ValueError("不能将接管前备份或快照作为当前安装目录")
    try:
        root = path.resolve(strict=True)
        if _backup(root):
            raise ValueError("安装目录指向备份或快照")
        if not root.is_dir() or not (root / GAME_EXE).is_file():
            raise ValueError(f"请选择包含 {GAME_EXE} 的重制版游戏目录")
        for rel in (GAME_EXE, "DECALLIBRARY", "UI", "UI/LOADING", "UI/MOVIES", "UI/MOVIES_4K"):
            if _linked(root / rel):
                raise ValueError(f"安装目录中的 {rel} 是链接，无法确认资源边界")
        for rel in ("DECALLIBRARY", "UI/LOADING"):
            if not (root / rel).is_dir():
                raise ValueError(f"游戏安装目录缺少 {rel}")
        if not any((root / "UI" / folder).is_dir() for folder in ("MOVIES", "MOVIES_4K")):
            raise ValueError("游戏 UI 目录缺少 MOVIES 和 MOVIES_4K")
    except (OSError, RuntimeError) as error:
        raise ValueError("无法访问游戏安装目录，请检查目录及权限") from error
    return root


def discover() -> list[Path]:
    """Return existing, distinct installations, preferring explicit Steam manifests."""
    result = {}
    for path in dict.fromkeys(_candidates()):
        try:
            result[validate_install(path)] = None
        except _PATH_ERRORS:
            continue
    return list(result)


def _document_roots() -> Iterator[Path]:
    if shell := _known_documents():
        yield shell
    for key in ("User Shell Folders", "Shell Folders"):
        yield from _locations(_registry(rf"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\{key}",
                                        "Personal", user_only=True))
    for home in _locations(os.environ.get(k, "") for k in ("USERPROFILE", "OneDrive", "OneDriveConsumer")):
        yield home / "Documents"
    for drive in _fixed_drives():
        yield drive / "Documents"


def _existing(path: Path) -> Path | None:
    try:
        if not path.is_dir() or _linked(path) or _backup(path):
            return None
        resolved = path.resolve(strict=True)
        return None if _backup(resolved) else resolved
    except _PATH_ERRORS:
        return None


def _activity(profile: Path) -> int:
    # Prefer actual save/config activity over directory timestamps. Keep all alternatives.
    newest = 0
    for folder in (profile, profile / "Save" / "Default"):
        try:
            if folder != profile and (_linked(profile / "Save") or _linked(folder)):
                continue
            with os.scandir(folder) as entries:
                for item in entries:
                    if item.name.casefold().endswith(".nfs11save") and item.is_file(follow_symlinks=False):
                        newest = max(newest, item.stat(follow_symlinks=False).st_mtime_ns)
        except OSError:
            continue
    return newest


def _account_paths(client: Path) -> Iterator[tuple[str, Path]]:
    userdata = _existing(client / "userdata")
    if userdata is None:
        return
    try:
        accounts = sorted(userdata.iterdir())
    except OSError:
        return
    for account in accounts:
        if account.name.isascii() and account.name.isdigit() and _existing(account):
            yield "steam_screens", account / "760" / "remote" / APP_ID
            yield "steam_app", account / APP_ID


def sources_for(game: Path) -> dict[str, Path]:
    """Build a non-overlapping source inventory. Missing profiles stay missing."""
    root = validate_install(game)
    result = {"game": root}

    def include(label: str, candidate: Path) -> None:
        path = _existing(candidate)
        if not path or any(path.is_relative_to(old) or old.is_relative_to(path) for old in result.values()):
            return
        key = label
        index = 2
        while key in result:
            key = f"{label}_{index}"
            index += 1
        result[key] = path

    profiles = dict.fromkeys(path for docs in dict.fromkeys(_document_roots()) if (path := _existing(docs / SAVE_PATH)))
    for profile in sorted(profiles, key=_activity, reverse=True):
        include("prior_profile" if "profile" in result else "profile", profile)
    for variable, label in (("LOCALAPPDATA", "local_config"), ("APPDATA", "roaming_config")):
        if base := _local(os.environ.get(variable, "")):
            include(label, base / SAVE_PATH)
    if base := _local(os.environ.get("PROGRAMDATA", "")):
        include("origin_local", base / "Origin" / "LocalContent" / TITLE)
    clients = list(_steam_clients())
    if root.parent.name.casefold() == "common" and root.parent.parent.name.casefold() == "steamapps":
        clients.append(root.parent.parent.parent)
    for client in dict.fromkeys(clients):
        for label, path in _account_paths(client):
            include(label, path)
    return result


def uncovered_profiles(sources: dict[str, Path], archives) -> dict[str, Path]:
    """Use canonical roots, not ordering-dependent labels such as prior_profile_2.

    An existing player's new progress belongs to that player. A later save
    in a known directory is never an instruction to re-baseline their files.
    """
    covered = {Path(value) for archive in archives
               for key, value in archive.meta["roots"].items() if key != "game"}
    return {key:path for key, path in sources.items() if key != "game" and path not in covered}


def _ea_version(root: Path) -> str | None:
    text = _read(root / "__Installer" / "installerdata.xml", 1024 * 1024)
    if not text or "<!DOCTYPE" in text or "<!ENTITY" in text:
        return None
    try:
        data = ET.fromstring(text)
    except ET.ParseError:
        return None
    node = data.find("./buildMetaData/gameVersion")
    version = node.get("version", "") if node is not None else ""
    return version if re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,7}", version) else None


def archive_build(archive) -> dict:
    """Evidence sealed at takeover. A legacy EXE alone cannot establish a Steam build ID."""
    actual = archive.files[GAME_EXE]["size"]
    if "game_build" in archive.meta:
        data = archive.meta["game_build"]
        if (not isinstance(data, dict) or data.get("exe_bytes") != actual or
                not {"platform", "buildid", "ea_version"} <= data.keys()):
            raise ValueError("备份的安装版本记录不完整")
        return dict(data)
    names = {rel.casefold():rel for rel in archive.files}
    ea_xml = names.get("__installer/installerdata.xml")
    version = None
    if ea_xml:
        archive.verified_file(ea_xml)
        version = _ea_version(archive.path / "game")
    result = dict(exe_bytes=actual, ea_version=version)
    steam_id = names.get("steam_appid.txt")
    if steam_id and _read(archive.verified_file(steam_id), 128).strip("\0\r\n\t ") == APP_ID:
        result.update(platform="Steam", appid=APP_ID)
    return result


def game_build(game: Path) -> dict:
    """Report local evidence only, never infer a patch number from asset dates."""
    root = validate_install(game)
    exe = (root / GAME_EXE).stat()
    record = {}
    if root.parent.name.casefold() == "common" and root.parent.parent.name.casefold() == "steamapps":
        source = _manifest(root.parent.parent)
        if source and source["installdir"].casefold() == root.name.casefold():
            record = source

    def digits(key: str) -> str | None:
        value = record.get(key)
        return value if isinstance(value, str) and re.fullmatch("[0-9]{1,20}", value) else None

    steam = bool(record) or _read(root / "steam_appid.txt", 128).strip("\0\r\n\t ") == APP_ID
    ea = _ea_version(root)
    return {
        "platform": "Steam" if steam else "EA" if ea else "unknown",
        "appid": APP_ID if steam else None,
        "buildid": digits("buildid"),
        "state": int(value) if (value := digits("stateflags")) else None,
        "last_updated": int(value) if (value := digits("lastupdated")) else None,
        "ea_version": ea,
        "exe_bytes": exe.st_size,
        "exe_mtime_ns": exe.st_mtime_ns,
    }
