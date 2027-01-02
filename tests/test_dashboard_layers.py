"""Checks for UV ownership, alpha packing and scene-specific dashboard designs.

All layer tests work in memory. The Studio workflow copies its inputs to a
disposable lab. No test writes to the source installation or its backup.
"""
import base64
from io import BytesIO
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from hpr import changes, dashboard as dial, dashboard_api, stock, hud
from hpr.dashboard_bundle import Bundle
from hpr.store import draft_revision
from hpr.vault import DASHBOARD_KEYS, Conflict
from research import qa_studio_fixtures as qa
from research.qa_studio_fixtures import lab


@pytest.fixture(scope="module")
def resources():
    location = os.getenv("HPR_DASHBOARD_GAME") or os.getenv("HPR_GAME")
    root = Path(location) if location else qa.ROOT / "backup/2027-01-01/game"
    if not all((root / rel).is_file() for rel in dial.RELS):
        pytest.skip("Set HPR_DASHBOARD_GAME to a local PC game snapshot")
    return {key: (root / rel).read_bytes() for rel, key in DASHBOARD_KEYS.items()}


def _solid(key, colour=(11, 89, 231, 255)):
    return Image.new("RGBA", dial.PARTS[key][1:3], colour)


def _mask(data_uri):
    prefix, payload = data_uri.split(",", 1)
    assert prefix == "data:image/png;base64"
    with Image.open(BytesIO(base64.b64decode(payload, validate=True))) as im:
        assert im.size == dial.SIZE
        alpha = np.asarray(im.getchannel("A"))
        assert set(np.unique(alpha)) == {0, 255}
        return alpha == 255


def test_disjoint_layers_cover_the_dial_without_corner_bleed():
    metadata = dial.metadata()
    assert set(metadata) == set(dial.COMPONENTS)
    masks = {k: _mask(v["mask"]) for k, v in metadata.items() if v["mask"]}
    assert masks.keys() == dial.LAYERS.keys()
    assert {k for k, v in metadata.items() if v["alphaOnly"]} == dial.ALPHA
    count = np.stack(list(masks.values())).sum(axis=0)
    assert count.max() == 1 and count[0, 0] == count[-1, -1] == 0
    assert masks["face"][289, 322] and masks["panels"][225, 300]
    assert masks["outer"][9, 322] and masks["inner"][121, 322]
    assert len(dial.DIGITS) == 10 and all(masks["numbers"][y, x] for x, y in dial.DIGITS)


@pytest.mark.parametrize("key", sorted(dial.ALPHA))
def test_coverage_encoding_uses_alpha_only_and_preserves_orientation(key):
    # Include cut-outs at all 16 positions inside a compression block.
    image = _solid(key)
    x, y = np.arange(image.width)[None, :], np.arange(image.height)[:, None]
    alpha = np.where((x % 4 + (y % 4) * 4) == ((x // 4 + 3*y // 4) % 16), 0, 255)
    binary = key == "redline"
    if binary:
        alpha = np.where(alpha == 0, 127, 128)
    image.putalpha(Image.fromarray(alpha.astype("uint8")))
    black = Image.new("RGBA", image.size)
    black.putalpha(image.getchannel("A"))
    raw = dial._encode_mask(image, binary)
    assert raw == dial._encode_mask(black, binary)
    decoded = Image.frombytes("RGBA", image.size, raw, "bcn", (1 if binary else 3,))
    expected = (alpha >= 128).astype("uint8") * 255
    assert np.array_equal(np.asarray(decoded.getchannel("A")), expected)


@pytest.mark.parametrize("key", dial.COMPONENTS)
def test_each_layer_can_roundtrip_without_altering_neighbours(resources, key):
    source = resources["h1"]
    before = Bundle(source)
    candidate = dial.replace(before, {key: _solid(key)})
    assert candidate != source
    after = Bundle(candidate)
    rid, w, h, *_ = dial.PARTS[key]
    assert after.validate_against(before, {rid}) == {rid}
    assert dial.validate(after, before, components=[key])["editable"]
    prior = dial.render_components(before)
    rendered = dial.render_components(after)
    assert {k for k in prior if prior[k].tobytes() != rendered[k].tobytes()} == {key}
    if rid == dial.DIAL:
        region = _mask(dial.metadata()[key]["mask"])
    else:
        region = np.ones((h, w), dtype=bool)
    pixels = np.asarray(after.image(rid))
    changed = np.any(np.asarray(before.image(rid)) != pixels, axis=2)
    assert np.array_equal(changed[:h, :w] & ~region, np.zeros_like(region))
    assert not np.any(changed[h:, :]) and not np.any(changed[:h, w:])
    if key not in dial.ALPHA:
        assert np.all(pixels[:h, :w][region] == (11, 89, 231, 255))
    else:
        assert np.all(pixels[:, :, 3] == 255)
    if key in dial.ALPHA:
        transparent = dial.replace(before, {key: _solid(key, (0, 0, 0, 0))})
        assert dial.preview(transparent).tobytes() != dial.preview(after).tobytes()
    assert dial.replace(after, {}, {key: source}) == source


def test_multiple_layers_and_restoring_into_an_existing_custom_dial(resources):
    first = resources["h1"]
    # Include a custom pixel in the larger raster, outside the visible dial.
    base = Bundle(first)
    pixels = bytearray(base.pixels(dial.DIAL))
    pixels[-4:] = b"test"
    prior = base.replace({dial.DIAL: bytes(pixels)})
    custom = dial.replace(prior, {"face": _solid("face"), "numbers": _solid("numbers")})
    edits = {"face": _solid("face", (224, 137, 17, 220)), "ticks": _solid("ticks"),
             "needle": _solid("needle"), "health": _solid("health")}
    result = dial.replace(custom, edits)
    assert Bundle(result).pixels(dial.DIAL)[-4:] == b"test"
    partial = dial.replace(result, {}, {"face": custom})
    assert partial == dial.replace(custom, {k: v for k, v in edits.items() if k != "face"})
    assert dial.replace(partial, {}, {k: custom for k in edits}) == custom


@pytest.mark.parametrize(("key", "point"), [
    ("face", (121, 369)),  # printed digit within the same raster
    ("numbers", (322, 289)),  # background within the same raster
    ("face", (0, 0)),  # outside the sweep
    ("face", (900, 320)),  # unused raster area
    ("needle", (25, 10)),  # padding after the visible needle
    ("healthBase", (170, 430)),
    ("bottle", (112, 100)),
])
def test_valid_bundle_with_unauthorised_pixels_is_rejected(resources, key, point):
    base = Bundle(resources["h1"])
    rid = dial.PARTS[key][0]
    data = bytearray(base.pixels(rid))
    x, y = point
    data[4*(x + y * base.rasters[rid].w)] ^= 127
    changed = base.replace({rid: bytes(data)})
    assert Bundle(changed).validate_against(base, {rid}) == {rid}
    with pytest.raises(ValueError):
        dial.validate(changed, base, components=[key])


def test_wrong_component_shape_origin_or_channel_set_is_rejected(resources):
    full, dial_only, health_only = resources["h1"], resources["h12"], resources["h14"]
    needle = _solid("needle")
    for image in (needle.convert("RGB"), needle.rotate(90, expand=True)):
        with pytest.raises(ValueError):
            dial.replace(full, {"needle": image})
    for images, saved in (({}, {}), ({"extra": needle}, {}),
                          ({"needle": needle}, {"needle": full}), ({}, {"needle": health_only})):
        with pytest.raises(ValueError):
            dial.replace(full, images, saved)
    with pytest.raises(ValueError):
        dial.replace(dial_only, {"health": _solid("health")})
    with pytest.raises(ValueError):
        dial.preview(health_only, "needle")
    changed = dial.replace(full, {"boost": _solid("boost")})
    with pytest.raises(ValueError):
        dial.validate(changed, full, components=["health"])
    with pytest.raises(ValueError):
        dial.validate(changed, full, components=["unknown"])


def test_open_save_stage_and_restore_only_selected_scene(lab, resources):
    for rel, key in DASHBOARD_KEYS.items():
        raw = resources[key]
        if key == "h9":
            raw = dial.replace(raw, {"needle": _solid("needle")})
        if key == "h14":
            raw = dial.replace(raw, {"wrench": _solid("wrench")})
        qa.put(lab.game / rel, raw)
    before = qa.hashes(lab.game, *dial.RELS)
    db = lab.start().i.db
    lab.run("backup")
    primary = lab.run("dashboard", key="h1")
    drive = lab.run("dashboard", key="h9")
    health = lab.run("dashboard", key="h14")
    assert set(drive["supported"]) == dial.metadata(resources["h9"]).keys() | hud.metadata(resources["h9"]).keys()
    assert set(health["supported"]) == dial.metadata(resources["h14"]).keys() | hud.metadata(resources["h14"]).keys()
    assert "h1" in drive["different"] and "h14" not in drive["different"]
    assert drive["components"]["needle"] != primary["components"]["needle"]
    assert health["components"]["wrench"] != primary["components"]["wrench"]
    assert health["components"]["needle"] == primary["components"]["needle"]
    assert drive["components"]["wrench"] == primary["components"]["wrench"]
    assert lab.run("dashboard", key="h14", **{"from": "baseline"})["components"] == health["components"]
    for key, source, part in (("h1", primary, "ticks"), ("h9", drive, "needle"), ("h14", health, "wrench")):
        design = dict(version=1, sources={}, layers={part: dict(tint="#a0c9f8")})
        lab.run("dashboard_save", key=key, group=source["group"], sha=source["sha"], revision=None, design=design)
    assert set(lab.run("dashboard_load")["design"]["layers"]) == {"ticks"}
    assert set(lab.run("dashboard_load", key="h9")["design"]["layers"]) == {"needle"}
    assert set(lab.run("dashboard_load", key="h14")["design"]["layers"]) == {"wrench"}

    def request(key, current, **changes):
        rev = {k: draft_revision(db.get("draft", k + ".file")) for k in DASHBOARD_KEYS.values()}
        return dict(key=key, baseSha=current["sha"], draftRev=rev[key],
                    params=dict(group=current["group"], revisions=rev, **changes))

    # Context-only artwork may be visible but must not be writable here.
    invalid = request("h14", health, images={"needle": primary["components"]["needle"]}, keys=["h1"])
    lab.run("stage", items=[invalid], expected="conflict")
    item = request("h14", health, images={"wrench": dashboard_api._url(_solid("wrench", (1, 2, 3, 251)))})
    assert lab.run("stage", items=[item])["ids"] == ["h14.file"]
    # An older pending h14 must not survive unnoticed when a new mixed
    # selection changes h1 but would leave h14 at its on-disk version.
    noop = request("h1", primary, restore=["wrench"], keys=["h1", "h14"],
                   images={"face": dashboard_api._url(_solid("face"))})
    stale = lab.run("stage", items=[noop], expected="conflict")
    assert dial.RELS[13] in stale["error"]
    assert list(db.entries("draft")) == ["h14.file"]
    lab.run("apply", id=lab.review("h14")["id"])
    after = qa.hashes(lab.game, *dial.RELS)
    assert [rel for rel in before if before[rel] != after[rel]] == [dial.RELS[13]]
    reset = request("h14", lab.run("dashboard", key="h14"), restore=["wrench"])
    assert lab.run("stage", items=[reset])["ids"] == ["h14.file"]
    lab.run("apply", id=lab.review("h14")["id"])
    assert qa.hashes(lab.game, *dial.RELS) == before


def test_full_restore_cannot_overwrite_an_unrelated_external_resource(lab, resources):
    rel = dial.RELS[0]
    original = resources["h1"]
    path = qa.put(lab.game / rel, original)
    studio = lab.start()
    lab.run("backup")
    preset = lab.run("scheme", name="Saved", items=[{"key": "h1", "from": "current"}])
    # A third-party tool changed a non-dashboard resource after the backup.
    # The package still parses, but the saved copy no longer matches it.
    index = original.rindex(b'name="') + 6
    updated = original[:index] + (b"A" if original[index] != 65 else b"B") + original[index+1:]
    assert dial.inspect(updated)["editable"]
    path.write_bytes(updated)
    lab.run("scan")
    lab.stage()
    for target in ({"key": "h1", "from": "baseline"}, {"key": "h1", "from": "scheme", "id": preset["id"]}):
        failure = lab.run("review", expected="conflict", items=[{"key": qa.KA}, target])
        assert Path(rel).name in failure["error"]
    vault = studio.i.vault
    change = vault.baseline(rel, qa.snapshot.digest(path))
    with pytest.raises(Conflict):
        vault.commit([change], "test", lambda *a: None)
    assert not vault.history() and not studio.i.db.entries("queue")
    assert path.read_bytes() == updated and (lab.game / qa.A).read_bytes() == qa.tiny(qa.A)


def test_dashboard_hot_policy_is_exact_and_independent_of_notes():
    verified = SimpleNamespace(build="10351285")
    for rel, key in DASHBOARD_KEYS.items():
        asset = dict(key=key, kind="dashboard", observation={"hot": "loading"}, family={"hot": "decal"})
        tag, note = changes.policy(asset, "file", rel=rel, stock=verified)
        if rel == "UI/GROUPS/256241.BNDL":
            assert key == "h7" and tag == "dashboard" and "Roadsters Reborn" in note
            assert changes.policy(asset, "file", rel="UI/GROUPS/204710.BNDL", stock=verified)[0] is None
        elif rel == "UI/GROUPS/204710.BNDL":
            assert key == "h4" and tag == "dashboard" and "Escape to the Beach" in note
            assert changes.policy(asset, "file", rel="UI/GROUPS/256241.BNDL", stock=verified)[0] is None
        else:
            assert tag is None
        assert changes.policy(asset, "std", rel=rel, stock=verified)[0] is None
        assert changes.policy(asset, "file", rel=rel, stock=SimpleNamespace(build=None))[0] is None
        assert changes.policy(asset, "file", rel=dial.RELS[0], stock=verified)[0] is None


@pytest.mark.parametrize(("scene", "path"), [
    ("h4", "UI/GROUPS/204710.BNDL"),
    ("h7", "UI/GROUPS/256241.BNDL"),
])
def test_live_dashboard_requires_verified_build_scene_and_confirmation(lab, resources, monkeypatch, scene, path):
    # Simulate process state and build metadata only inside a disposable lab.
    # The source game, its executable and its workspace are never used here.
    rels = [rel for rel, key in DASHBOARD_KEYS.items() if key in {"h1", scene}]
    for rel in rels:
        qa.put(lab.game / rel, resources[DASHBOARD_KEYS[rel]])
    before = qa.hashes(lab.game, *rels)
    studio = lab.start()
    lab.run("backup")
    current = lab.run("dashboard", key="h1")
    params = dict(group=current["group"], revisions={"h1": None, scene: None},
                  images={"needle": dashboard_api._url(_solid("needle"))})
    lab.run("stage", items=[dict(key="h1", baseSha=current["sha"], params=params)])
    lab.running = True
    assert not lab.review(scene)["canHot"]
    verified = SimpleNamespace(available=True, build="10351285")
    monkeypatch.setattr(studio.i, "stock", verified)
    assert not lab.review("h1", scene)["canHot"]
    review = lab.review(scene)
    assert review["canHot"]
    lab.run("apply", expected="conflict", id=review["id"], mode="live", left=False)
    verified.build = "other"
    lab.run("apply", expected="conflict", id=review["id"], mode="live", left=True)
    verified.build = "10351285"
    # The transaction separately checks the executable pinned by the backup.
    lab.run("apply", expected="conflict", id=lab.review(scene)["id"], mode="live", left=True)
    assert qa.hashes(lab.game, *rels) == before
    monkeypatch.setattr(stock, "_EXE_SHA256", qa.snapshot.digest(lab.game / qa.EXE))
    result = lab.run("apply", id=lab.review(scene)["id"], mode="live", left=True)
    assert result["hot"] and result["count"] == 1
    after = qa.hashes(lab.game, *rels)
    assert [r for r in rels if after[r] != before[r]] == [path]
    restore = lab.review(scene, **{"from": "baseline"})
    lab.run("apply", id=restore["id"], mode="live", left=True)
    assert qa.hashes(lab.game, *rels) == before
