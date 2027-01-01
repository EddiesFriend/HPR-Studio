"""Typed HUD appearance fields. Optional integration uses read-only local fixture inputs."""
from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
import struct
import zlib

import pytest
from PIL import Image

from hpr import dashboard, dashboard_api, dashboard_style as style, stock, vault
from hpr.dashboard_bundle import Bundle
from hpr.store import draft_revision
from hpr.tasks import Task
from research import qa_studio_fixtures as qa
from research.qa_studio_fixtures import lab


def _fixture(rel):
    path = os.environ.get("HPR_DASHBOARD_GAME")
    if not path:
        pytest.skip("Set HPR_DASHBOARD_GAME to a local PC resource snapshot")
    return (Path(path) / rel).read_bytes()


def _replace_record(b, rid, at, payload, *, level=9):
    raw = bytearray(b._record_bytes(rid))
    raw[at:at+len(payload)] = payload
    return Bundle(b._repack_records({rid: zlib.compress(raw, level)}))


@pytest.mark.parametrize("bad", [
    None, [], {"speed": []}, {"gear": {"color": "#32E9D1"}}, {"speed": {"color": "#abc"}},
    {"speed": {"color": "#32E9D100"}}, {"gear": {"palette": "TO,HUD_RACER"}},
    {"speed": {"font": 232330}}, {"speed": {"top": 0}}, {"needle": {"tint": True}},
    {"odo": {"x": 1.0}}, {"speed": {"x": -4}}, {"gear": {"y": False}}, {"odo": {"size": 116}},
    {"speed": {"size": 101}}, {"gear": {"size": 79}}, {"odo": {"size": float("nan")}},
    {"speed": {"opacity": 49}}, {"gear": {"opacity": 50}}, {"odo": {"opacity": 101}},
    {"speed": {"overspeed": "#ED311C"}}, {"speed": {"overspeed": "TO,POSITIVE"}},
    {"speed": {"overspeed": "#00cc00"}}, {"gear": {"overspeed": "#00CC00"}},
    {"layout": {"color": "#FF00FF"}}, {"needle": {"path": "test"}}, {"face": {}},
])
def test_no_freeform_metadata(bad):
    with pytest.raises(ValueError):
        style.check(bad)


def test_all_channel_values_and_locale_encodings_are_canonical():
    f = style._Field("speed", "color", 0, "#FFFFFF")
    for i in range(256):
        color = f"#{i:02X}{(255-i):02X}{(i ^ 0x55):02X}"
        assert f.get(f.encode(color.lower())) == color
    for invalid in (b"\0\0\0\x80", b"\x01\0\0\0", struct.pack("<f", float("nan"))):
        with pytest.raises(ValueError):
            f.get(invalid * 3)
    for fields in style._FIELDS.values():
        occupied = set()
        for field in fields:
            scope = set(range(field.span.start, field.span.stop))
            if field.count_at is not None:
                scope.update(range(field.count_at, field.count_at+4))
            assert occupied.isdisjoint(scope)
            occupied.update(scope)
            for val in field.options or ["#2cff29"]:
                raw = bytearray(field.span.stop)
                field.put(raw, val)
                assert field.get(raw) == (val if field.options else val.upper())


def test_design_readouts_never_embed_layer_sources():
    doc = {"version": 1, "layers": {"speed": {"restore": True}, "gear": {}, "odo": {}},
           "sources": {}, "styles": {"gear": {"palette": "#FFF5D8"}, "odo": {"size": 109}}}
    dashboard_api._check_design(doc)
    doc["layers"]["needle"] = {}
    doc["sources"]["1"] = dashboard_api._url(Image.new("RGBA", (18, 252)))
    doc["layers"]["gear"]["source"] = 1
    with pytest.raises(vault.Conflict):
        dashboard_api._check_design(doc)


@pytest.mark.parametrize("rel", vault.DASHBOARD_PATHS)
def test_supported_records_and_independent_restore(rel):
    raw = _fixture(rel)
    original = Bundle(raw)
    defaults = style.read(original)
    assert original._structure_id() == style._SHAPES[Path(rel).stem]
    expected = {}
    if 0x292259A9 in original.rasters:
        expected.update(
            speed={"color": "#32E9D1", "font": "alternate", "opacity": 50, "size": 80, "x": 3, "y": -3,
                   "overspeed": "#00CC00"},
            gear={"palette": "#FFF5D8", "font": "alternate", "size": 97, "x": -2, "y": 3},
            odo={"color": "#2CFF29", "font": "alternate", "opacity": 93, "size": 115, "x": 2, "y": -2},
            needle={"tint": "off"}, bottle={"tint": "off"})
    if 0x3F3EBCE7 in original.rasters:
        expected["wrench"] = {"tint": "off"}
    assert expected.keys() == defaults.keys()
    modified = Bundle(dashboard.replace(original, {}, styles=expected))
    assert style.read(modified) == expected
    assert style.validate(modified, original, set(), rel=rel) == set()
    assert set(expected) == vault.check_dashboard_delta(modified, original, rel)
    with pytest.raises(ValueError):
        style.validate(modified, original, set(), rel="UI/GROUPS/0.BNDL")
    with pytest.raises(ValueError):
        modified.validate_against(original, set())  # Pixel-only path is still strict.
    assert modified._data[modified._body:] == raw[original._body:]
    assert dashboard.replace(modified, {}, styles=expected) == modified._data
    if "speed" in expected:
        changed = _replace_record(modified, style._TEXT | 792170, 0x54, style._CHANNELS[255])
        assert style.validate(changed, modified, set(), {"speed"}) == set()
        with pytest.raises(ValueError):
            style.validate(changed, modified, set(), {"gear"})
        restored = Bundle(dashboard.replace(modified, {}, {"gear": original}))
        assert style.read(restored) == {**expected, "gear": defaults["gear"]}
        del expected["gear"]
        modified = restored
    assert dashboard.replace(modified, {}, dict.fromkeys(expected, original)) == raw


@pytest.mark.parametrize(("rid", "offset", "payload"), [
    (style._TEXT | 792170, 0x60, struct.pack("<f", .5)),
    (style._TEXT | 792170, 0x54, struct.pack("<f", .9)),
    (style._TEXT | 792170, 0x4C, struct.pack("<I", 112233)),
    (style._TEXT | 792170, 0xFC, struct.pack("<f", 32.4)),  # one locale only
    (style._TEXT | 792171, 0x54, struct.pack("<f", .0)),   # overridden by gear palette
    (style._LAYOUT | 792144, 0x1ECC, struct.pack("<i", 1166)),  # metric only
    (style._LAYOUT | 792144, 0x3541, b"HUD_FAKE"),
    (style._LAYOUT | 792144, 0x2A20, b"XX,"),
    (style._LAYOUT | 792144, 0x2A04, struct.pack("<I", 9)),
    (style._LAYOUT | 792144, 0x25D3, b"COP_3"),
    (style._LAYOUT | 792144, 0x20A0, b"XX,"),
    (style._LAYOUT | 792144, 0x25E0, b"\xff"),  # after the 16-byte operand slot
])
def test_forbidden_changes_fail_closed_even_with_valid_compression(rid, offset, payload):
    original = Bundle(_fixture(vault.DASHBOARD_PATHS[0]))
    foreign = _replace_record(original, rid, offset, payload)
    with pytest.raises(ValueError):
        dashboard.validate(foreign, original)
    with pytest.raises(vault.Conflict):
        vault.check_dashboard_delta(original, foreign, vault.DASHBOARD_PATHS[0])
    # Unknown metadata does not block an independent texture-only correction.
    texture = Image.new("RGBA", (18, 252), "#2CFF29")
    corrected = Bundle(dashboard.replace(foreign, {"needle": texture}))
    assert corrected._record(rid) == foreign._record(rid)


@pytest.mark.parametrize("color", ["#32E9D1", "#2CFF29"])
def test_pointer_channels_preserved_across_pixels_metadata_and_preview(color):
    b = Bundle(_fixture(vault.DASHBOARD_PATHS[0]))
    pointer = Image.new("RGBA", (18, 252), color)
    rgb = tuple(bytes.fromhex(color[1:]))
    before = Bundle(dashboard.replace(b, {"needle": pointer}))
    after = Bundle(dashboard.replace(b, {"needle": pointer}, styles={"needle": {"tint": "off"}}))
    assert before.pixels(0x292259A9) == after.pixels(0x292259A9)
    assert after.pixels(0x292259A9)[:4] == bytes((*reversed(rgb), 255))
    assert dashboard.preview(after, "needle").getpixel((10, 12)) == (*rgb, 255)
    assert (*rgb, 255) in dashboard.preview(after).get_flattened_data()
    assert (*rgb, 255) not in dashboard.preview(before).get_flattened_data()
    assert dashboard.replace(after, {}, {"needle": b}) == b._data


def test_nondefault_compression_and_custom_preadoption_styles_round_trip():
    b = Bundle(_fixture(vault.DASHBOARD_PATHS[0]))
    rid = style._LAYOUT | 792144
    own = Bundle(dashboard.replace(b, {}, styles={"gear": {"palette": "#FFFFFF"}}))
    custom = _replace_record(own, rid, 0, b"", level=1)
    assert own._record(rid) != custom._record(rid)
    changed = Bundle(dashboard.replace(custom, {}, styles={"gear": {"x": 1}, "needle": {"tint": "off"}}))
    partial = Bundle(dashboard.replace(changed, {}, {"gear": custom}))
    assert style.read(partial)["gear"] == style.read(custom)["gear"]
    assert style.read(partial)["needle"]["tint"] == "off"
    assert dashboard.replace(partial, {}, {"needle": custom}) == custom._data


def test_inconsistent_shared_layout_is_not_a_supported_style():
    b = Bundle(_fixture("UI/GROUPS/590257.BNDL"))
    edited = Bundle(dashboard.replace(b, {}, styles={"gear": {"palette": "#FFFFFF"}}))
    assert style.read(edited)["gear"]["palette"] == "#FFFFFF"
    rid = style._LAYOUT | 792144
    half = Bundle(b._repack_records({rid: edited._record(rid)}))
    assert "gear" not in style.read(half)
    with pytest.raises(ValueError):
        dashboard.validate(half, b)
    with pytest.raises(ValueError):
        dashboard.replace(half, {}, styles={"gear": {"palette": "#FFF5D8"}})


def test_reject_nonstandard_shape_and_allow_only_unchanged_metadata_for_pixel_edits():
    original = _fixture(vault.DASHBOARD_PATHS[0])
    pos = original.rindex(b'name="') + 6
    altered = Bundle(original[:pos] + b"?" + original[pos+1:])
    assert not style.read(altered)
    with pytest.raises(ValueError):
        dashboard.replace(altered, {}, styles={"speed": {"color": "#32E9D1"}})
    texture = Image.new("RGBA", (18, 252), "#2CFF29")
    after = Bundle(dashboard.replace(altered, {"needle": texture}))
    assert after._data[:after._body][after._meta:] == altered._data[:altered._body][altered._meta:]
    assert after._data[after._xml:] == altered._data[altered._xml:]


@pytest.mark.parametrize("rel", ["UI/GROUPS/256241.BNDL", "UI/GROUPS/204710.BNDL"])
def test_gear_palette_exact_fields_across_lengths(rel):
    b = Bundle(_fixture(rel))
    rid = style._LAYOUT | (792539 if style.cop_only(b) else 792144)
    start = 0x28D0 if style.cop_only(b) else 0x2A20
    old = b._record_bytes(rid)
    for color, name in style._GEAR_COLORS.items():
        out = Bundle(dashboard.replace(b, {}, styles={"gear":{"palette":color}}))
        raw = out._record_bytes(rid)
        assert raw[:start-28] == old[:start-28]
        assert raw[start-24:start+3] == old[start-24:start+3]
        assert raw[start+3:start+4+len(name)] == name+b"\0"
        assert raw[start+13:] == old[start+13:]
        assert style.read(out)["gear"]["palette"] == color
        assert dashboard.replace(out, {}, {"gear": b}) == b._data


@pytest.mark.parametrize("group", ["256241", "204710", "590257"])
def test_overspeed_names_do_not_change_normal_readout_gear_or_conditions(group):
    rel = f"UI/GROUPS/{group}.BNDL"
    stock = Bundle(_fixture(rel))
    base = Bundle(dashboard.replace(stock, {}, styles={
        "speed": {"color":"#32E9D1"}, "gear": {"palette":"#FC8539"}}))
    settings = style.read(base)
    assert settings["speed"]["overspeed"] == "stock"
    layouts = [(style._LAYOUT | n, shift) for n,shift in ((792144,0),(792539,0x150))
               if (style._LAYOUT | n) in base._records]
    assert len(layouts) == (2 if group == "590257" else 1)
    for color, name in style._GEAR_COLORS.items():
        result = Bundle(dashboard.replace(base, {}, styles={"speed":{"overspeed":color}}))
        assert style.read(result) == {**settings, "speed": {**settings["speed"],"overspeed":color}}
        assert vault.check_dashboard_delta(result, base, rel) == {"speed"}
        for rid, shift in layouts:
            before = base._record_bytes(rid)
            expected = bytearray(before)
            for pos in (0x20A0-shift, 0x25D0-shift):
                assert before[pos:pos+3] == b"TO,"
                assert before[pos+12:pos+16] == bytes(4)
                struct.pack_into("<I", expected, pos-28, len(name)+4)
                expected[pos+3:pos+16] = name.ljust(13, b"\0")
            assert result._record_bytes(rid) == expected
            # Reject changing only one of the two mirrored speed colour targets.
            half = _replace_record(result,rid,0x20A0-shift-28,before[0x20A0-shift-28:0x20A0-shift+16])
            assert "speed" not in style.read(half)
            with pytest.raises(ValueError):
                dashboard.validate(half,base)
        assert dashboard.replace(result, {}, {"speed":base}) == base._data
        assert dashboard.replace(result, {}, styles={"speed":{"overspeed":"stock"}}) == base._data
        # An older partial edit with no overspeed key must not erase the current selection.
        old = Bundle(dashboard.replace(result, {}, styles={"speed":{"color":"#2CFF29"}}))
        assert style.read(old)["speed"]["overspeed"] == color


@pytest.mark.parametrize("mode", ["demand", "full"])
def test_style_workflow_with_isolated_game_copy(lab, monkeypatch, mode):
    # The fixture deliberately has no executable or real user profile. Test
    # unsupported-build rejection before pinning the synthetic fixture's identity.
    rel = vault.DASHBOARD_PATHS[0]
    qa.put(lab.game / rel, _fixture(rel))
    studio = lab.start()
    current = lab.run("dashboard", key="h1")
    assert not current["supportedStyles"]
    request = dict(key="h1", baseSha=current["sha"], params={
        "styles": {"speed": {"color": "#32E9D1", "font": "alternate", "overspeed": "#00CC00"},
                   "gear": {"palette": "#FFF5D8"},
                   "odo": {"size": 105}, "needle": {"tint": "off"}},
        "images": {"needle": dashboard_api._url(Image.new("RGBA", (18, 252), "#2CFF29"))},
        "group": current["group"], "revisions": {"h1": None},
    })
    lab.run("stage", expected="conflict", items=[request])
    monkeypatch.setattr(stock.Stock, "build", property(lambda _: "10351285"))
    monkeypatch.setattr(stock, "_EXE_SHA256", sha256((lab.game / qa.EXE).read_bytes()).hexdigest())
    lab.run("backup", **({"mode": "demand"} if mode == "demand" else {}))
    current = lab.run("dashboard", key="h1")
    request["params"]["group"] = current["group"]
    design = {"version": 1, "layers": {"speed": {"restore": False}}, "sources": {},
              "styles": request["params"]["styles"]}
    lab.run("dashboard_save", sha=current["sha"], group=current["group"], revision=None, design=design)
    assert lab.run("dashboard_load")["design"] == design
    lab.run("stage", items=[request])
    draft = lab.run("dashboard", key="h1", **{"from": "draft"})
    assert draft["styles"]["speed"]["color"] == "#32E9D1"
    assert draft["styles"]["speed"]["overspeed"] == "#00CC00"
    assert draft["styles"]["needle"]["tint"] == "off"
    scheme = lab.run("scheme", name="Readouts", items=[{"key": "h1"}])
    lab.running = True
    review = lab.review("h1")
    assert not review["canHot"]
    assert lab.run("apply", id=review["id"], mode="after")["queued"]
    lab.running = False
    written = studio.changes.drain(review["id"], Task("queue", "queue_apply"))
    assert written["count"] == 1
    latest = lab.run("dashboard", key="h1")
    assert latest["styles"] == draft["styles"]
    rev = draft_revision(studio.i.db.get("draft", "h1.file"))
    restore = dict(group=latest["group"], revisions={"h1": rev}, restore=["speed"])
    lab.run("stage", items=[dict(key="h1", baseSha=latest["sha"], params=restore)])
    lab.run("apply", id=lab.review("h1")["id"])
    partial = lab.run("dashboard", key="h1")
    assert partial["styles"] == {**draft["styles"], "speed": current["styles"]["speed"]}
    assert partial["components"] == draft["components"]
    lab.run("apply", id=lab.review("h1", **{"from":"scheme", "id":scheme["id"]})["id"])
    assert lab.run("dashboard", key="h1")["sha"] == draft["sha"]
    lab.run("apply", id=lab.review("h1", **{"from":"history", "id":written["id"]})["id"])
    assert lab.run("dashboard", key="h1")["sha"] == current["sha"]
    assert not studio.i.vault.pending_recovery()
