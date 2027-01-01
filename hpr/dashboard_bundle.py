"""Strict in-memory reader/patcher for HPR PC's mixed UI dashboard bundles.

These bnd2 files interleave renderables, audio, GeneSys records and rasters.
Metadata streams align to 16 bytes, GPU streams to 128. The name table also
lists external materials without local payloads. A pixel edit may relocate GPU
streams but must keep all other streams, descriptors and references verbatim.
"""
from __future__ import annotations

from collections.abc import Mapping, Set
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import re
import struct
from types import MappingProxyType
from xml.etree import ElementTree
import zlib

from PIL import Image

_HEADER = struct.Struct("<4s11I")
_ENTRY = struct.Struct("<20I")
_MASK = 0x0FFFFFFF
_MAX_PACKED = 32 << 20
_MAX_PLAIN = 64 << 20
_TYPES = {
    1: ("RwRaster", 3), 5: ("Renderable", 4), 18: ("GeneSysDefinition", 4),
    19: ("GeneSysInstance", 4), 129: ("Wave", 7),
}
_FORMATS = {71: "DXT1", 77: "DXT5", 87: "ARGB"}


@dataclass(frozen=True, slots=True)
class Raster:
    w: int
    h: int
    code: int
    mips: int
    name: str


# Local names alone are not stable identities. Check the entire tuple before
# exposing a writable resource, independently of the UI's external mappings.
_TARGETS = {
    0x9EA62FD5: Raster(1024, 512, 87, 1, "792140_ARGB_0"),
    0x292259A9: Raster(32, 256, 87, 1, "792138_ARGB_0"),
    0xFBA0B311: Raster(128, 128, 87, 1, "824670_ARGB_0"),
    0xD4AA1061: Raster(128, 256, 77, 1, "792139_DXT5_0"),
    0xC629AA8F: Raster(256, 256, 71, 1, "792137_DXT1_0"),
    0x3F3EBCE7: Raster(64, 64, 87, 1, "824668_ARGB_0"),
    0x10292836: Raster(256, 512, 87, 1, "792143_ARGB_0"),
    0xEDA161FE: Raster(64, 128, 77, 1, "792142_DXT5_0"),
}


def _check(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _read(source: Path | str | bytes) -> bytes:
    if isinstance(source, bytes):
        data = source
    else:
        with Path(source).open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            _check(size <= _MAX_PACKED, "仪表盘文件过大")
            data = stream.read(size + 1)
            _check(len(data) == size, "仪表盘文件在读取期间发生变化")
    _check(_HEADER.size <= len(data) <= _MAX_PACKED, "仪表盘文件大小异常")
    return data


def _names(data: bytes, count: int) -> dict[int, tuple[str, str]]:
    _check(len(data) <= 512 * 1024 and data.endswith(b"\0") and b"<!" not in data,
           "仪表盘资源名称表不受支持")
    try:
        root = ElementTree.fromstring(data[:-1].decode("utf-8"))
    except (ElementTree.ParseError, UnicodeError) as exc:
        raise ValueError("仪表盘资源名称表损坏") from exc
    _check(root.tag == "ResourceStringTable" and count <= len(root) <= count + 128,
           "仪表盘资源名称数量异常")
    names = {}
    for child in root:
        key = child.get("id", "")
        kind, name = child.get("type", ""), child.get("name", "")
        _check(child.tag == "Resource" and not len(child) and 0 < len(name) <= 512
               and re.fullmatch(r"(?:[\da-fA-F]{8}){1,2}", key, re.ASCII) is not None,
               "仪表盘资源名称记录损坏")
        rid = int(key, 16)
        _check(rid not in names, "仪表盘资源编号重复")
        names[rid] = kind, name
    return names


def _inflate(packed: bytes, size: int) -> bytes:
    decoder = zlib.decompressobj()
    try:
        result = decoder.decompress(packed, size + 1)
    except zlib.error as exc:
        raise ValueError("仪表盘资源压缩数据损坏") from exc
    _check(decoder.eof and not decoder.unconsumed_tail and not decoder.unused_data
           and len(result) == size, "仪表盘资源压缩长度异常")
    return result


def _raster(rid: int, name: str, desc: bytes, raw: int) -> Raster:
    code = struct.unpack_from("<I", desc, 0x2C)[0]
    w, h, depth, layers = struct.unpack_from("<4H", desc, 0x34)
    _check(code in _FORMATS and desc[12] == 7 and desc[0x31] == 0
           and (depth, layers, desc[0x3D]) == (1, 1, 1)
           and 4 <= w <= 4096 and 4 <= h <= 4096 and not (w % 4 or h % 4)
           and re.fullmatch(r"[0-9]+_" + _FORMATS[code] + "_0", name) is not None,
           "仪表盘纹理格式或尺寸不兼容")
    size = w * h * {71: 1, 77: 2, 87: 8}[code] // 2
    _check((size + 127) & -128 == raw, "仪表盘纹理长度异常")
    result = Raster(w, h, code, 1, name)
    _check(rid not in _TARGETS or result == _TARGETS[rid], "仪表盘组件与已知规格不符")
    return result


@dataclass(frozen=True, slots=True)
class _Stream:
    rid: int
    entry: int
    start: int
    end: int
    size: int


class Bundle:
    """Checked immutable input. Never opens a game file for writing."""

    def __init__(self, source: Path | str | bytes):
        b = self._data = _read(source)
        magic, version, pc, xml, count, table, meta, body, end1, end2, flags, extra = _HEADER.unpack_from(b)
        _check((magic, version, pc, flags, extra) == (b"bnd2", 3, 1, 47, 0),
               "仅支持重制版 PC 的压缩仪表盘资源")
        _check(0 < count <= 2048 and table == _HEADER.size and table + count * _ENTRY.size == meta
               and meta < body < xml < len(b) and xml == end1 == end2 and not (body % 128 or xml % 128),
               "仪表盘文件索引或分段边界异常")
        self._meta, self._body, self._xml = meta, body, xml
        names = _names(b[xml:], count)
        records: dict[int, _Stream] = {}
        streams: dict[int, _Stream] = {}
        rasters = {}
        mpos, pos, total = meta, body, 0
        for offset in range(table, meta, _ENTRY.size):
            t = _ENTRY.unpack_from(b, offset)
            rid = t[0] | t[1] << 32
            kind = t[17]
            _check(rid in names and kind in _TYPES and _TYPES[kind] == (names[rid][0], t[4] >> 28)
                   and t[6:8] == t[10:12] == t[14:16] == (0, 0),
                   "仪表盘资源索引与名称表不符")
            name = names.pop(rid)[1]
            msize, size = t[4] & _MASK, t[5] & _MASK
            total += msize + size
            _check(0 < msize <= 1 << 20 and total <= _MAX_PLAIN, "仪表盘资源解压容量异常")
            mend = mpos + t[8]
            mnext = (mend + 15) & -16
            _check(meta + t[12] == mpos < mend <= mnext <= body and not any(b[mend:mnext]),
                   "仪表盘描述区偏移或填充异常")
            desc = _inflate(b[mpos:mend], msize)
            records[rid] = _Stream(rid, offset, mpos, mend, msize)
            mpos = mnext
            if kind not in (1, 5):
                _check(t[5] == t[9] == t[13] == 0, "非图形资源包含未知像素数据")
                continue
            end = pos + t[9]
            next_pos = (end + 127) & -128
            _check(t[5] >> 28 == 4 and size > 0 and body + t[13] == pos < end <= next_pos <= xml
                   and not any(b[end:next_pos]), "仪表盘像素区偏移或填充异常")
            if kind == 1:
                _check(t[1:4] == (0, 0, 0) and msize == 96 and t[16:] == (0, 1, 0, 0),
                       "仪表盘纹理描述异常")
                rasters[rid] = _raster(rid, name, desc, size)
            _inflate(b[pos:end], size)
            streams[rid] = _Stream(rid, offset, pos, end, size)
            pos = next_pos
        _check(all(kind == "RwMaterial" for kind, name in names.values())
               and (mpos + 127) & -128 == body and not any(b[mpos:body]) and pos == xml,
               "仪表盘资源存在未知数据段")
        _check(bool(rasters.keys() & _TARGETS.keys()), "未找到受支持的仪表盘组件")
        self._streams = streams
        self._records = records
        self.rasters = MappingProxyType(rasters)

    def _record(self, rid: int) -> bytes:
        s = self._records[rid]
        return self._data[s.start:s.end]

    def _record_bytes(self, rid: int) -> bytes:
        return _inflate(self._record(rid), self._records[rid].size)

    def _structure_id(self) -> str:
        """Hash the XML and immutable part of every entry, excluding sizes
        of compressed streams and physical offsets which move on every edit.
        """
        digest = sha256(self._data[self._xml:])
        for s in self._records.values():
            digest.update(self._data[s.entry:s.entry + 32])
            digest.update(self._data[s.entry + 64:s.entry + 80])
        return digest.hexdigest()

    def _repack_records(self, packed: Mapping[int, bytes]) -> bytes:
        """Relocate checked metadata streams only. Public pixel writes don't use this."""
        if not packed:
            return self._data
        _check(packed.keys() <= self._records.keys(), "仪表盘样式记录不存在")
        out = bytearray(self._data[:self._meta])
        for s in self._records.values():
            payload = packed[s.rid] if s.rid in packed else self._record(s.rid)
            struct.pack_into("<I", out, s.entry + 32, len(payload))
            struct.pack_into("<I", out, s.entry + 48, len(out) - self._meta)
            out.extend(payload)
            out.extend(bytes(-len(out) % 16))
        out.extend(bytes(-len(out) % 128))
        struct.pack_into("<I", out, 28, len(out))
        for offset in (12, 32, 36):
            struct.pack_into("<I", out, offset, self._xml + len(out) - self._body)
        out.extend(self._data[self._body:])
        _check(len(out) <= _MAX_PACKED, "生成的仪表盘文件过大")
        return bytes(out)

    def _packed(self, rid: int) -> bytes:
        s = self._streams[rid]
        return self._data[s.start:s.end]

    def pixels(self, rid: int) -> bytes:
        _check(rid in self.rasters, "仪表盘纹理不存在")
        return _inflate(self._packed(rid), self._streams[rid].size)

    def image(self, rid: int) -> Image.Image:
        data = self.pixels(rid)
        r = self.rasters[rid]
        if r.code == 87:
            return Image.frombytes("RGBA", (r.w, r.h), data, "raw", "BGRA")
        return Image.frombytes("RGBA", (r.w, r.h), data, "bcn", (1 if r.code == 71 else 3,))

    def replace(self, changes: Mapping[int, bytes]) -> bytes:
        """Compress changed pixels only. An unchanged input retains its original zlib stream."""
        edited = {}
        for rid, raw in changes.items():
            _check(rid in _TARGETS and rid in self.rasters, "无效的仪表盘替换目标")
            _check(isinstance(raw, bytes) and len(raw) == self._streams[rid].size,
                   "仪表盘替换数据与原始纹理大小不符")
            if self.pixels(rid) != raw:
                edited[rid] = zlib.compress(raw, 9)
        return self._repack(edited)

    def restore_from(self, original: Bundle, ids: Set[int]) -> bytes:
        """Use the exact source streams, including non-default compression levels."""
        _check(all(rid in _TARGETS and rid in self.rasters and rid in original.rasters for rid in ids),
               "待恢复的仪表盘组件不兼容")
        return self._repack({rid: original._packed(rid) for rid in ids})

    def _repack(self, edited: Mapping[int, bytes], records=None) -> bytes:
        source = self._repack_records(records) if records else self._data
        if not edited:
            return source
        body = struct.unpack_from("<I", source, 28)[0]
        out = bytearray(source[:body])
        for s in self._streams.values():
            payload = edited[s.rid] if s.rid in edited else self._packed(s.rid)
            struct.pack_into("<I", out, s.entry + 36, len(payload))
            struct.pack_into("<I", out, s.entry + 52, len(out) - body)
            out.extend(payload)
            out.extend(bytes(-len(out) % 128))
        for offset in (12, 32, 36):
            struct.pack_into("<I", out, offset, len(out))
        out.extend(self._data[self._xml:])
        _check(len(out) <= _MAX_PACKED, "生成的仪表盘文件过大")
        return bytes(out)

    def validate_against(self, original: Bundle, allowed: Set[int]) -> set[int]:
        """Return changed resource IDs only if the entire file is a legal patch.

        Rebuild from the original using only the permitted candidate streams.
        Exact equality covers both payloads and every byte of the address table,
        metadata, name table and padding, including all unchanged renderables.
        """
        return self._validate_streams(original, allowed, {})

    def _validate_streams(self, original: Bundle, allowed: Set[int], checked_records) -> set[int]:
        """Compare both sections without decompressing an intermediate file."""
        _check(allowed <= _TARGETS.keys(), "仪表盘变更超出允许范围")
        edited = {}
        for rid in allowed:
            if rid in self.rasters and rid in original.rasters:
                packed = self._packed(rid)
                if packed != original._packed(rid):
                    edited[rid] = packed
        _check(original._repack(edited, checked_records) == self._data, "仪表盘包中的非目标资源或索引发生变化")
        return set(edited)
