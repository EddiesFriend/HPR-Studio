"""Read-only loading-screen identification and non-overwriting preview exports."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import catalog, images, loading
from .store import Database
from .tasks import Task
from .vault import Conflict

_CACHE_TAG = b"HPR-LD\x01"
_SHAPE = (54, 96, 3)
_CACHE_LENGTH = len(_CACHE_TAG) + 32 + math.prod(_SHAPE) + 32
_STALE = "加载图与索引不一致，请刷新素材库后重试"
_SELECT = """
    SELECT a.key, a.ref, a.info AS asset, n.data AS note,
           f.rel, f.variant, f.sha256, f.error, f.size, f.mtime, f.identity
    FROM assets a
    LEFT JOIN files f ON f.key = a.key
    LEFT JOIN kv n ON n.section = 'note' AND n.id = a.key
    WHERE a.kind = 'loading'
    ORDER BY CAST(a.ref AS INTEGER), a.ref
"""


@dataclass(frozen=True)
class _Entry:
    key: str
    ref: str
    path: Path
    stamp: tuple[int, str, str]
    digest: str
    name: str


def _entries(db: Database, root: Path, task: Task) -> list[_Entry]:
    """Take one consistent view of the loading index and check its on-disk membership."""
    task.check()
    with db.lock:
        report = db.get("system", "scan", {})
        if report.get("game") and Path(report["game"]) != root:
            raise Conflict("素材库来自另一个游戏目录，请重新扫描")
        rows = db.rows(_SELECT)
    if not rows:
        raise Conflict("素材库中没有赛事加载图，请扫描游戏目录")
    folder = root / "UI" / "LOADING"
    items = []
    names = set()
    try:
        if folder.resolve(strict=True) != folder:
            raise Conflict("加载图目录已重定向，请重新选择游戏目录")
        actual = [p.name.casefold() for p in folder.iterdir() if p.suffix.lower() == ".bndl"]
        for row in rows:
            task.check()
            ref = row["ref"]
            rel = row["rel"]
            if row["error"]:
                raise Conflict(f'{_STALE} · {ref} · {row["error"]}')
            if (not re.fullmatch("[0-9]{1,20}", ref) or row["key"] != "l" + ref
                    or not rel or rel.upper() != f"UI/LOADING/{ref}.BNDL"
                    or row["variant"] != "file" or not re.fullmatch("[a-f0-9]{64}", row["sha256"] or "")):
                raise Conflict(f"{_STALE} · {ref}")
            path = catalog.mapped_path(root, rel)
            stamp = catalog.stat_key(path)
            if stamp != (row["size"], row["mtime"], row["identity"]) or stamp[0] > 64 << 20:
                raise Conflict(f"{_STALE} · {ref}")
            note = json.loads(row["note"]) if row["note"] else {}
            metadata = json.loads(row["asset"])
            label = (note.get("name") or note.get("name_en") or metadata.get("name")
                     or metadata.get("name_en") or ref)
            items.append(_Entry(row["key"], ref, path, stamp, row["sha256"], " ".join(str(label).split())))
            names.add(path.name.casefold())
    except OSError as error:
        raise Conflict(f"{_STALE} · 无法读取 {Path(error.filename).name if error.filename else '资源文件'}") from error
    if len(names) != len(items) or len(actual) != len(items) or names != set(actual):
        raise Conflict(f"{_STALE} · 文件增删或编号重复")
    return items


def _read(entry: _Entry) -> bytes:
    """A cache hit never bypasses the content check, even after an in-place same-size edit."""
    try:
        with entry.path.open("rb") as f:
            data = f.read(entry.stamp[0] + 1)
        if (len(data) != entry.stamp[0] or catalog.stat_key(entry.path) != entry.stamp
                or sha256(data).hexdigest() != entry.digest or loading.inspect(data)["id"] != entry.ref):
            raise Conflict(f"{_STALE} · {entry.ref}")
        return data
    except (OSError, ValueError) as error:
        raise Conflict(f"{_STALE} · {entry.ref}") from error


def _work_folder(path: Path, game: Path) -> Path:
    path = path.absolute()
    if path.resolve() != path or path.is_relative_to(game):
        raise ValueError("缓存和导出目录不能重定向或位于游戏目录内")
    path.mkdir(exist_ok=True, parents=True)
    if path.resolve(strict=True) != path:
        raise Conflict("工作目录已被重定向")
    return path


def _features(entry: _Entry, data: bytes, cache: Path, task: Task) -> tuple[np.ndarray, bool]:
    path = cache / (entry.digest + ".rgb")
    header = _CACHE_TAG + bytes.fromhex(entry.digest)
    if not path.is_symlink() and path.is_file():
        with path.open("rb") as f:
            raw = f.read(_CACHE_LENGTH + 1)
        if (len(raw) == _CACHE_LENGTH and raw.startswith(header)
                and raw[-32:] == sha256(raw[:-32]).digest()):
            return np.frombuffer(raw[len(header):-32], np.uint8).reshape(_SHAPE), True

    with loading.preview(data, raw=True) as frame:
        features = images.descriptor(frame)
    task.check()
    payload = header + features.tobytes()
    try:
        # Exclusive creation also protects an unrelated or damaged file in this slot.
        with path.open("xb") as out:
            out.write(payload + sha256(payload).digest())
    except FileExistsError:
        pass
    return features, False


def _process(items: list[_Entry], task: Task, operation, action: str):
    def work(entry):
        task.check()
        data = _read(entry)
        task.check()
        return operation(entry, data)

    executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="loading")
    try:
        for i, result in enumerate(executor.map(work, items)):
            task.check()
            task.update(.04 + .82 * (i+1)/len(items), f"{action} {i+1} / {len(items)} · {items[i].ref}")
            yield i, result
    finally:
        executor.shutdown(wait=True, cancel_futures=True)


def _views(query: Image.Image):
    """Also try the visible rectangle when outer black margins vary by capture device."""
    yield query
    small = query.copy()
    small.thumbnail((384, 240), Image.Resampling.BILINEAR)
    lit = np.max(np.asarray(small), axis=2) > 16
    rows = np.flatnonzero(lit.mean(axis=1) > .13)
    cols = np.flatnonzero(lit.mean(axis=0) > .13)
    if len(rows) == 0 or len(cols) == 0:
        return
    left, right = cols[0] / small.width, (cols[-1]+1) / small.width
    top, bottom = rows[0] / small.height, (rows[-1]+1) / small.height
    if not (.45 <= right-left <= 1. and .4 <= bottom-top <= 1.) or (right-left)*(bottom-top) > .97:
        return
    box = (round(left*query.width), round(top*query.height), round(right*query.width), round(bottom*query.height))
    yield query.crop(box)


def _center_crop(query: Image.Image, references: dict[str, np.ndarray]) -> list[dict]:
    """Project an aspect-preserving centre crop back onto the original game canvas."""
    h, w = _SHAPE[:2]
    relative = query.width / query.height * h / w
    if not .43 <= min(relative, 1/relative) <= .97:
        return []
    # A screenshot may have lost pixels on either axis. Exclude two resampling
    # edges and fill missing pixels with the visible mean of each image. Their
    # zero centred luminance cannot manufacture correlation from two black bars.
    rows, cols = np.ogrid[:h, :w]
    visible = ((np.abs(cols - (w-1)/2) < w/2 * min(1., relative) - 1)
               & (np.abs(rows - (h-1)/2) < h/2 * min(1., 1/relative) - 1))
    clear = visible.copy()
    for _, x1, y1, x2, y2 in images.SAFE_GUIDES:
        clear[max(0, int(y1*h)-1):int(y2*h)+2, max(0, int(x1*w)-1):int(x2*w)+2] = False
    if clear.sum() < 512:
        return []

    def project(rgb):
        result = rgb.copy()
        result[~visible] = np.rint(rgb[clear].mean(axis=0))
        return result

    padded = ImageOps.pad(query, (960, 540), method=images.FILTER)
    sample = Image.fromarray(project(images.descriptor(padded)))
    cropped = {key: project(rgb) for key, rgb in references.items()}
    return images.correlate(sample, cropped, limit=10)


def _rank(query: Image.Image, references: dict[str, np.ndarray], task: Task):
    scores = {}
    for view in _views(query):
        task.check()
        candidates = images.correlate(view, references, limit=10)
        task.check()
        candidates.extend(_center_crop(view, references))
        for row in candidates:
            key = row["id"]
            scores[key] = max(scores.get(key, 0.), round(row["similarity"] / 100., 4))
    order = sorted(scores, key=lambda key: (-scores[key], int(key[1:])))
    return [dict(key=key, score=scores[key]) for key in order[:10]]


def match(db: Database, game: Path, source: Path, cache: Path, task: Task) -> list[dict]:
    """Return at most ten visual candidates. Never promote a match to verified status."""
    task.check()
    task.update(.005, "读取截图")
    root = game.resolve(strict=True)
    items = _entries(db, root, task)
    with images.read_image(source) as original:
        original.thumbnail((1920, 1440), images.FILTER, reducing_gap=3.)
        query = original.convert("RGB")
    work = _work_folder(cache / "loading-rgb-v1", root)
    refs = {}
    hits = 0
    def identify(entry, data):
        return _features(entry, data, work, task)
    for i, (features, hit) in _process(items, task, identify, "核对画面"):
        refs[items[i].key] = features
        hits += int(hit)
    task.update(.9, "避开赛事信息、奖励和提示区域，比对候选画面")
    ranked = _rank(query, refs, task)
    if items != _entries(db, root, task):
        raise Conflict(_STALE)
    task.check()
    task.update(1., f"按相似度排列候选 · 复用 {hits} / {len(items)} 个画面特征")
    return ranked


def _font(name: str, pixels: int):
    folder = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for font in (folder/name, folder/"msyh.ttc", folder/"seguisb.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(str(font), pixels)
        except OSError:
            continue
    return ImageFont.load_default(size=pixels)


def _ellipsize(label, font, width):
    if font.getlength(label) <= width:
        return label
    left, right = 0, len(label)
    while right-left > 1:
        n = (left+right)//2
        if font.getlength(label[:n]+"…") <= width:
            left = n
        else:
            right = n
    return label[:left] + "…"


class _Sheet:
    thumb = (368, 207)
    gap = 18
    margin = 42
    top = 156
    row = 270

    def __init__(self, count: int):
        self.columns = min(8, count)
        width = self.margin * 2 + self.columns * (self.thumb[0] + self.gap) - self.gap
        height = self.top + math.ceil(count / self.columns) * self.row + self.margin - self.gap
        if width * height > images.MAX_PIXELS or height > 32768:
            raise ValueError("加载图数量超出单张总览支持范围")
        self.image = Image.new("RGB", (width, height), "#121416")
        self.draw = ImageDraw.Draw(self.image)
        self.mask = Image.new("L", self.thumb, 0)
        mask = ImageDraw.Draw(self.mask)
        mask.rounded_rectangle((0, 0, self.thumb[0]-1, self.thumb[1]+12), radius=9, fill=255)
        self.name = _font("msyh.ttc", 18)
        self.number = _font("consolab.ttf", 18)
        x = self.margin
        for n in range(3):
            a = x + n * 10
            self.draw.polygon([(a, 54), (a+7, 34), (a+14, 34), (a+7, 54)], fill="#ff873e")
        self.draw.text((x+45, 44), "HPR STUDIO", anchor="lm", fill="#f2f3f5", font=_font("seguisb.ttf", 19))
        self.draw.text((x, 95), "赛事加载图", anchor="lm", fill="#f6f7f8", font=_font("msyhbd.ttc", 36))
        self.draw.text((width-x, 95), f"{count} 张", anchor="rm", fill="#ff9a58", font=_font("msyhbd.ttc", 25))
        if self.columns >= 2:
            self.draw.text((width-x, 44), "按资源编号排列", anchor="rm", fill="#a5aab2", font=_font("msyh.ttc", 16))
        self.draw.line((x, 132, width-x, 132), "#363a3e", width=1)

    def add(self, index, entry, thumbnail):
        w, h = self.thumb
        x = self.margin + (index % self.columns) * (w + self.gap)
        y = self.top + (index // self.columns) * self.row
        self.draw.rounded_rectangle((x, y, x+w-1, y+h+44), 9, "#1f2327", "#2b3035")
        self.image.paste(thumbnail, (x, y), self.mask)
        available = w - self.number.getlength(entry.ref) - 44
        title = _ellipsize(entry.name, self.name, available)
        self.draw.text((x+13, y+h+21), title, fill="#f2f4f5", font=self.name, anchor="lm")
        self.draw.text((x+w-13, y+h+22), entry.ref, fill="#ffa263", font=self.number, anchor="rm")


def _publish(staged: Path, destination: Path):
    """Windows rename is exclusive. Preserve a competing file or directory on failure."""
    gallery = destination.with_suffix("")
    if destination.exists() or destination.is_symlink() or gallery.exists() or gallery.is_symlink():
        raise FileExistsError(str(destination))
    picture = staged / "sheet.png"
    before = catalog.stat_key(picture)
    if os.name == "nt":
        picture.rename(destination)
    else:
        os.link(picture, destination)
    try:
        (staged / "gallery").rename(gallery)
    except OSError:
        if destination.is_file() and not destination.is_symlink() and catalog.stat_key(destination) == before:
            destination.unlink()
        raise


def sheet(db: Database, game: Path, output: Path, task: Task) -> dict:
    """Export a named overview and numbered 1280×720 PNGs into a new sibling directory."""
    task.check()
    root = game.resolve(strict=True)
    if output.suffix.lower() != ".png":
        raise ValueError("总览文件请使用 .png 扩展名")
    items = _entries(db, root, task)
    output = _work_folder(output.parent, root) / output.name
    gallery = output.with_suffix("")
    if any(p.exists() or p.is_symlink() for p in (output, gallery)):
        raise FileExistsError(str(output))
    board = _Sheet(len(items))
    with TemporaryDirectory(prefix=".hpr-loading-", dir=output.parent) as tmp:
        stage = Path(tmp)
        (stage / "gallery").mkdir()

        def export(entry, data):
            with loading.preview(data, width=1280) as frame:
                task.check()
                with (stage / "gallery" / (entry.ref + ".png")).open("xb") as out:
                    frame.save(out, format="PNG", compress_level=3)
                return frame.resize(board.thumb, images.FILTER, reducing_gap=2.)

        for i, thumbnail in _process(items, task, export, "提取加载图"):
            with thumbnail:
                board.add(i, items[i], thumbnail)
        task.check()
        task.update(.9, "生成带编号与名称的预览总览")
        with (stage / "sheet.png").open("xb") as out:
            board.image.save(out, format="PNG", compress_level=4)
        if items != _entries(db, root, task):
            raise Conflict(_STALE)
        task.update(.99, "保存总览与单图")
        task.protect()
        _publish(stage, output)
    task.update(1., f"已导出 {len(items)} 张加载图")
    return dict(count=len(items), output=str(output), folder=str(gallery))
