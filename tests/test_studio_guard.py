"""Commit, rollback and partial-write recovery under controlled interference."""
import stat

import pytest

from hpr import snapshot, vault
from research.qa_studio_fixtures import (
    A, B, EXE, change, commit, hashes, lab, mark_pending, mini, same_stamp, tiny
)


def after_staged(fn):
    once = True

    def run(ratio, message):
        nonlocal once
        if once and .69 <= ratio <= .71:
            once = False
            fn()
    return run


def test_commit_two_restore_timestamp(mini):
    initial = hashes(mini.game)
    timestamps = {r:(mini.game/r).stat().st_mtime_ns for r in (A,B)}
    job = commit(mini,change(mini,A),change(mini,B))
    assert job["state"]=="committed"
    assert all(initial[r] != hashes(mini.game)[r] for r in (A,B))
    commit(mini,*(mini.previous(job["id"],r) for r in (A,B)))
    assert hashes(mini.game)==initial
    assert {r:(mini.game/r).stat().st_mtime_ns for r in (A,B)} == timestamps
    assert not list(mini.game.rglob("*.tmp"))


def test_staged_change_never_reaches_target(mini):
    initial = hashes(mini.game)
    seen = []
    def disturb():
        stage, = (mini.game/A).parent.glob("*.tmp")
        same_stamp(stage,tiny(A,0x001f))
        seen.append(stage)
    with pytest.raises((vault.Conflict,ValueError,OSError)):
        commit(mini,progress=after_staged(disturb))
    assert seen
    assert hashes(mini.game)==initial, "An unapproved stage reached the live file"


def test_external_same_as_candidate_before_install_survives_cancel(mini):
    a,b = change(mini,A),change(mini,B)
    external = b.source.read_bytes()
    def interrupt():
        (mini.game/B).write_bytes(external)
        raise InterruptedError("Cancellation after external write, before first install")
    with pytest.raises((InterruptedError,vault.Conflict)):
        commit(mini,a,b,progress=after_staged(interrupt))
    assert (mini.game/A).read_bytes()==tiny(A)
    assert (mini.game/B).read_bytes()==external, "Rollback replaced an external change on an untouched item"


def test_main_version_changed_after_staging_stops_install(mini):
    initial = hashes(mini.game)
    def change_build():
        exe = mini.game/EXE
        same_stamp(exe,exe.read_bytes()[:-1]+b"2")
    with pytest.raises((vault.Conflict, ValueError)):
        commit(mini,progress=after_staged(change_build))
    assert hashes(mini.game)==initial


def test_recover_refuses_switched_install(mini):
    job = mark_pending(mini,commit(mini))
    applied = hashes(mini.game)
    exe = mini.game/EXE
    same_stamp(exe,exe.read_bytes()[:-1]+b"2")
    with pytest.raises((vault.Conflict,ValueError)):
        mini.recover(job["id"])
    assert hashes(mini.game)==applied
    assert mini.pending_recovery()


def test_seal_disappears_during_session(mini):
    initial = hashes(mini.game)
    seal = mini.base.path/"verified.json"
    seal.rename(seal.with_suffix(".withheld"))
    with pytest.raises((vault.Conflict,ValueError,OSError)):
        commit(mini)
    assert hashes(mini.game)==initial


def test_locked_second_target_does_not_touch_first(mini):
    initial = hashes(mini.game)
    a,b = change(mini,A),change(mini,B)
    with (mini.game/B).open("rb"):
        with pytest.raises((vault.Busy,OSError)):
            commit(mini,a,b)
    assert hashes(mini.game)==initial
    assert not mini.pending_recovery()


def test_readonly_second_target_does_not_touch_first(mini):
    initial = hashes(mini.game)
    a,b = change(mini,A),change(mini,B)
    file = mini.game/B
    file.chmod(stat.S_IREAD)
    try:
        with pytest.raises((vault.Busy,OSError)):
            commit(mini,a,b)
        assert hashes(mini.game)==initial
        assert not mini.pending_recovery()
    finally:
        file.chmod(stat.S_IWRITE)


def test_second_writer_excluded(mini):
    initial = hashes(mini.game)
    with mini._exclusive():
        second = vault.Vault(mini.base,mini.game,mini.root)
        with pytest.raises(vault.Busy):
            commit(second)
    assert hashes(mini.game)==initial
    assert not mini.pending_recovery()


def test_crash_after_first_install_then_recover(mini,lab,monkeypatch):
    initial = hashes(lab.game)
    stamp = (lab.game/A).stat().st_mtime_ns
    def failed_rollback(job):
        raise OSError("simulated journal outage")
    def fail_second(ratio, message):
        if .8 < ratio < .9:
            raise PermissionError("simulated second install refusal")
    with monkeypatch.context() as patch:
        patch.setattr(mini,"_rollback",failed_rollback)
        with pytest.raises(OSError):
            commit(mini,change(mini,A),change(mini,B),progress=fail_second)
    assert hashes(lab.game)[A] != initial[A] and hashes(lab.game)[B]==initial[B]
    profile = lab.profile/"save"/"player.bin"
    profile.write_bytes(b"profile data saved after process interruption")
    second = vault.Vault(snapshot.Snapshot(mini.base.path),lab.game,mini.root)
    pending, = second.pending_recovery()
    with pytest.raises(vault.Conflict):
        commit(second,change(second,B))
    second.recover(pending["id"])
    assert not second.pending_recovery() and hashes(lab.game)==initial
    assert (lab.game/A).stat().st_mtime_ns == stamp
    assert profile.read_bytes()==b"profile data saved after process interruption"


def test_access_probe_same_file_change_cannot_be_overwritten(mini,monkeypatch):
    candidate=change(mini)
    existing=mini.game/A
    external=tiny(A,0x001f)
    normal=vault._check_access
    seen=[]
    def probe(path):
        if path==existing and not seen and list(path.parent.glob("*.tmp")):
            # A second editor finishes its write while the last probe is opening.
            same_stamp(path,external)
            seen.append(path)
        normal(path)
    monkeypatch.setattr(vault,"_check_access",probe)
    with pytest.raises((vault.Conflict,OSError,vault.Busy)):
        commit(mini,candidate)
    assert seen and existing.read_bytes()==external


def test_journal_finalization_failure_rolls_back_and_can_retry(mini,monkeypatch):
    initial=hashes(mini.game)
    original=vault.save_json
    def fail_publish(path,record):
        if record["state"]=="committed":
            raise OSError("simulated failure publishing final journal state")
        return original(path,record)
    with monkeypatch.context() as patch:
        patch.setattr(vault,"save_json",fail_publish)
        with pytest.raises(OSError):
            commit(mini,change(mini,A),change(mini,B))
    assert hashes(mini.game)==initial
    assert not mini.pending_recovery() and mini.history()[0]["state"]=="rolled_back"
    assert not list(mini.game.rglob("*.tmp"))
    assert commit(mini,change(mini,B))["state"]=="committed"


def test_multi_link_target_after_review_does_not_touch_alias(mini,lab):
    initial=hashes(lab.game)
    candidate=change(mini)
    alias=lab.home/"another-editor.BNDL"
    alias.hardlink_to(lab.game/A)
    with pytest.raises(vault.Conflict):
        commit(mini,candidate)
    assert hashes(lab.game)==initial and alias.read_bytes()==tiny(A)
    assert not mini.history()
