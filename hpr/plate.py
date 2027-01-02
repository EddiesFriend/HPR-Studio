"""Local PC plate artwork. VEHICLETEX has 51 rasters, including four plate streams.

Only the colour + relief pairs are writable, also in approved wide-plate models. Materials, meshes, shaders,
vehicle data and other shared textures are never produced from a design.
"""
from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
import os
from pathlib import Path
import re
import struct
import zlib

from PIL import Image

from . import bcn
from .dashboard_bundle import _inflate

PATH = "VEHICLES/VEHICLETEX.BIN"
KEY = "p1"
SIZE = (512, 256)
PAIRS = {"racer": (0xCD82C310, 0x7CAA9719), "cop": (0xC5BDC575, 0x0160E1F9)}
# PC 10351285. Only the name-table digests and resource counts, no game data.
# Package order fixes the portable design keys. Never renumber existing models.
WIDE_SIZE = (1024, 256)
WIDE_PAIRS = {"eu": (0x08BE3B80, 0x0D9A69AB)}
_WIDE_META = {
    0x08BE3B80: (71, "d08aa87e89f126c5cfc29bb74d6744f8cb32e9ecfbaebdaa4d1afa0091a62925"),
    0x0D9A69AB: (77, "1e70d2a40d14c4e656ca5d89e9efd81fcc1c7466457328aa67382cdea515f3a7"),
}
_PACKAGES = {
    "p2": (1065149, 371, "c3d3aed3c5930e5e6fdfe884ab078c479191e6be9462928b4218ed70d04ee5ae", "Bugatti Veyron Super Sport", False),
    "p3": (1065267, 413, "192dcad1865a38f767ba1674d33027fb0a67ec9041a5d639c9c8123424e176ff", "Gumpert Apollo Sport", False),
    "p4": (1111099, 350, "e636b0c2dc7674b457583001e3ea2505eb4f8087aac3e5a33c07b647e53edce6", "Lamborghini Countach LP5000QV", False),
    "p5": (1111287, 545, "d724391413c9fc30804a10d16a19c56621f9e02256b8950357ca8f2bc572e107", "Lamborghini Diablo SV", False),
    "p6": (1111341, 376, "9b553d5cc01673a439ae59a2d27e2e9207119e95f3684d3733811fa1f891a027", "Porsche 959", False),
    "p7": (1111395, 409, "67351751098e89365b161ff9fc231ff2d4c3957601482d6c84220ff2d34c098f", "Porsche 911 Turbo (1982)", False),
    "p8": (1111494, 348, "7a215d062c31b1f71079c8c0ea4d8a622e6d647beabe12f4fa0d6798881c3186", "Porsche 911 Speedster", False),
    "p9": (1111611, 538, "5b3f694ab2ca7490afc07689a3928e1e642a14aefccd6608662d6b5495fe083a", "Lamborghini Diablo SV", True),
    "p10": (1111618, 322, "a703f9ffd8bedb027e23281790dc309adfaabb008af7fe85ca79dd7f3f0032c2", "Porsche 959", True),
    "p11": (1111785, 341, "c046d667ff2cc9d8995b2c53f8ce114db3285efdc5e60271e1fa75d6d8531344", "Porsche 911 Speedster", True),
    "p12": (380630, 572, "d7121651b8dff99fd682962e6a0827ba5e8df64c032680b65beb20eb89d415c7", "Pagani Zonda Cinque", False),
    "p13": (380673, 570, "5830ba947299c12b977c90612c283cf9353a053b37409f02e5aa94b68bf5251a", "Pagani Zonda Cinque Roadster", False),
    "p14": (380888, 513, "5d2e2fdfcb8ce944077d215c525cc5b18e20bb61bf40faa2475c4a5b7aeef90c", "Mercedes SLS AMG", False),
    "p15": (529537, 353, "16130dc25c55a968f7c1ad53abcc861279133966feee88834eac44ebff229cf5", "Mercedes SLS AMG", True),
    "p16": (745251, 466, "e0cf9982f158103c3a56a88b0745f1343a8858f7dd4f937be34a8cffcc8f2589", "Pagani Zonda Cinque · NFS", False),
    "p17": (745296, 463, "e1bd4ae15abf97a064fde09ccbf99a7bb854e248482ecb6c5d3f6795330ca19b", "Pagani Zonda Cinque Roadster · NFS", False),
}
WIDE_KEYS = tuple(_PACKAGES)
PATHS = {KEY: PATH, **{k: f"VEHICLES/VEH_{v[0]}_MS.BIN" for k, v in _PACKAGES.items()}}
_PLATE = {k: encoding for pair in PAIRS.values() for k, encoding in zip(pair, (71, 77))}
_COUNT = 51
_MASK = 0x0fffffff
_MAX = 48 << 20
_HEADER = struct.Struct("<4s11I")
_ENTRY = struct.Struct("<20I")
# Known PC name table binds all 51 numeric keys to their specific asset names.
_NAMES = "5b29cf2a41c0cc7f5f9f12025ff9e5e4647696ccc8fe74d05ab318ed0b3afb5e"


def wide_name(key, english=False):
    """Model labels from the PC packages' mesh names and material references."""
    _, _, _, name, cop = _PACKAGES[key]
    suffix = ("Cop" if english else "警察") if cop else ("Racer" if english else "车手")
    return f"{name} · {suffix}"


def _require(ok, message="共享车牌文件的结构或格式不受支持"):
    if not ok:
        raise ValueError(message)


def _read(source):
    if isinstance(source, bytes):
        data = source
    else:
        with Path(source).open("rb") as stream:
            n = os.fstat(stream.fileno()).st_size
            _require(n <= _MAX)
            data = stream.read(n + 1)
            _require(len(data) == n)
    _require(_HEADER.size + _COUNT * _ENTRY.size < len(data) <= _MAX)
    return data


def _mips(width, height, levels):
    for i in range(levels):
        yield max(1, width >> i), max(1, height >> i)


def _length(w, h, levels, code):
    n = sum(((x+3)//4)*((y+3)//4) for x, y in _mips(w, h, levels))
    return n * (8 if code == 71 else 16)


def _pad(value, boundary):
    return (value + boundary - 1) & -boundary


def _chain(image, normal=False):
    # Derive each level from the highest resolution artwork, including 2x1 and 1x1.
    encode = bcn.encode_bc3 if normal else bcn.encode_bc1
    raw = b"".join(encode(image.resize(size, Image.Resampling.LANCZOS))
                   for size in _mips(*image.size, max(image.size).bit_length()))
    return zlib.compress(raw.ljust(_pad(len(raw), 128), b"\0"), level=6)


@lru_cache(maxsize=2)
def _neutral(size):
    # Original normal maps contain embossed ND4SPD and POLICE lettering. Keep the
    # same half-scale zero slopes used by the flat areas, never ghost old text.
    return _chain(Image.new("RGBA", size, (128, 128, 128, 128)), normal=True)


class PlateBundle:
    """Immutable validated input. Build outputs only in memory."""

    def __init__(self, source):
        b = self._data = _read(source)
        magic, version, pc, xml, count, table, meta, gpu, end1, end2, flags, extra = _HEADER.unpack_from(b)
        if flags == 47:
            self._wide()
            return
        self.key, self.size, self.pairs = KEY, SIZE, PAIRS
        _require((magic, version, pc, count, table, flags, extra) == (b"bnd2", 3, 1, _COUNT, 48, 9, 0))
        _require(table + count * _ENTRY.size == meta < gpu < xml == end1 == end2 < len(b)
                 and not (gpu % 128 or xml % 128) and len(b) - xml < 65536
                 and sha256(b[xml:]).hexdigest() == _NAMES)
        ids = [int(x, 16) for x in re.findall(rb'<Resource id="([0-9a-f]{8})"', b[xml:])]
        _require(len(ids) == count)
        self._gpu, self._xml = gpu, xml
        self._streams = {}
        self._pixels = {}
        mpos, pos, total = meta, gpu, 0
        for i, rid in enumerate(ids):
            at = table + i*_ENTRY.size
            t = _ENTRY.unpack_from(b, at)
            _require(t[:5] == (rid, 0, 0, 0, 0x30000060) and t[5] >> 28 == 4
                     and t[6:8] == t[10:12] == (0, 0) and t[14:] == (0, 0, 0, 1, 0, 0))
            mend, end = mpos + t[8], pos + t[9]
            mnext, next_pos = _pad(mend, 16), _pad(end, 128)
            _require(meta + t[12] == mpos < mend <= mnext <= gpu
                     and gpu + t[13] == pos < end <= next_pos <= xml
                     and not any(b[mend:mnext]) and not any(b[end:next_pos]))
            desc = _inflate(b[mpos:mend], 96)
            w, h, d, layers = struct.unpack_from("<4H", desc, 0x34)
            levels, code = desc[0x3d], struct.unpack_from("<I", desc, 0x2c)[0]
            _require(code in (71, 77) and (desc[12], d, layers) == (7, 1, 1)
                     and 4 <= w <= 4096 and 4 <= h <= 4096 and not (w & (w-1) or h & (h-1))
                     and levels == max(w, h).bit_length())
            used = _length(w, h, levels, code)
            full = _pad(used, 128)
            total += full
            _require(full == t[5] & _MASK and total <= 160 << 20)
            packed = b[pos:end]
            pixels = _inflate(packed, full)
            _require(not any(pixels[used:]))
            if rid in _PLATE:
                _require((w, h) == SIZE and code == _PLATE[rid] and levels == 10
                         and desc[0x30:0x34] == (b"\x10\0\0\0" if code == 71 else b"\0"*4))
                self._pixels[rid] = pixels
            self._streams[rid] = at, pos, end
            mpos, pos = mnext, next_pos
        _require(_pad(mpos, 128) == gpu and not any(b[mpos:gpu]) and pos == xml and self._pixels.keys() == _PLATE.keys())

    def _wide(self):
        b = self._data
        magic, version, pc, xml, count, table, meta, gpu, end1, end2, flags, extra = _HEADER.unpack_from(b)
        _require((magic, version, pc, table, flags, extra) == (b"bnd2", 3, 1, 48, 47, 0)
                 and table + count * _ENTRY.size == meta < gpu < xml == end1 == end2 < len(b)
                 and not (gpu % 128 or xml % 128) and len(b) - xml < 131072)
        seal = sha256(b[xml:]).hexdigest()
        self.key = next((k for k, v in _PACKAGES.items() if v[1:3] == (count, seal)), "")
        _require(self.key, "未识别的长版车牌资源")
        self.size, self.pairs = WIDE_SIZE, WIDE_PAIRS
        self._gpu, self._xml, self._streams, self._pixels = gpu, xml, {}, {}
        mpos, pos, total = meta, gpu, 0
        for i in range(count):
            at = table + i * _ENTRY.size
            t = _ENTRY.unpack_from(b, at)
            _require(t[6:8] == t[10:12] == t[14:16] == (0, 0) and t[19] == 0)
            header, length = t[4] & _MASK, t[5] & _MASK
            total += header + length
            mend = mpos + t[8]
            mnext = _pad(mend, 16)
            _require(total <= 64 << 20 and header and meta + t[12] == mpos < mend <= mnext <= gpu
                     and not any(b[mend:mnext]))
            desc = _inflate(b[mpos:mend], header)
            mpos = mnext
            if not t[9]:
                _require(t[13] == t[5] == 0 and t[0] not in _WIDE_META)
                continue
            end = pos + t[9]
            next_pos = _pad(end, 128)
            _require(gpu + t[13] == pos < end <= next_pos <= xml and not any(b[end:next_pos])
                     and t[5] >> 28 == 4 and length)
            pixels = _inflate(b[pos:end], length)
            # Non-plate resources may have repeated IDs. Use a private key outside
            # uint32 to preserve each such stream in its original order.
            rid = t[0] if t[0] in _WIDE_META else -(i + 1)
            if rid in _WIDE_META:
                fmt, digest = _WIDE_META[rid]
                used = _length(*WIDE_SIZE, 11, fmt)
                _require(rid not in self._pixels and t[1:5] == (0, 0, 0, 0x30000060)
                         and t[14:] == (0, 0, 0, 1, 0, 0)
                         and sha256(desc).hexdigest() == digest and _pad(used, 128) == length
                         and not any(pixels[used:]))
                self._pixels[rid] = pixels
            self._streams[rid] = at, pos, end
            pos = next_pos
        _require(_pad(mpos, 128) == gpu and not any(b[mpos:gpu]) and pos == xml
                 and self._pixels.keys() == _WIDE_META.keys())

    def _stream(self, rid):
        _, begin, end = self._streams[rid]
        return self._data[begin:end]

    def image(self, target=None):
        target = target or next(iter(self.pairs))
        _require(target in self.pairs)
        return Image.frombytes("RGBA", self.size, self._pixels[self.pairs[target][0]], "bcn", (1,))

    def fingerprint(self, target):
        _require(target in self.pairs)
        return sha256(b"".join(self._pixels[r] for r in self.pairs[target])).hexdigest()

    def _assemble(self, changes):
        _require(changes.keys() <= self._pixels.keys())
        out = bytearray(self._data[:self._gpu])
        for rid, (at, _, _) in self._streams.items():
            packed = changes[rid] if rid in changes else self._stream(rid)
            struct.pack_into("<I", out, at+36, len(packed))
            struct.pack_into("<I", out, at+52, len(out)-self._gpu)
            out.extend(packed)
            out.extend(b"\0" * (-len(out) % 128))
        for at in (12, 32, 36):
            struct.pack_into("<I", out, at, len(out))
        out.extend(self._data[self._xml:])
        return bytes(out)

    def replace(self, images, *, restore=None, cache=None):
        """Pass a mapping of rendered plates and optional target -> baseline."""
        restore = restore or {}
        touched = images.keys() | restore.keys()
        _require(touched and touched <= self.pairs.keys() and images.keys().isdisjoint(restore))
        changes = {}
        for target, original in restore.items():
            source = _bundle(original)
            _require(source.key == self.key)
            changes.update({rid: source._stream(rid) for rid in self.pairs[target]})
        if images:
            matte = _neutral(self.size)
            for target, image in images.items():
                _require(isinstance(image, Image.Image) and image.size == self.size
                         and image.mode in ("RGB", "RGBA")
                         and ("A" not in image.getbands() or image.getextrema()[3] == (255, 255)),
                         "车牌图片尺寸不正确或包含透明像素")
                base, normal = self.pairs[target]
                pixels = image.convert("RGB")
                # One batch may repeat the same wide artwork across 16 models.
                # Only compressed pixels are reused. Model data stays file-local.
                if cache is None:
                    changes[base] = _chain(pixels)
                else:
                    tag = ("plate-bc1-v1", self.size, sha256(pixels.tobytes()).digest())
                    if tag not in cache:
                        cache[tag] = _chain(pixels)
                    changes[base] = cache[tag]
                changes[normal] = matte
        result = self._assemble(changes)
        validate(result, self, components=touched)
        return result

    def restore(self, baseline, targets):
        return self.replace({}, restore=dict.fromkeys(targets, baseline))


def _bundle(source):
    return source if isinstance(source, PlateBundle) else PlateBundle(source)


def inspect(source):
    bundle = _bundle(source)
    w, h = bundle.size
    return dict(width=w, height=h, format="BC1 + BC3", mips=w.bit_length())


def validate(source, baseline=None, *, components=None, rel=None):
    candidate = _bundle(source)
    if rel is not None:
        _require(rel.upper() == PATHS[candidate.key])
    if baseline is not None:
        old = _bundle(baseline)
        allowed = set(candidate.pairs if components is None else components)
        _require(candidate.key == old.key and allowed <= candidate.pairs.keys())
        # The candidate must be reproducible by changing only these packed
        # streams in the prior file. This also covers XML, metadata and padding.
        changes = {rid: candidate._stream(rid) for target in allowed for rid in candidate.pairs[target]}
        _require(old._assemble(changes) == candidate._data, "共享车牌文件的其他纹理或描述发生了变化")
    return inspect(candidate)


def preview(source, component=""):
    bundle = _bundle(source)
    if bundle.key != KEY or component:
        return bundle.image(component)
    canvas = Image.new("RGB", (512, 512))
    for y, key in enumerate(PAIRS):
        canvas.paste(bundle.image(key), (0, y*256))
    return canvas


# Version 1 contains editing parameters only. Template IDs are immutable, and
# absent options mean "use this template's defaults", including in a pack.
TEMPLATES = frozenset("""
    us-ca us-black us-ny us-fl us-tx us-nv us-az us-hi us-wa us-or
    cn-blue cn-green cn-heavy cn-night cn-yellow cn-yellow-double
    jp-shinagawa jp-yokohama jp-shonan jp-nerima jp-tama jp-gunma
    jp-fuji jp-osaka jp-naniwa jp-kobe jp-kei
    city-olympic city-bayview city-rockport city-palmont city-seacrest city-fairhaven
    city-redview city-ventura city-fortune city-palm city-lakeshore
    studio-minimal studio-racing studio-neon studio-coast studio-ridge studio-circuit studio-solid
""".split())

_RANGES = {
    "mountZoom": (40, 140), "mountX": (-100, 100), "mountY": (-100, 100),
    "size": (35, 145), "gap": (-6, 18), "tx": (-200, 200), "ty": (-110, 110),
    "stroke": (0, 9), "shadow": (0, 12), "zoom": (10, 500), "x": (-250, 250),
    "y": (-250, 250), "angle": (-180, 180), "brightness": (0, 200),
    "contrast": (0, 200), "saturation": (0, 200), "imageOpacity": (0, 100),
}
_ENUMS = {
    "template": TEMPLATES, "face": {"regional", "road", "block", "mono", "slab", "race"},
    "border": {"single", "double", "cut", "off"}, "layout": {"regular", "split", "jdm", "cn"},
    "mount": {"actual", "fill", "custom"},
    "jpType": {"private", "business", "kei", "kei-business"},
    "fit": {"cover", "contain", "stretch"},
}
_TEXT = {"number": 14, "line2": 14, "header": 28, "footer": 28, "kana": 3, "series": 3}
_TEXT_RE = re.compile(r"[a-zA-Z0-9 \-'.,&·•★ー・々〇〆\u3041-\u3096\u30a1-\u30fa\u3400-\u4dbf\u4e00-\u9fff]*")
_BOOLS = {"imageOnly", "showNumber", "fasteners", "decoration", "flipX", "flipY", "off"}
_HEX = {"backing", "paper", "ink", "accent", "trim", "strokeInk"}
_BAD_DESIGN = "车牌设计数据有误"


def check_design(design, media=None):
    """Accept no paths, executable data, font names or bundle instructions."""
    _require(isinstance(design, dict) and design.keys() in ({"version", "targets"}, {"version", "targets", "wide"})
             and type(design["version"]) is int and design["version"] == 1
             and isinstance(design["targets"], dict) and design["targets"]
             and design["targets"].keys() <= PAIRS.keys() | WIDE_PAIRS.keys(), _BAD_DESIGN)
    if "wide" in design:
        wide = design["wide"]
        _require("eu" in design["targets"] and isinstance(wide, list)
                 and 1 <= len(wide) <= len(WIDE_KEYS) and all(isinstance(k, str) and k in WIDE_KEYS for k in wide)
                 and len(set(wide)) == len(wide), _BAD_DESIGN)
    for options in design["targets"].values():
        _require(isinstance(options, dict) and options.keys() >= {"template", "number"}, _BAD_DESIGN)
        template = options["template"]
        _require(isinstance(template, str) and template in TEMPLATES, _BAD_DESIGN)
        if "mount" in options:
            _require(template.startswith(("cn-", "jp-", "us-")) and template != "cn-night"
                     and ("jpType" not in options or template.startswith("jp-")), _BAD_DESIGN)
        else:
            _require(template not in {"cn-yellow", "cn-yellow-double"} and options.get("face") != "regional"
                     and not options.keys() & {"mountZoom", "mountX", "mountY", "backing", "jpType"}, _BAD_DESIGN)
        for field, value in options.items():
            if field in _RANGES:
                lo, hi = _RANGES[field]
                valid = type(value) in (int, float) and lo <= value <= hi
            elif field in _ENUMS:
                valid = isinstance(value, str) and value in _ENUMS[field]
            elif field in _TEXT:
                valid = (isinstance(value, str) and len(value) <= _TEXT[field]
                         and (re.fullmatch("[0-9]*", value) if field == "series" else _TEXT_RE.fullmatch(value)))
            elif field in _HEX:
                valid = isinstance(value, str) and re.fullmatch("#[0-9A-Fa-f]{6}", value)
            elif field in _BOOLS:
                valid = type(value) is bool
            elif field == "source":
                valid = isinstance(value, str) and re.fullmatch("art:[0-9a-f]{64}", value)
                if valid and media is not None:
                    from .dashboard_api import _art_file
                    _art_file(media, value)
            else:
                valid = False
            _require(valid, _BAD_DESIGN)
