"""Exercise Studio through its public commands on private, disposable file copies.

Set HPR_DASHBOARD_GAME to the *read-only* root of an HPR PC resource snapshot
for the integration tests. No shipped test data contains any game resources.
"""
import base64
from io import BytesIO
import json
import os
from pathlib import Path
import re

from PIL import Image
import pytest

from hpr import catalog, dashboard, dashboard_api, exports, vault
from hpr import hud as hud_layers
from hpr.edits import slot
from hpr.store import draft_revision
from hpr.tasks import Task
from research import qa_studio_fixtures as qa
from research.qa_studio_fixtures import lab

KEYS = tuple(vault.DASHBOARD_KEYS.values())
PATHS = vault.DASHBOARD_PATHS


def _image(key, color=(48, 110, 184, 164)):
    meta = dashboard.metadata()[key]
    return Image.new("RGBA", (meta["width"], meta["height"]), color)


def _url(key):
    return dashboard_api._url(_image(key))


def _row(hud, current, images=None, restore=None, keys=None):
    db = hud.studio.i.db
    revisions = {k: draft_revision(db.get("draft", slot(k, "file"))) for k in KEYS}
    params = dict(images=images or {}, restore=restore or [], group=current["group"], revisions=revisions)
    if keys is not None:
        params["keys"] = keys
    return dict(key="h1", variant="file", baseSha=current["sha"], draftRev=revisions["h1"], params=params)


def _current(hud, key="h1", origin="current", **kwargs):
    return hud.run("dashboard", key=key, variant="file", **{"from": origin}, **kwargs)


def _apply(hud, keys, **options):
    plan = hud.review(*keys, **options)
    assert not plan["canHot"]
    return hud.run("apply", id=plan["id"])


def _populate(lab):
    path = os.environ.get("HPR_DASHBOARD_GAME")
    if not path:
        pytest.skip("Set HPR_DASHBOARD_GAME to test with a local game snapshot")
    for rel in PATHS:
        qa.put(lab.game / rel, (Path(path) / rel).read_bytes())


@pytest.fixture
def hud(lab):
    _populate(lab)
    lab.start()
    lab.run("backup")
    return lab


def test_open_refreshes_arms_race_name_from_cached_files_without_changing_user_notes(lab, monkeypatch):
    _populate(lab)
    with monkeypatch.context() as legacy:
        legacy.setitem(catalog._DASHBOARD_SCENES, "1091104", ("线上军备竞赛", "Online Arms Race"))
        studio = lab.start()
        assert studio.i.db.assets()["h1"]["name"] == "仪表盘 · 线上军备竞赛"
        note = dict(name="我的线上军备竞赛", name_en="My HUD", scenes=["自选场景"], favorite=True)
        studio.action("annotate", dict(key="h1", patch=note))
        physical = studio.i.db.file("h1", "file")
        assert not physical["error"]
        lab.close()

    # Startup should refresh built-in labels even when all file metadata is reused.
    studio = lab.start()
    library = studio.library()
    asset = next(a for a in library["assets"] if a["key"] == "h1")
    assert asset["name"] == "仪表盘 · 线上武装竞速"
    assert asset["name_en"] == "Dashboard · Online Arms Race"
    assert asset["scenes"] == ["驾驶", "线上武装竞速"]
    assert asset["note"] == note == studio.i.db.get("note", "h1")
    assert studio.i.db.file("h1", "file") == physical
    if physical["info"].get(catalog._CHANGE):
        assert library["details"]["scan"]["reused"] >= len(PATHS)


def test_only_known_groups_and_explicit_slots_are_eligible():
    assert len(KEYS) == 15 and len(set(KEYS)) == len(KEYS)
    for rel, key in zip(PATHS, KEYS):
        assert vault.RESOURCE.fullmatch(rel)
        assert catalog.identity(rel) == ("dashboard", key[1:], "file", key)
        assert slot(key, "file") == key + ".file"
        assert not vault.RESOURCE.fullmatch(rel.replace("GROUPS", "_").replace("LAYOUTS", "GROUPS"))
    for rel in ("UI/GROUPS/110.BNDL", "UI/LAYOUTS/1091104.BNDL", "UI/GROUPS/../1091104.BNDL",
                "UI/GROUPS/1091104.BNDL.tmp", "UI/LAYOUTS/792144.BIN"):
        assert not vault.RESOURCE.fullmatch(rel)
    for key, variant in (("h1", "4k"), ("h0", "file"), ("h16", "file"), ("h01", "file")):
        with pytest.raises(ValueError):
            slot(key, variant)
    with pytest.raises(vault.Conflict):
        exports._parse(dict(items=[dict(key="h1")], format="source"))
    with pytest.raises(vault.Conflict):
        exports._parse(dict(items=[dict(key="h1", component="../file")], format="png"))


def test_design_sources_must_be_bounded_decodable_images():
    url = _url("needle")
    assert dashboard_api._picture(url, _image("needle").size).mode == "RGBA"
    design = dict(version=1, sources={"1": url}, layers={"needle": dict(source=1, color="#009166")})
    dashboard_api._check_design(design)
    stream = BytesIO()
    _image("needle").save(stream, format="WEBP", lossless=True)
    webp = "data:image/webp;base64," + base64.b64encode(stream.getvalue()).decode()
    dashboard_api._check_design({**design, "sources": {"1": webp}})
    with pytest.raises(vault.Conflict):
        dashboard_api._picture(webp, _image("needle").size)
    for changes in (dict(version=True), dict(path="test"), dict(sources={"1": "file:///test"}),
                    dict(sources={}), dict(layers={"needle": {"prototype": {}}}),
                    dict(layers={"other": {}}), dict(layers={"needle": {"source": 2}})):
        with pytest.raises((vault.Conflict, ValueError)):
            dashboard_api._check_design({**design, **changes})
    for value in (url, "data:image/png;base64,AAA=", "file:///test", "data:image/jpeg;base64,"):
        with pytest.raises((vault.Conflict, ValueError)):
            dashboard_api._picture(value, (1, 1))


def test_full_dashboard_mixed_queued_transaction_history_and_schemes(hud):
    before = qa.hashes(hud.game, *PATHS, qa.A)
    s = hud.studio
    assets = s.library()["assets"]
    groups = [a for a in assets if a["kind"] == "dashboard"]
    assert len(groups) == len({a["name_en"] for a in groups}) == len(KEYS)
    now = _current(hud)
    assert now["members"] == 15 and now["different"] == []
    # Unknown builds retain ordinary HUD artwork but cannot rebind equipment icons.
    hidden = hud_layers.ICONS if s.i.stock.build != "10351285" else set()
    all_layers = dashboard.metadata().keys() | (hud_layers.metadata().keys() - hidden)
    assert now["components"].keys() == all_layers == now["metadata"].keys()
    assert now["sha"] == before[PATHS[0]]
    assert _current(hud, origin="baseline")["components"] == now["components"]
    start = hud.run("scheme", name="Before", items=[{"key": k, "from": "current"} for k in KEYS])
    changes = {k: _url(k) for k in ("face", "needle", "ticks", "numbers", "healthBase")}
    staged = hud.run("stage", items=[_row(hud, now, changes), hud.input()])
    assert set(staged["ids"]) == {k + ".file" for k in (*KEYS, qa.KA)}
    assert qa.hashes(hud.game, *PATHS, qa.A) == before
    design = _current(hud, origin="draft")
    current_preview = s.poster(dict(key="h1", sha=now["sha"]), 256)
    draft_preview = s.poster({"key": "h1", "from": "draft", "sha": design["sha"]}, 256)
    assert current_preview != draft_preview and current_preview.read_bytes() != draft_preview.read_bytes()
    with Image.open(draft_preview) as poster:
        assert poster.mode == "RGBA" and poster.width == 256
    # A draft represents one concrete scene. Only the current and baseline
    # canvases acquire additional HUD art from other verified scene files.
    lead = dashboard.metadata().keys() | (hud_layers.metadata(hud.game / PATHS[0]).keys() - hidden)
    assert design["components"].keys() == lead
    for k, png in design["components"].items():
        assert (png != now["components"][k]) == (k in changes)
    after = hud.run("scheme", name="Design A", items=[{"key": k} for k in KEYS])
    assert _current(hud, origin="scheme", id=after["id"])["sha"] == design["sha"]
    hud.running = True
    plan = hud.review(*KEYS, qa.KA)
    assert not plan["canHot"] and not plan["external"]
    assert len({item["rel"] for item in plan["items"]}) == len(KEYS) + 1
    assert hud.run("apply", id=plan["id"], mode="after")["queued"]
    assert s.changes.drain(plan["id"], Task("test", "queue_apply")) is None
    hud.run("stage", expected="conflict", items=[_row(hud, now, changes)])
    hud.running = False
    written = s.changes.drain(plan["id"], Task("test", "queue_apply"))
    assert written["count"] == len(KEYS) + 1
    assert not s.i.db.entries("draft") and not s.i.db.entries("queue")
    changed = qa.hashes(hud.game, *PATHS, qa.A)
    assert all(before[rel] != changed[rel] for rel in before)
    current = _current(hud)
    combined = {**now["components"], **design["components"]}
    assert current["different"] == [] and current["components"] == combined
    assert _current(hud, origin="history", id=written["id"])["sha"] == now["sha"]
    partial = hud.run("stage", items=[_row(hud, current, restore=["face"])])
    assert partial["count"] == 13 and "h14.file" not in partial["ids"]
    _apply(hud, [p.split(".")[0] for p in partial["ids"]])
    recovered = _current(hud)
    assert recovered["components"] == {**combined, "face": now["components"]["face"]}
    _apply(hud, KEYS, **{"from": "scheme", "id": start["id"]})
    assert qa.hashes(hud.game, *PATHS) == {k: before[k] for k in PATHS}
    _apply(hud, KEYS, **{"from": "scheme", "id": after["id"]})
    assert qa.hashes(hud.game, *PATHS, qa.A) == changed
    _apply(hud, [*KEYS, qa.KA], **{"from": "history", "id": written["id"]})
    assert qa.hashes(hud.game, *PATHS, qa.A) == before
    assert not s.i.vault.pending_recovery()


def test_editor_save_restart_clear_and_verified_png_exports(hud):
    now = _current(hud)
    assert hud.run("dashboard_load") is None
    url = _url("face")
    layers = {"face": dict(source=1, rotation=-2.5, fit="cover", visible=True, color="#99aabb")}
    design = dict(version=1, layers=layers, sources={"1": url})
    request = dict(sha=now["sha"], group=now["group"], revision=None, design=design)
    saved = hud.run("dashboard_save", **request)
    hud.run("dashboard_save", expected="conflict", **request)
    hud.close()
    hud.start()
    record = hud.run("dashboard_load")
    assert record["design"] == design and record["revision"] == saved["revision"]
    assert url not in json.dumps(hud.studio.library())
    edited = hud.run("dashboard_export", component="face", image=url)
    spec = dict(key="h1", variant="file", component="face", sha=now["sha"])
    current = hud.run("export", items=[spec], format="png")
    for result, png in ((edited, url), (current, now["components"]["face"])):
        folder = Path(result["folder"])
        assert folder.is_relative_to(hud.studio.i.data / "exports")
        files = [p for p in folder.rglob("*") if p.is_file()]
        assert len(files) == 2 and set(p.suffix for p in files) == {".json", ".png"}
        out = next(p for p in files if p.suffix == ".png")
        with Image.open(out) as picture, Image.open(BytesIO(base64.b64decode(png.partition(",")[2]))) as src:
            assert picture.tobytes() == src.tobytes()
    hud.run("dashboard_save", **{**request, "revision": saved["revision"], "design": None})
    assert hud.run("dashboard_load") is None


def test_selected_scene_different_versions_and_interruption(hud):
    before = qa.hashes(hud.game, *PATHS)
    now = _current(hud)
    request = _row(hud, now, dict(needle=_url("needle")), keys=["h2"])
    staged = hud.run("stage", items=[request])
    assert staged["ids"] == ["h2.file"]
    hud.run("stage", expected="conflict", items=[request])
    result = _apply(hud, ["h2"])
    current = _current(hud)
    assert now["sha"] == current["sha"] and current["group"] != now["group"]
    assert current["different"] == ["h2"]
    hud.run("stage", expected="conflict", items=[request])
    v = hud.studio.i.vault
    job = next(row for row in v.history() if row["id"] == result["id"])
    qa.mark_pending(v, job)
    hud.close()
    hud.start()
    assert hud.studio.i.vault.pending_recovery()
    hud.run("recover", id=result["id"])
    assert qa.hashes(hud.game, *PATHS) == before
    assert not hud.studio.i.vault.pending_recovery()


def test_upgrade_rescan_existing_custom_backup_and_old_records(lab, monkeypatch):
    _populate(lab)
    custom_file = lab.game / PATHS[1]
    custom_file.write_bytes(dashboard.replace(custom_file, {"needle": _image("needle")}))
    initial = qa.hashes(lab.game, *PATHS)
    # Keep the previous schema and scan contract. Older scans indexed no HUD
    # slots, though their full initial snapshot already protected the files.
    with monkeypatch.context() as old:
        old.setattr(catalog, "RESOURCE", re.compile("UI/LOADING/[0-9]+[.]BNDL"))
        s = lab.start()
        lab.run("backup")
        assert not set(KEYS) & s.i.db.assets().keys()
        lab.stage()
        preset = lab.run("scheme", name="A", items=[dict(key=qa.KA)])
        draft = s.i.db.get("draft", qa.KA + ".file")
        seal = s.i.base.seal
        lab.close()
    s = lab.start()
    assert s.i.base.seal == seal and s.i.db.get("draft", qa.KA + ".file") == draft
    assert s.i.db.get("scheme", preset["id"])["items"][qa.KA + ".file"] == draft
    now = _current(lab)
    assert now["different"] == ["h2"]
    row = _row(lab, now, {"face": _url("face")})
    lab.run("stage", items=[row])
    own = _current(lab, key="h2", origin="baseline")
    staged = _current(lab, key="h2", origin="draft")
    assert staged["components"]["needle"] == own["components"]["needle"] != now["components"]["needle"]
    _apply(lab, ["h2"])
    lab.run("stage", items=[_row(lab, _current(lab), restore=["face"], keys=["h2"])])
    _apply(lab, ["h2"])
    assert qa.hashes(lab.game, *PATHS) == initial
    assert s.i.db.get("draft", qa.KA + ".file") == draft


def test_update_shadow_and_non_artwork_bundle_changes_never_commit(hud):
    now = _current(hud)
    row = _row(hud, now, {"face": _url("face")}, keys=["h1"])
    hud.run("stage", items=[row])
    qa.put(hud.game / "update" / PATHS[0], b"other version")
    hud.run("review", expected="conflict", items=[dict(key="h1")])
    before = (hud.game / PATHS[1]).read_bytes()
    # Change an unrelated entry in the resource name table, preserving length.
    pos = before.rindex(b'name="') + 6
    changed = before[:pos] + (b"A" if before[pos] != 65 else b"B") + before[pos + 1:]
    dashboard.inspect(changed)
    candidate = qa.put(hud.home / "candidate.bndl", changed)
    target = hud.game / PATHS[1]
    change = vault.Change(PATHS[1], candidate, qa.snapshot.digest(target), qa.snapshot.digest(candidate))
    with pytest.raises(ValueError):
        hud.studio.i.vault.commit([change], "test", lambda *a: None)
    assert target.read_bytes() == before
    assert not hud.studio.i.vault.history()


def test_external_change_and_unknown_component_never_publish(hud):
    now = _current(hud)
    for bad in (dict(needle=_url("face")), dict(notAComponent=_url("needle"))):
        hud.run("stage", expected="conflict", items=[_row(hud, now, bad)])
    valid = _row(hud, now, {"needle": _url("needle")})
    hud.run("stage", expected="conflict", items=[{**valid, "source": "raw-bundle"}])
    path = hud.game / PATHS[-1]
    data = path.read_bytes()
    qa.same_stamp(path, data[:-1] + bytes([data[-1] ^ 1]))
    before = qa.hashes(hud.game, *PATHS)
    hud.run("stage", expected="conflict", items=[valid])
    assert not hud.studio.i.db.entries("draft")
    assert qa.hashes(hud.game, *PATHS) == before
    assert not hud.studio.i.vault.pending_recovery()

def test_lossless_art_ref_survives_restart_cache_cleanup_and_source_loss(hud):
    import hashlib
    # Transparent high-resolution image. A noisy region forces the old
    # document beyond its embedded-image budget without a game fixture.
    import numpy as np
    pixels = np.random.default_rng(114).integers(0, 256, (1152, 2304, 4), dtype='uint8')
    src = hud.home / '高清仪表.png'
    Image.fromarray(pixels).save(src)
    key = hashlib.sha256(src.read_bytes()).hexdigest()
    pic = hud.run("import", kind="picture", path=str(src))
    ref = hud.run("dashboard_art", source=pic["id"])["ref"]
    assert ref == "art:" + key and src.stat().st_size > 4 << 20
    now = _current(hud)
    design = dict(version=1, sources={"1": ref}, layers={"face": {"source": 1, "zoom": 270}})
    params = dict(sha=now["sha"], group=now["group"], revision=None)
    hud.run("dashboard_save", design=design, **params)
    src.unlink()
    hud.close()
    hud.start()
    record = hud.run("dashboard_load")
    assert record["design"] == design and len(json.dumps(record)) < 2000
    media = hud.studio.media
    assert vault.digest(media.data / "dashboard-art" / key) == key
    for _ in range(2):
        url = hud.run("dashboard_art", ref=ref)["url"]
        cache = media.file(url.split("/")[1])
        with Image.open(cache) as pic:
            assert np.array_equal(np.asarray(pic), pixels)
        media.unpin(url)
        cache.unlink()
    for invalid in ("art:../"+key, "art:"+"0"*64, "https://example.invalid", "file:///etc"):
        with pytest.raises((vault.Conflict, ValueError)):
            dashboard_api._check_design({**design, "sources":{"1": invalid}}, media)
