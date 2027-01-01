"""Inspect static WRAPEDITOR layout assets. No game scripts are executed.

This tool reads the installed bnd2 and checks its layout before extracting
category selectors, their physical positions and the decal thumbnail bindings.
It cannot determine the order supplied by CarSelect at runtime.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "evidence" / "decals"
sys.path.insert(0, str(ROOT))
from hpr import decals  # noqa: E402
from research.mapping.containers import records, require, u32  # noqa: E402

# Names refer to the visible glyphs on the separately decoded selector icons.
GLYPHS = {
    1275270: "盾牌", 1275271: "三角形", 1275272: "五角星", 1275273: "棋盘格",
    1275274: "ABC", 1275275: "圆形 A", 1275276: "T", 1275277: "飘旗",
}


def layout(root: Path, *, images=False):
    path = root / "UI" / "SCREENS" / "WRAPEDITOR.BNDL"
    data = path.read_bytes()
    header = struct.unpack_from("<4s11I", data)
    require(header[0:3] == (b"bnd2", 3, 1) and header[10] & 1, "Unknown layout archive")
    rows = list(records(data))
    data_by_id = {r.id: r.data for r in rows if r.kind == 0x13}
    tabs, grid = data_by_id[1275304], data_by_id[1275269]
    selected = {}
    icons = []
    for match in re.finditer(rb"cat_\d+_(Selected|Icon) *\0", tabs):
        p = match.start()
        x, y = struct.unpack_from("<ii", tabs, p-108)
        width = u32(tabs, p-4)
        rid = u32(tabs, p-576)
        if match[1] == b"Icon":
            require(rid in GLYPHS and width == 20, "Unexpected category icon record")
            icons.append((x, y, rid, p))
        else:
            condition = re.search(rb"CategoryIndex\(EQUALS,(\d+)\)", tabs[p:p+128])
            require(condition and width == 72, "Unknown category selector binding")
            index = int(condition[1])
            require(index not in selected, "Duplicate tab")
            selected[index] = (x, y, p)
    require(len(icons) == len(selected) and sorted(selected) == list(range(len(icons))), "Missing tab")
    categories = {number: name for number, name, _ in decals.CATEGORIES.values()}
    tabs_by_index = []
    for index, (x, y, rid, offset) in enumerate(sorted(icons)):
        sx, sy, so = selected[index]
        # The first pair's internal editor object names have been swapped.
        # Screen coordinates and the selection conditions are consistent.
        require(28 <= x-sx <= 42 and 10 <= y-sy <= 15, "Selector is not over the icon")
        glyph = GLYPHS[rid]
        tabs_by_index.append({
            "index": index, "category": categories.get(index), "glyph": glyph,
            "resource_id": rid, "x": x, "y": y, "selector_x": sx, "selector_y": sy,
            "icon_record": offset, "selector_record": so,
        })
    bindings = []
    marks = {int(g) for g in re.findall(rb"gridMenu.SelectedItem\(EQUALS,(\d+)\)", grid)}
    for match in re.finditer(rb"CarSelect.GetDecalThumbnail\[(\d+)\]", grid):
        index = int(match[1])
        name = re.search(rb"[iI]con_\d+", grid[match.end():match.end() + 768])
        require(name, "Missing thumbnail record")
        offset = match.end() + name.start()
        x, y = struct.unpack_from("<ii", grid, offset - 108)
        width = u32(grid, offset - 4)
        require(width == 96, "Unknown thumbnail size")
        bindings.append({
            "binding": index, "selectable": index in marks, "x": x, "y": y,
            "size": width, "record": offset,
        })
    bindings.sort(key=lambda b: b["binding"])
    require(marks == set(range(4, 28)) and [b["binding"] for b in bindings] == list(range(1, 28)),
            "Unknown thumbnail binding range")
    report = {
        "archive": "UI/SCREENS/WRAPEDITOR.BNDL", "sha256": hashlib.sha256(data).hexdigest(),
        "grid_layout_id": 1275269, "categories_layout_id": 1275304,
        "category_tabs": tabs_by_index, "thumbnail_slots": bindings,
        "scope": "Static 1280x720 layout. Slot bindings are local viewport positions only.",
    }
    if images:
        layout_images(data, rows, tabs_by_index)
    return report


def layout_images(data, rows, tabs):
    xml = data[u32(data, 12):].rstrip(b"\0")
    require(b"<!" not in xml and len(xml) < 1024 * 1024, "Unknown XML schema")
    names = {
        int(node.get("id"), 16): node.get("name")
        for node in ElementTree.fromstring(xml) if node.get("type") == "RwRaster"
    }
    images = {}
    for i, row in enumerate(rows):
        name = names.get(row.id, "")
        if not re.fullmatch(r"\d+_DXT[15]_0", name):
            continue
        resource_id = int(name.split("_")[0])
        if resource_id not in GLYPHS and not (1286787 <= resource_id <= 1286794):
            continue
        entry = struct.unpack_from("<20I", data, u32(data, 20) + i*0x50)
        start = u32(data, 28) + entry[13]
        w, h = struct.unpack_from("<HH", row.data, 0x34)
        code = u32(row.data, 0x2C)
        require(code in (71, 77) and w == h and w in (128, 512), "Unknown raster")
        raw = decals._inflate(data[start:start+entry[9]], w*h // (2 if code == 71 else 1))
        im = Image.frombytes("RGBA", (w, h), raw, "bcn", (1, "DXT1") if code == 71 else (3, "DXT5"))
        images[resource_id] = (im, row.id)
    target = Image.new("RGB", (1440, 438), "#191d22")
    draw = ImageDraw.Draw(target)
    heading = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 19)
    body = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 15)
    num = ImageFont.truetype(r"C:\Windows\Fonts\consola.ttf", 15)
    draw.text((14, 10), "WRAPEDITOR  /  贴图选择标签，按画面从左至右排列", font=heading, fill="#f3f5f9")
    for i, tab in enumerate(tabs):
        im = images[tab["resource_id"]][0]
        rect = im.getbbox()
        thumb = im.crop(rect)
        thumb.thumbnail((52, 52), Image.Resampling.LANCZOS)
        x = i * 120
        draw.rectangle((x+2, 47, x+119, 197), fill="#3e454e")
        target.paste(thumb, (x+60 - thumb.width//2, 88 - thumb.height//2), thumb)
        draw.text((x+60, 129), f"{i+1}  {tab['category']}", fill="white", anchor="mm", font=body)
        draw.text((x+60, 166), str(tab["resource_id"]), fill="#ffbf76", anchor="mm", font=num)
    draw.text((14, 212), "同编号的独立界面数字图，512 × 512，BC1    /    下方为界面图的编号和内部 ID",
              font=heading, fill="#f3f5f9")
    for i, number in enumerate((1286787,1286788,1286790,1286789,1286792,1286791,1286793,1286794)):
        im, rid = images[number]
        thumb = im.resize((104, 104), Image.Resampling.LANCZOS)
        x = i*180
        draw.rectangle((x+2, 250, x+179, 435), fill="#3e454e")
        target.paste(thumb, (x+38, 258), thumb)
        draw.text((x+90, 384), str(number), fill="#ffbf76", anchor="mm", font=num)
        draw.text((x+90, 409), f"{rid:08x}", fill="#ced6e1", anchor="mm", font=num)
    target.save(EVIDENCE / "layout-icons.png")


def attach(catalog: dict, report: dict) -> None:
    for row in catalog.values():
        tab = report["category_tabs"][row["category_id"]]
        require(tab["category"] == row["category"], "Different category labels")
        row["tab_hint"] = f"第 {tab['index']+1} 个标签 · {tab['glyph']}"
        row["tab_icon_id"] = tab["resource_id"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("game", type=Path)
    parser.add_argument("--attach", action="store_true")
    args = parser.parse_args()
    result = layout(args.game, images=True)
    (EVIDENCE / "layout.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    if args.attach:
        from build_map import dump
        mapping = ROOT / "RESOURCE_MAP" / "decals.json"
        catalog = json.loads(mapping.read_text(encoding="utf-8"))
        attach(catalog, result)
        dump(mapping, catalog)
    print(len(result["category_tabs"]), "categories,", len(result["thumbnail_slots"]), "thumbnail bindings")
