"""Independent 2:1 control with a special M texture and a full-colour category."""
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

FILE = "TEX_1273951_1273950_DL.BIN"
FONT = r"C:\Windows\Fonts\seguibl.ttf"
DIR = ROOT / "evidence" / "decals"


def chart():
    art = Image.new("RGBA", (1024,512))
    pen = ImageDraw.Draw(art)
    pen.rounded_rectangle((16, 24, 1008, 488), radius=72, fill="#101521", outline="#fcf5e9", width=20)
    pen.polygon(((66,99),(360,99),(420,219),(360,339),(66,339)), fill="#f19a24")
    pen.text((217, 195), "2:1", font=ImageFont.truetype(FONT,171), fill="#101521", anchor="mm")
    pen.text((692, 190), "3951", font=ImageFont.truetype(FONT,207), fill="white", anchor="mm")
    for k, color in enumerate(("#ef4239", "#49df85", "#44baff", "#fcf5e9")):
        x = 73 + 221*k
        pen.rectangle((x, 366, x+204, 438), fill=color)
    return art


def make(game: Path):
    inventory = json.loads((DIR / "inventory.json").read_text(encoding="utf-8"))
    source = game / "DECALLIBRARY" / FILE
    before = source.read_bytes()
    expected = inventory[FILE]
    if hashlib.sha256(before).hexdigest() != expected["sha256"]:
        raise ValueError("待测非方形目标已变化")
    picture = chart()
    out = decals.replace(before, picture)
    path = ROOT / "tmp" / "decals" / "rect-1273951.BIN"
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(out)
    decals.validate(path, before)
    if source.read_bytes() != before:
        raise ValueError("准备期间源文件已变化")
    picture.save(DIR / "rect-1273951.png")
    report = {
        "asset": FILE, "before": expected["sha256"], "after": hashlib.sha256(out).hexdigest(),
        "mask_before": expected["control_extrema"], "mask_after": decals.raster(out, "M").getextrema(),
        "scope": "Copy only. D and M changed. Retain I and 1024x512 shape. No game test assumed.",
    }
    (DIR / "rectangle.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("game", type=Path)
    make(parser.parse_args().game)
