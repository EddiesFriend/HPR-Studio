"""Exercise role-specific HUD pictograms without modifying an installed game."""
import os
from pathlib import Path
import struct
import zlib

import numpy as np
from PIL import Image
import pytest

from hpr import dashboard, equipment_art, hud, hud_icons
from hpr.dashboard_bundle import Bundle


@pytest.fixture(scope="module")
def groups():
    root = os.getenv("HPR_DASHBOARD_GAME")
    if not root:
        pytest.skip("Set HPR_DASHBOARD_GAME to a read-only PC resource snapshot")
    return {n: Path(root) / f"UI/GROUPS/{n}.BNDL" for n in hud._GROUPS}


def _solid(key):
    return Image.new("RGBA", hud.PARTS[key][1:3], "#3570F3")


def _mutate(b, rid, offset, *, meta=False):
    raw = bytearray(b._record_bytes(rid) if meta else b.pixels(rid))
    raw[offset] ^= 1
    packed = {rid: zlib.compress(raw, 9)}
    return Bundle(b._repack_records(packed) if meta else b._repack(packed))


@pytest.mark.parametrize("color", ["#FFCD64", "#B2FDFF", "#FFFFFF", "#000000"])
def test_original_equipment_art_has_four_distinct_cells_and_readable_center(color):
    racer, cop = [equipment_art.ribbon(role, color) for role in (False, True)]
    for strip in racer, cop:
        assert strip.size == (360, 60) and strip.mode == "RGBA"
        assert strip.getpixel((135, 30)) == (*bytes.fromhex(color[1:]), 255)
        cells = [strip.crop((i*90, 0, (i+1)*90, 60)) for i in range(4)]
        assert len({c.tobytes() for c in cells}) == 4
        for cell in cells:
            x, y, right, bottom = cell.getbbox()
            assert min(x, y, 90-right, 60-bottom) >= 1
    assert racer.crop((90, 0, 270, 60)).tobytes() == cop.crop((90, 0, 270, 60)).tobytes()
    assert racer.tobytes() != cop.tobytes()


def test_equipment_icons_preserve_an_older_style_edit_without_an_icon_field(groups):
    b = Bundle(groups["1091104"])
    key = "hudWeaponText"
    icon = Bundle(hud.replace(b, {}, styles={key: {"icons": "#32E9D1"}}))
    legacy = {"color": "#ED311C", "size": 91}
    changed = hud.replace(icon, {}, styles={key: legacy})
    assert hud.styles(changed)[key] == {**hud.styles(icon)[key], **legacy}
    plain = hud.replace(changed, {}, styles={key: {"icons": "stock"}})
    assert plain == hud.replace(b, {}, styles={key: legacy})
    assert hud.replace(changed, {}, {key: icon}) == icon._data
    assert hud.replace(changed, {}, {key: b}) == b._data
    assert hud.replace(icon, hud.render_components(icon), styles=hud.styles(icon)) == icon._data
    with pytest.raises(ValueError):
        hud.replace(groups["256241"], {}, styles={key: {"icons": "#32E9D1"}})


@pytest.mark.parametrize(("name", "color"), [("204780", "#FFCD64"), ("224740", "#B2FDFF")])
def test_equipment_icons_only_extend_number_frames_and_preserve_original_art(groups, name, color):
    b = Bundle(groups[name])
    key = "hudWeaponText"
    base = hud.styles(b)
    assert base[key]["icons"] == "stock"
    changed = Bundle(hud.replace(b, {}, styles={key: {"icons": color.lower()}}))
    assert hud.validate(changed, b) == {key}
    assert hud.styles(changed) == {**base, key: {**base[key], "icons": color}}
    assert hud.metadata(changed) == hud.metadata(b)
    assert hud.replace(changed, {}, styles={key: {"icons": "stock"}}) == b._data
    assert hud.replace(changed, {}, {key: b}) == b._data
    assert hud.replace(b, {}, {key: changed}) == changed._data
    with pytest.raises(ValueError):
        hud.validate(changed, b, {"hudWeapon", "hudCount"})
    role = hud._bindings(b)[0]
    slots = hud_icons.TABLE[role]
    assert {r for r in b._streams if b._packed(r) != changed._packed(r)} == {
        hud_icons.ART, *(quad for _, quad, _, _ in slots)}
    watched = {role, *(hud._TEXT | num for num, _ in hud_icons.LABELS),
               *(hud._TEXT | num for num, *_ in slots)}
    assert {r for r in b._records if b._record(r) != changed._record(r)} == watched
    for num, _ in hud_icons.LABELS:
        rid = hud._TEXT | num
        before, after = b._record_bytes(rid), changed._record_bytes(rid)
        assert before[:0x60] == after[:0x60] and before[0x64:] == after[0x64:]
        assert after[0x60:0x64] == bytes(4)
    count = b.image(hud_icons.COUNT).crop((0, 0, 90, 60)).tobytes()
    pixels = np.asarray(changed.image(hud_icons.ART))
    untouched = np.ones(pixels.shape[:2], dtype=bool)
    strip = equipment_art.ribbon(role == hud_icons.COP, color)
    for i, (num, quad, prop, _) in enumerate(slots):
        left = 608 + 104*i
        tile = pixels[16:136, left:left+90]
        untouched[16:136, left:left+90] = False
        assert (tile[:60] if i == 2 else tile[60:]).tobytes() == count
        assert (tile[60:] if i == 2 else tile[:60]).tobytes() == strip.crop((i*90, 0, (i+1)*90, 60)).tobytes()
        original = b._record_bytes(role)
        updated = changed._record_bytes(role)
        old_y, = struct.unpack_from("<i", original, prop+0xA0)
        new_y, = struct.unpack_from("<i", updated, prop+0xA0)
        assert new_y + (-9 if i == 2 else 9) == old_y
    assert np.all(np.asarray(b.image(hud_icons.ART))[untouched] == pixels[untouched])


def test_equipment_icons_persist_through_backing_and_frame_edits(groups):
    b = Bundle(groups["204710"])
    key = "hudWeaponText"
    icon = Bundle(hud.replace(b, {}, styles={key: {"icons": "#000000"}}))
    images = {k: _solid(k) for k in ("hudWeapon", "hudCount", "hudBounty")}
    props = {key: {"size": 85, "active": "#2EFF49"}, "hudWeaponNumber": {"color": "#FF66CC"}}
    full = Bundle(dashboard.replace(icon, images, styles=props))
    assert hud.styles(full)[key]["icons"] == "#000000"
    assert hud.validate(full, b) == images.keys() | props.keys()
    text = dashboard.replace(full, {}, styles={key: {"icons": "stock"}})
    assert text == dashboard.replace(b, images, styles=props)
    assert dashboard.replace(text, {}, styles={key: {"icons": "#000000"}}) == full._data
    assert dashboard.replace(full, {}, dict.fromkeys(images.keys() | props.keys(), icon)) == icon._data
    assert dashboard.replace(full, {}, dict.fromkeys(images.keys() | props.keys(), b)) == b._data


def test_equipment_icons_reject_occupied_space_invalid_input_and_forged_ancillary_changes(groups):
    b = Bundle(groups["204780"])
    key = "hudWeaponText"
    option = {key: {"icons": "#FFFFFF"}}
    for other in set(hud.STYLES) - {key}:
        with pytest.raises(ValueError):
            hud.check({other: {"icons": "#FFFFFF"}})
    for bad in ("#FFF", "#FFFFFF00", "off", False, [], 1, {"color": "#444444"}):
        with pytest.raises(ValueError):
            hud.check({key: {"icons": bad}})
    offset = (16 * 1024 + 608)*4
    occupied = _mutate(b, hud_icons.ART, offset)
    with pytest.raises(ValueError):
        hud.replace(occupied, {}, styles=option)
    icon = Bundle(hud.replace(b, {}, styles=option))
    layout = hud_icons.RACER
    obj, quad, prop, _ = hud_icons.TABLE[layout][2]
    for rid, pos, meta in ((hud_icons.ART, offset, False), (hud_icons.ART, offset+307, False),
                           (layout, prop+0xA0, True), (hud._TEXT | obj, -32, True),
                           (hud._TEXT | 792331, 0x60, True)):
        with pytest.raises(ValueError):
            hud.validate(_mutate(icon, rid, pos, meta=meta), b, {key})
    mesh = bytearray(zlib.decompress(icon._packed(quad)))
    mesh[44] ^= 1
    with pytest.raises(ValueError):
        hud.validate(icon._repack({quad: zlib.compress(mesh, 9)}), b, {key})
    # Even a valid icon cannot carry a hidden change in the mirrored UV margin.
    unrelated = _mutate(icon, hud_icons.ART, (15*1024+608)*4)
    with pytest.raises(ValueError):
        hud.validate(unrelated, b, {key})


def test_equipment_cell_coverage_matches_verified_roles_and_groups(groups):
    from hpr import vault
    assert set(hud.GROUP_ICONS) == set(vault.DASHBOARD_KEYS.values())
    assert hud.ICONS == {"hudTurbo", "hudEMP", "hudSpike", "hudJammer", "hudHeli", "hudBlock"}
    for rel, key in vault.DASHBOARD_KEYS.items():
        if "/GROUPS/" not in rel:
            assert not hud.GROUP_ICONS[key]
            continue
        b = Bundle(groups[Path(rel).stem])
        expected = hud.GROUP_ICONS[key]
        assert hud.metadata(b).keys() & hud.ICONS == expected
        layers = hud.render_components(b)
        for cell in expected:
            assert layers[cell].size == (90, 60) and not layers[cell].getbbox()
        if expected:
            assert expected == set(hud_icons.SLOTS[hud._bindings(b)[0]])


@pytest.mark.parametrize("name", ["1091104", "1091124"])
def test_independent_overrides_read_back_preserve_colour_and_restore(groups, name):
    b = Bundle(groups[name])
    role = hud._bindings(b)[0]
    keys = hud_icons.SLOTS[role]
    text = "hudWeaponText"
    color = "#FEDC19"
    builtins = {text: {"icons": color}}
    initial = Bundle(hud.replace(b, {}, styles=builtins))
    assert initial.image(hud_icons.ART).crop(hud_icons.TAG).tobytes() == bytes(64)
    art = {k: Image.new("RGBA", (90, 60), (12, 240-12*i, 33, 95+40*i)) for i,k in enumerate(keys)}
    # Replace the centre that used to carry the measured tint, then the other cells.
    first = Bundle(dashboard.replace(initial, {"hudEMP": art["hudEMP"]}))
    assert hud.validate(first, initial) == {"hudEMP"}
    all_icons = Bundle(dashboard.replace(first, {k: art[k] for k in art if k != "hudEMP"}))
    assert hud.styles(all_icons)[text]["icons"] == color
    assert hud.validate(all_icons, first) == set(keys) - {"hudEMP"}
    assert dashboard.replace(initial, art) == all_icons._data
    assert all_icons.image(hud_icons.ART).crop(hud_icons.TAG).getchannel("A").getbbox() is None
    decoded = hud.render_components(all_icons)
    for i,k in enumerate(keys):
        assert decoded[k].tobytes() == art[k].tobytes()
        x, y = 608 + 104*i, 76 if i == 2 else 16
        assert all_icons.image(hud_icons.ART).crop((x, y, x+90, y+60)).tobytes() == art[k].tobytes()
    plain = dashboard.replace(all_icons, {}, styles={text: {"icons": "stock"}})
    assert plain == b._data
    assert dashboard.replace(all_icons, {}, {text: b}) == b._data
    assert dashboard.replace(all_icons, {}, dict.fromkeys(keys, b)) == initial._data
    assert dashboard.replace(all_icons, {}, dict.fromkeys(keys[::2] + keys[3:], b)) == first._data
    assert dashboard.replace(first, {"hudEMP": Image.new("RGBA", (90, 60))}) == initial._data
    again = dashboard.replace(initial, {}, {"hudEMP": all_icons})
    assert again == first._data
    # Built-in tint edits and independent panel changes leave every custom RGBA unchanged.
    blue = {text: {"icons": "#0102F6"}}
    next_version = Bundle(hud.replace(all_icons, {"hudCount": _solid("hudCount")}, styles=blue))
    assert hud.styles(next_version)[text]["icons"] == "#0102F6"
    assert hud.validate(next_version, all_icons) == {"hudCount", text}
    recovered = hud.render_components(next_version)
    assert all(recovered[k].tobytes() == art[k].tobytes() for k in keys)
    assert dashboard.replace(next_version, {}, {"hudCount": b}, styles=builtins) == all_icons._data


def test_first_override_enables_only_the_default_strip_and_rejects_wrong_role(groups):
    b = Bundle(groups["204780"])
    key = "hudWeaponText"
    transparent = Image.new("RGBA", (90, 60), (1, 127, 88, 0))
    assert hud.replace(b, {"hudTurbo": transparent}) == b._data
    uploaded = transparent.copy()
    uploaded.putpixel((5, 3), (22, 41, 213, 7))
    icon = Bundle(dashboard.replace(b, {"hudTurbo": uploaded}))
    dashboard.validate(icon, b, components={"hudTurbo"})
    assert hud.styles(icon)[key]["icons"] == hud_icons.DEFAULT
    cell = hud.render_components(icon)["hudTurbo"]
    assert cell.getpixel((5, 3)) == (22, 41, 213, 7)
    assert cell.getpixel((0, 0)) == (0, 0, 0, 0)
    assert hud.replace(icon, {"hudTurbo": uploaded}, styles={key: {"icons": "stock"}}) == b._data
    with pytest.raises(ValueError):
        hud.replace(icon, {"hudHeli": uploaded})
    with pytest.raises(ValueError):
        hud.validate(icon, b, {"hudWeaponText"})
    with pytest.raises(ValueError):
        hud.validate(icon, b, {"hudSpike"})
    for options in ({"icons": "#FFEEDD"}, {"size": 88}):
        other = hud.replace(icon, {}, styles={key: options})
        with pytest.raises(ValueError):
            hud.validate(other, b, {"hudTurbo"})


def test_custom_icon_metadata_occupancy_damage_and_affinity(groups):
    b = Bundle(groups["204710"])
    tag = (4*1024+608)*4
    rid = hud_icons.ART
    edits = {"hudBlock": _solid("hudBlock")}
    with pytest.raises(ValueError):
        hud.replace(_mutate(b, rid, tag), edits)
    icon = Bundle(hud.replace(b, edits))
    for offset in (tag-1, tag, tag+3, tag+16, tag+17, tag+24, tag+62, tag+64,
                   (16*1024+920)*4, (16*1024+919)*4, (16*1024+1010)*4):
        with pytest.raises(ValueError):
            hud.validate(_mutate(icon, rid, offset), b)
    with pytest.raises(ValueError):
        hud.replace(icon, {"hudTurbo": _solid("hudTurbo")})
    with pytest.raises(ValueError):
        hud.replace(icon, {}, {"hudBlock": groups["1091104"]})
