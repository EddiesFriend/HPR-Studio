"""Loading controls with no live installation dependency or game operations.

The test documents distinguish a parser rejection from an actual display failure.
Malformed specimens stay in memory. Valid edits live only in tmp/qa_loading.
"""
from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import struct

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("loading_limits_study",ROOT/"research/loading/study.py")
study = module_from_spec(spec)
spec.loader.exec_module(study)


@pytest.fixture(scope="module")
def observed_source():
    if not all((study.TRIALS/"before"/key).is_file() for key in study.ANCHORS.values()):
        pytest.skip("Local test copies unavailable")
    return study.frozen("pre")


@pytest.fixture(scope="module")
def inputs(observed_source):
    return study.input_controls()


@pytest.fixture(scope="module")
def variants(observed_source):
    rows = study.mutation_controls()
    assert len({item["name"] for item in rows})==len(rows)==20
    return {item["name"]:item for item in rows}


def test_111_copy_inventory_and_earlier_audit_agree():
    if not study.SNAPSHOT.is_dir():
        pytest.skip("Requires the existing read-only installation copy")
    catalog = study.inventory()
    summary = catalog["summary"]
    assert len(catalog["files"])==summary["count"]==111
    assert summary["matchingStockRecords"]==summary["matchedPriorAudit"]==111
    assert summary["uniqueInternalIds"]==summary["uniquePayloads"]==111
    assert len({entry["maskedHeaderTailSha256"] for entry in catalog["files"]})==1
    assert summary["blocks"]==111*512*512 and summary["threeColor"]>0
    assert summary["transparentBlocks"]==0
    assert sorted(group["match"] for group in summary["mtimeGroupsFromStockAudit"].values())==[49,62]
    assert catalog==study.get_json("evidence/loading_limits/inventory.json")


def test_original_has_no_dds_prefix_and_matches_derived_capacity(observed_source):
    data=observed_source
    assert data[:4]==b"bnd2" and data[256:260]!=b"DDS "
    assert struct.unpack_from("<4H",data,0xb4)==(2048,2048,1,1)
    assert struct.unpack_from("<I",data,0xac)[0]==71 and data[0xbd]==1
    assert len(data)==256+(2048//4)*(2048//4)*8+128
    for offset in (0x44,0x54):
        assert struct.unpack_from("<I",data,offset)[0]&0xfffffff==2097152
    assert study.layout(data)["internalId"]=="E735A45B"


def test_identical_pixels_across_file_sizes_reproduce_actual_game_test(inputs):
    first,second=inputs["fileBytes"]
    assert first["dimensions"]==second["dimensions"]==[2560,1440]
    assert first["inputBytes"]>study.TOTAL>second["inputBytes"]
    assert first["inputSha256"]!=second["inputSha256"]
    assert first["rgbaSha256"]==second["rgbaSha256"]
    assert first["outputSha256"]==second["outputSha256"]
    assert all(case["trialCanvasSha256"]==study.ANCHORS["B"] for case in (first,second))
    assert first["outputSha256"]!=first["trialCanvasSha256"]


def test_equal_bytes_with_64_fold_change_in_pixel_count(inputs):
    low,high=inputs["pixelCount"]
    assert low["inputBytes"]==high["inputBytes"]==32768
    assert low["pixelCount"]*64==high["pixelCount"]
    for sample in (low,high):
        w,h=sample["dimensions"]
        assert w*9==h*16
    assert low["outputSha256"]==high["outputSha256"]


@pytest.mark.parametrize("fit",["contain","cover","stretch"])
def test_equal_pixel_count_and_file_length_isolate_aspect(inputs,fit):
    cases=[r for r in inputs["aspectRatio"] if r["fit"]==fit]
    assert len(cases)==3 and {r["inputBytes"] for r in cases}=={32768}
    assert {r["pixelCount"] for r in cases}=={589824}
    assert {tuple(r["dimensions"]) for r in cases}=={(1024,576),(768,768),(576,1024)}
    for row in cases:
        w,h=row["dimensions"]
        observed_w,observed_h=row["displayCircle"]
        expected_ratio=(16*h)/(9*w) if fit=="stretch" else 1
        assert observed_w/observed_h==pytest.approx(expected_ratio,rel=.008)
        if w!=1024:
            assert (max(row["cornerRgb"])<20)==(fit=="contain")
        raw_w,raw_h=row["surfaceCircle"]
        assert raw_w/raw_h==pytest.approx(expected_ratio*9/16,rel=.008)


def test_different_dds_encodings_converge_to_same_bc1(inputs):
    one,three=inputs["ddsFormat"]
    assert one["inputFormat"]=="DXT1" and three["inputFormat"]=="DXT5"
    assert one["inputBytes"]-128==(three["inputBytes"]-128)//2
    assert one["rgbaSha256"]==three["rgbaSha256"]
    assert one["outputDxgi"]==three["outputDxgi"]==71
    assert one["outputSha256"]==three["outputSha256"]


def test_rgb565_endpoints_and_decoded_color(inputs):
    samples=inputs["channels"]["swatches"]
    assert [v["c0"] for v in samples]==["f800","07e0","001f","ffff"]
    assert [v["rgba"] for v in samples]==[
        [255,0,0,255],[0,255,0,255],[0,0,255,255],[255,255,255,255]]
    assert all(s["selector"]==0 and s["c0"]==s["c1"] for s in samples)


def test_edits_conserve_encoded_capacity(inputs):
    rows=[item for group in inputs.values() for item in (group if isinstance(group,list) else [group])]
    assert len(rows)==16
    assert all(row["validated"] and row["payloadBytes"]==2097152 and
               row["containerBytes"]==2097536 for row in rows)


@pytest.mark.parametrize(("name","phrase"),[
    ("minus-16-blocks","数据长度"),
    ("plus-16-blocks","数据长度"),
    ("different-index-lengths","偏移"),
    ("wrong-dxgi-only","BC1"),
    ("bc3","BC1"),
    ("second-mip","单级"),
    ("non-aligned-block","对齐"),
    ("wrong-platform","重制版 PC"),
    ("compressed-flag-only","重制版 PC"),
    ("id-mismatch","内部 ID"),
])
def test_structurally_inconsistent_or_out_of_scope(variants,name,phrase):
    case=variants[name]
    assert not case["inspect"] and not case["validated"]
    assert phrase in case["inspectError"]


@pytest.mark.parametrize("name",[
    "aligned-extra-padding","same-size-reshaped","unknown-descriptor-padding",
    "other-name","one-missing-pad-byte",
])
def test_parseable_but_not_authorized_as_a_replacement(variants,name):
    case=variants[name]
    assert case["inspect"] and not case["validated"]
    assert not case["matchesOriginalExtent"]
    assert "头部" in case["validationError"]


def test_consistent_length_and_alignment_are_not_sufficient(variants):
    for name,expected in (("minus-16-blocks",2097024),("plus-16-blocks",2097280)):
        case=variants[name]
        assert case["tableLength"]==case["packedLength"]==case["pixelBytes"]==expected
        assert expected%128==case["bodyStart"]%128==0
        assert case["resolution"]==[2048,2048] and case["dxgi"]==71 and case["mips"]==1
        assert not case["validated"]
    assert variants["bc3"]["pixelBytes"]==2*2097152
    assert variants["second-mip"]["pixelBytes"]==2097152+524288


@pytest.mark.parametrize(("name","alpha_holes","accepted"),[
    ("reference",0,True),("actual-replacement",0,True),("solid-black",0,True),
    ("one-transparent-block",16,False),("fully-transparent",4194304,False),
])
def test_content_visibility_is_separate_from_file_size(variants,name,alpha_holes,accepted):
    case=variants[name]
    assert case["inspect"] and case["matchesOriginalExtent"]
    assert case["fileBytes"]==2097536
    assert case["decodedTransparentPixels"]==alpha_holes and case["validated"] is accepted
    if not accepted:
        assert "透明" in case["validationError"]


def test_three_recorded_in_game_states_order_matches_visible_result(observed_source):
    if not (study.FRAMES/"base1.jsonl").is_file():
        pytest.skip("Game recordings not included")
    results=study.field()
    assert results["restoredTimestamp"] and results["noFurtherChangeInExitAudit"]
    rows=results["rows"]
    assert [r["target"] for r in rows]==["A0","B","pre"]
    assert [r["photo"] for r in rows]==["base1-loadA4.jpg","base1-loadB1.jpg","base1-restartF3.jpg"]
    assert rows[0]["before"]==rows[-1]["after"]==study.sha(observed_source)
    for row in rows:
        scores=row["comparison"]
        match=scores[row["target"]]
        assert row["sameHeaderAndTail"] and row["changedBlocks"]>0
        assert match["grayCorrelation"]>.95
        assert all(v["meanAbsRgb"]-match["meanAbsRgb"]>20 for k,v in scores.items() if k!=row["target"])
        if row["target"]!="pre":
            assert row["ring"]["surface"]==[529,940]
            assert row["ring"]["observed"]==[441,441]
