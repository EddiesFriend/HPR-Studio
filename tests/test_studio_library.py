"""User-facing flows through the real Studio action dispatcher."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import json
import stat

import pytest

from hpr import changes, loading, snapshot
from research.qa_studio_fixtures import (
    A, B, KA, KB, ROOT, hashes, lab, put, same_stamp, tiny, wait
)


def read_project(rel):
    p=ROOT/rel
    if not p.is_file():
        pytest.skip("Local experiment source not retained in this checkout")
    assert p.resolve()==p and p.is_relative_to(ROOT)
    return p.read_bytes()


@pytest.mark.parametrize("mode",["direct","picture"])
def test_real_loading_copy_import_apply_scheme_and_restore(lab,mode):
    source=read_project("tmp/loading/1259204-A.BNDL")
    (lab.game/A).write_bytes(source)
    original=hashes(lab.game)
    studio=lab.start()
    lab.run("backup")
    if mode=="direct":
        payload=read_project("tmp/loading/1259204-B.BNDL")
        entry=lab.input(payload=payload)
        expected=sha256(payload).hexdigest()
    else:
        picture=put(lab.home/"用户截图.jpg",read_project("evidence/reference/roadsters.jpg"))
        loaded=lab.run("import",kind="picture",path=str(picture))
        entry=dict(key=KA,source=loaded["id"],params={"fit":"cover"})
        expected=None
    lab.run("stage",items=[entry])
    assert hashes(lab.game)==original
    scheme=lab.run("scheme",name="道路 · 受控副本",items=[{"key":KA}])
    review=lab.review()
    assert not review["external"] and len(review["items"])==1
    if expected:
        assert review["items"][0]["after"]==expected
    else:
        expected=review["items"][0]["after"]
    receipt=lab.run("apply",id=review["id"])
    assert hashes(lab.game)=={A:expected,B:original[B]} and expected!=original[A]
    assert loading.inspect(lab.game/A)["id"]==Path(A).stem
    loading.validate(lab.game/A,source)
    recovery=lab.review(**{"from":"history","id":receipt["id"]})
    lab.run("apply",id=recovery["id"])
    assert hashes(lab.game)==original
    lab.close()
    reopened=lab.start()
    again=lab.review(**{"from":"scheme","id":scheme["id"]})
    lab.run("apply",id=again["id"])
    assert hashes(lab.game)=={A:expected,B:original[B]}
    lab.run("apply",id=lab.review(**{"from":"baseline"})["id"])
    assert (lab.game/A).read_bytes()==source
    assert not reopened.i.base.verify(live=True)
    assert not list(lab.game.rglob("*.tmp"))
    assert len(reopened.i.vault.history())==4


def test_external_same_stamp_and_data_restored_exactly(lab):
    studio=lab.start()
    lab.run("backup")
    lab.stage(A,B)
    initial=hashes(lab.game)
    review=lab.review(KA,KB)
    same_stamp(lab.game/B,tiny(B,0x001f))
    changed=hashes(lab.game)
    lab.run("apply","conflict",id=review["id"])
    assert hashes(lab.game)==changed and not studio.i.vault.history()
    lab.run("scan",deep=True)
    assert studio.i.db.file(KB,"file")["sha256"]==changed[B]
    lab.run("review","conflict",items=[dict(key=KB)])
    lab.stage(B)
    review=lab.review(KA,KB)
    assert review["external"] and [i["external"] for i in review["items"]]==[False,True]
    lab.run("apply","conflict",id=review["id"],externalOK=1)
    assert hashes(lab.game)==changed
    job=lab.run("apply",id=review["id"],externalOK=True)
    assert all(hashes(lab.game)[r]!=changed[r] for r in (A,B))
    back=lab.review(KA,KB,**{"from":"history","id":job["id"]})
    lab.run("apply",id=back["id"])
    assert hashes(lab.game)==changed
    assert snapshot.digest(studio.i.base.verified_file(B))==initial[B]


def test_invalid_duplicate_or_second_source_keeps_prior_drafts(lab):
    studio=lab.start()
    lab.run("backup")
    lab.stage(A,B)
    prior=studio.i.db.entries("draft")
    first=lab.input(A,0x001f)
    lab.run("stage","conflict",items=[first,first])
    assert studio.i.db.entries("draft")==prior
    broken=lab.input(A,0x1234)
    broken["key"]=KB
    lab.run("stage","failed",items=[first,broken])
    assert studio.i.db.entries("draft")==prior and not studio.i.vault.history()
    lab.run("review","conflict",items=[dict(key=KA),dict(key=KA)])


def test_same_stamp_changed_candidate_blocks_entire_batch(lab):
    studio=lab.start()
    lab.run("backup")
    lab.stage(A,B)
    initial=hashes(lab.game)
    plan=lab.review(KA,KB)
    draft=studio.i.db.get("draft",KB+".file")
    saved=studio.changes.edits.open(draft)
    saved.chmod(stat.S_IWRITE)
    same_stamp(saved,tiny(B,0x001f))
    saved.chmod(stat.S_IREAD)
    lab.run("apply","conflict",id=plan["id"])
    assert hashes(lab.game)==initial and not studio.i.vault.history()
    lab.run("review","conflict",items=[dict(key=KB)])


def test_review_single_use_expired_and_candidate_drift(lab):
    studio=lab.start()
    lab.run("backup")
    lab.stage()
    expired=lab.review()
    studio.changes._reviews[expired["id"]]["created"]-=1801
    lab.run("apply","conflict",id=expired["id"])
    original=lab.review()
    lab.stage(color=0x001f)
    lab.run("apply","conflict",id=original["id"])
    assert (lab.game/A).read_bytes()==tiny(A)
    latest=lab.review()
    lab.run("apply",id=latest["id"])
    lab.run("apply","conflict",id=latest["id"])
    assert (lab.game/A).read_bytes()==tiny(A,0x001f)


@pytest.mark.parametrize("extra",["UI/LOADING/1259204 - 副本.BNDL","UI/MOVIES/first cut.bik",
                                  "DECALLIBRARY/备份 TEX.BIN"])
def test_custom_extra_file_does_not_break_library(lab,extra):
    other=put(lab.game/extra,b"user's unrelated custom file")
    studio=lab.start()
    assets={a["key"]:a for a in studio.library()["assets"]}
    assert KA in assets and KB in assets
    lab.run("backup")
    assert studio.i.base.verified_file(extra).read_bytes()==other.read_bytes()
    lab.stage()
    lab.run("apply",id=lab.review()["id"])
    assert other.read_bytes()==b"user's unrelated custom file"


def test_restore_known_baseline_after_external_truncation(lab):
    studio=lab.start()
    lab.run("backup")
    baseline=hashes(lab.game)
    damaged=b"partial user mod"
    (lab.game/A).write_bytes(damaged)
    lab.run("scan",deep=True)
    assert studio.i.db.file(KA,"file")["error"]
    plan=lab.review(**{"from":"baseline"})
    assert plan["external"]
    lab.run("apply","conflict",id=plan["id"])
    assert (lab.game/A).read_bytes()==damaged
    job=lab.run("apply",id=plan["id"],externalOK=True)
    assert hashes(lab.game)==baseline and not studio.i.db.file(KA,"file")["error"]
    before=studio.i.vault.previous(job["id"],A).source
    assert before.read_bytes()==damaged


def test_hot_variants_follow_local_observation_limits():
    source=json.loads(read_project("RESOURCE_MAP/verification.json"))
    checked=[]
    for key,obs in source["observations"].items():
        if not key.startswith("v") or not obs.get("hot") or not obs.get("verifiedVariants"):
            continue
        for variant in ("std","4k"):
            tag,detail=changes.policy({"observation":obs},variant)
            assert detail
            assert tag==(obs["hot"] if variant in obs["verifiedVariants"] else None)
        checked.append(key)
    assert checked


def test_hot_mode_requires_scene_consent_and_rechecks_build(lab,monkeypatch):
    # Exercise decision logic on test files only. Neither the Steam build nor
    # a live game is asserted here. A real observation drives the policy.
    (lab.root/"RESOURCE_MAP"/"verification.json").write_bytes(read_project("RESOURCE_MAP/verification.json"))
    studio=lab.start()
    lab.run("backup")
    for job in studio.jobs.recent():
        if job["action"]=="stock":
            wait(studio.jobs.get(job["id"]))
    standin=SimpleNamespace(available=True)
    monkeypatch.setattr(studio.i,"stock",standin)
    initial=hashes(lab.game)
    lab.running=True
    lab.stage()
    review=lab.review()
    assert review["canHot"] and review["items"][0]["hot"]=="loading"
    lab.run("apply","conflict",id=review["id"],mode="live",left=1)
    standin.available=False
    lab.run("apply","conflict",id=review["id"],mode="live",left=True)
    assert hashes(lab.game)==initial and not studio.i.vault.history()
    standin.available=True
    job=lab.run("apply",id=lab.review()["id"],mode="live",left=True)
    assert job["hot"] and job["instructions"] and job["count"]==1
    assert hashes(lab.game)[B]==initial[B] and hashes(lab.game)[A]!=initial[A]

@pytest.mark.parametrize("different", [False, True])
def test_shared_picture_roundtrip_preserves_each_bundle(lab, monkeypatch, different):
    """Random assignment reuses texture bytes, never a whole target bundle."""
    from PIL import Image
    studio=lab.start()
    lab.run("backup")
    original={rel:(lab.game/rel).read_bytes() for rel in (A,B)}
    image=lab.home/"same.png"
    Image.new("RGB",(76,32),(21,56,222)).save(image)
    ref=lab.run("import",kind="picture",path=str(image))["id"]
    encodes=[]
    encode=loading.replace
    def measured(*args):
        encodes.append(args[0])
        return encode(*args)
    monkeypatch.setattr(loading,"replace",measured)
    items=[dict(key=key,source=ref,params={"fit":"contain" if different and key==KB else "cover"}) for key in (KA,KB)]
    assert lab.run("stage",items=items)["count"]==2
    assert len(encodes)==(2 if different else 1)
    assert all((lab.game/rel).read_bytes()==raw for rel,raw in original.items())
    outcome=lab.run("apply",id=lab.review(KA,KB)["id"])
    blocks=[]
    for rel,raw in original.items():
        current=(lab.game/rel).read_bytes()
        row=loading.validate(current,raw)
        assert current!=raw and row["id"]==Path(rel).stem
        blocks.append(current[row["offset"]:row["offset"]+row["capacity"]])
    assert (blocks[0]!=blocks[1])==different
    undo=lab.review(KA,KB,**{"from":"history","id":outcome["id"]})
    lab.run("apply",id=undo["id"])
    assert all((lab.game/rel).read_bytes()==raw for rel,raw in original.items())
    assert not studio.i.vault.pending_recovery()



def test_rad_introduction_is_optional_and_persists_across_sessions(lab):
    studio=lab.start()
    studio.media.rad=lab.root/"radvideo64.exe"
    assert studio.action("rad_intro",{}) is False
    studio.media.rad=None
    assert studio.action("rad_intro",{}) is True
    studio.action("pref",{"recent":[],"motion":False})
    assert studio.action("rad_intro",{}) is False
    lab.close()
    assert lab.start().action("rad_intro",{}) is False
    assert not (lab.root/"tools"/"rad"/"radvideo64.exe").exists()


def test_rad_untrusted_local_package_never_downloads_or_installs(lab,monkeypatch):
    from hpr import video_rad
    monkeypatch.setattr(video_rad,"_official_download",lambda: pytest.fail("unexpected network"))
    studio=lab.start()
    path=put(lab.home/"本地工具"/"RADTools.exe",b"not the approved archive")
    result=lab.run("rad",expected="failed",path=str(path),configure=False)
    assert "RAD" in result["error"] and studio.media.rad is None
    assert not (lab.root/"tools"/"rad"/"radvideo64.exe").exists()


def test_rad_offline_verified_package_can_resume_in_next_session(lab,monkeypatch):
    from hpr import video,video_rad
    monkeypatch.setattr(video_rad,"_official_download",lambda: pytest.fail("unexpected network"))
    monkeypatch.setattr(video,"find_rad",video_rad.find_rad)
    package=put(lab.home/"本地工具"/"RADTools.exe",read_project("tmp/video/RADTools.exe"))
    studio=lab.start()
    studio.media.rad=None
    assert studio.action("rad_intro",{}) is True
    dest=lab.root/"tools"/"rad"/"radvideo64.exe"
    assert lab.run("rad",path=str(package),configure=False)["path"]==str(dest)
    assert sha256(dest.read_bytes()).hexdigest()==video_rad.VERIFIED_RAD
    lab.close()
    assert lab.start().media.rad==dest


@pytest.mark.parametrize('response',["oversized","truncated","network-error","cancel"])
def test_rad_download_is_bounded_and_fail_closed(lab,monkeypatch,response):
    import contextlib
    import io
    from hpr import video_rad
    studio=lab.start()
    calls=[]
    size=video_rad.PACKAGE_SIZE
    data=io.BytesIO(b"x"*(size*2 if response=="oversized" else 2048))

    @contextlib.contextmanager
    def fetch():
        calls.append("get")
        if response=="network-error":
            raise OSError("test")
        try:
            yield data.read
        finally:
            calls.append("closed")

    monkeypatch.setattr(video_rad,"_official_download",fetch)
    if response=="cancel":
        with pytest.raises(video_rad.VideoCancelled):
            video_rad.verified_rad_bytes(None,None,lambda:data.tell()>0)
    else:
        assert "RAD" in lab.run("rad",configure=True,expected="failed")["error"]
    assert calls==(["get"] if response=="network-error" else ["get","closed"])
    assert data.tell()<=size+1
    assert studio.media.rad is None
    assert not (lab.root/"tools"/"rad"/"radvideo64.exe").exists()
