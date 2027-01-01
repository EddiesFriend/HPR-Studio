"""Cosmetic-only contract, exercised entirely on private pytest fixtures.

The dummy installation deliberately includes protected files in its snapshot.
Presence in a backup must never be enough to admit them as edit targets.
"""
from types import SimpleNamespace

import pytest

from hpr import snapshot, vault
from hpr.tasks import Task
from research import qa_studio_fixtures as qa


PROTECTED = (
    qa.EXE, "bink2w64.dll", "EAStore.ini", "steam_appid.txt",
    "GAMELOGIC/CHALLENGEINSTANCES.BNDL", "GAMELOGIC/GAMEPLAY.BNDL",
    "GAMELOGIC/CHALLENGEDEFINITIONS.BNDL", "GAMELOGIC/ROADDATA.BNDL",
    "UI/LANGUAGE/0001.BNDL", "UI/SCREENS/123.BNDL", "UI/ROADMAP.BNDL",
    "TRIGGERS.BNDL", "VEHICLES/VEHICLELIST.BUNDLE", "AI/123.BNDL",
    "GAMELOGIC/BALANCINGDATA.BNDL", "GAMELOGIC/LUA.BNDL",
    "UI/MOVIES/579680.SPS", "DECALLIBRARY/ICO_1.BIN", "update/UI/LOADING/123.BNDL",
)


def _tree(root):
    return {p.relative_to(root).as_posix(): snapshot.digest(p)
            for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def sandbox(monkeypatch):
    with qa.isolated() as home:
        lab = qa.Lab(home, monkeypatch)
        try:
            for rel in PROTECTED:
                if rel != qa.EXE:
                    qa.put(lab.game / rel, b"not a media file")
            yield lab
        finally:
            lab.close()


@pytest.mark.parametrize("hot", [False, True])
def test_in_snapshot_does_not_mean_editable(sandbox, hot, monkeypatch):
    lab = sandbox
    initial = _tree(lab.game)
    save = _tree(lab.profile)
    archive = lab.home / "protected"
    snapshot.make_snapshot(archive, lab.sources)
    base = snapshot.Snapshot(archive)
    ledger = vault.Vault(base, lab.game, lab.home / "data")
    monkeypatch.setattr(vault, "running", lambda: hot)
    valid = qa.change(ledger)
    for rel in PROTECTED:
        assert rel in base.files
        with pytest.raises(vault.Conflict):
            ledger.baseline(rel, initial[rel])
        other = vault.Change(rel, valid.source, initial[rel], valid.output)
        with pytest.raises(vault.Conflict):
            ledger.commit([valid, other], "scope", qa.validate, hot=hot)
    assert not ledger.history()
    assert not list(ledger.objects.iterdir())
    assert _tree(lab.game) == initial
    assert _tree(lab.profile) == save
    assert base.verify() == []


@pytest.mark.parametrize("mode", ["now", "after"])
def test_only_selected_loading_pixels_change_and_restore(sandbox, mode):
    lab = sandbox
    initial = _tree(lab.game)
    original = (lab.game / qa.A).read_bytes()
    studio = lab.start()
    lab.run("backup")
    lab.stage(qa.A)
    lab.running = mode == "after"
    plan = lab.review(qa.KA)
    assert [item["rel"] for item in plan["items"]] == [qa.A]
    assert _tree(lab.game) == initial
    result = lab.run("apply", id=plan["id"], mode=mode)
    if mode == "after":
        assert result["queued"]
        assert studio.changes.drain(plan["id"], Task("test", "queue_apply")) is None
        assert _tree(lab.game) == initial
        lab.running = False
        result = studio.changes.drain(plan["id"], Task("test", "queue_apply"))
    current = _tree(lab.game)
    assert current.keys() == initial.keys()
    assert [rel for rel in current if current[rel] != initial[rel]] == [qa.A]
    pixels = qa.loading.inspect(original)
    start, end = pixels["offset"], pixels["offset"] + pixels["capacity"]
    edited = (lab.game / qa.A).read_bytes()
    assert edited[:start] == original[:start] and edited[end:] == original[end:]
    # A player has made progress since the backup. Restoring the artwork must
    # not rewind their save or incidentally touch any bundled gameplay data.
    (lab.profile / "save/player.bin").write_bytes(b"new, unrelated progress")
    progress = _tree(lab.profile)
    undo = lab.review(qa.KA, **{"from": "history", "id": result["id"]})
    lab.run("apply", id=undo["id"], mode="now")
    assert _tree(lab.game) == initial
    assert _tree(lab.profile) == progress
    assert not studio.i.vault.pending_recovery()
    assert not studio.i.db.entries("queue")


def test_game_check_uses_process_names_only(monkeypatch):
    def process_names(fields):
        assert fields == ["name"]
        return (SimpleNamespace(info={"name": n}) for n in names)

    monkeypatch.setattr(vault.psutil, "process_iter", process_names)
    names = [None, "HprEngine.exe", "NFS11Remastered-old.exe"]
    assert vault.running() is False
    names.append(qa.EXE.lower())
    assert vault.running() is True
