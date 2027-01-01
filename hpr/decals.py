"""HPR PC Decal Library: checked bnd2/RwRaster reader and in-memory editor.

The game keeps texture metadata, GPU blocks and resource names separately.
Only an identified D/M pair can be edited. No function writes to the source.
The labels, resource mappings and observed format variants are documented
in research/decals/README.md.
"""
from __future__ import annotations

import os
import re
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image, ImageFilter

from . import bcn, images
from .decal_labels import CATEGORIES, label


class DecalError(ValueError):
    """Invalid, inconsistent or unsupported HPR decal resource."""


Source = Path | str | bytes
_MAX_FILE_BYTES = 32 * 1024 * 1024
_MAX_RAW_BYTES = 64 * 1024 * 1024
_HEADER = struct.Struct("<4s11I")
_ENTRY = struct.Struct("<20I")
_RGBA_NAMES = {71: (1, "DXT1"), 77: (3, "DXT5")}
_RESOURCE = re.compile(
    r"gamedb://alaska/WrapEditor/(?:(DecalLibrary)/)?Textures/"
    r"(.+)_([DMI])\.png\?ID=([0-9]{1,10})$"
)


def _check(ok: bool, why: str) -> None:
    if not ok:
        raise DecalError(why)


def _load(source: Source) -> bytes:
    if isinstance(source, bytes):
        data = source
    else:
        with Path(source).open("rb") as stream:
            length = os.fstat(stream.fileno()).st_size
            _check(length <= _MAX_FILE_BYTES, "贴图包文件大小超出支持范围")
            data = stream.read(length + 1)
            _check(len(data) == length, "读取过程中贴图包大小发生变化")
    _check(_HEADER.size <= len(data) <= _MAX_FILE_BYTES, "贴图包文件大小超出支持范围")
    return data


def _aligned(size: int, step: int) -> int:
    return (size + step - 1) & -step


def _inflate(payload: bytes, size: int) -> bytes:
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(payload, size + 1)
    except zlib.error as exc:
        raise DecalError("贴图压缩流损坏") from exc
    _check(
        decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail and len(raw) == size,
        "贴图压缩流与声明长度不一致",
    )
    return raw


def _resource_names(data: bytes, count: int) -> dict[int, str]:
    _check(len(data) <= 256 * 1024 and b"<!" not in data and data.endswith(b"\0"),
           "贴图资源名称表缺失结尾或格式不受支持")
    try:
        root = ElementTree.fromstring(data[:-1].decode("utf-8"))
    except (UnicodeError, ElementTree.ParseError) as exc:
        raise DecalError("贴图资源名称表损坏") from exc
    _check(root.tag == "ResourceStringTable" and len(root) == count, "贴图索引与名称表不一致")
    names = {}
    for node in root:
        rid = node.get("id", "")
        uri = node.get("name", "")
        _check(node.tag == "Resource" and node.get("type") == "RwRaster" and not len(node)
               and re.fullmatch(r"[a-fA-F0-9]{8}", rid) is not None and len(uri) <= 512,
               "贴图资源名称记录不受支持")
        names[int(rid, 16)] = uri
    _check(len(names) == count and len(set(names.values())) == count, "贴图资源名称或 ID 重复")
    return names


def _level_size(width: int, height: int, code: int) -> int:
    return ((width + 3) // 4) * ((height + 3) // 4) * (8 if code == 71 else 16)


def _data_size(width: int, height: int, code: int, levels: int) -> int:
    return sum(_level_size(max(1, width >> k), max(1, height >> k), code)
               for k in range(levels))


@dataclass(frozen=True, slots=True)
class _Raster:
    rid: int
    uri: str
    role: str
    key: str
    resource_id: int
    decal: bool
    code: int
    width: int
    height: int
    levels: int
    payload: bytes
    pixels: bytes

    @property
    def size(self) -> tuple[int, int]:
        return self.width, self.height

    @property
    def internal_id(self) -> str:
        return self.rid.to_bytes(4, "little").hex("_").upper()

    @property
    def data_size(self) -> int:
        return _data_size(self.width, self.height, self.code, self.levels)

    def decode(self) -> Image.Image:
        return Image.frombytes("RGBA", self.size, self.pixels, "bcn", _RGBA_NAMES[self.code])


@dataclass(frozen=True, slots=True)
class _Bundle:
    data: bytes
    pixel_start: int
    xml_start: int
    kind: str
    items: tuple[_Raster, ...]

    def by_role(self, role: str) -> _Raster:
        matches = [item for item in self.items if item.role == role]
        _check(len(matches) == 1, f"贴图包缺少唯一的 {role} 资源")
        return matches[0]

    def repack(self, changes: dict[int, bytes]) -> bytes:
        """Keep all IDs, metadata, strings and unchanged zlib streams verbatim."""
        _check(changes.keys() <= {r.rid for r in self.items}, "目标贴图不属于当前资源包")
        out = bytearray(self.data[:self.pixel_start])
        for index, item in enumerate(self.items):
            entry = _HEADER.size + index * _ENTRY.size
            payload = item.payload
            if item.rid in changes:
                raw = changes[item.rid]
                _check(len(raw) == len(item.pixels), "替换贴图字节数与资源不一致")
                payload = zlib.compress(raw, 9)
            struct.pack_into("<I", out, entry + 0x24, len(payload))
            struct.pack_into("<I", out, entry + 0x34, len(out) - self.pixel_start)
            out.extend(payload)
            out.extend(bytes(-len(out) % 128))
        for offset in (0x0C, 0x20, 0x24):
            struct.pack_into("<I", out, offset, len(out))
        out.extend(self.data[self.xml_start:])
        return bytes(out)


def _parse(source: Source) -> _Bundle:
    data = _load(source)
    magic, version, pc, xml, count, tab, meta, body, end0, end1, flags, extra = _HEADER.unpack_from(data)
    _check((magic, version, pc, flags, extra) == (b"bnd2", 3, 1, 9, 0),
           "需要重制版 PC 的 bnd2 贴图包")
    _check(0 < count <= 256 and tab == _HEADER.size and tab + count * _ENTRY.size == meta,
           "贴图索引区长度无效")
    _check(meta < body < xml < len(data) and xml == end0 == end1 and not body % 128 and not xml % 128,
           "贴图数据区偏移或对齐无效")
    names = _resource_names(data[xml:], count)
    items = []
    total_bytes = 0
    meta_head, body_head = meta, body
    for index in range(count):
        a = _ENTRY.unpack_from(data, tab + index * _ENTRY.size)
        rid = a[0]
        _check(rid in names, "贴图 ID 与资源名称表不符")
        uri = names.pop(rid)
        match = _RESOURCE.fullmatch(uri)
        if not match:
            raise DecalError("资源不属于车辆贴图库")
        library, key, role, resource_id = match.groups()
        if role == "D":
            key = key.removesuffix("_T")
        _check(a[1:5] == (0, 0, 0, 0x30000060) and a[5] >> 28 == 4 and
               a[6:8] == a[10:12] == (0, 0) and a[14:] == (0, 0, 0, 1, 0, 0),
               "发现未支持的 RwRaster 索引记录")
        meta_end, pix_end = meta_head + a[8], body_head + a[9]
        _check(meta + a[12] == meta_head < meta_end <= body and body + a[13] == body_head < pix_end <= xml,
               "贴图数据重叠、缺失或越界")
        desc = _inflate(data[meta_head:meta_end], 96)
        code = struct.unpack_from("<I", desc, 0x2C)[0]
        width, height = struct.unpack_from("<HH", desc, 0x34)
        levels = desc[0x3D]
        _check(struct.unpack_from("<4I", desc) == (0, 0, 0, 7) and desc[0x31] == 0
               and struct.unpack_from("<HH", desc, 0x38) == (1, 1)
               and code in _RGBA_NAMES and 0 < width <= 4096 and 0 < height <= 4096
               and not width % 4 and not height % 4 and 0 < levels <= max(width, height).bit_length(),
               "贴图规格、平台或像素布局不受支持")
        raw_size = a[5] & 0x0FFFFFFF
        size = _data_size(width, height, code, levels)
        _check(_aligned(size, 128) == raw_size, "贴图像素长度与尺寸或 Mipmap 数量不符")
        total_bytes += raw_size
        _check(total_bytes <= _MAX_RAW_BYTES, "贴图包解压后超出支持范围")
        payload = data[body_head:pix_end]
        pixels = _inflate(payload, raw_size)
        item = _Raster(rid, uri, role, key, int(resource_id), bool(library), code,
                       width, height, levels, payload, pixels)
        _check(not any(pixels[size:]), "贴图后有未知内容")
        items.append(item)
        meta_head, body_head = _aligned(meta_end, 16), _aligned(pix_end, 128)
        _check(not any(data[meta_end:meta_head]) and not any(data[pix_end:body_head]),
               "贴图包包含未知的对齐内容")
    _check(_aligned(meta_head, 128) == body and not any(data[meta_head:body]) and body_head == xml,
           "贴图区存在未识别的额外内容")
    roles = sorted(r.role for r in items)
    _check(len({i.resource_id for i in items}) == count, "贴图的游戏资源编号重复")
    if all(i.decal for i in items) and roles == ["D", "I", "M"]:
        kind = "TEX"
        _check(len({i.key for i in items}) == 1 and len({i.size for i in items if i.role != "I"}) == 1,
               "贴图与控制图的名称或尺寸不匹配")
        parts = items[0].key.split("/")
        _check(len(parts) == 3 and all(part not in ("", ".", "..") for part in parts),
               "贴图资源路径结构不受支持")
        if not isinstance(source, bytes):
            match = re.fullmatch(r"TEX_(\d+)_(\d+)_DL\.BIN", Path(source).name, re.IGNORECASE)
            if match:
                ids = {item.role: item.resource_id for item in items}
                _check((ids["D"], ids["M"]) == tuple(map(int, match.groups())),
                       "贴图文件名与包内的颜色、控制图编号不一致")
    elif all(i.decal and i.role == "I" for i in items):
        kind = "CAT"
    elif all(not i.decal for i in items) and roles == ["D", "D", "M", "M"]:
        kind = "ICO"
        pairs = [{i.key: i.size for i in items if i.role == role} for role in ("D", "M")]
        _check(len(pairs[0]) == 2 and pairs[0] == pairs[1], "编辑器图标与控制图不匹配")
    else:
        raise DecalError("该文件缺少受支持的颜色、控制或图标组合")
    for item in items:
        if item.role == "I":
            _check(item.code == 77 and item.levels == 8 and item.size == (128, 128),
                   "图标不是受支持的 BC3 Mipmap 链")
        else:
            _check(item.code == 71 and item.levels == 1, "主贴图或控制图不是已验证的单层 BC1")
    return _Bundle(data, body, xml, kind, tuple(items))


def _info(bundle: _Bundle) -> dict:
    if bundle.kind != "TEX":
        first = bundle.items[0]
        return {
            "kind": bundle.kind,
            "name": "分类图标" if bundle.kind == "CAT" else "编辑器控件",
            "width": first.width,
            "height": first.height,
            "format": "BC3" if first.code == 77 else "BC1",
            "category": "辅助资源",
            "internal_ids": [r.internal_id for r in bundle.items],
            "resource_ids": [r.resource_id for r in bundle.items],
            "editable": False,
        }
    d = bundle.by_role("D")
    folder, subgroup, stem = d.key.split("/")
    category_id, category, category_en = CATEGORIES.get(folder, (None, folder, folder))
    name, name_en = label(folder, stem)
    return {
        "kind": "TEX", "name": name, "name_en": name_en, "stem": stem,
        "category": category, "category_en": category_en, "category_id": category_id,
        "folder": folder, "subgroup": subgroup, "width": d.width, "height": d.height,
        "format": "BC1", "levels": d.levels, "editable": True,
        "internal_ids": {r.role: r.internal_id for r in bundle.items},
        "resource_ids": {r.role: r.resource_id for r in bundle.items},
        "tint_suffix": "_T_D.png?" in d.uri,
    }


def inspect(source: Source) -> dict:
    """Read and integrity-check one TEX, CAT or ICO. Raises DecalError on bad data."""
    return _info(_parse(source))


def _compare(current: _Bundle, previous: _Bundle, *, allow_icon: bool = False) -> None:
    _check(current.kind == previous.kind == "TEX", "仅支持替换车辆贴图 TEX")
    _check(current.data[current.xml_start:] == previous.data[previous.xml_start:],
           "目标贴图与输入包的资源名称或 ID 不一致")
    _check(current.pixel_start == previous.pixel_start and len(current.items) == len(previous.items),
           "目标贴图的资源块结构发生变化")
    # The only mutable header fields point into the variable-length pixel section.
    headers = [bytearray(b.data[:b.pixel_start]) for b in (current, previous)]
    for header in headers:
        for offset in (12, 32, 36):
            struct.pack_into("<I", header, offset, 0)
        for n in range(len(current.items)):
            for offset in (0x24, 0x34):
                struct.pack_into("<I", header, _HEADER.size + _ENTRY.size * n + offset, 0)
    _check(headers[0] == headers[1], "替换包改动了原有贴图描述或索引")
    if not allow_icon:
        _check(current.by_role("I").payload == previous.by_role("I").payload,
               "定位图标发生了未授权的变化")


def validate(source: Source, original: Source | None = None, *, allow_icon: bool = False) -> dict:
    """Verify payloads and, if requested, the exact allowed differences from a TEX."""
    bundle = _parse(source)
    if original is not None:
        _compare(bundle, _parse(original), allow_icon=allow_icon)
    for item in bundle.items:
        item.decode()
    return _info(bundle)


def preview(source: Source, size: int | None = None) -> Image.Image:
    """Return a transparent preview of the *current* decal, never the old menu icon."""
    bundle = _parse(source)
    if bundle.kind == "TEX":
        result = bundle.by_role("D").decode()
        mask = bundle.by_role("M").decode()
        result.putalpha(mask.getchannel("G"))
    elif bundle.kind == "CAT":
        result = Image.new("RGBA", (128 * min(6, len(bundle.items)), 128 * ((len(bundle.items) + 5) // 6)))
        for n, entry in enumerate(bundle.items):
            result.paste(entry.decode(), (n % 6 * 128, n // 6 * 128))
    else:
        colors = [r for r in bundle.items if r.role == "D"]
        masks = {r.key: r for r in bundle.items if r.role == "M"}
        result = Image.new("RGBA", (sum(c.width for c in colors), max(c.height for c in colors)))
        x = 0
        for color in colors:
            icon = color.decode()
            icon.putalpha(masks[color.key].decode().getchannel("G"))
            result.paste(icon, (x, 0))
            x += color.width
    if size is not None:
        _check(isinstance(size, int) and size > 0, "预览尺寸必须为正整数")
        result.thumbnail((size, size), Image.Resampling.LANCZOS)
    return result


def raster(source: Source, role: str) -> Image.Image:
    """Inspect one uncomposited TEX raster: D colour, M control or I menu icon."""
    return _parse(source).by_role(role).decode()


# Approximate inverse of the measured 370Z left-door response to a white
# wrap in the garage. Screen brightness is not a general-purpose alpha
# measurement. Keep this perceptual adjustment opt-in and non-destructive.
_ALPHA_KNOTS = (
    (0, 0), (2, 85), (5, 101), (10, 117), (21, 138), (39, 154),
    (63, 170), (92, 186), (135, 207), (174, 223), (217, 239), (255, 255),
)
_ALPHA_LUT = [
    round(lo + (hi-lo) * (i-left) / (right-left))
    for (left, lo), (right, hi) in zip(_ALPHA_KNOTS, _ALPHA_KNOTS[1:])
    for i in range(left, right)
] + [255]


def compensate_alpha(image: Image.Image) -> Image.Image:
    """Lift partial coverage after scaling an edited decal. Apply once before replace().

    Only tested on a dark 370Z Roadster door. The result retains all RGB values,
    all fully transparent pixels and every opaque pixel. The source stays intact.
    """
    result = image.convert("RGBA")
    result.putalpha(result.getchannel("A").point(_ALPHA_LUT))
    return result


def _fit(image: Image.Image, target: tuple[int, int]) -> Image.Image:
    _check(image.width > 0 and image.height > 0, "导入图片为空")
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    if image.size != target:
        scale = min(target[0] / image.width, target[1] / image.height)
        dims = tuple(max(1, round(n * scale)) for n in image.size)
        fitted = images.resize_rgba(image, dims)
        image = Image.new("RGBA", target)
        image.paste(fitted, ((target[0] - fitted.width) // 2, (target[1] - fitted.height) // 2))
    _check(image.getbbox() is not None, "贴图画布完全透明，请检查裁剪和位置")
    return image


def _color(image: Image.Image) -> Image.Image:
    """Extend edge colour into transparent texels to avoid a dark filtering fringe."""
    alpha = image.getchannel("A")
    color = image.convert("RGB")
    if not alpha.getextrema()[0]:
        blurred = image.convert("RGBa").filter(ImageFilter.BoxBlur(3)).convert("RGBA")
        color.paste(blurred.convert("RGB"), mask=alpha.point([255] + [0] * 255))
    return color


def _icon_pixels(image: Image.Image, icon: _Raster) -> bytes:
    canvas = _fit(image, icon.size)
    pixels = bytearray()
    for n in range(icon.levels):
        level = images.resize_rgba(canvas, (max(1, icon.width >> n), max(1, icon.height >> n)))
        # Prevent fully transparent block neighbours from bleeding black into
        # the icon when the game samples between mip levels.
        if level.getchannel("A").getextrema()[0] == 0:
            rgb = _color(level)
            rgb.putalpha(level.getchannel("A"))
            level = rgb
        pixels.extend(bcn.encode_bc3(level))
    _check(len(pixels) == icon.data_size, "BC3 图标编码长度异常")
    pixels.extend(icon.pixels[len(pixels):])
    return bytes(pixels)


def replace(source: Source, image: Image.Image, *, update_icon: bool = False) -> bytes:
    """Create a verified TEX copy. The user's original and all CATs stay untouched.

    Pass an edited RGBA canvas at native dimensions. Other sizes are contained
    and centered without stretching. update_icon only affects the internal I.
    """
    bundle = _parse(source)
    _check(bundle.kind == "TEX", "仅可替换 TEX 贴图，不允许覆盖分类或控件")
    color, mask = bundle.by_role("D"), bundle.by_role("M")
    canvas = _fit(image, color.size)
    coverage = canvas.getchannel("A")
    changes = {
        color.rid: bcn.encode_bc1(_color(canvas), coverage=coverage),
        mask.rid: bcn.encode_control(coverage),
    }
    if update_icon:
        icon = bundle.by_role("I")
        changes[icon.rid] = _icon_pixels(canvas, icon)
    result = bundle.repack(changes)
    checked = _parse(result)
    _compare(checked, bundle, allow_icon=update_icon)
    for item in checked.items:
        if item.rid in changes:
            _check(item.pixels == changes[item.rid], "重新解包后的贴图与编码结果不同")
    # The new interpolated control palette can retain 1/255. Keep the previous
    # safety guard for a design that is effectively invisible even at its peak.
    _check(checked.by_role("M").decode().getchannel("G").getextrema()[1] > 1,
           "压缩后图案几乎不可见，请增大图案尺寸或提高不透明度")
    return result
