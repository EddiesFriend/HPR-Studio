"""Fault injection on an isolated test installation. Never point these tests at the live game."""
import os
from pathlib import Path
import shutil
import pytest
from hpr.snapshot import Snapshot, make_snapshot, digest, GAME_EXE
from hpr.vault import Change, Conflict, Busy, Vault, save_json

A = "UI/LOADING/1259204.BNDL"
B = "UI/LOADING/1259205.BNDL"


@pytest.fixture
def vault(tmp_path,monkeypatch):
    import hpr.vault as mod
    monkeypatch.setattr(mod,"running",lambda:False)
    game=tmp_path/"isolate"
    (game/"UI/LOADING").mkdir(parents=True)
    (game/"empty").mkdir()
    (game/GAME_EXE).write_bytes(b"version test")
    (game/A).write_bytes(b"earlier user A")
    (game/B).write_bytes(b"earlier user B")
    snapshot=tmp_path/"snapshot"
    make_snapshot(snapshot,{"game":game})
    return Vault(Snapshot(snapshot),game,tmp_path/"work")


def change(v,rel,blob=b"replacement"):
    import uuid
    src=v.root / (uuid.uuid4().hex+".BNDL")
    src.write_bytes(blob)
    return Change(rel,src,digest(v.target(rel)),digest(src))


def check(rel,path,base):
    assert base.is_file()
    if not path.read_bytes():
        raise ValueError("Empty")


def test_write_and_undo(vault):
    previous=(vault.game/A).stat().st_mtime_ns
    original=vault.base.files[A]["sha256"]
    log=vault.commit([change(vault,A),change(vault,B)],"test",check)
    assert (vault.game/A).read_bytes()==b"replacement"
    vault.commit([vault.previous(log["id"],A)],"undo",check)
    assert digest(vault.game/A)==original
    assert (vault.game/A).stat().st_mtime_ns==previous
    vault.commit([vault.baseline(B,digest(vault.game/B))],"restore",check)
    assert vault.base.verify(live=True)==[]
    assert vault.base.verify()==[]
    assert len(vault.history())==3


def test_mid_batch_rollback(vault,monkeypatch):
    old=vault._install
    def fail(stage,dst,*hashes):
        if dst==vault.game/B:
            raise PermissionError("second target busy")
        old(stage,dst,*hashes)
    monkeypatch.setattr(vault,"_install",fail)
    with pytest.raises(PermissionError):
        vault.commit([change(vault,A),change(vault,B)],"fault",check)
    assert vault.base.verify(live=True)==[]
    assert vault.history()[0]["state"]=="rolled_back"
    assert not list(vault.game.rglob("*.tmp"))


def test_conflict_updates_preserved(vault):
    item=change(vault,A)
    (vault.game/A).write_bytes(b"updated by mod")
    with pytest.raises(Conflict):
        vault.commit([item],"race",check)
    assert (vault.game/A).read_bytes()==b"updated by mod"
    assert not vault.history()


def test_source_change(vault):
    item=change(vault,A)
    item.source.write_bytes(b"wrong data")
    with pytest.raises(Conflict):
        vault.commit([item],"wrong",check)
    assert vault.base.verify(live=True)==[]


def test_version_change(vault):
    (vault.game/GAME_EXE).write_bytes(b"other code!!")
    with pytest.raises(Conflict):
        vault.commit([change(vault,A)],"version",check)


@pytest.mark.parametrize("bad",[GAME_EXE,"UI/LOADING/../../x.BNDL","UI/MOVIES/1.bik:meta",
                               "UI/LOADING/123.BNDL","UI/LOADING/1259204.BNDL/","D:/data.exe",
                               "DECALLIBRARY/CAT_10_0_UI.BIN","UI/LOADING/1259204.BNDL.bak"])
def test_target_boundary(vault,bad):
    with pytest.raises(Conflict):
        vault.target(bad)


def test_recovery_preserves_unknown(vault):
    log=vault.commit([change(vault,A)],"test",check)
    log["state"]="committing"
    save_json(vault.journal(log["id"]),log)
    (vault.game/A).write_bytes(b"unrecognized newer version")
    with pytest.raises(Conflict):
        vault.recover(log["id"])
    assert (vault.game/A).read_bytes()==b"unrecognized newer version"
    assert vault.pending_recovery()
    assert vault.base.verify()==[]


def test_recovery(vault):
    log=vault.commit([change(vault,A)],"test",check)
    log["state"]="committing"
    save_json(vault.journal(log["id"]),log)
    vault.recover(log["id"])
    assert not vault.pending_recovery()
    assert vault.base.verify(live=True)==[]


def test_incomplete_backup_and_cancellation(vault):
    with pytest.raises(FileExistsError):
        make_snapshot(vault.base.path,{"game":vault.game})
    with pytest.raises(InterruptedError):
        make_snapshot(vault.root/"second",{"game":vault.game}, cancel=lambda:True)
    with pytest.raises(FileNotFoundError):
        Snapshot(vault.root/"second")
    with pytest.raises(InterruptedError):
        vault.commit([change(vault,A)],"cancel",check,cancel=lambda:True)
    assert not vault.history()
    assert vault.base.verify(live=True)==[]


def test_disk_full(vault,monkeypatch):
    monkeypatch.setattr(shutil,"disk_usage",lambda _:type("Usage",(),dict(free=1)))
    with pytest.raises(Conflict):
        vault.commit([change(vault,A)],"disk",check)
    assert vault.base.verify(live=True)==[]


def test_defer_active_game(vault,monkeypatch):
    import hpr.vault as mod
    monkeypatch.setattr(mod,"running",lambda:True)
    with pytest.raises(Busy):
        vault.commit([change(vault,A)],"busy",check)
    assert vault.base.verify(live=True)==[]


def test_validation(vault):
    with pytest.raises(ValueError):
        vault.commit([change(vault,A),change(vault,B,b"")],"empty",check)
    assert vault.base.verify(live=True)==[]


@pytest.mark.skipif(os.name!="nt",reason="Windows sharing violation")
def test_shared_handle(vault):
    item=change(vault,A)
    with (vault.game/A).open("rb"):
        with pytest.raises(Busy):
            vault.commit([item],"held",check)
    assert vault.base.verify(live=True)==[]

