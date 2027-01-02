"""Local dashboard appearance records for the PC remaster.

Only fixed, typed fields may be edited. The source, each donor and the result
must match a reviewed record after substituting the original field defaults.
This includes the condition strings, animations, import table and padding.
Global colours, fonts and game logic are never written.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import PurePosixPath
import re
import struct
import zlib

from . import hud_alias
from .dashboard_bundle import Bundle, _check

READOUTS = frozenset(("speed", "gear", "odo"))
FONTS = {"speed": 232329, "gear": 232330, "zh": 743047, "ja": 232743, "east": 816492}
# Preserve named targets from earlier designs. Only the gear supports direct RGB.
_GEAR_COLORS = {
    "#FFFFFF": b"COP_3", "#FFF5D8": b"RACER_2", "#FC8539": b"RACER_4",
    "#42B4FF": b"COP_4", "#00CC00": b"POSITIVE", "#FF0000": b"NEGATIVE",
    "#A5E1FF": b"COP_1", "#E3F2FF": b"COP_5", "#FFEEBA": b"RACER_6",
    "#000000": b"GHOST", "#0000FF": b"COP", "#6BDBFF": b"DEFAULT",
    "#213451": b"PLAYER", "#9FC6ED": b"PRIMARY_1", "#73B3EB": b"PRIMARY_2",
    "#5690C3": b"PRIMARY_3", "#E6EDF2": b"PRIMARY_4", "#0C4C7C": b"MAP_RACED",
    "#505050": b"LOCKED", "#D6ECFF": b"PORSCHE",
}

# Ordered record identities, types, uncompressed lengths, import descriptors
# and full name table of each supported build 10351285 UI container.
_SHAPES = {
    "1091104": "017d0fd1fb43c22968a8934e59592470ed7cf64ed5e7d96f75db25fda9d375ca",
    "1091124": "037881aa3837d0036d99e0385e2a4300a360f141bd60d0b780b5c7e3d3a1434c",
    "1091125": "61095d49fd355c8ac97bd3767539f7f620340e7d6a2aefbd0b447f22b9075173",
    "204710": "b30aa92f0ccb436dd650301b1a07570a257095c47dd9eb4fca50ec446eeca76d",
    "204780": "4b25672c4a6435d925dee1f65708a0fe66df03807d3b2776e06fbaa4fc5409eb",
    "224740": "5d0be50825696a25fb17a496c768f7da5ed66e2f7e03a84c5dcb8b690acaf197",
    "256241": "d233c0e83808fec2edc888db11e812e56ea4522afff994bd993ffc6d38bb45d3",
    "590257": "1bd6500ae91927f0e69c3c6a07694f81d0e224a7b3442d5e58df08e8fe8e76d8",
    "597558": "d6a245fb5a4c686c8f0c458ebf8ab59cd78e416588c92e31bf761d90ff47be86",
    "649577": "9c9d197ae37d121f24efa0265f6ce253a251cd4b923ebc64649feb5a6b46c9b2",
    "821138": "b01c9333d74524e98cb345a0d4369c793c4e14a5df825dbc94219fff72ff66d0",
    "792144": "f0d0ec5a5349a474eaaea164d0946bbee7120a6576bcf5e388e1e8270975f5f5",
    "792539": "42a2bbaa351726f98e6e526c3756d9999ac00fe4e17417bfdf8907a4cc5592f9",
    "792252": "781ab7bc395b4b1e9d830f29d97c9e00d69c962f86a73712b7376d903162f5ed",
    "792513": "e7007a6b6ee2528eb7f8e2909fe4e9b26d74559effec32f2c5272addf8ec1165",
}
_TEXT = 0x0100000000000000
_LAYOUT = 0x0100000100000000
_ORIGINAL = {
    _TEXT | 792170: "7e2bc2e6db345a4a3755015e16c2caafd2a2bf591dbc7d801bbfb0c5d6959c32",
    _TEXT | 792171: "82fc43e425f35601747034c19ca10c225b4020750903b904c778e93c2fd5eb94",
    _TEXT | 792172: "c2cf5bd7481a9db2ae04b924d3e14e0aba51d51ab92ce85046493f4dc3735771",
    _LAYOUT | 792144: "8a6e2bb3621d0c986c2ca8227a790a0bb12abdf5e8c15c24a5c4576a873342b1",
    _LAYOUT | 792539: "fdafee8c95fc34cfcccce8b06958fcb41064495e4534c07f56600b7276c0b7b9",
    _LAYOUT | 792252: "d8622c2237a8009db461c5c63e111495e30667ce63f7df475b20e61434733b97",
    _LAYOUT | 792513: "7d48f8e5f4abf0dcf70c73968f35ea53c8eacbcf30901091eef2cdde7aa72694",
}
_INVALID = "仪表盘配色或文字参数不受支持"
_UNKNOWN = "仪表盘文字或配色布局与已验证版本不一致，已保留当前文件"
_OUTSIDE = "仪表盘样式修改超出所选组件"
_FONT_CONFLICT = "同一仪表盘只能固定一种非英文字体。请将其余读数改为英文字体或跟随游戏语言，再试一次。"


def _linear(s: float) -> bytes:
    return struct.pack("<f", s/12.92 if s <= .04045 else ((s+.055)/1.055)**2.4)


# Expose only exact 8-bit sRGB choices. Reject non-finite values, out-of-range
# data, alternative float encodings and even a one-bit change in a channel.
_CHANNELS = tuple(_linear(i/255) for i in range(256))
_REVERSE = {raw: i for i, raw in enumerate(_CHANNELS)}


@dataclass(frozen=True)
class _Field:
    part: str
    key: str
    start: int
    default: str | int
    options: dict | None = None
    count_at: int | None = None
    mirrors: tuple[int, ...] = ()

    def encode(self, value) -> bytes:
        if self.key == "overspeed" and isinstance(value, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            value = value.upper()
            if value not in self.options:
                return ("HP"+value[1:]).encode("ascii").ljust(len(self.options["stock"]), b"\0")
        if self.options is not None:
            _check(type(value) is type(self.default) and value in self.options, _INVALID)
            return self.options[value]
        _check(isinstance(value, str) and re.fullmatch(r"#[a-fA-F0-9]{6}", value) is not None, _INVALID)
        return b"".join(_CHANNELS[i] for i in bytes.fromhex(value[1:]))

    def put(self, raw: bytearray, value) -> None:
        data = self.encode(value)
        if self.mirrors:
            for i, pos in enumerate((self.start, *self.mirrors)):
                raw[pos:pos+4] = data[4*i:4*i+4]
        else:
            raw[self.span] = data
        if self.count_at is not None:
            struct.pack_into("<I", raw, self.count_at, len(data.rstrip(b"\0"))+4)

    def get(self, raw: bytes):
        if self.mirrors:
            data = b"".join(raw[p:p+4] for p in (self.start, *self.mirrors))
        else:
            data = bytes(raw[self.span])
        if self.count_at is not None:
            _check(raw[self.count_at:self.count_at+4] ==
                   struct.pack("<I", len(data.rstrip(b"\0"))+4), _UNKNOWN)
        if self.options is not None:
            for value, encoded in self.options.items():
                if encoded == data:
                    return value
            if self.key == "overspeed" and re.fullmatch(rb"HP[0-9A-F]{6}\0+", data):
                value = "#" + data[2:8].decode("ascii")
                _check(self.encode(value) == data, _UNKNOWN)
                return value
            raise ValueError(_UNKNOWN)
        try:
            return "#" + bytes(_REVERSE[data[i:i+4]] for i in (0, 4, 8)).hex().upper()
        except KeyError as exc:
            raise ValueError(_UNKNOWN) from exc

    @property
    def span(self) -> slice:
        return slice(self.start, self.start + (4 if self.mirrors else len(self.encode(self.default))))


def _static(part: str, name_at: int, team: bytes) -> _Field:
    """Length including NUL, an empty sibling string, then the colour name."""
    def encode(name):
        return struct.pack("<IB", len(name)+1, 0) + name.ljust(len(team)+1, b"\0")
    return _Field(part, "tint", name_at-5, "stock", {"stock": encode(team), "off": encode(b"")})


def _swatch(part, prop, at, original, options):
    # Only the name operand and its byte count may move. The TO operation,
    # track type, timing data, conditions and all other bytes remain pinned.
    names = {"stock": original, **options}
    span = max(map(len, names.values())) + 1
    return _Field(part, prop, at+3, "stock", {k: v.ljust(span, b"\0") for k,v in names.items()}, at-28)


def _scale(part, base, locales, upper=100):
    for at, points in [(0x64, base)] + [(0xFC+i*80, n) for i,n in enumerate(locales)]:
        yield _Field(part, "size", at, 100, {pc: struct.pack("<f", points*pc/100)
                                             for pc in range(80, upper+1)})


def _font(part):
    # Treat the seven primary references as a single closed set of vectors.
    # Legacy "alternate" switched only the default. Preserve that exact shape
    # on old drafts. Locale ordering, secondary references, table pointers,
    # and all import descriptors are pinned by the canonical record digest.
    normal, alternate = (232330, 232329) if part == "gear" else (232329, 232330)
    localized = (232743, 743047, 816492, 816492, 816492, 816492)
    return _Field(part, "font", 0x4C, "stock", {
        "stock": struct.pack("<7I", normal, *localized),
        "alternate": struct.pack("<7I", alternate, *localized),
        **{name: struct.pack("<I", fid)*7 for name, fid in FONTS.items()},
    }, mirrors=tuple(0xF4 + i*0x50 for i in range(6)))


def _opacity(part):
    # Linear alpha. Use the nearest byte value, then the format's float storage.
    return _Field(part, "opacity", 0x60, 100,
                  {pc: struct.pack("<f", ((pc*255 + 50)//100)/255) for pc in range(50, 101)})


def _offset(part, at, x, y):
    for pos, prop, origin in ((at, "x", x), (at+4, "y", y)):
        yield _Field(part, prop, pos, 0, {delta: struct.pack("<i", origin+delta)
                                          for delta in range(-3, 4)})


def _fields():
    records = {
        _TEXT | 792170: [_Field("speed", "color", 0x54, "#FFFFFF"), _opacity("speed"), _font("speed"),
                         *_scale("speed", 32, [36]*6)],
        _TEXT | 792171: [_Field("gear", "_rgb", 0x54, "#FFFFFF"), _font("gear"), *_scale("gear", 16, [18]*6)],
        _TEXT | 792172: [_Field("odo", "color", 0x54, "#979797"), _opacity("odo"), _font("odo"),
                         *_scale("odo", 12, [12]*3 + [14]*3, 115)],
        _LAYOUT | 792252: [_static("wrench", 0x1E71, b"HUD_RACER")],
        _LAYOUT | 792513: [_static("wrench", 0x1691, b"HUD_RACER")],
    }
    for number, shift, team in ((792144, 0, b"HUD_RACER"), (792539, 0x150, b"HUD_COP")):
        records[_LAYOUT | number] = [
            _static("needle", 0x3541-shift, team),
            _swatch("bottle", "tint", 0x3A70-shift, b"HUD_BOOSTBAR_FLASH", {"off": b"COP_3"}),
            # This list binds exactly one *initial* faction tint (no trigger).
            # A custom base RGB omits the binding, retaining all command bytes,
            # the gear data provider and transition/condition records verbatim.
            _Field("gear", "_direct", 0x2980-shift, False, {False: struct.pack("<I", 1), True: bytes(4)}),
            _swatch("gear", "palette", 0x2A20-shift, team, _GEAR_COLORS),
            # Paired speed readouts have 16-byte TO slots. Use only their
            # colour names. The speed ratio condition and reset are immutable.
            _swatch("speed", "overspeed", 0x20A0-shift, team, _GEAR_COLORS),
            _swatch("speed", "overspeed", 0x25D0-shift, team, _GEAR_COLORS),
            *_offset("speed", 0x1ECC-shift, 1165, 588),
            *_offset("speed", 0x23FC-shift, 1165, 588),
            *_offset("gear", 0x293C-shift, 1123, 560),
            *_offset("odo", 0x1B3C-shift, 1123, 624),
        ]
    return records


_FIELDS = _fields()
_SCHEMA = {f.part: {} for group in _FIELDS.values() for f in group}
for _group in _FIELDS.values():
    for _field in _group:
        if not _field.key.startswith("_"):
            _SCHEMA[_field.part][_field.key] = _field


def check(styles) -> None:
    _check(isinstance(styles, dict) and styles.keys() <= _SCHEMA.keys(), _INVALID)
    for part, props in styles.items():
        _check(isinstance(props, dict) and props and props.keys() <= _SCHEMA[part].keys(), _INVALID)
        for key, value in props.items():
            if part == "gear" and key == "palette":
                _check(isinstance(value, str) and (value == "stock" or
                       re.fullmatch(r"#[0-9A-Fa-f]{6}", value)), _INVALID)
            else:
                _SCHEMA[part][key].encode(value)


def _check_record(rid, raw):
    canonical = bytearray(raw)
    values = {}
    for f in _FIELDS[rid]:
        value = f.get(raw)
        _check(values.setdefault((f.part, f.key), value) == value, _UNKNOWN)
        f.put(canonical, f.default)
    _check(sha256(canonical).hexdigest() == _ORIGINAL[rid], _UNKNOWN)
    return values


def read(bundle: Bundle) -> dict:
    """Read only independently supported styles. Unknown records remain opaque."""
    if hud_alias.shape(bundle) not in _SHAPES.values():
        return {}
    result, unsupported = {}, set()
    for rid in _FIELDS:
        if rid not in bundle._records:
            continue
        try:
            values = _check_record(rid, bundle._record_bytes(rid))
        except ValueError:
            unsupported.update(f.part for f in _FIELDS[rid])
            continue
        for (part, key), value in values.items():
            if result.setdefault(part, {}).setdefault(key, value) != value:
                # A shared container can contain separate racer/cop records.
                # Never flatten conflicting custom choices into a single value.
                unsupported.add(part)
    if "gear" in result:
        # Check the RGB, the binding count in every layout and the named
        # target together. Partial external edits must remain unsupported.
        gear = result["gear"]
        base, direct = gear.pop("_rgb", None), gear.pop("_direct", None)
        if direct is True and gear.get("palette") == "stock" and base and base not in _GEAR_COLORS:
            gear["palette"] = base
        elif direct is not False or base != "#FFFFFF" or "palette" not in gear:
            unsupported.add("gear")
    return {k: v for k, v in result.items() if k not in unsupported}


def cop_only(bundle: Bundle) -> bool:
    """Use the police palette only when a dial has no racer counterpart."""
    return (_LAYOUT | 792539) in bundle._records and (_LAYOUT | 792144) not in bundle._records


def _check_font_merge(original: Bundle, changed: dict[str, str]) -> None:
    # Mixing distinct localized fonts has crashed the PC HUD on entry. Check
    # the completed group, not individual input layers. Leave unrelated edits
    # to existing third-party designs alone and allow correction in one step.
    if not changed:
        return
    fonts = set(changed.values())
    for part, number in (("speed", 792170), ("gear", 792171), ("odo", 792172)):
        rid = _TEXT | number
        if part not in changed and rid in original._records:
            raw = original._record_bytes(rid)
            try:
                fonts.add(_SCHEMA[part]["font"].get(raw))
            except ValueError:
                # Foreign font mapping. Preserve the unsupported component.
                continue
    _check(len(fonts & {"zh", "ja", "east"}) <= 1, _FONT_CONFLICT)


def patch(bundle: Bundle, styles: dict, restore: dict[str, Bundle]) -> bytes:
    """Merge visual fields in place in their own records. Never copy whole layouts."""
    check(styles)
    _check(styles.keys().isdisjoint(restore), _INVALID)
    selected = styles.keys() | restore.keys()
    available = read(bundle)
    _check(selected <= available.keys(), _UNKNOWN)
    for part, props in styles.items():
        _check(props.keys() <= available[part].keys(), _UNKNOWN)
    # Translate one public choice into both records. Named targets keep the
    # original colour track. All other choices stay in the local TextStyle.
    if "palette" in styles.get("gear", {}):
        color = styles["gear"]["palette"]
        if color != "stock":
            color = color.upper()
        direct = color != "stock" and color not in _GEAR_COLORS
        gear = {**styles["gear"], "_rgb": color if direct else "#FFFFFF",
                "_direct": direct, "palette": "stock" if direct else color}
        styles = {**styles, "gear": gear}
    if "gear" in restore:
        _check("gear" in read(restore["gear"]), _UNKNOWN)
    for donor in set(restore.values()):
        _check(hud_alias.shape(bundle) == hud_alias.shape(donor), _UNKNOWN)
    packed, fonts = {}, {}
    for rid in _FIELDS.keys() & bundle._records.keys():
        fields = [f for f in _FIELDS[rid] if f.part in selected]
        if not fields:
            continue
        raw = bundle._record_bytes(rid)
        updated = bytearray(raw)
        donors = {}
        for f in fields:
            if f.part in restore:
                donor = restore[f.part]
                if donor not in donors:
                    data = donor._record_bytes(rid)
                    _check_record(rid, data)
                    donors[donor] = data
                f.put(updated, f.get(donors[donor]))
            elif f.key in styles[f.part]:
                f.put(updated, styles[f.part][f.key])
        if raw != updated:
            values = _check_record(rid, updated)
            for f in fields:
                if f.key == "font" and f.get(raw) != values[f.part, f.key]:
                    fonts[f.part] = values[f.part, f.key]
            # Recover the original compressed stream when the last change in a
            # shared record is undone, even with a different zlib build.
            match = next((d for d, data in donors.items() if updated == data), None)
            packed[rid] = match._record(rid) if match else zlib.compress(updated, 9)
    _check_font_merge(bundle, fonts)
    return bundle._repack_records(packed)


def validate(candidate: Bundle, original: Bundle, allowed_rids, allowed_parts=None, *,
             rel=None, changed=None) -> set[int]:
    """Prove the entire candidate equals an approved visual delta plus approved pixels."""
    packed, touched, fonts = {}, set(), {}
    for rid in _FIELDS.keys() & original._records.keys() & candidate._records.keys():
        if candidate._record(rid) == original._record(rid):
            continue
        if not packed:
            shape = hud_alias.shape(original)
            _check(shape in _SHAPES.values() and shape == hud_alias.shape(candidate), _UNKNOWN)
            if rel is not None:
                _check(shape == _SHAPES.get(PurePosixPath(rel).stem), _UNKNOWN)
        old = _check_record(rid, original._record_bytes(rid))
        new = _check_record(rid, candidate._record_bytes(rid))
        parts = {part for (part, key), value in new.items() if value != old[part, key]}
        fonts.update({p: v for (p, k), v in new.items() if k == "font" and v != old[p, k]})
        _check(bool(parts) and (allowed_parts is None or parts <= set(allowed_parts)), _OUTSIDE)
        touched.update(parts)
        packed[rid] = candidate._record(rid)
    if packed:
        # A valid edit must still be unambiguous across both layouts and all
        # language/unit mirrors. Reject a one-sided foreign change.
        _check(touched <= read(candidate).keys() & read(original).keys(), _UNKNOWN)
        _check_font_merge(original, fonts)
    result = candidate._validate_streams(original, allowed_rids, packed)
    if changed is not None:
        changed.update(touched)
    return result
