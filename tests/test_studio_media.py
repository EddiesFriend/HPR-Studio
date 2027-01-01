"""Studio image/media regression on isolated, temporary data.

No game discovery, live game reads, installed tools, desktop, real workspace or
real backup are used. Integration tests require the captured, edited resource
copies listed in SAMPLES. The other cases use small generated images.
"""
from __future__ import annotations

from concurrent.futures import CancelledError, ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from hpr import catalog, changes, decals, edits, images, library, loading, media, vault, video
from hpr.snapshot import GAME_EXE, Snapshot, digest, make_snapshot
from hpr.store import Database
from hpr.tasks import Task
from hpr.vault import Conflict, Vault


ROOT = Path(__file__).resolve().parents[1]
QA = ROOT/"tmp/qa_media"
D = "DECALLIBRARY/TEX_1286748_1286749_DL.BIN"
R = "DECALLIBRARY/TEX_1273951_1273950_DL.BIN"
L = "UI/LOADING/1259204.BNDL"
V = "UI/MOVIES/1254115.BIK"
SAMPLES = {
    D: ("decals/05.BIN", "d0c344db9372e8fff199e64e78bb6eb8e47d36df9e5f037dc3326c1fb3c25e69"),
    R: ("decals/rect-1273951.BIN", "09adc645912d01fa4cfb0af19035804d5d9cabf4576b5611de4dea92d5a1c745"),
    L: ("loading/1259204-A.BNDL", "c6210f985853ff5a5f72b8bfd3d63082a48e5ad46b777f56f946f4a443d4dfef"),
    V: ("accepted-video/1254115-std.bik", "f0ec79187135aa3816b856aeba08660c74dfc4d783e5441a732feffb192dd596"),
    "icon": ("decals/05-with-icon.BIN", "2d88596248b5dd028b3f578250c20d601afb5b0b9f71a72b671501166bad649d"),
    "loading": ("loading/1259204-B.BNDL", "3ab29b26edb5b0f2501d1e7b705640375770aa8420a17790a96f41bdbf7e7cdf"),
    "video": ("accepted-video/1254885-std.bik", "411e39ab811e2e6e07736f8c5516fd5fce104892f3d6533ba4979e4f134b4dbb"),
    "large": ("loading/控制样本 1.png", "a776ef383fea76ba0b2b5bf4ea9b6628cd5bc0a1ec89d0dbd0c14906ad0c1cb2"),
    "8k": ("loading/控制样本 0.jpeg", "936aa08bf18b55b0e7aa4b3f2f14d2fb92856eab20fec020b2e0d42d2b6f6211"),
}


def sample(which):
    rel, sha = SAMPLES[which]
    p = ROOT/"tmp"/rel
    if not p.is_file():
        pytest.skip(f"Local research copy unavailable: {rel}")
    assert p.resolve() == p and p.is_relative_to(ROOT/"tmp")
    assert digest(p) == sha, f"Source copy changed: {rel}"
    return p


@pytest.fixture
def qa(monkeypatch):
    assert QA.resolve() == QA
    QA.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="check-", dir=QA) as scratch:
        path = Path(scratch)
        assert path.resolve().parent == QA
        for name in ("TEMP","TMP","TMPDIR"):
            monkeypatch.setenv(name, scratch)
        monkeypatch.setattr(tempfile, "tempdir", scratch)
        yield path



@pytest.fixture
def m(qa):
    return media.Media(qa,qa/"test-data")


def job():
    return Task("隔离测试","test")


def artfile(qa):
    path=qa/"车辆 自定图案.png"
    art=Image.new("RGBA",(256,128),(248,32,16,255))
    art.paste((32,228,80,64),(128,0,256,128))
    art.save(path)
    return path


def import_id(m, path, kind="picture"):
    imported=m.accept(str(path),kind,job())
    assert imported["kind"]==kind and imported["bytes"]==path.stat().st_size
    thumb=m.file(imported["url"].split("/")[1])
    assert thumb.parent==m.cache
    return imported["id"]


@pytest.mark.parametrize("bad", ["",None,"../file.png","http://test.invalid/a.png",
                                 r"\\host.invalid\share\a.png",r"C:\folder\img.jpg:other",
                                 r"\\?\C:\image.png","file\0.png","a"*32001],
                         ids=["empty","null","relative","url","unc","stream","long-prefix","nul","oversize"])
def test_local_file_rejects_before_disk_lookup(bad,monkeypatch):
    def attempted(*args,**kwargs):
        pytest.fail("invalid input reached filesystem resolution")
    with monkeypatch.context() as local:
        local.setattr(Path,"resolve",attempted)
        with pytest.raises(ValueError):
            media.local_file(bad,media.IMAGE_TYPES)


@pytest.mark.parametrize(("kind","ext"),[("decal","bin"),("loading","bndl"),("picture","jpeg"),
                                      ("video","bik"),("unknown","jpg"),("picture","exe")])
def test_invalid_import_does_not_issue_preview_or_source(m,qa,kind,ext):
    path=qa/("broken."+ext)
    path.write_bytes(b"incomplete")
    with pytest.raises((ValueError,video.VideoError,Conflict)):
        m.accept(str(path),kind,job())
    assert not m._tokens and not m._inputs
    assert not list(m.cache.iterdir()) and not list(m.work.iterdir())


def test_input_and_poster_tickets_do_not_cross_roles(qa,m):
    path=artfile(qa)
    accepted=m.accept(str(path),"picture",job())
    token=accepted["url"].split("/")[1]
    with pytest.raises(ValueError):
        m.source(token)
    with pytest.raises(FileNotFoundError):
        m.file(accepted["id"])
    with pytest.raises(Conflict):
        m.ticket(path)
    derived=m.file(token)
    derived.write_bytes(b"damaged")
    with pytest.raises(FileNotFoundError):
        m.file(token)
    path.write_bytes(b"damaged")
    with pytest.raises(Conflict):
        m.source(accepted["id"])
    m.clear()
    with pytest.raises(ValueError):
        m.source(accepted["id"])
    with pytest.raises(FileNotFoundError):
        m.file(token)


@pytest.mark.parametrize(("width","kind","role"),[(0,"picture",""),(95,"picture",""),(2561,"picture",""),
                                                 (True,"picture",""),(96,"unknown",""),(96,"picture","I"),
                                                 (96,"decal","../M"),(96,"extra","D")])
def test_preview_bounds(m,qa,width,kind,role):
    p=artfile(qa)
    with pytest.raises(Conflict):
        m.poster(kind,p,digest(p),width,role=role)
    assert not list(m.cache.iterdir())


@pytest.mark.parametrize("damage",["nonempty","missing_tail","bad_header","wrong_format","too_large"])
def test_damaged_cache_rebuilt_only_inside_cache(qa,m,damage):
    path=artfile(qa)
    key=digest(path)
    poster=m.poster("picture",path,key,96)
    original=poster.read_bytes()
    if damage=="nonempty":
        poster.write_bytes(b"broken")
    elif damage=="missing_tail":
        poster.write_bytes(original[:-1])
    elif damage=="bad_header":
        poster.write_bytes(b"bad"+original[3:])
    elif damage=="wrong_format":
        Image.new("RGB",(96,48)).save(poster,format="JPEG")
    else:
        Image.new("RGBA",(192,192)).save(poster)
    stat=poster.stat()
    os.utime(poster,ns=(stat.st_atime_ns,stat.st_mtime_ns+1_000_000_000))
    assert m.poster("picture",path,key,96).read_bytes()==original
    assert not list(m.cache.glob("*.part"))
    assert digest(path)==key


def test_reopened_cache_and_parallel_recovery(qa,m,monkeypatch,record_property):
    src=artfile(qa)
    sha=digest(src)
    p=m.poster("picture",src,sha,144)
    recorded=digest(p)
    reopened=media.Media(qa,m.data)
    original=media.read_image
    calls=[]
    def count(path):
        calls.append(path)
        return original(path)
    monkeypatch.setattr(media,"read_image",count)
    assert reopened.poster("picture",src,sha,144)==p
    assert not calls
    p.write_bytes(b"corrupt")
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(lambda _: reopened.poster("picture",src,sha,144),range(24)))
    assert calls==[src] and set(results)=={p}
    assert digest(p)==recorded and digest(src)==sha
    assert list(m.cache.iterdir())==[p]
    record_property("concurrent_requests",len(results))
    record_property("rebuilds",len(calls))


def test_cancelled_generation_cannot_publish_after_shutdown(qa,m,monkeypatch):
    src=artfile(qa)
    sha=digest(src)
    existing=m.poster("picture",src,sha,128)
    with pytest.raises(InterruptedError):
        m.poster("picture",src,sha,128,stop=lambda:True)
    task=job()
    original=Image.Image.save
    def cancel_after_encoding(image,*args,**kwargs):
        original(image,*args,**kwargs)
        assert task.cancel()
    monkeypatch.setattr(Image.Image,"save",cancel_after_encoding)
    with pytest.raises(InterruptedError):
        m.poster("picture",src,sha,256,stop=task.cancelled)
    assert list(m.cache.iterdir())==[existing] and digest(src)==sha


@pytest.mark.parametrize(("key","variant"),[
    ("../d2","file"),("d2","std"),("v4","file"),("l1","4k"),("v2","4K"),
    ("aI//2","file"),("l１２","file"),("v..","4k"),("d","file"),
])
def test_asset_slot_rejects_invalid_key_or_variant(key,variant):
    with pytest.raises(ValueError):
        edits.slot(key,variant)


def test_jpeg_loading_cache_round_trip_and_sample_match(m):
    a,b=sample(L),sample("loading")
    old=m.poster("loading",a,digest(a),640)
    assert old.suffix==".jpg"
    data=old.read_bytes()
    old.write_bytes(data[:-9])
    assert m.poster("loading",a,digest(a),640).read_bytes()==data
    with Image.open(old) as captured:
        assert captured.size==(640,360)
        query=captured.convert("RGB")
    for _,x1,y1,x2,y2 in images.SAFE_GUIDES:
        query.paste((255,255,255),(round(x1*640),round(y1*360),round(x2*640),round(y2*360)))
    catalog_images={k:images.descriptor(loading.preview(v,width=640)) for k,v in (("B",b),("A",a))}
    matches=images.correlate(query,catalog_images)
    assert matches[0]["id"]=="A" and matches[0]["similarity"]>90
    assert all(match["status"]=="candidate" for match in matches)


def test_decal_composite_and_raw_channels_cached_independently(m):
    path=sample(D)
    key=digest(path)
    previews={role:m.poster("decal",path,key,384,role=role) for role in ("","D","M","I")}
    assert len(set(previews.values()))==4
    for role,p in previews.items():
        expected=decals.raster(path,role) if role else decals.preview(path,384)
        expected.thumbnail((384,384),Image.Resampling.LANCZOS,reducing_gap=2.0)
        with Image.open(p) as img:
            assert img.mode=="RGBA" and img.size==expected.size
            assert img.tobytes()==expected.tobytes()
    assert digest(path)==key


def test_bink_pass_through_and_cached_video_play(m,record_property):
    previous,art=sample(V),sample("video")
    ref=m.source(import_id(m,art,"video"))
    assert ref.info["codec"]=="BIKi" and ref.info["frames"]==60
    draft=edits.Edits(m.data,m)
    f=dict(key="v1254115",variant="std",rel=V,info=video.probe(previous),error="",
           sha256=digest(previous),baseline=digest(previous))
    entry=draft.prepare(ref,previous,f,{"passthrough":True},job(),lambda *args:None)
    assert entry["origin"]=="import" and digest(draft.open(entry,deep=True))==digest(art)
    playback=m.play(draft.open(entry),entry["sha256"],job())
    proxy=m.file(playback["url"].split("/")[1])
    assert proxy.parent==m.movies and proxy.suffix==".mp4"
    assert playback["info"]["codec"]=="h264" and playback["info"]["duration"]==pytest.approx(2,abs=.1)
    replay=m.play(draft.open(entry),entry["sha256"],job())
    assert m.file(replay["url"].split("/")[1])==proxy
    with pytest.raises(Conflict):
        m.play(art,"0"*64,job())
    assert not list(m.work.iterdir())
    record_property("input_sha256",ref.sha256)
    record_property("kept_sha256",entry["sha256"])
    record_property("proxy_codec",playback["info"]["codec"])
    record_property("proxy_duration",playback["info"]["duration"])


@pytest.fixture
def studio(qa,monkeypatch):
    """A real SQLite/Vault/Studio path with only temporary snapshots and modified test files."""
    for module in (vault,library,changes):
        monkeypatch.setattr(module,"running",lambda:False)
    # Bypass launch, discovery, Steam and GUI. All I/O points at this per-test directory.
    appdir=qa/"app"
    appdir.mkdir()
    local=qa/"isolated-game"
    local.mkdir()
    (local/GAME_EXE).write_bytes(b"isolated version stamp; no executable")
    for rel in (D,R,L):
        target=local/rel
        target.parent.mkdir(exist_ok=True,parents=True)
        shutil.copyfile(sample(rel),target)
    make_snapshot(qa/"snapshot",{"game":local})
    base=Snapshot(qa/"snapshot")
    class MediaInstallation(SimpleNamespace):
        # Use the same first-write rule even in this isolated full-backup fixture.
        awaiting = library.Installation.awaiting

    studio=library.Studio(appdir)
    try:
        db=Database(studio.workspace/"index.sqlite3")
        v=Vault(base,local,studio.workspace)
        studio.i=MediaInstallation(game=local,db=db,base=base,vault=v,data=studio.workspace,
                                 check_install=v.check_version,stock=SimpleNamespace(available=False))
        studio.media=media.Media(appdir,studio.workspace)
        studio.changes=changes.Changes(studio.i,edits.Edits(studio.workspace,studio.media))
        entries={}
        physical=[]
        for rel in (D,R,L):
            kind,ref,variant,key=catalog.identity(rel)
            row,changed=catalog.inspect(local,rel,base,deep=True)
            assert changed and not row["error"]
            entries[key]=dict(kind=kind,ref=ref,category=kind,name=ref)
            physical.append(row)
        db.replace_catalog(entries,physical,[],{},{},{})
        studio.ready=True
        assert all(p.resolve().is_relative_to(qa) for p in (v.game,base.path,studio.workspace,studio.media.work))
        yield studio
        assert not list(studio.media.work.iterdir())
        assert not list(studio.workspace.rglob("*.part"))
        assert not list(local.rglob("*.tmp"))
        assert base.verify()==[]
    finally:
        studio.close()


def selector(rel,**kwargs):
    _,_,variant,key=catalog.identity(rel)
    return dict(key=key,variant=variant,**kwargs)


def draft(studio,rel):
    item=selector(rel)
    return studio.i.db.get("draft",edits.slot(item["key"],item["variant"]))


def staged(studio,rel,ref,**params):
    studio.stage([selector(rel,source=ref,params=params)],job())
    entry=draft(studio,rel)
    assert entry["params"]==params and entry["rel"]==rel
    assert entry["baseline"]==entry["expected"]==digest(studio.i.game/rel)
    result=studio.changes.edits.open(entry,deep=True)
    assert result.is_relative_to(studio.workspace/"edits")
    assert result.stat().st_size==entry["size"]
    return result


def review(studio,items):
    preview=studio.changes.review(items,"离线测试",job())
    assert preview["running"] is False and preview["canHot"] is False
    return studio.changes.authorize(preview["id"],"now",False,False)


def test_decal_default_icon_and_optional_alpha_compensation(studio,qa,record_property):
    ref=import_id(studio.media,artfile(qa))
    before=studio.i.game/D
    first=staged(studio,D,ref)
    info=decals.validate(first,before)
    assert info["resource_ids"]=={"D":1286748,"M":1286749,"I":1286792}
    assert decals.raster(first,"I").tobytes()==decals.raster(before,"I").tobytes()
    pixels=decals.preview(first)
    assert pixels.size==(1024,1024)
    assert pixels.getpixel((100,100))[-1]==0 and pixels.getpixel((256,512))[-1]==255
    point=(768,512)
    # One RGB565 step per channel, including unpremultiplication at quarter opacity.
    error=np.abs(np.array(pixels.getpixel(point))-(32,228,80,64))
    assert np.all(error<=(8,4,8,4))
    assert decals.raster(first,"M").getpixel(point)[:3]==pytest.approx((0,64,255),abs=6)
    changed=staged(studio,D,ref,compensate=True,icon=True)
    assert first!=changed
    assert decals.preview(changed).getpixel(point)[-1]>pixels.getpixel(point)[-1]+75
    assert decals.raster(changed,"I").tobytes()!=decals.raster(first,"I").tobytes()
    decals.validate(changed,before,allow_icon=True)
    with pytest.raises(decals.DecalError):
        decals.validate(changed,before)
    assert studio.i.base.verify(live=True)==[]
    record_property("before_sha256",digest(before))
    record_property("default_sha256",digest(first))
    record_property("compensated_with_icon_sha256",digest(changed))
    record_property("alpha_in",64)
    record_property("alpha_decoded",pixels.getpixel(point)[-1])
    record_property("alpha_compensated",decals.preview(changed).getpixel(point)[-1])


def test_rectangular_decal_preserves_own_layout_after_rotation(studio,qa):
    isolated=staged(studio,R,import_id(studio.media,artfile(qa)),angle=90)
    info=decals.validate(isolated,studio.i.game/R)
    assert (info["width"],info["height"])==(1024,512)
    rendered=decals.preview(isolated)
    assert rendered.getbbox()==(256,0,768,512)
    assert rendered.getpixel((512,128))[-1]==255
    assert rendered.getpixel((512,384))[-1]==pytest.approx(64,abs=5)
    assert studio.i.base.verify(live=True)==[]


def test_loading_composite_in_display_space_masks_and_payload(studio,qa,record_property):
    src=artfile(qa)
    opts={"fit":"contain","x":.1,"matte":"#1F467A"}
    output=staged(studio,L,import_id(studio.media,src),**opts)
    old=studio.i.game/L
    info=loading.validate(output,old)
    assert info["id"]=="1259204" and info["format"]=="BC1" and info["mips"]==1
    assert info["capacity"]==2048*2048//2 and loading.preview(output,raw=True).size==(2048,2048)
    view=loading.preview(output,width=1280)
    reference=images.render(images.read_image(src),(1280,720),opts)
    assert view.size==reference.size==(1280,720)
    delta=np.abs(np.asarray(view,dtype=np.int16)-np.asarray(reference,dtype=np.int16))
    assert delta.mean()<4 and np.percentile(delta,99)<10
    assert np.all(np.abs(np.array(view.getpixel((64,320)))-(31,70,122))<=(8,4,8))
    assert studio.i.base.verify(live=True)==[]
    record_property("native_surface",str(loading.preview(output,raw=True).size))
    record_property("comparison_size",str(view.size))
    record_property("rgb_mean_abs_error",round(float(delta.mean()),4))
    record_property("rgb_p99_abs_error",float(np.percentile(delta,99)))
    record_property("before_sha256",digest(old))
    record_property("output_sha256",digest(output))


def test_full_size_import_not_rejected_by_encoded_bc1_capacity(studio,record_property):
    src=sample("large")
    assert src.stat().st_size>20*(studio.i.game/L).stat().st_size
    ref=import_id(studio.media,src)
    assert studio.media.source(ref).info["width"]==4096
    result=staged(studio,L,ref,fit="cover",angle=12,x=.04,zoom=1.1)
    assert result.stat().st_size==2097536
    assert loading.validate(result,studio.i.game/L)["capacity"]==2097152
    assert digest(src)==SAMPLES["large"][1]
    assert studio.i.base.verify(live=True)==[]
    record_property("input_bytes",src.stat().st_size)
    record_property("input_sha256",digest(src))
    record_property("payload_bytes",loading.inspect(result)["capacity"])
    record_property("output_bytes",result.stat().st_size)
    record_property("output_sha256",digest(result))


def test_eight_k_jpeg_to_single_bc1_layer(studio,record_property):
    path=sample("8k")
    ref=import_id(studio.media,path)
    info=studio.media.source(ref).info
    assert (info["width"],info["height"])==(7680,4320)
    result=staged(studio,L,ref,fit="cover")
    assert loading.validate(result,studio.i.game/L)["mips"]==1
    thumb=loading.preview(result,width=256)
    assert thumb.size==(256,144) and np.asarray(thumb).std()>10
    assert digest(path)==SAMPLES["8k"][1] and studio.i.base.verify(live=True)==[]
    record_property("input_size",str((info["width"],info["height"])))
    record_property("input_sha256",digest(path))
    record_property("output_sha256",digest(result))


@pytest.mark.parametrize(("rel","kind","copy"),[(L,"loading","loading"),(D,"decal","icon")])
def test_same_asset_package_import_keeps_exact_bytes(studio,rel,kind,copy):
    path=sample(copy)
    ref=import_id(studio.media,path,kind)
    output=staged(studio,rel,ref,passthrough=True)
    assert draft(studio,rel)["origin"]=="import"
    assert output.read_bytes()==path.read_bytes()
    assert studio.i.base.verify(live=True)==[]


def test_direct_import_rejects_mismatched_package_and_kind(studio):
    ref=import_id(studio.media,sample(R),"decal")
    with pytest.raises(decals.DecalError):
        staged(studio,D,ref,passthrough=True)
    with pytest.raises(Conflict):
        staged(studio,L,ref,passthrough=True)
    assert not studio.i.db.entries("draft")
    # Explicitly re-encoding the visible artwork should instead preserve the target IDs.
    result=staged(studio,D,ref)
    assert decals.validate(result,studio.i.game/D)["resource_ids"]["D"]==1286748


@pytest.mark.parametrize("bad",[None,{},17,True,"#FFF","#abcdxy","red","#FFFFFF00"])
def test_illegal_matte_has_no_draft(studio,qa,bad):
    with pytest.raises(ValueError,match="填充颜色"):
        staged(studio,L,import_id(studio.media,artfile(qa)),matte=bad)
    assert not studio.i.db.entries("draft") and studio.i.base.verify(live=True)==[]


def test_abort_after_encode_does_not_change_drafts(studio,qa):
    ref=import_id(studio.media,artfile(qa))
    task=job()
    stages=[]
    def progress(value,text):
        stages.append(value)
        if value>=.86:
            task.cancel()
    f=studio.i.db.file("d1286748","file")
    with pytest.raises(CancelledError):
        studio.changes.edits.prepare(studio.media.source(ref),studio.i.game/D,f,{},task,progress)
    assert stages==sorted(stages) and max(stages)>=.86
    assert not studio.i.db.entries("draft") and not list(studio.changes.edits.objects.iterdir())
    assert studio.i.base.verify(live=True)==[]


def test_source_content_change_with_same_file_metadata_rejected(studio,qa):
    path=qa/"source.bmp"
    Image.new("RGB",(32,32),"green").save(path)
    ref=import_id(studio.media,path)
    stat=path.stat()
    data=bytearray(path.read_bytes())
    data[-3]^=1
    path.write_bytes(data)
    os.utime(path,ns=(stat.st_atime_ns,stat.st_mtime_ns))
    assert catalog.stat_key(path)==(stat.st_size,str(stat.st_mtime_ns),str(stat.st_ino))
    with pytest.raises(Conflict,match="源文件已改变"):
        studio.stage([selector(D,source=ref)],job())
    assert not studio.i.db.entries("draft")


def test_equal_content_at_two_paths_still_requires_both_integrity_checks(studio,qa):
    left,right=qa/"one.bmp",qa/"two.bmp"
    Image.new("RGB",(32,32),"red").save(left)
    shutil.copyfile(left,right)
    first=import_id(studio.media,left)
    second=import_id(studio.media,right)
    assert first!=second and digest(left)==digest(right)
    old=right.stat()
    Image.new("RGB",(32,32),"blue").save(right)
    os.utime(right,ns=(old.st_atime_ns,old.st_mtime_ns))
    assert digest(left)!=digest(right)
    assert catalog.stat_key(right)==(old.st_size,str(old.st_mtime_ns),str(old.st_ino))
    with pytest.raises(Conflict,match="源文件已改变"):
        studio.stage([selector(D,source=first),selector(R,source=second)],job())
    assert not studio.i.db.entries("draft") and studio.i.base.verify(live=True)==[]


def test_batch_stage_discard_and_scheme_stability(studio,qa):
    ref=import_id(studio.media,artfile(qa))
    wanted=[selector(D,source=ref),selector(L,source=ref)]
    assert studio.stage(wanted,job())["count"]==2
    baseline=studio.i.db.entries("draft")
    with pytest.raises(Conflict):
        studio.stage([wanted[0],wanted[0]],job())
    with pytest.raises(ValueError):
        studio.stage([dict(wanted[0],params={"angle":45}),dict(wanted[1],params={"zoom":0})],job())
    assert studio.i.db.entries("draft")==baseline
    stamped=[selector(rel,sha=draft(studio,rel)["sha256"],**{"from":"draft"}) for rel in (D,L)]
    for bad in ([dict(stamped[0],sha="0"*64)], [dict(stamped[0],**{"from":"history"})],
                [stamped[0],stamped[0]], [dict(stamped[0],sha="0"*64,**{"from":"current"})]):
        with pytest.raises(Conflict):
            studio.save_scheme({"name":"过期选择","items":bad},job())
    assert not studio.i.db.entries("scheme")
    scheme=studio.save_scheme({"name":"车身与赛前","items":stamped},job())
    assert scheme["count"]==2
    undo=[selector(rel,sha=draft(studio,rel)["sha256"]) for rel in (D,L)]
    with pytest.raises(Conflict):
        studio.action("discard",{"items":[undo[0],dict(undo[1],sha="0"*64)]})
    assert studio.i.db.entries("draft")==baseline
    selection=studio.changes.review([selector(L)],"退出后队列",job())
    queued=studio.changes.authorize(selection["id"],"after",False,False)
    with pytest.raises(Conflict,match="队列"):
        studio.stage([wanted[1]],job())
    with pytest.raises(Conflict,match="队列"):
        studio.action("discard",{"items":undo})
    assert studio.i.db.entries("draft")==baseline
    studio.action("unqueue",{"id":queued["id"]})
    assert studio.action("discard",{"items":undo})==2
    assert not studio.i.db.entries("draft")
    for rel in (D,L):
        kind,p,sha=studio.resolve(dict(selector(rel),id=scheme["id"],**{"from":"scheme"}),checking=True)
        assert kind==catalog.identity(rel)[0] and digest(p)==sha
    assert studio.i.base.verify(live=True)==[]


def test_apply_then_restore_both_user_modified_assets_via_history(studio,qa,record_property):
    ref=import_id(studio.media,artfile(qa))
    items=[selector(D),selector(L)]
    old={rel:((studio.i.game/rel).stat().st_mtime_ns,digest(studio.i.game/rel)) for rel in (D,L)}
    studio.stage([dict(item,source=ref) for item in items],job())
    edited={rel:draft(studio,rel)["sha256"] for rel in (D,L)}
    applied=studio.changes.apply(review(studio,items),job())
    assert applied["count"]==2 and not studio.i.db.entries("draft")
    for rel in (D,L):
        assert digest(studio.i.game/rel)==edited[rel]!=old[rel][1]
    restore=[dict(row,id=applied["id"],**{"from":"history"}) for row in items]
    undone=studio.changes.apply(review(studio,restore),job())
    assert undone["id"]!=applied["id"] and undone["count"]==2
    for rel in (D,L):
        path=studio.i.game/rel
        assert (path.stat().st_mtime_ns,digest(path))==old[rel]
        assert studio.i.db.physical()[rel]["sha256"]==old[rel][1]
        role=selector(rel)["key"]
        record_property(role+"_before",old[rel][1])
        record_property(role+"_changed",edited[rel])
        record_property(role+"_restored",digest(path))
        record_property(role+"_mtime_restored",path.stat().st_mtime_ns==old[rel][0])
    assert studio.i.base.verify(live=True)==[] and len(studio.i.vault.history())==2


def test_changed_target_blocks_review_preserves_new_external_data(studio,qa):
    staged(studio,L,import_id(studio.media,artfile(qa)))
    path=studio.i.game/L
    path.write_bytes(sample("loading").read_bytes())
    with pytest.raises(Conflict):
        studio.changes.review([selector(L)],"版本冲突",job())
    assert digest(path)==SAMPLES["loading"][1]
    assert draft(studio,L) and not studio.i.vault.history()


def test_changed_after_review_does_not_overwrite_other_work(studio,qa):
    staged(studio,L,import_id(studio.media,artfile(qa)))
    plan=review(studio,[selector(L)])
    target=studio.i.game/L
    stat=target.stat()
    target.write_bytes(sample("loading").read_bytes())
    os.utime(target,ns=(stat.st_atime_ns,stat.st_mtime_ns))
    with pytest.raises(Conflict):
        studio.changes.apply(plan,job())
    assert digest(target)==SAMPLES["loading"][1]
    assert draft(studio,L) and not studio.i.vault.history()


def test_same_length_draft_damage_detected_on_review(studio,qa):
    path=staged(studio,D,import_id(studio.media,artfile(qa)))
    blob=bytearray(path.read_bytes())
    blob[-15]^=1
    assert path.resolve().is_relative_to(qa)
    path.chmod(0o600)
    path.write_bytes(blob)
    with pytest.raises(Conflict):
        studio.changes.review([selector(D)],"受损编辑副本",job())
    assert not studio.i.vault.history() and studio.i.base.verify(live=True)==[]


def test_commit_fault_rolls_back_both_candidates(studio,qa,monkeypatch):
    ref=import_id(studio.media,artfile(qa))
    items=[selector(D),selector(L)]
    studio.stage([dict(item,source=ref) for item in items],job())
    plan=review(studio,items)
    original=studio.i.vault._install
    def interrupted(stage,path,*hashes):
        if path==studio.i.game/L:
            raise PermissionError("second test resource locked")
        original(stage,path,*hashes)
    monkeypatch.setattr(studio.i.vault,"_install",interrupted)
    with pytest.raises(PermissionError,match="locked"):
        studio.changes.apply(plan,job())
    assert studio.i.base.verify(live=True)==[]
    assert studio.i.vault.history()[0]["state"]=="rolled_back"
    assert len(studio.i.db.entries("draft"))==2


def test_revision_protects_equal_pixels_with_different_picker_intent(studio,qa):
    """A queued UI action must not consume a newer draft, even with equal TEX."""
    from hpr.store import draft_revision
    from hpr import exports
    ref=import_id(studio.media,artfile(qa))
    staged(studio,D,ref,icon=False)
    old=draft(studio,D)
    before=selector(D,sha=old["sha256"],draftRev=draft_revision(old),**{"from":"draft"})
    token=edits.slot(before["key"],before["variant"])
    new={**old,"params":{**old["params"],"icon":True}}
    studio.i.db.put("draft",token,new)
    assert before["draftRev"]!=draft_revision(new)
    assert new["sha256"]==old["sha256"]
    with pytest.raises(Conflict,match="图标设置"):
        studio.stage([dict(before,source=ref)],job())
    with pytest.raises(Conflict,match="图标设置"):
        studio.save_scheme(dict(name="旧版",items=[before]),job())
    with pytest.raises(Conflict,match="图标设置"):
        studio.action("discard",dict(items=[before]))
    with pytest.raises(Conflict,match="图标设置"):
        studio.changes.review([before],"撤回过期请求",job())
    with pytest.raises(Conflict,match="图标设置"):
        studio.resolve(before)
    valid,_,_=exports._parse({"items":[before]})
    with pytest.raises(Conflict,match="图标设置"):
        exports._entry(studio.i,valid[0],studio.i.db.file(before["key"],"file"))
    assert not studio.i.db.entries("scheme")
    assert draft(studio,D)==new
    assert studio.i.base.verify(live=True)==[]


def test_removing_during_render_prevents_atomic_publish(studio,qa,monkeypatch):
    """A user can discard from the pending tab while a conversion runs."""
    from hpr.store import draft_revision
    ref=import_id(studio.media,artfile(qa))
    staged(studio,L,ref)
    old=draft(studio,L)
    rev=draft_revision(old)
    original=studio.changes.edits.prepare
    def remove_after_encoding(src,path,*args):
        result=original(src,path,*args)
        if path.name==Path(L).name:
            assert studio.action("discard",dict(items=[selector(L,sha=old["sha256"],draftRev=rev)]))==1
        return result
    monkeypatch.setattr(studio.changes.edits,"prepare",remove_after_encoding)
    with pytest.raises(Conflict,match="转换期间"):
        studio.stage([selector(D,source=ref,draftRev=None),selector(L,source=ref,draftRev=rev)],job())
    assert studio.i.db.entries("draft")=={}
    assert studio.i.base.verify(live=True)==[]


def test_reviewing_current_revision_survives_undo(studio,qa):
    from hpr.store import draft_revision
    ref=import_id(studio.media,artfile(qa))
    staged(studio,L,ref)
    old=draft(studio,L)
    selected=selector(L,sha=old["sha256"],draftRev=draft_revision(old),**{"from":"draft"})
    plan=review(studio,[selected])
    applied=studio.changes.apply(plan,job())
    assert not draft(studio,L)
    assert digest(studio.i.game/L)==old["sha256"]
    undo=review(studio,[selector(L,id=applied["id"],**{"from":"history"})])
    studio.changes.apply(undo,job())
    assert studio.i.base.verify(live=True)==[]

