"""Pass HPR_PLATE_GAME pointing at a local read-only PC resource snapshot.

Only three packages are read from that directory. Every write goes to an
isolated fixture, including game copies, backups, designs and transaction logs.
"""
import os
import zlib
from pathlib import Path

import pytest
from PIL import Image

from hpr import dashboard_api, plate
from hpr.tasks import Task
from research import qa_studio_fixtures as qa
from research.qa_studio_fixtures import lab


KEYS = ("p1", "p6", "p10")
PATHS = tuple(plate.PATHS[key] for key in KEYS)


def pixels(target):
    size = plate.WIDE_SIZE if target == "eu" else plate.SIZE
    return dashboard_api._url(Image.new("RGB", size, {"eu": "blue", "racer": "green", "cop": "orange"}[target]))


def item(db, key, images, restore=None):
    return {"key": key, "kind": "plate", "variant": "file", "baseSha": db.file(key, "file")["sha256"],
            "draftRev": None, "params": dict(images=images, restore=restore or [])}


@pytest.fixture
def snapshot(lab):
    path = os.environ.get("HPR_PLATE_GAME")
    if not path:
        pytest.skip("Set HPR_PLATE_GAME to test with local copies of PC game files")
    for rel in PATHS:
        qa.put(lab.game / rel, (Path(path) / rel).read_bytes())
    lab.start()
    return lab


def test_saved_design_cas_and_structure_checks(snapshot):
    s = snapshot
    db = s.studio.i.db
    hashes = {key:db.file(key,"file")["sha256"] for key in KEYS}
    for key, sha in hashes.items():
        current = s.run("plate", op="read", key=key, sha=sha)
        assert set(current["images"]) == ({"cop","racer"} if key=="p1" else {"eu"})
    design = {"version": 1, "targets": {"racer": {"template": "cn-green","number": "粤A·D13203"},
                                        "eu":{"template":"studio-racing","number":"EU 132"}}, "wide":["p6","p10"]}
    kwargs = dict(op="save", sha=hashes["p1"], design=design, revision=None,
                  wideSha={k:hashes[k] for k in design["wide"]})
    before = s.run("plate", **kwargs)
    s.run("plate", expected="conflict", **kwargs)
    s.close()
    s.start()
    assert s.run("plate", op="load")["design"] == design
    kwargs["revision"] = before["revision"]
    kwargs["wideSha"]["p10"] = "1"*64
    s.run("plate", expected="conflict", **kwargs)
    a = plate.PlateBundle(s.game / PATHS[1])
    b = plate.PlateBundle(s.game / PATHS[2])
    with pytest.raises(ValueError):
        plate.validate(a, b)
    with pytest.raises(ValueError):
        plate.validate(a, rel=PATHS[2])
    with pytest.raises(ValueError):
        a.restore(b, ["eu"])

    # Re-label the compression level of a *different* stream. This leaves
    # decoded data and every length valid, but still changes non-plate bytes.
    rid = next(r for r in a._streams if r < 0)
    _, start, end = a._streams[rid]
    packed = a._stream(rid)
    flag = next(n for n in range(256) if not n & 32 and n != packed[1]
                and (packed[0] * 256 + n) % 31 == 0)
    changed = a._data[:start+1] + bytes([flag]) + a._data[start+2:]
    assert zlib.decompress(changed[start:end]) == zlib.decompress(packed)
    assert plate.inspect(changed) == plate.inspect(a)
    with pytest.raises(ValueError):
        plate.validate(changed, a)


def test_mixed_run_full_backup_scheme_queue_undo_and_single_target(snapshot):
    s = snapshot
    s.run("backup")
    db = s.studio.i.db
    before = qa.hashes(s.game, *PATHS, qa.A)
    old = s.run("scheme", name="Before", items=[{"key": k, "from":"current"} for k in KEYS])
    items = [item(db, "p1", {key:pixels(key) for key in ("racer", "cop")}),
             item(db, "p6", {"eu": pixels("eu")}), item(db, "p10", {"eu": "same"}), s.input()]
    assert s.run("stage", items=items)["count"] == 4
    new = s.run("scheme", name="After", items=[{"key": k} for k in KEYS])
    s.running = True
    plan = s.review(*KEYS, qa.KA)
    assert not plan["canHot"] and len(plan["items"]) == 4
    assert s.run("apply", id=plan["id"], mode="after")["queued"]
    assert not s.studio.changes.drain(plan["id"], Task("test", "queue_apply"))
    assert qa.hashes(s.game, *PATHS, qa.A) == before
    s.running = False
    written = s.studio.changes.drain(plan["id"], Task("test", "queue_apply"))
    changed = qa.hashes(s.game, *PATHS, qa.A)
    assert written["count"] == 4 and all(before[p] != changed[p] for p in changed)
    original = plate.PlateBundle(s.game / PATHS[0])
    assert original.image("racer").getpixel((0,0))[1] > 110
    prior = s.run("plate", op="read", sha=changed[PATHS[0]], baseline=True)
    s.run("stage", items=[item(db, "p1", {}, ["racer"])])
    s.run("apply", id=s.review("p1")["id"])
    partial = plate.PlateBundle(s.game / PATHS[0])
    assert partial.fingerprint("cop") == original.fingerprint("cop")
    assert dashboard_api._url(partial.image("racer")) == prior["images"]["racer"]
    for preset, expected in [(old, before), (new, changed)]:
        ref = s.review(*KEYS, **{"from": "scheme", "id": preset["id"]})
        s.run("apply", id=ref["id"])
        assert qa.hashes(s.game,*PATHS) == {p:expected[p] for p in PATHS}
    undo = s.review(*KEYS, qa.KA, **{"from": "history", "id": written["id"]})
    s.run("apply", id=undo["id"])
    assert qa.hashes(s.game,*PATHS,qa.A) == before
    assert not s.studio.i.vault.pending_recovery()


def test_wide_plate_external_conflict_aborts_entire_batch(snapshot):
    s = snapshot
    db = s.studio.i.db
    items = [item(db, "p1", {"racer": pixels("racer")}), item(db, "p6", {"eu": pixels("eu")})]
    path = s.game / PATHS[1]
    external = plate.PlateBundle(path).replace({"eu": Image.new("RGB", plate.WIDE_SIZE, "red")})
    path.write_bytes(external)
    s.run("stage", expected="conflict", items=items)
    assert not db.entries("draft")
    assert path.read_bytes() == external
