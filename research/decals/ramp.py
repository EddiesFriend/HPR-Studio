"""Prepare a 16-step on-car tonal test in tmp/decals, never in the install."""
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
ROWS = (
    "white_alpha", "white_reverse_alpha", "gray_solid",
    "white_sqrt_alpha", "white_fourth_root_alpha", "white_alpha_high",
)


def chart():
    image = Image.new("RGBA", (1024, 1024))
    pen = ImageDraw.Draw(image)
    pen.polygon([(64, 64), (848, 64), (960, 120), (848, 176), (64, 176)], fill="#ff8100")
    pen.text((460, 118), "HPR   /   16", fill="#17222b", anchor="mm", font=ImageFont.truetype(FONT, 98))
    samples = []
    for i, label in enumerate(ROWS):
        for j in range(16):
            t = j/15
            brightness = 255 if i != 2 else round(255*t)
            alpha = round(255 * (t, 1-t, 1, t ** .5, t ** .25, .5 + .5*t)[i])
            rgba = (brightness,) * 3 + (alpha,)
            x, y = 64 + 56*j, 208 + 128*i
            pen.rectangle((x, y, x+55, y+111), fill=rgba)
            samples.append({"row": label, "col": j, "center": (x+28, y+56), "rgba": rgba})
    return image, samples


def make():
    source = ROOT / "tmp" / "decals" / "05.BIN"
    before = source.read_bytes()
    evidence = ROOT / "evidence" / "decals"
    expected = json.loads((evidence / "channel-probe.json").read_text(encoding="utf-8"))
    info = decals.inspect(before)
    if info["internal_ids"]["D"] != "24_AB_02_35" or info["stem"] != "Number_2048_05":
        raise ValueError("请先准备数字 5 的副本")
    image, samples = chart()
    out = decals.replace(before, image)
    decals.validate(out, before)
    actual = decals.preview(out)
    for p in samples:
        rgba = actual.getpixel(p["center"])
        p["decoded_rgba"] = rgba
        if abs(rgba[3]-p["rgba"][3]) > 4:
            raise ValueError("色阶不符合预期")
        if rgba[3] and max(abs(a-b) for a, b in zip(rgba[:3], p["rgba"][:3])) > 5:
            raise ValueError("灰度不符合预期")
    path = source.with_name("05-ramp.BIN")
    path.write_bytes(out)
    actual.save(evidence / "ramp.png")
    report = {
        "asset": expected["asset"], "before": expected["before"],
        "input_copy": hashlib.sha256(before).hexdigest(), "after": hashlib.sha256(out).hexdigest(),
        "scope": "Prepared copy. 16 aligned samples per row. No in-game results assumed.",
        "rows": ROWS, "samples": samples,
    }
    (evidence / "ramp.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(path, report["after"])


if __name__ == "__main__":
    make()
