"""Batch suggestions confer no write or staging privileges."""
from concurrent.futures import CancelledError
from pathlib import Path
from PIL import Image
import pytest

from hpr import bulk
from hpr.snapshot import digest
from hpr.tasks import Task
from research.qa_studio_fixtures import lab, put, tiny, A, B


@pytest.mark.parametrize("kind,name,key,version", [
    ("loading", "1259204.png", "l1259204", ""),
    ("loading", "l1259205.版本2.webp", "l1259205", ""),
    ("loading", "1259204-海边.jpeg", "l1259204", ""),
    ("loading", "1259204.raw.png", "", ""),
    ("loading", "1259204_1259205.bndl", "", ""),
    ("loading", "d1259204.jpg", "", ""),
    ("loading", "l125920400.png", "", ""),
    ("loading", "1259204测试.png", "", ""),
    ("loading", "热力追踪 - 1259204.jpeg", "", ""),
    ("video", "1254891_4K.mp4", "v1254891", "4k"),
    ("video", "1254891-std.BIK", "v1254891", "std"),
    ("video", "V1254891_普通.mp4", "v1254891", "std"),
    ("video", "1254891-版本二.mp4", "v1254891", ""),
    ("video", "无标题.mp4", "", ""),
    ("decal", "TEX_1286748_1286749_DL.png", "d1286748", ""),
    ("decal", "TEX_1286748_1286749_DL-D.dds", "", ""),
    ("decal", "1286748-I.png", "", ""),
    ("decal", "1286748 - 海洋.png", "d1286748", ""),
    ("decal", "TEX_1286748_1286750_DL.png", "", ""),
])
def test_identify(kind,name,key,version):
    keys={"l1259204","l1259205","v1254891","d1286748"}
    assert bulk.identify(name,kind,{"tex_1286748_1286749_dl":"d1286748"},keys)==(key,version)


def test_multi_file_suggestions_partial_read_and_undo(lab):
    db=lab.start().i.db
    lab.run("backup")
    expected=[digest(lab.game/r) for r in (A,B)]
    paths=[put(lab.home/(Path(rel).stem+"-名称.BNDL"),tiny(rel,0x7E0))
           for rel in (B,A)]
    broken=put(lab.home/"broken.png",b"invalid image")
    paths.append(broken)
    result=lab.run("gather",paths=list(map(str,paths)),kind="loading")
    assert result[-1]["error"] and "source" not in result[-1]
    assert not db.entries("draft") and [r["key"] for r in result]==["l1259205","l1259204",""]
    items=[dict(key=r["key"],source=r["source"]["id"],params=dict(passthrough=True),draftSha=None,
                baseSha=db.file(r["key"],"file")["sha256"]) for r in result[:2]]
    fail=lab.run("stage",items=[*items,items[0]],expected="conflict")
    assert "重复目标" in fail["error"] and not db.entries("draft")
    lab.run("stage",items=items)
    assert len(db.entries("draft"))==2
    assert [digest(lab.game/r) for r in (A,B)]==expected
    stale=lab.run("stage",items=items,expected="conflict")
    assert "待用版本已变化" in stale["error"]
    review=lab.review("l1259204","l1259205")
    installed=lab.run("apply",id=review["id"])
    assert installed["count"]==2 and not db.entries("draft")
    review=lab.review("l1259204","l1259205",id=installed["id"],**{"from":"history"})
    lab.run("apply",id=review["id"])
    assert [digest(lab.game/r) for r in (A,B)]==expected


@pytest.mark.parametrize("paths",[[],[None],[1],"abc",["foo"]*129])
def test_limits(lab,paths):
    lab.start()
    assert "128" in lab.run("gather",paths=paths,kind="loading",expected="conflict")["error"]


def test_cancel_and_stale_source(lab):
    studio=lab.start()
    path=lab.home/"1259204.PNG"
    Image.new("RGB",(399,95),"red").save(path)
    path2=lab.home/"新候选.webp"
    Image.new("RGB",(201,209),"green").save(path2)
    data={"paths":[str(path),str(path2)],"kind":"loading"}
    t=Task("读取", "gather")
    t.cancel()
    with pytest.raises(CancelledError):
        bulk.inspect(studio.i,studio.media,data,t)
    result=lab.run("gather",**data)
    assert result[0]["key"]=="l1259204" and not result[1]["key"]
    assert result[0]["source"]["info"]["width"]==399
    assert result[1]["source"]["info"]["format"]=="WEBP"
    item=dict(key="l1259204",source=result[0]["source"]["id"],baseSha="0"*64)
    assert "已变化" in lab.run("stage",items=[item],expected="conflict")["error"]
    del item["baseSha"]
    Image.new("RGB",(399,95),"yellow").save(path)
    assert "已改变" in lab.run("stage",items=[item],expected="conflict")["error"]
    assert not studio.i.db.entries("draft")

