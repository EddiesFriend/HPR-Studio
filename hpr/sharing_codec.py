"""Portable, self-contained designs. The archive never grants access to a path.

Version 1 uses stored ZIP members, a typed manifest, and clean RGBA PNGs.
Input records are checked before and after decoding. No extraction, scripts,
URLs, fonts, game bundles, account/save records or executable payloads.
"""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import math
import re
import stat
import struct
import unicodedata
import zipfile
import zlib

from PIL import Image

from . import dashboard_api, dashboard_style, hud, pairing
from .vault import DASHBOARD_KEYS, HASH

MAX_BYTES = 128 << 20
MAX_MANIFEST = 256 << 10
MAX_ART = 64 << 20
MAX_IMAGES = 128
MAX_EDGE = 16384
MAX_PIXELS = 36_000_000
TOTAL_PIXELS = 72_000_000
FORMAT = dict(format="hprpack", version=1, minimum="1.3.2", target="NFSHPR-PC-10351285",
              untouched="preserve")
PARTS = ("hud", "plate", "decals")
_MANIFEST = "manifest.json"
_BOUNDS = {
    "opacity": (0, 100), "imageOpacity": (0, 100), "contrast": (0, 200),
    "brightness": (0, 200), "saturation": (0, 250), "hue": (-180, 180),
    "glow": (0, 6), "outline": (0, 3), "shadow": (0, 100), "zoom": (10, 500),
    "x": (-250, 250), "y": (-250, 250), "angle": (-180, 180),
}
_CHOICES = {"profile": ("original", "blade", "split", "long"),
            "typeface": ("original", "sport", "mono", "technical"),
            "fit": ("contain", "cover", "stretch")}
_SWITCHES = {"blend", "shade", "hidden", "flipX", "flipY", "off", "restore"}
_INVALID = "分享文件损坏或内容不受支持"
_SIZE = "超出分享包大小或像素限制"
_ART = "图片损坏或校验不通过"
_DESIGN = "设计参数不受支持"
_PRIVATE = "请移除路径、链接和个人信息"


def check(ok, reason=_INVALID):
    if not ok:
        raise ValueError(reason)


def label(value, length, *, required=False):
    check(type(value) is str and len(value) <= length and (value.strip() or not required), _DESIGN)
    check(not any(unicodedata.category(c) in ("Cc", "Cs", "Cf") for c in value)
          and not re.search(r'\\|(?i:[a-z]:/|://|www\.|file:|/users/|/home/|gh[pousr]_|github_pat_)', value),
          _PRIVATE)
    return value.strip()


def _num(value, bounds):
    return type(value) in (int, float) and bounds[0] <= value <= bounds[1] and math.isfinite(value)


def _hash(value):
    check(type(value) is str and HASH.fullmatch(value), _ART)
    return value


def ref(value):
    check(type(value) is str and value.startswith("art:"), _ART)
    return _hash(value[4:])


def textures(design):
    """Same texture toggles as hasEffect in dashboard.ts."""
    defaults = dict(typeface="original", profile="original", blend=False, hidden=False,
                    tint="", opacity=100, contrast=100, brightness=100, saturation=100,
                    hue=0, glow=0, outline=0, shadow=0)
    visible = set()
    for key, options in design["layers"].items():
        if ("source" in options or any(options.get(k, v) != v for k, v in defaults.items())):
            check(key not in dashboard_style.READOUTS and key not in hud.STYLES, _DESIGN)
            visible.add(key)
    return visible


def affected(design):
    visible = textures(design) | design.get("styles", {}).keys()
    check(visible, "请选择包含修改的驾驶界面草稿")
    return visible


def equipment(design, keys):
    """Only active pictograms for the chosen teams can carry artwork."""
    colour = design.get("styles", {}).get("hudWeaponText", {}).get("icons", "stock")
    if colour == "stock":
        return set()
    check(type(keys) is list and 0 < len(keys) <= len(DASHBOARD_KEYS)
          and all(type(k) is str and k in DASHBOARD_KEYS.values() for k in keys), _DESIGN)
    return set().union(*(hud.GROUP_ICONS.get(k, ()) for k in keys))


def _hud(item):
    check(type(item) is dict and item.keys() == {"key", "keys", "design"}, _DESIGN)
    keys = item["keys"]
    check(type(keys) is list and 0 < len(keys) <= len(DASHBOARD_KEYS)
          and all(k in DASHBOARD_KEYS.values() for k in keys) and len(set(keys)) == len(keys)
          and item["key"] in DASHBOARD_KEYS.values(), _DESIGN)
    design = item["design"]
    check(type(design) is dict and type(design.get("layers")) is dict
          and type(design.get("sources")) is dict and len(design["layers"]) <= 192, _DESIGN)
    sources = design["sources"]
    required = set()
    detached = {}
    for key, layer in design["layers"].items():
        check(type(layer) is dict and layer.get("restore", False) is False, _DESIGN)
        for name, value in layer.items():
            if name == "source":
                check(key not in dashboard_style.READOUTS and key not in hud.STYLES
                      and type(value) is int and 1 <= value <= 999999
                      and str(value) in sources and not layer.get("off") and not layer.get("hidden"), _DESIGN)
                required.add(str(value))
            elif name in _SWITCHES:
                check(type(value) is bool, _DESIGN)
            elif name in _CHOICES:
                check(value in _CHOICES[name], _DESIGN)
            elif name == "tint":
                check(type(value) is str and re.fullmatch(r"(?:#[a-fA-F0-9]{6})?", value), _DESIGN)
            else:
                check(name in _BOUNDS and _num(value, _BOUNDS[name]), _DESIGN)
        detached[key] = {k: v for k, v in layer.items() if k != "source"}
    # Validate all component identities and style types using the same gate as
    # local edits, without resolving ANY archive hash against the user's files.
    dashboard_api._check_design({**design, "layers": detached, "sources": {}})
    changed = affected(design)
    check((changed & hud.ICONS) <= equipment(design, keys), _DESIGN)
    check(sources.keys() == required, _ART)
    numbers = design["layers"].get("numbers", {})
    if numbers.get("blend"):
        check(design["layers"].get("face", {}).get("source") and not numbers.get("source")
              and not numbers.get("hidden"), _DESIGN)
    return {ref(s) for s in sources.values()}


def _plate(design):
    from .plate import check_design
    check_design(design)
    check(type(design) is dict and type(design.get("targets")) is dict, _DESIGN)
    refs = set()
    for target in design["targets"].values():
        for key, value in target.items():
            if key == "source":
                check(not target.get("off"), _ART)
                refs.add(ref(value))
            elif isinstance(value, str):
                label(value, 128)
    return refs


def _decals(rows, meta):
    check(type(rows) is list and 1 <= len(rows) <= MAX_IMAGES, _DESIGN)
    seen, refs = set(), set()
    for row in rows:
        check(type(row) is dict and row.keys() == {"key", "source", "icon", "picker", "compensate"}
              and type(row["key"]) is str and re.fullmatch(r"d[0-9]{1,10}", row["key"])
              and row["key"] not in seen and type(row["compensate"]) is bool, _DESIGN)
        pairing.picker_enabled(row)
        seen.add(row["key"])
        digest = ref(row["source"])
        check(digest in meta and max(meta[digest]["width"], meta[digest]["height"]) <= 4096, _ART)
        refs.add(digest)
    return refs


def _dimensions(w, h):
    check(type(w) is int and type(h) is int and 0 < w <= MAX_EDGE and 0 < h <= MAX_EDGE
          and w * h <= MAX_PIXELS, _SIZE)


def validate(manifest):
    check(type(manifest) is dict and manifest.keys() == FORMAT.keys() | {
        "kind", "name", "author", "description", "images", "designs"})
    check(type(manifest.get("version")) is int and manifest["minimum"] in ("1.3.2", "1.3.3")
          and all(manifest[k] == v for k, v in FORMAT.items() if k != "minimum"),
          "分享格式或游戏版本不兼容")
    label(manifest["name"], 72, required=True)
    label(manifest["author"], 48)
    label(manifest["description"], 320)
    art = manifest["images"]
    check(type(art) is dict and len(art) <= MAX_IMAGES, _SIZE)
    pixels = total = 0
    for digest, meta in art.items():
        _hash(digest)
        check(type(meta) is dict and meta.keys() == {"width", "height", "bytes"}, _ART)
        _dimensions(meta["width"], meta["height"])
        check(type(meta["bytes"]) is int and 0 < meta["bytes"] <= MAX_ART, _SIZE)
        pixels += meta["width"] * meta["height"]
        total += meta["bytes"]
    check(pixels <= TOTAL_PIXELS and total <= MAX_BYTES, _SIZE)
    designs = manifest["designs"]
    check(type(designs) is dict and designs and designs.keys() <= set(PARTS), _DESIGN)
    check(manifest["kind"] == (next(iter(designs)) if len(designs) == 1 else "collection"), _DESIGN)
    required = set()
    if "hud" in designs:
        required.update(_hud(designs["hud"]))
    if "plate" in designs:
        required.update(_plate(designs["plate"]))
        if any("mount" in recipe for recipe in designs["plate"]["targets"].values()):
            check(manifest["minimum"] == "1.3.3", "分享格式或游戏版本不兼容")
    if "decals" in designs:
        required.update(_decals(designs["decals"], art))
    check(required == art.keys(), _ART)


def png(image):
    """Strip EXIF, ICC, comments and other source metadata after colour conversion."""
    _dimensions(*image.size)
    out = BytesIO()
    rgba = image.convert("RGBA") if image.mode != "RGBA" else image.copy()
    with rgba:
        rgba.info.clear()
        rgba.save(out, format="PNG", compress_level=3)
    check(out.tell() <= MAX_ART, _SIZE)
    return out.getvalue()


def _meta(data):
    check(type(data) is bytes and 45 <= len(data) <= MAX_ART
          and data[:16] == b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
          and data[24:29] == b"\x08\x06\x00\x00\x00", _ART)
    w, h = struct.unpack_from(">II", data, 16)
    _dimensions(w, h)
    return dict(width=w, height=h, bytes=len(data))


def _validate_png(data, meta):
    check(_meta(data) == meta, _ART)
    # Bound both encoded length and actual deflated scanlines. Only the
    # non-interlaced 8-bit RGBA PNG subset produced by Studio is accepted.
    pos = 8
    remaining = (1 + meta["width"] * 4) * meta["height"]
    stream = zlib.decompressobj()
    view = memoryview(data)
    for index in range(4096):
        check(pos + 12 <= len(data), _ART)
        n, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + n + 8
        check(end + 4 <= len(data)
              and zlib.crc32(view[pos+4:end]) == struct.unpack_from(">I", data, end)[0], _ART)
        if index and kind == b"IEND":
            check(not n and not remaining and stream.eof and end + 4 == len(data), _ART)
            with Image.open(BytesIO(data), formats=("PNG",)) as image:
                image.load()
            return
        if index:
            check(kind == b"IDAT" and 0 < n <= 1 << 20 and not stream.eof, _ART)
            payload = view[pos+8:end]
            while payload:
                chunk = stream.decompress(payload, min(1 << 20, remaining + 1))
                remaining -= len(chunk)
                check(remaining >= 0 and not stream.unused_data, _ART)
                payload = stream.unconsumed_tail
        pos = end + 4
    raise ValueError(_ART)


def _json(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _entry(name):
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | 0o600) << 16
    return info


def create(name, author, description, designs, images):
    """Build deterministic STORE archives. PNGs already contain deflate streams."""
    check(type(designs) is dict and designs, _DESIGN)
    compatibility = FORMAT
    if "plate" in designs:
        _plate(designs["plate"])
        if any("mount" in recipe for recipe in designs["plate"]["targets"].values()):
            compatibility = {**FORMAT, "minimum": "1.3.3"}
    manifest = dict(**compatibility, name=label(name, 72, required=True), author=label(author, 48),
                    description=label(description, 320), kind=next(iter(designs)) if len(designs) == 1
                    else "collection", designs=designs, images={h: _meta(b) for h, b in images.items()})
    validate(manifest)
    data = _json(manifest)
    check(len(data) <= MAX_MANIFEST, _SIZE)
    out = BytesIO()
    with zipfile.ZipFile(out, "w", allowZip64=False) as archive:
        archive.writestr(_entry(_MANIFEST), data)
        for digest in sorted(images):
            check(sha256(images[digest]).hexdigest() == digest, _ART)
            _validate_png(images[digest], manifest["images"][digest])
            archive.writestr(_entry("art/" + digest + ".png"), images[digest])
    check(out.tell() <= MAX_BYTES, _SIZE)
    return out.getvalue(), manifest


def _check_directory(data):
    # Check the *actual* central directory size and shape before zipfile can
    # allocate ZipInfo objects. Reject split ZIPs, comments, extras, ZIP64,
    # hidden prefix/suffix records, alternate names and data descriptors.
    check(type(data) is bytes and 22 <= len(data) <= MAX_BYTES, _SIZE)
    tag, disk, root, count, all_count, size, offset, comment = struct.unpack_from("<4s4H2IH", data, len(data)-22)
    check(tag == b"PK\x05\x06" and disk == root == comment == 0 and count == all_count
          and 1 <= count <= MAX_IMAGES + 1 and size <= count * 128 and offset + size == len(data)-22)
    cursor = offset
    previous = 0
    names = set()
    for i in range(count):
        check(cursor + 46 <= len(data) and data[cursor:cursor+4] == b"PK\x01\x02")
        flags, method, _, _, _, packed, raw, n, extra, note, start, _, mode, local = struct.unpack_from(
            "<4H3I5H2I", data, cursor+8)
        check(flags == method == extra == note == start == 0 and packed == raw and local == previous
              and stat.S_ISREG(mode >> 16) and not (mode & 0x410)
              and 0 < raw <= (MAX_ART if i else MAX_MANIFEST))
        name = data[cursor+46:cursor+46+n]
        check((re.fullmatch(rb"art/[0-9a-f]{64}\.png", name) if i else name == b"manifest.json")
              and name not in names)
        names.add(name)
        check(data[local:local+4] == b"PK\x03\x04" and data[local+4:local+30] == data[cursor+6:cursor+32]
              and data[local+30:local+30+n] == name)
        previous += 30+n+raw
        cursor += 46+n
    check(previous == offset and cursor == offset+size)


def _decode(data, checkpoint):
    _check_directory(data)
    with zipfile.ZipFile(BytesIO(data)) as archive:
        check(not archive.comment)
        stream = archive.read(_MANIFEST)
        manifest = json.loads(stream.decode("utf-8"))
        # Canonical encoding rejects duplicate JSON keys, non-finite numbers,
        # escaped control keys, surrogates and byte-order marks.
        check(stream == _json(manifest))
        validate(manifest)
        meta = manifest["images"]
        check(archive.namelist() == [_MANIFEST] + ["art/" + h + ".png" for h in sorted(meta)], _ART)
        images = {}
        for digest, info in meta.items():
            checkpoint()
            item = archive.read("art/" + digest + ".png")
            check(sha256(item).hexdigest() == digest, _ART)
            _validate_png(item, info)
            images[digest] = item
        return manifest, images


def decode(data, checkpoint=lambda: None):
    """Only return content after every entry and every reference passed."""
    try:
        return _decode(data, checkpoint)
    except (zipfile.BadZipFile, OSError, RecursionError, OverflowError, TypeError, KeyError, IndexError,
            UnicodeError, SyntaxError, struct.error, zlib.error, Image.DecompressionBombError) as exc:
        raise ValueError(_INVALID) from exc
