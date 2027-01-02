"""Creative sharing bridge. No operation in this module installs game files.

A portable recipe and its PNGs are kept independently of the editor's current
draft. Any requested candidate batch passes through the normal Studio stage
lane, including pairing, revision checks, review and rollback protection.
"""
from __future__ import annotations

from contextlib import ExitStack
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import uuid

from PIL import Image

from . import catalog, dashboard_api, hud, images, pairing
from . import sharing_codec as codec
from .edits import slot
from .exports import _stat, _folder
from .installation import safe_dir
from .media import _read_only, local_file
from .snapshot import digest, now
from .store import draft_revision, stamped
from .vault import HASH, require, immutable_copy

_SECTION = "shared_design"
_INVALID = "分享请求无效"
_STALE = "内容已变，请重新预览"
_SPACE = "工作区剩余空间不足"
_BLOCKED = "此方案与本机游戏资源不匹配"
_NO_ORIGIN = "请用自己的原图重新生成车贴后再分享"
_PICK = "请选择已保存设计或待用车贴"


def _temporary(work, extension, raw, stack):
    _stat(work, directory=True)
    path = work / (uuid.uuid4().hex + extension)
    with path.open("xb") as stream:
        stack.callback(path.unlink, missing_ok=True)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    require(digest(path) == sha256(raw).hexdigest(), _STALE)
    return path


def _object(media, data, kind):
    """Content hashes and file extensions come only from validated bytes."""
    folder = safe_dir(media.data, "shared-files" if kind == "pack" else "dashboard-art")
    _stat(folder, directory=True)
    key = sha256(data).hexdigest()
    dest = folder / (key + (".hprpack" if kind == "pack" else ""))
    require(dest.resolve() == dest, _STALE)
    if not dest.exists():
        with ExitStack() as stack:
            immutable_copy(_temporary(media.work, ".part", data, stack), dest, key)
    _stat(dest)
    require(digest(dest) == key, _STALE)
    return key


def retain_decal(media, image):
    """Persist only the visible user canvas. No original paths, game or CAT bytes."""
    return "art:" + _object(media, codec.png(image), "art")


def _decal_options(db):
    out = {}
    def include(source_id, entry):
        key = entry.get("key")
        if (not isinstance(key, str) or not key.startswith("d") or not entry.get("artwork")
                or entry.get("origin") != "edit" or entry.get("params",{}).get("passthrough")):
            return
        rev = draft_revision(entry)
        token = f"{source_id}.{key}.{rev}"
        out[token] = entry
    for entry in db.entries("draft").values():
        include("draft", entry)
    # An applied edit may no longer have a pending entry. Only a canvas
    # retained by this workspace for the exact currently indexed TEX qualifies.
    for row in db.rows("""
        SELECT k.data,f.key,f.sha256,f.rel FROM files f JOIN kv k
          ON k.id=f.key||'.file.'||f.sha256 AND k.section='shared_decal'
        WHERE f.variant='file' AND f.key LIKE 'd%' AND coalesce(f.error,'')=''
    """):
        entry = json.loads(row["data"])
        if all(entry.get(field)==row[field] for field in ("key","sha256","rel")):
            include("current", entry)
    for uid, scheme in db.entries("scheme").items():
        if not scheme.get("hidden"):
            for entry in scheme["items"].values():
                include(uid, entry)
    return out


_UNDO = "shared_undo"
_LOCKED = "待用版本、方案或游戏已变。已应用的操作请从修改记录撤销"


def _can_revert(db, receipt):
    """Never roll back an intervening edit, queued operation or applied batch."""
    if not receipt or receipt != stamped(receipt):
        return False
    if any(db.get(_SECTION,k) != row for k, row in receipt["records"].items()):
        return False
    if any(draft_revision(db.get("scheme",k)) != rev for k, rev in receipt["schemes"].items()):
        return False
    reserved = pairing.reserved(db)
    for slot_id, rev in receipt["drafts"].items():
        row = db.get("draft",slot_id)
        if not row or draft_revision(row) != rev or row["rel"] in reserved or row.get("category") in reserved:
            return False
    return True


def _undo(studio, request, task):
    db = studio.i.db
    task.protect()
    with db.transaction() as conn:
        receipt = db.get(_UNDO, "last")
        require(receipt and request.get("ticket") == receipt["checksum"] and _can_revert(db,receipt), _LOCKED)
        old = db.get("scheme",receipt["backup"])["items"] if receipt["backup"] else {}
        for k in receipt["drafts"]:
            if k in old:
                studio.changes.edits.open(old[k], deep=True)
                db.put_in(conn,"draft",k,old[k])
            else:
                conn.execute("DELETE FROM kv WHERE section='draft' AND id=?", (k,))
        for k in receipt["schemes"]:
            conn.execute("DELETE FROM kv WHERE section='scheme' AND id=?", (k,))
        if receipt["added"]:
            conn.execute("DELETE FROM kv WHERE section=? AND id=?",(_SECTION,receipt["id"]))
        if receipt["renamed"]:
            previous = receipt["renamed"]
            db.put_in(conn,_SECTION,previous["id"],previous)
        conn.execute("DELETE FROM kv WHERE section=? AND id='last'",(_UNDO,))
    studio.touch()
    return dict(removed=receipt["added"], restored=len(old))


def _catalog(studio):
    db = studio.i.db
    hud = [{"key": key, "revision": d["revision"], "updated": d["updated"]}
           for key, d in db.entries("dashboard_design").items() if d and d.get("design")]
    plate = db.get("plate_design", "p1")
    return dict(hud=hud, plate={k: plate[k] for k in ("updated", "revision")} if plate else None,
                decals=[dict(token=key, key=e["key"], updated=e["updated"])
                        for key, e in _decal_options(db).items()],
                saved=list(db.entries(_SECTION).values()), undo=_receipt(db))


def _hud_scope(db, focus, design):
    from .dashboard_style import READOUTS
    from .vault import DASHBOARD_KEYS
    asked = focus["keys"]
    require(type(asked) is list and all(k in DASHBOARD_KEYS.values() for k in asked)
            and 0 < len(set(asked)) == len(asked), _INVALID)
    parts = {"needle" if k in READOUTS else k for k in codec.affected(design)}
    found, keys = set(), []
    for key in asked:
        row = db.file(key, "file")
        names = row["info"].get("components", ())
        if row["error"] or not names:
            continue
        matching = parts.intersection(names)
        if matching:
            found.update(matching)
            keys.append(key)
    require(found == parts, "当前范围不含部分组件，请选择全部适用场景")
    return keys


def _receipt(db):
    old = db.get(_UNDO,"last")
    if _can_revert(db, old):
        return dict(id=old["id"],ticket=old["checksum"],added=old["added"],count=len(old["drafts"]))
    return None


def _gather(studio, request, task):
    """Export an allow-list of editable fields and user-selected input pixels."""
    require(type(request) is dict and request.keys() == {
        "name", "author", "description", "hud", "plate", "decals"}, _INVALID)
    db = studio.i.db
    parts, art, cache = {}, {}, {}
    author, description = request["author"], request["description"]
    budget = [0, 0]

    def share(ref, *, decal=False):
        require(type(ref) is str, _INVALID)
        if ref in cache:
            return cache[ref]
        task.check()
        if ref.startswith("art:"):
            source = dashboard_api._art_file(studio.media, ref)
            _stat(source)
            with _read_only(source):
                require(digest(source) == ref[4:], _STALE)
                if decal:
                    payload = source.read_bytes()
                else:
                    with images.read_image(source) as pic:
                        payload = codec.png(pic)
        else:
            with dashboard_api._picture(ref) as pic:
                payload = codec.png(pic)
        key = sha256(payload).hexdigest()
        if key not in art:
            meta = codec._meta(payload)
            budget[0] += len(payload)
            budget[1] += meta["width"] * meta["height"]
            codec.check(len(art) < codec.MAX_IMAGES and budget[0] <= codec.MAX_BYTES
                        and budget[1] <= codec.TOTAL_PIXELS, codec._SIZE)
            art[key] = payload
        cache[ref] = "art:" + key
        return cache[ref]

    focus = request["hud"]
    if focus is not None:
        require(type(focus) is dict and focus.keys() == {"key", "revision", "keys"}, _INVALID)
        record = dashboard_api.load(studio, {"key": focus["key"]}, task)
        require(record and record["revision"] == focus["revision"], _STALE)
        design = deepcopy(record["design"])
        refs = set()
        allowed = codec.equipment(design, focus["keys"])
        for part, layer in list(design["layers"].items()):
            # A remote design must not request a restore from the recipient's
            # own backups. Disabled images never leave the sender's library.
            require(not layer.get("restore"),
                    "请先移除仅本机有效的恢复操作")
            if part in hud.ICONS and part not in allowed:
                # Prune before gathering PNGs. A saved draft may contain both
                # teams or private art left over after switching back to text.
                del design["layers"][part]
                continue
            if "source" in layer:
                if layer.get("off") or layer.get("hidden"):
                    del layer["source"]
                else:
                    refs.add(str(layer["source"]))
        design["sources"] = {n: share(design["sources"][n]) for n in sorted(refs)}
        numbers = design["layers"].get("numbers", {})
        if numbers.get("blend") and (not design["layers"].get("face", {}).get("source")
                                      or numbers.get("hidden") or numbers.get("source")):
            numbers["blend"] = False
        parts["hud"] = dict(key=focus["key"], keys=_hud_scope(db, focus, design), design=design)
    if request["plate"] is not None:
        from . import plate_api
        record = plate_api.handle(studio, {"op": "load"}, task)
        require(record and record["revision"] == request["plate"], _STALE)
        plate = deepcopy(record["design"])
        for options in plate["targets"].values():
            if options.get("off"):
                options.pop("source", None)
            elif "source" in options:
                options["source"] = share(options["source"])
        parts["plate"] = plate
    tokens = request["decals"]
    require(type(tokens) is list and len(tokens) <= codec.MAX_IMAGES, _INVALID)
    if tokens:
        available = _decal_options(db)
        decals = []
        for token in tokens:
            require(type(token) is str and token in available, _NO_ORIGIN)
            row = available[token]
            if token.startswith("current."):
                path = catalog.mapped_path(studio.i.game,row["rel"])
                require(digest(path)==row["sha256"],_STALE)
            else:
                studio.changes.edits.open(row, deep=True)
            params = row["params"]
            decals.append(dict(key=row["key"], source=share(row["artwork"], decal=True),
                               icon=params.get("icon") is True, picker=bool(row.get("category")),
                               compensate=params.get("compensate") is True))
        parts["decals"] = decals
    require(parts, _PICK)
    raw, manifest = codec.create(request["name"], author, description, parts, art)
    return raw, manifest, art


def _path(studio, request):
    if request.keys() == {"path"}:
        path = local_file(request["path"], {".hprpack"})
        require(path == Path(request["path"]), _INVALID)
        return path
    require(request.keys() == {"id"} and isinstance(request["id"], str), _INVALID)
    entry = studio.i.db.get(_SECTION, request["id"])
    require(entry and HASH.fullmatch(entry["sha"]), _STALE)
    return studio.media.data / "shared-files" / (entry["sha"] + ".hprpack")


def _read(studio, request, task):
    require(type(request) is dict, _INVALID)
    path = _path(studio, request)
    _stat(path)
    with _read_only(path):
        require(path.stat().st_size <= codec.MAX_BYTES, codec._SIZE)
        with path.open("rb") as stream:
            raw = stream.read(codec.MAX_BYTES + 1)
    if "id" in request:
        require(sha256(raw).hexdigest() == studio.i.db.get(_SECTION, request["id"])["sha"], _STALE)
    manifest, art = codec.decode(raw, task.check)
    return raw, manifest, art


def _plate_targets(design):
    """Resolve the exact set of local files behind each shared design."""
    normal = design["targets"].keys() - {"eu"}
    targets = {"p1": normal} if normal else {}
    if "eu" in design["targets"]:
        from .plate import WIDE_KEYS
        targets.update({k: {"eu"} for k in design.get("wide", WIDE_KEYS)})
    return targets


def _inventory(studio, manifest):
    """Resolve each target locally. No game path or baseline is read from the file."""
    db = studio.i.db
    parts = manifest["designs"]
    keys = set()
    assets = db.assets() if any(d["picker"] for d in parts.get("decals", ())) else {}
    if "hud" in parts:
        keys.update(parts["hud"]["keys"])
        keys.add(parts["hud"]["key"])
    if "plate" in parts:
        keys.update(_plate_targets(parts["plate"]))
    for decal in parts.get("decals", ()):
        key = decal["key"]
        row = db.file(key, "file")
        meta = manifest["images"][codec.ref(decal["source"])]
        require(row["info"]["width"] == meta["width"] and row["info"]["height"] == meta["height"], _BLOCKED)
        if decal["picker"]:
            pairing.binding(row, assets, db)
        keys.add(key)
    pinned = {}
    for key in sorted(keys):
        file = db.file(key, "file")
        require(not file["error"] and HASH.fullmatch(file["sha256"]), _BLOCKED)
        pinned[key] = dict(sha=file["sha256"], draft=draft_revision(db.get("draft", slot(key, "file"))))
    return pinned


def _space(studio, pins, length):
    # Actual HUD and plate streams are compressed after composition. Include
    # temporary inputs, possible growth and one extra staging copy of the
    # largest file. Final backups and transactions are checked at review.
    sizes = []
    for key in pins:
        current = studio.i.db.file(key,"file")["size"]
        growth = (4 if key.startswith("h") else 1) << 20
        sizes.append(current + growth)
    return len(sizes) * 4096 + sum(sizes) + max(sizes) + 3 * length


def _preview(studio, package, task):
    raw, manifest, art = package
    pins = _inventory(studio, manifest)
    urls = {}
    try:
        for key, data in art.items():
            task.check()
            with Image.open(BytesIO(data), formats=("PNG",)) as image:
                poster = studio.media.poster("picture", None, key, 32768, picture=image, stop=task.cancelled)
                urls["art:" + key] = studio.media.ticket(poster)
        task.check()
        return dict(manifest=manifest, bytes=len(raw), sha=sha256(raw).hexdigest(), urls=urls, pins=pins,
                    free=shutil.disk_usage(studio.media.data).free, estimate=_space(studio,pins,len(raw)))
    except BaseException:
        for url in urls.values():
            studio.media.unpin(url)
        raise


def _export(studio, data, raw, manifest, task):
    require(data.get("rights") is True, "请确认拥有素材的分享权利")
    folder = _folder(studio.i)
    require(len(raw) * 2 < shutil.disk_usage(folder).free, _SPACE)
    # No author-supplied name is ever interpreted as part of a path.
    dest = folder / ("HPR-" + manifest["kind"] + "-" + uuid.uuid4().hex[:12] + ".hprpack")
    with ExitStack() as stack:
        temp = _temporary(folder, ".part", raw, stack)
        task.protect()
        require(not dest.exists() and dest.resolve() == dest and not dest.is_symlink(), _STALE)
        temp.rename(dest)
    return dict(path=str(dest), sha=sha256(raw).hexdigest(), bytes=len(raw))


def _new_name(base, used):
    name = base
    n = 1
    while name.casefold() in used:
        n += 1
        suffix = f" ({n})"
        name = base[:72-len(suffix)] + suffix
    return name


def _publish(studio, manifest, raw, existing, replace, task, *, items=None, pins=None):
    db = studio.i.db
    original = db.entries(_SECTION)
    name = manifest["name"].strip()
    used = {r["name"].casefold(): k for k, r in original.items()}
    item_id = existing or uuid.uuid4().hex
    conflict = used.get(name.casefold())
    if existing:
        require(existing in original and not replace, _STALE)
        name = original[existing]["name"]
    elif replace:
        require(type(replace) is dict and replace.keys() == {"id", "sha"}
                and conflict and replace["id"] == conflict and original[conflict]["sha"] == replace["sha"], _STALE)
    else:
        name = _new_name(name, used)
    require(2 * len(raw) < shutil.disk_usage(studio.media.data).free, _SPACE)
    identity = sha256(raw).hexdigest()
    record = dict(id=item_id, sha=identity, name=name, updated=now(),
                  kind=manifest["kind"], bytes=len(raw), author=manifest["author"])
    protected = {}
    if items is not None:
        for key, pin in pins.items():
            if pin["draft"]:
                old = db.get("draft", slot(key, "file"))
                require(draft_revision(old) == pin["draft"], _STALE)
                protected[slot(key, "file")] = old

    def publish(conn, changed):
        # One commit with staged candidates. Existing entries remain available
        # even on explicit name replacement and draft replacement.
        require(db.entries(_SECTION) == original, _STALE)
        before = original[conflict] if replace else None
        if replace:
            old = original[conflict]
            db.put_in(conn, _SECTION, conflict, {**old, "name": _new_name(name, used)})
        if not existing:
            db.put_in(conn, _SECTION, item_id, record)
        prior = {k: v for k, v in protected.items() if k in changed}
        backups = None
        schemes = {}
        if prior:
            backups = uid = uuid.uuid4().hex
            db.put_in(conn, "scheme", uid, dict(id=uid, name=("↶ " + name)[:72], description="",
                                                updated=now(), items=prior))
            schemes[uid] = draft_revision(db.get("scheme",uid))
        if changed:
            uid = uuid.uuid4().hex
            db.put_in(conn, "scheme", uid, dict(id=uid, name=name, description=manifest["description"],
                                                updated=now(), items=changed))
            schemes[uid] = draft_revision(db.get("scheme",uid))
        records = {item_id:db.get(_SECTION,item_id)}
        if replace:
            records[conflict] = db.get(_SECTION,conflict)
        db.put_in(conn,_UNDO,"last",stamped(dict(id=item_id,added=not existing,renamed=before,
                    records=records,backup=backups,schemes=schemes,
                    drafts={k:draft_revision(v) for k,v in changed.items()})))
        # Publish content only once every renderer, pin and metadata write passed.
        require(_object(studio.media, raw, "pack") == identity, _STALE)

    if items is not None:
        result = studio.stage(items, task, publish=publish)
    else:
        task.protect()
        with db.transaction() as conn:
            publish(conn, {})
        studio.touch()
        result = {}
    return dict(id=item_id, name=name, **result)


def _stage_items(studio, package, request, task, stack):
    _, manifest, art = package
    pins = _inventory(studio, manifest)
    require(pins == request.get("pins"), _STALE)
    require(_space(studio,pins,len(package[0])) < shutil.disk_usage(studio.media.data).free, _SPACE)
    require(request.get("replaceDrafts") is True or not any(p["draft"] for p in pins.values()),
            "请确认替换已有待用版本")
    designs = manifest["designs"]
    expected = set()
    if "hud" in designs:
        expected.add(designs["hud"]["key"])
    plates = _plate_targets(designs["plate"]) if "plate" in designs else {}
    expected.update(plates)
    # The archive does not accept ready-to-write requests. Only the local
    # renderer supplies PNGs; normal dashboard/plate gates still check them.
    items = request.get("items")
    require(type(items) is list and len(items) == len(expected)
            and all(type(x) is dict and type(x.get("key")) is str for x in items)
            and {x["key"] for x in items} == expected, _INVALID)
    for item in items:
        key, params = item["key"], item.get("params", {})
        require(type(params) is dict and type(params.get("images", {})) is dict, _INVALID)
        require(item.get("variant", "file") == "file" and item.get("baseSha") == pins[key]["sha"]
                and item.get("draftRev") == pins[key]["draft"] and not params.get("restore"), _STALE)
        if key not in plates:
            design = designs["hud"]["design"]
            require(params.get("keys") == designs["hud"]["keys"]
                    and params.get("images", {}).keys() == codec.textures(design)
                    and params.get("styles", {}) == design.get("styles", {}), _STALE)
        else:
            require(type(params.get("images")) is dict and params["images"].keys() == plates[key], _STALE)
    staged = items.copy()
    tokens = {}
    for row in designs.get("decals", ()):
        key, h = row["key"], codec.ref(row["source"])
        if h not in tokens:
            path = _temporary(studio.media.work, ".png", art[h], stack)
            tokens[h] = stack.enter_context(studio.media.scoped_picture(
                path, h, manifest["images"][h], task))
        staged.append(dict(key=key, variant="file", source=tokens[h], baseSha=pins[key]["sha"],
                           draftRev=pins[key]["draft"],
                           params={k: row[k] for k in ("icon", "picker", "compensate")}))
    return staged, pins


def handle(studio, request, task):
    """A serialized Studio job. Only explicit stage goes to the draft list."""
    studio.check()
    require(type(request) is dict, _INVALID)
    op = request.get("op")
    if op == "catalog":
        return _catalog(studio)
    if op == "undo":
        return _undo(studio,request,task)
    require(op in ("inspect", "export", "save", "stage", "edit"), _INVALID)
    task.update(.01, "检查方案文件")
    source = request.get("source")
    require(type(source) is dict, _INVALID)
    if source.keys() == {"selection"}:
        require(op in ("inspect", "export"), _INVALID)
        package = _gather(studio, source["selection"], task)
    else:
        package = _read(studio, source, task)
    task.check()
    raw, manifest, art = package
    if op == "inspect":
        return _preview(studio, package, task)
    require(sha256(raw).hexdigest() == request.get("sha"), _STALE)
    if op == "export":
        return _export(studio, request, raw, manifest, task)
    if op == "edit":
        require("id" in source and request.get("part") in ("hud", "plate", "decal"), _INVALID)
        part = request["part"]
        if part == "decal":
            decal = next((d for d in manifest["designs"].get("decals", ()) if d["key"] == request.get("key")), None)
            require(decal, _INVALID)
            data = art[codec.ref(decal["source"])]
            dest = safe_dir(studio.media.data, "shared-files") / (sha256(data).hexdigest() + ".png")
            require(dest.resolve() == dest, _STALE)
            with ExitStack() as stack:
                immutable_copy(_temporary(studio.media.work, ".part", data, stack), dest, sha256(data).hexdigest())
            _stat(dest)
            return dict(path=str(dest))
        require(part in manifest["designs"], _INVALID)
        design = manifest["designs"][part]
        refs = codec._hud(design) if part == "hud" else codec._plate(design)
        for key in refs:
            task.check()
            require(_object(studio.media, art[key], "art") == key, _STALE)
        return design
    require("id" not in source or op == "stage", _INVALID)
    _inventory(studio, manifest)
    with ExitStack() as stack:
        items = pins = None
        if op == "stage":
            items, pins = _stage_items(studio, package, request, task, stack)
        return _publish(studio, manifest, raw, source.get("id"), request.get("replace"), task,
                        items=items, pins=pins)
