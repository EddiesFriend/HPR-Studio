"""Build one reversible R/B control experiment in tmp/decals, never in the game.

Use only as a separate in-game test with a verified snapshot and transaction.
The production encoder always uses the common neutral R=0, B=255 profile.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from hpr import decals  # noqa: E402

ASSET = "TEX_1286748_1286749_DL.BIN"
FONT = r"C:\Windows\Fonts\seguibl.ttf"


def chart():
    # All boundaries are aligned to BC1 4x4 blocks, preserving constant G inside.
    image = Image.new("RGBA", (1024, 1024))
    control = Image.new("RGB", (1024, 1024), (0, 0, 255))
    pen, brush = ImageDraw.Draw(image), ImageDraw.Draw(control)
    pen.polygon([(48, 32), (852, 32), (976, 96), (852, 160), (48, 160)], fill="#ff8100")
    pen.text((450, 88), "HPR  /  RB", fill="#17222b", anchor="mm", font=ImageFont.truetype(FONT, 100))
    control.paste((0, 255, 255), mask=image.getchannel("A"))
    samples = []
    for i, red in enumerate((0, 128, 255)):
        for j, blue in enumerate((0, 99, 255)):
            x, y = 48 + 316 * j, 192 + 268 * i
            brush.rectangle((x, y, x + 295, y + 247), fill=(red, 255, blue))
            for y0, y1, color in ((0, 88, "#808080"), (88, 180, "#f8f8f8"),
                                  (180, 216, "#ec4d10"), (216, 248, "#087c9a")):
                pen.rectangle((x, y + y0, x + 295, y + y1-1), fill=color)
            samples.append({"row": i+1, "column": j+1, "center": (x+148, y+128), "rgb": (red, 255, blue)})
    return image, control, samples


def make(game: Path) -> None:
    source = game / "DECALLIBRARY" / ASSET
    before = source.read_bytes()
    digest = hashlib.sha256(before).hexdigest()
    evidence = ROOT / "evidence" / "decals"
    inventory = json.loads((evidence / "inventory.json").read_text(encoding="utf-8"))
    if digest != inventory[ASSET]["sha256"]:
        raise ValueError("目标文件已变化，请先核对待测样本")
    example, mask, samples = chart()
    base = decals.replace(before, example)
    bundle = decals._parse(base)
    out = bundle.repack({bundle.by_role("M").rid: mask.tobytes("bcn", 1)})
    decals.validate(out, before)
    view = decals.preview(out)
    if view.tobytes() != decals.preview(base).tobytes():
        raise ValueError("对照样本 D 或 M.G 存在差异")
    actual = decals.raster(out, "M").convert("RGB")
    for p in samples:
        sampled = actual.getpixel(p["center"])
        p["observed_rgb"] = sampled
        if max(abs(a-b) for a, b in zip(sampled, p["rgb"])) > 5:
            raise ValueError("中间色块无法完整编码")
    if view.getchannel("A").tobytes() != example.getchannel("A").tobytes():
        raise ValueError("检测图轮廓变化")
    path = ROOT / "tmp" / "decals" / "05-rb.BIN"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out)
    path.with_name("05-rb-neutral.BIN").write_bytes(base)
    if source.read_bytes() != before:
        raise ValueError("测试准备阶段源文件发生变化")
    view.save(evidence / "channel-probe.png")
    actual.save(evidence / "channel-probe-control.png")
    report = {
        "asset": ASSET, "before": digest,
        "after": hashlib.sha256(out).hexdigest(), "neutral": hashlib.sha256(base).hexdigest(),
        "scope": "Prepared copy with 3x3 M.RB control patches. Not an in-game observation.",
        "conditions": "Identical four colour stripes. G=255. Top row R=0. Right column B=255.",
        "samples": samples,
    }
    (evidence / "channel-probe.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8",
    )
    print(path, report["after"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("game", type=Path)
    make(parser.parse_args().game)
