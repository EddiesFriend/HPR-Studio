"""Prepare a three-row before/after/solid-alpha control image for one game test."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from hpr import decals  # noqa: E402

FONT = r"C:\Windows\Fonts\seguibl.ttf"
LABELS = ("raw", "lifted", "solid")


def chart():
    # Keep chips aligned to BC1 block boundaries.
    image = Image.new("RGBA", (1024, 1024))
    pen = ImageDraw.Draw(image)
    pen.polygon([(48, 64), (856, 64), (976, 164), (856, 264), (48, 264)], fill="#ff8100")
    pen.text((465, 156), "HPR  A", fill="#151e28", font=ImageFont.truetype(FONT, 172), anchor="mm")
    samples = []
    for i, label in enumerate(LABELS):
        y = 308 + 208*i
        pen.rectangle((48, y, 207, y+167), fill="#151e28")
        pen.text((128, y+77), ("1", "2", "3")[i], fill="white",
                 font=ImageFont.truetype(FONT, 130), anchor="mm")
        strip = Image.new("RGBA", (756, 168))
        swatches = ImageDraw.Draw(strip)
        for j, alpha in enumerate((32, 64, 96, 128, 160, 192, 224, 255)):
            x = 96*j
            swatches.rectangle((x, 0, x+83, 167), fill=(255, 255, 255, 255 if i==2 else alpha))
            samples.append({"row": label, "col": j, "input_alpha": alpha if i<2 else 255,
                            "center": (224 + x + 42, y + 84)})
        image.paste(decals.compensate_alpha(strip) if i == 1 else strip, (224, y))
    return image, samples


def make():
    source = ROOT / "tmp" / "decals" / "05.BIN"
    base = source.read_bytes()
    if decals.inspect(base)["internal_ids"]["D"] != "24_AB_02_35":
        raise ValueError("原始样本并非数字 5")
    image, samples = chart()
    out = decals.replace(base, image)
    view = decals.preview(out)
    for row in samples:
        xy = row["center"]
        row["target_alpha"] = image.getpixel(xy)[3]
        row["decoded_rgba"] = view.getpixel(xy)
        if abs(row["target_alpha"] - row["decoded_rgba"][3]) > 4:
            raise ValueError("回读的色阶与预期不符")
    target = source.with_name("05-bright.BIN")
    target.write_bytes(out)
    decals.validate(target, base)
    evidence = ROOT / "evidence" / "decals"
    image.save(evidence / "bright.png")
    report = {
        "scope": "Prepared image only. Row 1 raw, row 2 lifted, row 3 fully opaque.",
        "asset": "TEX_1286748_1286749_DL.BIN", "input_copy": hashlib.sha256(base).hexdigest(),
        "after": hashlib.sha256(out).hexdigest(), "knots": decals._ALPHA_KNOTS,
        "samples": samples,
    }
    (evidence / "bright.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(target, report["after"])


if __name__ == "__main__":
    make()
