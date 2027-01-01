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
    {"speed": {"font": 232330}}, {"gear": {"font": "232743"}}, {"odo": {"font": ["zh"]}},
    {"speed": {"font": "ja\0"}}, {"gear": {"font": "EAST"}}, {"odo": {"font": None}},
    {"speed": {"top": 0}}, {"needle": {"tint": True}},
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
            for pos in field.mirrors:
                assert scope.isdisjoint(range(pos, pos+4))
                scope.update(range(pos, pos+4))
            if field.count_at is not None:
                scope.update(range(field.count_at, field.count_at+4))
            assert occupied.isdisjoint(scope)
            occupied.update(scope)
            for val in field.options or ["#2cff29"]:
                raw = bytearray(max(scope)+1)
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
@pytest.mark.parametrize("modern", [False, True])
def test_style_workflow_with_isolated_game_copy(lab, monkeypatch, mode, modern):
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
    if modern:
        style_options = request["params"]["styles"]
        style_options["speed"].update(font="zh", size=90, opacity=93, x=1)
        style_options["gear"].update(font="gear", size=98, palette="#A855F7", y=-1)
        style_options["odo"].update(font="speed", color="#FFFFFF", opacity=83)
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
    for key, params in request["params"]["styles"].items():
        assert params.items() <= draft["styles"][key].items()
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


@pytest.mark.parametrize("part,sid,primary", [
    ("speed", 792170, 232329), ("gear", 792171, 232330), ("odo", 792172, 232329)
])
def test_readout_font_vectors_are_atomic_and_legacy_defaults_are_transparent(part, sid, primary):
    original = Bundle(_fixture("UI/GROUPS/256241.BNDL"))
    rid = style._TEXT | sid
    source = original._record_bytes(rid)
    assert struct.unpack_from("<QI", source, 0x70) == (0x90, 6)
    children = struct.unpack_from("<6Q", source, 0x90)
    assert [struct.unpack_from("<I", source, c+0x40)[0] for c in children] == [11, 12, 7, 8, 9, 10]
    defaults = [primary, 232743, 743047, 816492, 816492, 816492, 816492]
    positions = [0x4C, *(c+0x34 for c in children)]
    assert [struct.unpack_from("<I", source, p)[0] for p in positions] == defaults
    assert [struct.unpack_from("<I", source, p+4)[0] for p in positions] == [535957, *defaults[1:]]
    legacy = [232329 if primary == 232330 else 232330, *defaults[1:]]
    for name, target in [("stock", defaults), ("alternate", legacy),
                         *((name, [fid]*7) for name, fid in style.FONTS.items())]:
        result = Bundle(dashboard.replace(original, {}, styles={part: {"font": name}}))
        expected = bytearray(source)
        for p, fid in zip(positions, target):
            struct.pack_into("<I", expected, p, fid)
        assert result._record_bytes(rid) == expected
        assert style.read(result)[part]["font"] == name
        assert dashboard.replace(result, {}, {part: original}) == original._data
        for key in ("stock", "alternate"):
            restored = Bundle(dashboard.replace(result, {}, styles={part: {"font": key}}))
            assert style.read(restored)[part]["font"] == key
            assert restored._record_bytes(rid)[0x50:] == source[0x50:]


@pytest.mark.parametrize("at,value", [
    (0xf4, 232329),      # only one locale's primary
    (0xf8, 232329),      # secondary
    (0x50, 232330),      # common secondary
    (0x78, 5),           # child count
    (0x90, 0x110),       # child pointer
    (0x100, 12),         # child language
    (0x2b8, 0x80000110), # child import descriptor
])
def test_unknown_locale_map_is_preserved_not_normalized(at, value):
    original = Bundle(_fixture("UI/GROUPS/256241.BNDL"))
    rid = style._TEXT | 792170
    partial = _replace_record(original, rid, at, struct.pack("<I", value))
    assert "speed" not in style.read(partial)
    with pytest.raises(ValueError):
        dashboard.validate(partial, original)
    with pytest.raises(ValueError):
        dashboard.replace(partial, {}, styles={"speed": {"font": "zh"}})
    unrelated = Bundle(dashboard.replace(partial, {}, styles={"gear": {"font": "east"}}))
    assert unrelated._record(rid) == partial._record(rid)


@pytest.mark.parametrize("rel", [r for r in vault.DASHBOARD_PATHS if Path(r).stem not in ("792252", "792513")])
def test_five_fonts_round_trip_all_localized_displays(rel):
    original = Bundle(_fixture(rel))
    changed = {"speed": {"x": 1, "size": 84, "opacity": 90, "color": "#2CFF29", "overspeed": "#FF0000"},
               "gear": {"y": 2, "size": 88, "palette": "#00CC00"},
               "odo": {"x": 2, "size": 101, "opacity": 98, "color": "#FF66CC"}}
    initial = Bundle(dashboard.replace(original, {}, styles=changed))
    before = style.read(initial)
    for localized in ("zh", "ja", "east"):
        for n in range(3):
            names = ("speed", "gear", localized)
            modes = {p: {"font": names[(n+i) % 3]} for i, p in enumerate(("speed", "gear", "odo"))}
            _verify_fonts(rel, initial, before, modes)


def _verify_fonts(rel, initial, before, modes):
    result = Bundle(dashboard.replace(initial, {}, styles=modes))
    assert style.read(result) == {p: {**spec, **modes.get(p, {})} for p, spec in before.items()}
    assert vault.check_dashboard_delta(result, initial, rel) == {"speed", "gear", "odo"}
    assert result._data[result._body:] == initial._data[initial._body:]
    partial = Bundle(dashboard.replace(result, {}, styles={"gear": {"font": "stock"}}))
    assert style.read(partial) == {**style.read(result), "gear": before["gear"]}
    assert dashboard.replace(partial, {}, {"speed": initial, "odo": initial}) == initial._data


@pytest.mark.parametrize("first,second", [("zh","east"), ("zh","ja"), ("ja","east")])
def test_font_conflict_rejected_after_merging_pending_restore_and_scheme(first, second):
    rel = "UI/GROUPS/256241.BNDL"
    base = Bundle(_fixture(rel))
    speed = {"speed": {"font": first}}
    gear = {"gear": {"font": second}}
    one = Bundle(style.patch(base, speed, {}))
    donor = Bundle(style.patch(base, gear, {}))
    for obj, edits, restore in (
        (base, {**speed, **gear}, {}),
        (one, gear, {}),
        (one, {}, {"gear": donor}),
        (base, speed, {"gear": donor}),
        (base, {}, {"gear": donor, "speed": one}),
    ):
        with pytest.raises(ValueError, match="固定一种非英文字体"):
            style.patch(obj, edits, restore)
    # Independently formed package from a queue or a pre-existing user file.
    gid = style._TEXT | 792171
    foreign = Bundle(one._repack_records({gid: donor._record(gid)}))
    with pytest.raises(ValueError, match="固定一种非英文字体"):
        style.validate(foreign, one, set())
    with pytest.raises(vault.Conflict):
        vault.check_dashboard_delta(foreign, base, rel)
    # Keep the user's fonts while changing unrelated fields. Allow correction
    # when the final set is valid, even if an intermediate state is not.
    edited = Bundle(dashboard.replace(foreign, {}, styles={"gear": {"palette": "#32E9D1"}}))
    assert style.read(edited)["speed"]["font"] == first
    assert style.read(edited)["gear"]["font"] == second
    assert dashboard.replace(foreign, {}, {"gear": base}) == one._data
    assert dashboard.replace(one, {}, {"speed": base, "gear": donor}) == donor._data
    all_same = {p: {"font": first} for p in style.READOUTS}
    result = Bundle(dashboard.replace(foreign, {}, styles=all_same))
    assert all(style.read(result)[p]["font"] == first for p in style.READOUTS)
    assert dashboard.replace(result, {}, dict.fromkeys(style.READOUTS,base)) == base._data


@pytest.mark.parametrize("bad", ["_direct", "_rgb", None, False, 1, {}, "##33BBFF", "#000000FF",
                                 "TO,#A855F7", "OUT", "TO,COP_4", "A855F7", "#FFF", "#FFF0A\\"])
def test_gear_palette_never_accepts_commands_or_reserved_literals(bad):
    with pytest.raises(ValueError):
        style.check({"gear": {"palette": bad}})
    with pytest.raises(ValueError):
        style.check({"gear": {"_rgb": "#A855F7"}})


@pytest.mark.parametrize("group", ["256241", "204710", "590257"])
def test_local_gear_rgb_is_atomic_and_does_not_touch_overspeed(group):
    rel = f"UI/GROUPS/{group}.BNDL"
    original = Bundle(_fixture(rel))
    base = Bundle(dashboard.replace(original, {}, styles={
        "speed": {"overspeed": "#00CC00", "color": "#32E9D1", "font": "east"},
        "gear": {"font": "gear", "size": 94, "x": 1},
        "odo": {"font": "speed", "opacity": 86}}))
    before = style.read(base)
    sid = style._TEXT | 792171
    layouts = [(style._LAYOUT | n, 0x2A20-shift) for n, shift in ((792144, 0), (792539, 0x150))
               if (style._LAYOUT | n) in base._records]
    for color in ("#00FF00","#32E9D1","#2CFF29","#FF66CC","#A855F7","#808080","#ED311C","#33BBFF"):
        result = Bundle(dashboard.replace(base, {}, styles={"gear": {"palette": color.lower()}}))
        assert style.read(result) == {**before, "gear": {**before["gear"], "palette": color}}
        assert vault.check_dashboard_delta(result, base, rel) == {"gear"}
        expected = bytearray(base._record_bytes(sid))
        expected[0x54:0x60] = b"".join(style._CHANNELS[x] for x in bytes.fromhex(color[1:]))
        assert result._record_bytes(sid) == expected
        for rid,pos in layouts:
            expected = bytearray(base._record_bytes(rid))
            assert expected[pos:pos+3] == b"TO,"
            assert expected[pos-0xA0:pos-0x9C] == struct.pack("<I",1)
            struct.pack_into("<I", expected, pos-0xA0, 0)
            assert result._record_bytes(rid) == expected
            # An unpaired or mismatched colour-track edit is not a valid installation.
            for half in (Bundle(base._repack_records({rid:result._record(rid)})),
                         Bundle(result._repack_records({rid:base._record(rid)}))):
                assert "gear" not in style.read(half)
                with pytest.raises(ValueError):
                    dashboard.validate(half, base)
                with pytest.raises(ValueError):
                    dashboard.replace(base, {}, {"gear": half})
        assert dashboard.replace(result, {}, {"gear":base}) == base._data
        assert dashboard.replace(result, {}, styles={"gear": {"palette": "stock"}}) == base._data
        preset = Bundle(dashboard.replace(result, {}, styles={"gear": {"palette": "#FFFFFF"}}))
        assert preset._record_bytes(sid) == base._record_bytes(sid)
        assert style.read(preset)["gear"]["palette"] == "#FFFFFF"
        assert dashboard.replace(preset, {}, {"gear": result}) == result._data


def test_custom_gear_rejects_hybrid_bindings_and_preserves_unknown_records():
    rel = "UI/GROUPS/256241.BNDL"
    origin = Bundle(_fixture(rel))
    layout = style._LAYOUT | 792144
    sid = style._TEXT | 792171
    preset = Bundle(dashboard.replace(origin, {}, styles={"gear": {"palette": "#00cc00"}}))
    custom = Bundle(dashboard.replace(preset, {}, styles={"gear": {"palette": "#32E9D1"}}))
    assert custom._record_bytes(layout)[0x2A20:0x2A30] == origin._record_bytes(layout)[0x2A20:0x2A30]
    assert style.read(preset)["gear"]["palette"] == "#00CC00"
    assert style.read(custom)["gear"]["palette"] == "#32E9D1"
    for malformed in (
        _replace_record(custom, layout, 0x2980, struct.pack("<I", 2)),
        _replace_record(custom, sid, 0x58, struct.pack("<f", float("nan"))),
        _replace_record(preset, layout, 0x2980, bytes(4)),
        Bundle(custom._repack_records({layout: preset._record(layout)})),
        Bundle(custom._repack_records({sid: preset._record(sid)})),
    ):
        assert "gear" not in style.read(malformed)
        with pytest.raises(vault.Conflict):
            vault.check_dashboard_delta(malformed, origin, rel)
        with pytest.raises(ValueError):
            dashboard.replace(malformed, {}, styles={"gear": {"size": 90}})
        image = Image.new("RGBA", (18, 252), "#FF66CC")
        corrected = Bundle(dashboard.replace(malformed, {"needle": image}))
        assert corrected._record(layout) == malformed._record(layout)
        assert corrected._record(sid) == malformed._record(sid)
    # Changing another property must keep the selected RGB and binding mode.
    resized = Bundle(dashboard.replace(custom, {}, styles={"gear": {"size": 93, "y": 2}}))
    assert style.read(resized)["gear"]["palette"] == "#32E9D1"
    assert dashboard.replace(resized, {}, {"gear": preset}) == preset._data
