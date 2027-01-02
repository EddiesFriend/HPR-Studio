"""Dashboard bridge for finished PNG layers and verified local style fields.

The editable design is local library data. It is never a path, a BNDL, or
permission to apply a change. Bundle edits start from each scene's own
indexed version and use the same immutable objects and approval lane as
all other assets.
"""
from __future__ import annotations

import base64
import binascii
from hashlib import sha256
from io import BytesIO
import math
import re
import uuid

from PIL import Image

from . import catalog, dashboard, equipment_art, hud, dashboard_font, dashboard_style, exports, pairing
from .dashboard_bundle import Bundle
from .edits import slot
from .snapshot import digest, now
from .store import draft_revision, dump, stamped
from .vault import DASHBOARD_KEYS, HASH, check_dashboard_delta, require

_DESIGN = "dashboard_design"
_LEAD = "h1"
_BAD_IMAGE = "仪表盘图片格式或尺寸不符合要求"
_INVALID = "仪表盘设计数据有误"
_STALE = "仪表盘文件已变化，请重新扫描后再编辑"
_SOURCE_KEYS = frozenset({"key", "variant", "from", "id", "sha", "draftRev"})


def _picture(url, size=None):
    """A user artwork source may be WebP. Final component pixels are PNG only."""
    require(isinstance(url, str) and len(url) <= 4 << 20, _BAD_IMAGE)
    tag, _, body = url.partition(",")
    kind = {"data:image/png;base64": "PNG", "data:image/webp;base64": "WEBP"}.get(tag)
    require(kind and (not size or kind == "PNG"), _BAD_IMAGE)
    try:
        data = base64.b64decode(body, validate=True)
        with Image.open(BytesIO(data), formats=(kind,)) as image:
            require(not getattr(image, "is_animated", False)
                    and (image.size == size if size else max(image.size) <= 2048), _BAD_IMAGE)
            return image.convert("RGBA")
    except (ValueError, binascii.Error, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError(_BAD_IMAGE) from exc


def _url(image):
    return "data:image/png;base64," + base64.b64encode(exports._png(image)).decode("ascii")


def _size(metadata, component):
    require(isinstance(component, str) and component in metadata, "请选择可编辑的仪表盘组件")
    info = metadata[component]
    return info["width"], info["height"]


def _members(install):
    rows = {}
    # Stable slot identities come only from the allow-list. An installation
    # with missing optional scenes must never acquire paths from the client.
    for row in install.db.physical().values():
        key = DASHBOARD_KEYS.get(row["rel"].upper())
        if key:
            require(key == row["key"] and row["variant"] == "file" and key not in rows, _STALE)
            rows[key] = row
    require(_LEAD in rows, "未找到可识别的仪表盘资源")
    group = stamped({k: [r["rel"], r["sha256"], r["baseline"]] for k, r in rows.items()})["checksum"]
    return rows, group


def _live(install, row):
    require(not row["error"] and HASH.fullmatch(row["sha256"]), _STALE)
    path = catalog.mapped_path(install.game, row["rel"])
    require(catalog.matches_index(path, row) and digest(path) == row["sha256"], _STALE)
    return path


def _check_styles(value):
    require(isinstance(value, dict), _INVALID)
    dashboard_style.check({k: v for k, v in value.items() if k not in hud.STYLES})
    hud.check({k: v for k, v in value.items() if k in hud.STYLES})


def read(studio, spec, task):
    """Decode one selected bundle, comparing current variants by component."""
    require(spec.keys() <= _SOURCE_KEYS and spec.get("key") in DASHBOARD_KEYS.values()
            and spec.get("variant", "file") == "file"
            and spec.get("from", "current") in ("current", "baseline", "stock", "draft", "scheme", "history"),
            "请选择有效的仪表盘版本")
    install = studio.i
    rows, group = _members(install)
    source = {**spec, "variant": "file", "from": spec.get("from", "current")}
    # Validate the selected origin including the corresponding installation,
    # baseline, previous transaction, and any caller-pinned draft revision.
    kind, row, path, value, _, _ = exports._resolve(studio, install, source)
    focus = source["key"]
    require(kind == "dashboard" and rows.get(focus) == row, _STALE)
    raw = exports._read(path, value, 32 << 20)
    task.update(.1, "读取仪表盘组件")
    original = Bundle(raw)
    images = dashboard.render_components(original)
    metadata = dashboard.metadata(original)
    styles = dashboard_style.read(original)
    style_keys = list(styles) if install.stock.build == "10351285" else []
    require(images.keys() == metadata.keys(), "仪表盘组件与映射不一致")
    supported = list(metadata)
    different = []
    reference = None
    reference_styles = {}
    if source["from"] == "current":
        # The stored target set may contain a custom dashboard on a single
        # race layout. Never imply that it is identical to the displayed one.
        pixels = {k: im.tobytes() for k, im in images.items()}
        # Some styles (equipment, patrol markers) are absent in the lead
        # race. Compare each shared layer against its first available peer.
        hud_pixels = {k: im.tobytes() for k, im in hud.render_components(original).items()}
        hud_styles = hud.styles(original)
        for n, (key, other) in enumerate(rows.items(), 1):
            task.check()
            if key == focus:
                continue
            task.update(.1 + .8*n/len(rows), "核对不同场景的仪表盘版本")
            file = catalog.mapped_path(install.game, other["rel"])
            data = Bundle(exports._read(file, other["sha256"], 32 << 20))
            parts = dashboard.render_components(data)
            other_styles = dashboard_style.read(data)
            if key == _LEAD:
                reference = parts
                reference_styles = other_styles
            related = {k: im.tobytes() for k, im in hud.render_components(data).items()}
            values = hud.styles(data)
            distinct = any(hud_pixels.setdefault(k, value) != value for k, value in related.items())
            distinct |= any(hud_styles.setdefault(k, value) != value for k, value in values.items())
            if (distinct or any(k in pixels and pixels[k] != im.tobytes() for k, im in parts.items())
                    or any(styles[k] != other_styles[k] for k in styles.keys() & other_styles.keys())):
                different.append(key)
    # Dial-only and health-only scenes need context on the design canvas.
    # Fill visual gaps from the same origin, never substitute editable pixels.
    # Drafts, history and presets can cover arbitrary subsets, so those return
    # only the actual content of the selected file.
    if focus != _LEAD and source["from"] in ("current", "baseline") and len(images) < len(dashboard.COMPONENTS):
        if source["from"] == "baseline":
            origin = "current" if install.awaiting(rows[_LEAD]) else "baseline"
            selector = {"key": _LEAD, "variant": "file", "from": origin}
            _, _, first, expected, _, _ = exports._resolve(studio, install, selector)
            data = Bundle(exports._read(first, expected, 32 << 20))
            reference = dashboard.render_components(data)
            reference_styles = dashboard_style.read(data)
        require(reference and reference.keys() == dashboard.metadata().keys(), "仪表盘组件与映射不一致")
        images = {**reference, **images}
        styles = {**reference_styles, **styles}
        metadata = dashboard.metadata()
    # A racing group does not contain every pursuit and time-trial asset.
    # Acquire each missing section from the corresponding verified scene.
    text_kinds = {}
    candidates = [focus]
    if focus == _LEAD and source["from"] in ("current", "baseline"):
        candidates.extend(k for k in rows if k != focus)
    for key in candidates:
        task.check()
        b = original
        if key != focus:
            state = source["from"]
            if state == "baseline" and install.awaiting(rows[key]):
                state = "current"
            _, _, other_file, expected, _, _ = exports._resolve(studio, install, dict(key=key, variant="file", **{"from":state}))
            b = Bundle(exports._read(other_file, expected, 32 << 20))
        available = hud.metadata(b)
        extra = available.keys() - images.keys()
        if install.stock.build != "10351285":
            extra -= hud.ICONS
        if extra:
            art = hud.render_components(b)
            for k in sorted(extra):
                metadata[k] = available[k]
                images[k] = art[k]
                supported.append(k)
        if install.stock.build == "10351285":
            for k, v in hud.styles(b).items():
                if k not in styles:
                    styles[k] = v
                    style_keys.append(k)
                    text_kinds[k] = hud.STYLES[k]
        if hud.PARTS.keys() <= images.keys() and hud.STYLES.keys() <= styles.keys():
            break
    fonts = dashboard_font.from_game(install.game) if source["from"] == "current" else None
    task.check()
    require(digest(path) == value and studio.i is install, _STALE)
    return dict(sha=value, components={k: _url(im) for k, im in images.items()},
                styles=styles, supportedStyles=style_keys,
                pictograms=equipment_art.previews(_url) if "hudWeaponText" in styles else {},
                fonts=fonts.previews(_url) if fonts else {}, fontLocale=fonts.locale if fonts else "",
                metadata=metadata, textKinds=text_kinds, supported=supported, group=group, different=different, members=len(rows))


def _art_file(media, ref):
    # A design can only name an existing content-addressed object. No file
    # paths, cache URLs, or machine-local session tokens in a saved design.
    require(isinstance(ref, str) and ref.startswith("art:") and HASH.fullmatch(ref[4:]), _BAD_IMAGE)
    path = media.data / "dashboard-art" / ref[4:]
    require(path.resolve() == path and path.is_file() and digest(path) == ref[4:],
            "仪表盘原图缺失或已改变，请重新导入")
    return path


def artwork(studio, request, task):
    from .vault import immutable_copy
    media = studio.media
    require(request.keys() in ({"source"}, {"ref"}), _INVALID)
    task.check()
    if "source" in request:
        src = media.source(request["source"])
        require(src.kind == "picture" and HASH.fullmatch(src.sha256), _BAD_IMAGE)
        folder = media.data / "dashboard-art"
        folder.mkdir(exist_ok=True)
        dest = folder / src.sha256
        require(folder == folder.resolve() and dest == dest.resolve(), _BAD_IMAGE)
        immutable_copy(src.check(), dest, src.sha256)
        ref = "art:" + src.sha256
    else:
        ref = request["ref"]
    path = _art_file(media, ref)
    task.check()
    png = media.poster("picture", path, ref[4:], 32768, stop=task.cancelled)
    task.check()
    return dict(ref=ref, url=media.ticket(png))


def _check_design(design, media=None):
    require(isinstance(design, dict) and design.keys() - {"styles"} == {"version", "layers", "sources"}
            and type(design["version"]) is int and design["version"] == 1
            and isinstance(design["layers"], dict) and isinstance(design["sources"], dict)
            and len(dump(design).encode("utf-8")) <= 4 << 20, _INVALID)
    _check_styles(design.get("styles", {}))
    layers, sources = design["layers"], design["sources"]
    text = dashboard_style.READOUTS | hud.STYLES.keys()
    require(layers.keys() <= dashboard.metadata().keys() | hud.PARTS.keys() | text
            and len(sources) <= len(layers.keys() - text), _INVALID)
    for key, url in sources.items():
        require(re.fullmatch("[1-9][0-9]{0,5}", key), _INVALID)
        if media is not None and isinstance(url, str) and url.startswith("art:"):
            _art_file(media, url)
        else:
            _picture(url).close()
    for part, options in layers.items():
        require(isinstance(options, dict) and len(options) <= 64, _INVALID)
        for key, value in options.items():
            require(re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,47}", key)
                    and key not in ("constructor", "prototype"), _INVALID)
            if key == "source":
                require(part not in text and type(value) is int and str(value) in sources,
                        _INVALID)
            elif isinstance(value, str):
                require(re.fullmatch("[a-zA-Z0-9 _#-]{0,64}", value), _INVALID)
            else:
                require(type(value) is bool or type(value) in (float, int)
                        and -1_000_000 <= value <= 1_000_000 and math.isfinite(value), _INVALID)


def load(studio, request, task):
    task.check()
    key = request.get("key", _LEAD)
    require(request.keys() <= {"key"} and key in DASHBOARD_KEYS.values(), _INVALID)
    record = studio.i.db.get(_DESIGN, key)
    if record is None:
        return None
    require(isinstance(record, dict) and record.get("revision") ==
            stamped({k: v for k, v in record.items() if k != "revision"})["checksum"], _INVALID)
    _check_design(record["design"], studio.media)
    return record


def save(studio, request, task):
    """Compare-and-swap a resumable design. Keep images out of library()."""
    key = request.get("key", _LEAD)
    require(request.keys() - {"key"} == {"sha", "group", "revision", "design"}
            and key in DASHBOARD_KEYS.values(), _INVALID)
    design = request["design"]
    if design is not None:
        _check_design(design, studio.media)
    rows, group = _members(studio.i)
    require(key in rows and request["sha"] == rows[key]["sha256"] and request["group"] == group, _STALE)
    for row in rows.values():
        task.check()
        _live(studio.i, row)
    db = studio.i.db
    updated = now()
    task.protect()
    with db.transaction() as conn:
        existing = db.get(_DESIGN, key)
        require(request["revision"] == (existing["revision"] if existing else None),
                "保存的仪表盘草稿已变化，请重新打开设计器")
        if design is None:
            conn.execute("DELETE FROM kv WHERE section=? AND id=?", (_DESIGN, key))
            revision = None
        else:
            doc = dict(sha=request["sha"], group=group, design=design, updated=updated)
            revision = stamped(doc)["checksum"]
            db.put_in(conn, _DESIGN, key, {**doc, "revision": revision})
    return dict(revision=revision, updated=updated)


def export(studio, request, task):
    """Export just the rendered component. Do not embed a bundle or design inputs."""
    require(set(request) == {"component", "image"}, _INVALID)
    key = request["component"]
    image = _picture(request["image"], _size({**dashboard.metadata(), **hud.metadata()}, key))
    return exports.dashboard_picture(studio, key, image, task)


def _candidate(studio, row, original, images, restore, styles, task):
    edits = studio.changes.edits
    temp = edits.media.work / (uuid.uuid4().hex + ".bndl")
    try:
        task.check()
        encoded = dashboard.replace(original, images, restore, styles=styles)
        if sha256(encoded).hexdigest() == row["sha256"]:
            return None
        task.check()
        with temp.open("xb") as out:
            out.write(encoded)
        info = edits.validate(row["rel"], temp, original, task)
        if studio.i.base and not studio.i.awaiting(row):
            first = studio.i.base.verified_file(row["rel"])
            if row["baseline"] != row["sha256"]:
                check_dashboard_delta(temp, first, row["rel"])
        task.check()
        return edits.keep(temp, row, info, "仪表盘",
                          params={"components": sorted(images.keys() | styles.keys()), "restored": sorted(restore)})
    finally:
        temp.unlink(missing_ok=True)


def stage(studio, item, task, progress):
    """Build one immutable version per affected bundle, no publication here."""
    focus = item.get("key")
    require(focus in DASHBOARD_KEYS.values() and item.get("variant", "file") == "file"
            and set(item) <= {"key", "variant", "baseSha", "draftRev", "draftSha", "params"}, _INVALID)
    params = item.get("params")
    require(isinstance(params, dict) and params.keys() <= {"images", "restore", "styles", "group", "revisions", "keys"}, _INVALID)
    install = studio.i
    rows, group = _members(install)
    require(focus in rows and item.get("baseSha") == rows[focus]["sha256"] and params.get("group") == group, _STALE)
    chosen = params.get("keys", list(rows) if focus == _LEAD else [focus])
    require(isinstance(chosen, list) and chosen and all(isinstance(k, str) and k in rows for k in chosen)
            and len(set(chosen)) == len(chosen), "请选择有效的仪表盘场景")
    requested, restore = params.get("images", {}), params.get("restore", [])
    styles = params.get("styles", {})
    _check_styles(styles)
    require(isinstance(requested, dict) and isinstance(restore, list)
            and all(isinstance(k, str) for k in restore)
            and len(set(restore)) == len(restore) and set(restore).isdisjoint(requested.keys() | styles.keys())
            and (requested or restore or styles), "请选择要修改或恢复的仪表盘组件")
    template = Bundle(_live(install, rows[focus]))
    metadata = dashboard.metadata(template)
    editable = dashboard_style.read(template)
    metadata.update(hud.metadata(None if focus == _LEAD else template))
    editable.update(hud.STYLES if focus == _LEAD else hud.styles(template))
    require(requested.keys() <= metadata.keys() and styles.keys() <= editable.keys()
            and set(restore) <= metadata.keys() | editable.keys(), "请选择可编辑的仪表盘组件")
    require(not (styles or set(restore) - metadata.keys() or (requested.keys() | set(restore)) & hud.ICONS) or install.stock.build == "10351285",
            "该游戏版本尚未验证仪表盘文字和配色修改")
    require(not restore or install.vault, "恢复仪表盘组件需要已核验的接管前备份")
    images = {k: _picture(url, _size(metadata, k)) for k, url in requested.items()}
    reserved = pairing.reserved(install.db)
    revisions = {k: draft_revision(install.db.get("draft", slot(k, "file"))) for k in rows}
    require(params.get("revisions") == revisions, "仪表盘待用版本已变化，请刷新后重试")
    done, pins = {}, {}
    touched = set()
    for n, (key, row) in enumerate(rows.items()):
        task.check()
        progress(.02 + .94*n/len(rows), "准备不同场景的仪表盘版本")
        path = _live(install, row)
        if key not in chosen:
            continue
        original = template if key == focus else Bundle(path)
        supported = {**dashboard.metadata(original), **hud.metadata(original)}
        texts = hud.styles(original)
        parts = {k: im for k, im in images.items() if k in supported}
        # A damage-only bundle has no readouts. In a dial containing an unknown
        # custom layout, fail rather than silently omit a requested style.
        def present(part):
            return part in texts or part in supported or (part in dashboard_style.READOUTS and "face" in supported)
        settings = {k: v for k, v in styles.items() if present(k)}
        reset = [k for k in restore if present(k)]
        if reset and install.awaiting(row):
            reset = []
        if not parts and not reset and not settings:
            continue
        require(row["rel"] not in reserved, "仪表盘已在退出队列，请先取消排队")
        backup = install.base.verified_file(row["rel"]) if reset else None
        restored = dict.fromkeys(reset, backup)
        touched.update(parts)
        touched.update(reset)
        touched.update(settings)
        entry = _candidate(studio, row, original, parts, restored, settings, task)
        if entry is None:
            # A no-op must not leave an older draft silently selected in Pending.
            require(revisions[key] is None,
                    "该场景已是目标效果，但仍有旧待用版本。请移出旧版本或取消勾选此场景。" + " · " + row["rel"])
        else:
            ident = slot(key, "file")
            done[ident], pins[ident] = entry, revisions[key]
    require(done, "所选仪表盘组件没有变化")
    require(touched == requested.keys() | styles.keys() | set(restore), "部分修改不适用于所选场景，请调整组件或扩大应用范围")
    for row in rows.values():
        task.check()
        _live(install, row)
    return done, pins

