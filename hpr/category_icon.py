"""Selective HPR menu icon updates and exact raster export. No filesystem writes.

CATs share multiple icons. Call sync once per physical CAT, passing all updated
TEX bundles for that file. Revalidate the current CAT hash before committing
the group. A changed icon in a different slot is never a permitted side effect.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import struct

from PIL import Image

from . import decals as d


def _category(value: d.Source) -> d._Bundle:
    b = d._parse(value)
    d._check(b.kind == "CAT" and len(b.items) <= 30, "需要受支持的分类图标包")
    folders = {item.key.split("/", 1)[0] for item in b.items}
    d._check(len(folders) == 1 and next(iter(folders)) in d.CATEGORIES, "分类图标目录不匹配")
    for item in b.items:
        parts = item.key.split("/")
        d._check(len(parts) == 3 and all(p not in ("", ".", "..") for p in parts),
                 "分类图标资源路径异常")
    if not isinstance(value, bytes):
        name = Path(value).name
        if name.upper().startswith("CAT_"):
            match = re.fullmatch(r"CAT_([0-9]{1,2})_([0-9]{1,2})_UI\.BIN", name, re.IGNORECASE | re.ASCII)
            d._check(bool(match) and int(match[1]) == d.CATEGORIES[next(iter(folders))][0],
                     "分类图标包文件名与内部分类不符")
    return b


def _identifier(value: int) -> int:
    d._check(type(value) is int and 0 < value <= 0xffffffff, "请指定有效的图标资源编号")
    return value


def _slot(bundle: d._Bundle, role: str, icon_id: int | None) -> d._Raster:
    d._check(role in ("I", "D", "M"), "只支持 I、D 和 M 通道")
    if bundle.kind == "TEX":
        d._check(icon_id is None, "单份图案包请直接指定通道")
        return bundle.by_role(role)
    d._check(bundle.kind == "CAT" and role == "I", "分类包只支持 I 图标，控件包不可操作")
    icon_id = _identifier(icon_id)
    matches = [r for r in bundle.items if r.resource_id == icon_id]
    d._check(len(matches) == 1, "目标图标不属于当前分类包")
    return matches[0]


def extract(source: d.Source, role: str = "I", *, icon_id: int | None = None) -> Image.Image:
    """Decode one top mip. Require the numeric I resource ID for a CAT."""
    return _slot(d._parse(source), role, icon_id).decode()


def _dds(item: d._Raster) -> bytes:
    # Microsoft legacy DDS_HEADER with DDPF_FOURCC. Only the first mip's
    # linear size belongs in the header. The trailing HPR alignment is omitted.
    flags = 0x81007
    caps = 0x1000
    if item.levels > 1:
        flags |= 0x20000
        caps |= 0x400008
    linear = d._level_size(item.width, item.height, item.code)
    fourcc = d._RGBA_NAMES[item.code][1].encode("ascii")
    header = struct.pack("<4s7I44x2I4s20xI16x", b"DDS ", 124, flags, item.height, item.width,
                         linear, 0, item.levels, 32, 4, fourcc, caps)
    return header + item.pixels[:item.data_size]


def export(source: d.Source, role: str = "I", *, icon_id: int | None = None, fmt: str = "PNG") -> bytes:
    """Return PNG (top mip) or DDS (original BC blocks for all mips)."""
    d._check(isinstance(fmt, str) and fmt.upper() in ("PNG", "DDS"), "仅支持导出 PNG 或 DDS")
    item = _slot(d._parse(source), role, icon_id)
    if fmt.upper() == "DDS":
        return _dds(item)
    with BytesIO() as stream:
        item.decode().save(stream, format="PNG")
        return stream.getvalue()


def _delta(current: d._Bundle, original: d._Bundle) -> tuple[int, ...]:
    d._check(current.pixel_start == original.pixel_start and len(current.items) == len(original.items)
             and current.data[current.xml_start:] == original.data[original.xml_start:],
             "分类图标索引、名称或编号发生了变化")
    # Pixel offsets and compressed byte counts are the only variable fields.
    # Full comparison includes all compressed raster descriptors and padding.
    headers = [bytearray(b.data[:b.pixel_start]) for b in (current, original)]
    for header in headers:
        for offset in (0x0c, 0x20, 0x24):
            struct.pack_into("<I", header, offset, 0)
        for i in range(len(current.items)):
            for offset in (0x24, 0x34):
                struct.pack_into("<I", header, d._HEADER.size + i*d._ENTRY.size + offset, 0)
    d._check(headers[0] == headers[1], "分类图标描述或条目顺序发生了变化")
    return tuple(a.resource_id for a, b in zip(current.items, original.items, strict=True)
                 if a.payload != b.payload)


def diff(candidate: d.Source, original: d.Source) -> tuple[int, ...]:
    """Compare two CATs, including zlib changes. Refuse altered structure."""
    return _delta(_category(candidate), _category(original))


def _check_pixels(icon: d._Raster) -> None:
    offset = 0
    for level in range(icon.levels):
        size = max(1, icon.width >> level), max(1, icon.height >> level)
        end = offset + d._level_size(*size, icon.code)
        img = Image.frombytes("RGBA", size, icon.pixels[offset:end], "bcn", d._RGBA_NAMES[icon.code])
        if level == 0:
            d._check(img.getchannel("A").getbbox() is not None, "压缩后的图标完全透明，请增大可见区域")
        offset = end
    d._check(offset == icon.data_size, "图标层级字节数错误")


def _allowed(current: d._Bundle, icon_ids: Iterable[int]) -> set[int]:
    try:
        allowed = tuple(_identifier(i) for i in icon_ids)
    except TypeError as exc:
        raise d.DecalError("请指定允许变更的图标编号列表") from exc
    d._check(len(allowed) == len(set(allowed)), "允许变更的图标编号重复")
    d._check(set(allowed) <= {r.resource_id for r in current.items}, "授权的图标不属于当前分类包")
    return set(allowed)


def slot_hashes(source: d.Source, icon_ids: Iterable[int]) -> dict[int, str]:
    """SHA-256 of each selected slot's DDS, including every mip. Read one CAT once."""
    category = _category(source)
    wanted = _allowed(category, icon_ids)
    return {r.resource_id: sha256(_dds(r)).hexdigest()
            for r in category.items if r.resource_id in wanted}


def validate(candidate: d.Source, original: d.Source, *, icon_ids: Iterable[int] = ()) -> dict:
    """Verify a CAT against its exact pre-edit template and optional allowed I IDs."""
    current = _category(candidate)
    changed = _delta(current, _category(original))
    allowed = _allowed(current, icon_ids)
    d._check(set(changed) <= allowed, "分类包中存在未授权的图标变化")
    for item in current.items:
        if item.resource_id in changed:
            _check_pixels(item)
    return d._info(current)


def copy_icons(current_cat: d.Source, from_cat: d.Source, icon_ids: Iterable[int]) -> bytes:
    """Restore only selected icon slots from an identical-layout CAT.

    Copy even the original zlib encoding so reverting the last change can
    reproduce the entire pre-edit file. Never copy other slots from history.
    """
    current = _category(current_cat)
    donor = _category(from_cat)
    differences = set(_delta(donor, current))
    allowed = _allowed(current, icon_ids)
    d._check(bool(allowed), "请选择要恢复的图标")
    if not differences.intersection(allowed):
        return current.data
    items = tuple(old if now.resource_id in allowed else now
                  for now, old in zip(current.items, donor.items, strict=True))
    merged = replace(current, items=items).repack({})
    check = _category(merged)
    d._check(set(_delta(check, current)) == differences.intersection(allowed)
             and check.items == items, "恢复图标后读回与所选内容不一致")
    for item in check.items:
        if item.resource_id in allowed:
            _check_pixels(item)
    return merged


def sync(category: d.Source, textures: Iterable[d.Source]) -> bytes:
    """Copy matching TEX I BC3 blocks into a single shared CAT without recompression of BC3.

    Leave all unrequested zlib streams byte-identical. Preserve identical target
    icon streams too. A generator is accepted, but duplicate targets are errors.
    """
    before = _category(category)
    d._check(not isinstance(textures, (bytes, str, Path)), "请传入同页图案包列表")
    copies = {}
    try:
        iterator = iter(textures)
    except TypeError as exc:
        raise d.DecalError("请传入同页图案包列表") from exc
    for source in iterator:
        tex = d._parse(source)
        d._check(tex.kind == "TEX", "只可从图案 TEX 同步分类图标")
        source_icon = tex.by_role("I")
        item = _slot(before, "I", source_icon.resource_id)
        d._check(item.rid == source_icon.rid and item.uri == source_icon.uri,
                 "图标内部编号或资源名不一致")
        d._check(item.rid not in copies, "同一图标有多个更新来源")
        copies[item.rid] = source_icon.pixels
    d._check(bool(copies), "请选择要同步的图案")
    changes = {item.rid: copies[item.rid] for item in before.items
               if item.rid in copies and copies[item.rid] != item.pixels}
    if not changes:
        return before.data
    result = before.repack(changes)
    after = _category(result)
    ids = {item.resource_id for item in before.items if item.rid in changes}
    d._check(set(_delta(after, before)) == ids, "分类打包改变了其他图标")
    for item in after.items:
        if item.rid in changes:
            _check_pixels(item)
            d._check(item.pixels == changes[item.rid], "分类图标打包读回不一致")
    return result


def replace_tex_icon(texture: d.Source, image: Image.Image) -> bytes:
    """Generate only a TEX icon, preserving D and M compressed streams exactly."""
    before = d._parse(texture)
    d._check(before.kind == "TEX" and isinstance(image, Image.Image), "请提供单份图案包和图标图片")
    item = before.by_role("I")
    raw = d._icon_pixels(image, item)
    if raw == item.pixels:
        return before.data
    result = before.repack({item.rid: raw})
    after = d._parse(result)
    d._compare(after, before, allow_icon=True)
    d._check(all(after.by_role(k).payload == before.by_role(k).payload for k in ("D", "M"))
             and after.by_role("I").pixels == raw, "更新图标后读回不一致")
    _check_pixels(after.by_role("I"))
    return result
