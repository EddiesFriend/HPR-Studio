"""Boundary checks for snapshot promotion and write preconditions."""
from concurrent.futures import CancelledError

import pytest

from hpr import discovery, snapshot, vault
from hpr.tasks import Task
from research.qa_studio_fixtures import A, B, hashes, installation_tree, lab, put


def steam(lab,state=4,build=123):
    lab.game = installation_tree(lab.home/"steamapps"/"common"/"Game")
    lab.sources["game"] = lab.game
    path = lab.home/"steamapps"/("appmanifest_"+discovery.APP_ID+".acf")
    def set_build(state=state,build=build):
        text = f'"AppState" {{"appid" "{discovery.APP_ID}" "installdir" "Game" "StateFlags" "{state}" "buildid" "{build}"}}'
        path.write_text(text,encoding="utf8")
        assert discovery.game_build(lab.game)["state"]==state
    set_build()
    return set_build


def test_partial_copy_never_promoted(lab):
    target=lab.home/"partial"
    progress=[]
    with pytest.raises(InterruptedError):
        snapshot.make_snapshot(target,lab.sources,lambda *args:progress.append(args),lambda:bool(progress))
    assert target.is_dir() and not (target/"verified.json").exists()
    with pytest.raises(FileExistsError):
        snapshot.make_snapshot(target,lab.sources)
    with pytest.raises(OSError):
        snapshot.Snapshot(target)


def test_game_change_during_profile_verification_aborts_seal(lab):
    target=lab.home/"late"
    new=lab.game/"new-asset.ini"
    def after_copy(done,total,phase,rel):
        if phase=="复核" and rel=="options.ini":
            put(new,b"new user content during profile verification")
    with pytest.raises((vault.Conflict,OSError,ValueError)):
        snapshot.make_snapshot(target,lab.sources,after_copy)
    assert new.exists() and not (target/"verified.json").exists()


def test_backup_process_restart_interrupts_takeover(lab):
    studio=lab.start()
    task=Task("备份","backup")
    def update(progress,detail):
        if progress>.1:
            lab.running=True
    task.update=update
    with pytest.raises((OSError,InterruptedError,vault.Busy,vault.Conflict,CancelledError)):
        studio.i.create(task)
    assert lab.running and not studio.i.base and not studio.i.db.get("system","anchor")


def test_last_verification_cancel_does_not_create_orphan_seal(lab):
    studio=lab.start()
    task=Task("备份","backup")
    cancelled=[]
    def update(progress,detail):
        if progress>=.94499:
            cancelled.append(task.cancel())
    task.update=update
    try:
        studio.i.create(task)
    except (InterruptedError,CancelledError):
        pass
    assert cancelled
    # Either a late cancel was rejected once sealing had started, or the
    # incomplete folder was left unsealed, never a complete unanchored backup.
    sealed=list(studio.i.backups.glob("*/verified.json"))
    if any(cancelled):
        assert not sealed and not studio.i.base
    else:
        assert len(sealed)==1 and studio.i.base


def test_installation_during_steam_update_not_anchored(lab):
    steam(lab,state=1024)
    studio=lab.start()
    with pytest.raises((ValueError,vault.Busy,vault.Conflict,OSError,InterruptedError)):
        studio.i.create(Task("备份","backup"))
    assert not studio.i.base and not studio.i.db.get("system","anchor")


def test_installation_changed_steam_build_during_backup(lab):
    update_steam=steam(lab)
    studio=lab.start()
    task=Task("备份","backup")
    def update(progress,detail):
        if progress>.1:
            update_steam(build=124)
    task.update=update
    with pytest.raises((ValueError,vault.Busy,vault.Conflict,OSError,InterruptedError)):
        studio.i.create(task)
    assert not studio.i.base and not studio.i.db.get("system","anchor")
    assert not list(studio.i.backups.glob("*/verified.json"))


def test_profile_backup_missing_stops_application_even_before_user_verify(lab):
    studio=lab.start()
    lab.run("backup")
    lab.stage(A,B)
    review=lab.review("l1259204","l1259205")
    before=hashes(lab.game)
    profile=studio.i.base.path/"profile"/"save"/"player.bin"
    profile.rename(profile.with_suffix(".temporarily-missing"))
    plan=studio.changes.authorize(review["id"],"now",False,False)
    with pytest.raises((ValueError,vault.Conflict,OSError)):
        studio.changes.apply(plan,Task("应用","apply"))
    assert hashes(lab.game)==before
    assert not studio.i.vault.history()
