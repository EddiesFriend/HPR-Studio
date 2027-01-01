"""HPR shared category icons. Read only the takeover copy. In-memory mutations."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from io import BytesIO
import json
import os
from pathlib import Path
import struct
import zlib

import pytest
from PIL import Image, ImageDraw

from hpr import category_icon as ci, decals

ROOT = Path(__file__).resolve().parents[1]
LIB = Path(os.environ.get("HPR_CATEGORY_FIXTURE", ROOT / "backup/2027-01-01/game")) / "DECALLIBRARY"
CAT = LIB / "CAT_10_0_UI.BIN"
FOUR = LIB / "TEX_1286750_1286751_DL.BIN"
FIVE = LIB / "TEX_1286748_1286749_DL.BIN"
I4, I5 = 1286789, 1286792
ERR = decals.DecalError

pytestmark = pytest.mark.skipif(not all(p.is_file() for p in (CAT, FOUR, FIVE)),
                                reason="Requires original read-only category fixtures")


def symbol(colour, box):
    image = Image.new("RGBA", (180, 90))
    ImageDraw.Draw(image).rectangle(box, fill=colour)
    return image


@pytest.fixture(scope="module")
def edits():
    four = ci.replace_tex_icon(FOUR, symbol("#ffa105", (2, 2, 174, 88)))
    five = ci.replace_tex_icon(FIVE.read_bytes(), symbol("#00e9cc", (71, 16, 176, 67)))
    return four, five, ci.sync(CAT, [four, five])


def test_inspect_paths_and_noop():
    for item, num in ((FOUR, I4), (FIVE, I5)):
        assert ci.export(item) == ci.export(CAT, icon_id=num)
        assert ci.export(item.read_bytes(), fmt="dds") == ci.export(CAT.read_bytes(), icon_id=num, fmt="DDS")
        assert ci.extract(CAT, icon_id=num).tobytes() == ci.extract(item).tobytes()
    assert ci.sync(CAT, (f for f in (FOUR, FIVE))) == CAT.read_bytes()
    assert ci.copy_icons(CAT, CAT.read_bytes(), [I5]) == CAT.read_bytes()
    assert ci.validate(CAT.read_bytes(), CAT)["kind"] == "CAT"
    assert ci.diff(CAT, CAT) == ()


def test_batch_and_revert_last_and_first(edits):
    four, five, both = edits
    assert ci.diff(both, CAT) == (I4, I5)
    assert ci.sync(CAT.read_bytes(), [five, four]) == both
    assert ci.sync(both, [four, five]) == both
    assert ci.sync(ci.sync(CAT, [four]), [five]) == both
    ci.validate(both, CAT, icon_ids=[I5, I4])
    only4 = ci.copy_icons(both, CAT, [I5])
    only5 = ci.copy_icons(both, CAT.read_bytes(), [I4])
    assert only4 == ci.sync(CAT, [four])
    assert only5 == ci.sync(CAT, [five])
    assert ci.copy_icons(only4, CAT, [I4]) == CAT.read_bytes()
    assert ci.copy_icons(only5, CAT, [I5]) == CAT.read_bytes()
    assert ci.copy_icons(only5, both, [I4]) == both
    assert ci.copy_icons(both, CAT, [I4, I5]) == CAT.read_bytes()
    for original, updated in zip(decals._parse(CAT).items, decals._parse(both).items, strict=True):
        if original.resource_id not in (I4, I5):
            assert updated == original
    for old, new in ((FOUR, four), (FIVE, five)):
        decals.validate(new, old, allow_icon=True)
        for ch in ("D", "M"):
            assert decals._parse(new).by_role(ch) == decals._parse(old).by_role(ch)


def test_complete_sync_retains_rectangle_and_alpha():
    with Image.open(ROOT / "evidence/decals/marker.png") as image:
        new = decals.replace(FIVE, image, update_icon=True)
    cat = ci.sync(CAT, [new])
    ci.validate(cat, CAT, icon_ids=[I5])
    icon = ci.extract(new)
    assert ci.extract(cat, icon_id=I5).tobytes() == icon.tobytes()
    assert ci.export(cat, icon_id=I5, fmt="DDS") == ci.export(new, fmt="DDS")
    assert icon.getchannel("A").getextrema() == (0, 255)
    rectangle = Image.new("RGBA", (1024, 128), (255, 255, 255, 255))
    result = ci.extract(ci.replace_tex_icon(FIVE, rectangle))
    assert result.getchannel("A").getbbox() == (0, 56, 128, 72)


def test_zlib_only_change_is_visible_and_restorable():
    initial = decals._parse(CAT)
    items = tuple(replace(it, payload=zlib.compress(it.pixels, 0)) if it.resource_id == I5 else it
                  for it in initial.items)
    altered = replace(initial, items=items).repack({})
    assert ci.diff(altered, CAT) == (I5,)
    assert ci.export(altered, icon_id=I5) == ci.export(CAT, icon_id=I5)
    with pytest.raises(ERR, match="未授权"):
        ci.validate(altered, CAT)
    assert ci.copy_icons(CAT, altered, [I5]) == altered
    assert ci.copy_icons(altered, CAT, [I5]) == CAT.read_bytes()


@pytest.mark.parametrize("ids", [(), [I4], [I5], [1286748], [I4, I4], None, 1, "5", [False], [0], [-3],
                                  ["1286792"], [2**32], [float("nan")], [[I5]]])
def test_whitelist_rejects_invalid_or_incomplete_changes(edits, ids):
    with pytest.raises(ERR):
        ci.validate(edits[-1], CAT, icon_ids=ids)


@pytest.mark.parametrize("bad", [(), [I4, I4], [1286748], [None], [1.0], [True], "5", None, 1])
def test_copy_requires_explicit_valid_members(edits, bad):
    with pytest.raises(ERR):
        ci.copy_icons(edits[-1], CAT, bad)


@pytest.mark.parametrize("textures", [[], [FIVE, FIVE], [CAT], [LIB/"ICO_0_DL.BIN"], [b""], None, FIVE])
def test_refuse_missing_or_ambiguous_inputs(textures):
    with pytest.raises(ERR):
        ci.sync(CAT, textures)


def test_refuse_cross_page_transfer_and_ico():
    foreign = LIB / "CAT_11_0_UI.BIN"
    with pytest.raises(ERR):
        ci.sync(foreign, [FIVE])
    with pytest.raises(ERR):
        ci.copy_icons(CAT, foreign, [I5])
    with pytest.raises(ERR):
        ci.diff(CAT, FIVE)
    with pytest.raises(ERR):
        ci.extract(LIB/"ICO_0_DL.BIN")
    with pytest.raises(ERR):
        ci.replace_tex_icon(CAT, symbol("red", (0, 0, 120, 80)))


def test_refuse_wrong_uri_even_when_ids_match():
    altered = FIVE.read_bytes().replace(b"Number_2048_05", b"Number_2048_XX")
    assert decals.inspect(altered)["resource_ids"]["I"] == I5
    with pytest.raises(ERR, match="资源名不一致"):
        ci.sync(CAT, [altered])
    changed = CAT.read_bytes().replace(b"Number_2048_05", b"Number_2048_XX")
    assert decals.inspect(changed)["kind"] == "CAT"
    with pytest.raises(ERR):
        ci.copy_icons(CAT, changed, [I5])
    with pytest.raises(ERR):
        ci.validate(changed, CAT, icon_ids=[I5])


def test_refuse_transparent_or_truncated_icon():
    with pytest.raises(ERR):
        ci.replace_tex_icon(FIVE, Image.new("RGBA", (120, 60)))
    malformed = CAT.read_bytes()[:-5]
    for op in (ci.diff, ci.validate):
        with pytest.raises(ERR):
            op(malformed, CAT)
    parsed = decals._parse(FIVE)
    icon = parsed.by_role("I")
    invisible = parsed.repack({icon.rid: bytes(len(icon.pixels))})
    with pytest.raises(ERR, match="透明"):
        ci.sync(CAT, [invisible])


@pytest.mark.parametrize("source,role,num", [(FIVE, "I", I5), (CAT, "I", None), (CAT, "I", I5 + .01),
                                               (CAT, "M", I4), (CAT, "I", 1286748), (FIVE, "X", None)])
def test_reject_ambiguous_raster_requests(source, role, num):
    with pytest.raises(ERR):
        ci.export(source, role, icon_id=num)
    with pytest.raises(ERR):
        ci.extract(source, role, icon_id=num)


@pytest.mark.parametrize("format_name", ["jpg", "", "webp", None, 1])
def test_reject_other_export_formats(format_name):
    with pytest.raises(ERR):
        ci.export(FIVE, fmt=format_name)


def test_export_all_native_sizes_and_each_mip():
    index = json.loads((ROOT / "RESOURCE_MAP/decals.json").read_text("utf8"))
    samples = {}
    for name, value in index.items():
        samples.setdefault((value["width"], value["height"]), LIB / name)
    assert len(samples) == 6
    for target in samples.values():
        for item in decals._parse(target).items:
            dds = ci.export(target, item.role, fmt="DDS")
            png = ci.export(target, item.role, fmt="PNG")
            assert dds[:4] == b"DDS " and dds[128:] == item.pixels[:item.data_size]
            assert dds[84:88] == (b"DXT5" if item.role == "I" else b"DXT1")
            assert struct.unpack_from("<I", dds, 28)[0] == item.levels
            assert struct.unpack_from("<I", dds, 20)[0] == item.width*item.height // (1 if item.role=="I" else 2)
            assert len(dds) == (22000 if item.role=="I" else 128+item.width*item.height//2)
            for blob, fmt in ((dds, "DDS"), (png, "PNG")):
                with Image.open(BytesIO(blob)) as read:
                    assert read.format == fmt
                    assert read.convert("RGBA").tobytes() == item.decode().tobytes()


def test_concurrent_independent_composition(edits):
    four, five, both = edits
    initial = CAT.read_bytes()
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda order: ci.sync(CAT, order), ([four, five], [five, four])*4))
    assert all(r == both for r in results)
    assert initial == CAT.read_bytes()
