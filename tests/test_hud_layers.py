"""HUD isolation, identity and exact restoration. Never write to the installed game."""
import base64
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import struct
import zlib

import numpy as np
from PIL import Image
import pytest

from hpr import dashboard, dashboard_style, hud, hud_alias
from hpr.dashboard_bundle import Bundle


@pytest.fixture(scope="module")
def groups():
    location = os.getenv("HPR_DASHBOARD_GAME")
    if not location:
        pytest.skip("Set HPR_DASHBOARD_GAME to a read-only PC resource snapshot")
    root = Path(location)
    files = {k: root / "UI/GROUPS" / f"{k}.BNDL" for k in sorted(hud._GROUPS)}
    if not all(p.is_file() for p in files.values()):
        pytest.skip("Set HPR_DASHBOARD_GAME to a local PC game snapshot")
    return files


def _solid(key):
    return Image.new("RGBA", hud.PARTS[key][1:3], (15, 119, 247, 225))


def _mutate(bundle, rid, offset, *, meta=False):
    raw = bytearray(bundle._record_bytes(rid) if meta else bundle.pixels(rid))
    raw[offset] ^= 1
    packed = {rid: zlib.compress(raw)}
    return Bundle(bundle._repack_records(packed) if meta else bundle._repack(packed))


def test_masks_exclude_lens_unused_corners_and_partial_bc_blocks():
    meta = hud.metadata()
    assert set(meta) == set(hud.COMPONENTS)
    assert {d["group"] for d in meta.values()} == {"map", "mirror", "weapon", "left", "right"}
    for k, d in meta.items():
        assert hud.PARTS[k][1:3] == (d["width"], d["height"])
        if d["mask"]:
            png = base64.b64decode(d["mask"].split(",", 1)[1], validate=True)
            with Image.open(BytesIO(png)) as mask:
                assert mask.getchannel("A").tobytes() == hud._mask(k).tobytes()
        if hud._FORMATS[k].code == 77:
            allowed = np.asarray(hud._mask(k)) > 0
            w, h = d["width"], d["height"]
            assert np.all(allowed[:h//4*4, :w//4*4])
            assert not allowed[h//4*4:, :].any() and not allowed[:, w//4*4:].any()
    for k in ("hudMirror", "hudChase"):
        mask = hud._mask(k)
        assert mask.getpixel((200, 3)) and not mask.getpixel((200, 120))
    assert not hud._mask("hudWeapon").getpixel((0, 0))
    assert hud._mask("hudWeapon").getpixel((290, 120))
    assert hud._mask("hudWeaponTrim").getpixel((90, 73))
    assert not (np.asarray(hud._mask("hudWeapon")) & np.asarray(hud._mask("hudWeaponTrim"))).any()


@pytest.mark.parametrize("value", [None, {}, {"size": 84}, {"size": 101}, {"size": 99.0},
                                   {"size": True}, {"color": "#000"}, {"color": "#AA00FF00"},
                                   {"color": "TO,HUD_RACER"}, {"font": 123}, {"x": 0}])
def test_reject_unknown_text_changes(value):
    with pytest.raises(ValueError):
        hud.check({"hudRoadName": value})


def test_properties_are_typed_and_pinned_across_all_locales(monkeypatch):
    key = "hudRoadName"
    data = bytearray(784)
    for f in hud._FIELDS[key]:
        f.put(data, f.default)
    monkeypatch.setitem(hud._SPECS, key, (*hud._SPECS[key][:3], sha256(data).hexdigest()))
    edits = {"color": "#32E9D1", "size": 85}
    for f in hud._FIELDS[key]:
        f.put(data, edits[f.key])
    assert hud._properties(key, data) == edits
    for offset in (0x4C, 0x54, 0x60, 0x90, 0xF4, 0xFC, 783):
        changed = bytearray(data)
        changed[offset] ^= 1
        with pytest.raises(ValueError):
            hud._properties(key, changed)
    hud._FIELDS[key][-1].put(data, 86)
    with pytest.raises(ValueError):
        hud._properties(key, data)


def test_real_group_coverage_and_noop(groups):
    pixels, styles = set(), set()
    for name, path in groups.items():
        b = Bundle(path)
        assert hud._known(b, f"UI/GROUPS/{name}.BNDL")
        images = hud.render_components(b)
        props = hud.styles(b)
        assert images.keys() == hud.metadata(b).keys()
        assert hud.replace(b, images, styles=props) == b._data
        pixels.update(images)
        styles.update(props)
    assert pixels == hud.PARTS.keys()
    assert styles == hud.STYLES.keys()


@pytest.mark.parametrize("name", ["204710", "590257"])
def test_multiple_regions_then_restore_one_and_all(groups, name):
    original = groups[name]
    b = Bundle(original)
    images = {k: _solid(k) for k in hud.metadata(b)}
    text = {k: {**v, "color": "#32E9D1", "size": 92} for k, v in hud.styles(b).items()}
    text["hudWeaponText"]["icons"] = "#FFCD64"
    out = hud.replace(b, images, styles=text)
    changed = images.keys() | text.keys()
    rel = f"UI/GROUPS/{name}.BNDL"
    assert hud.validate(out, b, changed, rel) == changed
    assert hud.styles(out) == text
    after = Bundle(out)
    normalized, color, cells = hud._plain(after)
    assert color == "#FFCD64" and cells.keys() == images.keys() & hud.ICONS
    for key in images:
        if key in hud.ICONS:
            assert cells[key] == images[key].tobytes()
            continue
        rid, w, h, *_ = hud.PARTS[key]
        pixels = np.asarray(normalized.image(rid))
        altered = (np.asarray(b.image(rid)) != pixels).any(axis=-1)
        assert not altered[h:, :].any() and not altered[:, w:].any()
        union = np.maximum.reduce([np.asarray(hud._mask(k)) for k in hud._LAYERS[rid]])
        assert not altered[:h, :w][union == 0].any()
        assert altered.any()
    # A missing component grant or wrong scene must fail even if the input parses.
    with pytest.raises(ValueError):
        hud.validate(after, b, changed - {"hudRoadName"})
    with pytest.raises(ValueError):
        hud.validate(after, b, rel="UI/GROUPS/256241.BNDL")
    partial = hud.replace(after, {}, {"hudWeapon": original, "hudRoadName": b})
    remaining = changed - {"hudWeapon", "hudRoadName"}
    assert hud.validate(partial, original, rel=rel) == remaining
    assert hud.replace(partial, {}, dict.fromkeys(remaining, b)) == b._data


def test_mixed_dial_and_hud_cannot_bypass_each_others_validation(groups):
    b = Bundle(groups["204710"])
    size = dashboard.PARTS["needle"][1:3]
    dial = dashboard.replace(b, {"needle": Image.new("RGBA", size, "#E35130")})
    combined = hud.replace(dial, {"hudWeapon": _solid("hudWeapon")})
    residual, changed = hud.split(combined, b, {"hudWeapon", "needle"})
    assert residual._data == dial and changed == {"hudWeapon"}
    assert dashboard.validate(residual, b, components={"needle"})["editable"]
    with pytest.raises(ValueError):
        hud.validate(combined, b)
    assert hud.replace(combined, {}, {"hudWeapon": b}) == dial


def test_weapon_trim_and_art_share_one_stream_without_crossing_edges(groups):
    b = Bundle(groups["204780"])
    art, trim = "hudWeapon", "hudWeaponTrim"
    edits = {art: _solid(art), trim: Image.new("RGBA", hud.PARTS[trim][1:3], "#00FF88")}
    together = Bundle(hud.replace(b, edits))
    changed = {r for r in b._streams if b._packed(r) != together._packed(r)}
    assert changed == {hud.PARTS[trim][0]} == {hud.PARTS[art][0]}
    for first, second in ((art, trim), (trim, art)):
        one = hud.replace(b, {first: edits[first]})
        assert hud.validate(one, b) == {first}
        assert hud.replace(one, {second: edits[second]}) == together._data
        assert hud.replace(together, {}, {second: b}) == one
        with pytest.raises(ValueError):
            hud.validate(together, b, {first})


def test_bc3_only_reencodes_touched_blocks(groups):
    b = Bundle(groups["204710"])
    key = "hudCount"
    rid = hud.PARTS[key][0]
    im = hud.render_components(b)[key]
    im.putpixel((13, 14), (255, 19, 13, 234))
    other = Bundle(hud.replace(b, {key: im}))
    block = (14//4) * (b.rasters[rid].w//4) + 13//4
    a, c = (np.frombuffer(x.pixels(rid), np.uint8).reshape(-1, 16) for x in (b, other))
    assert np.flatnonzero((a != c).any(axis=1)).tolist() == [block]


def test_reject_outside_geometry_wrong_donor_and_unrecognized_text(groups):
    b = Bundle(groups["204710"])
    for key, offset in [
        ("hudWeapon", 0), ("hudWeapon", (400*1024 + 100)*4),
        ("hudMirror", (122*1024 + 200)*4), ("hudCount", 22*16),
    ]:
        fake = _mutate(b, hud.PARTS[key][0], offset)
        with pytest.raises(ValueError):
            hud.validate(fake, b, {key})
    invalid = _mutate(b, hud._RECORDS["hudRoadName"], 0x60, meta=True)
    assert "hudRoadName" not in hud.styles(invalid)
    with pytest.raises(ValueError):
        hud.validate(invalid, b, {"hudRoadName"})
    with pytest.raises(ValueError):
        hud.replace(invalid, {}, styles={"hudRoadName": {"size": 92}})
    with pytest.raises(ValueError):
        hud.replace(b, {}, {"hudWeapon": groups["204780"]})
    with pytest.raises(ValueError):
        hud.replace(b, {"hudWeapon": _solid("hudWeapon").convert("RGB")})
    with pytest.raises(ValueError):
        hud.replace(b, {"hudWeapon": _solid("hudWeapon")}, {"hudWeapon": b})
    with pytest.raises(ValueError):
        hud.replace(groups["256241"], {"hudWeapon": _solid("hudWeapon")})


def test_deny_an_unreviewed_uv_even_in_a_known_container(groups):
    b = Bundle(groups["204710"])
    target = hud.PARTS["hudWeapon"][0]
    for rid, entry in b._records.items():
        offset, kind, count = struct.unpack_from("<3I", b._data, entry.entry + 64)
        if (kind, count) != (19, 3):
            continue
        _, raster, render = struct.unpack_from("<Q8xQ8xQ", b._record_bytes(rid), offset)
        if raster != target:
            continue
        stream = bytearray(zlib.decompress(b._packed(render)))
        struct.pack_into("<e", stream, 44, 0.5)
        forged = Bundle(b._repack({render: zlib.compress(stream)}))
        assert "hudWeapon" not in hud.metadata(forged)
        with pytest.raises(ValueError):
            hud.replace(forged, {"hudWeapon": _solid("hudWeapon")})
        return
    pytest.fail("Equipment quad not found")


@pytest.mark.parametrize("name", ["204710", "204780"])
def test_weapon_direct_rgb_preserves_status_masks_and_animation_tracks(groups, name):
    b = Bundle(groups[name])
    words, number = "hudWeaponText", "hudWeaponNumber"
    layout, bindings = hud._bindings(b)
    assert bindings == {words: 1, number: 1}
    normal = hud.styles(b)
    assert normal[number]["color"] == normal[words]["color"] == "stock"
    # Direct white must disable the automatic tint even though the raw
    # TextStyle is already white in the original bundle.
    text = hud.replace(b, {}, styles={words: {"color": "#FFFFFF"}})
    assert hud.validate(text, b) == {words}
    assert hud._bindings(Bundle(text))[1] == {words: 0, number: 1}
    assert hud.replace(text, {}, styles={words: {"color": "stock"}}) == b._data
    updates = {words: {"color": "#3BFFB3", "size": 92}, number: {"color": "#FF96D4", "size": 85}}
    candidate = Bundle(hud.replace(b, {}, styles=updates))
    assert hud.validate(candidate, b) == updates.keys()
    assert hud.styles(candidate) == {k: {**v, **updates.get(k, {})} for k, v in normal.items()}
    raw = b._record_bytes(layout)
    modified = candidate._record_bytes(layout)
    positions = hud._EQUIPMENT[layout][1]
    assert {i for i, (x, y) in enumerate(zip(raw, modified)) if x != y} == set(positions[words] + positions[number])
    assert all(b._packed(rid) == candidate._packed(rid) for rid in b._streams)
    for key, pairs in hud._OVERLAYS.items():
        for rid, field, digest in pairs:
            before, after = b._record_bytes(rid), candidate._record_bytes(rid)
            assert before[0x54:0x64] == after[0x54:0x64]
            assert hud._properties(key, after, overlay=(field, digest)) == {
                "size": updates[key]["size"], field.key: field.default}
    revert_words = hud.replace(candidate, {}, {words: b})
    assert hud.validate(revert_words, b) == {number}
    assert hud._bindings(Bundle(revert_words))[1] == {words: 1, number: 0}
    assert hud.replace(revert_words, {}, {number: b}) == b._data


def test_weapon_binding_and_overlay_tamper_are_rejected(groups):
    b = Bundle(groups["204780"])
    key = "hudWeaponText"
    layout, _ = hud._bindings(b)
    section = hud._EQUIPMENT[layout][1][key][0]
    base = Bundle(hud.replace(b, {}, styles={key: {"color": "#23CCB1", "size": 85}}))
    for target, position in ((layout, section), (layout, section+4), (layout, section+0xA0),
                            (hud._OVERLAYS[key][0][0], 0x54), (hud._OVERLAYS[key][1][0], 0x64)):
        forged = _mutate(base, target, position, meta=True)
        with pytest.raises(ValueError):
            hud.validate(forged, b, {key})
        assert key not in hud.styles(forged)
    # Disabling a tint requires a coherent TextStyle in the same transaction.
    partial = Bundle(base._repack_records({layout: b._record(layout)}))
    with pytest.raises(ValueError):
        hud.validate(partial, b)
    with pytest.raises(ValueError):
        hud.replace(b, {}, styles={key: {"color": "TO,HUD_COP"}})
    with pytest.raises(ValueError):
        hud.replace(groups["256241"], {}, styles={key: {"color": "stock"}})


def test_shared_panels_with_custom_dial_readouts_and_independent_rollback(groups):
    rel = "UI/GROUPS/204780.BNDL"
    b = Bundle(groups["204780"])
    needle = Image.new("RGBA", dashboard.PARTS["needle"][1:3], "#FEAC51")
    legacy = Bundle(dashboard.replace(b, {"needle": needle}, styles={"speed": {"color": "#B0FA18"}}))
    panels = {k: _solid(k) for k in ("hudBounty", "hudSpeedwall")}
    style = {"gear": {"palette": "#A855F7"}, "speed": {"overspeed": "#FF66CC", "color": "#32E9D1"}}
    selected = panels.keys() | style.keys()
    after = Bundle(dashboard.replace(legacy, panels, styles=style))
    assert hud_alias.active(after) == hud_alias.IDS.keys()
    assert hud_alias.shape(after) == legacy._structure_id()
    assert set(hud.metadata(after)) == hud.metadata(legacy).keys()
    assert set(hud.render_components(after)) == hud.metadata(legacy).keys()
    touched = set()
    assert dashboard.validate(after, legacy, rel=rel, components=selected, changed_styles=touched)["editable"]
    assert touched == selected
    assert dashboard_style.read(after)["speed"]["overspeed"] == "#FF66CC"
    assert dashboard_style.read(after)["gear"]["palette"] == "#A855F7"
    # An ordinary dial-only edit should work before either panel is restored.
    blue = Bundle(dashboard.replace(after, {}, styles={"speed": {"color": "#1FA6FF"}}))
    assert dashboard_style.read(blue)["speed"]["color"] == "#1FA6FF"
    assert hud_alias.active(blue) == hud_alias.active(after)
    first = Bundle(dashboard.replace(blue, {}, {"hudBounty": legacy}))
    assert hud_alias.active(first) == {hud.PARTS["hudSpeedwall"][0]}
    assert dashboard_style.read(first)["speed"]["overspeed"] == "#FF66CC"
    # Recover a local-ID panel from a custom source while preserving the
    # changed speed, then switch back to the complete older dial design.
    assert dashboard.replace(first, {}, {"hudBounty": after}) == blue._data
    assert dashboard.replace(first, {}, dict.fromkeys(("gear", "speed", "hudSpeedwall"), legacy)) == legacy._data
    assert dashboard.replace(blue, {}, dict.fromkeys(selected, legacy)) == legacy._data


def test_reject_standalone_or_tampered_local_panel_identities(groups):
    b = Bundle(groups["204710"])
    key = "hudBounty"
    rid = hud.PARTS[key][0]
    isolated = hud_alias.localize(b, {rid})
    assert hud_alias.canonical(isolated)._data == b._data
    with pytest.raises(ValueError):
        hud.validate(isolated, b, {key})
    candidate = Bundle(hud.replace(b, {key: _solid(key)}))
    with pytest.raises(ValueError):
        hud.validate(candidate, b, {"hudSpeedwall"})
    with pytest.raises(ValueError):
        hud.validate(candidate, b, {key}, "UI/LAYOUTS/204710.BNDL")
    aliases = [
        r for r in b._records.keys() & candidate._records.keys() if candidate._record(r) != b._record(r)]
    assert len(aliases) == 11
    for offset in (0, -32, -24):
        altered = _mutate(candidate, aliases[0], offset, meta=True)
        with pytest.raises(ValueError):
            hud.validate(altered, b, {key})
    with pytest.raises(ValueError):
        hud_alias.localize(b, {hud.PARTS["hudWeapon"][0]})
    with pytest.raises(ValueError):
        hud_alias.localize(candidate, {rid})
    alias = hud_alias.IDS[rid]
    original = bytearray(candidate._data)
    entry = candidate._records[alias].entry
    struct.pack_into("<Q", original, entry, alias+1)
    original[candidate._xml:] = original[candidate._xml:].replace(
        f'id="{alias:08x}"'.encode(), f'id="{alias+1:08x}"'.encode())
    with pytest.raises(ValueError):
        hud.validate(bytes(original), b, {key})


def test_panel_alias_reference_sets_and_recovery_in_every_mode(groups):
    refs = {}
    for name, path in groups.items():
        b = Bundle(path)
        active = b.rasters.keys() & hud_alias.IDS.keys()
        refs[name] = {rid: len(rows) for rid, rows in hud_alias._imports(b).items()}
        assert refs[name].keys() == active
        changed = hud_alias.localize(b, active)
        assert hud_alias.active(changed) == active
        assert hud_alias.canonical(changed)._data == b._data
        assert hud_alias.shape(changed) == b._structure_id()
    assert sum(len(rows) for rows in refs.values()) == 21
    assert sum(sum(rows.values()) for rows in refs.values()) == 129


def test_unknown_panel_consumer_deactivates_only_that_layer(groups):
    b = Bundle(groups["204710"])
    key = "hudBounty"
    rid = hud.PARTS[key][0]
    # Third-party object already referring to the proposed local ID.
    # Its unrelated raster and the rest of the GROUP must not be relinked.
    other = hud.PARTS["hudTimer"][0]
    for obj, s in b._records.items():
        offset, kind, count = struct.unpack_from("<3I", b._data, s.entry+64)
        if (kind, count) != (19, 3):
            continue
        raw = bytearray(b._record_bytes(obj))
        if struct.unpack_from("<Q", raw, offset+16)[0] != other:
            continue
        struct.pack_into("<Q", raw, offset+16, hud_alias.IDS[rid])
        custom = Bundle(b._repack_records({obj: zlib.compress(raw, 9)}))
        assert key not in hud.metadata(custom)
        with pytest.raises(ValueError):
            hud.replace(custom, {key: _solid(key)})
        ok = "hudSpeedwall"
        assert ok in hud.metadata(custom)
        changed = Bundle(hud.replace(custom, {ok: _solid(ok)}))
        assert changed._record(obj) == custom._record(obj)
        assert hud.replace(changed, {}, {ok: custom}) == custom._data
        return
    pytest.fail("Missing test object")


def test_labels_without_confirmed_effect_are_read_only(groups):
    b = Bundle(groups["204710"])
    assert hud.STYLES.keys() == {
        "hudWeaponText", "hudWeaponNumber", "hudRoadName", "hudBountyText", "hudTimeText"}
    for key, number in (("hudMessages", 792338), ("hudLabel", 1276516)):
        with pytest.raises(ValueError):
            hud.replace(b, {}, styles={key: {"color": "#8DB944"}})
        altered = _mutate(b, hud._TEXT | number, 0x54, meta=True)
        with pytest.raises(ValueError):
            hud.validate(altered, b)
        with pytest.raises(ValueError):
            dashboard.validate(altered, b, components={"hudTimeText"})


@pytest.mark.parametrize("key", ["hudWeaponText", "hudWeaponNumber"])
@pytest.mark.parametrize("state", ["active", "empty"])
def test_equipment_status_colors_isolate_alpha_and_game_bindings(groups, key, state):
    for name in ("204780", "224740"):
        b = Bundle(groups[name])
        values = hud.styles(b)
        expected = dict(size=100, color="stock", active="#000000", empty="#FFFFFF")
        if key == "hudWeaponText":
            expected["icons"] = "stock"
        assert values[key] == expected
        other = Bundle(hud.replace(b, {}, styles={key: {state: "#ff86cb"}}))
        assert hud.validate(other, b) == {key}
        assert hud.styles(other) == {**values, key: {**values[key], state: "#FF86CB"}}
        touched = [rid for rid in b._records if b._record(rid) != other._record(rid)]
        rid, = [i for i, field, _ in hud._OVERLAYS[key] if field.key == state]
        assert touched == [rid]
        old, new = b._record_bytes(rid), other._record_bytes(rid)
        assert old[:0x54] == new[:0x54] and old[0x60:] == new[0x60:]
        assert struct.unpack_from("<f", new, 0x60)[0] == (1 if state == "active" else .5)
        assert hud._bindings(b) == hud._bindings(other)
        with pytest.raises(ValueError):
            hud.validate(_mutate(other, rid, 0x60, meta=True), b, {key})
        with pytest.raises(ValueError):
            hud.validate(other, b, set(hud.STYLES) - {key})
        assert hud.replace(other, {}, {key: b}) == b._data


@pytest.mark.parametrize("state", ["active", "empty"])
def test_equipment_status_requires_an_exact_rgb_value(state):
    for value in ("stock", "#FFFFFF00", "TO,COP_3", "#123", [], {}, 999, False):
        with pytest.raises(ValueError):
            hud.check({"hudWeaponText": {state: value}})
    with pytest.raises(ValueError):
        hud.check({"hudRoadName": {state: "#FF2853"}})
