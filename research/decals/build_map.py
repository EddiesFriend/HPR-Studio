"""Build the evidence-backed catalog by joining TEX and CAT icon resource IDs.

Run from a source checkout: python research/decals/build_map.py <game> [--sheets].
No game file is written or distributed. Images stay in the local evidence folder.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from hpr import decals  # noqa: E402


def dump(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    Path(stream.name).replace(path)


def load_captions() -> dict[tuple[str, str], tuple[str, str]]:
    """Descriptions from visual review. Match exact artwork IDs, never row positions."""
    result = {}
    with Path(__file__).with_name("captions.tsv").open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            key = (row["key"], row["internal_id"])
            check(key not in result and row["caption"].strip() and row["caption_en"].strip(), key)
            result[key] = row["caption"], row["caption_en"]
    return result


def find_duplicates(catalog, inventory) -> list[list[str]]:
    """Distinct game slots can contain exactly the same three raster streams."""
    signatures = collections.defaultdict(list)
    for filename, row in catalog.items():
        pixels = inventory[filename]["pixels"]
        row.pop("same_artwork", None)
        key = tuple(pixels[row["internal_ids"][role]] for role in "DMI")
        signatures[(row["width"], row["height"], *key)].append(filename)
    duplicates = [sorted(group) for group in signatures.values() if len(group) > 1]
    for group in duplicates:
        for name in group:
            catalog[name]["same_artwork"] = [k for k in group if name != k]
    return sorted(duplicates)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check(condition: bool, message: object):
    if not condition:
        raise RuntimeError(message)


def join_reviewed_evidence(catalog, inventory, reports):
    """Reject changed samples before publishing. Keep confirmed positions on rebuild."""
    anchor = reports / "inventory.json"
    positions = Path(__file__).with_name("positions.tsv")
    if anchor.is_file():
        baseline = json.loads(anchor.read_text(encoding="utf-8"))
        check(inventory.keys() == baseline.keys(), "贴图库文件清单与接管时不一致")
        for file, row in inventory.items():
            check(row["sha256"] == baseline[file]["sha256"], f"贴图库样本已变化，停止重建索引 {file}")
    if positions.is_file():
        from research.decals.layout import attach as attach_tabs
        from research.decals.positions import attach
        check(anchor.is_file(), "缺少首次实测贴图库清单")
        attach_tabs(catalog, json.loads((reports / "layout.json").read_text(encoding="utf-8")))
        status = attach(catalog)
        check(not status.get("unmapped"), "游戏网格证据缺少贴图位置")


def contact(path: Path, group: list[tuple[dict, Image.Image]]) -> None:
    cols = 6
    width, height, gutter, tile = 224, 176, 2, 114
    group.sort(key=lambda item: item[0]["resource_ids"]["D"])
    canvas = Image.new("RGB", (width * cols + gutter, 54 + height * ((len(group) + cols - 1) // cols)), "#16191e")
    pen = ImageDraw.Draw(canvas)
    fn = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 14)
    id_font = ImageFont.truetype(r"C:\Windows\Fonts\consola.ttf", 14)
    title_font = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 21)
    pen.text((15, 9), f"{group[0][0]['category']}    /    {path.stem}    ·    按贴图编号排列，非游戏顺序",
             font=title_font, fill="#eceff4")
    for index, (info, icon) in enumerate(group):
        x = (index % cols) * width + gutter
        y = (index // cols) * height + 54
        pen.rectangle((x, y, x + width - gutter - 1, y + height - gutter - 1), fill="#30353b")
        # Neutral matte chosen for the many dark and pure-white single-colour shapes.
        pen.rectangle((x, y, x + width - gutter - 1, y + tile + 5), fill="#535960")
        icon.thumbnail((tile, tile), Image.Resampling.LANCZOS)
        canvas.paste(icon, (x + (width - icon.width) // 2, y + (tile - icon.height) // 2 + 3), icon)
        name = info["name"]
        if pen.textlength(name, font=fn) > width - 22:
            while pen.textlength(name + "…", font=fn) > width - 22:
                name = name[:-1]
            name += "…"
        pen.text((x + 10, y + tile + 11), name, font=fn, fill="#fcfdff")
        pen.text((x + 10, y + tile + 33), str(info["resource_ids"]["D"]), font=id_font, fill="#ffbb76")
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path)


def main(root: Path, sheets: bool):
    start = time.perf_counter()
    reports = ROOT / "evidence" / "decals"
    library = root / "DECALLIBRARY"
    catalog, inventory, icons, counts = {}, {}, {}, collections.Counter()
    sheets_by_cat = collections.defaultdict(list)
    channels, dims, roles, groups = (collections.Counter() for _ in range(4))
    errors_alpha = []
    observed_icons = set()
    captions = load_captions()
    paths = sorted(library.glob("*.BIN"))
    check(paths, "未找到 DECALLIBRARY")
    for path in paths:
        bundle = decals._parse(path)
        info = decals._info(bundle)
        counts[info["kind"]] += 1
        check(info["kind"] == path.name[:3] and bundle.repack({}) == bundle.data, path.name)
        inventory[path.name] = {
            "sha256": digest(bundle.data), "bytes": len(bundle.data),
            "kind": info["kind"], "order": "".join(x.role for x in bundle.items),
            "pixels": {r.internal_id: digest(r.pixels) for r in bundle.items},
        }
        if info["kind"] == "CAT":
            _, group, page, _ = path.stem.split("_")
            for n, item in enumerate(bundle.items, 1):
                check(item.rid not in icons, path.name)
                item.decode()
                icons[item.rid] = (path.name, int(group), int(page) + 1, n, item.uri, digest(item.pixels))
        elif info["kind"] == "ICO":
            for item in bundle.items:
                item.decode()
        elif info["kind"] == "TEX":
            color = bundle.by_role("D")
            mask = bundle.by_role("M")
            icon = bundle.by_role("I")
            check(path.name == f"TEX_{color.resource_id}_{mask.resource_id}_DL.BIN", path.name)
            check(icon.rid not in observed_icons and icon.rid in icons, path.name)
            observed_icons.add(icon.rid)
            cat, group, page, archive_slot, uri, expected = icons[icon.rid]
            check(group == info["category_id"] and uri == icon.uri, path.name)
            icon_matches = expected == digest(icon.pixels)
            color_image, mask_image, icon_image = color.decode(), mask.decode(), icon.decode()
            coverage = mask_image.getchannel("G")
            fitted = decals._fit(coverage.convert("RGB").convert("RGBA"), icon.size)
            delta = ImageChops.difference(fitted.getchannel("G"), icon_image.getchannel("A"))
            mean_delta = sum(index * n for index, n in enumerate(delta.histogram())) / (icon.width * icon.height)
            errors_alpha.append(mean_delta)
            ext = mask_image.getextrema()
            neutral = ext[0] == (0, 0) and ext[2] == (255, 255)
            channels[f"{'neutral' if neutral else 'special'}_RB"] += 1
            channels["opaque_D" if color_image.getchannel("A").getextrema() == (255, 255) else "variable_D"] += 1
            channels["same_icon" if icon_matches else "different_icon"] += 1
            dims[f"{color.width}x{color.height}"] += 1
            roles[inventory[path.name]["order"]] += 1
            groups[info["category"]] += 1
            caption = captions.get((color.key, color.internal_id))
            if caption:
                info["name"], info["name_en"] = caption
            info["name_source"] = "icon_caption" if caption else "resource_name"
            info.update(cat_file=cat, page=page, archive_slot=archive_slot, slot=None,
                        icon_matches_cat=icon_matches, special_mask=not neutral)
            inventory[path.name].update(control_extrema=ext, icon_alpha_mean_error=round(mean_delta, 4))
            catalog[path.name] = info
            if sheets:
                sheets_by_cat[cat].append((info, icon_image))
    check(observed_icons == set(icons), "发现未与 TEX 关联的 CAT 图标")
    catalog = dict(sorted(catalog.items(), key=lambda row: (
        row[1]["category_id"], row[1]["page"], row[1]["resource_ids"]["D"]
    )))
    duplicate_groups = find_duplicates(catalog, inventory)
    join_reviewed_evidence(catalog, inventory, reports)
    dump(ROOT / "RESOURCE_MAP" / "decals.json", catalog)
    dump(reports / "inventory.json", inventory)
    summary = {
        "seconds": round(time.perf_counter() - start, 3),
        "parsed": counts, "byte_identical_roundtrips": len(inventory),
        "decoded_rasters": sum(len(row["pixels"]) for row in inventory.values()),
        "categories": groups, "D_M_sizes": dims, "role_orders": roles, "channels": channels,
        "name_source": collections.Counter(item["name_source"] for item in catalog.values()),
        "identical_DMI_groups": duplicate_groups,
        "icon_alpha_mean_error_below_3": sum(e < 3 for e in errors_alpha),
        "icon_alpha_mean_error_below_10": sum(e < 10 for e in errors_alpha),
        "icon_alpha_mean_error_max": round(max(errors_alpha), 4),
        "method": "CAT icon joins on internal ID, URI and pixel digest. archive_slot is the one-based archive index only. Reviewed menu positions are attached independently from positions.tsv.",
    }
    dump(reports / "index-summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    for cat, group in sheets_by_cat.items():
        contact(reports / "sheets" / f"{Path(cat).stem}.png", group)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("game", type=Path)
    parser.add_argument("--sheets", action="store_true")
    args = parser.parse_args()
    main(args.game, args.sheets)
