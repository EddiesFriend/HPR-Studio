"""SQLite transaction, annotation and concurrent-reader invariants."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import threading

import pytest

from hpr import library, store, vault
from hpr.tasks import Task
from research.qa_studio_fixtures import (
    A, B, KA, KB, hashes, lab, put, tiny
)


def test_replace_catalog_fk_error_is_atomic_and_preserves_notes(lab):
    studio=lab.start()
    db=studio.i.db
    studio.action("annotate",dict(key=KA,patch=dict(name="先前标注",tags=["车手","赛道"])))
    before=(db.assets(),db.physical(),db.entries("note"),db.events(),db.get("system","scan"))
    assets=db.assets()
    assets[KA]["events"]=["missing-event"]
    with pytest.raises(sqlite3.IntegrityError):
        db.replace_catalog(assets,db.physical().values(),[],{},{"bad":True},{})
    after=(db.assets(),db.physical(),db.entries("note"),db.events(),db.get("system","scan"))
    assert before==after and not db.rows("PRAGMA foreign_key_check")
    assert db.rows("PRAGMA integrity_check")[0][0]=="ok"
    lab.run("scan",deep=True)
    assert db.entries("note")==before[2]


def test_future_database_does_not_get_downgraded(lab):
    path=lab.home/"newer.sqlite3"
    future=sqlite3.connect(path)
    try:
        future.executescript("PRAGMA user_version=900; CREATE TABLE customer(name);"
                             "INSERT INTO customer VALUES('metadata');")
    finally:
        future.close()
    with pytest.raises(ValueError):
        store.Database(path)
    reopened=sqlite3.connect(path)
    try:
        assert reopened.execute("PRAGMA user_version").fetchone()[0]==900
        assert reopened.execute("SELECT * FROM customer").fetchone()==("metadata",)
    finally:
        reopened.close()


def test_stage_second_db_insert_fails_atomic(lab,monkeypatch):
    studio=lab.start()
    lab.run("backup")
    initial=hashes(lab.game)
    lab.stage(A,B)
    items=[lab.input(A,0x12ab),lab.input(B,0x1234)]
    db=studio.i.db
    before=db.entries("draft")
    original=db.put_in
    def fault(c,section,key,value):
        if section=="draft" and key==KB+".file":
            raise sqlite3.OperationalError("simulated index write failure")
        return original(c,section,key,value)
    with monkeypatch.context() as patch:
        patch.setattr(db,"put_in",fault)
        lab.run("stage","failed",items=items)
    assert db.entries("draft")==before and hashes(lab.game)==initial
    assert db.rows("PRAGMA integrity_check")[0][0]=="ok"
    lab.close()
    assert lab.start().i.db.entries("draft")==before


def test_rejected_discard_rolls_back_first_delete(lab):
    studio=lab.start()
    lab.stage(A,B)
    db=studio.i.db
    before=db.entries("draft")
    items=[dict(key=KA,sha=before[KA+".file"]["sha256"]),dict(key=KB,sha="0"*64)]
    with pytest.raises(vault.Conflict):
        studio.action("discard",dict(items=items))
    assert db.entries("draft")==before


def test_library_reader_does_not_mix_old_assets_and_new_file_rows(lab,monkeypatch):
    studio=lab.start()
    db=studio.i.db
    read=threading.Event()
    swapped=threading.Event()
    assets,replace=db.assets,db.replace_catalog
    def start_reading():
        data=assets()
        read.set()
        swapped.wait(.5)  # writer can block here under a coherent reader lock
        return data
    def finish_swap(*a,**kw):
        value=replace(*a,**kw)
        swapped.set()
        return value
    monkeypatch.setattr(db,"assets",start_reading)
    monkeypatch.setattr(db,"replace_catalog",finish_swap)
    with ThreadPoolExecutor(2) as pool:
        reader=pool.submit(studio.library)
        assert read.wait(4)
        rel="UI/LOADING/1259206.BNDL"
        put(lab.game/rel,tiny(rel))
        writer=pool.submit(studio.scan,Task("扫描","scan"),True)
        view=reader.result(timeout=6)
        writer.result(timeout=6)
    assert swapped.is_set()
    assert len(view["assets"]) in (2,3)
    assert sum(len(a["files"]) for a in view["assets"])==view["details"]["scan"]["files"]
    assert len(studio.library()["assets"])==3


def test_export_import_annotation_roundtrip_and_restore_points(lab):
    studio=lab.start()
    db=studio.i.db
    event=db.assets()[KA]["events"][0]
    initial=studio.action("annotate",{"key":KA,"patch":{
        "name":"沿海道路","tags":["晴","晴","白天"],"events":[event],"confirmed":True}})
    assert initial["tags"]==["晴","白天"]
    event_links=db.assets()[KA]["events"]
    export=lab.run("map_export")
    path=Path(export["output"])
    assert path.parent==studio.i.data/"exports" and export["count"]==1
    studio.action("annotate",dict(key=KA,patch=dict(name="编辑后",favorite=True)))
    studio.action("annotate",dict(key=KB,patch=dict(name="另一条")))
    before=db.entries("note")
    state=lab.run("map_read",path=str(path))
    assert state["replace"]==state["count"]==1
    lab.run("map_import",path=str(path),sha256=state["sha256"])
    assert db.get("note",KA)["name"]==initial["name"] and db.get("note",KA)["favorite"]
    assert db.assets()[KA]["events"]==event_links
    imported=db.entries("note")
    undo_id=studio.library()["imports"][0]["id"]
    lab.run("map_undo",id=undo_id)
    assert db.entries("note")==before
    redo_id=studio.library()["imports"][0]["id"]
    assert redo_id!=undo_id
    lab.run("map_undo",id=redo_id)
    assert db.entries("note")==imported


def test_import_authorizes_the_same_bytes_that_were_parsed(lab,monkeypatch):
    studio=lab.start()
    studio.action("annotate",dict(key=KA,patch=dict(name="已确认")))
    path=Path(lab.run("map_export")["output"])
    expected=path.read_bytes()
    approval=lab.run("map_read",path=str(path))
    changed=json.loads(expected)
    changed["notes"][KA]["name"]="尚未确认"
    path.write_text(json.dumps(changed),encoding="utf8")
    original=library.read_json
    def read_then_file_changed(p):
        payload=original(p)
        if p==path:
            p.write_bytes(expected)
        return payload
    monkeypatch.setattr(library,"read_json",read_then_file_changed)
    lab.run("map_import","conflict",path=str(path),sha256=approval["sha256"])
    assert studio.i.db.get("note",KA)["name"]=="已确认"
    assert not studio.i.db.entries("import_backup")


def test_malformed_map_never_partially_imports(lab):
    studio=lab.start()
    db=studio.i.db
    studio.action("annotate",dict(key=KA,patch=dict(name="之前")))
    path=Path(lab.run("map_export")["output"])
    changed=json.loads(path.read_bytes())
    changed["notes"][KA]["name"]="候选"
    changed["notes"][KB]=dict(events=["not-a-known-event"])
    path.write_text(json.dumps(changed),encoding="utf8")
    lab.run("map_read","failed",path=str(path))
    assert db.entries("note")=={KA:{"name":"之前"}} and not db.entries("import_backup")


def test_malformed_preferences_file_does_not_prevent_explicit_connect(lab):
    first=lab.start()
    lab.run("backup")
    anchor=first.i.base.path
    config=first.config
    lab.close()
    config.write_bytes(b'{"game":')
    second=lab.start()
    assert second.i.game==lab.game and second.i.base.path==anchor and second.library()["assets"]
