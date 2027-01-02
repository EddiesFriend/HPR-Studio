"""Read-only export of pinned HPR library versions into a fresh local directory.

Call export(studio, data, task) on the serialized jobs lane. No caller-supplied
paths, output names or executable formats are accepted. No files are served over
HTTP, and a successful batch only becomes visible after its final verification.
"""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
import time
import uuid

from PIL import Image

from . import catalog, category_icon, decals, loading, video
from .edits import slot
from .store import check_draft
from .installation import safe_dir
from .snapshot import now
from .tasks import Task
from .vault import CATEGORY, HASH, RESOURCE, Conflict, require

_KIT = {
    "decal": ("png", "D.png", "D.dds", "M.png", "M.dds", "I.png", "I.dds",
              "CAT.png", "CAT.dds", "source"),
    "loading": ("png", "raw.png", "dds", "source"),
    "video": ("source",),
    "dashboard": ("png",),
    "plate": ("png",),
}
_ORIGINS = {"current", "baseline", "stock", "draft", "history", "scheme"}
_SIZES = (0, 128, 256, 512, 1024, 2048, 4096)
_BLOCK = 4 << 20
_REIMPORT = {
    "decal": "重新编辑图案可选透明合成 PNG。D 是颜色，M 的绿色通道控制透明度，I 和 CAT 是图标。"
             "单通道和图标文件仅供独立处理。要保留 TEX 包的完整内容，导回同一目标的 BIN。",
    "loading": "重新编辑加载图请用 16∶9 PNG。raw.png 与 DDS 保留方形纹理，直接按显示比例导入会变形。"
               "要保留完整资源，导回同编号 BNDL。",
    "plate": "预览图仅供参考。传递可编辑车牌请使用创意分享。",
    "dashboard": "使用仪表盘设计器导入单个组件的 PNG。整表预览图仅供参考。",
    "video": "BIK 是所选版本的完整文件。导回时请核对视频编号与普通或 4K 目录。",
}
_ICON_HINT = "该历史项仅含选择页图标。PNG 与 DDS 供查看和编辑，恢复单个图标请在工作室的修改记录中操作。"


def _hash(value):
    require(isinstance(value, str) and HASH.fullmatch(value), "素材校验值不完整，请刷新后重试")
    return value


def _parse(data):
    require(isinstance(data, dict) and data.keys() <= {"items", "format", "size"}, "导出参数无效")
    items, fmt, size = data.get("items"), data.get("format", "kit"), data.get("size", 0)
    require(isinstance(items, list) and 1 <= len(items) <= 2500, "请选择 1 到 2500 个素材版本")
    require(isinstance(fmt, str) and type(size) is int and size in _SIZES and (not size or fmt == "png"),
            "只有合成 PNG 可以指定导出长边")
    selected, seen = [], set()
    for row in items:
        require(isinstance(row, dict) and row.keys() <= {"key", "variant", "from", "id", "sha", "draftRev", "component"},
                "请使用素材库中的版本，不能指定其他文件")
        key, variant, origin = row.get("key"), row.get("variant", "file"), row.get("from", "current")
        require(isinstance(key, str) and re.fullmatch(r"(?:[dlvh][0-9]{1,10}|p(?:[1-9]|1[0-7]))", key)
                and isinstance(variant, str) and isinstance(origin, str) and origin in _ORIGINS,
                "请指定有效的图案、加载图或菜单视频")
        token = slot(key, variant)
        ref = row.get("id")
        if origin in ("history", "scheme"):
            require(isinstance(ref, str) and re.fullmatch("[a-f0-9]{32}", ref), "请选择有效的历史记录或方案")
        else:
            require(ref is None, "选择的版本不使用记录编号")
        if "sha" in row:
            _hash(row["sha"])
        if "draftRev" in row:
            require(origin == "draft", "仅待用版本需要验证编辑记录")
            _hash(row["draftRev"])
        if "component" in row:
            require(key.startswith("h") and isinstance(row["component"], str)
                    and re.fullmatch("[a-zA-Z][a-zA-Z0-9]{0,40}", row["component"]), "请选择可编辑的仪表盘组件")
        ident = (token, origin, ref, row.get("component"))
        require(ident not in seen, "选择中存在重复的素材版本")
        seen.add(ident)
        kind = {"d": "decal", "l": "loading", "v": "video", "h": "dashboard","p":"plate"}[key[0]]
        require(fmt == "kit" or fmt in _KIT[kind], "所选格式不适用于全部素材，请按类型导出或选择完整套件")
        selected.append({**row, "variant": variant, "from": origin})
    return selected, fmt, size


def _stat(path: Path, directory=False):
    """Reject junctions, symbolic links and multi-linked regular files."""
    meta = path.lstat()
    valid = stat.S_ISDIR(meta.st_mode) if directory else stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1
    require(valid and not getattr(meta, "st_file_attributes", 0) & 1024
            and path.resolve(strict=True) == path, "不支持重定向、链接或异常的导出路径")
    return meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns


def _folder(install):
    root, data = install.root, install.data
    workspace = root / "workspace"
    game_id = sha256(str(install.game).casefold().encode("utf-8")).hexdigest()[:24]
    require(data in (workspace, workspace / "installs" / game_id)
            and not data.is_relative_to(install.game) and not install.game.is_relative_to(data / "exports")
            and not data.is_relative_to(root / "backup"), "导出位置必须在独立工作区")
    _stat(data, True)
    folder = safe_dir(data, "exports")
    require(folder == data / "exports", "无法在当前安装对应的工作区导出")
    _stat(folder, True)
    return folder


def _anchor(install):
    require(not install.version_changed, "安装版本有变化，请先重新检查游戏目录")
    report = install.db.get("system", "scan", {})
    require(report.get("game") and Path(report["game"]) == install.game
            and report.get("schema") == catalog.FILE_SCHEMA, "素材索引已切换，请刷新后重试")
    anchor = install.db.get("system", "anchor", {}).get("id", "")
    if install.base:
        require(install.vault and install.vault.base is install.base and install.base.game == install.game
                and anchor == install.base.seal["manifest_sha256"],
                "接管前备份或所属安装目录有变化")
        install.vault.check_version()
    else:
        require(not anchor, "接管前备份已离线，请先核对所属安装目录")
    require(anchor == report.get("seal", ""), "索引所属的备份有变化，请重新扫描")
    return anchor


def _entry(install, spec, row):
    token = slot(row["key"], row["variant"])
    if spec["from"] == "draft":
        entry = install.db.get("draft", token)
        check_draft(spec,entry)
        require(isinstance(entry, dict) and entry.get("expected") == row["sha256"],
                "待应用目标有变，请重新准备该图案或素材")
    elif spec["from"] == "scheme":
        scheme = install.db.get("scheme", spec["id"])
        require(isinstance(scheme, dict) and scheme.get("id") == spec["id"]
                and isinstance(scheme.get("items"), dict), "该方案已不存在")
        entry = scheme["items"].get(token)
    else:
        return None
    require(isinstance(entry, dict) and all(entry.get(k) == row[k] for k in ("key", "variant", "rel")),
            "该版本与目标不匹配")
    require(entry.get("baseline") == row["baseline"]
            or (not entry.get("baseline") and entry.get("expected") == row["baseline"]),
            "素材属于其他接管版本，请重新选择")
    if entry.get("categorySha"):
        rel = entry.get("category")
        require(row["key"].startswith("d") and isinstance(rel,str) and CATEGORY.fullmatch(rel),
                "保存的分类版本无效")
        if install.base and (not install.base.demand or rel in install.base.files):
            anchor = install.base.files.get(rel,{}).get("sha256")
        else:
            anchor = install.db.file(catalog.identity(rel)[3],"file")["sha256"]
        require(_hash(entry.get("categoryBaseline")) == anchor, "选择页图标属于其他接管版本，请重新选择")
    _hash(entry.get("sha256"))
    return entry


def _history(i, spec):
    require(i.base and i.vault, "未找到此游戏对应的历史记录")
    job = i.vault._read_job(spec["id"])
    require(job["state"] == "committed" and job.get("seal") == i.base.seal["manifest_sha256"],
            "历史记录不属于当前备份或尚未提交")
    return job


def _resolve(studio, install, spec):
    row = install.db.file(spec["key"], spec["variant"])
    rel = row["rel"]
    require(RESOURCE.fullmatch(rel) and len(rel) <= 90, "该资源不能单独导出")
    kind, _, variant, key = catalog.identity(rel)
    require(key == spec["key"] and variant == spec["variant"], "素材索引与目标不匹配")
    origin = spec["from"]
    entry = _entry(install, spec, row)
    if origin == "history" and kind == "decal":
        job = _history(install, spec)
        if not any(item["rel"] == rel for item in job["items"]):
            # No TEX changed in this transaction. A verified baseline TEX is
            # only an identity template, never an exported historical texture.
            require(rel in install.base.files and row["baseline"] == install.base.files[rel]["sha256"],
                    "历史图标缺少可核对的图案编号")
            return kind, row, install.base.verified_file(rel), _hash(row["baseline"]), None, True
    resolved, source, value = studio.resolve(spec)
    value = _hash(value)
    require(resolved == kind and spec.get("sha", value) == value, "所选版本已变化，请刷新")
    saved = install.data / "edits" / (value + Path(rel).suffix.lower())
    if origin == "current":
        paths = [install.game / rel]
        require(row["sha256"] == value, "当前版本已改变")
    elif origin in ("baseline", "stock"):
        require(install.base, "缺少已通过核验的接管前版本")
        paths = [install.base.asset_path(rel)]
        if origin == "stock":
            paths.append(saved)
        else:
            require(value == row["baseline"], "接管版本不匹配")
    elif origin == "history":
        paths = [install.vault.previous_path(rel,value)]
    else:
        paths = [saved]
        require(value == entry["sha256"], "已保存的版本有变化")
    require(source in paths, "版本路径与索引不匹配")
    _stat(source)
    return kind, row, source, value, entry, False


def _category_ref(i, spec, row, entry, icon_id):
    """Find this exact version's physical category page, never substitute its TEX I."""
    table = i.db.rows("SELECT info FROM assets WHERE key=?", (row["key"],))
    name = json.loads(table[0][0]).get("meta", {}).get("cat_file") if table else None
    if not name:
        return None
    require(isinstance(name, str) and len(name) <= 64, "选择页图标元数据无效")
    rel = "DECALLIBRARY/" + name
    require(CATEGORY.fullmatch(rel), "选择页图标元数据无效")
    origin = spec["from"]
    if origin == "current":
        f = i.db.file(catalog.identity(rel)[3], "file")
        p = catalog.mapped_path(i.game, rel)
        require(f["rel"] == rel and catalog.matches_index(p,f),
                "选择页图标已变化，请重新扫描")
        value = f["sha256"]
    elif origin in ("draft", "scheme"):
        require(entry.get("category", rel) == rel and entry.get("iconId", icon_id) == icon_id,
                "保存的分类与图案不一致")
        if not entry.get("categorySha"):
            return None
        require(entry.get("category") == rel and entry.get("iconId") == icon_id,
                "保存的版本缺少对应图标编号")
        value = _hash(entry["categorySha"])
        p = i.data / "edits" / (value + ".bin")
    elif origin == "history":
        job = _history(i, spec)
        # Changing a different sticker on a shared page never entitles a
        # selection to obtain an unrecorded icon from that same transaction.
        owners = [s for s in job["context"].get("sources", [])
                  if s.get("from") == "icons" and s.get("variant") == "file"
                  and isinstance(s.get("owners"), list) and spec["key"] in s["owners"]]
        if not owners:
            return None
        require(len(owners) == 1 and owners[0].get("key") == catalog.identity(rel)[3],
                "历史图标与所选分类不匹配")
        previous = i.vault.previous(spec["id"], rel)
        require(icon_id in previous.icon_ids, "历史记录未授权导出所选图标")
        value = _hash(previous.output)
        p = previous.source
        require(p == i.vault.previous_path(rel,value), "历史图标路径与索引不匹配")
    else:
        if not i.base or rel not in i.base.files:
            return None
        p = i.base.asset_path(rel)
        value = i.base.files[rel]["sha256"]
        if origin == "stock" and i.stock.matches(rel, p) is not True:
            return None
    return rel, p, _hash(value)


def _read(path, value, limit):
    before = _stat(path)
    require(before[2] <= limit, "资源包超过已支持的大小")
    with path.open("rb") as f:
        raw = f.read(before[2]+1)
    require(_stat(path) == before and len(raw) == before[2] and sha256(raw).hexdigest() == value,
            "资源内容已变化，请刷新后再导出")
    return raw


def _png(img, size=0):
    if size and size != max(img.size):
        w, h = (max(1, round(n*size/max(img.size))) for n in img.size)
        img = img.resize((w, h), Image.Resampling.LANCZOS, reducing_gap=2.0)
    with BytesIO() as stream:
        img.save(stream, format="PNG", compress_level=3)
        return stream.getvalue()


def _render(kind, raw, fmt, size, info, category):
    if fmt == "source":
        return raw
    if kind == "loading":
        if fmt == "dds":
            return loading.export_dds(raw)
        return _png(loading.preview(raw, width=info["width"], raw=fmt == "raw.png"), size)
    if fmt == "png":
        return _png(decals.preview(raw), size)
    role, ext = fmt.split(".")
    if role == "CAT":
        return category_icon.export(category, icon_id=info["resource_ids"]["I"], fmt=ext)
    return category_icon.export(raw, role, fmt=ext)


def _artifact_name(rel, fmt, cat):
    stem = Path(rel).stem
    if fmt == "source":
        return Path(rel).name
    if fmt.startswith("CAT."):
        return f"{Path(cat['rel']).stem}-{cat['iconId']}.{fmt[4:]}"
    return stem + ("." if fmt in ("png", "dds") else "-") + fmt


class _Batch:
    """Private staging. Remove only files we created if cancellation wins."""
    def __init__(self, root, task):
        self.root = root
        self.path = root / (".pending-" + uuid.uuid4().hex)
        self.task = task
        self.dirs = {root: _stat(root, True)[:2]}
        self.files = {}
        self.sources = {}
        self.pins = []

    def mkdir(self, path):
        self.check_dir(path.parent)
        path.mkdir()
        self.dirs[path] = _stat(path, True)[:2]

    def check_dir(self, path):
        require(_stat(path, True)[:2] == self.dirs[path], "导出目录在处理期间发生变化")

    def observe(self, path):
        identity = _stat(path)
        require(self.sources.setdefault(path, identity) == identity, "素材在导出期间发生变化")

    def pin(self, install, spec, row, entry, icon_id, cat):
        if spec["from"] == "history":
            self.observe(install.vault.journal(spec["id"]))
        self.pins.append((spec, row, entry, icon_id, cat))

    def verify_versions(self, install):
        for spec, row, entry, icon_id, cat in self.pins:
            self.task.check()
            require(install.db.file(spec["key"], spec["variant"]) == row
                    and _entry(install, spec, row) == entry,
                    "导出期间素材版本发生变化，请重新选择")
            if spec["from"] == "current":
                require(catalog.matches_index(catalog.mapped_path(install.game,row["rel"]),row),
                        "导出期间当前素材发生变化，请重新扫描")
            if icon_id is not None:
                require(_category_ref(install, spec, row, entry, icon_id) == cat,
                        "导出期间选择页图标版本发生变化，请重新选择")

    def write(self, path, content, expected=None, progress=None):
        self.task.check()
        self.check_dir(path.parent)
        total = len(content) if isinstance(content, bytes) else self.sources[content][2]
        check = sha256()
        with path.open("xb") as out:
            # The temporary pathname must remain bound to this newly created file.
            self.files[path] = _stat(path)
            if isinstance(content, bytes):
                out.write(content)
                check.update(content)
            else:
                with content.open("rb") as src:
                    while part := src.read(_BLOCK):
                        self.task.check()
                        out.write(part)
                        check.update(part)
                        progress(.68 * out.tell() / max(1, total))
            require(out.tell() == total, "导出期间文件大小发生变化")
        value = check.hexdigest()
        require(expected is None or value == expected, "所选原文件内容已变化，请重新扫描")
        after = _stat(path)
        require(after[:2] == self.files[path][:2] and after[2] == total, "导出目标已变化")
        self.files[path] = after
        verify = sha256()
        with path.open("rb") as stream:
            while part := stream.read(_BLOCK):
                self.task.check()
                verify.update(part)
                if progress:
                    progress(.68 + .32 * stream.tell() / max(1, total))
        require(verify.hexdigest() == value and _stat(path) == after, "写入后的文件未通过校验")
        return dict(file=path.relative_to(self.path).as_posix(), bytes=total, sha256=value)

    def publish(self):
        for directory in self.dirs:
            self.check_dir(directory)
        for path, key in (*self.sources.items(), *self.files.items()):
            self.task.check()
            require(_stat(path) == key, "导出期间素材或临时文件有变化，请重试")
        owned = set(self.dirs) | set(self.files)
        for directory in self.dirs:
            if directory != self.root:
                self.task.check()
                require(all(p in owned for p in directory.iterdir()), "导出目录内出现其他文件")
        destination = self.root / ("HPR-" + time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:12])
        require(not os.path.lexists(destination), "导出位置冲突，请重试")
        self.task.protect()
        self.path.rename(destination)
        return destination

    def discard(self):
        for path, key in self.files.items():
            try:
                if _stat(path)[:2] == key[:2]:
                    path.unlink()
            except (OSError, Conflict):
                pass
        for directory, key in reversed(self.dirs.items()):
            try:
                if directory != self.root and _stat(directory, True)[:2] == key:
                    directory.rmdir()
            except (OSError, Conflict):
                pass


def _collect(studio, install, spec, fmt, size, batch, number, count):
    task = batch.task
    task.check()
    require(studio.i is install, "游戏安装已切换，请重新选择素材")
    kind, row, path, value, entry, icon_only = _resolve(studio, install, spec)
    batch.observe(path)
    rel = row["rel"]
    folder = batch.path / f"{number:04d}-{row['key']}-{row['variant']}-{spec['from']}"
    formats = _KIT[kind] if fmt == "kit" else (fmt,)
    if icon_only:
        formats = tuple(f for f in formats if f.startswith("CAT."))
        require(formats, "该记录只更改了选择页图标，请选择 CAT 图标格式")
    source = dict(rel=rel, key=row["key"], variant=row["variant"], origin=spec["from"],
                  sha256=value, kind=kind, files=[])
    if spec.get("id"):
        source["id"] = spec["id"]
    category, info, raw, ref, icon_id = None, None, None, None, None
    if kind == "video":
        with path.open("rb") as f:
            require(f.read(4) in (b"BIKi", b"KB2j"), "视频不是受支持的游戏 BIK 文件")
        info = video.probe(path)
        require(info["codec"] in ("BIKi", "KB2j"), "所选文件不是可识别的游戏视频")
    elif kind == "loading":
        raw = _read(path, value, 64 << 20)
        info = loading.inspect(raw)
        require(info["id"] == row["key"][1:], "加载图内部编号与选择不一致")
    elif kind == "plate":
        from . import plate
        picture = plate.preview(_read(path, value, 32 << 20))
        component = ""
        info = dict(width=picture.width, height=picture.height)
    elif kind == "dashboard":
        from . import dashboard, dashboard_font
        raw = _read(path, value, 32 << 20)
        component = spec.get("component", "")
        from . import hud
        require(not component or component in dashboard.metadata(raw) or component in hud.metadata(raw), "请选择可编辑的仪表盘组件")
        picture = dashboard.preview(raw, component, fonts=None if component else dashboard_font.from_game(install.game))
        source["component"] = component
        info = dict(width=picture.width, height=picture.height)
    else:
        raw = _read(path, value, 32 << 20)
        info = decals.inspect(raw)
        require(info["kind"] == "TEX", "所选文件不是车辆图案")
        ids = info["resource_ids"]
        require(Path(rel).name.upper() == f"TEX_{ids['D']}_{ids['M']}_DL.BIN", "图案内外编号不一致")
        if any(f.startswith("CAT.") for f in formats):
            icon_id = ids["I"]
            ref = _category_ref(install, spec, row, entry, icon_id)
            if ref is None:
                require(not icon_only, "该历史记录中没有所选图案或其图标")
                require(fmt == "kit", "该版本未记录对应 CAT。可单独导出 TEX 内的 I 图标。")
                source["note"] = "该版本未保留可核对的 CAT，套件仅附 TEX 内的 I 图标。"
                formats = tuple(f for f in formats if not f.startswith("CAT."))
            else:
                cat_rel, p, cat_sha = ref
                batch.observe(p)
                category = _read(p, cat_sha, 32 << 20)
                icon = decals._parse(raw).by_role("I")
                page = decals._parse(category)
                matches = [item for item in page.items if item.resource_id == icon.resource_id
                           and item.uri == icon.uri and item.rid == icon.rid]
                require(page.kind == "CAT" and len(matches) == 1, "分类包未找到与当前图案精确对应的图标")
                if entry is not None:
                    require(category_icon.slot_hashes(category,[icon_id])[icon_id] == entry.get("categoryFingerprint"),
                            "已保存的选择页图标与该版本不一致")
                source["category"] = dict(rel=cat_rel, sha256=cat_sha, iconId=icon_id)
                if icon_only:
                    require(spec.get("sha", cat_sha) == cat_sha, "历史图标版本有变化，请刷新")
                    source.update(rel=cat_rel, sha256=cat_sha, role="CAT", target=rel, iconOnly=True,
                                  note="该记录只更改了选择页图标，仅导出 CAT 图标，不附带图案包。")
                    info = dict(width=matches[0].width, height=matches[0].height, resource_ids=ids)
                else:
                    same = matches[0].pixels == icon.pixels
                    source["category"]["sameAsTexture"] = same
                    if not same:
                        source["note"] = "选择页 CAT 与 TEX 内的 I 图标不同，已按各自实际内容导出。"

    batch.pin(install, spec, row, entry, icon_id, ref)
    source["width"], source["height"] = info["width"], info["height"]
    batch.mkdir(folder)
    base = (number-1) / count
    for n, format_name in enumerate(formats):
        task.check()
        def progress(p):
            task.update(.01 + .95*(base + (n+p)/(count*len(formats))),
                        f"{number} / {count} · {Path(rel).name} · {format_name}")
        progress(0.)
        if kind in ("dashboard", "plate"):
            name = kind + "-" + (component or "preview") + ".png"
            data = _png(picture, size)
        else:
            name = _artifact_name(rel, format_name, source.get("category"))
            data = path if kind == "video" else _render(kind, raw, format_name, size, info, category)
        out = batch.write(folder / name, data, value if format_name == "source" else None, progress)
        source["files"].append(dict(format=format_name, **out))
        progress(1.)
    return source


def dashboard_picture(studio, component: str, image: Image.Image, task: Task):
    """Export an in-editor PNG using the same confined batch directory as the gallery."""
    require(re.fullmatch("[a-zA-Z][a-zA-Z0-9]{0,40}", component), "请选择可编辑的仪表盘组件")
    return _export(studio, [], "png", 0, task, picture=(component, image))


def export(studio, data: dict, task: Task) -> dict:
    """Export a verified, cancellable set of library selections and a JSON manifest.

    data = {items: [{key, variant, from, sha?, id?}, ...], format?: "kit", size?: 0}
    size is the long side for a composite PNG only. It never changes a game bundle.
    """
    specs, fmt, size = _parse(data)
    return _export(studio, specs, fmt, size, task)


def _export(studio, specs, fmt, size, task, *, picture=None):
    task.update(.001, "核对导出选项与素材库版本")
    task.check()
    with studio.lock:
        studio.check()
        install = studio.i
    anchor = _anchor(install)
    batch = _Batch(_folder(install), task)
    items = []
    try:
        batch.mkdir(batch.path)
        if picture is not None:
            component, image = picture
            out = batch.write(batch.path / ("dashboard-" + component + ".png"), _png(image))
            items.append(dict(kind="dashboard", component=component, origin="editor", width=image.width,
                              height=image.height, files=[dict(format="png", **out)]))
        for number, spec in enumerate(specs, 1):
            items.append(_collect(studio, install, spec, fmt, size, batch, number, len(specs)))
        task.update(.97, "核对文件与版本，写入导出清单")
        task.check()
        notes = list(dict.fromkeys(row["note"] for row in items if row.get("note")))
        hints = [_REIMPORT[kind] for kind in _KIT
                 if any(row["kind"] == kind and not row.get("iconOnly") for row in items)]
        if any(row.get("iconOnly") for row in items):
            hints.append(_ICON_HINT)
        files = sum(len(item["files"]) for item in items)
        total = sum(f["bytes"] for item in items for f in item["files"])
        doc = dict(schema=1, app="HPR Studio", created=now(), format=fmt, size=size, count=len(items),
                   files=files, bytes=total, items=items, notes=notes, reimport=hints)
        batch.write(batch.path/"manifest.json", (json.dumps(doc, ensure_ascii=False, indent=2)+"\n").encode())
        require(studio.i is install and batch.root == install.data / "exports"
                and _anchor(install) == anchor, "导出期间素材库发生变化，请重试")
        batch.verify_versions(install)
        folder = batch.publish()
    except BaseException:
        batch.discard()
        raise
    task.update(1., f"已导出 {len(items)} 项素材，共 {files} 个文件")
    return dict(output=str(folder), folder=str(folder), manifest=str(folder/"manifest.json"),
                count=len(items), files=files, bytes=total, notes=notes)
