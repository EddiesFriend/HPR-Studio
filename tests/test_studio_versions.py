"""First takeover, version rollover and independent installation profiles."""
import stat
import pytest

from hpr import vault
from research.qa_studio_fixtures import (
    A, B, EXE, KA, KB, hashes, installation_tree, lab, put, same_stamp, tiny, wait
)


def asset(studio,key=KA):
    return next(a for a in studio.library()["assets"] if a["key"]==key)["files"]["file"]


def idle(studio):
    for record in studio.jobs.recent():
        if not record["finished"]:
            wait(studio.jobs.get(record["id"]))


def test_takeover_no_overwrite_no_save_restore(lab):
    initial=hashes(lab.game)
    studio=lab.start()
    assert not studio.i.base
    before=lab.run("backup")
    base=studio.i.base
    assert before["label"]=="接管前版本"
    assert before["count"]==5 and before["sources"]["profile"]["files"]==2
    assert not base.verify(live=True)
    assert not base.verify()
    assert not asset(studio)["modified"] and asset(studio)["stock"] is None
    lab.run("backup","conflict")
    assert list(studio.i.backups.iterdir())==[base.path]
    lab.stage(A,B)
    plan=lab.review(KA,KB)
    applied=lab.run("apply",id=plan["id"])
    assert applied["count"]==2 and asset(studio)["modified"] and not asset(studio)["draft"]
    save=lab.profile/"save"/"player.bin"
    save.write_bytes(b"new user progress")
    restore=lab.review(KA,KB,**{"from":"baseline"})
    lab.run("apply",id=restore["id"])
    assert hashes(lab.game)==initial
    assert not asset(studio)["modified"] and not asset(studio)["external"]
    assert save.read_bytes()==b"new user progress"
    assert lab.run("verify")["ok"] and base.seal==before


def test_queued_backup_refuses_running_game(lab):
    studio=lab.start()
    lab.running=True
    lab.run("backup","conflict")
    assert not studio.i.base and not list(studio.i.backups.iterdir())


def test_ea_build_change_without_exe_change_can_reanchor(lab):
    def version(n):
        return f'<root><buildMetaData><gameVersion version="1.0.{n}"/></buildMetaData></root>'.encode()
    installer=put(lab.game/"__Installer"/"installerdata.xml",version(1))
    studio=lab.start()
    lab.run("backup")
    first=studio.i.base
    assert studio.i.build["ea_version"]=="1.0.1"
    same_stamp(installer,version(2))
    lab.run("scan")
    assert studio.i.build["ea_version"]=="1.0.2"
    with pytest.raises(vault.Conflict):
        studio.i.check_install()
    lab.run("backup",newVersion=True)
    assert studio.i.base.path != first.path and not first.verify()
    studio.i.check_install()


def test_first_backup_can_bind_existing_draft_and_scheme(lab):
    studio=lab.start()
    lab.stage(A,B)
    scheme=lab.run("scheme",items=[dict(key=KB)],name="接管前草稿")
    lab.run("backup")
    plan=lab.run("review",items=[dict(key=KA),{"key":KB,"from":"scheme","id":scheme["id"]}])
    assert len(plan["items"])==2
    lab.run("apply",id=plan["id"])
    assert asset(studio,KA)["modified"] and asset(studio,KB)["modified"]


def test_version_switch_does_not_inherit_history_as_current(lab):
    studio=lab.start()
    lab.run("backup")
    first=studio.i.base
    lab.stage()
    done=lab.run("apply",id=lab.review()["id"])
    assert asset(studio)["previous"]==done["id"]
    exe=lab.game/EXE
    same_stamp(exe,exe.read_bytes()[:-1]+b"2")
    (lab.game/A).write_bytes(tiny(A,0x12AB))
    lab.run("scan",deep=True)
    lab.run("backup",newVersion=True)
    assert studio.i.base.path!=first.path and not first.verify()
    assert not asset(studio)["modified"]
    assert not asset(studio)["external"], "New baseline was mistaken for third-party edits"
    assert not asset(studio)["previous"], "Previous file belongs to another build"
    lab.close()
    assert not asset(lab.start())["external"]


def test_changed_profile_backup_blocks_apply_after_verification(lab):
    studio=lab.start()
    lab.run("backup")
    initial=hashes(lab.game)
    lab.stage()
    plan=lab.review()
    path=studio.i.base.path/"profile"/"save"/"player.bin"
    raw=path.read_bytes()
    path.chmod(stat.S_IWRITE)
    same_stamp(path,raw[:-1]+b"!")
    path.chmod(stat.S_IREAD)
    lab.run("verify","conflict")
    lab.run("apply","conflict",id=plan["id"])
    assert hashes(lab.game)==initial
    lab.close()
    with pytest.raises(vault.Conflict):
        lab.start().i.check_install()


def test_lost_backup_not_silently_replaced(lab):
    studio=lab.start()
    lab.run("backup")
    base=studio.i.base.path
    lab.close()
    withheld=lab.home/"withheld"
    base.rename(withheld)
    second=lab.start()
    assert not second.i.base and second.i.problems
    lab.run("backup","conflict")
    assert not list(second.i.backups.iterdir())
    lab.close()
    withheld.rename(base)
    assert lab.start().i.base.path==base


def test_profiles_separate_and_block_switch_while_queued(lab):
    other=installation_tree(lab.home/"安装 B")
    studio=lab.start()
    lab.run("backup")
    path=studio.i.data
    first=studio.i.base.path
    lab.stage()
    plan=lab.review()
    lab.run("apply",id=plan["id"],mode="after")
    idle(studio)
    lab.run("connect","conflict",path=str(other))
    assert studio.i.game==lab.game
    studio.action("unqueue",{"id":plan["id"]})
    lab.run("connect",path=str(other))
    assert not studio.i.base and not studio.i.db.entries("draft")
    assert studio.i.data.parent==path/"installs" and len(studio.i.data.name)==24
    lab.run("backup")
    assert studio.i.base.path!=first
    idle(studio)
    lab.run("connect",path=str(lab.game))
    assert studio.i.base.path==first and studio.i.data==path and asset(studio)["draft"]
