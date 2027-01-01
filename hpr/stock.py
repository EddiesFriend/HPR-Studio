"""Local, version-bound reference checks for HPR cosmetic files. No writes.

The pinned table contains only relative resource paths, sizes, Steam SHA-1
file checksums and the identity of the corresponding build. It is separate
from both the user's first snapshot and locally supplied replacement data.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import threading

from .discovery import APP_ID, _manifest
from .snapshot import BLOCK, GAME_EXE

# Exact local metadata confirmed against the Steam ACF and a verified snapshot.
# A new supported build requires a reviewed reference and a new integrity pin.
_REFERENCE_SHA256 = "612e119e5aea9c6de4f28f953a7bf7580b5e4df48ed79db38df856fb499db0ca"
_EXE_SHA256 = "fab844539ad04f18b8c920615e27812fb22612d42c537417964a502d9862a017"
_LIMIT = 2 * 1024 * 1024


class _Unavailable(Exception):
    """A concise reason suitable for a local status message."""


def _stamp(path: Path):
    value = path.lstat()
    if not stat.S_ISREG(value.st_mode) or getattr(value, "st_file_attributes", 0) & 1024:
        raise OSError("应为普通本地文件")
    return value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns


def _reference(path: Path) -> dict:
    from .vault import RESOURCE

    with path.open("rb") as stream:
        raw = stream.read(_LIMIT + 1)
    if len(raw) > _LIMIT or hashlib.sha256(raw).hexdigest() != _REFERENCE_SHA256:
        raise _Unavailable("原版校验表完整性检查失败")
    doc = json.loads(raw)
    if (doc["schema"] != 1 or doc["appid"] != APP_ID or doc["exe"]["path"] != GAME_EXE
            or not doc["resources"] or not all(
                RESOURCE.fullmatch(rel) and rel == rel.upper() and row["size"] > 0
                and re.fullmatch("[0-9a-f]{40}", row["sha1"])
                for rel, row in doc["resources"].items())):
        raise _Unavailable("原版校验表与软件不兼容")
    return doc


def _check_install(steamapps: Path, game: Path, reference: dict):
    state = _manifest(steamapps)
    source = reference["source"]
    depots = state.get("installeddepots")
    content = depots.get(source["depot"]) if isinstance(depots, dict) else None
    if (state.get("buildid") != reference["build"]
            or state.get("targetbuildid") not in (None, "0", reference["build"])
            or state.get("installdir", "").casefold() != game.name.casefold()
            or not isinstance(content, dict) or content.get("manifest") != source["manifest"]):
        raise _Unavailable("Steam 安装版本或内容清单与原版校验表不符")


def _check_executable(path: Path, expected: dict):
    mismatch = "游戏主程序与原版校验表不符"
    if path.stat().st_size != expected["size"]:
        raise _Unavailable(mismatch)
    sha1 = hashlib.sha1(usedforsecurity=False)
    sha256 = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(BLOCK):
            sha1.update(block)
            sha256.update(block)
    if sha1.hexdigest() != expected["sha1"] or sha256.hexdigest() != _EXE_SHA256:
        raise _Unavailable(mismatch)


class Stock:
    """Compare against the pinned local Steam build, never against a snapshot by default.

    Validation is lazy. The initial call reads the executable, so perform that
    work off the UI thread. A Steam library requires matching app metadata.
    A standalone copy must have the exact executable. All checks are read-only.
    """

    def __init__(self, folder: Path, game: Path):
        self._table = Path(folder).absolute() / "stock.json"
        self._game = Path(game).absolute()
        self._exe = self._game / GAME_EXE
        self._acf = self._game.parent.parent / f"appmanifest_{APP_ID}.acf"
        self._steam = (self._game.parent.name.casefold() == "common"
                       and self._game.parent.parent.name.casefold() == "steamapps")
        self._lock = threading.Lock()
        self._stamp = None
        self._data = None
        self._reason = ""

    def _current(self):
        try:
            acf = _stamp(self._acf)
        except FileNotFoundError:
            if self._steam:
                raise _Unavailable("找不到当前 Steam 安装的版本记录") from None
            acf = None
        return _stamp(self._table), _stamp(self._exe), acf

    def _checked(self):
        with self._lock:
            current = None
            try:
                current = self._current()
                if self._stamp == current:
                    return self._data
                doc = _reference(self._table)
                if current[2] is not None:
                    _check_install(self._acf.parent, self._game, doc)
                _check_executable(self._exe, doc["exe"])
                if current != self._current():
                    raise _Unavailable("核对期间游戏版本或校验表有变化，请重新检查")
            except _Unavailable as exc:
                self._reason = str(exc)
                # A wrong-version installation should not reread a large
                # executable once per asset while its identity is unchanged.
                self._stamp, self._data = current, None
                return None
            except (OSError, ValueError, TypeError, KeyError):
                self._reason = "原版校验表、主程序或版本记录缺失或不可读"
            else:
                self._stamp, self._data, self._reason = current, doc, ""
                return doc
            self._stamp, self._data = None, None
            return None

    @property
    def available(self) -> bool:
        return self._checked() is not None

    @property
    def reason(self) -> str:
        """Nonempty Chinese explanation if a version cannot be established."""
        self._checked()
        return self._reason

    @property
    def build(self) -> str | None:
        data = self._checked()
        return data["build"] if data else None

    @property
    def count(self) -> int:
        data = self._checked()
        return len(data["resources"]) if data else 0

    def includes(self, rel: str) -> bool | None:
        """Is this cosmetic slot in the verified installation's depot manifest?

        This says nothing about the bytes on disk. An unknown build or
        unsupported path must not turn a missing asset into an optional one.
        """
        from .vault import RESOURCE

        if not isinstance(rel, str):
            return None
        name = rel.replace("\\", "/")
        if not RESOURCE.fullmatch(name):
            return None
        data = self._checked()
        return name.upper() in data["resources"] if data else None

    def matches(self, rel: str, path: Path) -> bool | None:
        """True for exact content, False for different content, None for unknown.

        rel identifies the intended resource. path may be a separate user-
        provided candidate stored under any name, including a history object.
        """
        if not isinstance(rel, str) or not rel.isascii():
            return None
        data = self._checked()
        if data is None:
            return None
        entry = data["resources"].get(rel.replace("\\", "/").upper())
        if entry is None:
            return None
        try:
            path = Path(path)
            before = _stamp(path)
            with path.open("rb") as stream:
                if os.fstat(stream.fileno()).st_size != before[2]:
                    return None
                match = before[2] == entry["size"]
                if match:
                    digest = hashlib.file_digest(stream, lambda: hashlib.sha1(usedforsecurity=False))
                    match = digest.hexdigest() == entry["sha1"]
            if _stamp(path) != before or self._checked() is not data:
                return None
            return match
        except (OSError, ValueError, TypeError):
            return None
