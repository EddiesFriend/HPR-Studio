"""Optional 16:9 in-game framing measured against the full encoded raster."""
from __future__ import annotations

import json
from pathlib import Path
import re

from .video_rad import VideoError


def _valid(entry: dict) -> bool:
    if not isinstance(entry, dict) or entry.get("screen") != [16, 9]:
        return False
    w, h = entry.get("width"), entry.get("height")
    if not all(type(n) is int and 16 <= n <= limit and n % 2 == 0
               for n, limit in ((w, 4096), (h, 2160))):
        return False
    rect, aperture = entry.get("visible"), entry.get("aperture")
    if not all(isinstance(a, list) and len(a) == 4 for a in (rect, aperture)):
        return False
    if not all(type(x) in (int, float) and 0 <= x <= 1 for x in rect):
        return False
    if not all(type(x) is int and x % 2 == 0 for x in aperture):
        return False
    for axis, limit in enumerate((w, h)):
        lo, hi = aperture[axis], aperture[axis + 2]
        a, b = rect[axis] * limit, rect[axis + 2] * limit
        # An even, chroma-aligned aperture includes a narrow overscan strip.
        if not (0 <= lo <= a < b <= hi <= limit and b - a >= max(16, limit * .25)
                and max(a - lo, hi - b) <= max(8, limit * .005)):
            return False
    return True


def load(root: Path) -> dict:
    path = root / "RESOURCE_MAP" / "framing.json"
    try:
        if not path.is_file() or path.stat().st_size > 80_000 or path.resolve() != path.absolute():
            return {}
        meta = json.loads(path.read_bytes())
        if not isinstance(meta, dict) or meta.get("schema") != 1 or not isinstance(meta.get("items"), dict):
            return {}
        return {k: v for k, v in meta["items"].items()
                if re.fullmatch(r"v\d{1,12}\.(4k|std)", k, flags=re.ASCII) and _valid(v)}
    except (ValueError, OSError, RecursionError):
        return {}


def resolve(root: Path, key: str, variant: str, info: dict, params: dict):
    if not params.get("frameGame"):
        return None
    item = load(root).get(key + "." + variant)
    if (params["frameGame"] is not True or params.get("passthrough") or
            params.get("size") != "native" or item is None or
            (info.get("width"), info.get("height")) != (item["width"], item["height"]) or
            params.get("aperture") != item["aperture"]):
        raise VideoError("当前目标没有匹配的游戏取景数据，请刷新素材或关闭取景适配")
    return tuple(item["aperture"])

