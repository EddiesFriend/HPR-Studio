"""Regression checks for the measured wrap behavior and menu-position evidence."""
from __future__ import annotations

import csv
import hashlib
import itertools
import json
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageFilter

from hpr import decals
from research.decals import positions

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence" / "decals"
GAME = Path(os.environ.get("HPR_GAME") or ROOT / "backup/2027-01-01/game")
requires_captures = pytest.mark.skipif(
    not positions.FRAMES.is_dir(), reason="The source archive excludes private in-game captures"
)
if (EVIDENCE / "layout.json").is_file():
    from research.decals import grid_evidence


def load(path):
    if not EVIDENCE.is_dir() and path.is_relative_to(EVIDENCE):
        pytest.skip("Requires the local evidence dataset")
    return json.loads(path.read_text(encoding="utf-8"))


def test_compensation_is_monotone_opt_in_and_per_channel():
    original = Image.new("RGBA", (256, 1), (255, 184, 3, 1))
    original.putalpha(Image.frombytes("L", (256, 1), bytes(range(256))))
    snapshot = original.tobytes()
    result = decals.compensate_alpha(original)
    assert original.tobytes() == snapshot and result is not original
    assert result.convert("RGB").tobytes() == original.convert("RGB").tobytes()
    values = list(result.getchannel("A").tobytes())
    assert values == sorted(values)
    assert values[0] == 0 and values[-1] == 255
    assert all(a >= b for a, b in zip(values, range(256)))
    assert 195 < values[128] < 210
    assert decals.compensate_alpha(original.convert("RGB")).getchannel("A").getextrema() == (255,255)


@requires_captures
def test_alpha_response_matches_captures():
    from research.decals.measure import marker, ramp, rb
    recorded = load(EVIDENCE / "on-car.json")
    assert marker() == recorded["marker"]
    assert ramp() == recorded["ramp"]
    assert rb() == recorded["rb"]
    response = recorded["ramp"]["median_response"]
    assert response[7] < .06 < response[8] < .12
    assert response[11] < .42 and .45 < response[12] < .58
    assert recorded["rb"]["max_patch_abs_channel_error"] <= 4
    assert recorded["rb"]["mean_patch_abs_channel_error"] <= 1.
    for key, expected in recorded["captures_sha256"].items():
        assert hashlib.sha256((positions.FRAMES / key).read_bytes()).hexdigest() == expected


def test_probe_arrays_discriminate_alpha_and_colour():
    from research.decals import bright, channel_probe, ramp
    example, mask, edits = channel_probe.chart()
    assert len(edits) == 9
    assert all(mask.getpixel(s["center"]) == tuple(s["rgb"]) for s in edits)
    assert all(mask.getpixel(s["center"])[1] == 255 for s in edits)
    assert len({example.getpixel(s["center"]) for s in edits}) == 1
    image, rows = ramp.chart()
    assert len(rows) == 96
    assert [row["rgba"][3] for row in rows[:16]] == list(range(0,256,17))
    assert [image.getpixel(row["center"]) for row in rows] == [row["rgba"] for row in rows]
    image, cells = bright.chart()
    assert len(cells) == 24
    for i in range(8):
        levels = [image.getpixel(cells[r*8+i]["center"])[3] for r in range(3)]
        assert levels[0] <= levels[1] <= levels[2] == 255
        if i < 7:
            assert levels[0] < levels[1]


def _captured_probe(source, canvas):
    """Reproduce just the native-sized Pillow BC1 probes used by the captures."""
    bundle = decals._parse(source)
    diffuse, control = bundle.by_role("D"), bundle.by_role("M")
    assert canvas.size == diffuse.size == control.size
    alpha = canvas.getchannel("A")
    colour = canvas.convert("RGB")
    bleed = canvas.convert("RGBa").filter(ImageFilter.BoxBlur(3)).convert("RGBA")
    colour.paste(bleed.convert("RGB"), mask=alpha.point([255] + [0] * 255))
    mask = Image.merge("RGB", (Image.new("L", canvas.size), alpha, Image.new("L", canvas.size, 255)))
    return bundle.repack({diffuse.rid: colour.tobytes("bcn", 1), control.rid: mask.tobytes("bcn", 1)})


def _check_probe(source, image, report, number):
    canvas = image.convert("RGBA")
    captured = _captured_probe(source, canvas)
    assert hashlib.sha256(captured).hexdigest() == report["after"]
    expected = decals.inspect(source)
    assert expected["resource_ids"]["D"] == number
    assert decals.validate(captured, source) == expected

    # The new fit changes the colour blocks, but cannot move the marker,
    # change its binary coverage, or replace its selection icon.
    current = decals.replace(source, canvas)
    assert decals.validate(current, source) == expected
    original, old, new = map(decals._parse, (source, captured, current))
    assert new.by_role("I").payload == old.by_role("I").payload == original.by_role("I").payload
    assert new.by_role("M").pixels == old.by_role("M").pixels != original.by_role("M").pixels
    alpha = canvas.getchannel("A")
    assert set(alpha.tobytes()) == {0, 255}
    mask = new.by_role("M").decode()
    assert mask.getextrema() == ((0, 0), (0, 255), (255, 255), (255, 255))
    assert mask.getchannel("G").tobytes() == alpha.tobytes()
    visible = np.asarray(alpha) == 255
    reference = np.asarray(canvas.convert("RGB"), dtype=np.int16)[visible]

    def visible_error(bundle):
        decoded = bundle.by_role("D").decode().convert("RGB")
        assert decoded.size == canvas.size
        return np.abs(np.asarray(decoded)[visible] - reference).mean()

    assert visible_error(new) < min(1, visible_error(old))
    assert hashlib.sha256(source.read_bytes()).hexdigest() == report["before"]


def test_all_same_category_duplicates_have_unique_diagnostic_controls():
    catalog = load(positions.MAP)
    groups = {frozenset([key,peer]) for key,row in catalog.items() for peer in row.get("same_artwork",[])
              if catalog[peer]["category_id"] == row["category_id"]}
    reports = load(EVIDENCE / "duplicates.json")
    assert len(reports) == len(groups) == 2
    assert {frozenset([r["asset"],r["identical_peer"]]) for r in reports} == groups
    for report in reports:
        source = GAME/"DECALLIBRARY"/report["asset"]
        if not source.exists():
            pytest.skip("Real duplicate control package unavailable")
        if hashlib.sha256(source.read_bytes()).hexdigest() != report["before"]:
            pytest.skip("Current texture differs from this build's captured baseline")
        number = catalog[report["asset"]]["resource_ids"]["D"]
        with Image.open(EVIDENCE / f"dupe-{number}.png") as image:
            _check_probe(source, image, report, number)


@pytest.mark.skipif(not (EVIDENCE / "layout.json").is_file(), reason="Grid reader requires the local layout")
def test_matrices_have_one_candidate_per_slot():
    # Exhaustively compare the solver on small ties and a non-greedy competition.
    for costs in (
        np.array([[.95,.92,.50],[.94,.30,.01],[.30,.61,.83]]),
        np.array([[.25,.86,.44,.74],[.55,.63,.90,.32]]),
        np.ones((4,4)),
    ):
        actual = grid_evidence.assignment(costs)
        m,n = costs.shape
        assert len(set(actual)) == m
        expected = max(sum(costs[i,j] for i,j in enumerate(perm))
                       for perm in itertools.permutations(range(n), m))
        assert sum(costs[i,j] for i,j in enumerate(actual)) == pytest.approx(expected)


@requires_captures
def test_full_in_game_catalog_and_capture_provenance():
    catalog = load(positions.MAP)
    rebuilt = json.loads(json.dumps(catalog))
    actual = positions.attach(rebuilt)
    assert rebuilt == catalog
    assert sum(actual.values()) == len(catalog) == 906
    assert actual.keys() == {"grid", "placed"}
    assert catalog["TEX_1286748_1286749_DL.BIN"]["slot"] == 15
    assert catalog["TEX_1286748_1286749_DL.BIN"]["slot_confidence"] == "placed"
    summary = load(EVIDENCE / "position-summary.json")
    assert summary["status"] == actual
    assert summary["captures"] == 53
    assert summary["positions_tsv"] == hashlib.sha256(positions.SLOTS.read_bytes()).hexdigest()
    assert summary["placements_tsv"] == hashlib.sha256(positions.PLACEMENTS.read_bytes()).hexdigest()
    assert {row["resource_ids"]["D"] for row in catalog.values() if row["slot_match"] == "marker"} >= {
        1285986, 1286545, 1286748,
    }
    assert sum(row["slot_match"] == "paired" for row in catalog.values()) == 2
    for tab in range(12):
        path = EVIDENCE / "grids" / f"tab{tab:02}.json"
        evidence = load(path)
        assert summary["categories"][tab]["grid_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert len(evidence["paired_markers"]) == int(tab in (1, 7))
        for pair in evidence["paired_markers"]:
            assert catalog[pair["file"]]["slot"] == pair["marker_slot"]
            assert catalog[pair["peer"]]["slot_peer_placement"] == pair["file"]
            assert {catalog[k]["slot"] for k in (pair["file"], pair["peer"])} == set(pair["raw_slots"])
        assert not evidence["missing_slots"]
        assert [r["slot"] for r in evidence["rows"]] == list(range(1, evidence["count"]+1))
        captures = {r["capture"]:r for r in evidence["captures"]}
        for label, record in captures.items():
            frame = positions.FRAMES/label
            assert hashlib.sha256(frame.read_bytes()).hexdigest() == record["sha256"]
            with Image.open(frame) as picture:
                assert grid_evidence.identify(picture.convert("RGB")) == (
                    tab, record["screen_column"], record["screen_row"]
                )
            assert record["first_slot"] == (record["selected_column"]-record["screen_column"])*3+1
        items = {k:v for k,v in catalog.items() if v["category_id"] == tab}
        assert len(items) == evidence["count"]
        seen = set()
        for key, entry in items.items():
            n = entry["slot"]
            assert n not in seen and (entry["column"]-1)*3 + entry["row"] == n
            seen.add(n)
            view = evidence["rows"][n-1]
            assert view["file"] == key
            source = Path(entry["slot_source"]).name
            assert captures[source]["first_slot"] + view["screen_slot"] - 1 == n
            assert view["capture"] == source
            if entry["slot_confidence"] == "placed":
                assert entry["slot_match"] == "marker" and (ROOT/entry["slot_placed"]).is_file()
            if entry["slot_match"] == "paired":
                other = entry["slot_peer_placement"]
                assert other in entry["same_artwork"]
                assert catalog[other]["slot_confidence"] == "placed"
                assert catalog[other]["category_id"] == tab
        assert seen == set(range(1, len(items)+1))


@requires_captures
def test_reindex_preserves_positions_and_refuses_changed_samples():
    from research.decals.build_map import join_reviewed_evidence
    catalog = load(positions.MAP)
    rebuilt = {key:{k:v for k,v in row.items() if not k.startswith(("slot", "tab_")) and
                   k not in {"column", "row"}} for key,row in catalog.items()}
    inventory = load(EVIDENCE / "inventory.json")
    join_reviewed_evidence(rebuilt, inventory, EVIDENCE)
    assert rebuilt == catalog
    inventory[next(iter(inventory))]["sha256"] = "x"*64
    with pytest.raises(RuntimeError, match="样本已变化"):
        join_reviewed_evidence(rebuilt, inventory, EVIDENCE)
    inventory.pop(next(iter(inventory)))
    with pytest.raises(RuntimeError, match="清单"):
        join_reviewed_evidence(rebuilt, inventory, EVIDENCE)


@requires_captures
def test_no_marker_confirmation_without_both_captures(tmp_path, monkeypatch):
    catalog = load(positions.MAP)
    original = positions.PLACEMENTS.read_text(encoding="utf-8").splitlines()
    replacement = tmp_path / "placements.tsv"
    monkeypatch.setattr(positions, "PLACEMENTS", replacement)
    replacement.write_text("\n".join(original[:-1]), encoding="utf-8")
    with pytest.raises(RuntimeError, match="Missing on-car test"):
        positions.attach(catalog)
    replacement.write_text("\n".join(original)[:-2]+"xx", encoding="utf-8")
    with pytest.raises(RuntimeError, match="TEX_"):
        positions.attach(catalog)


def test_rectangle_diagnostic_respects_non_square_original():
    from research.decals import rectangle
    report = load(EVIDENCE / "rectangle.json")
    source = GAME / "DECALLIBRARY" / report["asset"]
    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != report["before"]:
        pytest.skip("Non-square diagnostic input unavailable or changed")
    picture = rectangle.chart()
    assert picture.size == (1024, 512)
    _check_probe(source, picture, report, 1273951)
    assert report["mask_before"][2][0] < 255
    assert report["mask_after"][2] == [255, 255]


@requires_captures
def test_partial_grid_matches_are_never_written_as_deployment_evidence():
    catalog = load(positions.MAP)
    with positions.PLACEMENTS.open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            item = catalog[row["file"]]
            with Image.open(positions.FRAMES/row["selected"]) as clip:
                tab, col, at_row = grid_evidence.identify(clip.convert("RGB"))
            assert tab == item["category_id"] and at_row == item["row"]
            assert col <= item["column"]
    cases = load(EVIDENCE / "grids" / "tab01.json")["128px_pair_checks"]
    assert len(cases) == 4
    assert all(row["selected_correlation"] > row["other_correlation"] + .01 for row in cases)
    weave = load(EVIDENCE / "grids" / "tab08.json")["frequency_checks"]
    assert all(row["score"] > row["runner_up_score"] + .08 for row in weave)
    carbon = load(EVIDENCE / "grids" / "tab09.json")["carbon_check"]
    assert carbon["observed_mean"][0] > carbon["mean_limits"][1][1] + 40


def test_static_pc_material_channel_evidence():
    report = load(EVIDENCE / "material.json")
    assert report["counts"] == {"direct": 16, "weighted_0.375": 8}
    assert len({row["id"] for row in report["variants"]}) == 24
    assert all(item["diffuse"]["channels"] == "RGB" and item["material"]["channels"] == "G"
               for item in report["variants"])
    assert {n for t in report["techniques"] for n in t["variants"]} == {r["id"] for r in report["variants"]}


def test_mask_variants_and_vehicle_wide_controls_are_separate():
    catalog = load(positions.MAP)
    report = load(EVIDENCE / "control-audit.json")
    by_file = report["DECALLIBRARY"]["per_special_texture"]
    assert set(by_file) == {file for file, row in catalog.items() if row["special_mask"]}
    assert all(r["different_pixels"] == sum(n for k,n in r.items() if k.startswith("with_G_"))
               for r in by_file.values())
    assert sum(r["with_G_0"] == r["different_pixels"] for r in by_file.values()) == 26
    reference = report["reference"]
    assert reference["levels"] == 12 and reference["size"] == [2048, 2048]
    assert reference["rasters"]["D"] == reference["rasters"]["M"] == reference["pair_count"]
    controls = reference["370Z_Roadster"]
    assert len({row["M_pixels_sha256"] for row in controls.values()}) == 1
    for file in controls:
        assert file not in catalog
        source = GAME / reference["directory"] / file
        if not source.is_file():
            pytest.skip("No vehicle-wide comparison control")
        assert hashlib.sha256(source.read_bytes()).hexdigest() == controls[file]["sha256"]
        with pytest.raises(decals.DecalError, match="车辆贴图库"):
            decals.replace(source, Image.new("RGBA", (4, 4), "white"))
