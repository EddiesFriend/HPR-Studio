"""Selective CAT transaction edge cases in private, disposable HPR profiles.

No live installation, game process or real workspace is consulted. The test
profile deliberately starts with an unrelated, user-customized menu slot.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import shutil
import uuid

from PIL import Image
import pytest

from hpr import category_icon as ci, decals
from hpr.snapshot import digest, GAME_EXE
from hpr.tasks import Task
from hpr.vault import Conflict
from research.qa_studio_fixtures import lab, ROOT, hashes

BASE = ROOT / "backup/2027-01-01/game"
CAT = "DECALLIBRARY/CAT_10_0_UI.BIN"
D4, D5, D6 = "d1286750", "d1286748", "d1286746"
TEX = {d: f"DECALLIBRARY/TEX_{d[1:]}_{int(d[1:])+1}_DL.BIN" for d in (D4,D5,D6)}
ICO = {D4:1286789, D5:1286792, D6:1286791}


def current(app):
    return hashes(app.game, CAT, *TEX.values())


def states(app):
    return {a["key"]:a["files"]["file"] for a in app.studio.library()["assets"] if a["key"] in TEX}


def icon(page, owner):
    return ci.export(page, icon_id=ICO[owner], fmt="DDS")


def third_party(app, key, tint="#e67f28"):
    """An edit of exactly one CAT slot, made outside the mock Studio."""
    test_texture = ci.replace_tex_icon(app.game / TEX[key], Image.new("RGBA",(128,128),tint))
    path = app.game / CAT
    path.write_bytes(ci.sync(path, [test_texture]))
    return ci.export(test_texture, fmt="DDS")


def populate(lab):
    for rel in (CAT,*TEX.values()):
        if not (BASE / rel).is_file():
            pytest.skip("Requires pre-takeover resource fixtures")
        shutil.copyfile(BASE / rel, lab.game / rel)
    shutil.copyfile(ROOT/"RESOURCE_MAP/decals.json",lab.root/"RESOURCE_MAP/decals.json")
    lab.user_icon = third_party(lab, D6, "#bc2858")
    lab.initial = current(lab)
    assert icon(lab.game/CAT,D6) != ci.export(lab.game/TEX[D6],fmt="DDS")
    lab.start()


@pytest.fixture
def app(lab):
    populate(lab)
    lab.run("backup")
    sealed = lab.studio.i.base
    yield lab
    assert {k:digest(sealed.verified_file(k)) for k in lab.initial} == lab.initial


def candidate(app, key, color=None, *, sync=True, new_icon=True):
    """color None reimports identical TEX. new_icon False keeps its exact old I."""
    live = app.game/TEX[key]
    source = app.home / (uuid.uuid4().hex+".BIN")
    if color is None:
        shutil.copyfile(live,source)
    else:
        source.write_bytes(decals.replace(live,Image.new("RGBA",(128,128),color),update_icon=new_icon))
    token = app.run("import",path=str(source),kind="decal")
    return dict(key=key, source=token["id"], params=dict(passthrough=True, icon=sync, picker=sync))


def entry(key, origin="draft", tid=None):
    value = {"key":key, "from":origin}
    if tid:
        value["id"]=tid
    return value


def stage(app, *inputs):
    return app.run("stage",items=list(inputs))


def commit(app,*items, mode="now", approve=False):
    review = app.run("review",items=list(items))
    response = app.run("apply",id=review["id"],mode=mode,externalOK=approve)
    return review,response["id"]


def draft(app,key):
    return app.studio.i.db.get("draft",key+".file")


def drain(app,tid):
    return app.studio.changes.drain(tid,Task("退出后应用","queue_apply"))


def test_noop_picker_still_checks_owner_drift_before_texture_write(app):
    # TEX D/M is different but I already equals CAT. A linked request still
    # promises the user a matching final icon when consent is consumed.
    stage(app,candidate(app,D4,"#1182fc",new_icon=False))
    review = app.review(D4)
    assert [i["rel"] for i in review["items"]] == [TEX[D4]]
    third_party(app,D4)
    foreign = current(app)
    app.run("apply","conflict",id=review["id"])
    assert current(app)==foreign and draft(app,D4)


def test_queued_noop_picker_detects_icon_change_at_exit(app):
    stage(app,candidate(app,D4,"#d57320",new_icon=False))
    review,tid=commit(app,entry(D4),mode="after")
    assert [i["rel"] for i in review["items"]] == [TEX[D4]]
    third_party(app,D4)
    foreign=current(app)
    with pytest.raises(Conflict):
        drain(app,tid)
    assert current(app)==foreign
    assert app.studio.i.db.get("queue",tid)["state"]=="blocked"


def test_only_category_queue_reserves_owner_draft_against_discard(app):
    stage(app,candidate(app,D6))
    review,tid=commit(app,entry(D6),mode="after")
    assert [i["rel"] for i in review["items"]]==[CAT]
    before=draft(app,D6)
    with pytest.raises(Conflict):
        app.studio.action("discard",dict(items=[dict(key=D6, sha=before["sha256"])]))
    assert draft(app,D6)==before
    assert drain(app,tid)["count"]==1


def test_only_category_queue_reserves_owner_against_unpaired_restage(app):
    stage(app,candidate(app,D6))
    review,tid=commit(app,entry(D6),mode="after")
    assert [i["rel"] for i in review["items"]]==[CAT]
    before=draft(app,D6)
    app.run("stage","conflict",items=[candidate(app,D6,"#096aed",sync=False)])
    assert draft(app,D6)==before
    assert drain(app,tid)["count"]==1


def test_only_page_change_persists_across_restart_and_restores_old_icon(app):
    original=current(app)
    stage(app,candidate(app,D6))
    review,tid=commit(app,entry(D6),mode="after")
    assert review["items"][0]["iconIds"]==[ICO[D6]]
    app.close()
    app.start()
    result=drain(app,tid)
    assert result["count"]==1 and draft(app,D6) is None
    assert not app.studio.i.db.entries("queue")
    assert icon(app.game/CAT,D6)==ci.export(app.game/TEX[D6],fmt="DDS")
    assert current(app)[TEX[D6]]==original[TEX[D6]]
    app.close()
    app.start()
    restored,_=commit(app,entry(D6,"history",result["id"]))
    assert [i["rel"] for i in restored["items"]]==[CAT]
    assert current(app)==original and icon(app.game/CAT,D6)==app.user_icon


def test_only_category_queue_detects_unrelated_slot_drift_and_never_overwrites_it(app):
    stage(app,candidate(app,D6))
    _,tid=commit(app,entry(D6),mode="after")
    external=third_party(app,D4)
    foreign=current(app)
    with pytest.raises(Conflict):
        drain(app,tid)
    assert current(app)==foreign and draft(app,D6)
    assert app.studio.i.db.get("queue",tid)["state"]=="blocked"
    app.studio.action("unqueue",{"id":tid})
    app.run("scan",deep=True)
    review,_=commit(app,entry(D6),approve=True)
    assert review["external"] and icon(app.game/CAT,D4)==external


def test_only_category_queue_blocks_when_tex_owner_drifts(app):
    stage(app,candidate(app,D6))
    _,tid=commit(app,entry(D6),mode="after")
    target=app.game/TEX[D6]
    target.write_bytes(ci.replace_tex_icon(target, Image.new("RGBA",(128,128),"#2978ec")))
    foreign=current(app)
    with pytest.raises(Conflict):
        drain(app,tid)
    assert current(app)==foreign
    assert app.studio.i.db.get("queue",tid)["state"]=="blocked"


def test_earlier_draft_fingerprint_catches_own_icon_change_before_review(app):
    stage(app,candidate(app,D4,"#699fed"))
    third_party(app,D4,"#9c2545")
    foreign=current(app)
    app.run("scan",deep=True)
    app.run("review","conflict",items=[entry(D4)])
    assert current(app)==foreign and draft(app,D4)


def test_interleaved_selective_undo_restores_prior_custom_slot_exactly(app):
    stage(app,candidate(app,D4,"#3a78ed"),candidate(app,D5,"#c91244"),candidate(app,D6,"#b1dc2f"))
    _,first=commit(app,entry(D4),entry(D5),entry(D6))
    first_page=(app.game/CAT).read_bytes()
    stage(app,candidate(app,D4,"#5138eb"),candidate(app,D5,"#f27d10"))
    _,second=commit(app,entry(D5),entry(D4))
    second_page=(app.game/CAT).read_bytes()
    _,third=commit(app,entry(D6,"history",first),entry(D4,"history",second))
    assert icon(app.game/CAT,D6)==app.user_icon
    assert icon(app.game/CAT,D4)==icon(first_page,D4)
    assert icon(app.game/CAT,D5)==icon(second_page,D5)
    commit(app,entry(D4,"history",third))
    assert icon(app.game/CAT,D4)==icon(second_page,D4)
    assert icon(app.game/CAT,D5)==icon(second_page,D5)
    assert icon(app.game/CAT,D6)==app.user_icon
    commit(app,entry(D5,"history",second))
    assert icon(app.game/CAT,D5)==icon(first_page,D5)
    assert icon(app.game/CAT,D4)==icon(second_page,D4)
    commit(app,entry(D5,"history",first),entry(D4,"history",first))
    assert current(app)==app.initial


def test_mixed_origin_scheme_and_draft_from_one_page_keep_other_users_changes(app):
    stage(app,candidate(app,D4,"#038fea"))
    saved=app.run("scheme",items=[entry(D4)],name="最初的 4")
    frozen=app.studio.i.db.get("scheme",saved["id"])["items"][D4+".file"]
    frozen_page=app.studio.changes.edits.objects/(frozen["categorySha"]+".bin")
    external=third_party(app,D6,"#76dd3f")
    app.run("scan",deep=True)
    stage(app,candidate(app,D5,"#e5178c"))
    review,_=commit(app,entry(D4,"scheme",saved["id"]),entry(D5),approve=True)
    assert review["external"]
    assert icon(app.game/CAT,D4)==icon(frozen_page,D4)
    assert icon(app.game/CAT,D5)==ci.export(app.game/TEX[D5],fmt="DDS")
    assert icon(app.game/CAT,D6)==external and icon(frozen_page,D6)==app.user_icon


def test_scheme_and_history_refuse_a_new_baseline_with_other_tex(app):
    stage(app,candidate(app,D6,"#5b6af1"))
    scheme=app.run("scheme",items=[entry(D6)],name="第一版图案")
    _,tid=commit(app,entry(D6))
    original=app.studio.i.base.seal["manifest_sha256"]
    (app.game/GAME_EXE).write_bytes(b"QA isolated data: version number two")
    app.run("backup",newVersion=True)
    assert app.studio.i.base.seal["manifest_sha256"]!=original
    frozen=current(app)
    for src,uid in (("scheme",scheme["id"]),("history",tid)):
        app.run("review","conflict",items=[entry(D6,src,uid)])
    assert current(app)==frozen


def test_queued_icon_repair_excludes_competing_same_owner_scheme(app):
    # First save a car-only version. The queued repair then targets only CAT.
    stage(app,candidate(app,D6,"#3992e6",sync=False))
    scheme=app.run("scheme",name="单独修改车身",items=[entry(D6)])
    stage(app,candidate(app,D6))
    _,tid=commit(app,entry(D6),mode="after")
    t=Task("只读检查","review")
    with pytest.raises(Conflict):
        plan=app.studio.changes.review([entry(D6,"scheme",scheme["id"])],"其他方案",t)
        app.studio.changes.authorize(plan["id"],"now",False,False)
    assert drain(app,tid)["count"]==1


def test_identical_texture_does_not_consume_a_newer_paired_draft(app):
    # Import two versions with the same TEX hash but conflicting CAT intent.
    # Acting on an older unpaired review must not silently consume the newer one.
    original=candidate(app,D4,"#518dd8",sync=False)
    stage(app,original)
    review=app.review(D4)
    assert [i["rel"] for i in review["items"]]==[TEX[D4]]
    paired={**original,"params":{**original["params"],"icon":True,"picker":True}}
    stage(app,paired)
    newer=draft(app,D4)
    assert newer["sha256"]==review["items"][0]["after"] and newer["categorySha"]
    app.run("apply","conflict",id=review["id"])
    assert current(app)==app.initial
    assert draft(app,D4)==newer


def test_same_tex_different_category_theme_must_keep_distinct_user_draft(app):
    # Save a genuine mixed user version, change the car and menu together,
    # and later stage an icon repair whose TEX matches that scheme byte for byte.
    scheme=app.run("scheme",name="接管前各自独立的图标",items=[entry(D6,"current")])
    stage(app,candidate(app,D6,"#048fd4"))
    commit(app,entry(D6))
    old=app.studio.i.base.verified_file(TEX[D6])
    source=app.run("import",path=str(old),kind="decal")
    stage(app,dict(key=D6,source=source["id"],params=dict(icon=True,picker=True,passthrough=True)))
    pending=draft(app,D6)
    proposed=app.studio.changes.edits.objects / (pending["categorySha"]+".bin")
    assert icon(proposed,D6)!=app.user_icon
    commit(app,entry(D6,"scheme",scheme["id"]))
    assert current(app)==app.initial
    assert draft(app,D6)==pending


def test_update_shadow_for_linked_but_unchanged_texture_is_detected(app):
    # Even a CAT-only review is bound to the TEX owner the user selected.
    stage(app,candidate(app,D6))
    review=app.review(D6)
    assert [i["rel"] for i in review["items"]]==[CAT]
    override=app.game/"update"/TEX[D6]
    override.parent.mkdir(parents=True)
    override.write_bytes(ci.replace_tex_icon(app.game/TEX[D6],Image.new("RGBA",(128,128),"#258ccb")))
    app.run("apply","conflict",id=review["id"])
    assert current(app)==app.initial


def test_update_shadow_for_linked_but_unchanged_page_is_detected(app):
    stage(app,candidate(app,D4,"#73266d",new_icon=False))
    review=app.review(D4)
    assert [i["rel"] for i in review["items"]]==[TEX[D4]]
    override=app.game/"update"/CAT
    override.parent.mkdir(parents=True)
    shutil.copyfile(BASE/CAT,override)
    app.run("apply","conflict",id=review["id"])
    assert current(app)==app.initial


def test_real_icon_only_journal_exports_only_its_owner(app):
    stage(app,candidate(app,D6))
    _,tid=commit(app,entry(D6))
    result=app.run("export",items=[entry(D6,"history",tid)])
    import json
    folder=Path(result["folder"])
    record=json.loads(Path(result["manifest"]).read_text(encoding="utf8"))["items"][0]
    assert record["role"]=="CAT" and record["target"]==TEX[D6]
    outputs={slot["format"]:folder/slot["file"] for slot in record["files"]}
    assert set(outputs)=={"CAT.png","CAT.dds"} and outputs["CAT.dds"].read_bytes()==app.user_icon
    app.run("export","conflict",items=[entry(D5,"history",tid)],format="CAT.dds")


def test_paired_history_after_an_unrelated_new_version_cannot_resurrect_old_slots(app):
    stage(app,candidate(app,D6))
    _,tid=commit(app,entry(D6))
    prior=app.studio.i.base
    (app.game/GAME_EXE).write_bytes(b"QA isolated data: change installation identity")
    app.run("backup",newVersion=True)
    assert current(app)[TEX[D6]]==prior.files[TEX[D6]]["sha256"]
    after=current(app)
    app.run("review","conflict",items=[entry(D6,"history",tid)])
    app.run("export","conflict",items=[entry(D6,"history",tid)])
    assert current(app)==after


def test_queued_committed_icon_cleanup_survives_reconciliation_without_reapplying(app,monkeypatch):
    stage(app,candidate(app,D6))
    _,tid=commit(app,entry(D6),mode="after")
    def interrupted(plan,job):
        raise OSError("controlled stop after durable icon replacement")
    monkeypatch.setattr(app.studio.changes,"_finish",interrupted)
    with pytest.raises(Conflict):
        drain(app,tid)
    assert icon(app.game/CAT,D6)==ci.export(app.game/TEX[D6],fmt="DDS")
    before=current(app)
    assert len(app.studio.i.vault.history())==1
    app.close()
    app.start()
    assert not app.studio.i.db.entries("queue") and draft(app,D6) is None
    assert len(app.studio.i.vault.history())==1 and current(app)==before


def test_slot_hashes_parse_a_whole_page_once_and_use_exact_dds(app,monkeypatch):
    page=app.game/CAT
    ids=decals.inspect(page)["resource_ids"]
    expected={i:sha256(ci.export(page,icon_id=i,fmt="DDS")).hexdigest() for i in ids}
    original=decals._parse
    reads=[]
    def counted(source):
        reads.append(source)
        return original(source)
    monkeypatch.setattr(decals,"_parse",counted)
    assert ci.slot_hashes(page,reversed(ids))==expected
    assert reads==[page]
    assert ci.slot_hashes(page.read_bytes(),[ICO[D6]])=={ICO[D6]:expected[ICO[D6]]}
    for invalid in ([True],[ICO[D6],ICO[D6]],[0xFFFFFFFF]):
        with pytest.raises(decals.DecalError):
            ci.slot_hashes(page,invalid)


def test_saved_current_and_pending_fingerprints_describe_distinct_user_icons(app):
    scheme=app.run("scheme",name="当前图标",items=[entry(D6,"current")])
    saved=app.studio.i.db.get("scheme",scheme["id"])["items"][D6+".file"]
    stage(app,candidate(app,D6))
    pending=draft(app,D6)
    assert pending["sha256"]==saved["sha256"]
    assert pending["categoryBaseline"]==saved["categoryBaseline"]==app.initial[CAT]
    assert pending["categoryBefore"]==saved["categoryFingerprint"]==sha256(app.user_icon).hexdigest()
    assert pending["categoryFingerprint"]==sha256(ci.export(app.game/TEX[D6],fmt="DDS")).hexdigest()
    assert pending["categoryFingerprint"]!=saved["categoryFingerprint"]


def test_only_category_baseline_changes_in_other_version_blocks_old_scheme_and_draft(app):
    scheme=app.run("scheme",name="独立图标",items=[entry(D6,"current")])
    stage(app,candidate(app,D4,"#4f7f1a"))
    third_party(app,D6,"#207fd3")
    (app.game/GAME_EXE).write_bytes(b"QA isolated data: only a new CAT file")
    app.run("backup",newVersion=True)
    now=current(app)
    assert now[CAT]!=app.initial[CAT] and all(now[r]==app.initial[r] for r in TEX.values())
    app.run("review","conflict",items=[entry(D4)])
    app.run("review","conflict",items=[entry(D6,"scheme",scheme["id"])])
    assert current(app)==now and draft(app,D4)
    stage(app,candidate(app,D4,"#4f7f1a"))
    commit(app,entry(D4))
    assert draft(app,D4) is None


def test_before_first_backup_binding_accepts_same_cat_and_tex(lab):
    populate(lab)
    stage(lab,candidate(lab,D6))
    before=draft(lab,D6)
    assert not before["baseline"] and before["categoryBaseline"]==lab.initial[CAT]
    lab.run("backup")
    review,_=commit(lab,entry(D6))
    assert review["skipped"]==0 and review["dependencies"]=={TEX[D6]:lab.initial[TEX[D6]]}
    assert icon(lab.game/CAT,D6)!=lab.user_icon


def test_only_picker_queue_does_not_reserve_other_cars_on_the_page(app):
    stage(app,candidate(app,D6))
    _,tid=commit(app,entry(D6),mode="after")
    original=icon(app.game/CAT,D5)
    stage(app,candidate(app,D5,"#247ac1",sync=False))
    changed=draft(app,D5)["sha256"]
    commit(app,entry(D5))
    assert drain(app,tid)["count"]==1
    assert current(app)[TEX[D5]]==changed and icon(app.game/CAT,D5)==original
    assert icon(app.game/CAT,D6)==ci.export(app.game/TEX[D6],fmt="DDS")


def test_unrelated_edit_after_rescan_invalidates_consent_but_retains_user_art(app):
    stage(app,candidate(app,D4,"#ac3b72",new_icon=False))
    review=app.review(D4)
    assert review["dependencies"]=={CAT:app.initial[CAT]}
    edited=third_party(app,D5)
    app.run("scan",deep=True)
    before=current(app)
    app.run("apply","conflict",id=review["id"])
    assert current(app)==before
    commit(app,entry(D4))
    assert icon(app.game/CAT,D5)==edited and current(app)[CAT]==before[CAT]


def test_unchanged_owner_filtered_from_queued_selection_and_not_consumed(app):
    stage(app,candidate(app,D4),candidate(app,D5,"#d46937",new_icon=False),candidate(app,D6))
    unchanged=draft(app,D4)
    review,tid=commit(app,entry(D4),entry(D5),entry(D6),mode="after")
    assert review["skipped"]==1 and [s["key"] for s in review["selected"]]==[D5,D6]
    assert review["dependencies"]=={TEX[D6]:app.initial[TEX[D6]]}
    assert set(review["draftRevisions"])=={D5+".file",D6+".file"}
    assert drain(app,tid)["count"]==2
    assert draft(app,D4)==unchanged and not draft(app,D5) and not draft(app,D6)


def test_noop_dependency_changed_during_commit_rolls_back_only_own_write(app,monkeypatch):
    stage(app,candidate(app,D4,"#51c199",new_icon=False))
    review=app.review(D4)
    vault=app.studio.i.vault
    install=vault._install
    external=[]
    def interfere(staged,path,expected,new_hash):
        install(staged,path,expected,new_hash)
        if not external:
            external.append(third_party(app,D5))
    monkeypatch.setattr(vault,"_install",interfere)
    app.run("apply","conflict",id=review["id"])
    assert vault.history()[0]["state"]=="rolled_back" and draft(app,D4)
    assert icon(app.game/CAT,D5)==external[0]
    assert all(current(app)[rel]==app.initial[rel] for rel in TEX.values())
    assert not list(app.game.rglob("*.tmp"))


def test_draft_dependent_on_missing_or_swapped_picker_refuses_install(app):
    stage(app,candidate(app,D5,"#682255"))
    db=app.studio.i.db
    original=draft(app,D5)
    other=app.run("scheme",name="原样的 5",items=[entry(D5,"current")])
    alternate=db.get("scheme",other["id"])["items"][D5+".file"]
    assert alternate["categoryFingerprint"]!=original["categoryFingerprint"]
    for updates in ({"categorySha":None},{"categorySha":"0"*64},{"iconId":ICO[D4]},
                    {"categorySha":alternate["categorySha"]},
                    {"categorySha":alternate["categorySha"],"categoryFingerprint":alternate["categoryFingerprint"]}):
        db.put("draft",D5+".file",{**original,**updates})
        app.run("review","conflict",items=[entry(D5)])
    assert current(app)==app.initial and not app.studio.i.vault.history()


def test_reconciliation_preserves_newer_draft_with_same_tex_after_partial_cleanup(app,monkeypatch):
    stage(app,candidate(app,D6))
    old=draft(app,D6)
    review=app.review(D6)
    def interrupted(plan,job):
        raise OSError("controlled interruption before state refresh")
    monkeypatch.setattr(app.studio.changes,"_finish",interrupted)
    app.run("apply","conflict",id=review["id"])
    updated={**old,"params":{"icon":False,"picker":False,"passthrough":True}}
    updated={k:v for k,v in updated.items() if not k.startswith("category") and k!="iconId"}
    app.studio.i.db.put("draft",D6+".file",updated)
    before=current(app)
    app.close()
    app.start()
    assert not app.studio.i.db.entries("finishing")
    assert current(app)==before and draft(app,D6)==updated


def test_explicit_picker_off_updates_tex_i_without_touching_cat(app):
    source=app.home/"only-i.bin"
    source.write_bytes(ci.replace_tex_icon(app.game/TEX[D4],Image.new("RGBA",(128,128),"#31c4da")))
    token=app.run("import",path=str(source),kind="decal")
    stage(app,dict(key=D4,source=token["id"],params=dict(passthrough=True,icon=True,picker=False)))
    pending=draft(app,D4)
    assert "categorySha" not in pending and "category" not in pending
    before={role:ci.export(app.game/TEX[D4],role,fmt="DDS") for role in ("D","M","I")}
    review,tid=commit(app,entry(D4))
    assert not review["dependencies"] and [r["rel"] for r in review["items"]]==[TEX[D4]]
    after={role:ci.export(app.game/TEX[D4],role,fmt="DDS") for role in before}
    assert after["I"]!=before["I"] and all(after[r]==before[r] for r in ("D","M"))
    assert current(app)[CAT]==app.initial[CAT] and icon(app.game/CAT,D4)==before["I"]
    commit(app,entry(D4,"history",tid))
    assert current(app)==app.initial


def test_new_picture_can_update_tex_icon_while_preserving_user_picker(app):
    source=app.home/"change-photo.png"
    Image.new("RGBA",(180,116),"#d15363").save(source)
    token=app.run("import",path=str(source),kind="picture")
    before=ci.export(app.game/TEX[D6],fmt="DDS")
    stage(app,dict(key=D6,source=token["id"],params=dict(icon=True,picker=False)))
    scheme=app.run("scheme",name="保留用户图标",items=[entry(D6)])
    app.studio.action("discard",dict(items=[dict(key=D6,sha=draft(app,D6)["sha256"])]))
    review,_=commit(app,entry(D6,"scheme",scheme["id"]))
    assert [r["rel"] for r in review["items"]]==[TEX[D6]]
    assert ci.export(app.game/TEX[D6],fmt="DDS")!=before
    assert icon(app.game/CAT,D6)==app.user_icon and current(app)[CAT]==app.initial[CAT]


def test_auto_binding_requires_valid_explicit_switches(app,monkeypatch):
    item=candidate(app,D5,"#19a784")
    item["params"].pop("picker")
    stage(app,item)
    pending=draft(app,D5)
    assert pending["categorySha"] and pending["category"]==CAT
    def unexpected_encoding(*args,**kwargs):
        raise AssertionError("invalid switch reached an encoder")
    monkeypatch.setattr(app.studio.changes.edits,"prepare",unexpected_encoding)
    for options in ({"icon":False,"picker":True},{"picker":True},{"icon":True,"picker":1},
                    {"icon":"yes","picker":False},{"icon":True,"picker":None}):
        request={**item,"params":{"passthrough":True,**options}}
        app.run("stage","conflict",items=[request])
        assert draft(app,D5)==pending and current(app)==app.initial


def test_queued_old_review_without_a_draft_revision_blocks_before_any_write(app):
    from hpr.store import stamped
    stage(app,candidate(app,D4,"#827bed",sync=False))
    _,tid=commit(app,entry(D4),mode="after")
    db=app.studio.i.db
    plan=db.get("queue",tid)
    del plan["draftRevisions"]
    db.put("queue",tid,stamped(plan))
    with pytest.raises(Conflict):
        drain(app,tid)
    assert db.get("queue",tid)["state"]=="blocked" and draft(app,D4)
    assert current(app)==app.initial and not app.studio.i.vault.history()


def test_rebuild_preserves_channels_and_limits_history_preview_to_affected_slot(app):
    initial=states(app)
    assert all(not state["categoryModified"] for state in initial.values())
    assert initial[D6]["categoryFingerprint"]==sha256(app.user_icon).hexdigest()
    stage(app,dict(key=D6,rebuild=True,sha=app.initial[TEX[D6]]))
    pending=draft(app,D6)
    assert pending["origin"]=="rebuild"
    review,tid=commit(app,entry(D6))
    assert review["items"][-1]["owners"]==[D6]
    for role in ("D","M"):
        assert ci.export(app.game/TEX[D6],role,fmt="DDS")==ci.export(BASE/TEX[D6],role,fmt="DDS")
    assert icon(app.game/CAT,D6)==ci.export(app.game/TEX[D6],fmt="DDS")
    changed=states(app)
    assert [k for k,item in changed.items() if item["categoryModified"]]==[D6]
    assert changed[D6]["categoryFingerprint"]==pending["categoryFingerprint"]
    lookup={"from":"history","key":"aCAT_10_0_UI","variant":"file","id":tid}
    prior=app.studio.i.base.verified_file(CAT)
    assert app.studio.picker_image({**lookup,"icon":ICO[D6]})==ci.export(prior,icon_id=ICO[D6])
    with pytest.raises(Conflict):
        app.studio.picker_image({**lookup,"icon":ICO[D5]})
    commit(app,entry(D6,"history",tid))
    assert current(app)==app.initial and all(not state["categoryModified"] for state in states(app).values())


def test_rebuild_rejects_mixed_or_partial_requests_before_encoding(app,monkeypatch):
    request=dict(key=D4,rebuild=True,sha=app.initial[TEX[D4]])
    stage(app,{**request,"params":dict(icon=True,picker=True)})
    original=draft(app,D4)
    assert original["origin"]=="rebuild" and original["categorySha"]
    def unexpected_encoding(*args,**kwargs):
        raise AssertionError("invalid request reached an encoder")
    monkeypatch.setattr(app.studio.changes.edits,"regenerate_icon",unexpected_encoding)
    for patch in ({"params":{"picker":False}},{"params":{"icon":True,"picker":False}},
                  {"params":{"icon":False,"picker":True}},{"params":{"icon":True}},
                  {"params":{"icon":True,"picker":True,"passthrough":True}},
                  {"params":{"icon":1,"picker":True}},{"source":"unexpected"},{"sha":"0"*64}):
        app.run("stage","conflict",items=[{**request,**patch}])
        assert draft(app,D4)==original
    assert current(app)==app.initial


def test_picker_state_per_slot_and_per_content_cache_after_disjoint_edits(app,monkeypatch):
    app.studio._picker_cache.clear()
    original=ci.slot_hashes
    calls=[]
    def counted(raw,ids):
        calls.append(sha256(raw).hexdigest())
        return original(raw,ids)
    monkeypatch.setattr(ci,"slot_hashes",counted)
    before=states(app)
    assert calls==[app.initial[CAT]] and len(before)==3
    assert states(app)==before and calls==[app.initial[CAT]]
    first=third_party(app,D5)
    first_page=digest(app.game/CAT)
    app.run("scan",deep=True)
    middle=states(app)
    assert calls==[app.initial[CAT],first_page]
    assert all(not row["modified"] for row in middle.values())
    assert [k for k,item in middle.items() if item["categoryModified"]]==[D5]
    assert middle[D5]["categoryFingerprint"]==sha256(first).hexdigest()
    second=third_party(app,D4,"#b534aa")
    second_page=digest(app.game/CAT)
    app.run("scan",deep=True)
    latest=states(app)
    assert {k for k,row in latest.items() if row["categoryModified"]}=={D4,D5}
    assert latest[D4]["categoryFingerprint"]==sha256(second).hexdigest()
    assert latest[D5]["categoryFingerprint"]==middle[D5]["categoryFingerprint"]
    assert latest[D6]["categoryFingerprint"]==before[D6]["categoryFingerprint"]
    assert states(app)==latest and calls==[app.initial[CAT],first_page,second_page]
    assert len(app.studio._picker_cache)==2


def test_picker_state_bad_cat_is_a_local_issue_and_clears_after_recovery(app):
    before=states(app)
    page=app.game/CAT
    raw=page.read_bytes()
    try:
        page.write_bytes(raw[:153])
        app.run("scan",deep=True)
        broken=states(app)
        assert all(row.get("categoryIssue") and not row.get("categoryFingerprint") for row in broken.values())
        assert all(not row["error"] and row["sha256"]==before[k]["sha256"] for k,row in broken.items())
        assert not app.studio._picker_cache
    finally:
        page.write_bytes(raw)
        app.run("scan",deep=True)
    recovered=states(app)
    assert all(not row.get("categoryIssue") and not row["categoryModified"] and
               row["categoryFingerprint"]==before[k]["categoryFingerprint"] for k,row in recovered.items())


def test_picker_state_unknown_icon_does_not_hide_valid_siblings(app):
    import json
    db=app.studio.i.db
    item=db.file(D4,"file")
    item["info"]["resource_ids"]["I"]=0xffffffff
    with db.transaction() as conn:
        conn.execute("UPDATE files SET info=? WHERE rel=?",(json.dumps(item["info"]),TEX[D4]))
    reported=states(app)
    assert reported[D4]["categoryIssue"] and not reported[D4].get("categoryFingerprint")
    assert all(not reported[k].get("categoryIssue") and
               reported[k]["categoryFingerprint"]==sha256(icon(app.game/CAT,k)).hexdigest() for k in (D5,D6))
    assert current(app)==app.initial
