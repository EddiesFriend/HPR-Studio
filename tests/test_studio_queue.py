"""Deferred consent, live guards, durable queue reconciliation and shutdown."""
from concurrent.futures import ThreadPoolExecutor
import threading
import time

import pytest

from hpr import vault
from hpr.tasks import Jobs, Task
from hpr.store import stamped
from research.qa_studio_fixtures import A, B, KA, KB, hashes, lab, same_stamp, tiny, wait


def until(predicate, timeout=6):
    deadline=time.monotonic()+timeout
    while not predicate():
        assert time.monotonic()<deadline, "Background operation did not reach expected state"
        time.sleep(.02)


def queued(lab,monitor=False):
    studio=lab.start(monitor=monitor)
    lab.run("backup")
    lab.running=True
    lab.stage()
    review=lab.review()
    assert review["running"] and not review["canHot"]
    lab.run("apply","conflict",id=review["id"],mode="now")
    lab.run("apply","conflict",id=review["id"],mode="live",left=True)
    result=lab.run("apply",id=review["id"],mode="after")
    assert result=={"queued":True,"id":review["id"]}
    assert studio.i.db.get("queue",review["id"])["state"]=="waiting"
    return studio,review["id"]


def test_numeric_media_review_preserves_existing_queue_and_progress(lab,monkeypatch):
    studio=lab.start()
    lab.run("backup")
    lab.stage()
    name=studio.i.db.assets()[KA]["name"]
    assert name and name!=KA[1:]
    review=lab.review()
    assert review["items"][0]["name"]==KA[1:]
    lab.run("apply",id=review["id"],mode="after")
    queued_plan=studio.i.db.get("queue",review["id"])
    # The exact approval remains available for replay, even after restart.
    assert queued_plan["items"][0]["name"]==name and stamped(queued_plan)==queued_plan
    lab.close()
    studio=lab.start()
    task=Task("排队","queue_apply")
    progress=[]
    monkeypatch.setattr(task,"update",lambda _fraction,detail:progress.append(detail))
    studio.changes.drain(review["id"],task)
    assert [s for s in progress if s.startswith("复核确认过的目标 · ")]==["复核确认过的目标 · "+KA[1:]]
    assert not studio.i.db.entries("queue")
    assert hashes(lab.game)[A]==review["items"][0]["after"]


@pytest.mark.parametrize("key,expected",[("v1254886","1254886"),("l1259204","1259204"),
                                          ("d1273749","原有名称"),("aCAT_5","原有名称")])
def test_approved_target_name_is_stable_across_variants(key,expected):
    from hpr.changes import target_name
    assert target_name({"key":key,"name":"原有名称"})==expected


def test_monitor_waits_for_exit_grace_and_pause_then_once(lab):
    baseline=hashes(lab.game)
    studio,tid=queued(lab,monitor=True)
    until(lambda:studio.state()["gameOn"])
    assert studio.changes.drain(tid,Task("延迟","queue_apply")) is None
    assert studio.action("pause",{"paused":True})
    lab.running=False
    until(lambda:not studio.state()["gameOn"])
    time.sleep(4.7)
    assert hashes(lab.game)==baseline and studio.i.db.get("queue",tid)["state"]=="waiting"
    assert not studio.action("pause",{"paused":False})
    until(lambda:not studio.i.db.get("queue",tid))
    assert (lab.game/A).read_bytes()==tiny(A,0x07e0)
    assert hashes(lab.game)[B]==baseline[B]
    assert len(studio.i.vault.history())==1
    assert not studio.i.db.entries("draft")


def test_queue_pause_remains_in_effect_after_restart(lab):
    first,tid=queued(lab)
    first.action("pause",{"paused":True})
    lab.close()
    lab.running=False
    second=lab.start()
    assert second.i.db.get("queue",tid)["state"]=="waiting"
    assert second.state()["paused"], "A paused queue was reactivated on application restart"


def test_application_does_not_replace_a_queued_draft(lab):
    studio,tid=queued(lab)
    expected=studio.i.db.get("queue",tid)["items"][0]["after"]
    with pytest.raises(vault.Conflict):
        studio.action("discard",{"items":[dict(key=KA,sha=expected)]})
    replacement=lab.input(color=0x001f)
    lab.run("stage","conflict",items=[replacement])
    lab.running=False
    studio.changes.drain(tid,Task("排队","queue_apply"))
    assert hashes(lab.game)[A]==expected


def test_duplicate_queue_and_single_cancel(lab):
    initial=hashes(lab.game)
    studio,tid=queued(lab)
    other=lab.review()
    lab.run("apply","conflict",id=other["id"],mode="after")
    studio.action("unqueue",{"id":tid})
    lab.running=False
    assert not studio.i.db.entries("queue")
    assert studio.changes.drain(tid,Task("排队","queue_apply")) is None
    assert hashes(lab.game)==initial and studio.i.db.entries("draft")
    with pytest.raises(vault.Conflict):
        studio.action("unqueue",{"id":tid})


def test_deferred_external_change_is_blocked_and_not_retried(lab):
    studio,tid=queued(lab)
    lab.running=False
    same_stamp(lab.game/A,tiny(A,0x001f))
    with pytest.raises(vault.Conflict):
        studio.changes.drain(tid,Task("排队","queue_apply"))
    assert studio.i.db.get("queue",tid)["state"]=="blocked"
    assert (lab.game/A).read_bytes()==tiny(A,0x001f)
    lab.close()
    reopened=lab.start()
    assert reopened.changes.drain(tid,Task("排队","queue_apply")) is None
    assert not reopened.i.vault.history()
    assert (lab.game/A).read_bytes()==tiny(A,0x001f)


def test_reconcile_fs_commit_after_index_failure(lab,monkeypatch):
    first,tid=queued(lab)
    lab.running=False
    def interrupted(plan,job):
        raise OSError("simulated failure saving committed index")
    monkeypatch.setattr(first.changes,"_finish",interrupted)
    with pytest.raises(vault.Conflict,match="已写入"):
        first.changes.drain(tid,Task("排队","queue_apply"))
    assert first.i.db.get("queue",tid)
    assert first.i.vault.history()[0]["state"]=="committed"
    lab.close()
    second=lab.start()
    assert not second.i.db.entries("queue") and not second.i.db.entries("draft")
    assert second.i.db.file(KA,"file")["sha256"]==hashes(lab.game)[A]
    assert len(second.i.vault.history())==1
    assert second.changes.drain(tid,Task("排队","queue_apply")) is None


def test_applying_without_commit_never_auto_replays(lab):
    first,tid=queued(lab)
    plan=first.i.db.get("queue",tid)
    first.i.db.put("queue",tid,stamped({**plan,"state":"applying"}))
    assert first.i.db.get("queue",tid)["state"]=="applying"
    lab.close()
    lab.running=False
    second=lab.start()
    assert second.i.db.get("queue",tid)["state"]=="blocked"
    assert second.changes.drain(tid,Task("排队","queue_apply")) is None
    assert not second.i.vault.history() and (lab.game/A).read_bytes()==tiny(A)


@pytest.mark.parametrize("protected",[False,True])
def test_studio_close_cancels_prepare_but_drains_commit(lab,monkeypatch,protected):
    initial=hashes(lab.game)
    studio=lab.start()
    lab.run("backup")
    lab.stage(A,B)
    plan=lab.review(KA,KB)
    enter=threading.Event()
    release=threading.Event()
    obj=studio.i.vault if protected else studio.changes.edits
    name="_install" if protected else "validate"
    original=getattr(obj,name)
    def hold(*args,**kwargs):
        enter.set()
        assert release.wait(5), "Test failed to release worker"
        return original(*args,**kwargs)
    monkeypatch.setattr(obj,name,hold)
    task=studio.jobs.get(studio.action("apply",{"id":plan["id"]})["job"])
    with ThreadPoolExecutor(1) as pool:
        try:
            assert enter.wait(4)
            assert bool(task.public()["canCancel"]) != protected
            shutting=pool.submit(lab.close)
            until(lambda:studio.jobs.closing,timeout=2)
            assert not shutting.done()
            assert task.cancelled()!=protected
            with pytest.raises(vault.Busy):
                studio.jobs.submit("new","关闭期间拒绝",lambda t:None)
        finally:
            release.set()
        shutting.result(timeout=6)
    result=wait(task)
    reopened=lab.start()
    assert not reopened.i.vault.pending_recovery()
    if protected:
        assert result["status"]=="done",result
        assert all(hashes(lab.game)[rel]!=initial[rel] for rel in (A,B))
        assert len(reopened.i.vault.history())==1 and not reopened.i.db.entries("draft")
    else:
        assert result["status"]=="cancelled",result
        assert hashes(lab.game)==initial and len(reopened.i.db.entries("draft"))==2


def test_jobs_cancel_waiting_dedupe_and_capacity_without_stalling_previews():
    jobs=Jobs()
    started=threading.Event()
    release=threading.Event()
    seen=[]
    def hold(task):
        started.set()
        assert release.wait(5)
        task.check()
    def run(task):
        seen.append(task.action)
        return task.action
    try:
        lead=jobs.submit("scan","扫描",hold,key="scan")
        assert started.wait(3)
        assert jobs.submit("scan","重复扫描",run,key="scan")==lead
        preview=jobs.submit("play","预览",run,parallel=True)
        assert wait(jobs.get(preview))["result"]=="play"
        ids=[jobs.submit("draft","草稿",run) for _ in range(19)]
        with pytest.raises(vault.Busy):
            jobs.submit("excess","超额任务",run)
        for key in ids:
            assert jobs.get(key).cancel()
        release.set()
        for key in ids:
            assert wait(jobs.get(key))["status"]=="cancelled"
        assert wait(jobs.get(lead))["status"]=="done"
        assert seen==["play"]
    finally:
        release.set()
        jobs.close()
