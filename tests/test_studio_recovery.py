"""Reopen the on-disk state after torn metadata, interruptions and external edits."""
import stat

import pytest

from hpr import snapshot, vault
from hpr.tasks import Task
from research.qa_studio_fixtures import (
    A, B, KA, KB, change, commit, hashes, lab, mark_pending, mini, put, wait
)


def reopen(v):
    return vault.Vault(snapshot.Snapshot(v.base.path),v.game,v.root)


def test_recover_rejects_external_same_content_different_identity(mini):
    initial=hashes(mini.game)
    pending=mark_pending(mini,commit(mini,change(mini,A),change(mini,B)))
    current=mini.game/B
    external=put(mini.root/"external.BNDL",current.read_bytes())
    applied_identity=current.stat().st_ino
    external.replace(current)
    assert current.stat().st_ino!=applied_identity
    third_party=snapshot.digest(current)
    second=reopen(mini)
    with pytest.raises(vault.Conflict):
        second.recover(pending["id"])
    assert snapshot.digest(current)==third_party and hashes(mini.game)[A]==initial[A]
    assert second.pending_recovery()[0]["state"]=="interrupted"
    assert not list(mini.game.rglob("*.tmp"))


def test_recover_bad_before_copy_repair_and_retry(mini):
    initial=hashes(mini.game)
    pending=mark_pending(mini,commit(mini,change(mini,A),change(mini,B)))
    applied=hashes(mini.game)
    before=mini.objects/initial[A]
    before.chmod(stat.S_IWRITE)
    raw=before.read_bytes()
    before.write_bytes(b"partial")
    before.chmod(stat.S_IREAD)
    with pytest.raises(vault.Conflict):
        reopen(mini).recover(pending["id"])
    assert hashes(mini.game)=={A:applied[A],B:initial[B]}
    before.chmod(stat.S_IWRITE)
    before.write_bytes(raw)
    before.chmod(stat.S_IREAD)
    assert reopen(mini).recover(pending["id"])["state"]=="rolled_back"
    assert hashes(mini.game)==initial and not mini.pending_recovery()


def test_recovery_with_unfamiliar_stage_preserves_it(mini):
    pending=mark_pending(mini,commit(mini))
    stage=put(mini._stage(mini.game/A,pending["id"]),b"aborted or unrelated contents")
    applied=hashes(mini.game)
    with pytest.raises(vault.Conflict):
        reopen(mini).recover(pending["id"])
    assert stage.read_bytes()==b"aborted or unrelated contents"
    assert hashes(mini.game)==applied and mini.pending_recovery()


def test_damaged_recovery_missing_armed_is_not_success(mini):
    pending=mark_pending(mini,commit(mini))
    pending.pop("armed")
    vault.save_json(mini.journal(pending["id"]),pending)
    applied=hashes(mini.game)
    with pytest.raises((ValueError,vault.Conflict,OSError)):
        reopen(mini).recover(pending["id"])
    assert hashes(mini.game)==applied
    assert vault.read_json(mini.journal(pending["id"]))["state"]!="rolled_back"


def test_recovery_after_anchor_detach_stays_blocked(lab):
    studio=lab.start()
    lab.run("backup")
    v=studio.i.vault
    pending=mark_pending(v,commit(v))
    applied=hashes(lab.game)
    anchor=studio.i.db.get("system","anchor")
    studio.i.db.put("system","anchor",{**anchor,"id":"0"*64})
    with pytest.raises((ValueError,vault.Conflict,OSError)):
        v.recover(pending["id"])
    assert hashes(lab.game)==applied and v.pending_recovery()


def test_recovery_cross_seal_or_wrong_job_id_does_not_write(mini):
    pending=mark_pending(mini,commit(mini))
    original=hashes(mini.game)
    for patch in ({"seal":"f"*64},{"id":"e"*32}):
        vault.save_json(mini.journal(pending["id"]),{**pending,**patch})
        with pytest.raises((ValueError,vault.Conflict,OSError)):
            reopen(mini).recover(pending["id"])
        assert hashes(mini.game)==original


def test_truncated_journal_keeps_library_readable_and_writes_blocked(lab):
    first=lab.start()
    lab.run("backup")
    lab.stage()
    corrupt=put(first.i.vault.journal("a"*32),b'{"id":')
    original=hashes(lab.game)
    lab.close()
    second=lab.start()
    data=second.library()
    assert data["assets"] and data["details"]["problems"]
    with pytest.raises((ValueError,vault.Conflict,OSError)):
        second.i.check_install()
    assert corrupt.read_bytes()==b'{"id":' and hashes(lab.game)==original


def deferred_pair(lab):
    studio=lab.start()
    lab.run("backup")
    lab.stage(A,B)
    tid=lab.review(KA,KB)["id"]
    lab.run("apply",id=tid,mode="after")
    db=studio.i.db
    return db,tid,db.get("queue",tid)


@pytest.mark.parametrize("corruption",["wrong-id","wrong-mode","incomplete","missing-label"])
def test_bad_persisted_plan_stays_cancellable_without_writing(lab,corruption):
    db,tid,plan=deferred_pair(lab)
    original=hashes(lab.game)
    if corruption=="wrong-id":
        plan["id"]="0"*32
    elif corruption=="wrong-mode":
        plan["mode"]="now"
    elif corruption=="incomplete":
        plan["items"].pop()
    elif corruption=="missing-label":
        plan.pop("label")
    db.put("queue",tid,plan)
    lab.close()
    studio=lab.start()
    try:
        studio.changes.drain(tid,Task("排队","queue_apply"))
    except (ValueError,vault.Conflict,OSError):
        pass
    assert hashes(lab.game)==original and not studio.i.vault.history()
    record=studio.i.db.get("queue",tid)
    assert record and record["state"]=="blocked" and record.get("error")
    assert record["id"]==tid and record.get("label")
    assert studio.action("unqueue",{"id":tid})
    assert not studio.i.db.entries("queue") and len(studio.i.db.entries("draft"))==2


def test_truncated_queue_row_does_not_disable_access_to_library(lab):
    db,tid,plan=deferred_pair(lab)
    with db.transaction() as c:
        c.execute("UPDATE kv SET data=? WHERE section='queue' AND id=?",('{"state":',tid))
    original=hashes(lab.game)
    lab.close()
    studio=lab.start()
    data=studio.library()
    assert data["assets"] and data["queue"]
    entry,=data["queue"]
    assert entry["state"]=="blocked" and entry.get("error") and entry["id"]==tid
    assert studio.action("unqueue",{"id":tid})
    assert not studio.i.db.entries("queue") and hashes(lab.game)==original


def test_immediate_commit_with_index_interruption_reconciles_after_restart(lab,monkeypatch):
    first=lab.start()
    lab.run("backup")
    lab.stage(A,B)
    unrelated=first.i.db.get("draft",KB+".file")
    plan=lab.review()
    def crash_after_files(plan,job):
        raise OSError("simulated index update unavailable")
    monkeypatch.setattr(first.changes,"_finish",crash_after_files)
    request=first.action("apply",{"id":plan["id"]})
    state=wait(first.jobs.get(request["job"]))
    journal,=first.i.vault.history()
    assert journal["state"]=="committed"
    expected=plan["items"][0]["after"]
    assert hashes(lab.game)[A]==expected
    assert first.i.db.get("finishing",plan["id"])
    lab.close()
    second=lab.start()
    assert not second.i.db.entries("finishing")
    assert second.i.db.file(KA,"file")["sha256"]==expected
    assert second.i.db.get("draft",KB+".file")==unrelated
    assert not second.i.db.get("draft",KA+".file"), "Already applied version stayed in drafts after restart"
    assert len(second.i.vault.history())==1
    assert state["status"]=="done" or any(s in state["error"] for s in ("已写入","已应用","已提交"))
