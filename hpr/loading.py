"""Read and patch single-raster, uncompressed PC remaster loading screens in place in memory."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import re
import struct

from PIL import Image

from .images import FILTER

MASK = 0x0fff_ffff


def _bytes(source: Path | bytes):
    if isinstance(source, bytes):
        return source
    source = Path(source)
    if source.stat().st_size > 64 << 20:
        raise ValueError("BNDL 超出支持的纹理容量")
    return source.read_bytes()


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
    if (data[head+12] != 7 or dxgi != 71 or data[head+0x31] != 0 or data[head+0x3d] != 1
            or (depth, layers) != (1, 1) or not (0 < w <= 8192 and 0 < h <= 8192 and w%4 == h%4 == 0)):
        raise ValueError("加载图需要单层、单级 PC BC1 纹理")
    if plain[1] != w*h//2 or body + plain[1] != end:
        raise ValueError("BC1 数据长度与纹理尺寸或索引不符")
    xml = data[end:].rstrip(b"\x00")
    m = re.fullmatch(rb'<ResourceStringTable>\s*<Resource id="([\da-fA-F]{16})" type="RwRaster" name="(\d+)"/>\s*</ResourceStringTable>\s*', xml)
    if not m or int(m[1],16) != obj[0]:
        raise ValueError("纹理名称、内部 ID 或尾表损坏")
    return dict(id=m[2].decode(), internal_id=f"{obj[0]:08X}", width=w, height=h, format="BC1",
                mips=1, offset=body, capacity=plain[1], editable=True, ratio="16:9")


def preview(source: Path | bytes, width=1280, *, raw=False):
    data = _bytes(source)
    r = inspect(data)
    size = r["width"], r["height"]
    img = Image.frombytes("RGBA", size, data[r["offset"]:r["offset"]+r["capacity"]], "bcn", (1,))
    if raw:
        return img
    return img.convert("RGB").resize((width, round(width*9/16)), FILTER, reducing_gap=2.)


def validate(source, original=None):
    data = _bytes(source)
    r = inspect(data)
    start, end = r["offset"], r["offset"] + r["capacity"]
    if original is not None:
        other = _bytes(original)
        if data[:start] != other[:start] or data[end:] != other[end:]:
            raise ValueError("加载图头部、资源 ID 或尾表发生改变")
    decoded = preview(data, raw=True)
    if decoded.getchannel("A").getextrema() != (255, 255):
        raise ValueError("加载图不应包含透明空洞")
    return r


def with_pixels(source, pixels: bytes):
    """Only the BC1 surface may be shared. Always retain this target's IDs."""
    data = _bytes(source)
    r = inspect(data)
    if len(pixels) != r["capacity"]:
        raise ValueError("BC1 数据长度与纹理尺寸或索引不符")
    start = r["offset"]
    return data[:start] + pixels + data[start + r["capacity"]:]


def replace(source, image: Image.Image):
    data = _bytes(source)
    r = inspect(data)
    # The editor works in display space. The game stretches a square GPU surface across the viewport.
    surface = image.convert("RGB").resize((r["width"], r["height"]), FILTER)
    stream = BytesIO()
    surface.save(stream, format="DDS", pixel_format="DXT1")
    encoded = stream.getvalue()
    if (encoded[:4] != b"DDS " or encoded[84:88] != b"DXT1"
            or struct.unpack_from("<I", encoded, 4)[0] != 124 or len(encoded)-128 != r["capacity"]):
        raise ValueError("编码器没有输出期望的 BC1 单层数据")
    out = with_pixels(data, encoded[128:])
    validate(out, data)
    return out

