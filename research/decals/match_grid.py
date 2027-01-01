"""Rank CAT icons against a captured SELECT DECAL view, without modifying the map.

Only directly observed controls can confirm an in-game location. Similarity
scores and sort-order fits remain candidates for human review.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from hpr import decals  # noqa: E402

REPORTS = ROOT / "evidence" / "decals"
SIDE = 40
LUMA = np.float32([.299, .587, .114])


def features(values: np.ndarray):
    data = values.reshape(len(values), -1)
    data = data - data.mean(axis=1, keepdims=True)
    return data / np.maximum(.10, np.linalg.norm(data, axis=1, keepdims=True))


def edges(gray: np.ndarray):
    dx = gray[:, 1:, 1:] - gray[:, 1:, :-1]
    dy = gray[:, 1:, 1:] - gray[:, :-1, 1:]
    return features(np.sqrt(dx**2 + dy**2))


class IconSet:
    def __init__(self, game: Path, category: int):
        catalog = json.loads((ROOT / "RESOURCE_MAP" / "decals.json").read_text(encoding="utf-8"))
        self.items = [dict(row, file=k) for k, row in catalog.items() if row["category_id"] == category]
        if not self.items:
            raise ValueError("未知贴图分类")
        icons = {}
        for filename in sorted({i["cat_file"] for i in self.items}):
            source = game / "DECALLIBRARY" / filename
            for item in decals._parse(source).items:
                icons[item.internal_id] = item.decode()
        self.images = [icons[i["internal_ids"]["I"]] for i in self.items]
        sampled = np.asarray([np.asarray(im.resize((SIDE, SIDE), Image.Resampling.LANCZOS))
                              for im in self.images], dtype=np.float32) / 255
        alpha = sampled[:, :, :, 3:]
        self.rgb = sampled[:, :, :, :3] * alpha
        self.foreground = self.rgb.reshape(len(sampled), -1).T
        self.strength = (self.foreground ** 2).sum(axis=0)
        self.back = (1-alpha).reshape(len(sampled), -1).T
        self.back_sq = np.maximum(1e-8, (self.back ** 2).sum(axis=0))
        self.overlap = (self.rgb * (1-alpha)).sum(axis=(1, 2)).T
        self.patches = []
        for matte in (.17, .8):
            composite = self.rgb + matte * (1.0-alpha)
            luma = composite @ LUMA
            self.patches.append((features(composite).T, features(luma).T, edges(luma).T))
        self.silhouette = features(alpha).T

    def similarity(self, clips, *, estimate_background=True):
        observed = np.asarray([np.asarray(im.resize((SIDE, SIDE), Image.Resampling.LANCZOS))
                               for im in clips], dtype=np.float32) / 255
        gray = observed @ LUMA
        color_feat, luma_feat, gradients = features(observed), features(gray), edges(gray)
        silhouette = np.abs(luma_feat @ self.silhouette)
        scores = []
        for rgb, y, grad in self.patches:
            color = color_feat @ rgb
            shape = np.abs(luma_feat @ y)
            edge = np.maximum(0., gradients @ grad)
            scores.append(np.maximum(.80*np.maximum(shape, silhouette) + .20*edge,
                                     .76*color + .16*shape + .08*edge))
        correlation = np.maximum.reduce(scores).clip(0., 1.)
        if not estimate_background:
            return correlation
        # Distinguish same silhouettes in different colours by fitting an
        # independent RGB matte behind each reference. No palette assumption.
        flat = observed.reshape(len(clips), -1)
        projection = observed.reshape(len(clips), -1, 3).transpose(0, 2, 1) @ self.back - self.overlap
        matte = (projection/self.back_sq).clip(0., 1.)
        diff_sq = ((flat**2).sum(axis=1, keepdims=True) + self.strength - 2*(flat @ self.foreground)
                   + (matte * (matte*self.back_sq - 2*projection)).sum(axis=1))
        fit = np.exp(-9.*np.sqrt(np.maximum(0., diff_sq)/flat.shape[1]))
        return .8*correlation + .2*fit


def crops(frame, slots, dx=0., dy=0., side=96.):
    sx, sy = frame.width / 1280, frame.height / 720
    data = []
    for row in slots:
        if not row["selectable"]:
            continue
        x, y = row["x"] + dx, row["y"] + dy
        rectangle = (round(x*sx), round(y*sy), round((x+side)*sx), round((y+side)*sy))
        data.append(frame.crop(rectangle))
    return data


def guesses(bank, matrix):
    sort_keys = {
        "D": lambda i: i["resource_ids"]["D"],
        "I": lambda i: i["resource_ids"]["I"],
        "name": lambda i: i["stem"].casefold(),
        "archive": lambda i: (i["page"], i["archive_slot"]),
    }
    candidates = []
    for name, key in sort_keys.items():
        for reverse in (False, True):
            indexes = sorted(range(len(bank.items)), key=lambda n: key(bank.items[n]), reverse=reverse)
            minimum = min(matrix.shape[0], len(indexes), 12)
            for start in range(0, len(indexes) - minimum + 1, 3):
                window = indexes[start:start+len(matrix)]
                chapter = matrix[np.arange(len(window)), window]
                candidates.append({"key": name, "reverse": reverse, "offset": start,
                                   "mean": round(float(chapter.mean()), 4),
                                   "min": round(float(chapter.min()), 4)})
    return sorted(candidates, key=lambda c: -c["mean"])[:6]


def render(out: Path, bank: IconSet, scores: np.ndarray, clips, offset: int):
    # Left half of each pair is an actual capture. Right is a candidate CAT icon.
    view = Image.new("RGB", (8*193, 3*165 + 50), "#1d2125")
    pen = ImageDraw.Draw(view)
    font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 14)
    latin = ImageFont.truetype(r"C:\Windows\Fonts\consola.ttf", 14)
    pen.text((12, 14), f"第 {bank.items[0]['category_id']+1} 个标签   /   画面截取与 CAT 候选对照    ·    需核对排序",
             font=font, fill="#f4f6f8")
    rows = []
    for i, clip in enumerate(clips):
        x, y = (i//3)*193, (i%3)*165 + 50
        ranking = np.argsort(-scores[i])[:3]
        winner = int(ranking[0])
        top = bank.items[winner]
        pen.rectangle((x+1, y, x+190, y+161), fill="#33383e")
        view.paste(clip.resize((91, 91), Image.Resampling.LANCZOS), (x+4, y+4))
        icon = bank.images[winner].resize((91, 91), Image.Resampling.LANCZOS)
        view.paste(icon, (x+98, y+4), icon)
        label = f"{i+offset+1:02d} {top['name']}"
        while pen.textlength(label, font=font)>175:
            label = label[:-1]
        pen.text((x+8, y+100), label, font=font, fill="white")
        pen.text((x+8, y+130), f"{top['resource_ids']['D']}   {scores[i,winner]:.3f}",
                 font=latin, fill="#ffbd66")
        rows.append({"screen_slot": i+1, "offset": offset, "candidates": [
            {"file": bank.items[j]["file"], "name": bank.items[j]["name"], "score": round(float(scores[i,j]),4)}
            for j in ranking
        ]})
    view.save(out)
    return rows


def match(bank, frame, slots, dx=0., dy=0., side=96., refine=False):
    params = (dx, dy, side)
    if refine:
        for step, span in ((4, 3), (1, 2)):
            tests = []
            x, y, side = params
            for a in range(-span, span+1):
                for b in range(-span, span+1):
                    for c in (-1, 0, 1):
                        t = x+a*step, y+b*step, side+c*step
                        clips = crops(frame, slots, *t)
                        scores = bank.similarity(clips, estimate_background=False)
                        quality = np.sort(scores.max(axis=1))[-min(16, len(bank.items)):].mean()
                        tests.append((quality, t))
            params = max(tests)[1]
    clips = crops(frame, slots, *params)
    return bank.similarity(clips), clips, params


def run(args):
    report = json.loads((REPORTS / "layout.json").read_text(encoding="utf-8"))
    bank = IconSet(args.game, args.category)
    for path in args.frames:
        with Image.open(path) as im:
            frame = im.convert("RGB")
        scores, clips, params = match(bank, frame, report["thumbnail_slots"], args.dx, args.dy,
                                      args.side, args.refine)
        target = REPORTS / "grids" / f"{path.stem}-grid.png"
        target.parent.mkdir(exist_ok=True, parents=True)
        rows = render(target, bank, scores, clips, args.offset)
        results = {
            "capture": path.name, "category": args.category, "status": "candidate",
            "dx_dy_side": params, "order_candidates": guesses(bank, scores), "rows": rows,
        }
        target.with_suffix(".json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        print(target.name, params, np.round(scores.max(axis=1).mean(), 3), results["order_candidates"][0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("game", type=Path)
    parser.add_argument("category", type=int, help="Zero-based tab index, e.g. 10 for Premade_Wraps")
    parser.add_argument("frames", type=Path, nargs="+")
    parser.add_argument("--offset", type=int, default=0, help="Number of decals already scrolled out of view")
    parser.add_argument("--dx", type=float, default=0.)
    parser.add_argument("--dy", type=float, default=0.)
    parser.add_argument("--side", type=float, default=96.)
    parser.add_argument("--refine", action="store_true")
    run(parser.parse_args())
