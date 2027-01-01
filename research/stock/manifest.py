"""Read-only Steam plaintext metadata reader, bounded to the recorded build.

Retain no chunks, payloads, account names or source locations. See README.md
for the public field layout and the scope of the independent file checks.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import struct
import sys
import zlib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from hpr.discovery import APP_ID, _manifest  # noqa: E402
from hpr.snapshot import GAME_EXE  # noqa: E402
from hpr.vault import RESOURCE  # noqa: E402

BUILD = "10351285"
DEPOT = "1328661"
GID = "1795149217869958414"
DEPOT_PIN = "a7372a4cfc82f895d93aaa1ecec3939100ef7714eca0e401536fc0b364dba09a"
LIMIT = 16 * 1024 * 1024


@dataclass(frozen=True)
class Entry:
    path: str
    size: int
    sha1: str


class NotPlaintext(ValueError):
    """No support for non-public or encrypted paths."""


def check(ok, why):
    if not ok:
        raise ValueError(why)


def number(data: bytes, offset: int) -> tuple[int, int]:
    """Read one bounded unsigned integer from a Protobuf record."""
    value = 0
    for shift in range(0, 70, 7):
        check(offset < len(data), "Truncated integer")
        byte = data[offset]
        offset += 1
        value |= (byte & 127) << shift
        if byte < 128:
            check(value < 1 << 64, "Integer overflow")
            return value, offset
    raise ValueError("Oversized integer")


def fields(data: bytes):
    offset = 0
    while offset < len(data):
        key, offset = number(data, offset)
        tag, wire = divmod(key, 8)
        check(0 < tag < (1 << 29), "Malformed field")
        value, offset = number(data, offset)
        if wire == 2:
            end = offset + value
            check(end <= len(data), "Truncated record")
            value, offset = data[offset:end], end
        else:
            check(wire == 0, "Unknown wire format")
        yield tag, value


def unique(data: bytes, *, skip=()):
    result = {}
    for tag, value in fields(data):
        if tag in skip:
            continue
        check(tag not in result, "Duplicate field")
        result[tag] = value
    return result


def parse(raw: bytes, *, depot: str, gid: str) -> tuple[dict, dict[str, Entry]]:
    check(32 <= len(raw) <= LIMIT, "Unexpected manifest size")
    sections = []
    offset = 0
    for marker in (0x71F617D0, 0x1F4812BE, 0x1B81B817):
        check(offset+8 <= len(raw), "Missing depot section")
        magic, size = struct.unpack_from("<II", raw, offset)
        offset += 8
        check(magic == marker and offset+size <= len(raw), "Invalid depot section")
        sections.append(raw[offset:offset+size])
        offset += size
    check(raw[offset:] == struct.pack("<I", 0x32C415AB), "Invalid depot footer")
    payload, metadata, signature = sections
    info = unique(metadata)
    if info.get(4) != 0:
        raise NotPlaintext("Skipped manifest without explicit plaintext flag")
    check(str(info.get(1)) == depot and str(info.get(2)) == gid, "Depot identity mismatch")
    check(zlib.crc32(raw[4:8+len(payload)]) == info.get(9), "Plaintext payload CRC mismatch")
    files = {}
    flags = Counter()
    for tag, message in fields(payload):
        check(tag == 1 and isinstance(message, bytes), "Unknown file record")
        row = unique(message, skip=(6,))
        check(isinstance(row.get(1), bytes) and len(row[1]) <= 4096, "Invalid file name")
        rel = row[1].decode("utf-8").replace("\\", "/")
        check(len(rel) and not any(part in ("", ".", "..") for part in rel.split("/")) and
              ":" not in rel and "\0" not in rel, "Invalid relative path")
        size, flag, digest = row.get(2), row.get(3), row.get(5)
        check(isinstance(size, int) and isinstance(flag, int) and not row.get(7), "Unsupported metadata")
        flags[flag] += 1
        if flag & 64:
            check(size == 0, "Unexpected directory entry")
            continue
        check(isinstance(digest, bytes) and len(digest) == 20, "No whole file checksum")
        key = rel.casefold()
        check(key not in files, "Duplicate depot path")
        files[key] = Entry(rel, size, digest.hex())
    total = sum(x.size for x in files.values())
    check(files and total == info.get(5), "Uncompressed depot size mismatch")
    return {
        "depot": depot, "manifest": gid, "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        "created_utc": datetime.fromtimestamp(info[3], tz=timezone.utc).isoformat(),
        "plaintext": True, "crc32": f"{info[9]:08x}", "signature_bytes": len(signature),
        "files": len(files), "bytes": total, "flags": dict(flags),
    }, files


def installed(steamapps: Path, depotcache: Path):
    state = _manifest(steamapps)
    check(state.get("appid") == APP_ID and state.get("buildid") == BUILD, "Wrong game or build")
    depots = state.get("installeddepots", {})
    check(depots.get(DEPOT, {}).get("manifest") == GID, "Wrong installed content manifest")
    result = {}
    for depot, record in depots.items():
        gid = record["manifest"]
        check(all(v.isascii() and v.isdecimal() and len(v) < 24 for v in (depot, gid)), "Invalid depot ID")
        path = depotcache / f"{depot}_{gid}.manifest"
        if not path.is_file() and depot != DEPOT:
            continue
        check(path.is_file() and not path.is_symlink() and path.stat().st_size <= LIMIT, "Manifest unavailable")
        with path.open("rb") as src:
            data = src.read(LIMIT+1)
        try:
            info, files = parse(data, depot=depot, gid=gid)
        except NotPlaintext:
            if depot != DEPOT:
                continue
            raise
        check(info["bytes"] == int(record["size"]), "Wrong installed size")
        if depot == DEPOT:
            check(info["manifest_sha256"] == DEPOT_PIN, "Unrecognized local metadata")
        result[depot] = (info, files)
    return result


def definition(depots):
    """Only export supported cosmetic resources and the version-identifying executable."""
    info, files = depots[DEPOT]
    executable = files[GAME_EXE.casefold()]
    rows = {}
    for item in files.values():
        if RESOURCE.fullmatch(item.path):
            check(item.size > 0 and item.sha1 != "0"*40, "Missing resource checksum")
            rows[item.path.upper()] = {"size": item.size, "sha1": item.sha1}
    check(len(rows) and executable.size > 0, "Missing reference material")
    return {
        "schema": 1, "appid": APP_ID, "build": BUILD,
        "source": {key: info[key] for key in ("depot", "manifest", "manifest_sha256", "created_utc")},
        "exe": {"path": GAME_EXE, "size": executable.size, "sha1": executable.sha1},
        "resources": dict(sorted(rows.items())),
    }
