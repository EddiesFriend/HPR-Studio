"""Isolated durability and backup-integrity regressions. No desktop or game access."""
from pathlib import Path
import os
import stat
import tempfile

import pytest

from hpr import catalog, discovery, installation, snapshot, vault
from hpr.store import stamped
from hpr.tasks import Task
from research import qa_studio_fixtures as qa
from research.qa_studio_fixtures import A, B, KA, KB


@pytest.fixture
def isolated(monkeypatch):
    monkeypatch.setattr(qa, "QA", qa.ROOT / "tmp" / "safety-audit")
    with qa.isolated() as home:
        monkeypatch.setattr(tempfile, "tempdir", str(home))
        lab = qa.Lab(home, monkeypatch)
        try:
            yield lab
        finally:
            lab.close()


def replace_readonly(path, payload):
    assert path.resolve().is_relative_to(qa.QA)
    path.chmod(stat.S_IWRITE)
    try:
        qa.same_stamp(path, payload)
    finally:
        path.chmod(stat.S_IREAD)


def make_archive(lab, *, seed=False):
    folder = lab.home / "独立备份"
    cache = lab.home / "私有缓存"
    cache.mkdir()
    snapshot.make_snapshot(folder, lab.sources, cache_root=cache if seed else None)
    return snapshot.Snapshot(folder).bind_cache(cache)


def count_asset_reads(monkeypatch, base):
    reads = []
    real = snapshot.digest

    def record(path):
        if path.is_relative_to(base.path) and path.parent != base.path:
            reads.append(path.relative_to(base.path).as_posix())
        return real(path)

    monkeypatch.setattr(snapshot, "digest", record)
    return reads


@pytest.mark.parametrize("live", [True, False])
def test_late_write_to_an_already_checked_root_cannot_seal(isolated, live):
    lab = isolated
    folder = lab.home / "independent-copy"
    target = (lab.game if live else folder / "game") / A
    cache = lab.home / "cache"
    cache.mkdir()
    touched = []

    def after_game(_n, _total, phase, rel):
        if phase == "复核" and rel == "options.ini":
            (qa.same_stamp if live else replace_readonly)(target, qa.tiny(A, 0x1234))
            touched.append(True)

    with pytest.raises(OSError, match="变化"):
        snapshot.make_snapshot(folder, lab.sources, after_game, cache_root=cache)
    assert touched == [True]
    assert (folder / "manifest.json").is_file()
    assert not (folder / "verified.json").exists()
    assert not list(cache.rglob("*.json"))


@pytest.mark.parametrize("seed", [False, True])
def test_equal_length_and_timestamp_damage_in_other_root_blocks_commit(isolated, seed):
    lab = isolated
    base = make_archive(lab, seed=seed)
    ledger = vault.Vault(base, lab.game, base._cache.parent.parent)
    assert bool(base._known()) == seed
    player = base.path / "profile" / "save" / "player.bin"
    before = qa.hashes(lab.game)
    previous = base._cache.read_bytes() if seed else None
    replace_readonly(player, player.read_bytes()[:-1] + b"X")
    with pytest.raises(OSError, match="player.bin"):
        qa.commit(ledger)
    assert qa.hashes(lab.game) == before
    assert ledger.history() == []
    assert not list(lab.game.rglob("*.tmp"))
    assert (base._cache.read_bytes() if base._cache.exists() else None) == previous


@pytest.mark.parametrize("from_creation", [True, False])
def test_cache_tracks_only_verified_changes_and_is_reusable_after_restart(
        isolated, monkeypatch, from_creation):
    base = make_archive(isolated, seed=from_creation)
    marker = catalog.file_version(base.path / "game" / A)[1]
    if not marker:
        pytest.skip("filesystem has no reusable change marker")
    if not from_creation:
        assert not base._known()
        assert base.verify(live=True) == []
        assert not base._known()
        assert base.verify() == []
    cache_file = base._cache
    assert cache_file.is_file() and not cache_file.is_relative_to(base.path)
    reopened = snapshot.Snapshot(base.path).bind_cache(cache_file.parent.parent)
    reads = count_asset_reads(monkeypatch, reopened)
    reopened.check_tree()
    assert not reads
    item = base.path / "profile" / "options.ini"
    replace_readonly(item, item.read_bytes())
    reopened.check_tree()
    assert reads == ["profile/options.ini"]
    reads.clear()
    reopened.check_tree()
    assert reads == []
    assert reopened.verify() == []
    assert len(reads) == reopened.seal["count"]
    assert not (base.path / "snapshot-checks").exists()


def test_missing_file_counter_forces_hash_on_every_check(isolated, monkeypatch):
    base = make_archive(isolated, seed=True)
    item = base.path / "profile" / "options.ini"
    original = catalog.file_version

    def no_counter(path, **kwargs):
        sid, marker = original(path, **kwargs)
        return sid, None if path == item else marker

    monkeypatch.setattr(catalog, "file_version", no_counter)
    reads = count_asset_reads(monkeypatch, base)
    for _ in range(2):
        base.check_tree()
        assert "profile/options.ini" in reads
        reads.clear()
    replace_readonly(item, b"window=2")
    with pytest.raises(OSError, match="options.ini"):
        base.check_tree()


def test_corrupt_cache_never_hides_corrupt_bytes(isolated):
    base = make_archive(isolated, seed=True)
    base._cache.write_bytes(b'{"state":"verified","stamps":{')
    replace_readonly(base.path / "profile" / "options.ini", b"window=2")
    with pytest.raises(OSError, match="options.ini"):
        base.check_tree()
    assert not base._known()


@pytest.mark.parametrize("stop", ["cancel", "drift"])
def test_explicit_verification_cannot_prime_an_unstable_cache(isolated, stop):
    base = make_archive(isolated)
    stopped = []

    def progress(_done, _total, _phase, rel):
        if rel == "options.ini":
            if stop == "drift":
                replace_readonly(base.path / "game" / A, qa.tiny(A, 0x1234))
            stopped.append(True)

    with pytest.raises(InterruptedError if stop == "cancel" else OSError):
        base.verify(progress, lambda: bool(stopped) and stop == "cancel")
    assert stopped and not base._cache.exists()


def test_cache_cannot_be_placed_inside_archived_or_live_roots(isolated):
    base = make_archive(isolated)
    for root in [base.path, base.path / "profile", isolated.game, isolated.profile]:
        with pytest.raises(ValueError):
            base.bind_cache(root)
        assert not (root / "snapshot-checks").exists()


@pytest.mark.parametrize("same_output", [False, True])
def test_batch_rechecks_early_targets_and_keeps_external_changes(
        isolated, monkeypatch, same_output):
    lab = isolated
    studio = lab.start()
    lab.run("backup")
    original = qa.hashes(lab.game)
    lab.stage(A, B)
    plan = lab.review(KA, KB)
    ledger = studio.i.vault
    install = ledger._install
    user_write = {}

    def alter_first_file_late(stage, path, expected, after):
        install(stage, path, expected, after)
        if path == lab.game / B and not user_write:
            early = lab.game / A
            if same_output:
                # A different writer installed the same bytes under its own file ID.
                qa.put(lab.home / "second_writer.bin", early.read_bytes()).replace(early)
            else:
                qa.same_stamp(early, qa.tiny(A, 0x1234))
            user_write.update(hash=snapshot.digest(early), inode=early.stat().st_ino)

    monkeypatch.setattr(ledger, "_install", alter_first_file_late)
    lab.run("apply", "conflict", id=plan["id"])
    assert qa.hashes(lab.game) == {A: user_write["hash"], B: original[B]}
    assert user_write["inode"] == (lab.game / A).stat().st_ino
    assert user_write["hash"] != original[A]
    assert len(studio.i.db.entries("draft")) == 2
    pending, = ledger.pending_recovery()
    assert pending["state"] == "interrupted"
    assert any("外部修改" in e for e in pending["errors"])
    assert not list(lab.game.rglob("*.tmp"))
    for expected in original.values():
        assert snapshot.digest(ledger.objects / expected) == expected


@pytest.mark.skipif(os.name != "nt", reason="Windows sharing semantics")
def test_every_target_is_held_until_completion_is_durable(isolated, monkeypatch):
    lab = isolated
    base = make_archive(lab)
    ledger = vault.Vault(base, lab.game, lab.home / "history")
    save = vault.save_json
    blocked = []

    def attempt_to_write(path, doc):
        if doc.get("state") == "committed":
            for rel in (A, B):
                target = lab.game / rel
                other = qa.put(lab.home / (Path(rel).name + ".other"), b"unrelated")
                with pytest.raises(PermissionError):
                    with target.open("r+b"):
                        pass
                with pytest.raises(PermissionError):
                    other.replace(target)
                blocked.append(rel)
        save(path, doc)

    monkeypatch.setattr(vault, "save_json", attempt_to_write)
    done = qa.commit(ledger, qa.change(ledger, A), qa.change(ledger, B))
    assert blocked == [A, B] and done["state"] == "committed"
    for rel in (A, B):
        with (lab.game / rel).open("r+b"):
            pass


def ea_version(n):
    return f'<root><buildMetaData><gameVersion version="1.{n}"/></buildMetaData></root>'.encode()


def test_legacy_snapshot_cannot_be_relabelled_by_a_fresh_workspace(isolated):
    lab = isolated
    xml = qa.put(lab.game / "__Installer/installerdata.xml", ea_version(1))
    old = lab.root / "backup" / "archived"
    snapshot.make_snapshot(old, lab.sources)
    before = snapshot.digest(old / "manifest.json")
    qa.same_stamp(xml, ea_version(2))
    studio = lab.start()
    assert "game_build" not in studio.i.base.meta
    assert studio.i.reference["ea_version"] == "1.1"
    assert studio.i.build["ea_version"] == "1.2"
    assert studio.i.status()["versionChanged"]
    with pytest.raises(vault.Conflict):
        studio.i.check_install()
    lab.run("backup", newVersion=True)
    assert studio.i.base.meta["game_build"]["ea_version"] == "1.2"
    assert studio.i.status()["otherBackups"][0]["path"] == str(old)
    studio.i.check_install()
    assert snapshot.digest(old / "manifest.json") == before


def test_switch_back_verifies_existing_anchor_without_writing_progress(isolated):
    lab = isolated
    xml = qa.put(lab.game / "__Installer/installerdata.xml", ea_version(1))
    studio = lab.start()
    lab.run("backup")
    initial = studio.i.base
    qa.same_stamp(xml, ea_version(2))
    lab.run("backup", newVersion=True)
    second = studio.i.base
    save = lab.profile / "save/player.bin"
    save.write_bytes(b"keep the latest progress")
    qa.same_stamp(xml, ea_version(1))
    lab.run("scan")
    assert studio.i.status()["matchingBackup"]["path"] == str(initial.path)
    assert lab.run("backup", newVersion=True)["reused"]
    assert studio.i.base.path == initial.path
    assert set(studio.i.backups.iterdir()) == {initial.path, second.path}
    assert save.read_bytes() == b"keep the latest progress"
    assert not initial.verify() and not second.verify()
    studio.i.check_install()


def test_switch_back_fails_before_pin_advance_on_damaged_historical_copy(isolated):
    lab = isolated
    xml = qa.put(lab.game / "__Installer/installerdata.xml", ea_version(1))
    studio = lab.start()
    lab.run("backup")
    first = studio.i.base
    qa.same_stamp(xml, ea_version(2))
    lab.run("backup", newVersion=True)
    anchor = studio.i.db.get("system", "anchor")
    replace_readonly(first.path / "profile/options.ini", b"window=2")
    qa.same_stamp(xml, ea_version(1))
    lab.run("backup", "conflict", newVersion=True)
    assert studio.i.db.get("system", "anchor") == anchor
    assert studio.i.base.path != first.path and len(studio.i.snapshots) == 2


def test_fresh_workspace_prefers_earliest_compatible_backup(isolated):
    lab = isolated
    xml = qa.put(lab.game / "__Installer/installerdata.xml", ea_version(1))
    root = lab.root / "backup"
    snapshot.make_snapshot(root / "A", lab.sources, build=discovery.game_build(lab.game))
    qa.same_stamp(xml, ea_version(2))
    snapshot.make_snapshot(root / "B", lab.sources, build=discovery.game_build(lab.game))
    (lab.game / A).write_bytes(qa.tiny(A, 0x001F))
    snapshot.make_snapshot(root / "C", lab.sources, build=discovery.game_build(lab.game))
    studio = lab.start()
    assert studio.i.base.path == root / "B"
    assert len(studio.i.status()["otherBackups"]) == 2
    studio.i.check_install()
    assert (lab.game / A).read_bytes() == qa.tiny(A, 0x001F)


def test_archived_steam_build_id_survives_loss_of_workspace(isolated):
    lab = isolated
    lab.game = qa.installation_tree(lab.home / "steamapps/common/Game")
    lab.sources["game"] = lab.game
    acf = qa.put(lab.home / "steamapps/appmanifest_1328660.acf",
                 b'"AppState" {"appid" "1328660" "installdir" "Game" "StateFlags" "4" "buildid" "101"}')
    studio = lab.start()
    lab.run("backup")
    old = studio.i.base.path
    assert studio.i.base.meta["game_build"]["buildid"] == "101"
    lab.close()
    (lab.root / "workspace").rename(lab.home / "archived-workspace")
    qa.same_stamp(acf, acf.read_bytes().replace(b"101", b"102"))
    studio = lab.start()
    assert studio.i.version_changed and studio.i.base.path == old
    with pytest.raises(vault.Conflict):
        studio.i.check_install()
    lab.run("backup", newVersion=True)
    assert studio.i.base.meta["game_build"]["buildid"] == "102"
    studio.i.check_install()


def test_new_profile_supplements_are_path_based_and_do_not_reset_anchor(isolated):
    lab = isolated
    studio = lab.start()
    lab.run("backup")
    base = studio.i.base
    manifest = (base.path / "manifest.json").read_bytes()
    lab.stage()
    lab.run("apply", id=lab.review()["id"])
    modified = qa.hashes(lab.game)
    second = qa.put(lab.home / "new profile/player.bin", b"new save")
    lab.sources.update(profile=second.parent, prior_profile=lab.profile)
    with pytest.raises(vault.Conflict, match="存档"):
        studio.i.check_install()
    assert studio.i.status()["missingProfiles"] == [str(second.parent)]
    extra = lab.run("backup", newVersion=True)
    assert extra["count"] == 1 and set(extra["sources"]) == {"profile"}
    assert studio.i.base.path == base.path
    supplement, = studio.i.profiles
    assert supplement.supplement_of == base.seal["manifest_sha256"]
    assert (supplement.path / "profile/player.bin").read_bytes() == b"new save"
    assert not (supplement.path / "game").exists()
    with pytest.raises(vault.Conflict):
        vault.Vault(supplement, lab.game, lab.home / "extra-only")
    second.write_bytes(b"later legitimate progress")
    lab.sources.update(profile=lab.profile, prior_profile=second.parent)
    lab.run("scan")
    assert not studio.i.status()["profilesChanged"]
    assert studio.i.status()["profileBackups"][0]["path"] == str(supplement.path)
    lab.run("backup", "conflict", newVersion=True)
    lab.close()
    studio = lab.start()
    assert not studio.i.status()["profilesChanged"] and lab.run("verify")["count"] == 6
    assert modified == qa.hashes(lab.game)
    plan = lab.review(KA, **{"from": "baseline"})
    lab.run("apply", id=plan["id"])
    assert second.read_bytes() == b"later legitimate progress"
    assert (base.path / "manifest.json").read_bytes() == manifest
    assert (lab.game / A).read_bytes() == qa.tiny(A)


def test_queue_does_not_write_after_an_account_switch(isolated):
    lab = isolated
    studio = lab.start()
    lab.run("backup")
    initial = qa.hashes(lab.game)
    lab.stage()
    tid = lab.review()["id"]
    lab.run("apply", id=tid, mode="after")
    lab.sources["new_account"] = qa.put(lab.home / "second/account.save", b"later").parent
    with pytest.raises(vault.Conflict, match="存档"):
        studio.changes.drain(tid, Task("队列", "queue_apply"))
    assert studio.i.db.get("queue", tid)["state"] == "blocked"
    lab.run("backup", newVersion=True)
    assert studio.i.db.get("queue", tid)["state"] == "blocked"
    assert studio.changes.drain(tid, Task("队列", "queue_apply")) is None
    assert qa.hashes(lab.game) == initial and not studio.i.vault.history()


@pytest.mark.parametrize("damage", ["content", "missing"])
def test_profile_supplement_corruption_cannot_be_bypassed(isolated, damage):
    lab = isolated
    studio = lab.start()
    lab.run("backup")
    external = qa.put(lab.home / "extra/player.bin", b"valid")
    lab.sources["other"] = external.parent
    lab.run("backup", newVersion=True)
    extra, = studio.i.profiles
    lab.stage()
    prior = qa.hashes(lab.game)
    if damage == "content":
        plan = lab.review()
        replace_readonly(extra.path / "other/player.bin", b"wrong")
        lab.run("apply", "failed", id=plan["id"])
    else:
        lab.close()
        extra.path.rename(lab.home / "disconnected")
        studio = lab.start()
        with pytest.raises(vault.Conflict, match="补充备份"):
            studio.i.check_install()
        lab.run("backup", "conflict", newVersion=True)
    lab.run("verify", "conflict")
    assert qa.hashes(lab.game) == prior and external.read_bytes() == b"valid"
    assert not studio.i.vault.history()


@pytest.mark.parametrize("legacy", [False, True])
def test_missing_primary_marker_reestablishes_owner_before_routing_drafts(isolated, legacy):
    lab = isolated
    first = lab.start()
    lab.run("backup")
    lab.stage()
    owner = first.i.data / "primary.json"
    if legacy:
        first.i.db.remove("system", "installation")
    original = lab.game
    lab.close()
    owner.rename(lab.home / "disconnected.json")
    lab.game = qa.installation_tree(lab.home / "install B")
    second = lab.start()
    assert not second.i.base and not second.i.db.entries("draft")
    assert second.i.data.parent.name == "installs"
    assert Path(vault.read_json(owner)["game"]) == original
    lab.close()
    lab.game = original
    reopened = lab.start()
    assert reopened.i.base and len(reopened.i.db.entries("draft")) == 1
    assert reopened.i.data == owner.parent


def test_missing_owner_on_unpinned_legacy_database_never_reassigns_drafts(isolated):
    lab = isolated
    first = lab.start()
    lab.stage()
    owner = first.i.data / "primary.json"
    first.i.db.remove("system", "installation")
    lab.close()
    withheld = lab.home / "old-primary.json"
    owner.rename(withheld)
    other = qa.installation_tree(lab.home / "install B")
    with pytest.raises(vault.Conflict, match="primary.json"):
        installation.Installation(lab.root, other)
    assert not owner.exists()
    withheld.rename(owner)
    assert len(lab.start().i.db.entries("draft")) == 1


def test_external_write_during_late_profile_discovery_does_not_seal(isolated):
    lab = isolated
    target = lab.home / "preflight-change"

    def external_change():
        qa.same_stamp(lab.game / A, qa.tiny(A, 0x001F))

    with pytest.raises(OSError, match="变化"):
        snapshot.make_snapshot(target, lab.sources, before_seal=external_change)
    assert not (target / "verified.json").exists()
    assert (lab.game / A).read_bytes() == qa.tiny(A, 0x001F)


def test_game_started_during_final_census_cannot_promote_archive(isolated, monkeypatch):
    lab = isolated
    studio = lab.start()
    original = snapshot._unchanged

    def start_game_late(*args, **kwargs):
        original(*args, **kwargs)
        lab.running = True

    monkeypatch.setattr(snapshot, "_unchanged", start_game_late)
    lab.run("backup", "conflict")
    assert not studio.i.db.get("system", "anchor")
    assert not list(studio.i.backups.glob("*/verified.json"))


def queued(lab):
    studio = lab.start()
    lab.run("backup")
    lab.stage()
    tid = lab.review()["id"]
    lab.run("apply", id=tid, mode="after")
    return studio, tid


def raw_record(db, section, key, text=None):
    if text is not None:
        with db.transaction() as c:
            c.execute("INSERT OR REPLACE INTO kv VALUES(?,?,?,datetime('now'))", (section, key, text))
    return db.rows("SELECT data FROM kv WHERE section=? AND id=?", (section, key))[0][0]


def test_broken_reconciliation_after_durable_commit_preserves_drafts_and_raw_row(
        isolated, monkeypatch):
    lab = isolated
    first = lab.start()
    lab.run("backup")
    lab.stage()
    tid = lab.review()["id"]

    def lose_db(*args):
        raise OSError("interrupt final indexing")

    monkeypatch.setattr(first.changes, "_finish", lose_db)
    lab.run("apply", "conflict", id=tid)
    expected = qa.hashes(lab.game)
    raw_record(first.i.db, "finishing", tid, "{")
    lab.close()
    second = lab.start()
    details = second.library()["details"]
    assert any("对账" in s for s in details["problems"])
    assert len(details["history"]) == 1 and details["history"][0]["state"] == "committed"
    assert raw_record(second.i.db, "finishing", tid) == "{"
    assert second.i.db.get("draft", KA + ".file")
    assert qa.hashes(lab.game) == expected


def test_broken_reconciliation_blocks_same_queue_id(isolated):
    lab = isolated
    first, tid = queued(lab)
    raw_record(first.i.db, "finishing", tid, "{")
    lab.close()
    studio = lab.start()
    assert studio.i.db.get("queue", tid)["state"] == "blocked"
    assert studio.changes.drain(tid, Task("队列", "queue_apply")) is None
    assert raw_record(studio.i.db, "finishing", tid) == "{"
    assert not studio.i.vault.history() and studio.i.db.entries("draft")


@pytest.mark.parametrize("broken", ["{", "1", '"false"'])
def test_corrupt_persisted_pause_cannot_resume_queue(isolated, broken):
    lab = isolated
    first, tid = queued(lab)
    raw_record(first.i.db, "system", "queue_paused", broken)
    lab.close()
    studio = lab.start()
    assert studio.state()["paused"]
    assert any("暂停设置" in e for e in studio.library()["details"]["problems"])
    assert studio.changes.drain(tid, Task("队列", "queue_apply")) is None
    assert not studio.i.vault.history()
    assert raw_record(studio.i.db, "system", "queue_paused") == broken
    studio.action("pause", {"paused":False})
    assert studio.changes.drain(tid, Task("队列", "queue_apply"))["count"] == 1


@pytest.mark.parametrize("section", ["queue", "finishing"])
def test_row_damage_during_final_move_rolls_back_without_replacing_row(
        isolated, monkeypatch, section):
    lab = isolated
    initial = qa.hashes(lab.game)
    if section == "queue":
        studio, tid = queued(lab)
    else:
        studio = lab.start()
        lab.run("backup")
        lab.stage()
        tid = lab.review()["id"]
    ledger = studio.i.vault
    normal = ledger._install
    fired = []

    def corrupt(*args):
        normal(*args)
        if not fired:
            fired.append(True)
            raw_record(studio.i.db, section, tid, "{")

    monkeypatch.setattr(ledger, "_install", corrupt)
    if section == "queue":
        with pytest.raises(vault.Conflict, match="应用记录"):
            studio.changes.drain(tid, Task("队列", "queue_apply"))
    else:
        lab.run("apply", "conflict", id=tid)
    assert fired and ledger.history()[0]["state"] == "rolled_back"
    assert raw_record(studio.i.db, section, tid) == "{"
    assert qa.hashes(lab.game) == initial and studio.i.db.entries("draft")
    assert not list(lab.game.rglob("*.tmp"))


def test_post_commit_mismatch_does_not_discard_another_draft(isolated, monkeypatch):
    lab = isolated
    first, tid = queued(lab)
    lab.stage(B)

    def lose_db(*args):
        raise OSError("interrupt final indexing")

    monkeypatch.setattr(first.changes, "_finish", lose_db)
    with pytest.raises(vault.Conflict):
        first.changes.drain(tid, Task("队列", "queue_apply"))
    plan = first.i.db.get("queue", tid)
    unrelated = first.i.db.get("draft", KB + ".file")
    plan["draftRevisions"][KB + ".file"] = stamped(unrelated)["checksum"]
    first.i.db.put("queue", tid, stamped(plan))
    lab.close()
    second = lab.start()
    pending = second.i.db.get("queue", tid)
    assert pending["state"] == "blocked" and "对账" in pending["error"]
    assert second.i.db.get("draft", KB + ".file") == unrelated
    assert len(second.i.db.entries("draft")) == 2
    assert second.changes.drain(tid, Task("队列", "queue_apply")) is None
    assert len(second.i.vault.history()) == 1


def test_malformed_items_with_an_updated_row_checksum_are_not_a_plan(isolated):
    lab = isolated
    first, tid = queued(lab)
    doc = first.i.db.get("queue", tid)
    doc["items"] = [None]
    first.i.db.put("queue", tid, stamped(doc))
    raw = raw_record(first.i.db, "queue", tid)
    lab.close()
    studio = lab.start()
    assert studio.library()["queue"][0]["state"] == "blocked"
    assert studio.changes.drain(tid, Task("队列", "queue_apply")) is None
    assert raw_record(studio.i.db, "queue", tid) == raw
    assert not studio.i.vault.history()
    studio.action("unqueue", {"id": tid})
    assert studio.i.db.entries("draft") and not studio.i.db.entries("queue")
