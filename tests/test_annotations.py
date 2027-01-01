"""Annotation patch semantics against the published reference data, entirely in memory."""
import json
from pathlib import Path

import pytest

from hpr import annotations as notes
from hpr import catalog
from hpr.store import Database
from hpr.vault import Conflict

A="l1259204"
B="v1254886"


@pytest.fixture(scope="module")
def reference():
    return catalog.Definitions(Path(__file__).resolve().parents[1]/"RESOURCE_MAP")


@pytest.fixture
def db(reference):
    # Only the catalog fields are required, no media, installations or profiles.
    data=Database(Path(":memory:"))
    try:
        assets={}
        rows=[]
        names=[f"UI/LOADING/{ref}.BNDL" for ref in reference.loading]
        names.extend(entry["path"] for v in reference.videos.values() for entry in v["variants"].values())
        # A second local variant can coexist with a Standard-only catalog ID.
        # No user-supplied video or fingerprint is needed to exercise this path.
        assert len(names) == 111 + 180 and "4k" not in reference.videos["1254886"]["variants"]
        names.append("UI/MOVIES_4K/1254886.bik")
        for rel in names:
            _,_,variant,key=catalog.identity(rel)
            row=dict(key=key,variant=variant,rel=rel,size=0,mtime=0,identity="",sha256="",baseline="",error="",info={})
            rows.append(row)
            assets[key]=reference.describe(row)
        data.replace_catalog(assets,rows,reference.events,{},{},{})
        yield data
    finally:
        data.close()


def test_unfavorite_and_unchanged_form_do_not_export_empty_rows(db):
    notes.edit(db,A,dict(favorite=True))
    assert notes.edit(db,A,dict(favorite=False))=={}
    assert notes.edit(db,A,dict(name=" ",note="",name_en="",tags=[],events=None,
                                confirmed=False,scenes=db.assets()[A]["scenes"]))=={}
    assert not db.entries("note")
    # Existing stale rows should not leak into a new export or mutate on read.
    db.put("note",A,dict(favorite=False,confirmed=False,tags=[],note=""))
    assert not notes.export_map(db)["notes"]
    assert db.get("note",A)["favorite"] is False


def test_empty_events_override_and_restore_original(db):
    original=db.assets()[A]["events"]
    assert notes.edit(db,A,dict(name="海岸",events=[]))==dict(name="海岸",events=[])
    payload=notes.export_map(db)
    row=next(r for r in payload["inventory"] if r["key"]==A)
    assert row["effectiveEvents"]==[] and payload["notes"][A]["events"]==[]
    assert db.assets()[A]["events"]==original
    assert notes.edit(db,A,dict(events=None))==dict(name="海岸")
    assert notes.edit(db,A,dict(name=""))=={} and not db.entries("note")


def test_legacy_blanks_and_exporting_installation_defaults_are_not_deletions(db):
    event=db.assets()[A]["events"][0]
    before=notes.edit(db,A,dict(name="沿海",name_en="Coast",confirmed=True,favorite=True,
                                tags=["海"],scenes=["私人场景"],events=[event]))
    legacy=dict(schema="hpr-studio.map/1",inventory=[dict(key=A,scenes=["另一版本的默认场景"])],
                notes={A:dict(name="",name_en=" ",note="新备注",tags=[],scenes=["另一版本的默认场景"],
                              confirmed=False,favorite=False),B:dict(confirmed=False,favorite=False,tags=[])})
    assert notes.parse_map(db,legacy)=={A:{"note":"新备注"}}
    assert notes.import_map(db,legacy)==1
    assert db.entries("note")=={A:{**before,"note":"新备注"}}
    assert next(iter(db.entries("import_backup").values()))["notes"]=={A:before}
    legacy["notes"]={A:dict(events=[],scenes=[],tags=["山路"])}
    assert notes.import_map(db,legacy)==1
    assert db.get("note",A)=={**before,"note":"新备注","events":[],"tags":["山路"]}


def test_blank_legacy_map_creates_no_snapshot(db):
    old=dict(schema="hpr-studio.map/1",notes={A:dict(note="",favorite=False,scenes=[])})
    assert notes.import_map(db,old)==0
    assert not db.entries("import_backup") and not db.entries("note")


def test_explicit_sparse_overrides_preserve_other_fields(db):
    notes.edit(db,A,dict(note="保留备注",name="旧名称",confirmed=True,tags=["海"],favorite=True,events=[]))
    payload=notes.export_map(db)
    assert payload["noteMode"]==notes.NOTE_MODE
    payload["notes"]={A:dict(name="",tags=[],favorite=False,confirmed=False,events=None,scenes=[])}
    notes.import_map(db,payload)
    assert db.get("note",A)==dict(note="保留备注",scenes=[])
    assert notes.export_map(db)["notes"][A]==dict(note="保留备注",scenes=[])
    assert notes.edit(db,A,dict(scenes=db.assets()[A]["scenes"]))==dict(note="保留备注")


def test_every_version_has_its_own_evidence_and_import_cannot_forge_it(db,reference):
    payload=notes.export_map(db)
    assert json.dumps(payload,indent=2).startswith('{\n  "schema": "hpr-studio.map/1",')
    inventory={r["key"]:r for r in payload["inventory"]}
    assert sum(len(r["variants"]) for r in inventory.values())==111+181
    observations=reference.observations["observations"]
    for key,entry in inventory.items():
        for variant,v in entry["variants"].items():
            assert catalog.identity(v["path"])[2:]==(variant,key)
            observed=observations.get(key,{})
            verified=bool(observed) and variant in observed.get("verifiedVariants",["file"])
            assert (v["status"]=="game")==verified
            assert v["scope"]==(observed["scope"] if verified else None)
    assert inventory[B]["variants"]["std"]["status"]=="unchecked"
    assert inventory[B]["variants"]["4k"]["scope"]=="display"
    assert inventory[A]["variants"]["file"]["confirmedEvents"]==observations[A]["confirmedEvents"]
    inventory[B]["variants"]["std"].update(status="game",scope="replacement")
    payload["notes"]={B:dict(confirmed=True)}
    notes.import_map(db,payload)
    after=next(row for row in notes.export_map(db)["inventory"] if row["key"]==B)
    assert after["variants"]["std"]["status"]=="unchecked"


def test_unknown_merge_semantics_refused_before_snapshot(db):
    notes.edit(db,A,dict(tags=["保留"]))
    with pytest.raises(Conflict):
        notes.import_map(db,dict(schema="hpr-studio.map/1",noteMode="unknown",notes={A:dict(tags=[])}))
    assert db.entries("note")=={A:dict(tags=["保留"])} and not db.entries("import_backup")
