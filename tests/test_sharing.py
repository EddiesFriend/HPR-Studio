"""Strict local recipe format and cross-workspace transfer, without live writes."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import zipfile
import zlib

from PIL import Image
import pytest

from hpr import dashboard_api, sharing, sharing_codec as fmt
from hpr.snapshot import digest
from hpr.store import draft_revision
from hpr.tasks import Task
from hpr.vault import Conflict, DASHBOARD_PATHS
from research import qa_studio_fixtures as qa
from research.qa_studio_fixtures import lab

D = "d1286748"
TEX = "DECALLIBRARY/TEX_1286748_1286749_DL.BIN"
CAT = "DECALLIBRARY/CAT_10_0_UI.BIN"
FIXTURES = Path(os.environ.get("HPR_CATEGORY_FIXTURE", qa.ROOT / "backup/2027-01-01/game"))


def payload():
    image = Image.new("RGBA", (92, 63), (68, 207, 224, 185))
    image.info["exif"] = b"private-camera-tag"
    image.info["icc_profile"] = b"private-profile"
    png = fmt.png(image)
    h = sha256(png).hexdigest()
    design = dict(version=1, layers={"face": {"source": 1, "tint": "#CCFF99"}},
                  sources={"1": "art:" + h}, styles={"gear": {"palette": "#A855F7"}})
    hud = dict(key="h1", keys=["h1"], design=design)
    return fmt.create("云端公路", "Studio", "A test", {"hud": hud}, {h: png})[0]


def remix(raw, *, manifest=None, image=None, name=None, mode=None, method=0, omit=False, duplicate=False):
    dst = BytesIO()
    with zipfile.ZipFile(BytesIO(raw)) as source, zipfile.ZipFile(dst, "w") as archive:
        document = json.loads(source.read("manifest.json"))
        if manifest:
            manifest(document)
        archive.writestr(fmt._entry("manifest.json"), fmt._json(document))
        if not omit:
            old = source.namelist()[1]
            member = fmt._entry(name or old)
            if mode is not None:
                member.external_attr = mode << 16
            data = image or source.read(old)
            archive.writestr(member, data, compress_type=method)
            if duplicate:
                archive.writestr(fmt._entry(member.filename), data)
    return dst.getvalue()


def test_format_is_deterministic_private_and_lossless():
    raw = payload()
    assert raw == payload() and not any(s in raw for s in (b"private-", b".NFS11Save", b".BIN"))
    manifest, art = fmt.decode(raw)
    assert manifest["name"] == "云端公路" and manifest["kind"] == "hud"
    assert len(art) == 1
    with Image.open(BytesIO(next(iter(art.values())))) as pic:
        assert pic.size == (92, 63) and pic.getpixel((1, 1)) == (68, 207, 224, 185) and not pic.info


@pytest.mark.parametrize("invalid", ["../files.png", r"..\files.png", "C:/private.png",
                                     "/abs.png", "art/f.png.exe", "art/../art.png",
                                     "manifest.json:other", "art/数字.png", "art/link.dll"])
def test_member_name_must_be_the_content_hash(invalid):
    with pytest.raises(ValueError):
        fmt.decode(remix(payload(), name=invalid))


@pytest.mark.parametrize("change", [
    {"mode": stat.S_IFLNK | 0o644}, {"mode": stat.S_IFDIR}, {"mode": stat.S_IFIFO},
    {"method": zipfile.ZIP_DEFLATED}, {"method": zipfile.ZIP_LZMA},
    {"omit": True}, {"image": b"changed"}, {"manifest": lambda x: x.update(version=True)},
    {"manifest": lambda x: x.update(target="OTHER")}, {"manifest": lambda x: x.update(minimum="9.9.9")},
    {"manifest": lambda x: x.update(version=2)}, {"manifest": lambda x: x.update(unknown=1)},
    {"manifest": lambda x: x.update(name="D:\\Photos")},
    {"manifest": lambda x: x.update(description="https://example.org/")},
    {"manifest": lambda x: x.update(author="\u202eexe")},
    {"manifest": lambda x: x["designs"].update(livery={"game": "private"})},
    {"manifest": lambda x: x["designs"]["hud"].update(file="bad")},
    {"manifest": lambda x: x["designs"]["hud"].update(keys=["h1","h1"])},
    {"manifest": lambda x: x["designs"]["hud"].update(keys=["aCAT_10_0_UI"])},
    {"manifest": lambda x: x["designs"]["hud"]["design"]["layers"]["face"].update(restore=True)},
    {"manifest": lambda x: x["designs"]["hud"]["design"]["layers"]["face"].update(zoom=1e12)},
    {"manifest": lambda x: x["designs"]["hud"]["design"]["layers"]["face"].update(x=True)},
    {"manifest": lambda x: x["designs"]["hud"]["design"]["layers"]["face"].update(unknown=1)},
    {"manifest": lambda x: x["designs"]["hud"]["design"]["layers"]["face"].update(source=2)},
    {"manifest": lambda x: x["designs"]["hud"]["design"]["layers"].update(__proto__={})},
    {"manifest": lambda x: x["designs"]["hud"]["design"].update(sources={"1": "data:image/png;base64,"})},
    {"manifest": lambda x: x["designs"]["hud"]["design"].update(sources={"1": "art:"+"0"*64})},
    {"manifest": lambda x: x["designs"]["hud"]["design"].update(sources={"1": "C:/pictures/files/private.jpeg"})},
    {"manifest": lambda x: x["designs"]["hud"]["design"].update(styles={"speed": {"font":"custom.ttf"}})},
    {"manifest": lambda x: next(iter(x["images"].values())).update(height=10**6)},
    {"manifest": lambda x: next(iter(x["images"].values())).update(bytes=1)},
])
def test_bad_metadata_and_assets(change):
    with pytest.raises((ValueError, Conflict)):
        fmt.decode(remix(payload(), **change))


def test_duplicate_and_hidden_members():
    with pytest.warns(UserWarning):
        raw = remix(payload(), duplicate=True)
    original = payload()
    for item in [raw, b"prefix"+original, original+b"postfix", original[:-15], b"", b"PK\x03\x04",
                 original.replace(b"manifest.json", b"manifest.jsox", 1)]:
        with pytest.raises(ValueError):
            fmt.decode(item)


def test_premature_data_and_output_limits(monkeypatch):
    raw = payload()
    for limit in ("MAX_BYTES", "MAX_IMAGES", "MAX_ART", "TOTAL_PIXELS", "MAX_PIXELS", "MAX_EDGE", "MAX_MANIFEST"):
        with monkeypatch.context() as m:
            m.setattr(fmt, limit, 0)
            with pytest.raises(ValueError):
                fmt.decode(raw)


def test_reject_extra_png_headers_overrun_and_trailing_payload_with_valid_checksums():
    image = fmt.png(Image.new("RGBA",(1, 2), "navy"))
    def chunk(name, content):
        return struct.pack(">I",len(content)) + name + content + struct.pack(">I",zlib.crc32(name+content))
    for bad in [image+b"trailing", image[:33]+chunk(b"tEXt",b"private")+image[33:],
                image[:33]+chunk(b"IDAT",zlib.compress(b"\0"*99999))+image[-12:],
                image[:33]+chunk(b"IDAT",zlib.compress(b"\0"*10)+b"hidden")+image[-12:]]:
        with pytest.raises(ValueError):
            fmt._validate_png(bad, fmt._meta(bad))


def test_decal_manifest_keys_and_dependencies():
    image = fmt.png(Image.new("RGBA",(48,64),"blue"))
    h = sha256(image).hexdigest()
    row = dict(key=D, source="art:"+h, icon=True, picker=True, compensate=True)
    for decals in ([],[row,row],[dict(row, key="aCAT_10_0_UI")],[dict(row, icon=False)],
                   [dict(row, source="art:"+"0"*64)],[dict(row, params={"passthrough":True})]):
        with pytest.raises((ValueError,Conflict)):
            fmt.create("Pack","","", {"decals":decals}, {h:image})
    raw, _ = fmt.create("Pack","","", {"decals":[row]}, {h:image})
    assert fmt.decode(raw)[0]["designs"]["decals"] == [row]


def test_damaged_pack_cannot_change_data(lab):
    studio = lab.start()
    studio.i.db.put("dashboard_design","h1",{"keep":True})
    studio.i.db.put("shared_design", "local", {"keep": True})
    file = qa.put(lab.home/"损坏.hprpack", remix(payload(),name="../output.png"))
    before = studio.i.db.entries("shared_design")
    for op in ("inspect","save","stage"):
        result = lab.run("sharing", op=op, source={"path":str(file)}, sha=digest(file), expected="failed")
        assert result["error"]
        assert studio.i.db.entries("shared_design") == before and not studio.i.db.entries("draft")
        assert studio.i.db.get("dashboard_design","h1") == {"keep":True}
        assert not (studio.media.data/"shared-files").exists()
    assert not (lab.home/"output.png").exists()


def prepare(lab, dashboard=False, plate=False):
    files = [TEX,CAT]
    if dashboard:
        files += list(DASHBOARD_PATHS)
    if plate:
        files.append("VEHICLES/VEHICLETEX.BIN")
    if any(not (FIXTURES/rel).is_file() for rel in files):
        pytest.skip("Requires local read-only HPR sample")
    for rel in files:
        qa.put(lab.game/rel,(FIXTURES/rel).read_bytes())
    shutil.copyfile(qa.ROOT/"RESOURCE_MAP/decals.json",lab.root/"RESOURCE_MAP/decals.json")
    return lab.start()


def stage_decal(lab, colour=(255,98,123,145)):
    art = lab.home/"personal-art.png"
    Image.new("RGBA",(942,451),colour).save(art)
    token = lab.run("import",path=str(art),kind="picture")
    lab.run("stage",items=[dict(key=D,source=token["id"],params={
        "icon":True,"picker":True,"compensate":True,"angle":-15,"zoom":.9})])


def selection(lab, hud=None, plate=None):
    choices = lab.run("sharing", op="catalog")
    decals = [d["token"] for d in choices["decals"] if d["token"].startswith("draft.")]
    return dict(selection=dict(name="青色雨林",author="Studio",description="Series 01",
                               hud=hud, plate=plate, decals=decals))


def make_file(lab, src):
    preview = lab.run("sharing",op="inspect",source=src)
    lab.run("sharing",op="export",source=src,sha=preview["sha"],expected="conflict")
    exported = lab.run("sharing",op="export",source=src,sha=preview["sha"],rights=True)
    file = Path(exported["path"])
    assert file.suffix == ".hprpack" and file.stat().st_size == preview["bytes"]
    assert digest(file) == exported["sha"] == preview["sha"]
    raw = file.read_bytes()
    assert not any(s in raw for s in (b"personal-art", b".NFS11Save", TEX.encode(), CAT.encode(),
                                      str(lab.home).encode(),b"index.sqlite3"))
    return file


def test_cross_workspace_decal_rollback_and_conflicts(lab,monkeypatch):
    studio = prepare(lab)
    stage_decal(lab)
    entry = studio.i.db.get("draft", D+".file")
    file = make_file(lab, selection(lab))
    path = qa.put(lab.home/"转交 中文 空格"/"收到.hprpack", file.read_bytes())
    lab.close()
    recipient = qa.Lab(lab.home/"另一工作区",monkeypatch)
    try:
        studio = prepare(recipient)
        recipient.run("backup")
        db = studio.i.db
        before = qa.hashes(recipient.game, TEX, CAT)
        src = {"path":str(path)}
        shown = recipient.run("sharing",op="inspect",source=src)
        assert not db.entries("shared_design")
        stage = dict(op="stage",source=src,pins=shown["pins"],items=[],sha=shown["sha"])
        call = recipient.run("sharing", **stage)
        assert db.get("draft", D+".file")["sha256"] == entry["sha256"]
        assert db.get("draft", D+".file")["categorySha"] == entry["categorySha"]
        assert len(db.entries("scheme")) == len(db.entries("shared_design")) == 1
        assert qa.hashes(recipient.game,TEX,CAT) == before
        recipient.run("sharing",**stage,expected="conflict")
        assert len(db.entries("shared_design")) == 1
        plan = recipient.review(D)
        tx = recipient.run("apply",id=plan["id"])
        assert digest(recipient.game/TEX) == entry["sha256"]
        choices = recipient.run("sharing",op="catalog")
        tokens = [d["token"] for d in choices["decals"] if d["token"].startswith("current.")]
        assert len(tokens)==1
        request = selection(recipient)
        request["selection"]["decals"] = tokens
        again = make_file(recipient,request)
        assert file.read_bytes() == again.read_bytes()
        undo = recipient.review(D,id=tx["id"],**{"from":"history"})
        recipient.run("apply",id=undo["id"])
        assert qa.hashes(recipient.game,TEX,CAT) == before
        assert not any(d["token"].startswith("current.") for d in recipient.run("sharing",op="catalog")["decals"])
        save = dict(op="save", source=src,sha=shown["sha"])
        second = recipient.run("sharing", **save)
        assert second["name"] == "青色雨林 (2)"
        replacement = {"id":call["id"],"sha":shown["sha"]}
        third = recipient.run("sharing", **save, replace=replacement)
        assert third["name"] == "青色雨林"
        assert db.get("shared_design",call["id"])["name"] == "青色雨林 (3)"
        recipient.run("sharing",**save,replace=replacement,expected="conflict")
        path.write_bytes(path.read_bytes()[:-1])
        recipient.run("sharing",**save,expected="failed")
        recipient.close()
        recipient.start()
        source = {"id":call["id"]}
        r = recipient.run("sharing",op="edit",source=source,sha=shown["sha"],part="decal",key=D)
        assert digest(Path(r["path"])) in shown["manifest"]["images"]
    finally:
        recipient.close()


def test_batch_failure_does_not_publish_import_or_overwrite_pending(lab, monkeypatch):
    studio = prepare(lab)
    stage_decal(lab)
    file = make_file(lab, selection(lab))
    stage_decal(lab, (37,26,120,220))
    db = studio.i.db
    old = db.entries("draft")
    source = dict(path=str(file))
    shown = lab.run("sharing",op="inspect",source=source)
    req = dict(op="stage",source=source,pins=shown["pins"],items=[],sha=shown["sha"])
    lab.run("sharing",**req,expected="conflict")
    assert db.entries("draft") == old
    original = db.put_in
    def fail(conn, section, key, value):
        if section == "scheme":
            raise ValueError("Interrupt publication")
        original(conn,section,key,value)
    with monkeypatch.context() as m:
        m.setattr(db,"put_in",fail)
        lab.run("sharing",**req,replaceDrafts=True,expected="failed")
    assert db.entries("draft") == old and not db.entries("shared_design") and not db.entries("scheme")
    assert not list((studio.media.data/"shared-files").glob("*.hprpack"))
    lab.run("sharing",**req,replaceDrafts=True)
    assert any(s["items"] == old for s in db.entries("scheme").values())


def test_collection_and_editable_plate_roundtrip(lab,monkeypatch):
    studio = prepare(lab,dashboard=True,plate=True)
    stage_decal(lab)
    data = fmt.png(Image.new("RGBA",(412, 346),(9,167,228,185)))
    art = "art:" + sharing._object(studio.media,data,"art")
    doc = dict(version=1,targets={"racer":dict(template="studio-coast",number="SKY 132",source=art),
                                  "cop":dict(template="cn-blue",number="沪A 12345",source=art,off=True)})
    version = lab.run("plate",op="save",revision=None,design=doc,
                      sha=studio.i.db.file("p1","file")["sha256"])
    rows, group = dashboard_api._members(studio.i)
    design = dict(version=1, layers={"face":{"source":1,"brightness":95},
                                      "outer":{"source":2,"off":True},"needle":{"tint":"#FA8050"}},
                  sources={"1": art, "2":dashboard_api._url(Image.new("RGBA",(4,4),"blue"))},
                  styles={"speed":{"font":"ja"},"gear":{"palette":"#A855F7"}})
    record = lab.run("dashboard_save",key="h1",sha=rows["h1"]["sha256"],group=group,revision=None,design=design)
    focus = dict(key="h1",revision=record["revision"],keys=list(rows))
    path = make_file(lab,selection(lab,hud=focus,plate=version["revision"]))
    manifest, images = fmt.decode(path.read_bytes())
    assert manifest["kind"] == "collection" and len(images) == 2
    assert "source" not in manifest["designs"]["plate"]["targets"]["cop"]
    assert manifest["designs"]["hud"]["design"]["sources"] == {"1":art}
    assert manifest["designs"]["hud"]["design"]["styles"] == design["styles"]
    assert "h14" not in manifest["designs"]["hud"]["keys"]
    # Source and destination have unrelated workspaces. Delete nothing from the sender.
    lab.close()
    client = qa.Lab(lab.home/"独立工作室 B",monkeypatch)
    try:
        target = prepare(client,dashboard=True,plate=True)
        shown = client.run("sharing",op="inspect",source={"path":str(path)})
        assert not target.i.db.entries("shared_design")
        saved = client.run("sharing",op="save",source={"path":str(path)},sha=shown["sha"])
        actual = client.run("sharing",op="edit",source={"id":saved["id"]},part="plate",sha=shown["sha"])
        assert actual["targets"]["racer"]["number"] == "SKY 132"
        assert digest(dashboard_api._art_file(target.media,art)) == art[4:]
        actual["targets"]["racer"]["number"] = "LAKE 9"
        client.run("plate",op="save",revision=None,design=actual,sha=target.i.db.file("p1","file")["sha256"])
        assert client.run("plate",op="load")["design"]["targets"]["racer"]["number"] == "LAKE 9"
        assert client.run("sharing",op="edit",source={"id":saved["id"]},part="plate",
                          sha=shown["sha"])["targets"]["racer"]["number"] == "SKY 132"
        hud = client.run("sharing",op="edit",source={"id":saved["id"]},part="hud",sha=shown["sha"])
        assert hud == manifest["designs"]["hud"]
        assert client.run("dashboard_load",key="h1") is None
    finally:
        client.close()


def test_plate_permitted_fields_only():
    template = dict(template="jp-shinagawa",number="12-34",kana="ゆ",header="品川",series="300")
    design = dict(version=1,targets={"cop":template})
    raw, manifest = fmt.create("可编辑车牌","","",{"plate":design},{})
    assert fmt.decode(raw) == (manifest,{})
    for change in (dict(template="bad"),dict(source="art:"+"1"*64),dict(source="http://test"),
                   dict(font="fake"),dict(number="A"*15),dict(zoom=900),dict(header="C:\\Pictures")):
        with pytest.raises((ValueError, Conflict)):
            fmt.create("Plate","","",{"plate":dict(version=1,targets={"cop":dict(template,**change)})},{})



def test_hud_plate_decal_combined_stage_history(lab,monkeypatch):
    """Renderer supplies local candidates. Nothing in a package is a write target."""
    from hpr import dashboard, hud, plate, stock
    # The fixture EXE is a dummy marker. Use the PC branch for UI style guards.
    monkeypatch.setattr(stock.Stock, "build", property(lambda _: "10351285"))
    monkeypatch.setattr(stock, "_EXE_SHA256", digest(lab.game/qa.EXE))
    studio = prepare(lab, dashboard=True, plate=True)
    lab.run("backup")
    rows, group = dashboard_api._members(studio.i)
    keys = ["h1", "h8"]
    originals = [TEX, CAT, plate.PATH, *(row["rel"] for row in rows.values())]
    before = qa.hashes(lab.game, *originals)
    picks = ("face","hudWeapon","hudArrow","hudBounty","hudTime","hudMirror","hudChase")
    col = "#32E9D1"
    art = fmt.png(Image.new("RGBA", (1024,1024), col))
    ref = sha256(art).hexdigest()
    designs = {
        "hud": dict(key="h1", keys=keys, design=dict(version=1, sources={},
                    layers={k:dict(tint=col) for k in picks})),
        "plate": dict(version=1,targets={"racer":{"template":"us-az","number":"HPR 132"}}),
        "decals": [dict(key=D,source="art:"+ref,icon=True,picker=True,compensate=True)]}
    raw, _ = fmt.create("海风", "", "", designs, {ref:art})
    file = qa.put(lab.home/"coast.hprpack", raw)
    source = dict(path=str(file))
    preview = lab.run("sharing", op="inspect", source=source)
    metadata = {**dashboard.metadata(), **hud.metadata()}
    def picture(size):
        return dashboard_api._url(Image.new("RGBA", size, col))
    images = {k:picture(dashboard_api._size(metadata,k)) for k in picks}
    revisions = {k:None for k in rows}
    items = [dict(key="h1",baseSha=rows["h1"]["sha256"],draftRev=None,params=dict(
        keys=keys,group=group,revisions=revisions,images=images)),
        dict(key="p1",baseSha=preview["pins"]["p1"]["sha"],draftRev=None,
             params={"images":{"racer":picture(plate.SIZE)}})]
    args = dict(op="stage",source=source,sha=preview["sha"],pins=preview["pins"],items=items)
    for bad in [[],items[:1],items*2]:
        lab.run("sharing", **{**args,"items":bad}, expected="conflict")
    for extra in [dict(keys=["h2"]),dict(restore=["face"])]:
        broken = deepcopy(args)
        broken["items"][0]["params"].update(extra)
        lab.run("sharing",**broken,expected="conflict")
    broken = deepcopy(args)
    broken["items"][1]["params"]["images"]["cop"] = picture(plate.SIZE)
    lab.run("sharing",**broken,expected="conflict")
    db = studio.i.db
    assert not db.entries("draft") and not db.entries("scheme") and not db.entries("shared_design")
    staged = lab.run("sharing",**args)
    assert set(staged["ids"]) == {"h1.file","h8.file","p1.file",D+".file"}
    assert db.entries("draft") == next(iter(db.entries("scheme").values()))["items"]
    assert qa.hashes(lab.game,*originals) == before
    ids = [*keys, "p1", D]
    plan = lab.review(*ids)
    done = lab.run("apply",id=plan["id"])
    changed = {k for k,h in qa.hashes(lab.game,*originals).items() if before[k]!=h}
    assert changed == {TEX,CAT,plate.PATH,rows["h1"]["rel"],rows["h8"]["rel"]}
    undo = lab.review(*ids,id=done["id"],**{"from":"history"})
    lab.run("apply",id=undo["id"])
    assert qa.hashes(lab.game,*originals)==before



def test_rpc_size_exception_for_locally_rendered_batches_only():
    from email.message import Message
    from types import SimpleNamespace
    import threading
    from hpr.server import Handler
    seen = []
    app = SimpleNamespace(stop=threading.Event(),action=lambda *args: seen.append(args[0]))
    origin = "http://127.0.0.1:12345"
    def post(action, op, length, items=True):
        headers = Message()
        headers["Origin"]=origin
        headers["Content-Type"]="application/json"
        headers["Content-Length"]=str(length)
        rpc = {"action":action,"data":{"op":op}}
        if items:
            rpc["data"]["items"] = [{"key":"p1"}]
        raw = json.dumps(rpc).encode("utf8")
        req = SimpleNamespace(server=SimpleNamespace(origin=origin,app=app), headers=headers,
                              route=lambda:("api",""),reply=lambda data:None,
                              rfile=BytesIO(raw.ljust(length) if length <= (16 << 20) else b""))
        Handler.post_inner(req)
    post("dashboard_save","",4<<20)
    post("sharing","stage",(4<<20)+1)
    post("stage","",16<<20)
    for action, op, size, items in [("dashboard_save","",5,True),("sharing","save",5,True),
                                     ("stage","",5,False),("sharing","stage",17,True)]:
        with pytest.raises(ValueError,match="请求大小"):
            post(action,op,size<<20,items)
    assert seen == ["dashboard_save","sharing","stage"]


def test_import_undo_preserves_older_named_copy_staged_art_and_session_tokens(lab):
    studio=prepare(lab)
    stage_decal(lab)
    source=dict(path=str(make_file(lab,selection(lab))))
    db=studio.i.db
    before=db.entries("draft")
    shown=lab.run("sharing",op="inspect",source=source)
    save=dict(op="save",source=source,sha=shown["sha"])
    first=lab.run("sharing",**save)
    ticket=lab.run("sharing",op="catalog")["undo"]["ticket"]
    lab.run("sharing",op="undo",ticket=ticket)
    assert not db.entries("shared_design")
    assert db.entries("draft")==before
    lab.run("sharing",op="undo",ticket=ticket,expected="conflict")
    first=lab.run("sharing",**save)
    original=db.entries("shared_design")
    replace={"id":first["id"],"sha":shown["sha"]}
    inputs=studio.media._inputs.copy()
    lab.run("sharing",op="stage",source=source,sha=shown["sha"],items=[],pins=shown["pins"],
            replaceDrafts=True,replace=replace)
    assert len(db.entries("scheme"))==2
    assert studio.media._inputs==inputs
    ticket=lab.run("sharing",op="catalog")["undo"]["ticket"]
    lab.run("sharing",op="undo",ticket=ticket)
    assert db.entries("draft")==before
    assert db.entries("shared_design")==original and not db.entries("scheme")
    lab.run("sharing",op="stage",source={"id":first["id"]},sha=shown["sha"],items=[],pins=shown["pins"],
            replaceDrafts=True)
    ticket=lab.run("sharing",op="catalog")["undo"]["ticket"]
    stage_decal(lab,(31,155,123,251))
    late=db.entries("draft")
    assert not lab.run("sharing",op="catalog")["undo"]
    lab.run("sharing",op="undo",ticket=ticket,expected="conflict")
    assert db.entries("draft")==late


def test_wide_plate_compatible_keys_and_single_image():
    from hpr import plate
    recipe={"template":"studio-racing","number":"EU 132"}
    doc=dict(version=1,targets={"eu":recipe},wide=["p4","p6"])
    raw,_=fmt.create("Wide","","",{"plate":doc},{})
    actual=fmt.decode(raw)[0]["designs"]["plate"]
    assert sharing._plate_targets(actual)=={"p4":{"eu"},"p6":{"eu"}}
    assert sharing._plate_targets(dict(version=1,targets={"eu":recipe,"cop":recipe}))=={
       **dict.fromkeys(plate.WIDE_KEYS,{"eu"}),"p1":{"cop"}}
    assert sharing._plate_targets(dict(version=1,targets={"racer":recipe}))=={"p1":{"racer"}}
    for invalid in ([],["p4","p4"],["p1"],["h1"],["p18"],["../files"],["p2","p7",None]):
        with pytest.raises(ValueError):
            fmt.create("Wide","","",{"plate":{**doc,"wide":invalid}},{})



def test_sharing_low_disk_preflight(lab,monkeypatch):
    studio=prepare(lab,plate=True)
    design={"targets":{"racer":{"template":"us-fl","number":"SAND 4"}},"version":1}
    raw,_=fmt.create("Weather","","",{"plate":design},{})
    src=dict(path=str(qa.put(lab.home/"weather.hprpack",raw)))
    preview=lab.run("sharing",op="inspect",source=src)
    assert preview["estimate"]>len(raw)
    available=preview["estimate"]-1
    from types import SimpleNamespace
    with monkeypatch.context() as m:
        m.setattr(sharing.shutil,"disk_usage",lambda _:SimpleNamespace(free=available))
        lab.run("sharing",op="stage",source=src,items=[],sha=preview["sha"],
                pins=preview["pins"],expected="conflict")
    assert not studio.i.db.entries("draft") and not studio.i.db.entries("shared_design")


def test_plate_wide_two_targets_real_workflow(lab):
    from hpr import plate
    targets=["p4","p6"]
    files=[plate.PATHS[k] for k in targets]
    if any(not (FIXTURES/rel).is_file() for rel in files):
        pytest.skip("Requires two local extended samples")
    for rel in files:
        qa.put(lab.game/rel,(FIXTURES/rel).read_bytes())
    studio=prepare(lab,plate=True)
    db=studio.i.db
    lab.run("backup",mode="demand")
    orig=qa.hashes(lab.game,*files,plate.PATH)
    recipe=dict(version=1,targets={"eu":{"template":"studio-racing","number":"EU 132"}},wide=targets)
    saved=lab.run("plate",op="save",sha=db.file("p1","file")["sha256"],revision=None,design=recipe,
                  wideSha={k:db.file(k,"file")["sha256"] for k in targets})
    src=dict(path=str(make_file(lab,selection(lab,plate=saved["revision"]))))
    shown=lab.run("sharing",op="inspect",source=src)
    assert set(shown["pins"])==set(targets)
    payload=dashboard_api._url(Image.new("RGBA",plate.WIDE_SIZE,(28,154,167,255)))
    items=[dict(key=k,variant="file",baseSha=shown["pins"][k]["sha"],draftRev=None,
                params={"images":{"eu":payload if i==0 else "same"}}) for i,k in enumerate(targets)]
    args=dict(op="stage",source=src,items=items,pins=shown["pins"],sha=shown["sha"])
    lab.run("sharing",**{**args,"items":items[1:]},expected="conflict")
    staged=lab.run("sharing",**args)
    assert {k+".file" for k in targets}==set(staged["ids"])
    plan=lab.review(*targets)
    applied=lab.run("apply",id=plan["id"])
    changed=qa.hashes(lab.game,*files,plate.PATH)
    assert changed[plate.PATH]==orig[plate.PATH] and all(changed[p]!=orig[p] for p in files)
    revert=lab.review(*targets,id=applied["id"],**{"from":"history"})
    lab.run("apply",id=revert["id"])
    assert qa.hashes(lab.game,*files,plate.PATH)==orig


def test_equipment_highlight_empty_and_alert_are_typed_design_values():
    """Only equipment text owns the two state overlays. Neither is a command."""
    styles = {
        "speed":{"color":"#32E9D1","overspeed":"#FF66CC"},
        "hudWeaponText":{"color":"stock","active":"#1E1941","empty":"#BF8666","size":95,"icons":"#32E9D1"},
        "hudWeaponNumber":{"color":"#ABCDEF","active":"#15171a","empty":"#CFA162"},
    }
    design = dict(version=1,layers={k:{} for k in styles},sources={},styles=styles)
    hud = dict(key="h1",keys=["h1","h8"],design=design)
    raw, manifest = fmt.create("状态颜色","","",{"hud":hud},{})
    assert b"UICONFIG" not in raw and b"TO,HP" not in raw
    assert fmt.decode(raw)==(manifest,{})
    for part, value in [("hudWeaponNumber","#FF66CC"),("hudWeaponText","#01020304"),
                        ("hudWeaponText",True),("hudWeaponText","sky")]:
        broken=deepcopy(hud)
        broken["design"]["styles"][part]["icons"]=value
        with pytest.raises((ValueError, Conflict)):
            fmt.create("Rejected","","",{"hud":broken},{})
    for prop in ("active","empty"):
        for part, value in [("hudTimeText","#002455"),("hudRoadName","#C0FFEE"),
                            ("hudWeaponText","stock"),("hudWeaponNumber","#11223344"),
                            ("hudWeaponText","#GGGGGG"),("hudWeaponNumber",False),
                            ("speed","#010203")]:
            broken=deepcopy(hud)
            broken["design"]["styles"].setdefault(part,{})[prop]=value
            with pytest.raises((ValueError, Conflict)):
                fmt.create("Rejected","","",{"hud":broken},{})


def test_icons_outside_the_chosen_team_or_in_text_mode_are_rejected():
    png = fmt.png(Image.new("RGBA", (221, 129), "cyan"))
    key = sha256(png).hexdigest()
    design = dict(version=1,layers={"hudHeli":dict(source=1)},sources={"1":"art:"+key},
                  styles={"hudWeaponText":dict(icons="#112233")})
    item = dict(key="h1",keys=["h2"],design=design)
    raw, manifest = fmt.create("Heli","","",dict(hud=item),{key:png})
    assert fmt.decode(raw) == (manifest, {key:png})
    for transform in (
            lambda d: d["designs"]["hud"].update(keys=["h1"]),
            lambda d: d["designs"]["hud"].update(keys=["h7","h14"]),
            lambda d: d["designs"]["hud"]["design"].pop("styles"),
            lambda d: d["designs"]["hud"]["design"]["styles"]["hudWeaponText"].update(icons="stock")):
        with pytest.raises((ValueError,Conflict)):
            fmt.decode(remix(raw,manifest=transform))


def test_selective_equipment_art_package_and_rollback(lab,monkeypatch):
    from hpr import hud, stock
    monkeypatch.setattr(stock.Stock, "build", property(lambda _: "10351285"))
    monkeypatch.setattr(stock, "_EXE_SHA256", digest(lab.game/qa.EXE))
    studio = prepare(lab, dashboard=True)
    lab.run("backup",mode="demand")
    rows, group = dashboard_api._members(studio.i)
    files = [x["rel"] for x in rows.values()]
    before = qa.hashes(lab.game,*files)
    racer = {"hudEMP","hudSpike","hudJammer","hudTurbo"}
    cop = {"hudEMP","hudSpike","hudBlock","hudHeli"}
    assert hud.ICONS == racer | cop
    for k, row in rows.items():
        assert set(row["info"]["components"]) & hud.ICONS == hud.GROUP_ICONS.get(k,set())

    artwork, sources, layers = {}, {}, {}
    for n, icon in enumerate(sorted(racer|cop),1):
        image=Image.new("RGBA",(180,120),(30*n,150,22,245))
        image.putpixel((4,0),(19,n,241,114))
        png=fmt.png(image)
        artwork[icon]=(sha256(png).hexdigest(),png)
        sources[str(n)]="art:"+sharing._object(studio.media,png,"art")
        layers[icon]=dict(source=n,fit="contain")
    settings=dict(hudWeaponText=dict(icons="#BAE1FF"),hudWeaponNumber=dict(active="#103154"))
    design=dict(version=1,layers=layers,sources=sources,styles=settings)
    def save(rev=None):
        return lab.run("dashboard_save",key="h1",sha=rows["h1"]["sha256"],group=group,
                       revision=rev,design=design)["revision"]
    rev=save()
    def export(keys,expected):
        src=selection(lab,dict(key="h1",revision=rev,keys=keys))
        file=make_file(lab,src)
        manifest, images=fmt.decode(file.read_bytes())
        assert images==dict(artwork[k] for k in expected)
        part=manifest["designs"]["hud"]["design"]
        assert {k for k,v in part["layers"].items() if v.get("source")}==expected
        assert all(artwork[k][0].encode() not in file.read_bytes() for k in hud.ICONS-expected)
        return part,file
    export(["h1"],racer)
    export(["h2"],cop)
    part,file=export(["h1","h2"],racer|cop)
    assert part==design
    assert lab.run("dashboard_load",key="h1")["design"]==design

    # An explicit empty cell restores the local built-in. Unused artwork stays private.
    layers["hudSpike"].update(hidden=True)
    layers["hudTurbo"].update(off=True)
    rev=save(rev)
    masked,_=export(["h1"],{"hudEMP","hudJammer"})
    assert masked["layers"]["hudSpike"]==dict(fit="contain",hidden=True)
    assert "source" not in masked["layers"]["hudTurbo"]
    settings["hudWeaponText"]["icons"]="stock"
    rev=save(rev)
    text,_=export(["h1","h2"],set())
    assert not text["sources"] and not (text["layers"].keys() & hud.ICONS)

    # Receiver-side renderer output at the verified cell size.
    src={"path":str(file)}
    checked=lab.run("sharing",op="inspect",source=src)
    slots={k:Image.open(BytesIO(blob)).resize((90,60)) for k,(_,blob) in artwork.items()}
    params=dict(keys=["h1","h2"],group=group,revisions={k:None for k in rows},
                images={k:dashboard_api._url(im) for k,im in slots.items()},styles=part["styles"])
    item=dict(key="h1",variant="file",baseSha=rows["h1"]["sha256"],draftRev=None,params=params)
    staged=lab.run("sharing",op="stage",source=src,items=[item],pins=checked["pins"],sha=checked["sha"])
    assert set(staged["ids"])=={"h1.file","h2.file"}
    assert qa.hashes(lab.game,*files)==before
    review=lab.review("h1","h2")
    applied=lab.run("apply",id=review["id"])
    for k, keys in (("h1",racer),("h2",cop)):
        path=lab.game/rows[k]["rel"]
        assert hud.styles(path)["hudWeaponText"]["icons"]=="#BAE1FF"
        cells=hud.render_components(path)
        assert cells.keys() & hud.ICONS==keys
        assert all(cells[key].tobytes()==slots[key].tobytes() for key in keys)
    undo=lab.review("h1","h2",id=applied["id"],**{"from":"history"})
    lab.run("apply",id=undo["id"])
    assert qa.hashes(lab.game,*files)==before
