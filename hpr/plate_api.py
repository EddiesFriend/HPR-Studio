"""Plate design and staging endpoints. Only the common approvals path writes game files."""
from __future__ import annotations

import shutil
import uuid

from . import catalog, pairing, plate
from .dashboard_api import _picture, _url
from .edits import slot
from .snapshot import digest, now
from .store import draft_revision, stamped
from .vault import HASH, require

_DESIGN = "plate_design"
_INVALID = "车牌设计数据有误"
_STALE = "共享车牌文件已变化，请重新扫描后再编辑"


def _current(install, expected, key=plate.KEY):
    require(isinstance(key, str) and key in plate.PATHS, _INVALID)
    row = install.db.file(key, "file")
    require(row["rel"].upper() == plate.PATHS[key] and not row["error"] and HASH.fullmatch(row["sha256"])
            and row["sha256"] == expected, _STALE)
    path = catalog.mapped_path(install.game, row["rel"])
    require(catalog.matches_index(path, row) and digest(path) == expected, _STALE)
    return row, path


def _record(db):
    record = db.get(_DESIGN, plate.KEY)
    if record is not None:
        require(isinstance(record, dict) and record.keys() == {"sha", "revision", "design", "updated", "wideSha"}
                and stamped({k: v for k, v in record.items() if k != "revision"})["checksum"] == record["revision"],
                _INVALID)
    return record


def handle(studio, d, task):
    task.check()
    install = studio.i
    db = install.db
    op = d.get("op")
    if op == "load":
        require(d.keys() == {"op"}, _INVALID)
        saved = _record(db)
        if saved is not None:
            plate.check_design(saved["design"], studio.media)
        return saved
    if op == "read":
        require(d.keys() <= {"op", "sha", "baseline", "key"} and "sha" in d
                and type(d.get("baseline", False)) is bool, _INVALID)
        key = d.get("key", plate.KEY)
        row, path = _current(install, d["sha"], key)
        expected = row["sha256"]
        if d.get("baseline"):
            require(install.base and not install.awaiting(row), "此车牌尚无备份")
            path, expected = install.base.verified_file(row["rel"]), row["baseline"]
        task.update(.2, "读取共享车牌")
        bundle = plate.PlateBundle(path)
        require(bundle.key == key, _STALE)
        images = {target: _url(bundle.image(target)) for target in bundle.pairs}
        task.check()
        require(studio.i is install and digest(path) == expected, _STALE)
        return dict(sha=expected, images=images)
    require(op == "save" and d.keys() - {"wideSha"} == {"op", "sha", "revision", "design"}, _INVALID)
    _current(install, d["sha"])
    design, wide = d["design"], d.get("wideSha", {})
    require(isinstance(wide, dict), _INVALID)
    if design is not None:
        plate.check_design(design, studio.media)
        targets = set(design.get("wide", plate.WIDE_KEYS)) if "eu" in design["targets"] else set()
        require(wide.keys() == targets, _STALE)
        for key, sha in wide.items():
            task.check()
            _current(install, sha, key)
    task.check()
    require(studio.i is install, _STALE)
    task.protect()
    updated = now()
    with db.transaction() as conn:
        old = _record(db)
        require(d["revision"] == (old["revision"] if old else None),
                "车牌设计草稿已变化，请重新打开设计器")
        if d["design"] is None:
            conn.execute("DELETE FROM kv WHERE section=? AND id=?", (_DESIGN, plate.KEY))
            revision = None
        else:
            doc = dict(sha=d["sha"], design=d["design"], updated=updated, wideSha=wide)
            revision = stamped(doc)["checksum"]
            db.put_in(conn, _DESIGN, plate.KEY, {**doc, "revision": revision})
    return dict(revision=revision, updated=updated)


def expand(items):
    """Expand a within-request reference. Never cache or fetch image data by path."""
    out, first, faces = [], None, {}
    for item in items:
        if isinstance(item, dict) and item.get("key") in plate.WIDE_KEYS:
            params = item.get("params")
            require(isinstance(params, dict), _INVALID)
            images = params.get("images", {})
            require(isinstance(images, dict), _INVALID)
            if "eu" in images:
                value = images["eu"]
                if value == "same":
                    require(first is not None, _INVALID)
                    item = {**item, "params": {**params, "images": {**images, "eu": first}}}
                elif isinstance(value, str) and value.startswith("same:"):
                    alias = value[5:]
                    require(alias in faces, _INVALID)
                    item = {**item, "params": {**params, "images": {**images, "eu": faces[alias]}}}
                else:
                    require(isinstance(value, str) and value.startswith("data:image/png;base64,"), _INVALID)
                    require(item["key"] not in faces, _INVALID)
                    faces[item["key"]] = value
                    if first is None:
                        first = value
        out.append(item)
    return out


def stage(studio, item, task, progress, *, cache=None):
    """One pending file includes requested targets only. All others stay byte-identical."""
    key = item.get("key")
    require(isinstance(key, str) and key in plate.PATHS and item.get("kind", "plate") == "plate"
            and item.get("variant", "file") == "file"
            and item.keys() <= {"kind", "key", "variant", "baseSha", "draftRev", "draftSha", "params"}, _INVALID)
    params = item.get("params")
    require(isinstance(params, dict) and params.keys() <= {"images", "restore"}, _INVALID)
    wide = key in plate.WIDE_KEYS
    pairs, size = (plate.WIDE_PAIRS, plate.WIDE_SIZE) if wide else (plate.PAIRS, plate.SIZE)
    images, reset = params.get("images", {}), params.get("restore", [])
    require(isinstance(images, dict) and isinstance(reset, list)
            and all(isinstance(k, str) for k in reset)
            and len(set(reset)) == len(reset) and set(reset).isdisjoint(images)
            and (images or reset) and set(reset) | images.keys() <= pairs.keys(), _INVALID)
    install = studio.i
    row, path = _current(install, item.get("baseSha"), key)
    ident = slot(key, "file")
    existing = install.db.get("draft", ident)
    revision = draft_revision(existing)
    require(item.get("draftRev") == revision, "车牌待用版本已变化，请刷新后重试")
    require(row["rel"] not in pairing.reserved(install.db), "车牌已在退出队列，请先取消排队")
    # Include the output, staging copy and compressed plate growth. Applying
    # checks additional game/backup space in the normal transaction path.
    edits = studio.changes.edits
    require(shutil.disk_usage(edits.media.work).free >= 2 * (path.stat().st_size + (1 << 20)),
            "车牌待用版本空间不足，请先释放磁盘空间")
    task.check()
    progress(.1, "核对车牌设计")
    originals = {}
    if reset:
        require(install.base and not install.awaiting(row), "此车牌尚无备份")
        originals = dict.fromkeys(reset, plate.PlateBundle(install.base.verified_file(row["rel"])))
    rendered = {target: _picture(url, size) for target, url in images.items()}
    original = plate.PlateBundle(path)
    require(original.key == key, _STALE)
    task.check()
    progress(.35, "生成车牌和各级缩略图")
    packed = original.replace(rendered, restore=originals, cache=cache)
    temp = edits.media.work / (uuid.uuid4().hex + ".bin")
    try:
        task.check()
        with temp.open("xb") as stream:
            stream.write(packed)
        progress(.85, "核对其他车辆纹理")
        info = edits.validate(row["rel"], temp, original, task)
        if install.base and not install.awaiting(row) and row["baseline"] != row["sha256"]:
            plate.validate(temp, install.base.verified_file(row["rel"]))
        task.check()
        _current(install, row["sha256"], key)
        require(studio.i is install, _STALE)
        candidate = edits.keep(temp, row, info, "车牌",
                               params={"components": sorted(images), "restored": sorted(reset)})
        return {ident: candidate}, {ident: revision}
    finally:
        temp.unlink(missing_ok=True)
