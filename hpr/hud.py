"""Local driving HUD layers in PC GROUPS, separate from instrument artwork.

The game owns the navigation data, mirror camera and equipment state. Only
measured sprite regions and typed, canonical text properties are writable.
A whole GROUP can include conventional dial edits in the same transaction.
"""
from __future__ import annotations

import base64
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
import struct
import zlib

import numpy as np
from PIL import Image, ImageDraw

from . import bcn, dashboard_style, hud_alias, hud_icons
from .dashboard_bundle import Bundle, Raster, _check, _inflate

# group, raster, allocated width/height, DXGI, texture stem, used UV width/height,
# Chinese and English captions. No paths or IDs are accepted from the client.
_TABLE = {
    "hudWeapon": ("weapon", 0xB10F9B20, 1024, 512, 87, 792258, 582, 306, "装备底板", "Equipment backing"),
    "hudWeaponTrim": ("weapon", 0xB10F9B20, 1024, 512, 87, 792258, 582, 306, "装备边线", "Equipment trim"),
    "hudCount": ("weapon", 0xAEDBFAF0, 128, 64, 77, 792278, 90, 60, "数量框", "Count frames"),
    "hudArrow": ("map", 0xF859D6F1, 128, 128, 77, 597428, 69, 93, "车手标记", "Racer marker"),
    "hudCopArrow": ("map", 0x3CC7D907, 128, 128, 77, 597430, 69, 93, "警察标记", "Cop marker"),
    "hudRoute": ("map", 0xC5A133D3, 32, 32, 87, 644723, 32, 32, "道路条纹", "Road stripe"),
    "hudBounty": ("left", 0x4D4545AA, 1024, 256, 77, 792380, 612, 132, "赏金与排名底板", "Bounty and position"),
    "hudTime": ("right", 0x0F6042D7, 1024, 256, 77, 792382, 612, 195, "计时底板", "Timer panel"),
    "hudGoal": ("right", 0x8D33A231, 1024, 256, 77, 792458, 612, 180, "目标底板", "Target panel"),
    "hudPenalty": ("right", 0x71F9402B, 1024, 256, 77, 792703, 612, 249, "罚时底板", "Penalty panel"),
    "hudSpeedwall": ("right", 0x81EF4534, 1024, 256, 77, 792381, 612, 219, "排行与歌曲底板", "Speedwall and song"),
    "hudTimer": ("right", 0x64E602C3, 128, 128, 77, 1249893, 128, 128, "秒表图标", "Stopwatch icon"),
    "hudMirror": ("mirror", 0x14DCF80B, 1024, 512, 87, 792343, 540, 276, "普通镜框", "Mirror trim"),
    "hudChase": ("mirror", 0xD2B3F18C, 1024, 512, 87, 792345, 540, 303, "追逐镜框", "Pursuit mirror trim"),
}
# Logical artwork cells use the equipment atlas only in icon mode. Keep
# them out of the original sprite geometry and ordinary pixel allowlist.
_NAMES = {
    "hudTurbo": ("涡轮", "Turbo"), "hudEMP": ("电磁脉冲", "EMP"),
    "hudSpike": ("钉刺带", "Spike strip"), "hudJammer": ("干扰器", "Jammer"),
    "hudHeli": ("直升机", "Helicopter"), "hudBlock": ("路障", "Roadblock"),
}
ICONS = frozenset(_NAMES)
GROUP_ICONS = {
    f"h{i}": frozenset(hud_icons.SLOTS[hud_icons.RACER]) if i in (1, 3, 5, 8, 11)
    else frozenset(hud_icons.SLOTS[hud_icons.COP]) if i in (2, 4, 6)
    else frozenset()
    for i in range(1, 16)
}
_TABLE.update({k: ("weapon", hud_icons.ART, 1024, 512, 87, 792258, *hud_icons.SIZE, zh, en)
               for k, (zh, en) in _NAMES.items()})
PARTS = {key: (row[1], *row[6:]) for key, row in _TABLE.items()}
COMPONENTS = tuple(PARTS)
RIDS = frozenset(v[0] for v in PARTS.values())
_LAYERS = {rid: frozenset(k for k, row in PARTS.items() if row[0] == rid and k not in ICONS) for rid in RIDS}
_FORMATS = {key: Raster(w, h, code, 1, f"{number}_{'ARGB' if code==87 else 'DXT5'}_0")
            for key, (_, _, w, h, code, number, *_) in _TABLE.items()}
_GROUPS = frozenset(("1091104", "1091124", "1091125", "204710", "204780", "224740",
                     "256241", "590257", "597558", "649577", "821138"))
_KNOWN = {dashboard_style._SHAPES[n]: n for n in _GROUPS}
_UNKNOWN = "驾驶界面布局或组件与已知版本不符"
_INVALID = "驾驶界面参数不受支持"
_OUTSIDE = "驾驶界面修改超出所选区域"

STYLES = {
    "hudWeaponText": ("weapon", "装备标识", "Equipment labels"),
    "hudWeaponNumber": ("weapon", "装备数量", "Equipment counts"),
    "hudRoadName": ("mirror", "地区名称", "Road name"),
    "hudBountyText": ("left", "赏金总数", "Bounty total"),
    "hudTimeText": ("right", "计时与排名", "Time and position"),
}
# One set of seven font sizes per TextStyle. Retain the native font, script,
# alpha and spacing. The identities include all six locale subrecords.
_SPECS = {
    "hudWeaponText": (792328, "#FFFFFF", (12, 16, 16, 14, 16, 16, 16),
                      "cf62e0bb85dbe7507e70dafb4c2f162f8639abe728aa0cee2552ab389abec97b"),
    "hudWeaponNumber": (792333, "#FFFFFF", (16, 16, 16, 17, 18, 18, 18),
                        "c68f5e701fa76a75f017639f39f4790d7b6618bdb6719acea57c552efe443a42"),
    "hudRoadName": (792336, "#CDCDCD", (14, 14, 14, 15, 14, 14, 14),
                    "a9cb37f668ed198e46119ea8ab84bdc3fd4c85b03f19635384f9622efb753e90"),
    "hudBountyText": (792337, "#FFFFFF", (27, 27, 32, 27, 27, 27, 27),
                      "b6cca1b2749efd85f33ad80d1234ec5e2c362c860c126668739dd323b14c8d61"),
    "hudTimeText": (792339, "#FFFFFF", (27, 27, 27, 27, 27, 27, 27),
                    "2cff3acc0511d5cb92e0391f243644934e487c67690b74ee78bfd32596296f70"),
}
_TEXT = 0x0100000000000000
_RECORDS = {key: _TEXT | spec[0] for key, spec in _SPECS.items()}
_FIELDS = {key: (dashboard_style._Field(key, "color", 0x54, color),
                 *dashboard_style._scale(key, points[0], points[1:]))
           for key, (_, color, points, _) in _SPECS.items()}
# All three text states follow the same geometry. Preserve each state's alpha,
# all transitions and masks. Selecting one colour leaves the other states alone.
_OVERLAYS = {
    "hudWeaponText": (
        (_TEXT | 792331, dashboard_style._Field("hudWeaponText", "active", 0x54, "#000000"),
         "995703a718261205f1537a890c7bb9010a6bf7249289aca9f63f6ffc36a2927b"),
        (_TEXT | 792329, dashboard_style._Field("hudWeaponText", "empty", 0x54, "#FFFFFF"),
         "2d7b014426e9e5ca6a5693cbe3125863fa55fc9041eb39e4e5bd55ed28fc4699")),
    "hudWeaponNumber": (
        (_TEXT | 792332, dashboard_style._Field("hudWeaponNumber", "active", 0x54, "#000000"),
         "6263e54ac4aab79c893594536482019f5c9bf88c574e35f9c581df951e47092c"),
        (_TEXT | 792334, dashboard_style._Field("hudWeaponNumber", "empty", 0x54, "#FFFFFF"),
         "f7ec5597d76471b4d006900e32d0332571b5377bb1026f9172d0cbe329f0f440")),
}
_EQUIPMENT = {
    0x0100000100000000 | 792259: (
        "364dee3fe54ffec06032235772a6a96c3de6b2ef287dd4f809d96cd2171f4d6d",
        {"hudWeaponNumber": (0xB20, 0x3FD0, 0x72F0, 0xA680), "hudWeaponText": (0xF00, 0x43A0, 0x76D0, 0xAA50)}),
    0x0100000100000000 | 792597: (
        "3774c2c835d1db549c1dd03a5766bc535bbc16c112826164b2882ce53d9ab0ae",
        {"hudWeaponNumber": (0xB10, 0x42D0, 0x75C0, 0xA920), "hudWeaponText": (0xEE0, 0x46A0, 0x79A0, 0xACF0)}),
}


def _open(source) -> Bundle:
    return source if isinstance(source, Bundle) else Bundle(source)


def _known(bundle: Bundle, rel=None) -> bool:
    name = _KNOWN.get(hud_alias.shape(bundle))
    return name is not None and (rel is None or PurePosixPath(rel).as_posix().upper() == f"UI/GROUPS/{name}.BNDL")


def _uv_rasters(bundle: Bundle) -> set[int]:
    """Require the raster, its object references and each actual quad to agree."""
    found, unsafe = set(), set()
    sizes = {rid: (w, h) for k, (rid, w, h, *_) in PARTS.items() if k not in ICONS and rid in bundle.rasters}
    if not sizes:
        return found
    for rid, record in bundle._records.items():
        if rid >> 32 != _TEXT >> 32:
            continue
        offset, kind, count = struct.unpack_from("<3I", bundle._data, record.entry+64)
        if kind != 19 or count != 3:
            continue
        raw = bundle._record_bytes(rid)
        _check(offset + 48 <= len(raw), _UNKNOWN)
        definition, image, render = struct.iter_unpack("<QII", raw[offset:offset+48])
        target = image[0]
        if target not in sizes:
            continue
        stream = bundle._streams.get(render[0])
        if (definition != (_TEXT | 8113, 0x80000000, 0)
                or image[1:] != (0x80000030, 0) or render[1:] != (0x80000058, 0)
                or not stream or stream.size != 128 or render[0] in bundle.rasters):
            unsafe.add(target)
            continue
        gpu = _inflate(bundle._packed(render[0]), stream.size)
        fmt = bundle.rasters[target]
        w, h = sizes[target]
        corners = {(x, y, u * fmt.w, v * fmt.h) for x, y, _, u, v in struct.iter_unpack("<ffIee", gpu[32:96])}
        if not any(corners == {(x, y, (1-x if flip else x)*w, y*h) for x in (0, 1) for y in (0, 1)}
                   for flip in (False, True)):
            unsafe.add(target)
        else:
            found.add(target)
    return found - unsafe


def _parts(b: Bundle) -> set[str]:
    if not _known(b):
        return set()
    usable = _uv_rasters(b) - hud_alias.unavailable(b)
    result = {k for k, (rid, *_) in PARTS.items()
              if k not in ICONS and rid in usable and b.rasters[rid] == _FORMATS[k]}
    roles = hud_icons.SLOTS.keys() & b._records.keys()
    if len(roles) == 1 and {"hudWeapon", "hudCount"} <= result:
        role, = roles
        result.update(hud_icons.SLOTS[role])
    return result


@lru_cache(maxsize=32)
def _mask(key: str) -> Image.Image:
    """Invariable geometry, unaffected by a previous theme or a transparent edit."""
    _, w, h, *_ = PARTS[key]
    mask = Image.new("L", (w, h))
    pen = ImageDraw.Draw(mask)
    if key in ("hudWeapon", "hudWeaponTrim"):
        # Edges and backing share one BGRA surface. Construct disjoint zones
        # from layout geometry even if a previous theme erased the edge.
        y, x = np.ogrid[:h, :w]
        x, y = np.minimum(x, w-1-x), np.minimum(y, h-1-y)
        outer = np.interp(y, [0, 3, 10, 20, 30, 45, 60, 74], [204, 201, 196, 190, 185, 179, 173, 168])
        side = np.interp(y, [29, 63, 90, 115, 141], [28, 16, 9, 4, 2])
        body = x >= np.where(y < 29, np.floor(outer), np.rint(side))
        edge = ((y < 3) | ((y <= 74) & (x >= np.floor(outer) - 1) & (x <= np.ceil(outer) + 8))
                | ((y >= 72) & (y <= 74) & (x >= 28) & (x <= 175))
                | ((y >= 63) & (y < 72) & (x >= 28) & (x <= 37)))
        zone = body & (edge if key == "hudWeaponTrim" else ~edge)
        return Image.fromarray(zone.astype(np.uint8) * 255)
    elif key in ("hudMirror", "hudChase"):
        # Only trim the outer lip of the right half (also sampled flipped).
        # Do not touch the lens, rear view mask, or the segmented pursuit bar.
        top = [(0, 3), (180, 3), (300, 4), (400, 7), (475, 11), (523, 16), (532, 18)]
        if key == "hudChase":
            edge = [(531, 40), (525, 75), (510, 125), (496, 170), (471, 220),
                    (448, 260), (433, 276), (410, 281), (350, 289), (230, 297), (100, 301), (0, 301)]
        else:
            edge = [(530, 40), (524, 75), (509, 125), (495, 170), (470, 215),
                    (448, 246), (434, 258), (410, 262), (350, 267), (230, 272), (0, 274)]
        pen.line(top + edge, fill=255, width=9, joint="curve")
    elif _FORMATS[key].code == 77:
        # Never re-encode a BC3 block which straddles a padding boundary.
        mask.paste(255, (0, 0, w//4*4, h//4*4))
    else:
        mask.paste(255, (0, 0, w, h))
    return mask


@lru_cache(maxsize=32)
def _mask_url(key):
    mask = _mask(key)
    if mask.getextrema() == (255, 255):
        return ""
    stream = BytesIO()
    Image.merge("LA", (mask, mask)).save(stream, format="PNG")
    return "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode("ascii")


def _plain(bundle: Bundle) -> tuple[Bundle, str, dict[str, bytes]]:
    b, icons, custom = hud_icons.decode(hud_alias.canonical(bundle))
    if icons != "stock":
        _check({"hudWeapon", "hudCount"} <= _parts(b), _UNKNOWN)
        _read(b, "hudWeaponText")
    return b, icons, custom


def metadata(source=None) -> dict:
    available = PARTS.keys() if source is None else _parts(_plain(_open(source))[0])
    return {k: dict(width=w, height=h, zh=zh, en=en, group=_TABLE[k][0],
                    mask=_mask_url(k), alphaOnly=False)
            for k, (_, w, h, zh, en) in PARTS.items() if k in available}


def render_components(source) -> dict[str, Image.Image]:
    b, _, custom = _plain(_open(source))
    result = {}
    for key in _parts(b):
        rid, w, h, *_ = PARTS[key]
        if key in ICONS:
            result[key] = (Image.frombytes("RGBA", (w, h), custom[key])
                           if key in custom else Image.new("RGBA", (w, h)))
            continue
        im = Image.new("RGBA", (w, h))
        im.paste(b.image(rid).crop((0, 0, w, h)), (0, 0), _mask(key))
        result[key] = im
    return result


def check(styles) -> None:
    _check(isinstance(styles, dict) and styles.keys() <= STYLES.keys(), _INVALID)
    for key, attrs in styles.items():
        options = {"color", "size"} | {field.key for _, field, _ in _OVERLAYS.get(key, ())}
        if key == "hudWeaponText":
            options.add("icons")
        _check(isinstance(attrs, dict) and attrs and attrs.keys() <= options, _INVALID)
        if "icons" in attrs and attrs["icons"] != "stock":
            _FIELDS[key][0].encode(attrs["icons"])
        if "color" in attrs and not (key in _OVERLAYS and attrs["color"] == "stock"):
            _FIELDS[key][0].encode(attrs["color"])
        for _, field, _ in _OVERLAYS.get(key, ()):
            if field.key in attrs:
                field.encode(attrs[field.key])
        if "size" in attrs:
            _check(type(attrs["size"]) is int and 85 <= attrs["size"] <= 100, _INVALID)


def _properties(key, data, *, overlay=None) -> dict:
    normalized = bytearray(data)
    values = {}
    color, expected = overlay or (_FIELDS[key][0], _SPECS[key][3])
    for field in (color, *_FIELDS[key][1:]):
        value = field.get(data)
        _check(values.setdefault(field.key, value) == value, _UNKNOWN)
        field.put(normalized, field.default)
    check({key: values})
    _check(sha256(normalized).hexdigest() == expected, _UNKNOWN)
    return values


def _bindings(b):
    """Only the four initial faction colour bindings for each kind of text.

    Every other byte, including the underlying commands, is pinned. A local
    RGB value disables this one initial tint, never a status animation.
    """
    found = _EQUIPMENT.keys() & b._records.keys()
    _check(len(found) == 1, _UNKNOWN)
    rid, = found
    digest, offsets = _EQUIPMENT[rid]
    raw = bytearray(b._record_bytes(rid))
    result = {}
    for key, locations in offsets.items():
        for pos in locations:
            flag, = struct.unpack_from("<I", raw, pos)
            _check(flag in (0, 1) and result.setdefault(key, flag) == flag, _UNKNOWN)
            struct.pack_into("<I", raw, pos, 1)
    _check(sha256(raw).hexdigest() == digest, _UNKNOWN)
    return rid, result


def _read(b, key):
    rid = _RECORDS[key]
    _check(rid in b._records, _UNKNOWN)
    result = _properties(key, b._record_bytes(rid))
    if key in _OVERLAYS:
        for secondary, field, digest in _OVERLAYS[key]:
            _check(secondary in b._records, _UNKNOWN)
            overlay = _properties(key, b._record_bytes(secondary), overlay=(field, digest))
            _check(overlay["size"] == result["size"], _UNKNOWN)
            result[field.key] = overlay[field.key]
        if _bindings(b)[1][key]:
            _check(result["color"] == "#FFFFFF", _UNKNOWN)
            result["color"] = "stock"
    return result


def styles(source) -> dict:
    b, icons, _ = _plain(_open(source))
    result = {}
    if _known(b):
        for key, rid in _RECORDS.items():
            if rid in b._records:
                try:
                    result[key] = _read(b, key)
                    if key == "hudWeaponText":
                        result[key]["icons"] = icons
                except ValueError:
                    # Unknown/localized third-party layout. Other components
                    # remain independently usable without rewriting this one.
                    continue
    return result


def _within_bc3(key: str, b: Bundle, donor: Bundle) -> bytes:
    """Copy only whole BC3 blocks, keeping all padding intact."""
    rid, w, h, *_ = PARTS[key]
    fmt = b.rasters[rid]
    data = bytearray(b.pixels(rid))
    replacement = donor.pixels(rid)
    span = (w//4)*16
    for row in range(h//4):
        start = row*fmt.w*4
        data[start:start+span] = replacement[start:start+span]
    return bytes(data)


def _encode_bc3(key: str, b: Bundle, image: Image.Image) -> bytes:
    rid, w, h, *_ = PARTS[key]
    fmt = b.rasters[rid]
    target = b.image(rid)
    # Do not quantize unaffected blocks, even inside the approved footprint.
    w, h = w//4*4, h//4*4
    visible = image.crop((0, 0, w, h))
    delta = np.asarray(visible) != np.asarray(target.crop((0, 0, w, h)))
    active = delta.reshape(h//4, 4, w//4, 4, 4).any(axis=(1, 3, 4))
    if not active.any():
        return b.pixels(rid)
    data = np.frombuffer(b.pixels(rid), np.uint8).reshape(fmt.h//4, fmt.w//4, 16).copy()
    packed = np.frombuffer(bcn.encode_bc3(visible), np.uint8).reshape(h//4, w//4, 16)
    data[:h//4, :w//4][active] = packed[active]
    return data.tobytes()


def _pixel_delta(rid, before, after) -> set[str]:
    """Map actual changes to their owning regions and reject all other bytes."""
    fmt = before.rasters[rid]
    old, new = before.pixels(rid), after.pixels(rid)
    _check(old != new, _OUTSIDE)
    if fmt.code == 77:
        key, = _LAYERS[rid]
        _check(_within_bc3(key, before, after) == new, _OUTSIDE)
        return {key}
    delta = (np.frombuffer(old, "<u4") != np.frombuffer(new, "<u4")).reshape(fmt.h, fmt.w)
    changed = set()
    for key in _LAYERS[rid]:
        _, w, h, *_ = PARTS[key]
        region = delta[:h, :w]
        allowed = np.asarray(_mask(key)) != 0
        if np.any(region & allowed):
            changed.add(key)
            region[allowed] = False
    _check(not delta.any(), _OUTSIDE)
    return changed


def split(candidate, original, components=None, rel=None) -> tuple[Bundle, set[str]]:
    """Strip verified HUD changes and return the residual for dial validation.

    The caller MUST validate the residual with the normal dashboard validator.
    For HUD-only edits use validate() below. Never accept a reserialization of
    an unrelated resource based on this function alone.
    """
    output, input_bundle = _open(candidate), _open(original)
    previous = hud_alias.active(input_bundle)
    current = hud_alias.active(output)
    after, after_icons, after_custom = _plain(output)
    before, before_icons, before_custom = _plain(input_bundle)
    change_icons = after_icons != before_icons
    cells = {k for k in ICONS if before_custom.get(k) != after_custom.get(k)}
    changed_streams = {r for r in RIDS & before.rasters.keys() & after.rasters.keys()
                       if before._packed(r) != after._packed(r)}
    # An ID can move only with its own authorized pixels. No independent
    # rearrangement of names, assets or references is ever a visual edit.
    _check(previous ^ current <= changed_streams, _OUTSIDE)
    records = {}
    changed_text = set()
    targets = {v: k for k, v in _RECORDS.items()}
    targets.update({rid: k for k, layers in _OVERLAYS.items() for rid, _, _ in layers})
    for rid in (targets.keys() | _EQUIPMENT.keys()) & before._records.keys() & after._records.keys():
        if before._record(rid) == after._record(rid):
            continue
        if rid in _EQUIPMENT:
            old, new = _bindings(before)[1], _bindings(after)[1]
            _check(old != new, _OUTSIDE)
            changed_text.update(k for k in old if old[k] != new[k])
        else:
            _check(before._record_bytes(rid) != after._record_bytes(rid), _OUTSIDE)
            changed_text.add(targets[rid])
        records[rid] = before._record(rid)
    if not changed_streams and not changed_text and not change_icons and not cells:
        return output, set()
    _check(_known(before, rel) and before._structure_id() == after._structure_id(), _UNKNOWN)
    changed = set(changed_text)
    if change_icons or cells:
        _read(before, "hudWeaponText")
        _read(after, "hudWeaponText")
    if change_icons:
        changed.add("hudWeaponText")
    changed.update(cells)
    gpu = {}
    if changed_streams:
        valid = _parts(before) & _parts(after)
        for rid in changed_streams:
            _check(_LAYERS[rid] <= valid, _UNKNOWN)
            changed.update(_pixel_delta(rid, before, after))
            gpu[rid] = before._packed(rid)
    if components is not None:
        allowed = set(components)
        # First upload may enable the default icon strip. Explicitly choosing
        # text removes the strip, including the cells it owned, in one step.
        if (cells and before_icons == "stock" and after_icons == hud_icons.DEFAULT
                and "hudWeaponText" not in changed_text):
            allowed.add("hudWeaponText")
        if "hudWeaponText" in allowed and after_icons == "stock":
            allowed.update(cells)
        _check(changed <= allowed, _OUTSIDE)
    for key in changed_text:
        _check(_read(before, key) != _read(after, key), _OUTSIDE)
    residual = Bundle(after._repack(gpu, records))
    _check(residual._repack({r: after._packed(r) for r in gpu},
                            {r: after._record(r) for r in records}) == after._data, _OUTSIDE)
    return hud_alias.localize(hud_icons.encode(residual, before_icons, before_custom), previous), changed


def validate(source, original, components=None, rel=None) -> set[str]:
    before = _open(original)
    residual, changed = split(source, before, components, rel)
    _check(before._data == residual._data, _OUTSIDE)
    return changed


def replace(source, images, restore=None, *, styles=None) -> bytes:
    """Compose all HUD parts in one candidate, retaining unrelated edits."""
    original = _open(source)
    isolated = hud_alias.active(original)
    b, icons, previous_cells = _plain(original)
    restore = {} if restore is None else restore
    styles = {} if styles is None else styles
    check(styles)
    _check(isinstance(images, dict) and isinstance(restore, dict)
           and not (images.keys() | styles.keys()) & restore.keys(), _INVALID)
    selected = images.keys() | styles.keys() | restore.keys()
    _check(bool(selected) and images.keys() <= PARTS.keys()
           and selected <= PARTS.keys() | STYLES.keys(), _INVALID)
    pixel_keys = selected & PARTS.keys()
    if pixel_keys:
        _check(pixel_keys <= _parts(b), _UNKNOWN)
    elif not _known(b):
        raise ValueError(_UNKNOWN)
    saved = {v: _open(v) for v in set(restore.values())}
    decoded = {v: _plain(bundle) for v, bundle in saved.items()}
    donors = {v: pair[0] for v, pair in decoded.items()}
    if "hudWeaponText" in restore:
        icons = decoded[restore["hudWeaponText"]][1]
    elif "hudWeaponText" in styles:
        icons = styles["hudWeaponText"].get("icons", icons)
    for v, donor in donors.items():
        _check(b._structure_id() == donor._structure_id(), _UNKNOWN)
        keys = {k for k in restore.keys() & PARTS.keys() if restore[k] == v}
        _check(not keys or keys <= _parts(donor), _UNKNOWN)
    gpu, records = {}, {}
    for key, image in images.items():
        _check(isinstance(image, Image.Image) and image.mode == "RGBA" and image.size == PARTS[key][1:3], _INVALID)
    custom = dict(previous_cells)
    for key in pixel_keys & ICONS:
        value = (decoded[restore[key]][2].get(key) if key in restore else hud_icons.artwork(images[key]))
        if value:
            custom[key] = value
        else:
            custom.pop(key, None)
    if icons == "stock" and custom:
        if "hudWeaponText" in restore or "icons" in styles.get("hudWeaponText", {}):
            custom.clear()
        else:
            icons = hud_icons.DEFAULT
    for rid, layers in _LAYERS.items():
        active = layers & pixel_keys
        if not active:
            continue
        sources = {k: donors[restore[k]] for k in active & restore.keys()}
        if b.rasters[rid].code == 77:
            key, = active
            result = (_within_bc3(key, b, sources[key]) if key in sources
                      else _encode_bc3(key, b, images[key]))
        else:
            target = b.image(rid)
            for key in active:
                _, w, h, *_ = PARTS[key]
                image = sources[key].image(rid).crop((0, 0, w, h)) if key in sources else images[key]
                target.paste(image, (0, 0), _mask(key))
            result = target.tobytes("raw", "BGRA")
        if b.pixels(rid) != result:
            exact = next((src for src in sources.values() if src.pixels(rid) == result), None)
            gpu[rid] = exact._packed(rid) if exact else zlib.compress(result, 9)
            if rid in hud_alias.IDS:
                layer, = active
                if layer in images or rid in hud_alias.active(saved[restore[layer]]):
                    isolated.add(rid)
                else:
                    isolated.discard(rid)
    bindings = {}
    for key in selected & STYLES.keys():
        _read(b, key)
        donor = donors[restore[key]] if key in restore else None
        attrs = _read(donor, key) if donor else styles[key]
        targets = {_RECORDS[key]: _FIELDS[key]}
        if key in _OVERLAYS:
            targets.update({rid: (field, *_FIELDS[key][1:]) for rid, field, _ in _OVERLAYS[key]})
            if "color" in attrs:
                bindings[key] = int(attrs["color"] == "stock")
        for rid, fields in targets.items():
            old = b._record_bytes(rid)
            if donor:
                if donor._record_bytes(rid) != old:
                    records[rid] = donor._record(rid)
            else:
                updated = bytearray(old)
                for field in fields:
                    if field.key in attrs:
                        value = attrs[field.key]
                        field.put(updated, field.default if value == "stock" else value)
                if updated != old:
                    records[rid] = zlib.compress(updated, 9)
    if bindings:
        rid, old = _bindings(b)
        updated = bytearray(b._record_bytes(rid))
        for key, flag in bindings.items():
            for pos in _EQUIPMENT[rid][1][key]:
                struct.pack_into("<I", updated, pos, flag)
        if any(old[k] != v for k, v in bindings.items()):
            exact = next((d for d in donors.values() if d._record_bytes(rid) == updated), None)
            records[rid] = exact._record(rid) if exact else zlib.compress(updated, 9)
    result = b._repack(gpu, records)
    if icons != "stock" or isolated:
        result = hud_alias.localize(hud_icons.encode(Bundle(result), icons, custom), isolated)._data
    validate(result, original, selected)
    return result
