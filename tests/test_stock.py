"""Reference provenance and tri-state checks. No writes to the installation or backup."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import struct
import tempfile

import pytest

from hpr import catalog, discovery, stock
from hpr.snapshot import GAME_EXE, Snapshot
from hpr.vault import RESOURCE, DASHBOARD_KEYS, PLATE_KEYS
from research.stock.audit import encode
from research.stock.manifest import BUILD, DEPOT, GID, NotPlaintext, definition, installed, parse

ROOT = Path(__file__).resolve().parents[1]
EXTRA = set(DASHBOARD_KEYS) | set(PLATE_KEYS) | {"UI/UICONFIG.BNDL"}
FOLDER = ROOT / "RESOURCE_MAP"
REFERENCE = FOLDER / "stock.json"
CAPTURE = ROOT / "backup" / "2027-01-01"
REPORT = ROOT / "evidence" / "stock"
FIVE = "DECALLIBRARY/TEX_1286748_1286749_DL.BIN"
FIRST = "UI/LOADING/1259204.BNDL"
CUSTOM = "UI/MOVIES_4K/1254886.bik"


@pytest.fixture(scope="module")
def depotcache():
    """Do not probe the local client from an ordinary source-only checkout."""
    explicit = os.environ.get("HPR_DEPOTCACHE")
    if explicit:
        return Path(explicit)
    if (CAPTURE / "verified.json").is_file():
        for client in discovery._steam_clients():
            folder = client / "depotcache"
            if (folder / f"{DEPOT}_{GID}.manifest").is_file():
                return folder
    pytest.skip("HPR_DEPOTCACHE or local Steam metadata required")


@pytest.fixture(scope="module")
def base():
    if not (CAPTURE / "verified.json").is_file():
        pytest.skip("The local takeover source is unavailable")
    return Snapshot(CAPTURE)


@pytest.fixture(scope="module")
def sample(base):
    return base.verified_file(FIVE)


@pytest.fixture(scope="module")
def checked(base):
    return stock.Stock(FOLDER, base.path / "game")


@pytest.fixture()
def work():
    # Only generated metadata and disposable checksum inputs live here.
    with tempfile.TemporaryDirectory(dir=REPORT, prefix="检查验证-") as folder:
        yield Path(folder)


def test_pinned_reference_contains_no_private_paths_or_non_targets():
    raw = REFERENCE.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == stock._REFERENCE_SHA256
    d = json.loads(raw)
    assert d["build"] == BUILD and d["appid"] == "1328660"
    assert set(d) == {"schema", "appid", "build", "source", "exe", "resources"}
    assert set(d["source"]) == {"depot", "manifest", "manifest_sha256", "created_utc"}
    assert d["exe"]["path"] == GAME_EXE
    assert len(d["resources"]) == 1197 + len(EXTRA) and CUSTOM.upper() not in d["resources"]
    assert EXTRA.issubset(d["resources"])
    assert all(RESOURCE.fullmatch(rel) and rel == rel.upper() and set(row) == {"size", "sha1"}
               and len(bytes.fromhex(row["sha1"])) == 20 and row["size"] > 0
               for rel, row in d["resources"].items())
    assert all(part not in raw for part in (b":\\", b":/", b"account", b"owner", b"username"))


def test_local_depot_can_regenerate_table_without_game_reads(base, depotcache):
    apps = base.game.parent.parent
    if not (apps / "appmanifest_1328660.acf").is_file() or not (depotcache / f"{DEPOT}_{GID}.manifest").is_file():
        pytest.skip("Installed Steam metadata unavailable")
    depots = installed(apps, depotcache)
    doc = definition(depots)
    assert encode(doc) == REFERENCE.read_bytes()
    # Validate the installation record only. All data comparisons use the snapshot.
    stock._check_install(apps, base.game, doc)
    assert all(CUSTOM.casefold() not in files for _, files in depots.values())
    assert depots[DEPOT][0]["signature_bytes"] == 0


@pytest.mark.parametrize("bad", ("truncated", "wrong_marker", "corrupt_payload", "unsupported_filenames",
                                 "wrong_depot", "wrong_manifest", "trailing_bytes"))
def test_damaged_or_ineligible_depot_cannot_generate_reference(bad, depotcache):
    cache = depotcache / f"{DEPOT}_{GID}.manifest"
    if not cache.is_file():
        pytest.skip("Installed Steam metadata unavailable")
    data = bytearray(cache.read_bytes())
    depot, gid = DEPOT, GID
    if bad == "truncated":
        del data[-6:]
    elif bad == "wrong_marker":
        data[0] ^= 1
    elif bad == "corrupt_payload":
        data[125] ^= 1
    elif bad == "unsupported_filenames":
        metadata = 16 + struct.unpack_from("<I", data, 4)[0]
        flag = data.index(b"\x20\x00", metadata)
        data[flag+1] = 1
        # A damaged fixture must still be skipped before any path decoding.
        data[10] ^= 1
    elif bad == "wrong_depot":
        depot = "0"
    elif bad == "wrong_manifest":
        gid = "0"
    else:
        data += b"x"
    with pytest.raises(NotPlaintext if bad == "unsupported_filenames" else ValueError):
        parse(bytes(data), depot=depot, gid=gid)


def test_verified_backup_and_custom_addition(checked, base, sample):
    assert checked.available and checked.count == 1197 + len(EXTRA)
    assert checked.reason == "" and checked.build == BUILD
    assert checked.matches(FIVE, sample) is True
    assert checked.matches(FIVE.lower().replace("/", "\\"), sample) is True
    assert checked.matches(FIRST, base.verified_file(FIRST)) is True
    assert checked.matches(CUSTOM, base.path / "game" / CUSTOM) is None
    assert checked.matches("UI/MOVIES/1254886.BIK", base.path / "game" / CUSTOM) is False


def test_verified_slot_membership_distinguishes_missing_and_optional(checked, work):
    assert checked.includes("ui\\movies\\1254886.bik") is True
    assert checked.includes(CUSTOM) is False
    assert checked.includes("UI/MOVIES_4K/1254891.BIK") is True
    assert checked.includes("UI/MOVIES/../MOVIES/1254886.BIK") is None
    assert checked.includes("GAMELOGIC/GAMEPLAY.BNDL") is None
    assert stock.Stock(FOLDER, work).includes(CUSTOM) is None


def test_remove_and_reintroduce_optional_movie_without_losing_other_missing_slots(checked, work):
    from types import SimpleNamespace

    standard = "UI/MOVIES/1254886.BIK"
    expected = "UI/MOVIES_4K/1254891.BIK"
    base = SimpleNamespace(files={name: {} for name in (standard, CUSTOM, expected, FIRST)})
    original = set(base.files)
    (work / standard).parent.mkdir(parents=True)
    (work / CUSTOM).parent.mkdir(parents=True)
    # If both versions are missing, keep the backup inventory visible.
    assert set(catalog.paths(work, base, checked)) == original
    (work / standard).touch()
    # An unknown installation cannot suppress any missing targets.
    assert set(catalog.paths(work, base, stock.Stock(FOLDER, work))) == original
    assert set(catalog.paths(work, base, checked)) == original - {CUSTOM}
    (work / CUSTOM).touch()
    assert set(catalog.paths(work, base, checked)) == original
    assert set(base.files) == original


def test_uninstalled_video_override_does_not_transfer_observation_to_standard():
    definitions = catalog.Definitions(FOLDER)
    row = {"rel": "UI/MOVIES/1254886.BIK", "info": {}}
    unmodified = definitions.describe(row, variants={"std"})
    assert unmodified["basis"] == "structure" and "observation" not in unmodified
    assert unmodified["historicalObservation"]["verifiedVariants"] == ["4k"]
    restored = definitions.describe(row, variants={"std", "4k"})
    assert restored["observation"] == unmodified["historicalObservation"]
    assert "historicalObservation" not in restored


def test_position_mismatch_and_unreadable_candidate(checked, sample, work):
    assert checked.matches(FIRST, sample) is False
    # Generated zero bytes have the right length but the wrong contents.
    invalid = work / "文件名不决定来源.bin"
    invalid.write_bytes(bytes(sample.stat().st_size))
    assert checked.matches(FIVE, invalid) is False
    assert checked.matches(FIVE, work / "missing") is None
    assert checked.matches(FIVE, work) is None


@pytest.mark.parametrize("rel", (GAME_EXE, "UI/LOADING/../LOADING/1259204.BNDL", "/"+FIVE,
                                   "Q:/"+FIVE, "UI/MOVIES/1254886.BIK:alt", FIVE+" ",
                                   "UI/LOADING/１２５９２０４.BNDL", "DECALLIBRARY/CAT_0_0_UI.BIN"))
def test_unknown_resource_or_invalid_relative_path_is_never_approved(rel, checked, sample):
    assert checked.matches(rel, sample) is None


def test_reference_is_independent_of_snapshot_label(checked, sample, base, work):
    obj = stock.Stock(work, base.path / "game")
    assert not obj.available and obj.count == 0 and obj.build is None and obj.reason
    assert obj.matches(FIVE, sample) is None
    path = work / "stock.json"
    path.write_bytes(REFERENCE.read_bytes())
    assert obj.matches(FIVE, sample) is True
    # Even syntactically valid JSON must be independently pinned.
    path.write_bytes(REFERENCE.read_bytes().replace(b'"10351285"', b'"10351286"'))
    assert not obj.available and obj.reason
    assert obj.matches(FIVE, sample) is None
    assert checked.matches(FIVE, sample) is True


def test_missing_or_inconsistent_program_never_matches(sample, work):
    obj = stock.Stock(FOLDER, work)
    assert obj.matches(FIVE, sample) is None and not obj.available
    (work / GAME_EXE).write_bytes(b"unrecognized executable")
    assert obj.matches(FIVE, sample) is None and not obj.available and obj.reason
    assert obj.build is None and obj.count == 0


def test_unrecognized_program_checksum_is_cached_as_unknown(base, sample, monkeypatch):
    original = stock._check_executable
    calls = []

    def run(*args):
        calls.append(1)
        original(*args)

    monkeypatch.setattr(stock, "_EXE_SHA256", "0" * 64)
    monkeypatch.setattr(stock, "_check_executable", run)
    obj = stock.Stock(FOLDER, base.path / "game")
    assert obj.matches(FIVE, sample) is None
    assert not obj.available and "主程序" in obj.reason
    assert obj.matches(FIRST, base.path / "game" / FIRST) is None and len(calls) == 1


def test_local_build_switch_and_malformed_acf_fail_closed(base, sample, work):
    # Keep the real read-only copy. Supply just non-personal Steam version keys in a disposable ACF.
    game = base.path / "game"
    obj = stock.Stock(FOLDER, game)
    obj._acf = work / "appmanifest_1328660.acf"
    obj._steam = True
    assert obj.matches(FIVE, sample) is None
    correct = ('"AppState" { "appid" "1328660" "installdir" "game" "buildid" "' + BUILD +
               '" "InstalledDepots" { "' + DEPOT + '" { "manifest" "' + GID + '" } } }')
    obj._acf.write_text(correct, encoding="utf-8")
    assert obj.available and obj.matches(FIVE, sample) is True
    for row in (correct.replace(GID, "123"), correct.replace(BUILD,"456789"), correct.replace("game", "wrong"),
                correct.replace("1328660", "999"), correct[:-1], "", correct.replace(DEPOT, "0")):
        obj._acf.write_text(row, encoding="utf-8")
        assert not obj.available and obj.build is None and obj.matches(FIVE, sample) is None


def test_file_mutation_during_read_is_unknown(checked, sample, work, monkeypatch):
    target = work / "unstable"
    target.write_bytes(bytes(sample.stat().st_size))
    original = hashlib.file_digest

    def modify(stream, method):
        digest = original(stream, method)
        with target.open("ab") as writer:
            writer.write(b"x")
        return digest

    monkeypatch.setattr(hashlib, "file_digest", modify)
    assert checked.matches(FIVE, target) is None


def test_parallel_verification_shares_executable_check(base, sample, monkeypatch):
    calls = []
    original = stock._check_executable

    def run(*args):
        calls.append(1)
        original(*args)

    monkeypatch.setattr(stock, "_check_executable", run)
    obj = stock.Stock(FOLDER, base.path / "game")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: obj.matches(FIVE, sample), range(12)))
    assert results == [True] * 12 and len(calls) == 1


def original_audit_reference_sha256():
    # The first takeover reports deliberately predate Dashboard Designer.
    # Reconstruct the *exact* audited table without rewriting their evidence.
    original = json.loads(REFERENCE.read_bytes())
    for rel in EXTRA:
        original["resources"].pop(rel)
    return hashlib.sha256(encode(original)).hexdigest()


def test_final_audit_counts_and_sha256_seal(base):
    report = json.loads((REPORT / "comparison.json").read_text(encoding="utf-8"))
    assert report["definition_sha256"] == original_audit_reference_sha256()
    assert report["snapshot"]["manifest_sha256"] == base.seal["manifest_sha256"]
    assert report["snapshot"]["verified_sha256"] == len(base.files)
    assert report["executable"]["snapshot_sha256"] == stock._EXE_SHA256
    assert sum(report["combined"]["counts"].values()) == len(base.files)
    assets = report["supported"]
    assert sum(row["match"] for row in assets["counts"].values()) == assets["definition_paths"] == 1197
    assert assets["backup_paths"] == 1198 and [row["path"] for row in assets["unlisted"]] == [CUSTOM]
    assert not assets["different"] and not assets["missing_targets"]
    assert assets["loading_mtime_utc_plus_8"] == {"2023-06-01":{"match":62}, "2026-03-10":{"match":49}}
    assert all(row["exact_matches"] == 0 for row in assets["other_sources"].values())


@pytest.mark.skipif(not REPORT.is_dir(), reason="Requires the two local audit reports")
def test_runtime_replay_agrees_with_source_depot_audit():
    reference = json.loads((REPORT / "comparison.json").read_text(encoding="utf-8"))
    runtime = json.loads((REPORT / "runtime.json").read_text(encoding="utf-8"))
    assert runtime["build"] == reference["build"] == BUILD
    assert runtime["definition_sha256"] == original_audit_reference_sha256()
    assert runtime["snapshot_manifest_sha256"] == reference["snapshot"]["manifest_sha256"]
    assert runtime["checked"] == reference["supported"]["backup_paths"] == 1198
    assert runtime["counts"] == reference["supported"]["counts"]
    assert runtime["consistent_with_independent_scan"] is True


def test_comparison_does_not_promote_unrelated_same_size_differences(base, checked):
    report = json.loads((REPORT / "comparison.json").read_text(encoding="utf-8"))
    rows = report["combined"]["other_differences"]
    assert {r["path"] for r in rows} == {
        "GAMELOGIC/CHALLENGEINSTANCES.BNDL", "VEHICLES/VEHICLELIST.BUNDLE"
    }
    for row in rows:
        path = base.verified_file(row["path"])
        assert row["same_size"]
        assert base.files[row["path"]]["sha256"] == row["snapshot_sha256"]
        assert checked.matches(row["path"], path) is None
