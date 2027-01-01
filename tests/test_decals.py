"""Decal regression suite. Mutations touch memory or test copies, never the game."""
from __future__ import annotations

import collections
import hashlib
import json
import os
import struct
import tempfile
import zlib
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from hpr import decals, images

ROOT = Path(__file__).resolve().parents[1]
GAME = Path(os.environ.get("HPR_GAME") or ROOT / "backup/2027-01-01/game")
LIB = GAME / "DECALLIBRARY"
FIVE = "TEX_1286748_1286749_DL.BIN"
EVIDENCE = ROOT / "evidence" / "decals"
MAP = ROOT / "RESOURCE_MAP" / "decals.json"


def sample(name: str) -> Path:
    path = LIB / name
    if not path.is_file():
        pytest.skip("Use HPR_GAME to point to an HPR installation or a read-only copy")
    return path


@pytest.fixture(scope="module")
def original() -> bytes:
    return sample(FIVE).read_bytes()


@pytest.fixture(scope="module")
def chart() -> Image.Image:
    if not (EVIDENCE / "marker.png").is_file():
        pytest.skip("Requires the local decal comparison marker")
    with Image.open(EVIDENCE / "marker.png") as im:
        return im.convert("RGBA")


@pytest.fixture(scope="module")
def changed(original, chart) -> bytes:
    return decals.replace(original, chart)


@pytest.fixture()
def folder():
    root = ROOT / "tmp" / "decals"
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix="测试贴图 ") as directory:
        yield Path(directory)


def test_digit_five_identity(original):
    info = decals.validate(original)
    assert info["kind"] == "TEX" and info["editable"]
    assert info["name"] == "数字 5"
    assert info["category_id"] == 10
    assert info["stem"] == "Number_2048_05"
    assert info["internal_ids"] == {"D": "24_AB_02_35", "M": "15_C7_00_BF", "I": "57_2C_4D_49"}
    assert info["resource_ids"] == {"D": 1286748, "M": 1286749, "I": 1286792}
    assert (info["width"], info["height"], info["format"], info["levels"]) == (1024, 1024, "BC1", 1)
    parsed = decals._parse(original)
    assert parsed.repack({}) == original
    for role in ("D", "M"):
        assert parsed.by_role(role).data_size == 524288
    icon = parsed.by_role("I")
    assert (icon.data_size, len(icon.pixels), icon.levels) == (21872, 21888, 8)
    assert icon.pixels[-16:] == bytes(16)
    color, control = (decals.raster(original, role) for role in ("D", "M"))
    expected = color.copy()
    expected.putalpha(control.getchannel("G"))
    assert decals.preview(original).tobytes() == expected.tobytes()
    assert decals.preview(original, 177).size == (177, 177)


def test_digit_five_markers_and_control(original, changed, chart):
    assert changed != original
    assert decals.validate(changed, original) == decals.inspect(original)
    assert decals._parse(original).by_role("I").payload == decals._parse(changed).by_role("I").payload
    view = decals.preview(changed)
    mask = decals.raster(changed, "M")
    assert view.mode == "RGBA" and view.size == chart.size
    assert mask.getextrema() == ((0, 0), (0, 255), (255, 255), (255, 255))
    assert mask.getpixel((0, 0))[:3] == (0, 0, 255)
    assert mask.getpixel((512, 200))[:3] == (0, 255, 255)
    for n in range(6):
        pt = (137 + n * 148, 764)
        actual = view.getpixel(pt)
        expected = chart.getpixel(pt)
        assert max(abs(a - b) for a, b in zip(actual, expected)) <= 10
    assert view.getpixel((0, 0))[3] == 0
    assert view.getpixel((512, 200))[0] > 240
    assert view.getpixel((512, 950))[3] == 0


def test_icon_is_explicit_and_verifiable(original, changed, chart):
    all_changed = decals.replace(original, chart, update_icon=True)
    assert all_changed != changed
    with pytest.raises(decals.DecalError, match="图标"):
        decals.validate(all_changed, original)
    decals.validate(all_changed, original, allow_icon=True)
    before = decals._parse(original).by_role("I")
    after = decals._parse(all_changed).by_role("I")
    assert after.pixels != before.pixels
    assert len(before.pixels) == len(after.pixels)
    assert after.pixels[-16:] == before.pixels[-16:] == bytes(16)
    assert after.uri == before.uri
    assert after.decode().getchannel("A").getextrema() == (0, 255)
    offset = 0
    for n, length in enumerate((16384, 4096, 1024, 256, 64, 16, 16, 16)):
        size = (128 >> n, 128 >> n)
        frame = Image.frombytes("RGBA", size, after.pixels[offset:offset + length], "bcn", (3, "DXT5"))
        assert frame.getbbox()
        offset += length
    assert offset == after.data_size


def test_wrong_resource_and_wrong_filename_rejected(original, changed, folder):
    with pytest.raises(decals.DecalError, match="资源名称或 ID"):
        decals.validate(changed, sample("TEX_1286750_1286751_DL.BIN"))
    bad_name = folder / "TEX_1286750_1286751_DL.BIN"
    bad_name.write_bytes(original)
    with pytest.raises(decals.DecalError, match="文件名"):
        decals.inspect(bad_name)
    moved = folder / "原始贴图 5.bin"
    moved.write_bytes(original)
    assert decals.inspect(moved)["name"] == "数字 5"
    assert decals.inspect(str(moved))["category_id"] == 10


@pytest.mark.parametrize("name, kind, size", [
    ("CAT_10_0_UI.BIN", "CAT", (768, 640)),
    ("ICO_0_DL.BIN", "ICO", (256, 128)),
])
def test_catalogs_and_editor_icons_are_read_only(name, kind, size, chart):
    path = sample(name)
    raw = path.read_bytes()
    info = decals.validate(path)
    assert info["kind"] == kind and not info["editable"]
    assert decals.preview(raw).size == size
    assert decals._parse(path).repack({}) == raw
    with pytest.raises(decals.DecalError, match="TEX"):
        decals.replace(raw, chart, update_icon=True)
    assert path.read_bytes() == raw


@pytest.mark.parametrize("id_pair, role_order", [
    ("1285535_1285536", "MDI"), ("1285537_1285538", "DIM"),
    ("1285539_1285540", "DMI"), ("1285543_1285544", "IMD"),
    ("1285551_1285552", "IDM"), ("1285563_1285564", "MID"),
])
def test_all_observed_storage_orders(id_pair, role_order, chart):
    raw = sample(f"TEX_{id_pair}_DL.BIN").read_bytes()
    bundle = decals._parse(raw)
    assert "".join(item.role for item in bundle.items) == role_order
    assert bundle.repack({}) == raw
    out = decals.replace(raw, chart)
    updated = decals._parse(out)
    assert [item.rid for item in bundle.items] == [item.rid for item in updated.items]
    assert decals.validate(out, raw)["editable"]
    assert bundle.by_role("I").payload == updated.by_role("I").payload


@pytest.mark.parametrize("id_pair,size", [
    ("1285535_1285536", (1024, 1024)), ("1285339_1285340", (1024, 512)),
    ("1285483_1285484", (1024, 256)), ("1285897_1285898", (512, 512)),
    ("1273799_1273798", (512, 256)), ("1286491_1286490", (1024, 128)),
])
def test_sizes_and_transparent_contain(id_pair, size):
    path = sample(f"TEX_{id_pair}_DL.BIN")
    raw = path.read_bytes()
    picture = Image.new("RGB", (33, 33), "red")
    out = decals.replace(raw, picture)
    assert decals.validate(out, raw)["editable"]
    view = decals.preview(out)
    assert view.size == size
    w, h = size
    assert view.getbbox() == ((w - h) // 2, 0, (w + h) // 2, h)
    red, green, blue, a = view.getpixel((w // 2, h // 2))
    assert red >= 248 and green < 8 and blue < 8 and a == 255
    assert path.read_bytes() == raw


def test_control_variants_can_receive_new_coverage(chart):
    path = next(LIB.glob("TEX_1285168_*.BIN"), None)
    if not path:
        pytest.skip("HPR control-channel sample is missing")
    original = path.read_bytes()
    prior = decals.raster(original, "M")
    result = decals.replace(original, chart)
    mask = decals.raster(result, "M")
    assert mask.getchannel("R").getextrema() == (0, 0)
    assert mask.getchannel("B").getextrema() == (255, 255)
    assert tuple(mask.getchannel("G").getextrema()) == (0, 255)
    assert decals.raster(original, "M").tobytes() == prior.tobytes()
    assert decals.validate(result, original)["resource_ids"]["D"] == 1285168


@pytest.mark.parametrize("format", ["PNG", "WEBP", "JPEG"])
def test_high_resolution_chinese_paths_and_interactive_edit(original, chart, folder, format):
    path = folder / f"新年 贴图　05.{format.lower()}"
    source = chart.convert("RGB") if format == "JPEG" else chart
    source.resize((4096, 2160)).save(path, format=format)
    edit = images.render(
        images.read_image(path), (1024, 1024),
        {"x": .075, "y": -.125, "fit": "contain", "zoom": .75, "angle": 30}, transparent=True,
    )
    assert edit.getbbox()
    out = decals.replace(original, edit)
    actual = decals.preview(out)
    assert actual.size == edit.size
    delta = ImageChops.difference(actual.getchannel("A"), edit.getchannel("A"))
    assert sum(i * n for i, n in enumerate(delta.histogram())) / 1024 ** 2 < 2
    assert decals.validate(out, original)["name"] == "数字 5"


def test_extreme_ratio_and_invisible_edits(original):
    strip = Image.new("RGB", (1, 32768), "white")
    view = decals.preview(decals.replace(original, strip))
    assert view.getbbox() == (511, 0, 512, 1024)
    with pytest.raises(decals.DecalError, match="完全透明"):
        decals.replace(original, Image.new("RGBA", (800, 800), (220, 50, 50, 0)))
    with pytest.raises(decals.DecalError, match="不可见"):
        decals.replace(original, Image.new("RGBA", (256, 256), (220, 50, 50, 1)))
    with pytest.raises(decals.DecalError, match="正整数"):
        decals.preview(original, 0)
    with pytest.raises(decals.DecalError, match="唯一"):
        decals.raster(original, "X")


@pytest.mark.parametrize("off, val", [
    (0x00, 0), (0x04, 2), (0x08, 3), (0x0C, 1), (0x10, 0), (0x10, 0xffffffff),
    (0x14, 0), (0x18, 0), (0x1C, 2), (0x20, 0), (0x24, 0), (0x28, 8), (0x2C, 1),
    (0x30, 0), (0x34, 1), (0x40, 96), (0x44, 0x4fffffff), (0x50, 0xfffffff),
    (0x54, 0xfffffff), (0x60, 128), (0x64, 128), (0x74, 2),
])
def test_bad_offsets_sizes_and_non_pc_layout(original, off, val):
    broken = bytearray(original)
    struct.pack_into("<I", broken, off, val)
    with pytest.raises(decals.DecalError):
        decals.inspect(bytes(broken))


@pytest.mark.parametrize("cut", [0, 2, 47, 48, 287, 511, 6656, -3, -1])
def test_truncation(original, cut):
    with pytest.raises(decals.DecalError):
        decals.validate(original[:cut])


@pytest.mark.parametrize("old, new", [
    (b'id="3502ab24"', b'id="494d2c57"'),
    (b'id="3502ab24"', b'id="invalid!"'),
    (b"1286749", b"1286748"),
    (b"Number_2048_05_M", b"Number_2048_06_M"),
    (b"Number_2048_05_M", b"Number_2048_05_D"),
    (b"Number_2048_05_I", b"Number_2048_05_X"),
    (b"RwRaster", b"RwRaster2"),
    (b"WrapEditor", b"OtherMenu"),
    (b"<ResourceStringTable>", b"<!DOCTYPE a><ResourceStringTable>"),
    (b"</ResourceStringTable>", b"</Bad>"),
    (b"Number_2048_05_I", b"\xff_I"),
])
def test_bad_resource_names(original, old, new):
    assert old in original
    with pytest.raises(decals.DecalError):
        decals.validate(original.replace(old, new, 1))


def test_zlib_integrity_and_excess_data(original):
    damaged = bytearray(original)
    offset = decals._parse(original).pixel_start
    length = struct.unpack_from("<I", original, 0x54)[0]
    damaged[offset + length - 1] ^= 1
    with pytest.raises(decals.DecalError, match="压缩流"):
        decals.validate(bytes(damaged))
    padding = bytearray(original)
    padding[offset + length] = 11
    with pytest.raises(decals.DecalError, match="对齐"):
        decals.inspect(bytes(padding))
    exact = zlib.compress(b"a" * 300)
    assert decals._inflate(exact, 300) == b"a" * 300
    for blob, size in [(exact, 299), (exact, 301), (exact[:-1], 300), (exact + b"xx", 300),
                       (exact + exact, 300), (zlib.compress(bytes(1024 * 1024)), 96)]:
        with pytest.raises(decals.DecalError):
            decals._inflate(blob, size)


@pytest.mark.parametrize("offset,val", [(0x2C, 77), (0x31, 2), (0x34, 23), (0x3D, 3)])
def test_wrong_raster_descriptor(original, offset, val):
    header = bytearray(original)
    start = struct.unpack_from("<I", original, 0x18)[0]
    length = struct.unpack_from("<I", original, 0x50)[0]
    limit = struct.unpack_from("<I", original, 0xB0)[0]
    desc = bytearray(zlib.decompress(original[start:start + length]))
    desc[offset] = val
    raw = zlib.compress(bytes(desc), 9)
    assert len(raw) <= limit
    header[start:start + limit] = raw.ljust(limit, b"\0")
    struct.pack_into("<I", header, 0x50, len(raw))
    with pytest.raises(decals.DecalError):
        decals.validate(bytes(header))


def test_pixel_tail_and_unauthorized_change_rejected(original):
    bundle = decals._parse(original)
    icon = bundle.by_role("I")
    dirty = icon.pixels[:-1] + b"x"
    with pytest.raises(decals.DecalError, match="未知"):
        decals.inspect(bundle.repack({icon.rid: dirty}))
    with pytest.raises(decals.DecalError):
        bundle.repack({icon.rid: dirty[:-1]})
    with pytest.raises(decals.DecalError):
        bundle.repack({0: b""})
    other_name = original.replace(b"Number_2048", b"Changed_2048")
    assert decals.inspect(other_name)["kind"] == "TEX"
    with pytest.raises(decals.DecalError, match="名称或 ID"):
        decals.validate(other_name, original)


def test_live_catalog_matches_captured_ids_and_not_inferred_positions():
    from research.decals.build_map import load_captions
    captions = load_captions()
    catalog = json.loads(MAP.read_text(encoding="utf-8"))
    assert catalog[FIVE]["cat_file"] == "CAT_10_0_UI.BIN"
    assert catalog[FIVE]["name"] == "数字 5"
    ids = set()
    names = set()
    names_en = set()
    per_cat = collections.defaultdict(dict)
    for filename, row in catalog.items():
        rid = row["resource_ids"]
        assert filename == f"TEX_{rid['D']}_{rid['M']}_DL.BIN"
        assert row["name"] and row["name_en"]
        assert (row["category_id"], row["name"]) not in names
        names.add((row["category_id"], row["name"]))
        assert (row["category_id"], row["name_en"]) not in names_en
        names_en.add((row["category_id"], row["name_en"]))
        if row["name_source"] == "icon_caption":
            full_key = "/".join(row[field] for field in ("folder", "subgroup", "stem"))
            assert captions[full_key, row["internal_ids"]["D"]] == (row["name"], row["name_en"])
        assert rid["I"] not in ids
        ids.add(rid["I"])
        per_cat[row["cat_file"]][row["archive_slot"]] = row["internal_ids"]["I"]
    for cat, positions in per_cat.items():
        info = decals.inspect(sample(cat))
        assert list(dict(sorted(positions.items())).values()) == info["internal_ids"]


def test_copy_audit_covers_catalog_without_changing_originals():
    audit_path = EVIDENCE / "replacement-audit.json"
    inventory_path = EVIDENCE / "inventory.json"
    if not audit_path.exists() or not inventory_path.exists():
        pytest.skip("Run build_map.py and audit_replacements.py to generate research evidence")
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    catalog = json.loads(MAP.read_text(encoding="utf-8"))
    assert not audit["summary"]["failures"]
    assert audit["summary"]["input_chart_sha256"] == hashlib.sha256((EVIDENCE / "marker.png").read_bytes()).hexdigest()
    assert set(audit["rows"]) == set(catalog)
    for filename, row in audit["rows"].items():
        assert row["before"] == inventory[filename]["sha256"]
        assert row["after"] != row["before"]
        assert row["alpha_mae"] < 3


def test_static_layout_binding_evidence():
    screen = GAME / "UI" / "SCREENS" / "WRAPEDITOR.BNDL"
    if not screen.is_file() or not (EVIDENCE / "layout.json").is_file():
        pytest.skip("Layout evidence or WRAPEDITOR.BNDL not available")
    from research.decals.layout import layout
    report = layout(GAME)
    expected = json.loads((EVIDENCE / "layout.json").read_text(encoding="utf-8"))
    assert report == expected
    assert [r["binding"] for r in report["thumbnail_slots"] if r["selectable"]] == list(range(4, 28))
    tabs = report["category_tabs"]
    assert [tab["glyph"] for tab in tabs[:2]] == ["三角形", "五角星"]
    assert [tab["glyph"] for tab in tabs[-2:]] == ["T", "飘旗"]
    assert tabs[10]["resource_id"] == 1275276


@pytest.mark.parametrize("category", [1, 5, 7, 10, 11])
def test_icon_matcher_preserves_colour_variants_and_duplicate_groups(category):
    """Checks with real CAT rasters over display mattes, independent of game captures."""
    from research.decals.match_grid import IconSet
    sample("CAT_10_0_UI.BIN")
    bank = IconSet(GAME, category)
    for shade in ("#1e2733", "#aeb8bf"):
        clips = []
        for image in bank.images:
            tile = Image.new("RGB", image.size, shade)
            tile.paste(image, mask=image)
            clips.append(tile)
        scores = bank.similarity(clips)
        for index, match in enumerate(scores.argmax(axis=1)):
            source, candidate = bank.items[index], bank.items[match]
            if source["file"] != candidate["file"]:
                assert candidate["file"] in source["same_artwork"]
                assert source["file"] in candidate["same_artwork"]
                assert bank.images[index].tobytes() == bank.images[match].tobytes()
                assert scores[index, index] == pytest.approx(scores[index, match], abs=.001)
