"""Synthetic PC RwRaster fixtures. No game, player profile, or network access."""
from __future__ import annotations

import struct

from PIL import Image
import pytest

from hpr import loading
from research.qa_studio_fixtures import lab


def single(rid=0x00010203, name=1000001):
    size = 2048**2 // 2
    end = 256+size
    metadata = bytearray(256)
    struct.pack_into("<4s11I", metadata, 0, b"bnd2",3,1,end,1,48,128,256,end,end,8,0)
    struct.pack_into("<20I", metadata, 48, rid,0,0,0,0x30000060,0x40200000,0,0,0x40000060,
                     0x70200000,0x70000000,0x70000000,0,0,0,0,0,1,0,0)
    struct.pack_into("<I", metadata, 140, 7)
    struct.pack_into("<II4HBB", metadata, 172, 71,16,2048,2048,1,1,0,1)
    struct.pack_into("<II", metadata, 200, 128,8192)
    xml = (f'<ResourceStringTable>\n<Resource id="{rid:016x}" type="RwRaster" name="{name}"/>\n'
           '</ResourceStringTable>\n').encode("ascii")
    return bytes(metadata)+bytes(size)+xml.ljust(128,b"\0")


@pytest.mark.parametrize("mode,size", [("qhd",(2560,1440)), ("hd",(3840,2160))])
def test_truecolor_roundtrip_and_return_to_standard(tmp_path, mode, size):
    baseline = single()
    image = Image.new("RGB", size, "#32E9D1")
    image.putpixel((0, 0), (44, 255, 41))
    assert loading.spec(baseline) == "standard"
    assert loading.target(baseline, mode) == (*size, "BGRA8")
    encoded = loading.replace(baseline, image, spec=mode)
    target = tmp_path/"1000001.BNDL"
    target.write_bytes(encoded)
    info = loading.validate(target, baseline)
    assert loading.spec(target) == loading.spec(info) == mode
    assert loading.target(info, "standard") == (2048,2048,"BC1")
    assert (info["width"],info["height"],info["format"]) == (*size, "BGRA8")
    assert info["mips"] == 1 and info["capacity"] == 4*size[0]*size[1]
    assert encoded[:48] != baseline[:48] and encoded[-128:] == baseline[-128:]
    assert encoded[256:264] == bytes([41,255,44,255,209,233,50,255])
    assert loading.preview(target, raw=True).convert("RGB").tobytes() == image.tobytes()
    assert loading.preview(target,width=512).size == (512,288)
    dds = loading.export_dds(target)
    assert dds[:4] == b"DDS " and dds[128:] == encoded[256:-128]
    assert struct.unpack_from("<4I", dds, 8) == (0x100F, size[1], size[0], size[0]*4)
    assert struct.unpack_from("<8I", dds, 76) == (32,0x41,0,32,0xff0000,0xff00,0xff,0xff000000)
    del dds
    edited = loading.replace(target, Image.new("RGB",(128,72),"red"), spec=mode)
    assert loading.validate(edited, target) == info
    assert loading.preview(edited,width=256).getpixel((13,77)) == (255,0,0)
    assert loading.validate(baseline, target) == loading.inspect(baseline)
    standard = loading.replace(target, image, spec="standard")
    assert standard[:256] == baseline[:256] and standard[-128:] == baseline[-128:]
    assert loading.validate(standard, target) == loading.inspect(baseline)
    dds = loading.export_dds(standard)
    assert dds[84:88] == b"DXT1" and dds[128:] == standard[256:-128]


def test_reuse_pixels_and_change_truecolor_dimensions():
    first = single()
    second = single(0xDEADBEEF, 1000002)
    pixels = b"\x00\xff\xfe\xff" * (2560*1440)
    small = loading.with_pixels(first, pixels, spec="qhd")
    large = loading.replace(small, Image.new("RGB",(128,128),"blue"), spec="hd")
    assert loading.validate(large, small)["width"] == 3840
    assert loading.with_pixels(large, pixels, spec="qhd") == small
    another = loading.with_pixels(second, pixels, spec="qhd")
    assert loading.validate(another, second)["id"] == "1000002"
    assert another[256:-128] == small[256:-128]
    with pytest.raises(ValueError, match="头部"):
        loading.validate(another, first)
    with pytest.raises(ValueError, match="数据长度"):
        loading.with_pixels(first, pixels, spec="hd")
    with pytest.raises(ValueError, match="画质"):
        loading.target(first, "experimental")


def test_no_unknown_changes_allowed_across_modes():
    original = single()
    payload = b"\x10\x20\x30\xff" * (2560*1440)
    small = loading.with_pixels(original,payload,spec="qhd")
    changed = bytearray(small)
    for offset in (12, 20, 24, 28, 32, 36, 47, 48, 68, 71, 84, 87, 172, 180, 182, 189, 200, 204, 239):
        changed[offset] ^= 1
        with pytest.raises(ValueError):
            loading.inspect(bytes(changed))
        changed[offset] ^= 1
    changed[259] = 254
    with pytest.raises(ValueError,match="透明"):
        loading.validate(bytes(changed),original)
    changed = bytearray(original)
    changed[236] = 1
    with pytest.raises(ValueError,match="头部"):
        loading.with_pixels(bytes(changed),payload,spec="qhd")
    with pytest.raises(ValueError,match="头部"):
        loading.validate(bytes(changed),small)
    renamed = small[:-128] + small[-128:].replace(b'1000001', b'1000002')
    with pytest.raises(ValueError,match="头部"):
        loading.validate(renamed,original)


@pytest.mark.parametrize("protection", ["full", "demand"])
def test_studio_batch_rescan_queue_restore_and_switch_modes(lab, protection):
    """Write a shared surface to two different IDs, then change only one of them."""
    from hpr.tasks import Task
    from research.qa_studio_fixtures import A, B, KA, KB, hashes
    for rid, rel in enumerate((A, B), 1):
        (lab.game/rel).write_bytes(single(rid, rel.split("/")[-1][:-5]))
    initial = hashes(lab.game)
    studio = lab.start()
    lab.run("backup", mode=protection)
    picture = lab.home/"用户原图.png"
    Image.new("RGB", (96,54), "#32e9d1").save(picture)
    src = lab.run("import",kind="picture",path=str(picture))["id"]
    items = [dict(key=key,source=src,params={"quality":"qhd"}) for key in (KA,KB)]
    assert lab.run("stage",items=items)["count"] == 2
    scheme = lab.run("scheme",name="1440p",items=[{"key":KA},{"key":KB}])
    assert hashes(lab.game) == initial
    plan = lab.review(KA,KB)
    assert plan["backupCount"] == (2 if protection == "demand" else 0)
    lab.run("apply",id=plan["id"])
    lab.run("scan",deep=True)
    qhd = hashes(lab.game)
    assert qhd[A] != qhd[B]
    for path,key in ((A,KA),(B,KB)):
        row = studio.i.db.file(key, "file")
        assert loading.spec(row["info"]) == "qhd" and row["sha256"] == qhd[path]
        assert loading.inspect(lab.game/path)["id"] == key[1:]
    lab.run("stage",items=[dict(key=KA,source=src,params={"quality":"hd"})])
    lab.running = True
    plan = lab.review(KA)
    assert not plan["backupCount"]
    assert lab.run("apply",id=plan["id"],mode="after")["queued"]
    assert hashes(lab.game) == qhd
    lab.running = False
    receipt = studio.changes.drain(plan["id"],Task("已退出","queue_apply"))
    assert loading.spec(lab.game/A) == "hd" and hashes(lab.game)[B] == qhd[B]
    undo = lab.review(KA,**{"from":"history","id":receipt["id"]})
    lab.run("apply",id=undo["id"])
    assert hashes(lab.game) == qhd
    lab.run("stage",items=[dict(key=KA,source=src,params={"quality":"standard"})])
    lab.run("apply",id=lab.review(KA)["id"])
    assert loading.spec(lab.game/A) == "standard" and hashes(lab.game)[B] == qhd[B]
    lab.close()
    reopened = lab.start()
    switch = lab.review(KA,**{"from":"scheme","id":scheme["id"]})
    lab.run("apply",id=switch["id"])
    assert hashes(lab.game) == qhd
    restore = lab.review(KA,KB,**{"from":"baseline"})
    lab.run("apply",id=restore["id"])
    assert hashes(lab.game) == initial
    assert not reopened.i.vault.pending_recovery() and not lab.run("verify")["errors"]


def test_first_demand_backup_protects_preexisting_truecolor(lab):
    """A player may already use a custom HD image when Studio first takes over."""
    from research.qa_studio_fixtures import A, KA
    source = single(17,1259204)
    custom = loading.replace(source, Image.new("RGB",(128,72),"#ffa257"),spec="qhd")
    (lab.game/A).write_bytes(custom)
    studio = lab.start()
    lab.run("backup",mode="demand")
    lab.run("stage",items=[lab.input(payload=source)])
    review = lab.review(KA)
    assert review["backupBytes"] == len(custom)
    lab.run("apply",id=review["id"])
    assert (lab.game/A).read_bytes() == source
    assert studio.i.base.verified_file(A).read_bytes() == custom
    lab.run("apply",id=lab.review(KA,**{"from":"baseline"})["id"])
    assert (lab.game/A).read_bytes() == custom
