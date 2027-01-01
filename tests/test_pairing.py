"""Shared picker edits using local pre-takeover assets in isolated profiles."""
from pathlib import Path
import shutil

import pytest
from PIL import Image, ImageDraw

from research.qa_studio_fixtures import lab, ROOT, hashes
from hpr import category_icon
from hpr.snapshot import digest

D4 = "d1286750"
D5 = "d1286748"
K4 = 1286789
K5 = 1286792
P = "DECALLIBRARY/CAT_10_0_UI.BIN"
T = {D4:"DECALLIBRARY/TEX_1286750_1286751_DL.BIN",D5:"DECALLIBRARY/TEX_1286748_1286749_DL.BIN"}


@pytest.fixture
def real(lab):
    initial = ROOT / "backup/2027-01-01/game"
    if not (initial/P).is_file():
        pytest.skip("需要本机的接管前样本")
    for rel in [*T.values(),P]:
        shutil.copyfile(initial/rel,lab.game/rel)
    shutil.copyfile(ROOT/"RESOURCE_MAP/decals.json",lab.root/"RESOURCE_MAP/decals.json")
    lab.start()
    lab.run("backup")
    return lab


def draw(lab, k, color="#00a6cd", paired=True):
    p=lab.home / (k+color+".png")
    img=Image.new("RGBA",(497,231))
    ImageDraw.Draw(img).rounded_rectangle((30,13,343,209),radius=50,fill=color)
    img.save(p)
    ref=lab.run("import",path=str(p),kind="picture")
    return {"key":k,"source":ref["id"],"params":{"icon":paired,"picker":paired}}


def write(lab, *keys, kind="draft", tid=None):
    s=[{"key":k,"from":kind,"id":tid} for k in keys]
    review=lab.run("review",items=s)
    outcome=lab.run("apply",id=review["id"])
    return review,outcome["id"]


def test_batch_merged_and_only_one_history_slot(real):
    before=hashes(real.game,P,*T.values())
    real.run("stage",items=[draw(real,D4),draw(real,D5,"#bb55aa")])
    review,tid=write(real,D4,D5)
    assert len(review["items"])==3
    icon=review["items"][-1]
    assert icon["from"]=="icons" and set(icon["iconIds"])=={K4,K5}
    assert set(icon["owners"])=={D4,D5}
    page=real.game/P
    initial=real.studio.i.base.verified_file(P)
    for k,i in [(D4,K4),(D5,K5)]:
        assert category_icon.export(page,icon_id=i)==category_icon.export(real.game/T[k])
    full=hashes(real.game,P,*T.values())
    write(real,D4,kind="history",tid=tid)
    assert digest(real.game/T[D5])==full[T[D5]]
    assert category_icon.diff(page,initial)==(K5,)
    write(real,D5,kind="baseline")
    assert hashes(real.game,P,*T.values())==before


def test_current_scheme_preserves_cat_even_if_different(real):
    original=real.studio.i.base.verified_file(P)
    page=real.game/P
    src=category_icon.replace_tex_icon(real.game/T[D5],Image.new("RGBA",(130,120),"#0cacf0"))
    page.write_bytes(category_icon.sync(page,[src]))
    real.run("scan",deep=True)
    mixed=hashes(real.game,P,*T.values())
    scheme=real.run("scheme",name="单独的选择页",items=[{"key":D5,"from":"current"}])
    first=real.review(D5,**{"from":"baseline"})
    assert first["external"] and len(first["items"])==1 and first["items"][0]["from"]=="icons"
    real.run("apply","conflict",id=first["id"])
    tid=real.run("apply",id=first["id"],externalOK=True)["id"]
    assert digest(page)==digest(original)
    write(real,D5,kind="history",tid=tid)
    assert hashes(real.game,P,*T.values())==mixed
    write(real,D5,kind="baseline")
    write(real,D5,kind="scheme",tid=scheme["id"])
    assert hashes(real.game,P,*T.values())==mixed


def test_off_does_not_touch_shared_assets(real):
    page=real.game/P
    prior=page.read_bytes()
    real.run("stage",items=[draw(real,D4,paired=False)])
    r,_=write(real,D4)
    assert len(r["items"])==1
    assert page.read_bytes()==prior
    real.run("review","conflict",items=[{"key":"aCAT_10_0_UI","from":"baseline"}])


def test_no_silent_divergence_after_review(real):
    real.run("stage",items=[draw(real,D5)])
    first=real.review(D5)
    other=category_icon.replace_tex_icon(real.game/T[D4],Image.new("RGBA",(96,146),"#f8ca14"))
    page=real.game/P
    page.write_bytes(category_icon.sync(page,[other]))
    foreign=hashes(real.game,P,*T.values())
    real.run("apply","conflict",id=first["id"])
    assert hashes(real.game,P,*T.values())==foreign
    real.run("scan",deep=True)
    new=real.review(D5)
    assert new["external"]
    real.run("apply",id=new["id"],externalOK=True)
    assert category_icon.export(page,icon_id=K4)==category_icon.export(other)
    assert category_icon.export(page,icon_id=K5)==category_icon.export(real.game/T[D5])


def test_duplicate_update_between_review_and_commit(real):
    real.run("stage",items=[draw(real,D4)])
    first=real.review(D4)
    duplicate=real.game / "update" / P
    duplicate.parent.mkdir(parents=True)
    shutil.copyfile(real.game/P,duplicate)
    both=hashes(real.game,P,*T.values())
    real.run("apply","conflict",id=first["id"])
    real.run("review","conflict",items=[{"key":D4}])
    assert hashes(real.game,P,*T.values())==both

