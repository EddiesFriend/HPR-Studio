"""Offline integration tests. No Studio launch, live workspace or installation writes."""
from __future__ import annotations

from concurrent.futures import CancelledError
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
import tempfile
import threading

from PIL import Image
import pytest

from hpr import catalog, category_icon, decals, edits, exports, loading, media, pairing, store
from hpr.changes import Changes
from hpr.library import Studio
from hpr.snapshot import GAME_EXE, Snapshot, digest, make_snapshot
from hpr.stock import Stock
from hpr.tasks import Task
from hpr.vault import Change, Conflict, Vault

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "backup/2027-01-01/game"
DEFS = ROOT / "RESOURCE_MAP"
TEX = "DECALLIBRARY/TEX_1286748_1286749_DL.BIN"
CAT = "DECALLIBRARY/CAT_10_0_UI.BIN"
LOAD = "UI/LOADING/1259204.BNDL"
NORMAL = "UI/MOVIES/1254907.BIK"
UHD = "UI/MOVIES_4K/1254907.BIK"
D = dict(key="d1286748", variant="file")
L = dict(key="l1259204", variant="file")
V = dict(key="v1254907", variant="std")
K = dict(key="v1254907", variant="4k")
SCHEME = "81" * 16
SECRET = "personal-notes.txt"


def task():
    return Task("导出测试", "export")


@pytest.fixture(scope="module")
def studio():
    if not all((SOURCE/r).is_file() for r in (TEX, LOAD, NORMAL, UHD, CAT)):
        pytest.skip("Requires local read-only takeover fixtures")
    tmp = ROOT / "tmp"
    tmp.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="qa-export-", dir=tmp) as scratch:
        root = Path(scratch)
        game, data, baseline = root/"source", root/"workspace", root/"backup"/"private"
        for rel in (TEX, CAT, LOAD, NORMAL, UHD):
            dst = game / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / rel, dst)
        # Only a harmless byte sequence for the isolated snapshot's version guard.
        # Official resource matching independently reads the real sealed copy.
        (game / GAME_EXE).write_bytes(b"export test fixture only")
        (game / SECRET).write_bytes(b"never export this")
        make_snapshot(baseline, {"game":game})
        base = Snapshot(baseline)
        db = store.Database(data/"index.sqlite3")
        try:
            db.put("system", "anchor", dict(id=base.seal["manifest_sha256"]))
            storehouse = Vault(base, game, data)
            isolated = SimpleNamespace(root=root, data=data, db=db, game=game, defs=DEFS, base=base,
                                       vault=storehouse, version_changed=False, stock=Stock(DEFS, SOURCE))
            ui = Studio.__new__(Studio)
            ui.ready, ui.lock, ui.i = True, threading.RLock(), isolated
            ui.media = media.Media(ROOT, data)
            compiler = edits.Edits(data, ui.media)
            ui.changes = Changes(isolated, compiler)
            catalog.scan(db, game, base, DEFS, task())
            # Make a real isolated journal in which a TEX and its shared CAT changed.
            tex = root/"first.bin"
            cat = root/"page.bin"
            picture = Image.open(ROOT/"evidence/decals/marker.png").convert("RGBA")
            tex.write_bytes(decals.replace(game/TEX, picture, update_icon=True))
            cat.write_bytes(category_icon.sync(game/CAT, [tex]))
            ownership = {"from":"icons", "key":catalog.identity(CAT)[3], "variant":"file", "owners":[D["key"]]}
            journal = storehouse.commit([
                Change(TEX, tex, digest(game/TEX), digest(tex)),
                Change(CAT, cat, digest(game/CAT), digest(cat), icon_ids=(1286792,))
            ], "本地隔离测试", compiler.validate, hot=True,
                context={"sources":[{**D,"from":"draft"}, ownership]})
            isolated.tid = journal["id"]
            # A page-only edit has no historical TEX. Also produce a valid
            # unowned journal, which must not expose other slots on the page.
            page_before = base.verified_file(CAT)
            page_job = storehouse.commit([
                Change(CAT, page_before, digest(game/CAT), digest(page_before), icon_ids=(1286792,))
            ], "隔离历史图标", compiler.validate, hot=True, context={"sources":[ownership]})
            isolated.icon_tid = page_job["id"]
            other_job = storehouse.commit([
                Change(CAT, cat, digest(game/CAT), digest(cat), icon_ids=(1286792,))
            ], "隔离未授权图标", compiler.validate, hot=True, context={"sources":[]})
            isolated.other_tid = other_job["id"]
            catalog.scan(db, game, base, DEFS, task())
            row = db.file(D["key"], "file")
            key = edits.slot(row["key"], row["variant"])
            draft = root/"changed.bin"
            draft.write_bytes(decals.replace(game/TEX, picture.transpose(Image.Transpose.FLIP_TOP_BOTTOM),
                                             update_icon=True))
            result = compiler.keep(draft, row, decals.inspect(draft), "自定义图案")
            db.put("draft", key, {**result, "category":CAT})
            saved = compiler.keep(game/TEX, row, decals.inspect(game/TEX), "已保存图案", origin="current")
            pairing.bind_version(isolated,compiler,db.assets(),row,saved,current=True)
            db.put("scheme", SCHEME, dict(id=SCHEME, items={key:saved}))
            before = {r: digest(game/r) for r in (TEX, CAT, LOAD, NORMAL, UHD, SECRET, GAME_EXE)}
            yield ui
            assert before == {r: digest(game/r) for r in before}
            base.check_seal()
            assert all(digest(base.path/"game"/r) == f["sha256"] for r, f in base.files.items())
        finally:
            db.close()


def collect(studio, items, fmt="kit", **extra):
    t = task()
    result = exports.export(studio, dict(items=items, format=fmt, **extra), t)
    folder = Path(result["folder"])
    assert folder.parent == studio.i.data/"exports"
    assert result["output"] == str(folder)
    assert Path(result["manifest"]) == folder/"manifest.json"
    metadata = Path(result["manifest"]).read_text("utf8")
    assert SECRET not in metadata and str(studio.i.root) not in metadata
    doc = json.loads(metadata)
    assert doc["app"] == "HPR Studio" and result["count"] == doc["count"] == len(items)
    files = [f for row in doc["items"] for f in row["files"]]
    assert len(files) == result["files"] == doc["files"]
    assert result["bytes"] == sum(f["bytes"] for f in files)
    assert t.progress == 1 and not t.cancellable
    for f in files:
        dest = folder / f["file"]
        assert dest.resolve().is_relative_to(folder) and dest.stat().st_size == f["bytes"]
        assert digest(dest) == f["sha256"]
    return folder, doc["items"]


def artifacts(folder, row):
    return {r["format"]:folder/r["file"] for r in row["files"]}


def refresh_restored(studio, rel):
    """Writing back identical bytes cannot reset NTFS ChangeTime in this shared fixture."""
    before=studio.i.db.file(catalog.identity(rel)[3],"file")
    row,=studio.changes.refresh([rel])
    assert row["sha256"]==before["sha256"] and catalog.matches_index(studio.i.game/rel,row)


def descendants(studio):
    return set((studio.i.data/"exports").glob("**/*"))


def test_mixed_versions_kit_roundtrips_native_pixels(studio):
    folder, rows = collect(studio, [D, L, V, K])
    assert [len(e["files"]) for e in rows] == [10, 4, 1, 1]
    game = studio.i.game
    for row, rel in zip(rows, [TEX, LOAD, NORMAL, UHD], strict=True):
        files = artifacts(folder, row)
        assert row["sha256"] == digest(game / rel) == digest(files["source"])
        assert files["source"].name == Path(rel).name
    assert rows[2]["sha256"] != rows[3]["sha256"]
    assert rows[0]["category"]["sameAsTexture"] and rows[0]["category"]["iconId"] == 1286792
    tex = artifacts(folder, rows[0])
    assert tex["I.dds"].read_bytes() == tex["CAT.dds"].read_bytes()
    assert tex["I.png"].read_bytes() == tex["CAT.png"].read_bytes()
    for role in "DMI":
        for ext in ("png", "dds"):
            assert tex[f"{role}.{ext}"].read_bytes() == category_icon.export(game/TEX, role, fmt=ext)
    with Image.open(tex["png"]) as rgba:
        assert rgba.mode == "RGBA" and rgba.tobytes() == decals.preview(game/TEX).tobytes()
    files = artifacts(folder, rows[1])
    details = loading.inspect(game/LOAD)
    raw = (game/LOAD).read_bytes()
    offset = details["offset"]
    dds = files["dds"].read_bytes()
    assert dds[84:88] == b"DXT1" and dds[128:] == raw[offset:offset+details["capacity"]]
    with Image.open(files["png"]) as wide, Image.open(files["raw.png"]) as square, Image.open(files["dds"]) as gpu:
        assert wide.size == (2048, 1152) and square.size == gpu.size == (2048, 2048)
        assert wide.tobytes() == loading.preview(game/LOAD, width=2048).tobytes()
        assert gpu.convert("RGBA").tobytes() == square.tobytes() == loading.preview(game/LOAD, raw=True).tobytes()


def test_every_version_is_bound_to_its_actual_source(studio):
    items = [D, {**D, "from":"baseline"}, {**D, "from":"history", "id":studio.i.tid},
             {**D, "from":"scheme", "id":SCHEME}, {**D, "from":"draft"}, {**D, "from":"stock"}]
    folder, rows = collect(studio, items)
    assert rows[0]["sha256"] == rows[3]["sha256"] == digest(studio.i.game/TEX)
    assert rows[1]["sha256"] == rows[2]["sha256"] == rows[5]["sha256"] == digest(SOURCE/TEX)
    assert rows[0]["sha256"] != rows[1]["sha256"] != rows[4]["sha256"]
    for n in (0, 1, 2, 3):
        assert rows[n]["category"]["sameAsTexture"]
        assert artifacts(folder, rows[n])["CAT.dds"].read_bytes() == artifacts(folder, rows[n])["I.dds"].read_bytes()
    assert rows[0]["category"]["sha256"] == rows[3]["category"]["sha256"]
    assert rows[1]["category"]["sha256"] == rows[2]["category"]["sha256"]
    for n in (4, 5):
        assert "CAT" in rows[n]["note"] and "CAT.png" not in artifacts(folder, rows[n])
        with pytest.raises(Conflict):
            collect(studio, [items[n]], "CAT.png")


@pytest.mark.parametrize("fmt", ["D.png","D.dds","M.png","M.dds","I.png","I.dds","CAT.png","CAT.dds","source","png"])
def test_selected_channel_returns_only_requested_file(studio, fmt):
    p, items = collect(studio, [D], fmt)
    assert list(artifacts(p, items[0])) == [fmt]


@pytest.mark.parametrize("size", (128,256,512,1024,2048,4096))
def test_optional_long_side_resizes_only_exported_picture(studio, size):
    p, rows = collect(studio, [L], "png", size=size)
    with Image.open(artifacts(p, rows[0])["png"]) as picture:
        assert picture.size == (size, size * 9 // 16)


def test_requested_sha_pins_existing_version_and_each_export_is_unique(studio):
    prior = {**D, "sha":digest(studio.i.game/TEX)}
    one, _ = collect(studio, [prior], "source")
    two, _ = collect(studio, [prior], "source")
    assert one != two and (one/"manifest.json").is_file()


@pytest.mark.parametrize("request_data", [
    {}, [], {"items":[]}, {"items":[D,D]}, {"items":[D]*2501}, {"items":[D], "path":"C:/anything"},
    {"items":[{**D, "path":"../outside"}]}, {"items":[{**D, "variant":"std"}]},
    {"items":[{"key":"../../game"}]}, {"items":[{"key":"aCAT_10_0_UI"}]}, {"items":[{"key":"d0001"}]},
    {"items":[{"key":None}]}, {"items":[{"key":"d١"}]}, {"items":[{"key":"d1286748\0BIN"}]},
    {"items":[{"key":"d1286748", "from":"input"}]}, {"items":[{**D,"from":"history","id":"../bad"}]},
    {"items":[{**D,"from":"scheme","id":"0"*32}]}, {"items":[{**D,"from":"scheme","id":False}]},
    {"items":[{**D,"from":"draft","id":"0"*32}]}, {"items":[{**D,"sha":"0"*64}]},
    {"items":[{**D,"sha":None}]}, {"items":[{**D,"sha":"C:/file"}]},
    {"items":[{**D,"from":[]}]}, {"items":[None]}, {"items":[L],"format":"D.png"},
    {"items":[D],"format":"dds"}, {"items":[D],"format":"raw.png"}, {"items":[V],"format":"png"},
    {"items":[D, L],"format":"CAT.png"}, {"items":[D],"format":"../output.txt"},
    {"items":[D],"format":"png","size":127}, {"items":[D],"format":"png","size":True},
    {"items":[D],"format":"png","size":4096.0}, {"items":[L],"format":"source","size":128},
])
def test_reject_invalid_selectors_and_mixed_formats(studio, request_data):
    before = descendants(studio)
    with pytest.raises((ValueError, Conflict)):
        exports.export(studio, request_data, task())
    assert descendants(studio) == before


def test_stale_file_with_preserved_stat_is_rejected(studio):
    target = studio.i.game / LOAD
    orig, st = target.read_bytes(), target.stat()
    change = orig[:4097] + bytes([orig[4097]^1]) + orig[4098:]
    before = descendants(studio)
    try:
        target.write_bytes(change)
        os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))
        with pytest.raises(Conflict):
            collect(studio, [D,L], "source")
    finally:
        target.write_bytes(orig)
        os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))
        refresh_restored(studio,LOAD)
    assert descendants(studio) == before


def test_interrupted_video_keeps_other_exports(studio):
    before = descendants(studio)
    t = task()
    update = t.update
    def interrupt(p, message):
        update(p, message)
        if p > .12:
            t.cancel()
    t.update = interrupt
    with pytest.raises(CancelledError):
        exports.export(studio, dict(items=[K], format="source"), t)
    assert t.cancelled() and t.progress < 1
    assert descendants(studio) == before


def test_version_changed_and_incompatible_saved_category(studio, monkeypatch):
    before = descendants(studio)
    monkeypatch.setattr(studio.i, "version_changed", True)
    with pytest.raises(Conflict):
        collect(studio, [D])
    monkeypatch.setattr(studio.i, "version_changed", False)
    db = studio.i.db
    record = db.get("scheme", SCHEME)
    try:
        edited = db.get("scheme", SCHEME)
        edited["items"]["d1286748.file"]["category"] = "../untrusted.bin"
        db.put("scheme", SCHEME, edited)
        with pytest.raises(Conflict):
            collect(studio, [{**D, "from":"scheme","id":SCHEME}], "CAT.dds")
    finally:
        db.put("scheme", SCHEME, record)
    assert descendants(studio) == before


def test_same_inode_hardlink_cannot_be_used_as_current_game_asset(studio):
    p = studio.i.game / TEX
    link = studio.i.root / "private-link"
    os.link(p, link)
    try:
        with pytest.raises(Conflict):
            collect(studio, [D], "source")
    finally:
        link.unlink()
        refresh_restored(studio,TEX)


def test_reject_paths_outside_the_content_stores(studio, monkeypatch):
    other = studio.i.root / "unexpected.BIN"
    shutil.copyfile(studio.i.game/TEX, other)
    monkeypatch.setattr(studio, "resolve", lambda spec:("decal", other, digest(other)))
    with pytest.raises(Conflict):
        collect(studio, [D], "source")


def test_detect_io_failure_without_publishing_partial_directory(studio, monkeypatch):
    before = descendants(studio)
    write = exports._Batch.write
    def stop(batch, path, *args, **kwargs):
        if path.suffix==".dds":
            raise OSError(28, "test disk full")
        return write(batch, path, *args, **kwargs)
    monkeypatch.setattr(exports._Batch, "write", stop)
    with pytest.raises(OSError, match="disk full"):
        collect(studio, [D])
    assert before == descendants(studio)


def test_cancel_on_last_check(studio, monkeypatch):
    before = descendants(studio)
    t = task()
    protect = t.protect
    def cancel_before_publish():
        assert t.cancel()
        protect()
    monkeypatch.setattr(t, "protect", cancel_before_publish)
    with pytest.raises(CancelledError):
        exports.export(studio, dict(items=[D], format="source"), t)
    assert before == descendants(studio)


def test_export_bound_to_integrated_job_lane(studio, monkeypatch):
    from hpr.tasks import Jobs
    import time
    jobs = Jobs()
    monkeypatch.setattr(studio, "jobs", jobs, raising=False)
    try:
        response = studio.action("export", {"items":[D,L], "format":"source"})
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            row = studio.action("job", {"id":response["job"]})
            if row["finished"]:
                break
            time.sleep(.01)
        assert row["status"] == "done" and row["result"]["files"] == 2
        assert Path(row["result"]["manifest"]).is_file()
    finally:
        jobs.close()


def test_history_can_be_icon_only_and_does_not_fabricate_texture(studio):
    item = {**D, "from":"history", "id":studio.i.icon_tid, "sha":digest(studio.i.game/CAT)}
    folder, rows = collect(studio, [item])
    target = rows[0]
    assert target["target"] == TEX and target["rel"] == CAT and target["role"] == "CAT"
    assert target["iconOnly"] is True
    hints=json.loads((folder/"manifest.json").read_text("utf8"))["reimport"]
    assert len(hints)==1 and "仅含选择页图标" in hints[0]
    assert target["width"] == target["height"] == 128 and target["sha256"] == item["sha"]
    assert set(artifacts(folder,target)) == {"CAT.png","CAT.dds"}
    for ext in ("png","dds"):
        fmt = "CAT." + ext
        path, single = collect(studio, [item], fmt)
        expected = category_icon.export(studio.i.game/CAT, icon_id=1286792, fmt=ext)
        assert artifacts(folder,target)[fmt].read_bytes() == expected
        assert artifacts(path,single[0])[fmt].read_bytes() == expected
    for fmt in ("png", "source", "I.dds", "M.png"):
        with pytest.raises(Conflict):
            collect(studio, [item], fmt)
    with pytest.raises(Conflict):
        collect(studio, [{**item, "sha":digest(studio.i.game/TEX)}])
    with pytest.raises(Conflict):
        collect(studio, [{**item,"iconOnly":True}])


@pytest.mark.parametrize("fmt", ("kit", "CAT.dds", "CAT.png", "source"))
def test_history_without_owner_cannot_access_shared_page(studio, fmt):
    before = descendants(studio)
    with pytest.raises(Conflict):
        collect(studio, [{**D, "from":"history", "id":studio.i.other_tid}], fmt)
    assert descendants(studio) == before


def test_history_with_other_slot_in_icon_ids_is_rejected(studio, monkeypatch):
    from dataclasses import replace
    before = descendants(studio)
    previous = studio.i.vault.previous
    def other_icon(tid, rel):
        result = previous(tid, rel)
        return replace(result, icon_ids=(1286789,)) if rel == CAT else result
    monkeypatch.setattr(studio.i.vault, "previous", other_icon)
    with pytest.raises(Conflict):
        collect(studio, [{**D, "from":"history", "id":studio.i.tid}], "CAT.png")
    assert descendants(studio) == before


def test_historical_texture_without_registered_page_omits_cat(studio, monkeypatch):
    journal = studio.i.vault._read_job
    def without_owner(tid):
        doc = journal(tid)
        doc["context"]["sources"] = [{**D, "from":"draft"}]
        return doc
    monkeypatch.setattr(studio.i.vault,"_read_job",without_owner)
    folder, rows = collect(studio, [{**D, "from":"history", "id":studio.i.tid}])
    files = artifacts(folder, rows[0])
    assert "CAT.png" not in files and "CAT.dds" not in files
    assert "I.png" in files and "CAT" in rows[0]["note"]


def test_bound_draft_uses_projected_page_not_active_icons(studio):
    db = studio.i.db
    token = edits.slot(D["key"], "file")
    original = db.get("draft",token)
    changed = {**original, "params":{"icon":True}}
    pairing.bind_version(studio.i, studio.changes.edits, db.assets(), db.file(D["key"],"file"), changed)
    try:
        db.put("draft",token,changed)
        base, rows = collect(studio,[{**D, "from":"draft"}])
        files = artifacts(base,rows[0])
        assert rows[0]["category"]["sha256"] == changed["categorySha"]
        assert files["CAT.dds"].read_bytes() == files["I.dds"].read_bytes()
        assert files["CAT.png"].read_bytes() != category_icon.export(studio.i.game/CAT, icon_id=1286792)
        db.put("draft",token,{**changed,"iconId":1286789})
        with pytest.raises(Conflict):
            collect(studio,[{**D, "from":"draft"}], "CAT.png")
    finally:
        db.put("draft",token,original)


def test_scheme_reports_mismatch_instead_of_substituting_its_tex_i(studio):
    db = studio.i.db
    original = db.get("scheme", SCHEME)
    changed = db.get("scheme", SCHEME)
    baseline_cat = studio.i.base.verified_file(CAT)
    value, _ = pairing._pin(studio.changes.edits, baseline_cat.read_bytes())
    changed["items"][edits.slot(D["key"],"file")].update(
        categorySha=value,categoryFingerprint=category_icon.slot_hashes(baseline_cat,[1286792])[1286792])
    try:
        db.put("scheme",SCHEME,changed)
        base, rows = collect(studio,[{**D, "from":"scheme", "id":SCHEME}])
        files = artifacts(base,rows[0])
        assert not rows[0]["category"]["sameAsTexture"] and "不同" in rows[0]["note"]
        assert files["CAT.dds"].read_bytes() == category_icon.export(baseline_cat, icon_id=1286792,fmt="dds")
        assert files["CAT.dds"].read_bytes() != files["I.dds"].read_bytes()
    finally:
        db.put("scheme",SCHEME,original)


@pytest.mark.parametrize("kind", ("draft","scheme","source"))
def test_change_between_collection_and_publish_prevents_export(studio,kind):
    key = edits.slot(D["key"],"file") if kind=="draft" else SCHEME
    db = studio.i.db
    tex = studio.i.game / TEX
    old = tex.stat()
    before = descendants(studio)
    if kind=="source":
        selection = D
    else:
        original = db.get(kind,key)
        selection = {**D,"from":kind}
        if kind=="scheme":
            selection.update(id=SCHEME)
    t = task()
    update = t.update
    def mutate(progress,detail):
        update(progress,detail)
        if progress == .97:
            if kind=="source":
                os.utime(tex,ns=(old.st_atime_ns, old.st_mtime_ns-10_000_000))
            else:
                db.remove(kind,key)
    t.update=mutate
    try:
        with pytest.raises(Conflict):
            exports.export(studio, dict(items=[selection,L],format="source"),t)
    finally:
        if kind=="source":
            os.utime(tex,ns=(old.st_atime_ns, old.st_mtime_ns))
            refresh_restored(studio,TEX)
        else:
            db.put(kind,key,original)
    assert descendants(studio)==before


@pytest.mark.parametrize("field,fmt",[("categoryBaseline","kit"),("categoryBaseline","source"),
                                      ("categoryFingerprint","CAT.dds")])
def test_other_category_version_fails_without_partial_export(studio,field,fmt):
    db=studio.i.db
    original=db.get("scheme",SCHEME)
    changed=db.get("scheme",SCHEME)
    changed["items"][edits.slot(D["key"],"file")][field]="0"*64
    before=descendants(studio)
    try:
        db.put("scheme",SCHEME,changed)
        with pytest.raises(Conflict):
            collect(studio,[{**D,"from":"scheme","id":SCHEME}],fmt)
    finally:
        db.put("scheme",SCHEME,original)
    assert descendants(studio)==before


@pytest.mark.parametrize("rel,fmt",[(TEX,"source"),(CAT,"CAT.png")])
def test_preserved_mtime_change_after_capture_cannot_publish_stale_export(studio,rel,fmt):
    path=studio.i.game/rel
    if not catalog.file_version(path)[1]:
        pytest.skip("No filesystem change counter")
    before=descendants(studio)
    original,stamp=path.read_bytes(),path.stat()
    t=task()
    update=t.update
    changed=[]
    def mutate(progress,detail):
        update(progress,detail)
        if progress==.97:
            path.write_bytes(original[:-1]+bytes([original[-1]^1]))
            os.utime(path,ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
            changed.append(True)
    t.update=mutate
    try:
        with pytest.raises(Conflict):
            exports.export(studio,dict(items=[D],format=fmt),t)
    finally:
        path.write_bytes(original)
        os.utime(path,ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
        refresh_restored(studio,rel)
    assert changed and descendants(studio)==before


def test_same_length_executable_change_blocks_pinned_exports(studio):
    exe = studio.i.game / GAME_EXE
    original = exe.read_bytes()
    old = exe.stat()
    try:
        exe.write_bytes(bytes([original[0]^1])+original[1:])
        os.utime(exe,ns=(old.st_atime_ns,old.st_mtime_ns))
        with pytest.raises(Conflict):
            collect(studio,[D],"source")
    finally:
        exe.write_bytes(original)
        os.utime(exe,ns=(old.st_atime_ns,old.st_mtime_ns))


def test_unexpected_workspace_destination_is_rejected(studio,monkeypatch):
    outside = studio.i.root/"unrelated"
    outside.mkdir()
    monkeypatch.setattr(exports,"safe_dir",lambda *args:outside)
    with pytest.raises(Conflict):
        collect(studio,[D],"source")
    assert not list(outside.iterdir())


def test_secondary_install_workspace_must_belong_to_the_game(studio,monkeypatch):
    workspace = studio.i.data
    expected = sha256(str(studio.i.game).casefold().encode("utf-8")).hexdigest()[:24]
    for name in ("00"*12,expected):
        path = workspace/"installs"/name
        path.mkdir(parents=True)
        monkeypatch.setattr(studio.i,"data",path)
        if name == expected:
            assert exports._folder(studio.i)==path/"exports"
        else:
            with pytest.raises(Conflict):
                exports._folder(studio.i)
            assert not list(path.iterdir())


def test_detect_unexpected_item_keep_foreign_data_during_cleanup(studio,monkeypatch):
    before = descendants(studio)
    write = exports._Batch.write
    observed = []
    def inject(batch,path,*args,**kwargs):
        result = write(batch,path,*args,**kwargs)
        if path.name=="manifest.json":
            newpath = path.parent/"foreign.txt"
            newpath.write_bytes(b"user data")
            observed.append(newpath)
        return result
    monkeypatch.setattr(exports._Batch,"write",inject)
    with pytest.raises(Conflict):
        collect(studio,[D],"source")
    assert len(observed)==1 and observed[0].read_bytes()==b"user data"
    assert descendants(studio)-before=={observed[0],observed[0].parent}
    assert observed[0].parent.name.startswith(".pending-")
    observed[0].unlink()
    observed[0].parent.rmdir()


def test_current_is_readable_before_first_takeover_but_other_versions_are_not(studio,monkeypatch):
    i = studio.i
    data = i.data
    with tempfile.TemporaryDirectory(prefix="empty-catalog-",dir=i.root) as scratch:
        db = store.Database(Path(scratch)/"private.sqlite3")
        try:
            catalog.scan(db,i.game,None,i.defs,task())
            monkeypatch.setattr(i,"base",None)
            monkeypatch.setattr(i,"vault",None)
            monkeypatch.setattr(i,"db",db)
            folder, _ = collect(studio,[D],"source")
            assert folder.parent == data/"exports"
            for origin in ("stock","baseline"):
                with pytest.raises(Conflict):
                    collect(studio,[{**D,"from":origin}],"source")
            db.put("system","anchor",{"id":"0"*64})
            with pytest.raises(Conflict):
                collect(studio,[D],"source")
        finally:
            db.close()
