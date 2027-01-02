"""Opt-in PC HUD workflow. Only disposable copies are passed to Studio."""
from hashlib import sha256
import os
from pathlib import Path

from PIL import Image
import pytest

from hpr import dashboard, dashboard_api, dashboard_style, hud, hud_alias, stock, vault
from hpr.dashboard_bundle import Bundle
from hpr.store import draft_revision
from hpr.tasks import Task
from research import qa_studio_fixtures as qa
from research.qa_studio_fixtures import lab

# Complementary mixed-scene racer groups. The combined canvas has all 14
# shared artwork regions and the 4 equipment cells in the racer layout.
FILES = {p: k for p, k in vault.DASHBOARD_KEYS.items() if k in ("h1", "h8")}


def _start(lab, monkeypatch, mode):
    source = os.environ.get("HPR_DASHBOARD_GAME")
    if not source:
        pytest.skip("Set HPR_DASHBOARD_GAME to a read-only PC resource snapshot")
    for rel in FILES:
        raw = (Path(source) / rel).read_bytes()
        # Existing customization from an earlier build must survive HUD edits.
        custom = dashboard.replace(raw, {"needle": Image.new("RGBA", (18, 252), "#7DBAF2")},
                                   styles={"speed": {"color": "#98DBCA"}, "gear": {"palette": "#A855F7"}})
        qa.put(lab.game / rel, custom)
    # Never use a real executable in this installation.
    monkeypatch.setattr(stock.Stock, "build", property(lambda _: "10351285"))
    monkeypatch.setattr(stock, "_EXE_SHA256", sha256((lab.game / qa.EXE).read_bytes()).hexdigest())
    lab.start()
    lab.run("backup", **({"mode": "demand"} if mode == "demand" else {}))


def _row(lab, canvas, **params):
    pending = lab.studio.i.db
    revisions = {k: draft_revision(pending.get("draft", k + ".file")) for k in FILES.values()}
    return dict(key="h1", baseSha=canvas["sha"], params=dict(group=canvas["group"], revisions=revisions, **params))


def _img(key):
    return dashboard_api._url(Image.new("RGBA", hud.PARTS[key][1:3], (237, 115, 70, 211)))


@pytest.mark.parametrize("mode", ["demand", "full"])
def test_complete_hud_design_queue_partial_restore_presets_and_undo(lab, monkeypatch, mode):
    _start(lab, monkeypatch, mode)
    before = qa.hashes(lab.game, *FILES)
    old = lab.run("dashboard", key="h1")
    available = (hud.PARTS.keys() - hud.ICONS) | hud.GROUP_ICONS["h1"]
    assert old["components"].keys() == old["metadata"].keys() == dashboard.PARTS.keys() | available
    assert old["textKinds"].keys() == hud.STYLES.keys()
    assert old["styles"]["speed"]["color"] == "#98DBCA"
    original = lab.run("scheme", name="Previous dial", items=[{"key": k, "from": "current"} for k in FILES.values()])
    images = {key: _img(key) for key in available}
    styles = {key: dict(color="#32E9D1", size=92) for key in hud.STYLES}
    styles["hudWeaponText"].update(active="#33EAAB", empty="#BA96FF", icons="#FFCD64")
    styles["hudWeaponNumber"].update(active="#FBE960", empty="#4EC3FC")
    design = dict(version=1, sources={"1": images["hudWeapon"]}, styles=styles,
                  layers={"hudWeapon": {"source": 1, "fit": "cover"}, "hudRoadName": {"restore": False}})
    save = lab.run("dashboard_save", sha=old["sha"], group=old["group"], revision=None, design=design)
    stored = lab.run("dashboard_load")
    assert stored["design"] == design and stored["revision"] == save["revision"]
    result = lab.run("stage", items=[_row(lab, old, images=images, styles=styles)])
    assert set(result["ids"]) == {k+".file" for k in FILES.values()}
    assert qa.hashes(lab.game, *FILES) == before
    preset = lab.run("scheme", name="海岸公路", items=[{"key": k} for k in FILES.values()])
    for rel, key in FILES.items():
        draft = lab.run("dashboard", key=key, **{"from": "draft"})
        assert draft["components"].keys() & hud.PARTS.keys() == hud.metadata(lab.game / rel).keys()
        assert draft["sha"] == lab.run("dashboard", key=key, id=preset["id"], **{"from": "scheme"})["sha"]
    lab.running = True
    plan = lab.review(*FILES.values())
    assert not plan["canHot"] and len(plan["items"]) == 2
    assert lab.run("apply", id=plan["id"], mode="after")["queued"]
    assert lab.studio.changes.drain(plan["id"], Task("queue", "queue_apply")) is None
    lab.running = False
    written = lab.studio.changes.drain(plan["id"], Task("queue", "queue_apply"))
    assert written["count"] == 2
    changed = qa.hashes(lab.game, *FILES)
    assert all(before[k] != changed[k] for k in before)
    current = lab.run("dashboard", key="h1")
    assert current["components"]["needle"] == old["components"]["needle"]
    assert current["styles"] == {**old["styles"], **styles}
    assert all(old["components"][k] != current["components"][k] for k in images)
    for path in FILES:
        b = Bundle(lab.game / path)
        assert hud_alias.active(b) == hud_alias.IDS.keys()
        assert dashboard_style.read(b)["gear"]["palette"] == "#A855F7"
    lab.run("stage", items=[_row(lab, current, restore=["hudBounty", "hudWeapon", "hudRoadName", "hudEMP"])])
    lab.run("apply", id=lab.review(*FILES.values())["id"])
    partial = lab.run("dashboard", key="h1")
    for key, png in partial["components"].items():
        expected = old if key in {"hudBounty", "hudWeapon", "hudEMP"} else current
        assert png == expected["components"][key]
    assert partial["styles"] == {**current["styles"], "hudRoadName": old["styles"]["hudRoadName"]}
    for path in FILES:
        assert hud_alias.active(Bundle(lab.game / path)) == {hud.PARTS["hudSpeedwall"][0]}
    for origin, doc, expected in (("scheme", original, before), ("scheme", preset, changed),
                                  ("history", written, before)):
        review = lab.review(*FILES.values(), id=doc["id"], **{"from": origin})
        lab.run("apply", id=review["id"])
        assert qa.hashes(lab.game, *FILES) == expected
    assert not lab.studio.i.vault.pending_recovery()
    lab.close()
    lab.start()
    assert lab.run("dashboard_load") == stored


def test_hud_conflict_and_interrupted_apply_are_recoverable(lab, monkeypatch):
    _start(lab, monkeypatch, "demand")
    files = qa.hashes(lab.game, *FILES)
    old = lab.run("dashboard", key="h1")
    images = {key: _img(key) for key in ("hudBounty", "hudWeaponTrim", "hudRoute")}
    item = _row(lab, old, images=images)
    lab.run("stage", items=[item])
    review = lab.review(*FILES.values())
    applied = lab.run("apply", id=review["id"])
    v = lab.studio.i.vault
    qa.mark_pending(v, next(job for job in v.history() if job["id"] == applied["id"]))
    lab.close()
    lab.start()
    assert lab.studio.i.vault.pending_recovery()
    lab.run("recover", id=applied["id"])
    assert not lab.studio.i.vault.pending_recovery()
    assert qa.hashes(lab.game, *FILES) == files
    request = _row(lab, lab.run("dashboard", key="h1"), images=images)
    other = lab.game / next(rel for rel, key in FILES.items() if key == "h8")
    data = other.read_bytes()
    qa.same_stamp(other, data[:-1] + bytes([data[-1] ^ 1]))
    external = qa.hashes(lab.game, *FILES)
    lab.run("stage", expected="conflict", items=[request])
    assert qa.hashes(lab.game, *FILES) == external
    assert not lab.studio.i.db.entries("draft")


def test_mixed_roles_optional_upload_first_enables_icons_and_can_return_to_text(lab, monkeypatch):
    police = next(path for path, key in vault.DASHBOARD_KEYS.items() if key == "h2")
    monkeypatch.setitem(FILES, police, "h2")
    _start(lab, monkeypatch, "demand")
    before = qa.hashes(lab.game, *FILES)
    previous = lab.run("dashboard", key="h1")
    assert hud.ICONS <= previous["components"].keys()
    # A single upload requires no accompanying style object. A spare racer
    # layout and a police layout retain only their own four sprite names.
    uploads = {key: _img(key) for key in ("hudJammer", "hudEMP", "hudHeli")}
    result = lab.run("stage", items=[_row(lab, previous, images=uploads)])
    assert set(result["ids"]) == {k+".file" for k in FILES.values()}
    lab.run("apply", id=lab.review(*FILES.values())["id"])
    for path, key in FILES.items():
        b = Bundle(lab.game / path)
        art = hud.render_components(b)
        assert hud.styles(b)["hudWeaponText"]["icons"] == "#B2FDFF"
        assert art.keys() & hud.ICONS == hud.GROUP_ICONS[key]
        for cell in art.keys() & hud.ICONS:
            if cell in uploads:
                assert dashboard_api._url(art[cell]) == uploads[cell]
            else:
                assert art[cell].getbbox() is None
    current = lab.run("dashboard", key="h1")
    lab.run("stage", items=[_row(lab, current, styles={"hudWeaponText": {"icons": "stock"}})])
    lab.run("apply", id=lab.review(*FILES.values())["id"])
    assert qa.hashes(lab.game, *FILES) == before
