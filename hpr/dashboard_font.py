"""Read-only, installation-local FontResource samples for the HUD editor.

The game font bundles are not mixed dashboard bundles. Decode only the BC3
blocks touching the fourteen readout glyphs, never send or store a full atlas.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import math
from pathlib import Path
import struct
from threading import Lock
from zlib import crc32

from PIL import Image

from . import catalog
from .dashboard_bundle import _ENTRY, _HEADER, _MASK, _inflate, _names
from .dashboard_style import FONTS
from .vault import Conflict

CHARACTERS = "0123456789NR.,"
_MAX_FILE = 8 << 20


def _valid(condition):
    if not condition:
        raise ValueError("Unsupported HUD font")


def _streams(data: bytes, font_id: int):
    _valid(_HEADER.size + 2 * _ENTRY.size <= len(data) <= _MAX_FILE)
    magic, version, pc, xml, count, table, meta, gpu, end, end2, flags, extra = _HEADER.unpack_from(data)
    _valid((magic, version, pc, count, flags, extra) == (b"bnd2", 3, 1, 2, 9, 0)
           and table == _HEADER.size and meta == table + 2 * _ENTRY.size
           and meta < gpu < xml == end == end2 < len(data) and gpu % 128 == xml % 128 == 0)
    names = _names(data[xml:], count)
    entries = list(_ENTRY.iter_unpack(data[table:meta]))
    raster, font = sorted(entries, key=lambda e: e[17])
    _valid(len(names) == 2 and raster[1:4] == (0, 0, 0) and raster[16:] == (0, 1, 0, 0)
           and raster[4] == 0x30000060 and raster[5] >> 28 == 4 and raster[13] == 0
           and raster[0] == crc32(f"{font_id}1.tga".encode("ascii"))
           and font[0] == crc32(str(font_id).encode("ascii"))
           and names.get(raster[0]) in (("RwRaster", f"{font_id}1.tga"), ("Texture", f"{font_id}1.tga"))
           and font[1:4] == (0, raster[0], 0) and font[17:] == (48, 1, 0)
           and font[4] >> 28 == 4 and font[5] == font[9] == font[13] == 0
           and names.get(font[0]) == ("FontResource", str(font_id)))
    cursor = meta
    for entry in entries:
        _valid(entry[6:8] == entry[10:12] == entry[14:16] == (0, 0)
               and cursor == meta + entry[12] < cursor + entry[8] <= gpu
               and 0 < entry[4] & _MASK <= 256 << 10)
        cursor = (cursor + entry[8] + 15) & -16
    _valid((cursor + 127) & -128 == gpu and 0 < raster[9] <= xml - gpu
           and (gpu + raster[9] + 127) & -128 == xml)

    def descriptor(entry):
        start = meta + entry[12]
        return _inflate(data[start:start + entry[8]], entry[4] & _MASK)

    info = descriptor(font)
    _valid(len(info) >= 0x290 and font[16] == len(info) - 16
           and struct.unpack_from("<QQ", info) == (10, font[16])
           and struct.unpack_from("<IQ", info, 0x13C) == (1, 0x280)
           and info[0x174:0x17B] == f"{font_id}\0".encode("ascii")
           and struct.unpack_from("<QII", info, font[16]) == (raster[0], 0x280, 0))
    desc = descriptor(raster)
    w, h, depth, layers = struct.unpack_from("<4H", desc, 0x34)
    levels = desc[0x3D]
    _valid(struct.unpack_from("<I", desc, 0x2C)[0] == 77 and desc[12] == 7
           and depth == layers == 1 and (w, h) in ((2048, 1024), (2048, 2048), (4096, 4096))
           and levels in (1, w.bit_length()))
    n = sum(max(4, w >> i) * max(4, h >> i) for i in range(levels))
    _valid(raster[5] & _MASK == (n + 127) & -128)
    pixels = _inflate(data[gpu:gpu + raster[9]], raster[5] & _MASK)
    return info, w, h, pixels


def _alpha(pixels, w, h, x, y, width, height):
    # The Eastern European comma starts at x=-1. The outer pixel is padding,
    # not the last block of the preceding row. Let crop pad it transparently.
    left, top = max(0, x // 4), max(0, y // 4)
    right, bottom = min(w // 4, (x + width + 3) // 4), min(h // 4, (y + height + 3) // 4)
    blocks = b"".join(pixels[row*w*4 + left*16:row*w*4 + right*16] for row in range(top, bottom))
    tile = Image.frombytes("RGBA", ((right-left)*4, (bottom-top)*4), blocks, "bcn", (3,))
    u, v = x - left*4, y - top*4
    return tile.getchannel("A").crop((u, v, u + width, v + height))


def sample(data: bytes, font_id: int):
    """Return a white alpha strip, pixel advances/bearings and atlas pixels per em."""
    info, w, h, pixels = _streams(data, font_id)
    mx, my, _, _, _, count, rows, codes = struct.unpack_from("<5fIQQ", info, 16)
    _valid(14 <= count <= 4096 and codes == 0x290 and (codes + count * 2 + 31) & -32 == rows
           and rows + count * 32 == len(info) - 16
           and 1 < mx < 128 and 1 < my < 128 and math.isclose(w/mx, h/my, rel_tol=1e-5))
    codepoints = struct.unpack_from(f"<{count}H", info, codes)
    # The game uses 128 buckets indexed by the low seven bits. A linear
    # search could find plausible glyphs that a damaged game index cannot.
    limits = struct.unpack_from("<129H", info, 0x38)
    _valid(limits[0] == 0 and limits[-1] == count and not any(info[codes + count * 2:rows]))
    for bucket, (a,b) in enumerate(zip(limits, limits[1:])):
        _valid(a <= b <= count and all((codepoints[j] & 127) == bucket and
               (j == a or codepoints[j] > codepoints[j-1]) for j in range(a, b)))
    metrics, images = {}, []
    pen = 2
    for char in CHARACTERS:
        code = ord(char)
        index = codepoints.index(code, limits[code], limits[code+1])
        *uv, tag = struct.unpack_from("<7fI", info, rows + index*32)
        _valid(tag == 0x203E8 and all(math.isfinite(v) for v in uv))
        x, y, width, height, dx, dy, advance = [u * (h if i % 2 else w) for i, u in enumerate(uv)]
        _valid(all(v.is_integer() for v in (x, y, width, height))
               and 4 <= width <= 192 and 4 <= height <= 192
               and -1 <= x <= w - width + 1 and -1 <= y <= h - height + 1
               and -192 <= dx <= 192 and -192 <= dy <= 192 and 0 < advance <= 192)
        tile = _alpha(pixels, w, h, int(x), int(y), int(width), int(height))
        _valid(tile.getbbox())
        metrics[char] = [pen, tile.width, tile.height, dx, dy, advance]
        images.append((pen, tile))
        pen += tile.width + 4
    strip = Image.new("LA", (pen, max(tile.height for _, tile in images)), (255, 0))
    for at, tile in images:
        strip.paste((255, 255), (at, 0, at + tile.width, tile.height), tile)
    return strip, metrics, w / mx


@dataclass(frozen=True)
class FontBook:
    faces: dict
    locale: str
    stamp: str

    def previews(self, url):
        return {key: dict(strip=url(strip), glyphs=metrics, em=em)
                for key, (strip, metrics, em) in self.faces.items()}


def locale_hint():
    """Estimate from the installer's two locale entries. Never use the app language."""
    try:
        import winreg
    except ImportError:
        return ""
    seen = set()
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\EA Games\Need For Speed Hot Pursuit Remastered",
                                0, winreg.KEY_READ | view) as key:
                value, kind = winreg.QueryValueEx(key, "locale")
            if kind == winreg.REG_SZ:
                seen.add(value.lower().replace("-", "_").split("_")[0])
        except OSError:
            continue
    if len(seen) == 1:
        lang = seen.pop()
        if lang in ("zh", "ja", "ru", "pl", "cs", "hu", "en", "fr", "it", "de", "nl", "es"):
            return lang
    return ""


# Keep at most five tiny strips in memory. Every new request still verifies
# the local bytes, even if two installations use the same file names.
_cache = {}
_lock = Lock()


def from_game(game: Path) -> FontBook:
    # Missing or unrecognised font bundles must not break image-only work.
    locale = locale_hint()
    stamp = sha256(locale.encode("ascii"))
    faces = {}
    for name, fid in FONTS.items():
        try:
            path = catalog.mapped_path(game, f"UI/FONTS/{fid}.BNDL")
            with path.open("rb") as stream:
                raw = stream.read(_MAX_FILE + 1)
            fingerprint = sha256(raw).digest()
            with _lock:
                cached = _cache.get(fid)
                if not cached or cached[0] != fingerprint:
                    cached = _cache[fid] = fingerprint, sample(raw, fid)
                faces[name] = cached[1]
            stamp.update(struct.pack("<I", fid) + fingerprint)
        except (OSError, Conflict, ValueError):
            continue
    return FontBook(faces, locale, stamp.hexdigest())


def _resolve(part, option, locale):
    override = {"ja": "ja", "zh": "zh", "ru": "east", "pl": "east", "cs": "east", "hu": "east"}.get(locale)
    if option in ("stock", "alternate"):
        is_gear = (part == "gear") != (option == "alternate")
        option = override or ("gear" if is_gear else "speed")
    points = {"speed": 36 if override else 32, "gear": 18 if override else 16,
              "odo": 14 if locale in ("pl", "cs", "hu") else 12}
    return option, points[part]


def draw(canvas, book: FontBook, part: str, options: dict, text: str, color) -> bool:
    """Static gallery/export pose. Use the same layout units as dashboardScene.ts."""
    key, points = _resolve(part, options["font"], book.locale)
    if key not in book.faces:
        return False
    strip, metrics, em = book.faces[key]
    scale = points * options["size"] / (100 * em)
    slot = {"speed": 23, "gear": 0, "odo": 9}[part] / scale
    pen = -sum(slot if slot and c.isdigit() else metrics[c][5] for c in text) / 2
    anchor = {"speed": 588, "gear": 560, "odo": 624}[part]
    center = options["x"] - (2 if part == "speed" else 0)
    top = anchor - 513 + options["y"]
    alpha = options.get("opacity", 100)
    inset = 0
    for i, c in enumerate(text):
        x, w, h, dx, dy, advance = metrics[c]
        # Measured HUD spacing. The leading digit is centred in its slot,
        # while the dot sits next to its preceding digit at natural width.
        digit = slot > 0 and c.isdigit()
        if digit:
            inset = (slot-advance)/2
        shift = inset if i == 0 else 0 if digit else -inset
        tile = strip.crop((x, 0, x + w, h)).getchannel("A")
        scaled = (max(1, round(w*scale*648/194)), max(1, round(h*scale*468/140)))
        tile = tile.resize(scaled, Image.Resampling.LANCZOS)
        if alpha != 100:
            tile = tile.point(lambda a: a * alpha / 100)
        glyph = Image.new("RGBA", scaled, color)
        glyph.putalpha(tile)
        left = round(324 + (center + (pen + dx + shift)*scale)*648/194)
        y = round((top + dy*scale)*468/140)
        canvas.alpha_composite(glyph, (left, y))
        pen += slot if digit else advance
    return True
