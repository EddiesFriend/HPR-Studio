"""Ownership ledger and safe eviction for *newly generated* local previews.

created() is a trusted publication hook, never a way to discover old caches.
A name, a usable media stream, or an unaccompanied database row is insufficient
to delete a file. The final digest and disposition use one exclusive handle.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
import ctypes
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import struct
import threading
import time

from PIL import Image

from .catalog import file_version
from .snapshot import now
from .store import Database, dump, stamped
from .tasks import Task

_SECTION = "cache-v1"
_KINDS = ("thumbnails", "proxies")
_POSTER = re.compile(
    r"(?:(?:loading|video|picture|extra|dashboard|plate)-|decal-[DIM]?)[a-f0-9]{64}-([1-9][0-9]{1,3}|32768)-2\.(png|jpg)"
)
_PROXY = re.compile(r"video-[a-f0-9]{64}\.mp4")
_SHA = re.compile(r"[a-f0-9]{64}")
_UNSAFE = (stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_OFFLINE |
           stat.FILE_ATTRIBUTE_SYSTEM | stat.FILE_ATTRIBUTE_VIRTUAL)
_MUTABLE = (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_READONLY |
            stat.FILE_ATTRIBUTE_TEMPORARY | stat.FILE_ATTRIBUTE_SPARSE_FILE)


def _name(kind: str, name: str) -> bool:
    if kind == "proxies":
        return bool(_PROXY.fullmatch(name))
    m = _POSTER.fullmatch(name)
    if kind == "thumbnails" and m and name.startswith("loading-") and m[2] == "png":
        return m[1] in ("2048", "2560", "3840")
    return (kind == "thumbnails" and bool(m)
            and (96 <= int(m[1]) <= 2560 or (m[1] == '32768' and name.startswith('picture-')))
            and (m[2] == "jpg") == name.startswith(("loading-", "video-")))


def _identity(meta):
    """stat_key prefix plus volume and creation time. No DirEntry stat cache."""
    if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or not meta.st_ino
            or meta.st_size < 1 or meta.st_file_attributes & (_UNSAFE | _MUTABLE)):
        return None
    return [meta.st_size, str(meta.st_mtime_ns), str(meta.st_ino),
            str(meta.st_dev), str(meta.st_birthtime_ns)]


def _valid(key, record):
    return (isinstance(record, dict) and record.get("id") == key
            and set(record) == {"id", "seen", "identity", "sha256", "checksum"}
            and type(record["seen"]) is int and record["seen"] > 0
            and isinstance(record["identity"], list) and len(record["identity"]) == 5
            and isinstance(record["sha256"], str) and _SHA.fullmatch(record["sha256"])
            and stamped(record) == record)


if os.name == "nt":
    import _winapi
    from ctypes import wintypes as w
    import msvcrt

    _dll = ctypes.WinDLL("kernel32", use_last_error=True)
    _get = _dll.GetFileInformationByHandleEx
    _set = _dll.SetFileInformationByHandle
    for _function in (_get, _set):
        _function.argtypes = (w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD)
        _function.restype = w.BOOL
    _final = _dll.GetFinalPathNameByHandleW
    _final.argtypes = (w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD)
    _final.restype = w.DWORD
    _drive = _dll.GetDriveTypeW
    _drive.argtypes = (w.LPCWSTR,)
    _drive.restype = w.UINT

    _OPEN_REPARSE = 0x00200000
    _BACKUP_SEMANTICS = 0x02000000
    _READ_ATTRIBUTES = 0x80
    _DELETE = 0x10000
    _SHARE_READ = 1
    _SHARE_WRITE = 2


def _exact(handle, path):
    # Win32 counts UTF-16 code units, including surrogate pairs.
    name = ctypes.create_unicode_buffer(len(str(path).encode("utf-16-le")) // 2 + 5)
    length = _final(handle, name, len(name), 0)
    if not 0 < length < len(name) or name.value != "\\\\?\\" + str(path):
        raise OSError("缓存路径发生重定向")


@contextmanager
def _directory(path):
    """Pin the full directory chain, rejecting even intermediate junctions."""
    if os.name != "nt" or _drive(path.anchor) not in (2, 3):  # local removable or fixed
        raise OSError("无法确认本地缓存目录")
    with ExitStack() as held:
        for parent in (*reversed(path.parents), path):
            h = _winapi.CreateFile(str(parent), _READ_ATTRIBUTES, _SHARE_READ | _SHARE_WRITE,
                                   0, _winapi.OPEN_EXISTING, _OPEN_REPARSE | _BACKUP_SEMANTICS, 0)
            held.callback(_winapi.CloseHandle, h)
            attrs = (w.DWORD * 2)()  # FileAttributeTagInfo
            # Windows volume roots normally have the HIDDEN and SYSTEM bits.
            unsafe = _UNSAFE if parent != parent.parent else _UNSAFE & ~stat.FILE_ATTRIBUTE_SYSTEM
            if (not _get(h, 9, attrs, ctypes.sizeof(attrs)) or attrs[0] & unsafe
                    or not attrs[0] & stat.FILE_ATTRIBUTE_DIRECTORY):
                raise OSError("缓存目录不可用或已重定向")
            _exact(h, parent)
        yield


def _inspect(stream, path):
    """Only one regular, unnamed data stream with a unique directory link."""
    handle = msvcrt.get_osfhandle(stream.fileno())
    _exact(handle, path)
    sid = _identity(os.fstat(stream.fileno()))
    data = (ctypes.c_uint64 * 64)()  # aligned FILE_STREAM_INFO
    # FileStreamInfo. Extra entries, excessive names and unsupported volumes
    # are all ineligible. Never remove user data in an alternate stream.
    if (not sid or not _get(handle, 7, data, ctypes.sizeof(data))
            or struct.unpack_from("<IIQ", data) != (0, 14, sid[0])
            or bytes(data)[24:38] != "::$DATA".encode("utf-16-le")):
        raise OSError("缓存文件有其他数据流、多个链接或文件属性异常")
    return sid


@contextmanager
def _open_file(path, delete=False):
    with _directory(path.parent):
        h = _winapi.CreateFile(str(path), _winapi.GENERIC_READ | (_DELETE if delete else 0),
                               0 if delete else _SHARE_READ, 0, _winapi.OPEN_EXISTING, _OPEN_REPARSE, 0)
        try:
            fd = msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            _winapi.CloseHandle(h)
            raise
        with os.fdopen(fd, "rb") as stream:
            yield stream, _inspect(stream, path)


def _discard(stream):
    # FileDispositionInfo. No second path lookup or fallback to unlink(path).
    remove = w.BOOLEAN(1)
    if not _set(msvcrt.get_osfhandle(stream.fileno()), 4, ctypes.byref(remove), ctypes.sizeof(remove)):
        raise ctypes.WinError(ctypes.get_last_error())


def _preview(stream, path):
    if path.suffix == ".mp4":
        import av
        if stream.read(8)[4:] != b"ftyp":
            return False
        stream.seek(0)
        try:
            with av.open(stream, mode="r", format="mov", options={"protocol_whitelist": "file"}) as container:
                tracks = container.streams.video
                codec = tracks[0].codec_context if len(tracks) == 1 else None
                return bool(codec and codec.name == "h264" and 0 < codec.width <= 4096
                            and 0 < codec.height <= 4096 and (container.duration or 0) > 0)
        except av.error.FFmpegError:
            return False
    width = int(_POSTER.fullmatch(path.name)[1])
    png = path.suffix == ".png"
    tail = b"IEND\xae\x42\x60\x82" if png else b"\xff\xd9"
    stream.seek(-len(tail), os.SEEK_END)
    if stream.read() != tail:
        return False
    stream.seek(0)
    with Image.open(stream, formats=("PNG" if png else "JPEG",)) as image:
        if image.width > width or image.height > (width if png else width * 3):
            return False
        image.verify()
    return True


def _hash(stream, task=None):
    stream.seek(0)
    digest = sha256()
    while chunk := stream.read(1024 * 1024):
        if task:
            task.check()
        digest.update(chunk)
    return digest.hexdigest()


class Cache:
    """One manager per open Database. No existing file is auto-enrolled."""

    def __init__(self, data: Path, db: Database, protected=None, *, grace_seconds=15):
        self.data = Path(data)
        if (not self.data.is_absolute() or self.data.parent == self.data
                or str(self.data).startswith(("\\\\", "//")) or ":" in str(self.data)[2:]
                or ".." in self.data.parts or db.path.parent != self.data):
            raise ValueError("请使用索引所在的本地工作目录")
        if (type(grace_seconds) not in (int, float) or not math.isfinite(grace_seconds)
                or grace_seconds < 0):
            raise ValueError("缓存保护时间无效")
        self._grace = int(grace_seconds * 1_000_000_000)
        self.db = db
        self._protected = protected if protected is not None else set
        self._guard = threading.RLock()
        self._writer = threading.Lock()
        self._locks = tuple(threading.RLock() for _ in range(64))
        # Hits never touch SQLite. The next flush writes only recent accesses.
        rows = self._read()
        self._seen = {k: row["seen"] for k, row in rows.items()}
        self._identities = {k: row["identity"] for k, row in rows.items()}
        self._digests = {k: row["sha256"] for k, row in rows.items()}
        self._confirmed = {}

    def _key(self, path):
        kind = path.parent.name
        if str(path.parent.parent) == str(self.data) and _name(kind, path.name):
            return kind + "/" + path.name

    def _read(self):
        records = {}
        for key, data in self.db.rows("SELECT id,data FROM kv WHERE section=?", (_SECTION,)):
            try:
                if not isinstance(key, str) or len(key) > 128 or len(data) > 2048:
                    continue
                kind, name = key.split("/")
                if _name(kind, name):
                    record = json.loads(data)
                    if _valid(key, record):
                        records[key] = record
            except (ValueError, TypeError, RecursionError, UnicodeError):
                continue
        return records

    def created(self, dest: Path, *, identity=None) -> bool:
        """Call immediately after successful publication, never on a cache hit.

        Supplying stat_key(staging) or staging.stat() binds this callback to
        the exact file the caller generated before Windows renamed it.
        """
        path = Path(dest)
        key = self._key(path)
        if not key:
            return False
        try:
            with _open_file(path) as (stream, sid):
                if identity is not None:
                    if isinstance(identity, os.stat_result):
                        if _identity(identity) != sid:
                            return False
                    elif tuple(sid[:3]) != identity:
                        return False
                if not _preview(stream, path):
                    return False
                digest = _hash(stream)
                if _inspect(stream, path) != sid:
                    return False
                version = file_version(path, settle=True)
                seen = time.time_ns()
                row = stamped(dict(id=key, identity=sid, sha256=digest, seen=seen))
                self.db.put(_SECTION, key, row)
            with self._guard:
                self._seen[key] = seen
                self._identities[key] = sid
                self._digests[key] = digest
                self._confirmed[key] = version
            return True
        except (OSError, RuntimeError, ValueError, SyntaxError, OverflowError, Image.DecompressionBombError, sqlite3.Error):
            # A valid preview stays usable even if it cannot safely be enrolled.
            return False

    def matches(self, path, version=None):
        """Check a published preview against its ledger once per reliable file version.

        Never use this read-only optimization for eviction. Deletion still
        hashes the exact file under one exclusive disposition handle.
        """
        key = self._key(path)
        try:
            version = version or file_version(path)
            with self._guard:
                expected = self._digests.get(key)
                identity = self._identities.get(key)
                if not expected or not identity:
                    return False
                if version[1] and self._confirmed.get(key) == version:
                    return True
            with _open_file(path) as (stream, sid):
                if (sid != identity or file_version(path, settle=True) != version
                        or _hash(stream) != expected or file_version(path) != version):
                    return False
                with self._guard:
                    if self._digests.get(key) != expected or self._identities.get(key) != identity:
                        return False
                    self._confirmed[key] = version
                return True
        except (OSError, RuntimeError):
            return False

    def touch(self, dest: Path) -> bool:
        """Protect an imminent read and refresh LRU order without claiming any file."""
        key = self._key(Path(dest))
        if not key:
            return False
        with self._guard:
            if key in self._seen:
                self._seen[key] = max(time.time_ns(), self._seen[key] + 1)
        # A reader that arrived during hashing vetoes removal. Wait for the
        # exclusive handle to close before the caller opens the file.
        with self._locks[hash(key) % len(self._locks)], self._guard:
            return key in self._seen

    @contextmanager
    def destination(self, preferred: Path, valid):
        """Select a cache hit or a vacant name. Never overwrite an unknown file.

        Keep the directory pinned through rendering and publication. A new
        file appearing at the selected name still prevents the final rename.
        """
        if not self._key(preferred):
            raise ValueError("缓存文件名或目录无效")
        with _directory(preferred.parent):
            for number in range(8):
                path = preferred
                if number:
                    other = sha256(f"{_SECTION}/{number}/{preferred.name}".encode("ascii")).hexdigest()
                    path = preferred.with_name(_SHA.sub(other, preferred.name, count=1))
                known = self.touch(path)
                try:
                    meta = path.lstat()
                except FileNotFoundError:
                    yield path, False
                    return
                if known:
                    with self._guard:
                        sid = self._identities.get(self._key(path))
                    if sid and sid == _identity(meta) and self.matches(path) and valid(path):
                        yield path, True
                        return
        raise FileExistsError("预览缓存目录中有多个同名文件，已保留现有内容")

    def flush(self):
        """Persist batched last-use times. A changed row is never overwritten."""
        with self._writer:
            rows = self._read()
            with self._guard:
                touched = [(key, row, self._seen[key]) for key, row in rows.items()
                           if self._seen.get(key, 0) > row["seen"]]
            if touched:
                stamp = now()
                with self.db.transaction() as conn:
                    conn.executemany("UPDATE kv SET data=?,updated=? WHERE section=? AND id=? AND data=?", (
                        (dump(stamped({**row, "seen": when})), stamp, _SECTION, key, dump(row))
                        for key, row, when in touched
                    ))

    def _scan(self, task=None):
        summary = dict(bytes=0, count=0, protectedBytes=0, protectedCount=0, unmanagedBytes=0,
                       unmanagedCount=0, removedBytes=0, removedCount=0, skipped=0, overLimit=0)
        records = self._read()
        with self._guard:
            recent = self._seen.copy()
            identities = self._identities.copy()
        pinned = set(self._protected())
        threshold = time.time_ns() - self._grace
        entries = []
        for kind in _KINDS:
            folder = self.data / kind
            counters = summary[kind] = dict(bytes=0, count=0)
            try:
                with _directory(folder), os.scandir(folder) as files:
                    for item in files:
                        if task:
                            task.check()
                        path = folder / item.name
                        key = self._key(path)
                        row = records.get(key)
                        try:
                            info = path.lstat()  # DirEntry on Windows omits file ID and link count
                        except OSError:
                            summary["skipped"] += 1
                            continue
                        if (not row or key not in recent or row["identity"] != identities.get(key)
                                or row["identity"] != _identity(info)):
                            summary["unmanagedCount"] += 1
                            if stat.S_ISREG(info.st_mode) and not info.st_file_attributes & _UNSAFE:
                                summary["unmanagedBytes"] += info.st_size
                            continue
                        seen = max(recent[key], row["seen"])
                        protected = path in pinned or seen > threshold
                        if protected:
                            summary["protectedCount"] += 1
                            summary["protectedBytes"] += info.st_size
                        entries.append((seen, key, path, row, protected))
                        counters["bytes"] += info.st_size
                        counters["count"] += 1
            except FileNotFoundError:
                pass
            except OSError:
                summary["skipped"] += 1
            summary["bytes"] += counters["bytes"]
            summary["count"] += counters["count"]
        return summary, entries

    def usage(self):
        """Cheap metadata snapshot. Only eviction re-hashes complete files."""
        return self._scan()[0]

    def _remove(self, path, key, row, seen, task):
        with self._locks[hash(key) % len(self._locks)]:
            with self._guard:
                if self._seen.get(key) != seen:
                    return False
            return self._remove_exclusive(path, key, row, seen, task)

    def _remove_exclusive(self, path, key, row, seen, task):
        try:
            with _open_file(path, delete=True) as (stream, sid):
                if sid != row["identity"] or _hash(stream, task) != row["sha256"]:
                    return False
                if path in self._protected() or _inspect(stream, path) != sid:
                    return False
                if task:
                    task.check()
                with self._guard:
                    if self._seen.get(key) != seen:
                        return False
                    _discard(stream)
                    del self._seen[key]
                    self._identities.pop(key, None)
                    self._digests.pop(key, None)
                    self._confirmed.pop(key, None)
            return True
        except OSError:
            # Includes files already in use, unavailable metadata, and changed paths.
            return False

    def prune(self, limit_bytes: int, kind: str = "all", task: Task | None = None):
        """LRU limit in bytes for one folder or both. 0 clears eligible entries.

        This is a best-effort budget. Recent, pinned, busy or mismatched files
        are never forced out. A cancelled pass retains any completed evictions.
        """
        if type(limit_bytes) is not int or limit_bytes < 0 or kind not in ("all", *_KINDS):
            raise ValueError("缓存范围或容量无效")
        with self._writer:
            if task:
                task.check()
                task.update(.03, "核对预览缓存")
            before, entries = self._scan(task)
            selected = [v for v in entries if kind == "all" or v[2].parent.name == kind]
            total = (before if kind == "all" else before[kind])["bytes"]
            removed = []
            freed = skipped = 0
            try:
                for index, (seen, key, path, row, protected) in enumerate(sorted(selected)):
                    if total - freed <= limit_bytes:
                        break
                    if task:
                        task.check()
                        task.update(.08 + .86 * index / len(selected), f"核对缓存 {index+1} / {len(selected)}")
                    if protected or not self._remove(path, key, row, seen, task):
                        skipped += 1
                        continue
                    removed.append((_SECTION, key, dump(row)))
                    freed += row["identity"][0]
            finally:
                if removed:
                    with self.db.transaction() as conn:
                        conn.executemany("DELETE FROM kv WHERE section=? AND id=? AND data=?", removed)
            if task:
                task.check()
                task.update(.96, "复核缓存用量")
            after = self.usage()
            remaining = (after if kind == "all" else after[kind])["bytes"]
            after.update(removedBytes=freed, removedCount=len(removed), skipped=after["skipped"] + skipped,
                         overLimit=max(0, remaining - limit_bytes))
            return after
