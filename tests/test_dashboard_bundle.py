"""Mixed HUD stream integrity, including generated examples without game data."""
from __future__ import annotations

from pathlib import Path
import os
import struct
import zlib

import pytest

from hpr.dashboard_bundle import Bundle

POINTER = 0x292259A9
WRENCH = 0x3F3EBCE7
BACK = 0x9EA62FD5
NITRO = 0xFBA0B311
LEFT = 0xD4AA1061
RIGHT = 0xEDA161FE
RED = 0xC629AA8F
ARC = 0x10292836
DIAL = {POINTER, BACK, NITRO, LEFT, RED}
DAMAGE = {WRENCH, ARC, RIGHT}
TARGETS = DIAL | DAMAGE
UNRELATED = 0x11223344
BLUE = b"\xff\0\0\xff" * (32 * 256)
GREEN = b"\0\xff\0\xff" * (64 * 64)


def _texture(w: int, h: int, code=87) -> bytes:
    result = bytearray(96)
    struct.pack_into("<I", result, 12, 7)
    struct.pack_into("<II4H", result, 44, code, 16, w, h, 1, 1)
    result[61] = 1
    return bytes(result)


def sample(*, name="792138_ARGB_0", width=32, level=1, render=b"r" * 128,
           other=b"i" * 128, extra_stream=b"", padding=b"\0") -> bytes:
    entries = [
        (POINTER, 1, name, _texture(width, 256), bytes(32 * 256 * 4)),
        (0x292259AA, 5, "205.renderablesource", b"h" * 240, render),
        (0x01000000000001BD, 19, "GameChanger", b"x" * 128, b""),
        (WRENCH, 1, "824668_ARGB_0", _texture(64, 64), bytes(64 * 64 * 4)),
        (UNRELATED, 1, "124_ARGB_0", _texture(8, 4), other),
    ]
    names = ['<ResourceStringTable>', '<Resource id="ff8b70e7" type="RwMaterial" name="outside"/>']
    kinds = {1: "RwRaster", 5: "Renderable", 19: "GeneSysInstance"}
    table, metadata, gpu = bytearray(), bytearray(), bytearray()
    for rid, kind, label, desc, pixels in entries:
        names.append(f'<Resource id="{rid:016x}" type="{kinds[kind]}" name="{label}"/>')
        head = zlib.compress(desc, level)
        payload = zlib.compress(pixels, level) if pixels else b""
        if rid == POINTER:
            payload += extra_stream
        table.extend(struct.pack(
            "<Q18I", rid, 0, 0, (3 if kind == 1 else 4) << 28 | len(desc),
            0x40000000 | len(pixels) if pixels else 0, 0, 0, len(head), len(payload), 0, 0,
            len(metadata), len(gpu) if pixels else 0, 0, 0, 0, kind, 0, 0,
        ))
        metadata.extend(head)
        metadata.extend(bytes(-len(metadata) % 16))
        gpu.extend(payload)
        gpu.extend(padding * (-len(gpu) % 128))
    names.append("</ResourceStringTable>\n\0")
    meta = 48 + len(table)
    metadata.extend(bytes(-(meta + len(metadata)) % 128))
    body = meta + len(metadata)
    end = body + len(gpu)
    header = struct.pack("<4s11I", b"bnd2", 3, 1, end, len(entries), 48, meta, body, end, end, 47, 0)
    return header + table + metadata + gpu + "\n".join(names).encode()


def test_noop_and_raw_gpu_order():
    raw = sample()
    b = Bundle(raw)
    assert b.replace({}) == b.replace({POINTER: b.pixels(POINTER)}) == raw
    assert b.validate_against(b, set()) == set()
    assert b.rasters[POINTER].name == "792138_ARGB_0"
    assert b.image(POINTER).size == (32, 256)
    assert b.image(POINTER).getpixel((0, 0)) == (0, 0, 0, 0)
    assert Bundle(b.replace({POINTER: BLUE})).image(POINTER).getpixel((0, 0)) == (0, 0, 255, 255)


def test_multiple_changes_restore_exact_nondefault_compression():
    raw = sample(level=1)
    original = Bundle(raw)
    fill = bytes(range(256)) * 128
    patched = original.replace({POINTER: fill, WRENCH: GREEN})
    assert len(patched) != len(raw)
    current = Bundle(patched)
    assert current.validate_against(original, TARGETS) == {POINTER, WRENCH}
    assert current.pixels(POINTER) == fill
    assert current.pixels(UNRELATED) == original.pixels(UNRELATED)
    partial = Bundle(current.restore_from(original, {POINTER}))
    assert partial.validate_against(current, {POINTER}) == {POINTER}
    assert partial.validate_against(original, TARGETS) == {WRENCH}
    assert partial.pixels(WRENCH) == GREEN
    assert partial.restore_from(original, {WRENCH}) == raw
    assert current.restore_from(original, {POINTER, WRENCH}) == raw
    with pytest.raises(ValueError):
        current.validate_against(original, {POINTER})


@pytest.mark.parametrize("kwargs", [
    {"name": "792134_ARGB_0"}, {"width": 31}, {"width": 16}, {"padding": b"\x01"},
    {"extra_stream": zlib.compress(b"unexpected")}, {"extra_stream": b"z"},
])
def test_reject_damaged_streams_or_identity(kwargs):
    with pytest.raises(ValueError):
        Bundle(sample(**kwargs))


@pytest.mark.parametrize(("offset", "value"), [
    (0, 1), (4, 1), (8, 2), (12, 0), (16, 99999999), (20, 44), (24, 0), (28, 0), (32, 0),
    (36, 0), (40, 9), (44, 5), (48, WRENCH), (52, 1), (64, 0x3000005F), (68, 0x4FFFFFFF),
    (72, 1), (80, 0), (84, 99999999), (96, 3), (100, 4), (116, 5),
])
def test_bounds_and_index(offset, value):
    damaged = bytearray(sample())
    struct.pack_into("<I", damaged, offset, value)
    with pytest.raises(ValueError):
        Bundle(bytes(damaged))


def test_truncated_corrupt_or_ambiguous():
    good = sample()
    body = struct.unpack_from("<I", good, 28)[0]
    for corrupt in (
        b"", good[:20], good[:-1], good[:-8] + b"\0", good + b"\0",
        good[:body] + b"\0" + good[body+1:],
        good.replace(b'<ResourceStringTable>', b'<!DOCTYPE x><ResourceStringTable>'),
        good.replace(b'ff8b70e7', b'292259a9'),
        good.replace(b'RwMaterial', b'RwRaster'),
    ):
        with pytest.raises(ValueError):
            Bundle(corrupt)


def test_non_target_must_remain_identical_even_when_well_formed():
    raw = sample()
    before = Bundle(raw)
    for data in (sample(render=b"x" * 128), sample(other=b"o" * 128),
                 raw.replace(b"outside", b"another"), sample(level=6)):
        other = Bundle(data)
        with pytest.raises(ValueError):
            other.validate_against(before, TARGETS)
    for changes in ({UNRELATED: bytes(128)}, {BACK: BLUE}, {POINTER: b""}, {POINTER: bytes(36000)}):
        with pytest.raises(ValueError):
            before.replace(changes)
    with pytest.raises(ValueError):
        before.validate_against(before, TARGETS | {UNRELATED})
    with pytest.raises(ValueError):
        before.restore_from(before, {UNRELATED})


GROUPS = ("1091104", "1091124", "1091125", "204710", "204780", "224740",
          "256241", "590257", "597558", "649577", "821138")
LAYOUTS = ("792144", "792539", "792252", "792513")


@pytest.mark.parametrize("stem", GROUPS + LAYOUTS)
def test_local_bundle_in_memory_roundtrip(stem):
    root = Path(os.environ.get("HPR_GAME") or Path(__file__).resolve().parents[1] / "backup/2027-01-01/game")
    path = root / "UI" / ("GROUPS" if stem in GROUPS else "LAYOUTS") / (stem + ".BNDL")
    if not path.is_file():
        pytest.skip("Set HPR_GAME to an HPR PC game installation or a local copy")
    raw = path.read_bytes()
    original = Bundle(path)
    ids = DIAL if stem in {"597558", "792144", "792539"} else DAMAGE if stem in {"792252", "792513"} else TARGETS
    assert original.rasters.keys() & TARGETS == ids
    changes = {}
    for rid in ids:
        image = original.image(rid)
        r = original.rasters[rid]
        pixels = original.pixels(rid)
        assert image.mode == "RGBA" and image.size == (r.w, r.h) and r.mips == 1
        if r.code == 87:
            assert image.tobytes("raw", "BGRA") == pixels
        changes[rid] = bytes([pixels[0] ^ 255]) * len(pixels)
    patched = Bundle(original.replace(changes))
    assert patched.validate_against(original, TARGETS) == ids
    assert all(patched.pixels(i) == data for i, data in changes.items())
    assert all(patched.pixels(i) == original.pixels(i) for i in original.rasters.keys() - ids)
    first = min(ids)
    partial = Bundle(patched.restore_from(original, {first}))
    assert partial.validate_against(patched, ids) == {first}
    assert partial.restore_from(original, ids) == raw
