"""Read and patch single-raster, uncompressed PC remaster loading screens in place in memory."""
from __future__ import annotations

from pathlib import Path
import re
import struct

from PIL import Image

from . import bcn
from .images import FILTER, bgra_dds_header

MASK = 0x0fff_ffff
_STOCK = (2048, 2048, "BC1")
_MODES = {"standard": _STOCK, "qhd": (2560, 1440, "BGRA8"), "hd": (3840, 2160, "BGRA8")}
_BY_SURFACE = {v: k for k, v in _MODES.items()}


def _canonical_header(rid: int, surface: tuple[int, int, str]) -> bytes:
    """Exact known PC layout used for cross-format transitions in either direction."""
    w, h, fmt = surface
    length = w*h//2 if fmt == "BC1" else 4*w*h
    end = 256+length
    front = bytearray(256)
    struct.pack_into("<4s11I", front, 0, b"bnd2", 3, 1, end, 1, 48, 128, 256, end, end, 8, 0)
    struct.pack_into("<20I", front, 48, rid, 0, 0, 0, 0x30000060, 0x40000000 | length,
                     0, 0, 0x40000060, 0x70000000 | length, 0x70000000, 0x70000000,
                     0, 0, 0, 0, 0, 1, 0, 0)
    struct.pack_into("<I", front, 128+12, 7)
    struct.pack_into("<II4HBB", front, 128+44, 71 if fmt == "BC1" else 87, 16, w, h, 1, 1, 0, 1)
    if fmt == "BC1":
        struct.pack_into("<II", front, 128+72, 128, 4*w)
    return bytes(front)


def _bytes(source: Path | bytes):
    if isinstance(source, bytes):
        if len(source) > 64 << 20:
            raise ValueError("BNDL 超出支持的纹理容量")
        return source
    source = Path(source)
    size = source.stat().st_size
    if size > 64 << 20:
        raise ValueError("BNDL 超出支持的纹理容量")
    with source.open("rb") as stream:
        data = stream.read(size + 1)
    if len(data) != size:
        raise ValueError("读取加载图时文件大小发生变化")
    return data


def inspect(source: Path | bytes):
    data = _bytes(source)
    if len(data) < 0x100:
        raise ValueError("BNDL 文件不完整")
    magic, version, platform, end, count, toc, head, body, sec2, sec3, flags, reserved = \
        struct.unpack_from("<4s11I", data)
    if (magic, version, platform, count, flags, reserved) != (b"bnd2", 3, 1, 1, 8, 0):
        raise ValueError("仅支持重制版 PC 单纹理未压缩的加载图包")
    if not (48 <= toc <= head-80 and head+96 <= body < end < len(data)
            and end == sec2 == sec3 and head % 16 == 0 and body % 128 == 0 and end % 128 == 0):
        raise ValueError("加载图索引、数据段边界或对齐异常")
    obj = struct.unpack_from("<20I", data, toc)
    plain, packed = [x & MASK for x in obj[4:8]], [x & MASK for x in obj[8:12]]
    if not (obj[0] and not any(obj[1:4]) and plain == packed and plain[0] == 96
            and not any(plain[2:]) and not any(obj[12:17]) and obj[17:] == (1, 0, 0)):
        raise ValueError("纹理条目或偏移不兼容")
    dxgi = struct.unpack_from("<I", data, head+0x2c)[0]
    w, h, depth, layers = struct.unpack_from("<4H", data, head+0x34)
    hd = dxgi == 87 and (w, h, "BGRA8") in _BY_SURFACE
    if (data[head+12] != 7 or (dxgi != 71 and not hd) or data[head+0x31] != 0 or data[head+0x3d] != 1
            or (depth, layers) != (1, 1) or not (0 < w <= 8192 and 0 < h <= 8192 and w%4 == h%4 == 0)):
        raise ValueError("加载图需要单层、单级 PC BC1 或已验证的高清纹理")
    if plain[1] != (w*h*4 if hd else w*h//2) or body + plain[1] != end:
        raise ValueError("加载图数据长度与纹理尺寸或索引不符")
    if hd and data[:body] != _canonical_header(obj[0], (w, h, "BGRA8")):
        raise ValueError("高清加载图头部与已验证的结构不符")
    xml = data[end:].rstrip(b"\x00")
    m = re.fullmatch(rb'<ResourceStringTable>\s*<Resource id="([\da-fA-F]{16})" type="RwRaster" name="(\d+)"/>\s*</ResourceStringTable>\s*', xml)
    if not m or int(m[1],16) != obj[0]:
        raise ValueError("纹理名称、内部 ID 或尾表损坏")
    surface = (w, h, "BGRA8" if hd else "BC1")
    return dict(id=m[2].decode(), internal_id=f"{obj[0]:08X}", width=w, height=h, format=surface[2],
                switchable=surface in _BY_SURFACE and data[:body] == _canonical_header(obj[0], surface),
                mips=1, offset=body, capacity=plain[1], editable=True, ratio="16:9")


def _surface(info):
    return info["width"], info["height"], info["format"]


def known(info):
    return _surface(info) in _BY_SURFACE


def switchable(info, path: Path):
    """Old indexes lack this flag. Read one header without rescanning the library."""
    if not known(info):
        return False
    with path.open("rb") as stream:
        return info["offset"] == 256 and stream.read(256) == _canonical_header(
            int(info["internal_id"], 16), _surface(info))


def spec(source) -> str:
    """Accept a fresh file, bytes, or an inspected catalog record for the editor."""
    info = source if isinstance(source, dict) else inspect(source)
    return _BY_SURFACE.get(_surface(info), "standard")


def target(source, spec="standard") -> tuple[int, int, str]:
    info = source if isinstance(source, dict) else inspect(source)
    current = _surface(info)
    if spec == "standard" and current not in _BY_SURFACE:
        return current  # Keep a previously supported, non-stock BC1 layout unchanged.
    if isinstance(spec, str) and spec in _MODES and current in _BY_SURFACE:
        return _MODES[spec]
    raise ValueError("该加载图不支持所选画质")


def _header(data, info, desired):
    current = _surface(info)
    front = data[:info["offset"]]
    if current == desired:
        return front
    rid = int(info["internal_id"], 16)
    if current not in _BY_SURFACE or desired not in _BY_SURFACE or front != _canonical_header(rid, current):
        raise ValueError("加载图头部不支持此规格切换")
    return _canonical_header(rid, desired)


def preview(source: Path | bytes, width=1280, *, raw=False):
    data = _bytes(source)
    r = inspect(data)
    size = r["width"], r["height"]
    surface = memoryview(data)[r["offset"]:r["offset"]+r["capacity"]]
    if r["format"] == "BGRA8":
        img = Image.frombytes("RGBA", size, surface, "raw", "BGRA")
    else:
        img = Image.frombytes("RGBA", size, surface, "bcn", (1,))
    if raw:
        return img
    return img.convert("RGB").resize((width, round(width*9/16)), FILTER, reducing_gap=2.)


def export_dds(source: Path | bytes) -> bytes:
    """Export the actual single surface without recompression."""
    data = _bytes(source)
    r = inspect(data)
    if r["format"] == "BGRA8":
        header = bgra_dds_header(r["width"], r["height"])
    else:
        header = struct.pack("<4s7I44x2I4s20xI16x", b"DDS ", 124, 0x81007,
                             r["height"], r["width"], r["capacity"], 0, 1, 32, 4, b"DXT1", 0x1000)
    return header + data[r["offset"]:r["offset"] + r["capacity"]]


def validate(source, original=None):
    data = _bytes(source)
    r = inspect(data)
    start, end = r["offset"], r["offset"] + r["capacity"]
    if original is not None:
        other = _bytes(original)
        old = inspect(other)
        if (data[:start] != _header(other, old, _surface(r)) or
                data[end:] != other[old["offset"]+old["capacity"]:]):
            raise ValueError("加载图头部、资源 ID 或尾表发生改变")
    decoded = preview(data, raw=True)
    if decoded.getchannel("A").getextrema() != (255, 255):
        raise ValueError("加载图不应包含透明空洞")
    return r


def with_pixels(source, pixels: bytes, *, spec="standard"):
    """Only the surface may be shared. Always retain this target's IDs and name table."""
    data = _bytes(source)
    r = inspect(data)
    w, h, fmt = desired = target(r, spec)
    if len(pixels) != (w*h//2 if fmt == "BC1" else 4*w*h):
        raise ValueError("加载图数据长度与纹理尺寸或索引不符")
    return b"".join((_header(data, r, desired), pixels, data[r["offset"]+r["capacity"]:]))


def replace(source, image: Image.Image, *, spec="standard"):
    data = _bytes(source)
    w, h, fmt = target(data, spec)
    # The editor can render directly into the destination surface with a 16:9 viewport.
    surface = image if image.mode == "RGB" else image.convert("RGB")
    if surface.size != (w, h):
        surface = surface.resize((w, h), FILTER)
    pixels = (bcn.encode_bc1(surface) if fmt == "BC1" else
              surface.convert("RGBA").tobytes("raw", "BGRA"))
    out = with_pixels(data, pixels, spec=spec)
    validate(out, data)
    return out

