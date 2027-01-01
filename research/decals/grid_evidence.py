"""Reconcile the PC 1707x960 SELECT DECAL captures with the local CAT icons.

Selection column is supplied by the operator's input log, cross-checked against
the white highlight, tab lighting, and overlapping visible icons. Emits review
sheets and candidates only. positions.py publishes the separately reviewed list.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from research.decals.build_map import check, dump  # noqa: E402
from research.decals.match_grid import IconSet, REPORTS, crops  # noqa: E402
from research.decals.positions import FRAMES, PLACEMENTS  # noqa: E402

OUT = REPORTS / "grids"
LAYOUT = json.loads((REPORTS / "layout.json").read_text(encoding="utf-8"))
INITIAL = {"base1-decalGrid0.jpg": (0, 1), "base1-decalGridTen.jpg": (10, 1)}
FONTS = Path(r"C:\Windows\Fonts")


def identify(frame):
    """Find selected tab, column and row from the actual 1707x960 frame."""
    check(frame.size == (1707, 960), f"Unknown capture resolution {frame.size}")
    data = np.asarray(frame)
    tabs = []
    for tab in LAYOUT["category_tabs"]:
        x = round((tab["x"]-10)*4/3)
        tabs.append(float(data[179:200, x-6:x+6, 2].mean()))
    check(max(tabs) > 168 and sorted(tabs)[-2] < 155, "Unsettled tab selection")
    col_row = []
    for r in range(3):
        y = 241 + r*183
        for c in range(8):
            x = round(302 + c*181.33 - r*69.33)
            top = data[y-3:y+4, x+8:x+170, :]
            bottom = data[y+175:y+182, x-60:x+102, :]
            coverage = min(float((part.min(axis=2)>215).mean(axis=1).max()) for part in (top, bottom))
            if coverage > .8:
                col_row.append((c+1, r+1))
    check(len(col_row) == 1, f"Unsettled white selection outline {col_row}")
    return int(np.argmax(tabs)), *col_row[0]


def assignment(scores):
    """Maximum total weight, no slot or TEX reused. Ties do not establish identity."""
    m, n = scores.shape
    check(0 < m <= n and np.isfinite(scores).all(), "Invalid evidence matrix")
    # Rectangular Hungarian algorithm. Column 0 represents an unmatched row.
    u = np.zeros(m+1)
    v = np.zeros(n+1)
    left = np.zeros(n+1, dtype=int)
    prev = np.zeros(n+1, dtype=int)
    costs = 1.0 - scores.astype(np.float64)
    for i in range(1, m+1):
        left[0] = i
        cur = 0
        best = np.full(n+1, np.inf)
        seen = np.zeros(n+1, dtype=bool)
        while left[cur]:
            seen[cur] = True
            r = left[cur]
            free = np.flatnonzero(~seen)
            delta = costs[r-1, free-1] - u[r] - v[free]
            improved = delta < best[free]
            best[free[improved]] = delta[improved]
            prev[free[improved]] = cur
            nxt = free[best[free].argmin()]
            adjust = best[nxt]
            u[left[seen]] += adjust
            v[seen] -= adjust
            best[free] -= adjust
            cur = nxt
        while cur:
            left[cur] = left[prev[cur]]
            cur = prev[cur]
    result = np.empty(m, dtype=int)
    chosen = np.flatnonzero(left)
    chosen = chosen[chosen != 0]
    result[left[chosen]-1] = chosen-1
    check(len(set(result)) == m, "Duplicate global assignment")
    return result


def resolve_identical(bank, tab, assignment, slots):
    """Resolve only exact image ties using an independently recorded on-car control.

    The grid cannot distinguish these icons. Never read reviewed slot numbers
    from the product index here, and never swap two different-looking icons.
    """
    records = []
    if len(slots) != len(bank.items):
        return records
    report = json.loads((REPORTS / "duplicates.json").read_text(encoding="utf-8"))
    controls = {item["asset"]: item for item in report if item["category"] == tab}
    if not controls:
        return records
    lookup = {item["file"]: i for i, item in enumerate(bank.items)}
    with PLACEMENTS.open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            file = row["file"]
            if file not in controls:
                continue
            control = controls[file]
            peer = control["identical_peer"]
            a, b = lookup[file], lookup[peer]
            check(int(row["category"]) == tab and a != b, file)
            check(bank.images[a].tobytes() == bank.images[b].tobytes(), "Not an exact icon tie")
            first, second = (int(np.flatnonzero(assignment == v).item()) for v in (a, b))
            raw = sorted([slots[first], slots[second]])
            marker = int(row["slot"])
            check(marker in raw and row["selected"] == Path(row["selected"]).name and
                  row["placed"] == Path(row["placed"]).name, file)
            for key in ("selected", "placed"):
                path = FRAMES / row[key]
                check(hashlib.sha256(path.read_bytes()).hexdigest() == row[key+"_sha256"], path)
            with Image.open(FRAMES / row["selected"]) as capture:
                category, col, line = identify(capture.convert("RGB"))
            check(category == tab and line == (marker-1)%3+1 and col <= (marker-1)//3+1, file)
            if slots[first] != marker:
                assignment[first], assignment[second] = b, a
            records.append({"file": file, "peer": peer, "raw_slots": raw, "marker_slot": marker,
                            "selected": row["selected"], "placed": row["placed"],
                            "test_sha256": control["after"]})
    check({r["file"] for r in records} == set(controls), "Missing physical tie evidence")
    return records


def close_pair(bank, rows, clips, slot, alternative, *, dark=False):
    """Independent 128px comparison of near-duplicate silhouettes in category 1."""
    r = {item["slot"]: item for item in rows}
    a = bank.images[r[slot]["index"]]
    b = bank.images[r[alternative]["index"]]
    capture = clips[slot].convert("L")
    check(a.size == b.size == capture.size == (128, 128), "Unexpected sample geometry")
    photo = np.asarray(capture, dtype=float)
    if dark:
        # The 8px black taxi stripe crosses the body. Infer the background
        # from the unpainted rows immediately above and below it.
        background = photo.copy()
        for y in range(60, 69):
            background[y] = (photo[58]*(70-y) + photo[70]*(y-58))/12.
        coverage = 1-photo/np.maximum(5., background)
    else:
        # White spray, two near-identical rasterizations of the same shape.
        background = np.asarray(capture.filter(ImageFilter.MinFilter(9)), dtype=float)
        coverage = (photo-background)/np.maximum(10., 255.-background)
    alpha, beta = (np.asarray(im.getchannel("A"), dtype=float)/255 for im in (a,b))
    mask = (alpha > .02) | (beta > .02)
    response = coverage.clip(0.,1.)[mask]
    correlation = [float(np.corrcoef(response, ref[mask])[0,1]) for ref in (alpha, beta)]
    check(correlation[0] - correlation[1] > .01, f"Ambiguous 128px image at {slot}")
    return {"slot": slot, "alternative_slot": alternative, "pixel_count": int(mask.sum()),
            "selected_correlation": round(correlation[0], 5), "other_correlation": round(correlation[1], 5)}


def frequency_confirmation(bank, rows, clips, slot):
    """Retain fine periodic edges which would alias in the coarse comparison."""
    def signature(image):
        background = Image.new("RGB", image.size, (42,42,42))
        background.paste(image, mask=image if image.mode == "RGBA" else None)
        gray = np.asarray(background.convert("L"), dtype=float)
        spectrum = np.abs(np.fft.rfft2(gray-gray.mean()))
        spectrum[:4,:4] = spectrum[-4:,:4] = 0  # suppress broad lighting changes
        return spectrum.ravel()/max(1.e-6, np.linalg.norm(spectrum))

    query = signature(clips[slot])
    similarity = np.array([np.dot(query, signature(im)) for im in bank.images])
    strongest, second = np.argsort(-similarity)[:2]
    check(strongest == rows[slot-1]["index"] and similarity[strongest]-similarity[second] > .08,
          f"Pattern frequency check failed {slot}")
    return {"slot": slot, "authored": rows[slot-1]["file"], "score": round(float(similarity[strongest]), 5),
            "runner_up": bank.items[second]["file"], "runner_up_score": round(float(similarity[second]), 5)}


def carbon_bounds(bank, rows):
    """A light selected background remains visible through translucent carbon."""
    frame = Image.open(FRAMES / "base1-dg09-c01.jpg").convert("RGB")
    check(identify(frame) == (9,1,1), "Carbon was not highlighted")
    clips = crops(frame, LAYOUT["thumbnail_slots"])
    observed = [round(float(np.mean(x)), 3) for x in clips[:2]]
    bounds = []
    for row in rows[:2]:
        image = bank.images[row["index"]]
        def mean_with(matte):
            view = Image.new("RGB", image.size, (matte,)*3)
            view.paste(image, mask=image)
            return round(float(np.mean(view)), 3)
        bounds.append([mean_with(0), mean_with(255)])
    check(bounds[0][0] <= observed[0] <= bounds[0][1] and
          bounds[1][0]-2 <= observed[1] <= bounds[1][1]+2 and
          observed[0] > bounds[1][1]+40, "Ambiguous carbon background")
    results = {"capture":"base1-dg09-c01.jpg", "observed_mean":observed, "mean_limits":bounds}
    comparison = FRAMES / "base1-dg09-c02.jpg"
    if comparison.exists():
        alternate = Image.open(comparison).convert("RGB")
        check(identify(alternate) == (9,2,1), "No alternate highlight")
        second = crops(alternate, LAYOUT["thumbnail_slots"])
        means = [round(float(np.mean(x)), 3) for x in second[:2]]
        check(observed[0]-means[0]>40 and abs(observed[1]-means[1])<2, "Unclear carbon opacity")
        results.update(alternate_capture=comparison.name, alternate_mean=means)
    return results


def sheet(bank, rows, clips, path):
    cols, width, height = 6, 197, 142
    image = Image.new("RGB", (cols*width, ((len(rows)+cols-1)//cols)*height+48), "#15191c")
    p = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(FONTS/"msyh.ttc"), 14)
    code = ImageFont.truetype(str(FONTS/"consola.ttf"), 15)
    title = f"{bank.items[0]['category']}   /   位置 {rows[0]['slot']} – {rows[-1]['slot']}　左图为实机，右图为 CAT 候选　·　黄色标出接近项"
    p.text((14, 10), title, font=font, fill="#efefef")
    for k, row in enumerate(rows):
        x, y = k%cols*width, k//cols*height+48
        j = row["index"]
        p.rectangle((x+1,y,x+width-2,y+height-3), fill="#393e45")
        im = clips[row["slot"]]
        image.paste(im.resize((91,91), Image.Resampling.LANCZOS), (x+5,y+3))
        icon = bank.images[j].resize((91,91), Image.Resampling.LANCZOS)
        image.paste(icon, (x+100,y+3), icon)
        value = bank.items[j]["resource_ids"]["D"]
        text = f"{row['slot']:3}  {value}  {row['score']:.3f}"
        p.text((x+10, y+98), text, fill="#ffbc39" if row["review"] else "#e7f0f7", font=code)
        label = row["name"]
        while p.textlength(label, font=font) > width-14:
            label = label[:-1]
        p.text((x+7, y+116), label, fill="white", font=font)
    image.save(path)


def category(game: Path, tab: int, sources: list):
    bank = IconSet(game, tab)
    count = len(bank.items)
    seen = defaultdict(list)
    frames = []
    for path, col in sorted(sources, key=lambda t: (t[1], t[0].name)):
        with Image.open(path) as opened:
            frame = opened.convert("RGB")
        actual_tab, local, r = identify(frame)
        check(actual_tab == tab, f"{path} observed tab {actual_tab} expected {tab}")
        offset = (col - local)*3
        check(0 <= offset < count and 0 < col*3-3+r <= count, f"{path} offset {offset}")
        clips = crops(frame, LAYOUT["thumbnail_slots"])
        scores = bank.similarity(clips)
        frames.append({"capture": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                       "selected_column": col, "screen_column": local, "screen_row": r,
                       "first_slot": offset+1})
        for k, clip in enumerate(clips):
            slot = k+offset+1
            if slot <= count:
                seen[slot].append((path.name, k+1, clip, scores[k]))
    slots = sorted(seen)
    combined = np.stack([np.max(np.array([d[3] for d in seen[s]]), axis=0) for s in slots])
    feasible = combined.copy()
    # Carbon fibre variants have closely overlapping patterns on a dark
    # background. A change in highlight cannot move an opaque icon beyond
    # the maximum mean change of its transparent area. Allow JPEG/UI noise.
    if tab == 9:
        bound = np.array([255-float(np.mean(im.getchannel("A"))) for im in bank.images])
        for i, slot in enumerate(slots):
            means = [float(np.mean(observation[2])) for observation in seen[slot]]
            movement = max(means)-min(means)
            if movement > 25:
                feasible[i, bound+8 < movement] = -1
    resolved = assignment(feasible)
    paired_markers = resolve_identical(bank, tab, resolved, slots)
    check(np.min(feasible[np.arange(len(slots)),resolved]) >= 0, "No feasible matte assignment")
    rows, clips = [], {}
    for i, slot in enumerate(slots):
        j = int(resolved[i])
        entry = bank.items[j]
        scene, k, clip, score = max(seen[slot], key=lambda data: data[3][j])
        clips[slot] = clip
        value = float(score[j])
        others = [int(h) for h in np.argsort(-combined[i]) if h != j][:3]
        margin = value - float(combined[i,others[0]])
        conflicts = [name for name, _, _, val in seen[slot] if val.max()-val[j] > .08]
        rows.append({"slot": slot, "file": entry["file"], "internal_d": entry["internal_ids"]["D"],
                     "name": entry["name"], "capture": scene, "screen_slot": k, "score": round(value,5),
                     "margin": round(margin,5), "index": j, "conflicts": conflicts,
                     "review": bool(conflicts or value < .70 or margin < .025),
                     "others": [{"file": bank.items[h]["file"], "score": round(float(combined[i,h]),5)}
                                for h in others]})
    report = {"category": tab, "captures": frames, "count": count, "rows": rows,
              "missing_slots": sorted(set(range(1, count+1))-set(slots)),
              "paired_markers": paired_markers,
              "status": "candidate_with_placed_ties" if paired_markers else "candidate_only"}
    if tab == 1 and not report["missing_slots"]:
        report["128px_pair_checks"] = [close_pair(bank, rows, clips, x, y, dark=(x<60)) for x, y in
                                       ((55,56), (56,55), (65,100), (100,65))]
    if tab in (8,9) and not report["missing_slots"]:
        report["frequency_checks"] = [frequency_confirmation(bank, rows, clips, s)
                                      for s in ((46,61) if tab == 8 else (14,))]
        if tab == 9:
            report["carbon_check"] = carbon_bounds(bank, rows)
    OUT.mkdir(parents=True, exist_ok=True)
    dump(OUT / f"tab{tab:02}.json", report)
    for i in range(0, len(rows), 54):
        sheet(bank, rows[i:i+54], clips, OUT/f"tab{tab:02}-{1+i//54}.png")
    print(f"tab={tab} {len(rows)}/{count} frames={len(frames)}",
          f"close={sum(row['review'] for row in rows)} conflicts={sum(bool(row['conflicts']) for row in rows)}",
          f"median={np.median([row['score'] for row in rows]):.3f}",
          f"missing={report['missing_slots'][:6]}")
    return report


def detect():
    files = defaultdict(list)
    for path in FRAMES.glob("*.jpg"):
        key = INITIAL.get(path.name)
        if not key:
            match = re.search(r"-dg(\d+)-c(\d+)$", path.stem, re.I)
            if match:
                key = tuple(int(v) for v in match.groups())
        if key:
            files[key[0]].append((path, key[1]))
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("game", type=Path)
    parser.add_argument("tabs", type=int, nargs="*")
    args = parser.parse_args()
    groups = detect()
    for category_id in args.tabs or sorted(groups):
        category(args.game, category_id, groups[category_id])
