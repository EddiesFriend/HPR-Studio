"""Read-only loading-screen planning. Only resolved, validated formats reach the encoder."""
from __future__ import annotations

import configparser
import ctypes
import math
import os
from pathlib import Path
import re
import shutil

from . import discovery, images, loading
from .vault import require


def _valid(width, height):
    return (type(width) is int and type(height) is int and 640 <= width <= 16384
            and 360 <= height <= 16384 and .5 <= width / height <= 6)


def override(value):
    if not value:
        return None
    match = isinstance(value, str) and re.fullmatch(r"([1-9]\d{2,4})x([1-9]\d{2,4})", value, re.ASCII)
    if match:
        width, height = map(int, match.groups())
        if _valid(width, height):
            return dict(width=width, height=height, source="manual")
    raise ValueError("请填写有效的游戏分辨率")


def _saved(profile: Path):
    path = profile / "config.NFS11Save"
    if not path.is_file() or path.resolve(strict=True) != path:
        return None
    # Reject truncated writes, redirects and giant files. Never open the savegame itself.
    size = path.stat().st_size
    if 0 < size <= 65536:
        with path.open("rb") as src:
            raw = src.read(size + 1)
        if len(raw) == size:
            cfg = configparser.ConfigParser(interpolation=None)
            cfg.read_string(raw.decode("utf-8-sig"))
            width = cfg.getint("Display", "Width")
            height = cfg.getint("Display", "Height")
            if _valid(width, height):
                return dict(width=width, height=height, source="game")
    return None


def _desktop():
    """Current primary desktop raster. Neither panel native size nor WebView logical pixels."""
    if os.name == "nt":
        user = ctypes.WinDLL("user32")
        caps = ctypes.WinDLL("gdi32").GetDeviceCaps
        user.GetDC.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(user.GetDC(None))
        if handle:
            try:
                # DESKTOPHORZRES, DESKTOPVERTRES (ignore per-app DPI scaling).
                width, height = caps(handle, 118), caps(handle, 117)
                if _valid(width, height):
                    return dict(width=width, height=height, source="desktop")
            finally:
                user.ReleaseDC(None, handle)
    return None


def detect(game):
    try:
        # discovery ranks profiles by actual save/config activity. A stale second
        # profile must not silently stand in for a missing active config.
        profile = discovery.sources_for(game).get("profile")
        if profile and (result := _saved(profile)):
            return result
    except (OSError, ValueError, RuntimeError, configparser.Error):
        pass
    try:
        if estimate := _desktop():
            return estimate
    except (OSError, AttributeError):
        pass
    return dict(width=1920, height=1080, source="estimate")


def _clip(points, axis, limit, side):
    """Sutherland–Hodgman clipping against one edge of the 16:9 viewport."""
    result = []
    if points:
        prev = points[-1]
        for point in points:
            a, b = side * (prev[axis] - limit), side * (point[axis] - limit)
            if (a < 0) != (b < 0):
                t = a / (a - b)
                result.append(tuple(u + t*(v-u) for u, v in zip(prev, point)))
            if b >= 0:
                result.append(point)
            prev = point
    return result


def effective(size, params):
    """Visible input texels and directional detail after the actual editor transform."""
    x, y, sx, sy, theta = images.placement(size, (16, 9), params)
    c, s = math.cos(theta), math.sin(theta)
    u, v = size[0] * sx / 2, size[1] * sy / 2
    polygon = [(x + c*a - s*b, y + s*a + c*b) for a, b in ((-u,-v), (u,-v), (u,v), (-u,v))]
    for axis, limit, side in ((0,0,1), (1,0,1), (0,16,-1), (1,9,-1)):
        polygon = _clip(polygon, axis, limit, side)
    if not polygon:
        return dict(width=0, height=0, pixels=0, coverage=0)
    area = abs(sum(a*d - b*c1 for (a,b),(c1,d) in zip(polygon, polygon[1:] + polygon[:1]))) / 2
    pixels = min(math.prod(size), area / (sx*sy))
    xs, ys = zip(*polygon)
    # Bound the directional detail by the projected source-pixel spacing.
    # An angled crop's bounding box may include matte corners. Never count
    # more samples than the exact inverse-transformed polygon contains.
    width = (max(xs)-min(xs)) / math.hypot(c*sx, s*sy)
    height = (max(ys)-min(ys)) / math.hypot(s*sx, c*sy)
    weight = math.sqrt(min(1, pixels / (width*height))) if width*height else 0
    return dict(width=round(width*weight), height=round(height*weight),
                pixels=round(pixels), coverage=round(min(1, area/144), 6))


def recommend(size, params, display):
    region = effective(size, params)
    # Require both axes, enough visible texels, and enough *displayed*
    # area. Zooming way out cannot win a higher tier by retaining every
    # source texel in an image that now occupies only a tiny patch.
    detail = min(region["width"] * 9/16, region["height"], math.sqrt(region["pixels"] * 9/16))
    screen = min(display["width"] * 9/16, display["height"]) * math.sqrt(region["coverage"])
    # BGRA8 is useful even at 1080p: BC1 has just four colours per block.
    # 4K costs another 17.58 MiB and needs materially more true detail.
    level = min(detail, screen)
    mode = "hd" if level >= 1800 else "qhd" if level >= 900 else "standard"
    return dict(quality=mode, original=list(size), effective=region, display=display,
                limit="source" if detail < screen else "display")


def _space(install, entries):
    """Conservative peak across serial staging, demand sealing and atomic commit.

    The workspace and its backup directory are siblings under the same
    non-redirected installation. Estimate as if every candidate changed and
    no blob was already present. Vault repeats the authoritative write checks.
    """
    mib = 1024**2
    total = sum(row["size"] for _, row in entries)
    temporary = max((row["size"] for _, row in entries if not row["archive"]), default=0)
    backup = history = 0
    for f, _ in entries:
        if not install.base or install.awaiting(f):
            backup += f["size"]
        elif not install.base.demand or f["baseline"] != f["sha256"]:
            # Full snapshots use a separate undo object. Demand snapshots
            # share their sealed first image with the initial undo record.
            history += f["size"]
    rollback = max(f["size"] for f, _ in entries)
    transaction = total + rollback
    work = install.data
    game = install.game
    shared = work.stat().st_dev == game.stat().st_dev
    workspace_free = shutil.disk_usage(work).free
    game_free = workspace_free if shared else shutil.disk_usage(game).free
    # Stage candidates plus one temporary conversion file. Snapshot reserves
    # 256 MiB, vault reserves 64 MiB. The peaks do not occur concurrently.
    workspace_need = total + max(temporary + 64*mib, backup + 256*mib if backup else 0,
                                 backup + history + (transaction if shared else 0) + 64*mib)
    game_need = workspace_need if shared else transaction + 64*mib
    return dict(candidates=total, temporary=temporary, backup=backup, history=history, unlinked=not install.base,
                transaction=transaction, shared=shared, workspaceFree=workspace_free, gameFree=game_free,
                workspaceNeed=workspace_need, gameNeed=game_need,
                enough=workspace_free >= workspace_need and game_free >= game_need)


def _display(install, hint):
    if hint is None:
        preferred = install.db.get("system", "preferences", {}).get("qualityDisplay")
        return override(preferred) or detect(install.game)
    # A preview and its corresponding stage request must use exactly the same
    # resolution, even when the game saves a new display setting in between.
    require(isinstance(hint, dict) and _valid(hint.get("width"), hint.get("height"))
            and hint.get("source") in ("game", "manual", "desktop", "estimate"), "请填写有效的游戏分辨率")
    return {k: hint[k] for k in ("width", "height", "source")}


def plan(install, media, items, display=None):
    """Resolve by actual (source, target) pair, before any candidate is written."""
    require(isinstance(items, list) and 1 <= len(items) <= 2500, "请选择要准备的素材")
    entries = []
    outputs = {}
    sources = {}
    screen = None
    for item in items:
        key = item["key"]
        if not key.startswith("l"):
            continue
        require(key not in outputs, "批量操作包含重复目标")
        f = install.db.file(key, item.get("variant", "file"))
        require(not f["error"] and f["sha256"], "目标当前不可编辑，请先刷新索引")
        params = item.get("params", {})
        require(isinstance(params, dict), "图片编辑参数无效")
        token = item["source"]
        if token not in sources:
            sources[token] = media.source(token)
        src = sources[token]
        info = f["info"]
        auto = None
        archive = params.get("passthrough") is True
        if archive:
            require(src.kind == "loading", "直接导入需选择同类型的资源包")
            target = src.info
            size = src.identity[0]
            fixed = True
        else:
            mode = params.get("quality")
            fixed = not loading.known(info) or info.get("switchable") is not True
            if mode == "auto":
                require(src.kind == "picture", "请选择图片或同类型的资源包")
                mode = None
                if not fixed:
                    screen = screen or _display(install, display)
                    auto = recommend((src.info["width"], src.info["height"]), params, screen)
                    mode = auto["quality"]
            mode = loading.spec(info) if mode is None else mode
            w, h, fmt = loading.target(info, mode)
            require(not fixed or (w,h,fmt) == (info["width"],info["height"],info["format"]),
                    "该加载图不支持所选画质")
            capacity = w*h//2 if fmt == "BC1" else w*h*4
            target = dict(width=w, height=h, format=fmt, capacity=capacity)
            size = f["size"] - info["capacity"] + capacity
        row = dict(width=target["width"], height=target["height"], format=target["format"],
                   bytes=target["capacity"], size=size, fixed=fixed, archive=archive,
                   quality=loading.spec(target) if loading.known(target) else None, auto=auto)
        outputs[key] = row
        entries.append((f, row))
    if not entries:
        return None
    return dict(outputs=outputs, display=screen, space=_space(install, entries),
                bytes=sum(row["bytes"] for _, row in entries))
