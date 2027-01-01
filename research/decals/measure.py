"""Measure captured game frames at recorded screen-space sample positions.

Statistics use RGB medians of the JPEG display data. These values characterize a
particular camera and garage lighting, not the rendering engine's linear opacity.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
FRAMES = ROOT / "evidence" / "game" / "frames"
OUT = ROOT / "evidence" / "decals"
FONT = r"C:\Windows\Fonts\msyh.ttc"
SOURCES = {}


def rgb(label):
    file = FRAMES / f"base1-{label}.jpg"
    SOURCES[file.name] = hashlib.sha256(file.read_bytes()).hexdigest()
    with Image.open(file) as im:
        if im.size != (1707, 960):
            raise ValueError(f"Unexpected capture geometry: {file}")
        return np.asarray(im.convert("RGB"), dtype=float)


def patch(image, x, y, radius):
    tile = image[y-radius:y+radius+1, x-radius:x+radius+1]
    return np.median(tile, axis=(0, 1)).astype(int)


def marker():
    found = {}
    for label in ("leftSide", "5Placed", "decalB-detail", "paletteColor", "palWhite", "palRed"):
        image = rgb(label)
        if label in ("5Placed", "leftSide"):
            xs, y = [818, 835, 851, 868, 884, 901], 416
        elif label == "decalB-detail":
            xs, y = [782, 812, 843, 874, 904, 935], 446
        else:
            xs, y = [892, 920, 947, 973, 1000, 1028], 442
        found[label] = {"x": xs, "y": y, "swatches": [patch(image, x, y, 3).tolist() for x in xs]}
    return {
        "sampling": "7x7 RGB medians. R, G, B, then white at 25%, 50%, 100% input alpha.",
        "record": found,
    }


def rb():
    varied, neutral = rgb("rb100"), rgb("rb-neutral")
    rgb("rb165")  # Actual on-screen label SCALE 196%, file suffixed 165 before reading.
    rgb("out5edit")
    samples = []
    # Avoid the game's white pivot marker at the center of the middle row.
    for i, (ym, yw) in enumerate(((340, 351), (371, 385), (407, 417))):
        for j, x in enumerate((933, 954, 996)):
            for stripe, y in (("gray", ym), ("white", yw)):
                observed, control = (patch(frame, x, y, 2) for frame in (varied, neutral))
                samples.append({"row": i+1, "col": j+1, "stripe": stripe, "x": x, "y": y,
                                "varied": observed.tolist(), "neutral": control.tolist(),
                                "difference": np.abs(observed-control).tolist()})
    medians = np.array([s["difference"] for s in samples])
    roi = np.abs(varied-neutral)[332:433, 916:1012]
    return {
        "sampling": "5x5 RGB medians. Same 100% scale and position. Whole grid ROI also measured.",
        "max_patch_abs_channel_error": int(medians.max()),
        "mean_patch_abs_channel_error": round(float(medians.mean()), 3),
        "roi": [916, 332, 1012, 433], "roi_mean_abs_channel_error": round(float(roi.mean()), 3),
        "roi_max_abs_channel_error": int(roi.max()), "samples": samples,
    }


def ramp():
    docs = json.loads((OUT / "ramp.json").read_text(encoding="utf-8"))
    by_group = {}
    all_linear = []
    # Empirical screen samples vary slightly by row because the door is curved.
    for label, ys, ends, radius in [
        ("ramp100", (343, 359, 375, 391, 407, 422), ((922, 1005),) + ((923, 1006),)*5, 1),
        ("rampLarge", (320, 348, 375, 403, 431, 458),
         ((883, 1035), (887, 1037), (888, 1039), (888, 1038), (889, 1037), (889, 1036)), 2),
    ]:
        foreground, bg = rgb(label), rgb("layerRamp")
        rows = {}
        for i, (y, (x1, x2)) in enumerate(zip(ys, ends)):
            xseq = np.rint(np.linspace(x1, x2, 16)).astype(int)
            samples = []
            for frame in (foreground, bg):
                samples.append(np.array([np.median(frame[y-radius:y+radius+1, x-radius:x+radius+1])
                                         for x in xseq]))
            ink, bare = samples
            diff = ink - bare
            norm = diff/diff.max()
            if i in (0, 1):
                all_linear.append(norm if i == 0 else norm[::-1])
            rows[docs["rows"][i]] = {
                "x": xseq.tolist(), "y": y, "value": ink.tolist(), "background": bare.tolist(),
                # The central gray strip contains a white game overlay. Exclude it from fitting.
                "relative_brightness": None if i == 2 else norm.round(4).tolist(),
            }
        by_group[label] = {"radius": radius, "rows": rows}
    return {
        "sampling": "Per-chip median over screen RGB values, minus blank-door median at same position. "
                    "Normalize by the largest increase within that row. Only first two rows estimate response.",
        "decoded_green": [v["decoded_rgba"][3] for v in docs["samples"][:16]],
        "median_response": np.median(np.stack(all_linear), axis=0).round(4).tolist(),
        "record": by_group,
    }


def diagram(report):
    """Render a numeric diagnostic plot, without altering input captures."""
    canvas = Image.new("RGB", (1024, 640), "#16191d")
    p = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(FONT, 15)
    title = ImageFont.truetype(FONT, 25)
    p.text((44, 30), "Nissan 370Z Roadster   /   左侧车门 · 白色 16 阶贴图", font=title, fill="white")
    p.text((45, 78), "纵轴为屏幕相对增亮量   ·   两次缩放与正反方向的四条色阶取中位数", font=font, fill="#bbc6ce")

    def point(t, y):
        return 104 + t*844, 527 - y*380

    for n in range(5):
        step = n/4
        p.line((point(0, step), point(1, step)), fill="#373f46")
        p.line((point(step, 0), point(step, 1)), fill="#373f46")
        p.text((84, point(0, step)[1]), f"{n*25}%", font=font, fill="#c5ccd3", anchor="rm")
        p.text((point(step, 0)[0], 551), f"{n*25}%", font=font, fill="#c5ccd3", anchor="mm")
    p.line((point(0, 0), point(1, 1)), fill="#818e98", width=2)
    pairs = [("直接写入 Alpha", report["median_response"], "#ff9447")]
    for key, name, color in (("white_sqrt_alpha", "平方根", "#5fbcf3"),
                             ("white_fourth_root_alpha", "四次方根", "#78dabb")):
        values = np.mean([entry["rows"][key]["relative_brightness"] for entry in report["record"].values()], axis=0)
        pairs.append((name, values, color))
    for k, (name, values, color) in enumerate(pairs):
        points = [point(j/15, v) for j, v in enumerate(values)]
        p.line(points, fill=color, width=3)
        for x, y in points:
            p.ellipse((x-3, y-3, x+3, y+3), fill=color)
        p.text((111, 155+k*26), "●  "+name, fill=color, font=font)
    p.text((505, 590), "导入前的不透明度   ·   光照、车漆和游戏后期处理会影响画面", fill="#d2dee5", anchor="mm", font=font)
    canvas.save(OUT / "brightness.png")


if __name__ == "__main__":
    data = {"scope": "370Z Roadster left side | 50px,50px | JPEG 1707x960",
            "marker": marker(), "rb": rb(), "ramp": ramp(), "captures_sha256": SOURCES}
    (OUT / "on-car.json").write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    diagram(data["ramp"])
    print(data["rb"]["max_patch_abs_channel_error"], data["rb"]["mean_patch_abs_channel_error"])
    print(data["ramp"]["median_response"])
