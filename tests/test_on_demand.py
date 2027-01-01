"""On-demand protection through Studio's public actions on disposable installations.

HPR_DASHBOARD_GAME and HPR_DECAL_GAME may point to local fixture directories.
Only the named resources are read, and writes are confined to the lab.
"""
from __future__ import annotations

from concurrent.futures import CancelledError
import os
from pathlib import Path
import stat

from PIL import Image
import pytest

from hpr import catalog, category_icon, dashboard, dashboard_api, decals, vault
from hpr.snapshot import GAME_EXE, digest
from hpr.tasks import Task
from research import qa_studio_fixtures as qa
from research.qa_studio_fixtures import A, B, KA, KB, lab


def _start(lab):
    studio = lab.start()
    lab.run("backup", mode="demand")
    return studio


def _inventory(lab):
    """No silent promotion of an unused resource or second archive."""
    root = lab.studio.i.backups
    assert root.resolve().is_relative_to(lab.home)
    return {p.relative_to(root): (p.stat().st_ino, p.stat().st_mtime_ns, digest(p))
            for p in root.rglob("*") if p.is_file()}


def _protected(lab, expected):
    base = lab.studio.i.base
    assert set(base.files) == {GAME_EXE, *expected}
    summary = lab.studio.library()["details"]["backup"]
    assert summary["mode"] == "demand"
    assert summary["protectedCount"] == len(expected)
    assert summary["protectedBytes"] == sum(base.files[rel]["size"] for rel in expected)
    for rel, sha in expected.items():
        path = base.verified_file(rel)
        assert path.resolve().is_relative_to(lab.studio.i.backups)
        assert not path.samefile(lab.game / rel)
        assert digest(path) == sha == base.files[rel]["sha256"]


def _batches(lab):
    return [set(batch.files) for batch in lab.studio.i.profiles if batch.asset_batch]


def _cost(lab, plan, *paths):
    assert plan["backupCount"] == len(paths)
    assert plan["backupBytes"] == sum((lab.game / p).stat().st_size for p in paths)


def _run(lab, action, **kwargs):
    """Allow enough time to validate a full group of real dashboard containers."""
    job = lab.studio.action(action, kwargs)
    state = qa.wait(lab.studio.jobs.get(job["job"]), deadline=90)
    assert state["status"] == "done", (action, state["error"])
    return state["result"]


def _reject(lab, action, **kwargs):
    # Corrupt or missing files can be discovered at open, review or commit.
    job = lab.studio.action(action, kwargs)
    state = qa.wait(lab.studio.jobs.get(job["job"]))
    assert state["status"] in ("conflict", "failed") and state["error"], state


@pytest.mark.parametrize("options", [{}, {"mode": "full"}])
def test_legacy_full_backup_keeps_all_content(lab, options):
    extra = qa.put(lab.game / "other.dat", b"unmanaged existing mod")
    studio = lab.start()
    lab.run("backup", **options)
    base = studio.i.base
    for rel in (A, B, GAME_EXE, extra.name):
        assert digest(base.verified_file(rel)) == digest(lab.game / rel)
    before = _inventory(lab)
    lab.stage()
    plan = lab.review()
    _cost(lab, plan)
    lab.run("apply", id=plan["id"])
    assert _inventory(lab) == before
    assert not lab.run("verify")["errors"]


def test_light_anchor_requires_exit_protects_profiles_and_only_hashes_exe(lab):
    extra = qa.put(lab.game / "other.dat", b"unmanaged existing mod")
    studio = lab.start()
    lab.running = True
    lab.run("backup", "conflict", mode="demand")
    assert not studio.i.base and not studio.i.db.get("system", "anchor")
    lab.running = False
    lab.run("backup", mode="demand")
    base = studio.i.base
    _protected(lab, {})
    assert base.files[GAME_EXE]["sha256"] == digest(lab.game / GAME_EXE)
    assert base.files[GAME_EXE]["size"] == (lab.game / GAME_EXE).stat().st_size
    for rel in ("options.ini", "save/player.bin"):
        archived = base.verified_file(rel, "profile")
        assert digest(archived) == digest(lab.profile / rel)
        assert not archived.samefile(lab.profile / rel)
    before = _inventory(lab)
    raw = {info[2] for info in before.values()}
    assert raw.isdisjoint(qa.hashes(lab.game, GAME_EXE, A, B, extra.name).values())
    assert not lab.run("verify")["errors"]
    lab.run("scan", deep=True)
    lab.close()
    reopened = lab.start()
    assert reopened.i.base.seal == base.seal
    _protected(lab, {})
    assert _inventory(lab) == before


def test_demand_scan_stage_review_and_cancel_do_not_capture(lab):
    studio = _start(lab)
    before = _inventory(lab)
    live = qa.hashes(lab.game)
    lab.stage(A, B)
    lab.run("scan", deep=True)
    plan = lab.review(KA, KB)
    _cost(lab, plan, A, B)
    lab.running = True
    lab.run("apply", "conflict", id=plan["id"], mode="now")
    lab.run("apply", "conflict", id=plan["id"], mode="live", left=True)
    assert lab.run("apply", id=plan["id"], mode="after")["queued"]
    studio.action("unqueue", {"id": plan["id"]})
    lab.running = False
    assert studio.changes.drain(plan["id"], Task("queue", "queue_apply")) is None
    assert not studio.i.vault.history()
    _protected(lab, {})
    assert _inventory(lab) == before and qa.hashes(lab.game) == live


def test_cancel_before_first_capture_and_skip_identical_files(lab):
    studio = _start(lab)
    before = _inventory(lab)
    live = qa.hashes(lab.game)
    lab.run("stage", items=[lab.input(A), lab.input(B, payload=(lab.game / B).read_bytes())])
    plan = lab.review(KA, KB)
    assert plan["skipped"] == 1
    _cost(lab, plan, A)
    authorized = studio.changes.authorize(plan["id"], "now", False, False)
    task = Task("test", "apply")
    assert task.cancel()
    with pytest.raises(CancelledError):
        studio.changes.apply(authorized, task)
    assert _inventory(lab) == before and qa.hashes(lab.game) == live
    assert not studio.i.db.entries("finishing")
    lab.run("apply", id=lab.review(KA, KB)["id"])
    _protected(lab, {A: live[A]})
    assert digest(lab.game / B) == live[B]


def test_demand_incremental_preserves_custom_files_schemes_history_and_progress(lab):
    # A is already customized before the first Studio session.
    (lab.game / A).write_bytes(qa.tiny(A, 0xA450))
    initial = qa.hashes(lab.game)
    studio = _start(lab)
    anchor = studio.i.base.seal["manifest_sha256"]
    lab.stage(A)
    first = lab.review(KA)
    _cost(lab, first, A)
    lab.run("apply", id=first["id"])
    _protected(lab, {A: initial[A]})
    assert studio.i.db.file(KA, "file")["baseline"] == initial[A]
    protected_a = studio.i.base.verified_file(A)
    stat = protected_a.stat()
    profile = lab.profile / "save/player.bin"
    profile.write_bytes(b"progress created after takeover")
    lab.close()
    studio = lab.start()
    _protected(lab, {A: initial[A]})
    prior = qa.hashes(lab.game)
    lab.stage(A, B, color=0x001F)
    scheme = lab.run("scheme", name="Blue", items=[{"key": KA}, {"key": KB}])
    plan = lab.review(KA, KB)
    _cost(lab, plan, B)
    transaction = lab.run("apply", id=plan["id"])
    assert transaction["count"] == 2
    _protected(lab, initial)
    assert len(_batches(lab)) == 2 and all(len(b) == 1 for b in _batches(lab))
    assert studio.i.base.seal["manifest_sha256"] == anchor
    assert (protected_a.stat().st_ino, protected_a.stat().st_mtime_ns) == (stat.st_ino, stat.st_mtime_ns)
    approved = qa.hashes(lab.game)
    sealed = _inventory(lab)
    for source, uid, expected in (("history", transaction["id"], prior),
                                  ("scheme", scheme["id"], approved),
                                  ("baseline", None, initial)):
        restore = lab.review(KA, KB, **{"from": source, "id": uid})
        _cost(lab, restore)
        lab.run("apply", id=restore["id"])
        assert qa.hashes(lab.game) == expected
        assert _inventory(lab) == sealed
    assert profile.read_bytes() == b"progress created after takeover"
    assert not lab.run("verify")["errors"]
    lab.close()
    lab.start()
    _protected(lab, initial)
    assert _inventory(lab) == sealed


def test_external_version_after_anchor_is_the_first_copy_only_after_explicit_restaging(lab):
    studio = _start(lab)
    lab.stage()
    replacement = qa.tiny(A, 0x15F4)
    qa.same_stamp(lab.game / A, replacement)
    lab.run("scan", deep=True)
    _reject(lab, "review", items=[{"key": KA}])
    _protected(lab, {})
    lab.stage()
    plan = lab.review()
    _cost(lab, plan, A)
    lab.run("apply", id=plan["id"])
    assert studio.i.base.verified_file(A).read_bytes() == replacement
    lab.run("apply", id=lab.review(KA, **{"from": "baseline"})["id"])
    assert (lab.game / A).read_bytes() == replacement


@pytest.mark.parametrize("changed", [B, GAME_EXE])
def test_demand_rechecks_all_inputs_before_first_capture(lab, changed):
    studio = _start(lab)
    lab.stage(A, B)
    plan = lab.review(KA, KB)
    _cost(lab, plan, A, B)
    path = lab.game / changed
    replacement = qa.tiny(B, 0x001F) if changed == B else b"x" * path.stat().st_size
    qa.same_stamp(path, replacement)
    current = qa.hashes(lab.game, A, B, GAME_EXE)
    before = _inventory(lab)
    _reject(lab, "apply", id=plan["id"], externalOK=True)
    if changed == GAME_EXE or not catalog.matches_index(path, studio.i.db.file(KB, "file")):
        assert _inventory(lab) == before
    assert qa.hashes(lab.game, A, B, GAME_EXE) == current
    assert B not in studio.i.base.files
    assert not studio.i.vault.history()
    assert set(studio.i.db.entries("draft")) == {KA + ".file", KB + ".file"}


@pytest.mark.parametrize("lost", [True, False], ids=["missing", "corrupted"])
def test_missing_on_demand_copy_must_never_be_recreated_from_modified_game(lab, lost):
    studio = _start(lab)
    lab.stage()
    lab.run("apply", id=lab.review()["id"])
    lab.stage(A, B, color=0x001F)
    plan = lab.review(KA, KB)
    _cost(lab, plan, B)
    original = studio.i.base.verified_file(A)
    assert original.resolve().is_relative_to(lab.home)
    assert not original.samefile(lab.game / A) and original.stat().st_nlink == 1
    live = qa.hashes(lab.game)
    assert digest(original) != live[A]
    # Simulate loss of an immutable copy only in this disposable installation.
    original.chmod(original.stat().st_mode | stat.S_IWRITE)
    if lost:
        original.unlink()
    else:
        qa.same_stamp(original, qa.tiny(A, 0x011F))
    _reject(lab, "apply", id=plan["id"], externalOK=True)
    assert qa.hashes(lab.game) == live
    lab.close()
    reopened = lab.start()
    assert reopened.i.db.get("system", "anchor")
    _reject(lab, "backup", mode="demand")
    assert qa.hashes(lab.game) == live
    assert live[A] not in {data[2] for data in _inventory(lab).values()}
    if lost:
        assert not original.exists()
    else:
        assert original.read_bytes() == qa.tiny(A, 0x011F)


def test_missing_batch_receipt_blocks_reanchoring_until_the_original_returns(lab):
    studio = _start(lab)
    initial = qa.hashes(lab.game)
    lab.stage()
    lab.run("apply", id=lab.review()["id"])
    lab.stage(B)
    batch, = [p for p in studio.i.profiles if p.asset_batch]
    live = qa.hashes(lab.game)
    assert batch.path.resolve().parent == studio.i.backups.resolve()
    assert batch.path.resolve().is_relative_to(lab.home)
    aside = lab.home / "held-copy"
    assert not aside.exists() and aside.resolve().parent == lab.home
    lab.close()
    batch.path.rename(aside)
    lab.start()
    _reject(lab, "review", items=[{"key": KB}])
    _reject(lab, "backup", mode="demand", newVersion=True)
    assert not _batches(lab) and qa.hashes(lab.game) == live
    lab.close()
    assert not batch.path.exists() and aside.resolve().parent == lab.home
    aside.rename(batch.path)
    lab.start()
    _protected(lab, {A: initial[A]})
    assert not lab.run("verify")["errors"]
    lab.run("apply", id=lab.review(KA, **{"from": "baseline"})["id"])
    assert qa.hashes(lab.game) == initial


def test_interruption_after_capture_reuses_the_same_batch_on_retry(lab, monkeypatch):
    studio = _start(lab)
    initial = qa.hashes(lab.game)
    lab.stage(A, B)
    plan = lab.review(KA, KB)
    _cost(lab, plan, A, B)

    def stop_before_write(*args, **kwargs):
        # The complete set must already be durably protected before the first write.
        _protected(lab, initial)
        assert _batches(lab) == [{A, B}]
        raise CancelledError("test interruption")

    with monkeypatch.context() as patch:
        patch.setattr(studio.i.vault, "commit", stop_before_write)
        lab.run("apply", "cancelled", id=plan["id"])
    assert qa.hashes(lab.game) == initial
    sealed = _inventory(lab)
    lab.close()
    lab.start()
    retry = lab.review(KA, KB)
    _cost(lab, retry)
    assert lab.run("apply", id=retry["id"])["count"] == 2
    _protected(lab, initial)
    assert _inventory(lab) == sealed


@pytest.mark.parametrize("external", [False, True])
def test_exit_queue_only_protects_on_execution_after_reopen(lab, external):
    studio = _start(lab)
    initial = qa.hashes(lab.game)
    empty = _inventory(lab)
    lab.stage()
    lab.running = True
    plan = lab.review()
    _cost(lab, plan, A)
    tid = plan["id"]
    lab.run("apply", id=tid, mode="after")
    assert studio.changes.drain(tid, Task("queue", "queue_apply")) is None
    assert _inventory(lab) == empty
    lab.close()
    lab.running = False
    studio = lab.start()
    assert studio.i.db.get("queue", tid)["state"] == "waiting"
    assert _inventory(lab) == empty
    if external:
        qa.same_stamp(lab.game / A, qa.tiny(A, 0x001F))
        with pytest.raises((vault.Conflict, OSError)):
            studio.changes.drain(tid, Task("queue", "queue_apply"))
        assert studio.i.db.get("queue", tid)["state"] == "blocked"
        assert (lab.game / A).read_bytes() == qa.tiny(A, 0x001F)
        _protected(lab, {})
    else:
        result = studio.changes.drain(tid, Task("queue", "queue_apply"))
        assert result["count"] == 1
        assert (lab.game / A).read_bytes() == qa.tiny(A, 0x07E0)
        assert not studio.i.db.entries("queue")
        _protected(lab, {A: initial[A]})
    assert studio.changes.drain(tid, Task("queue", "queue_apply")) is None
    assert digest(lab.game / B) == initial[B]


def _copy_fixture(lab, variable, paths):
    source = os.environ.get(variable)
    if not source:
        pytest.skip("Set " + variable + " to a local PC resource fixture directory")
    for rel in paths:
        qa.put(lab.game / rel, (Path(source) / rel).read_bytes())


def test_thirteen_pre_anchor_dashboard_drafts_survive_first_mixed_batch(lab):
    paths = vault.DASHBOARD_PATHS
    _copy_fixture(lab, "HPR_DASHBOARD_GAME", paths)
    before = qa.hashes(lab.game, *paths, A, B)
    studio = lab.start()
    assert not studio.i.base
    current = lab.run("dashboard", key="h1")
    info = dashboard.metadata()["face"]
    picture = Image.new("RGBA", (info["width"], info["height"]), (15, 184, 115, 201))
    revisions = dict.fromkeys(vault.DASHBOARD_KEYS.values())
    params = dict(group=current["group"], revisions=revisions, images={"face": dashboard_api._url(picture)})
    stage = _run(lab, "stage", items=[dict(key="h1", baseSha=current["sha"], params=params)])
    keys = [vault.DASHBOARD_KEYS[p] for p in paths[:13]]
    assert set(stage["ids"]) == {key + ".file" for key in keys}
    old = studio.i.db.entries("draft")
    assert all(not row["baseline"] for row in old.values())
    lab.run("backup", mode="demand")
    lab.stage(A)
    empty = _inventory(lab)
    plan = _run(lab, "review", items=[{"key": key} for key in [*keys, KA]])
    _cost(lab, plan, *paths[:13], A)
    assert {row["rel"] for row in plan["items"]} == {*paths[:13], A}
    assert _inventory(lab) == empty and qa.hashes(lab.game, *before) == before
    result = _run(lab, "apply", id=plan["id"])
    assert result["count"] == 14
    assert _batches(lab) == [{*paths[:13], A}]
    _protected(lab, {rel: before[rel] for rel in (*paths[:13], A)})
    assert not studio.i.db.entries("draft")
    assert all(digest(lab.game / row["rel"]) == row["sha256"] for row in old.values())
    assert qa.hashes(lab.game, *paths[13:], B) == {rel: before[rel] for rel in (*paths[13:], B)}
    assert lab.run("dashboard", key="h1", **{"from": "baseline"})["sha"] == current["sha"]
    restore = _run(lab, "review", items=[{"key": k, "from": "baseline"} for k in [*keys, KA]])
    _cost(lab, restore)
    _run(lab, "apply", id=restore["id"])
    assert qa.hashes(lab.game, *before) == before


_CAT = "DECALLIBRARY/CAT_10_0_UI.BIN"
_D4, _D5 = "d1286750", "d1286748"
_TEX = {_D4: "DECALLIBRARY/TEX_1286750_1286751_DL.BIN", _D5: "DECALLIBRARY/TEX_1286748_1286749_DL.BIN"}


def _picker_lab(lab):
    _copy_fixture(lab, "HPR_DECAL_GAME", [_CAT, *_TEX.values()])
    definitions = Path("RESOURCE_MAP/decals.json")
    (lab.root / definitions).write_bytes((qa.ROOT / definitions).read_bytes())


def _decal(lab, key, raw):
    path = qa.put(lab.home / (key + ".BIN"), raw)
    token = lab.run("import", path=str(path), kind="decal")
    return dict(key=key, source=token["id"], params=dict(passthrough=True, icon=True, picker=True))


def test_shared_cat_is_protected_once_for_two_pre_anchor_tex_drafts(lab):
    _picker_lab(lab)
    expected = qa.hashes(lab.game, _CAT, *_TEX.values())
    lab.start()
    inputs = []
    for k, color in ((_D4, "#9a6ddb"), (_D5, "#06dd9c")):
        bundle = decals.replace(lab.game / _TEX[k], Image.new("RGBA", (128, 128), color), update_icon=True)
        inputs.append(_decal(lab, k, bundle))
    lab.run("stage", items=inputs)
    lab.run("backup", mode="demand")
    plan = lab.review(_D4, _D5)
    _cost(lab, plan, *expected)
    assert len(plan["items"]) == 3
    assert set(next(row["owners"] for row in plan["items"] if row["from"] == "icons")) == {_D4, _D5}
    _protected(lab, {})
    lab.run("apply", id=plan["id"])
    _protected(lab, expected)
    assert _batches(lab) == [set(expected)]
    after = qa.hashes(lab.game, *expected)
    assert all(after[rel] != expected[rel] for rel in expected)
    for key in (_D4, _D5):
        restore = lab.review(key, **{"from": "baseline"})
        _cost(lab, restore)
        lab.run("apply", id=restore["id"])
        if key == _D4:
            assert digest(lab.game / _TEX[_D5]) == after[_TEX[_D5]]
            assert category_icon.diff(lab.game / _CAT, lab.studio.i.base.verified_file(_CAT)) == (1286792,)
    assert qa.hashes(lab.game, *expected) == expected


@pytest.mark.parametrize("unchanged", [_CAT, _TEX[_D4]], ids=["unchanged-cat", "unchanged-tex"])
def test_picker_unchanged_counterpart_is_protected_but_not_journaled(lab, unchanged):
    _picker_lab(lab)
    tex = _TEX[_D4]
    replacement = decals.replace(lab.game / tex, Image.new("RGBA", (128, 128), "#d95440"), update_icon=True)
    # One file already has the desired content. Only its counterpart needs a write.
    if unchanged == _CAT:
        (lab.game / _CAT).write_bytes(category_icon.sync(lab.game / _CAT, [replacement]))
    else:
        (lab.game / tex).write_bytes(replacement)
    before = qa.hashes(lab.game, _CAT, tex)
    _start(lab)
    lab.run("stage", items=[_decal(lab, _D4, replacement)])
    plan = lab.review(_D4)
    assert plan["dependencies"] == {unchanged: before[unchanged]}
    assert len(plan["items"]) == 1 and plan["items"][0]["rel"] != unchanged
    _cost(lab, plan, tex, _CAT)
    _protected(lab, {})
    result = lab.run("apply", id=plan["id"])
    assert result["count"] == 1 and digest(lab.game / unchanged) == before[unchanged]
    _protected(lab, before)
    assert _batches(lab) == [set(before)]
    restore = lab.review(_D4, **{"from": "baseline"})
    _cost(lab, restore)
    lab.run("apply", id=restore["id"])
    assert qa.hashes(lab.game, _CAT, tex) == before
