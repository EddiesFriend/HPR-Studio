"""Live mapping regression tests using project-held PC bundles, never the install."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
import os
from struct import pack_into, unpack_from
from unittest.mock import patch

import pytest

from hpr import catalog, event_check as check
from hpr.store import Database
from hpr.tasks import Task
from research.mapping.geography import verify_points
from research.mapping.verify_event_check import (
    CI, ENTRY, INDEX, SNAPSHOT, local_copy, offsets, reassign_all, stream_position, temporary_edit,
)

BASE = json.loads(INDEX.read_text(encoding="utf-8"))
RASTER = "UI/LOADING/1259204.BNDL"


@pytest.fixture(scope="module")
def game():
    if not (SNAPSHOT / CI).is_file():
        pytest.skip("Project-local protected PC references required")
    with local_copy(BASE) as folder:
        yield folder


def resolve(game):
    result = check.resolve(game, BASE)
    json.dumps(result, allow_nan=False)
    return result


def fallback(game, text=""):
    data = resolve(game)
    status = data["verification"]
    assert status["state"] == "fallback"
    assert status["summary"] == "接管时映射，当前内容未核对"
    assert status["error"] and text in status["error"]
    assert status["changed_events"] is None and status["changed_loadings"] is None
    assert status["loading_changes"] == [] and status["checked_events"] == 0
    assert len(data["events"]) == len(BASE["events"])
    assert {row["status"] for row in data["events"]} == {"takeover"}
    assert {row["status"] for row in BASE["events"]} == {"structure"}
    return data


def test_missing_game_is_explicit_and_does_not_create_it(tmp_path):
    target = tmp_path / "Not installed"
    copy = fallback(target, "缺少文件")
    assert not target.exists()
    assert copy["map"]["viewBox"] == BASE["map"]["viewBox"]
    assert copy["map"]["roads"] == [] and not any(copy["map"]["counts"].values())
    copy["events"][0]["loading_ids"].clear()
    assert BASE["events"][0]["loading_ids"]


def test_public_index_has_no_road_drawings():
    assert len(BASE["map"]["roads"]) == BASE["map"]["counts"]["roads"] == 115
    for road in BASE["map"]["roads"]:
        assert set(road) == {"id", "kind", "name", "path_sha256"}
        assert len(bytes.fromhex(road["path_sha256"])) == 32


def test_unknown_baseline_schema_is_never_trusted(tmp_path):
    with pytest.raises(ValueError, match="接管时映射版本"):
        check.resolve(tmp_path, dict(BASE, schema=2))


def test_exact_document_and_independent_field_reads(game):
    result = resolve(game)
    status = result.pop("verification")
    assert status["state"] == "same" and not status["error"]
    assert status["checked_events"] == 421
    assert status["source_sha256"] == BASE["source_sha256"]
    assert status["changed_sources"] == [] and status["changed_events"] == 0
    assert status["changed_loadings"] == 0 and status["loading_changes"] == []
    assert result == check.extract(game)
    assert check.reference_index(result) == BASE
    for local, ref in zip(result["map"]["roads"], BASE["map"]["roads"], strict=True):
        assert sha256(local["d"].encode("ascii")).hexdigest() == ref["path_sha256"]
    assert verify_points(result) == {"roads":115, "locations":36, "anchors":216}
    raw = (game / CI).read_bytes()
    points = offsets(raw, result)
    assert len(raw) == 591690 and len(points) == 421 and len(set(points.values())) == 407
    assert len(result["raster_ids"]) == 111 and len(result["source_sha256"]) == 10


def test_same_size_same_stamp_and_identity_change(game):
    path = game / CI
    old = path.stat()
    data = bytearray(path.read_bytes())
    pack_into("<I", data, offsets(data, BASE)[ENTRY] + 0xBC, 1259310)
    with temporary_edit(path, data):
        new = path.stat()
        assert (old.st_ino, old.st_size, old.st_mtime_ns) == (new.st_ino, new.st_size, new.st_mtime_ns)
        current = resolve(game)
        status = current["verification"]
        assert status["state"] == "refreshed"
        assert status["changed_events"] == status["changed_loadings"] == 1
        assert status["changed_sources"] == [CI]
        assert status["loading_changes"] == [dict(key=ENTRY, before=["1259204"], after=["1259310"])]
        assert status["source_sha256"][CI] == sha256(data).hexdigest()
        item, = [e for e in current["events"] if e["key"] == ENTRY]
        assert item["status"] == "structure" and item["evidence"].endswith("→ 1259310")
        assert item["loading_ids"] == ["1259310"]
        status["loading_changes"][0]["before"].clear()
        assert next(e for e in BASE["events"] if e["key"] == ENTRY)["loading_ids"] == ["1259204"]
    assert resolve(game)["verification"]["state"] == "same"


def test_change_every_listed_challenge_including_shared_entries(game):
    path = game / CI
    payload = reassign_all(path.read_bytes(), BASE)
    with temporary_edit(path, payload):
        result = resolve(game)
        assert offsets(payload, result) == offsets((SNAPSHOT / CI).read_bytes(), BASE)
        status = result["verification"]
        assert status["state"] == "refreshed"
        assert status["changed_events"] == status["changed_loadings"] == len(status["loading_changes"]) == 421
        assert len({change["key"] for change in status["loading_changes"]}) == 421
        assert result["excluded"] == BASE["excluded"]
        assert all(change["before"] != change["after"] for change in status["loading_changes"])


@pytest.mark.parametrize("field,fmt,val,changed", [(0x168,"I",6100,0), (0x1B0,"f",10.5,1)])
def test_other_metadata_changes_are_not_loading_changes(game, field, fmt, val, changed):
    path = game / CI
    data = bytearray(path.read_bytes())
    pack_into("<" + fmt, data, offsets(data, BASE)[ENTRY] + field, val)
    with temporary_edit(path, data):
        status = resolve(game)["verification"]
        assert status["state"] == "refreshed"
        assert status["changed_sources"] == [CI] and status["changed_events"] == changed
        assert status["changed_loadings"] == 0 and not status["loading_changes"]


def test_stale_packaged_event_cannot_bypass_the_reread(game):
    altered = deepcopy(BASE)
    altered["events"][0]["loading_ids"] = ["999999"]
    data = check.resolve(game, altered)
    status = data.pop("verification")
    assert check.reference_index(data) == BASE
    assert status["state"] == "refreshed" and status["changed_sources"] == []
    assert status["changed_loadings"] == status["changed_events"] == 1


@pytest.mark.parametrize("name", list(BASE["source_sha256"]) + [RASTER])
def test_missing_each_dependency_produces_no_partially_verified_index(game, name):
    original = game / name
    hidden = original.with_suffix(".hidden")
    original.rename(hidden)
    try:
        data = fallback(game)
        assert name in data["verification"]["changed_sources"]
        if name in ("GAMELOGIC/ROADDATA.BNDL", "UI/ROADMAP.BNDL"):
            assert not data["map"]["roads"]
            assert data["map"]["viewBox"] == BASE["map"]["viewBox"]
            assert data["events"][0]["anchors"] == BASE["events"][0]["anchors"]
        else:
            assert check.reference_index(data)["map"] == BASE["map"]
            assert verify_points(data) == {"roads":115, "locations":36, "anchors":216}
    finally:
        hidden.rename(original)


def test_reference_map_rejects_wrong_or_unstable_local_paths(game):
    altered = deepcopy(BASE)
    altered["map"]["roads"][0]["path_sha256"] = "0" * 64
    assert check.resolve(game, altered)["verification"]["state"] == "refreshed"
    path = game / CI
    with temporary_edit(path, b"unavailable"):
        assert check.resolve(game, altered)["map"]["roads"] == []
        assert check.reference_index(fallback(game))["map"] == BASE["map"]
        with temporary_edit(game / "UI/ROADMAP.BNDL", b"damaged"):
            assert fallback(game)["map"]["roads"] == []
        read = check._metadata
        readings = 0

        def unstable(root, name):
            nonlocal readings
            raw = read(root, name)
            if name == "UI/ROADMAP.BNDL":
                readings += 1
                if readings == 2:
                    return raw[:-1] + bytes([raw[-1] ^ 1])
            return raw

        with patch.object(check, "_metadata", unstable):
            assert fallback(game)["map"]["roads"] == []
        assert readings == 2


@pytest.mark.parametrize("field,fmt,value,reason", [
    (0xBC,"I",0xFFFFFFFF,"missing loading image"),
    (0xBC,"I",0,"missing loading image"),
    (0x18,"I",0,"Unexpected child"),
    (0x1B0,"f",float("nan"),"时间或地点"),
    (0x128,"I",0xFFFFFFFF,"缺少资源引用"),
    (0x108,"Q",2**63,"Invalid array"),
])
def test_inconsistent_record_or_reference(game, field, fmt, value, reason):
    path = game / CI
    data = bytearray(path.read_bytes())
    pack_into("<" + fmt, data, offsets(data, BASE)[ENTRY] + field, value)
    with temporary_edit(path, data):
        data = fallback(game, reason)
        assert data["verification"]["changed_sources"] == [CI]


def test_field_id_shift_is_rejected(game):
    path = game / CI
    data = bytearray(path.read_bytes())
    definition = check.GeneSys(list(check.records(data))).defs["ChallengeInstance"]
    start = stream_position(data, definition.id, definition.namespace)
    fields = start + unpack_from("<I", data, start + 8)[0]
    count = unpack_from("<I", data, start + 16)[0]
    address, = [j for j in range(fields, fields + 20*count, 20)
                if unpack_from("<I", data, j)[0] == 0x6475C080]
    pack_into("<I", data, address, 0x6475C081)
    with temporary_edit(path, data):
        fallback(game, "schema changed")
        with pytest.raises(ValueError, match="schema changed"):
            check.extract(game)


def test_raster_identity_is_separate_from_pixels(game):
    raster = game / RASTER
    body = bytearray(raster.read_bytes())
    body[0x200] ^= 1
    with temporary_edit(raster, body):
        assert resolve(game)["verification"]["state"] == "same"
    body = raster.read_bytes().replace(b'name="1259204"', b'name="1259205"')
    with temporary_edit(raster, body):
        fallback(game, "name/ID mismatch")


def test_raster_table_changes_are_reported_separately(game):
    raster = game / RASTER
    body = bytearray(raster.read_bytes())
    current = BASE["raster_ids"]["1259204"]
    new = "00000000f7eeaa7b"
    assert new not in BASE["raster_ids"].values()
    pack_into("<Q",body,48,int(new,16))
    body = body.replace(current.encode(), new.encode())
    with temporary_edit(raster, body):
        data = resolve(game)
        assert data["raster_ids"]["1259204"] == new
        status = data["verification"]
        assert status["state"] == "refreshed" and status["changed_sources"] == [RASTER]
        assert status["changed_loadings"] == 0


def test_duplicate_raster_id_is_invalid(game):
    raster = game / RASTER
    body = bytearray(raster.read_bytes())
    current, other = (BASE["raster_ids"][key] for key in ("1259204", "1259205"))
    pack_into("<Q",body,48,int(other,16))
    with temporary_edit(raster, body.replace(current.encode(), other.encode())):
        fallback(game, "资源标识重复")


def test_edit_during_read_is_rejected(game):
    real = check._metadata
    count = 0

    def changing(root, name):
        nonlocal count
        data = real(root, name)
        if name == CI:
            count += 1
            if count == 2:
                return data[:-1] + bytes([data[-1] ^ 1])
        return data

    with patch.object(check, "_metadata", changing):
        fallback(game, "扫描期间元数据已变化")
    assert count == 2


def test_disallow_linked_game_data(game):
    target = game / CI
    other = game.parent / "unexpected.bin"
    try:
        os.link(target, other)
    except OSError:
        pytest.skip("Test volume does not support hard links")
    try:
        fallback(game, "不支持重定向")
    finally:
        other.unlink()
    assert target.is_file()


def test_remaining_files_are_intact(game):
    extracted = check.extract(game)
    assert extracted == check.extract(SNAPSHOT)
    assert check.reference_index(extracted) == BASE
    assert BASE == json.loads(INDEX.read_text(encoding="utf-8"))



def _scan(db, game, state):
    report = catalog.scan(db, game, None, INDEX.parent, Task("核对赛事映射", "scan"))
    assert report["parsed"] == report["files"] == 111 and report["errors"] == 0
    assert report["mapping"]["state"] == state
    assert report == db.get("system", "scan")
    events = db.events()
    assert len(events) == 421
    expected_pairs = {("l"+number, row["key"]) for row in events for number in row["loading_ids"]}
    assert {tuple(pair) for pair in db.rows("SELECT asset, event FROM event_links")} == expected_pairs
    assets = db.assets()
    assert {(key, event) for key, row in assets.items() for event in row["events"]} == expected_pairs
    return report, events, assets


def _observation():
    saved = json.loads((INDEX.parent / "verification.json").read_text(encoding="utf8"))
    return saved["observations"]["l1259204"]


def test_catalog_reindexes_event_links_despite_reusing_all_rasters(game, tmp_path):
    """Real Definitions, Task, scan and SQLite links under one changing test installation."""
    db = Database(tmp_path / "library.sqlite3")
    try:
        _, events, assets = _scan(db, game, "same")
        assert events == BASE["events"]
        original = assets["l1259204"]
        observation = _observation()
        assert original["basis"] == "game" and original["observation"] == observation
        assert ENTRY in observation["confirmedEvents"] and ENTRY in original["events"]

        path = game / CI
        changed = bytearray(path.read_bytes())
        points = offsets(changed, BASE)
        for key in observation["confirmedEvents"]:
            pack_into("<I", changed, points[key] + 0xBC, 1259310)
        with temporary_edit(path, changed):
            report, events, assets = _scan(db, game, "refreshed")
            assert report["changed"] == 0 and report["reused"] == 111
            assert ENTRY in assets["l1259310"]["events"]
            previous = assets["l1259204"]
            assert ENTRY not in previous["events"] and previous["events"]
            assert previous["basis"] == "structure"
            assert previous["historicalObservation"] == observation and "observation" not in previous
            assert {row["status"] for row in events} == {"structure"}

        report, events, assets = _scan(db, game, "same")
        assert report["reused"] == 111 and events == BASE["events"]
        assert assets["l1259204"] == original
        assert not db.rows("PRAGMA foreign_key_check")
    finally:
        db.close()


def test_catalog_cannot_present_a_failed_recheck_as_game_verified(game, tmp_path):
    db = Database(tmp_path / "library.sqlite3")
    try:
        path = game / CI
        data = bytearray(path.read_bytes())
        pack_into("<I",data,offsets(data, BASE)[ENTRY] + 0xBC,0)
        with temporary_edit(path, data):
            report, events, assets = _scan(db, game, "fallback")
            assert report["mapping"]["checked_events"] == 0
            assert {item["basis"] for item in assets.values()} == {"takeover"}
            assert {row["status"] for row in events} == {"takeover"}
            previous = assets["l1259204"]
            assert previous["historicalObservation"] == _observation()
            assert "observation" not in previous
            assert "接管时映射，当前内容未核对" in previous["evidence"]
    finally:
        db.close()


def test_catalog_orphaned_raster_keeps_only_its_history(game):
    path = game / CI
    changed = bytearray(path.read_bytes())
    points = offsets(changed, BASE)
    for row in BASE["events"]:
        if "1259204" in row["loading_ids"]:
            pack_into("<I", changed, points[row["key"]] + 0xBC, 1259310)
    with temporary_edit(path, changed):
        definitions = catalog.Definitions(INDEX.parent, game)
        entry, _ = catalog.inspect(game, RASTER, None)
        item = definitions.describe(entry)
        assert definitions.verification["state"] == "refreshed"
        assert item["events"] == [] and item["basis"] == "unidentified"
        assert item["historicalObservation"] == _observation()
        assert "observation" not in item


def test_catalog_limits_partial_observations_to_the_current_intersection(game):
    path = game / CI
    changed = bytearray(path.read_bytes())
    points = offsets(changed, BASE)
    # A second, real source link acts as a historical-only control in memory.
    other = next(e["key"] for e in BASE["events"]
                 if "1259204" in e["loading_ids"] and e["id"] != ENTRY.split("@")[0])
    pack_into("<I", changed, points[other] + 0xBC, 1259310)
    with temporary_edit(path, changed):
        definitions = catalog.Definitions(INDEX.parent, game)
        history = definitions.observations["observations"]["l1259204"]
        history["confirmedEvents"] = [other, ENTRY]
        entry, _ = catalog.inspect(game, RASTER, None)
        item = definitions.describe(entry)
        assert definitions.verification["state"] == "refreshed"
        assert other not in item["events"] and ENTRY in item["events"]
        assert item["basis"] == "game"
        assert item["observation"]["confirmedEvents"] == [ENTRY]
        assert history["confirmedEvents"] == [other, ENTRY]


def test_career_and_multiplayer_with_the_same_title_stay_separate():
    matches = [e for e in BASE["events"] if e["name_en"] == "PORSCHE PATROL"]
    assert [(e["id"], e["faction"], e["mode_en"]) for e in matches if e["scene"] == "生涯"] == [
        ("572316", "警察", "HOT PURSUIT")]
    assert {e["mode_en"] for e in matches if e["scene"] == "线上多人"} == {
        "RACE", "HOT PURSUIT", "ARMS RACE"}
    assert len({e["key"] for e in matches}) == 4


def test_same_event_slot_with_another_title_loses_its_confirmation(game):
    path = game / CI
    data = bytearray(path.read_bytes())
    title = next(e["title_key"] for e in BASE["events"] if e["id"] == "572316")
    pack_into("<I", data, offsets(data, BASE)[ENTRY] + 0x128, title)
    with temporary_edit(path, data):
        definitions = catalog.Definitions(INDEX.parent, game)
        item = definitions.describe({"rel": RASTER, "info": {}})
        assert ENTRY in item["events"]
        assert ENTRY not in item["observation"]["confirmedEvents"]
        assert item["historicalObservation"] == _observation()
        assert "Roadsters Reborn" not in item["observation"]["summary"]
        assert definitions.verification["changed_events"] == 1
        assert definitions.verification["changed_loadings"] == 0


def test_copied_route_locations_must_be_byte_identical_to_their_typed_source(game):
    path = game / CI
    data = bytearray(path.read_bytes())
    start = stream_position(data, BASE["challenge_list_id"])
    row, = check.GeneSys(list(check.records(data))).instances["InstanceList"].values()
    addresses = offsets(data, BASE)

    def locations(key):
        p = addresses[key] - start
        return [start + p for p in check.pointers(row.data, p + 0x108)]

    src = locations("744274@744410")
    dst = locations("572398@695667")
    assert len(src) == len(dst) == 4
    for a, b in zip(src, dst):
        data[b:b + 0x60] = data[a:a + 0x60]
    with temporary_edit(path, data):
        result = resolve(game)
        assert result["verification"]["state"] == "refreshed"
        items = {e["key"]: e for e in result["events"]}
        assert items["572398@695667"]["anchors"] == items["744274@744410"]["anchors"]
        assert items["572398@695667"]["loading_ids"] == ["1259212"]
        assert items["744274@744410"]["loading_ids"] == ["1259268"]
    data[dst[0] + 0x44] ^= 1
    with temporary_edit(path, data):
        fallback(game, "Invalid track entry")
    data[dst[0] + 0x44] ^= 1
    pack_into("<Q", data, dst[0] + 0x10, 0xffffffffffffffff)
    with temporary_edit(path, data):
        fallback(game, "Invalid track entry")


def test_patrol_missing_road_needs_a_shared_trigger_and_confirming_region(game):
    path = game / CI
    data = bytearray(path.read_bytes())
    start = stream_position(data, BASE["challenge_list_id"])
    row, = check.GeneSys(list(check.records(data))).instances["InstanceList"].values()
    p = offsets(data, BASE)["744380@695693"] - start
    location, = check.pointers(row.data, p + 0x108)
    pack_into("<I", data, start + location + 0x58, 0)
    pack_into("<I", data, start + location + 0x30, 258211)
    with temporary_edit(path, data):
        result = resolve(game)
        assert result["verification"]["state"] == "refreshed"
        patrols = [e for e in result["events"] if e["id"] == "744380"]
        assert len(patrols) == 2
        for e in patrols:
            assert e["road_ids"] == [295245] and e["roads"] == ["FOX LAIR PASS"]
            assert e["anchors"][0]["id"] == 258211 and e["road_source"] == "shared_trigger"
    pack_into("<I", data, start + location + 0x30, 695282)
    with temporary_edit(path, data):
        fallback(game, "Patrol road and location disagree")


def test_unlinked_missing_title_does_not_hide_every_playable_event(game):
    path = game / CI
    data = bytearray(path.read_bytes())
    start = stream_position(data, BASE["challenge_list_id"])
    excluded = BASE["excluded"][0]
    pack_into("<I", data, start + excluded["record_offset"] + 0x128, 2_000_100)
    with temporary_edit(path, data):
        result = resolve(game)
        assert result["verification"]["state"] == "refreshed"
        assert result["events"] == BASE["events"]
        assert result["excluded"][0] == {**excluded, "name_en": "", "title_key": 2_000_100}


def test_repacking_and_reordering_have_different_evidence_scopes():
    row = BASE["events"][0]
    moved = {**row, "record_offset": row["record_offset"] + 128}
    assert check.same_event(row, moved)
    reindexed = {**moved, "position": row["position"] + 1}
    assert not check.same_event(row, reindexed)
    assert check.same_event(row, reindexed, ignore_position=True)
    assert not check.same_event(row, {**reindexed, "mode_en": "changed"}, ignore_position=True)
    assert not check.same_event(row, {})
    assert not check.same_event({}, row)
