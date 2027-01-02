"""Reversible equipment pictograms for the two verified driving layouts.

The number frames are the existing topmost quads. Their number and its
original frame do not move. Each frame gains a 27 × 18 icon cell. Only
the three local name styles fade; count, recharge and state tracks are
never rebound. The logical HUD editor always sees an ordinary text bundle.
"""
from __future__ import annotations

from hashlib import sha256
import struct
from weakref import WeakKeyDictionary
import zlib

from PIL import Image

from .dashboard_bundle import Bundle, Raster, _check, _inflate
from .equipment_art import ribbon

ART, COUNT = 0xB10F9B20, 0xAEDBFAF0
RACER, COP = 0x0100000100000000 | 792259, 0x0100000100000000 | 792597
SLOTS = {
    RACER: ("hudTurbo", "hudEMP", "hudSpike", "hudJammer"),
    COP: ("hudHeli", "hudEMP", "hudSpike", "hudBlock"),
}
DEFAULT = "#B2FDFF"
SIZE = (90, 60)
# Sixteen transparent pixels outside both the backing and the expanded quads.
# Only icons with custom artwork need this tag. Generated icons keep the
# original tag-free layout and can be identified from the bolt's centre.
TAG = (608, 4, 624, 5)
MAGIC = b"HPRicon1"
LABELS = ((792328, 1.0), (792331, 1.0), (792329, 0.5))
# Number frame objects in the final overlay, order up, left, down, right.
TABLE = {
    RACER: (
        (792279, 0x51f6de38, 0xd550, "e497069238bd28c9dcdcf59ee97c6276c47c8d5808bde8300cefa4d96dd2d8ef"),
        (792282, 0xefbe3b98, 0xd810, "00e1108e7e6e11608b98f56b65f2fa61e46d520eceeedd20e2f37ba83a9aae6c"),
        (792281, 0x0538e6fa, 0xdad0, "1b93f643388ed7443824aaa5d21eb4673d4f3f1fb43c1aa4b1ec8dc89f4abf08"),
        (792280, 0xea6a501b, 0xdd90, "5a4f43617e59cd97ec20f40a5c6e6116a9d95861166c5cf5a23d621f0205fb0e")),
    COP: (
        (792549, 0x13e4fe02, 0xd960, "68e285481352a1e9fb517588bcf748adc7c6f4633492e67b1caf34ab3d6fa3f3"),
        (792552, 0x39d10d34, 0xdc20, "0f63105196ec6cabd3357f932b6aa0122ce7af05c0e4fa55bcb836f89c22e542"),
        (792551, 0xd357d056, 0xdee0, "8adfc0a227aaeefa47790ab84b64929fa4a9ef9b6f6d1f2251c4bc4efb21410d"),
        (792550, 0x3c0566b7, 0xe1a0, "f212d09e83926629171528fe1cd79bc72e524963b9b1329662f2ecfc698dca38")),
}
CENTRES = ((152, 602), (96, 626), (152, 633), (210, 626))
VERTEX = "061216b2cb0a4608bc692e3ddbc692306031bf6ad65de591a099b05360801c6c"
_TEXT = 0x0100000000000000
_CORNERS = ((0, 1), (0, 0), (1, 1), (1, 0))
_UNKNOWN = "装备图标或布局与已验证的版本不一致"
_OCCUPIED = "装备图标区域已有其他内容，请保留原文件并使用文字"
_CACHE: WeakKeyDictionary[Bundle, tuple[Bundle, str, dict[str, bytes]]] = WeakKeyDictionary()


def _role(b):
    groups = b._records.keys() & TABLE.keys()
    _check(len(groups) == 1
           and b.rasters.get(ART) == Raster(1024, 512, 87, 1, "792258_ARGB_0")
           and b.rasters.get(COUNT) == Raster(128, 64, 77, 1, "792278_DXT5_0"), _UNKNOWN)
    return next(iter(groups))


def _check_consumers(b, rid):
    """The four modified mesh streams must have no other consumers."""
    owners = {quad: _TEXT | num for num, quad, *_ in TABLE[rid]}
    found = set()
    for obj, record in b._records.items():
        offset, _, count = struct.unpack_from("<IIH", b._data, record.entry+64)
        if not count:
            continue
        data = b._record_bytes(obj)
        end = offset + count*16
        _check(end <= len(data), _UNKNOWN)
        for target, at, flags in struct.iter_unpack("<QII", data[offset:end]):
            if target in owners:
                _check(obj == owners[target] and target not in found
                       and (at, flags) == (0x80000058, 0), _UNKNOWN)
                found.add(target)
    _check(found == owners.keys(), _UNKNOWN)


def _mesh(b, quad, x, reverse):
    _check(quad in b._streams and quad not in b.rasters and b._streams[quad].size == 128, _UNKNOWN)
    data = bytearray(_inflate(b._packed(quad), 128))
    for j, (u, v) in enumerate(_CORNERS):
        pos = 44 + 16*j
        native = (u*90/128, v*60/64)
        local = ((x + u*90)/1024, (16 + v*120)/512)
        _check(struct.unpack_from("<ee", data, pos) == (local if reverse else native), _UNKNOWN)
        struct.pack_into("<ee", data, pos, *native)
    _check(sha256(data).hexdigest() == VERTEX, _UNKNOWN)
    if not reverse:
        for j, (u, v) in enumerate(_CORNERS):
            struct.pack_into("<ee", data, 44+16*j, (x+u*90)/1024, (16+v*120)/512)
    return data


def _object(b, obj, expected, reverse):
    _check(obj in b._records, _UNKNOWN)
    data = bytearray(b._record_bytes(obj))
    offset, kind, count = struct.unpack_from("<3I", b._data, b._records[obj].entry+64)
    _check(kind == 19 and count == 3 and offset + 48 <= len(data), _UNKNOWN)
    pos = offset + 16
    _check(struct.unpack_from("<Q", data, pos)[0] == (ART if reverse else COUNT), _UNKNOWN)
    struct.pack_into("<Q", data, pos, COUNT)
    _check(sha256(data).hexdigest() == expected, _UNKNOWN)
    if not reverse:
        struct.pack_into("<Q", data, pos, ART)
    return data


def artwork(image: Image.Image) -> bytes:
    """Return a canonical cell without hidden RGB, or no override."""
    _check(image.mode == "RGBA" and image.size == SIZE, _UNKNOWN)
    alpha = image.getchannel("A")
    if not alpha.getbbox():
        return b""
    result = image.copy()
    result.paste((0, 0, 0, 0), mask=alpha.point(lambda a: 0 if a else 255))
    return result.tobytes()


def _tag(role, color, bits, strip):
    header = MAGIC + (b"COPS" if role == COP else b"RACE") + bytes([bits]) + bytes.fromhex(color[1:])
    raw = header + sha256(header + strip.tobytes()).digest()
    image = Image.frombytes("RGB", (16, 1), raw)
    image.putalpha(0)
    return image


def _custom(pixels, role):
    tag = pixels.crop(TAG).convert("RGB").tobytes()
    if tag.startswith(MAGIC):
        bits = tag[12]
        _check(0 < bits <= 15, _UNKNOWN)
        color = "#" + tag[13:16].hex().upper()
        custom = {}
        for i, key in enumerate(SLOTS[role]):
            if bits & (1 << i):
                x, y = 608 + 104*i, 76 if i == 2 else 16
                custom[key] = artwork(pixels.crop((x, y, x+90, y+60)))
                _check(bool(custom[key]), _UNKNOWN)
        return color, custom
    pixel = pixels.getpixel((757, 46))
    _check(pixel[3] == 255, _UNKNOWN)
    return "#" + bytes(pixel[:3]).hex().upper(), {}


def _toggle(b: Bundle, color: str, reverse: bool, custom: dict[str, bytes]) -> Bundle:
    rid = _role(b)
    _check_consumers(b, rid)
    strip = ribbon(rid == COP, color)
    pixels = b.image(ART)
    _check(custom.keys() <= set(SLOTS[rid]), _UNKNOWN)
    if custom:
        bits = 0
        for i, key in enumerate(SLOTS[rid]):
            if key in custom:
                cell = Image.frombytes("RGBA", SIZE, custom[key])
                _check(artwork(cell) == custom[key], _UNKNOWN)
                strip.paste(cell, (90*i, 0))
                bits |= 1 << i
        tag = _tag(rid, color, bits, strip)
        blank = Image.new("RGBA", tag.size)
        _check(pixels.crop(TAG).tobytes() == (tag if reverse else blank).tobytes(),
               _UNKNOWN if reverse else _OCCUPIED)
        pixels.paste(blank if reverse else tag, TAG)
    count = b.image(COUNT).crop((0, 0, 90, 60))
    records, gpu = {}, {}
    layout = bytearray(b._record_bytes(rid))
    for num, opacity in LABELS:
        key = _TEXT | num
        _check(key in b._records, _UNKNOWN)
        raw = bytearray(b._record_bytes(key))
        _check(raw[0x60:0x64] == struct.pack("<f", 0.0 if reverse else opacity), _UNKNOWN)
        struct.pack_into("<f", raw, 0x60, opacity if reverse else 0.0)
        records[key] = zlib.compress(raw, 9)
    for i, (num, quad, off, expected) in enumerate(TABLE[rid]):
        x, y = CENTRES[i]
        new_y = y + (9 if i == 2 else -9)
        _check(off + 0x108 <= len(layout)
               and struct.unpack_from("<ii", layout, off+0x9C) == (x, new_y if reverse else y)
               and struct.unpack_from("<i", layout, off+0x84)[0] == (36 if reverse else 18), _UNKNOWN)
        struct.pack_into("<i", layout, off+0xA0, y if reverse else new_y)
        struct.pack_into("<i", layout, off+0x84, 18 if reverse else 36)
        left = 608 + i*104
        box = (left, 16, left+90, 136)
        empty = Image.new("RGBA", (90, 120))
        tile = empty.copy()
        tile.paste(count, (0, 0 if i == 2 else 60))
        tile.paste(strip.crop((i*90, 0, (i+1)*90, 60)), (0, 60 if i == 2 else 0))
        _check(pixels.crop(box).tobytes() == (tile if reverse else empty).tobytes(),
               _UNKNOWN if reverse else _OCCUPIED)
        pixels.paste(empty if reverse else tile, box)
        records[_TEXT | num] = zlib.compress(_object(b, _TEXT | num, expected, reverse), 9)
        gpu[quad] = zlib.compress(_mesh(b, quad, left, reverse), 9)
    records[rid] = zlib.compress(layout, 9)
    gpu[ART] = zlib.compress(pixels.tobytes("raw", "BGRA"), 9)
    # Normalization must not accidentally accept an unrelated recompression.
    _check(all(zlib.compress(b._record_bytes(k), 9) == b._record(k) for k in records)
           and all(zlib.compress(_inflate(b._packed(k), b._streams[k].size), 9) == b._packed(k) for k in gpu), _UNKNOWN)
    return Bundle(b._repack(gpu, records))


def decode(b: Bundle) -> tuple[Bundle, str, dict[str, bytes]]:
    if ART not in b.rasters or not TABLE.keys() & b._records.keys():
        return b, "stock", {}
    cached = _CACHE.get(b)
    if cached is not None:
        return cached
    # Do not interpret arbitrary artwork as a Studio marker. The first frame
    # must actually reference this atlas before exact verification can begin.
    groups = TABLE.keys() & b._records.keys()
    if len(groups) != 1:
        return b, "stock", {}
    rid, = groups
    obj = _TEXT | TABLE[rid][0][0]
    if obj not in b._records:
        return b, "stock", {}
    offset, = struct.unpack_from("<I", b._data, b._records[obj].entry+64)
    desc = b._record_bytes(obj)
    if desc[offset+16:offset+24] != struct.pack("<Q", ART):
        return b, "stock", {}
    color, custom = _custom(b.image(ART), rid)
    result = _toggle(b, color, True, custom), color, custom
    _CACHE[b] = result
    return result


def encode(b: Bundle, color: str, custom: dict[str, bytes]) -> Bundle:
    if color == "stock":
        _check(not custom, _UNKNOWN)
        return b
    return _toggle(b, color, False, custom)
