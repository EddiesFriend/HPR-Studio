"""Synthetic schedules, disk budgets and real Studio actions confined to disposable fixtures."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from PIL import Image
import pytest

from hpr import auto_quality as aq, catalog, discovery, images, loading
from hpr.tasks import Task
from research.qa_studio_fixtures import A, B, KA, KB, hashes, lab

UHD = dict(width=3840,height=2160,source="manual")
QHD = dict(width=2560,height=1440,source="game")


@pytest.mark.parametrize("source,display,settings,expected",[
    ((1280,720), UHD, {}, "standard"),
    ((1920,1080), UHD, {}, "qhd"),
    ((2560,1440), QHD, {}, "qhd"),
    ((3840,2160), QHD, {}, "qhd"),
    ((3840,2160), UHD, {}, "hd"),
    ((7680,4320), UHD, {}, "hd"),
    ((3840,2160), aq.override("1920x1080"), {}, "qhd"),
    ((3840,2160), aq.override("1280x720"), {}, "standard"),
    ((1599,900), UHD, {}, "standard"),
    ((1600,900), UHD, {}, "qhd"),
    ((3200,1799), UHD, {}, "qhd"),
    ((3200,1800), UHD, {}, "hd"),
    ((7680,4320), aq.override("3199x1800"), {}, "qhd"),
    ((7680,4320), aq.override("3200x1800"), {}, "hd"),
    ((1920,3840), UHD, {}, "qhd"),
    ((1280,3840), UHD, {}, "standard"),
    ((4096,4096), UHD, {}, "hd"),
    ((5120,1440), UHD, {}, "qhd"),
    ((5120,720), UHD, dict(fit="stretch"), "standard"),
    ((512,4096), UHD, dict(fit="stretch",angle=90), "standard"),
    ((3840,2160), UHD, dict(zoom=2), "qhd"),
    ((3840,2160), UHD, dict(zoom=3), "standard"),
    ((3840,2160), UHD, dict(x=.5), "qhd"),
    ((3840,2160), UHD, dict(y=.7), "standard"),
    ((3840,2160), UHD, dict(x=1.1,angle=45), "standard"),
    ((3840,2160), UHD, dict(angle=180), "hd"),
    ((7680,4320), UHD, dict(zoom=.2), "standard"),
    ((2160,3840), UHD, dict(fit="contain",angle=90,zoom=16/9), "hd"),
])
def test_tiers(source,display,settings,expected):
    result = aq.recommend(source,settings,display)
    assert result["quality"] == expected
    region = result["effective"]
    assert 0 <= region["pixels"] <= source[0]*source[1]
    assert 0 <= region["coverage"] <= 1


@pytest.mark.parametrize("params", [
    {}, dict(angle=23,x=.1,y=-.2), dict(fit="contain",angle=-68), dict(fit="stretch",angle=90),
    dict(angle=120,zoom=1.5,y=.25), dict(x=.1,y=-.067,zoom=.3), dict(x=14),
])
def test_coverage_matches_actual_render(params):
    src=Image.new("RGBA",(610,721),"white")
    mask=images.render(src,(640,360),params).getchannel("R")
    area=sum(mask.histogram()[128:])/(640*360)
    measure=aq.effective(src.size,params)
    assert measure["coverage"]==pytest.approx(area,abs=.004)
    if not area:
        assert not measure["pixels"] and not measure["width"] and not measure["height"]


@pytest.mark.parametrize("text", [
    "", "[Display]\nWidth=1920\nHeight=0", "[Display]\nWidth=20000\nHeight=1600",
    "[Display]\nWidth=0\nHeight=1200", "[Graphics]\nWidth=1920\nHeight=1200",
    "[Display]\nWidth=1080\nHeight=ABC", "[Display]\nHeight=1440\nHeight=1439\nWidth=2560",
    pytest.param("[Display]\nWidth=1920\nHeight=1200\n#"+"x"*65536,id="oversized"),
])
def test_bad_config_uses_labelled_fallback(tmp_path,monkeypatch,text):
    path=tmp_path/"config.NFS11Save"
    path.write_text(text,encoding="utf8")
    monkeypatch.setattr(discovery,"sources_for",lambda game:{"profile":tmp_path})
    desktop=dict(width=2560,height=1080,source="desktop")
    monkeypatch.setattr(aq,"_desktop",lambda:desktop)
    assert aq.detect(None)==desktop
    monkeypatch.setattr(aq,"_desktop",lambda:None)
    assert aq.detect(None)==dict(width=1920,height=1080,source="estimate")
    assert path.read_text(encoding="utf8")==text


def test_display_profile_precedence_and_validated_override(lab,monkeypatch):
    config=lab.profile/"config.NFS11Save"
    sample=b"\xef\xbb\xbf[Display]\r\nWidth=2560\r\nHeight=1440\r\n"
    config.write_bytes(sample)
    monkeypatch.setattr(aq,"_desktop",lambda:pytest.fail("DPI-dependent fallback selected"))
    studio=lab.start()
    assert studio.action("quality_display",{})==QHD
    assert aq._display(studio.i,None)==QHD
    studio.action("pref",{"qualityDisplay":"3840x2160"})
    assert aq._display(studio.i,None)==UHD
    for bad in ("0x0","1x120","1920,1080","a",True,"1920x99999"):
        with pytest.raises(ValueError):
            studio.action("pref",{"qualityDisplay":bad})
    assert aq._display(studio.i,None)==UHD
    studio.action("pref",{"qualityDisplay":""})
    assert aq._display(studio.i,None)==QHD and config.read_bytes()==sample


def _bundle(rel,mode="standard"):
    name=Path(rel).stem
    rid=int(name)
    width,height,fmt=loading.target(dict(width=2048,height=2048,format="BC1"),mode)
    front=loading._canonical_header(rid,(width,height,fmt))
    data=b"\0"*(width*height//2) if fmt=="BC1" else b"\x07\x08\x09\xff"*(width*height)
    tail=f'<ResourceStringTable><Resource id="{rid:016X}" type="RwRaster" name="{name}"/></ResourceStringTable>'
    return front+data+tail.encode("ascii").ljust(128,b"\0")


def _source(lab,size=(1920,1080),name="source",color="#368050"):
    path=lab.home/(name+".png")
    image=Image.new("RGB",size,color)
    image.paste((32,90,200),(0,0,size[0]//3,size[1]))
    image.save(path)
    return lab.run("import",kind="picture",path=str(path))["id"]


def _pair(source,key=KA,**params):
    return dict(key=key,source=source,params={"quality":"auto",**params})


def _start(lab):
    for rel in (A,B):
        (lab.game/rel).write_bytes(_bundle(rel))
    return lab.start()


def test_exif_corrected_before_planning(lab):
    studio=_start(lab)
    path=lab.home/"rotated.jpg"
    photo=Image.new("RGB",(1080,1920),"orange")
    exif=photo.getexif()
    exif[274]=6
    photo.save(path,exif=exif)
    source=lab.run("import",kind="picture",path=str(path))
    assert source["info"]["width"]==1920
    row=studio.action("quality_plan",dict(items=[_pair(source["id"])],display=UHD))["outputs"][KA]
    assert row["auto"]["original"]==[1920,1080]
    assert row["quality"]=="qhd"


def test_staging_rechecks_free_space_before_any_write(lab,monkeypatch):
    studio=_start(lab)
    lab.run("backup",mode="demand")
    src=_source(lab)
    items=[_pair(src,KA),_pair(src,KB,quality="hd")]
    payload=dict(items=items,display=QHD)
    plan=studio.action("quality_plan",payload)
    space=plan["space"]
    assert plan["bytes"]==14745600+33177600
    assert space["candidates"]==plan["bytes"]+768
    assert space["backup"]==2*2097536 and not space["history"] and space["enough"]
    assert space["transaction"]==space["candidates"]+2097536
    assert space["shared"]
    assert space["workspaceNeed"]==space["candidates"]+space["backup"]+256*1024**2
    monkeypatch.setattr(aq.shutil,"disk_usage",lambda p:SimpleNamespace(free=space["workspaceNeed"]-1))
    assert not studio.action("quality_plan",payload)["space"]["enough"]
    monkeypatch.setattr(images,"render",lambda *a,**kw:pytest.fail("must not start encoding on a full drive"))
    assert "空间不足" in lab.run("stage",expected="conflict",**payload)["error"]
    assert not studio.i.db.entries("draft")
    assert not list(studio.changes.edits.objects.iterdir())


def test_separate_game_drive_headroom_and_full_backup_history(monkeypatch):
    class Volume:
        def __init__(self,dev,free):
            self.dev=dev
            self.free=free
        def stat(self):
            return SimpleNamespace(st_dev=self.dev)
    mib=1024**2
    install=SimpleNamespace(data=Volume(1,600*mib),game=Volume(2,96*mib),
                            base=SimpleNamespace(demand=False),awaiting=lambda f:False)
    monkeypatch.setattr(aq.shutil,"disk_usage",lambda p:p)
    entries=[({"size":2*mib},{"size":32*mib,"archive":False})]
    space=aq._space(install,entries)
    assert not space["enough"] and not space["shared"] and not space["backup"]
    assert space["history"]==2*mib and space["gameNeed"]==98*mib
    install.game.free=98*mib
    assert aq._space(install,entries)["enough"]


def test_special_target_archive_and_legacy_preserve(lab):
    custom=bytearray(_bundle(A))
    custom[236]=1
    (lab.game/A).write_bytes(custom)
    (lab.game/B).write_bytes(_bundle(B,"qhd"))
    studio=lab.start()
    src=_source(lab)
    items=[_pair(src),dict(source=src,key=KB,params={})]
    plan=studio.action("quality_plan",dict(items=items,display=UHD))
    assert plan["outputs"][KA]["fixed"] and plan["outputs"][KA]["quality"]=="standard"
    assert plan["outputs"][KB]["quality"]=="qhd"
    legacy=loading.inspect(bytes(custom))
    del legacy["switchable"]
    assert not loading.switchable(legacy,lab.game/A)
    packet=lab.input(B,payload=_bundle(B,"hd"))
    row=studio.action("quality_plan",dict(items=[packet]))["outputs"][KB]
    assert row["archive"] and row["quality"]=="hd"
    lab.run("stage",items=[packet])
    assert studio.i.db.get("draft",KB+".file")["info"]["width"]==3840


def test_old_index_recovers_safe_modes_before_manual_batch(lab, monkeypatch):
    custom=bytearray(_bundle(A))
    custom[236]=1
    (lab.game/A).write_bytes(custom)
    (lab.game/B).write_bytes(_bundle(B))
    studio=lab.start()
    rows=[studio.i.db.file(key,"file") for key in (KA,KB)]
    for entry in rows:
        del entry["info"]["switchable"]
    with studio.i.db.transaction() as c:
        studio.i.db.put_files(c,rows)
    lab.close()
    with monkeypatch.context() as m:
        if all(row["info"].get(catalog._CHANGE) for row in rows):
            m.setattr(loading,"inspect",lambda *a:pytest.fail("index upgrade rescanned the full file"))
        studio=lab.start()
        lab.close()
        m.setattr(loading,"switchable",lambda *a:pytest.fail("already upgraded headers reread"))
        studio=lab.start()
    files=[studio.i.db.file(key,"file") for key in (KA,KB)]
    assert [entry["info"]["switchable"] for entry in files]==[False,True]
    assert [entry["sha256"] for entry in rows]==[entry["sha256"] for entry in files]
    src=_source(lab)
    request=dict(items=[_pair(src,f["key"],quality="hd" if f["info"]["switchable"] else None)
                        for f in files])
    plan=studio.action("quality_plan",request)
    assert [plan["outputs"][k]["quality"] for k in (KA,KB)]==["standard","hd"]
    lab.run("stage",**request)
    drafts=studio.i.db.entries("draft")
    assert [drafts[k+".file"]["info"]["width"] for k in (KA,KB)]==[2048,3840]


def test_resolution_change_does_not_reencode_drafts_queue_or_scheme(lab):
    studio=_start(lab)
    original=hashes(lab.game)
    lab.run("backup",mode="demand")
    big=_source(lab,(3840,2160),"high")
    low=_source(lab,(1280,720),"low")
    request=dict(items=[_pair(low,KA),_pair(big,KB)],display=UHD)
    plan=studio.action("quality_plan",request)
    assert [v["quality"] for v in plan["outputs"].values()]==["standard","hd"]
    lab.run("stage",**request)
    studio.action("pref",dict(qualityDisplay="1280x720"))
    after=studio.action("quality_plan",dict(items=request["items"]))
    assert after["outputs"][KB]["quality"]=="standard"
    drafts=studio.i.db.entries("draft")
    for f,row in plan["outputs"].items():
        draft=drafts[f+".file"]
        assert draft["params"]["autoQuality"]==row["auto"]
        assert draft["params"]["quality"]==row["quality"]
        assert draft["size"]==row["size"]
    scheme=lab.run("scheme",name="Mixed auto",items=[dict(key=KA),dict(key=KB)])
    lab.running=True
    review=lab.review(KA,KB)
    assert [v["texture"]["width"] for v in review["items"]]==[2048,3840]
    assert lab.run("apply",id=review["id"],mode="after")["queued"]
    lab.running=False
    job=studio.changes.drain(review["id"],Task("queue","queue_apply"))
    new=hashes(lab.game)
    assert loading.spec(lab.game/A)=="standard" and loading.spec(lab.game/B)=="hd"
    undo=lab.review(KA,KB,**{"from":"history","id":job["id"]})
    lab.run("apply",id=undo["id"])
    assert hashes(lab.game)==original
    lab.close()
    studio=lab.start()
    switch=lab.review(KA,KB,**{"from":"scheme","id":scheme["id"]})
    lab.run("apply",id=switch["id"])
    assert hashes(lab.game)==new
    lab.run("apply",id=lab.review(KA,KB,**{"from":"baseline"})["id"])
    assert hashes(lab.game)==original and not studio.i.vault.pending_recovery()


def test_auto_and_manual_share_pixels_but_crop_never_does(lab,monkeypatch):
    studio=_start(lab)
    src=_source(lab)
    render=images.render
    calls=[]
    def logged(*args,**kwargs):
        calls.append(True)
        return render(*args,**kwargs)
    monkeypatch.setattr(images,"render",logged)
    lab.run("stage",items=[_pair(src,KA),_pair(src,KB,quality="qhd")],display=QHD)
    assert len(calls)==1
    calls.clear()
    lab.run("stage",items=[_pair(src,KA),_pair(src,KB,x=.15)],display=QHD)
    assert len(calls)==2
    drafts=studio.i.db.entries("draft")
    actual=[loading.inspect(studio.changes.edits.open(drafts[k+".file"])) for k in (KA,KB)]
    assert [r["id"] for r in actual]==[KA[1:],KB[1:]]
    assert all(r["width"]==2560 for r in actual)
