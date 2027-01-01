"""Cross-check the opt-in career transition viewport and the filter contract."""
import json
from pathlib import Path

import pytest

from hpr.framing import load, resolve
from hpr.video_filter import VideoError, geometry

ROOT = Path(__file__).resolve().parents[1]
INFO = {"width": 4096, "height": 2048}
BOX = (790, 252, 3488, 1804)
PARAMS = {"size": "native", "frameGame": True, "aperture": list(BOX)}


def test_only_calibrated_variant():
    assert resolve(ROOT, "v1272088", "4k", INFO, PARAMS) == BOX
    assert resolve(ROOT, "v1272088", "4k", INFO, {}) is None
    assert resolve(ROOT, "v1272088", "4k", INFO, dict(PARAMS, frameGame=False)) is None
    for key, variant, width, changes in [
        ("v1272088", "std", 4096, {}), ("v1254115", "4k", 4096, {}),
        ("v1272088", "4k", 1920, {}), ("v1272088", "4k", 4096, {"passthrough": True}),
        ("v1272088", "4k", 4096, {"size": "1080"}), ("v1272088", "4k", 4096, {"frameGame": 1}),
        ("v1272088", "4k", 4096, {"aperture": [800, 256, 3200, 1800]}),
    ]:
        with pytest.raises(VideoError):
            resolve(ROOT, key, variant, dict(INFO, width=width), {**PARAMS, **changes})


@pytest.mark.parametrize("field,value", [
    ("visible", [0, 0, 0, 0]), ("visible", [.9, .6, .5, .7]), ("visible", [0, 0, "x", 1]),
    ("aperture", [1, 2, 3, 4]), ("aperture", [-2, 0, 0, 0]), ("aperture", [0, 0, 4096, 2048]),
    ("aperture", [790, 252, 3488, 1803]), ("width", 4500), ("height", None), ("screen", [4, 3])
])
def test_bad_calibration_disabled(tmp_path, field, value):
    folder = tmp_path / "RESOURCE_MAP"
    folder.mkdir()
    assert not load(tmp_path)
    doc = json.loads((ROOT / "RESOURCE_MAP/framing.json").read_bytes())
    doc["items"]["v1272088.4k"][field] = value
    (folder / "framing.json").write_text(json.dumps(doc), encoding="utf8")
    assert not load(tmp_path)


@pytest.mark.parametrize("bad", [(1, 2, 4, 6), (-10, 0, 1920, 1080), (20, 40, 5, 10),
                                  (0, 0, 4098, 2048), (0, 0, 4096), (False, 0, 4096, 2048)])
def test_invalid_bbox(bad):
    with pytest.raises(VideoError):
        geometry(1920, 1080, 4096, 2048, fit="cover", x=.5, y=.5, zoom=1, aperture=bad)


def test_normalization():
    base = dict(width=4096, height=2048, fit="cover", x=.5, y=.5, zoom=1)
    raw = geometry(1920, 1080, **base)
    assert raw[0] == ("crop", "1920:960:0:60")
    corrected = geometry(1920, 1080, aperture=BOX, **base)
    assert corrected[:2] == [("scale", "2698:1552:flags=lanczos"), ("pad", "4096:2048:790:252:black")]
    ref = load(ROOT)["v1272088.4k"]
    l,t,r,b = ref["visible"]
    x,y,right,bottom = BOX
    wf = (r-l)*4096/(right-x)
    hf = (b-t)*2048/(bottom-y)
    assert .994 < min(wf,hf) <= max(wf,hf) < 1
    assert abs(wf/hf-1) < .001


@pytest.mark.parametrize("fit", ["cover", "contain", "stretch"])
def test_nonstandard_aspect(fit):
    for w,h,sar in [(1080, 1920, 1), (3200, 600, 1), (720, 576, 16/15), (1091, 721, 1)]:
        for focus in (0, .5, 1):
            for scale in (1, 1.374, 8):
                steps = dict(geometry(w, h, 4096, 2048, fit=fit, x=focus, y=focus, zoom=scale,
                                      sar=sar, aperture=BOX))
                _,_,x,y,_ = steps["pad"].split(":")
                cw,ch = map(int, steps["scale"].split(":")[:2]) if "scale" in steps else (w,h)
                assert BOX[0] <= int(x) <= BOX[2]-cw
                assert BOX[1] <= int(y) <= BOX[3]-ch
                assert not (int(x) % 2 or int(y) % 2 or cw % 2 or ch % 2)
                if fit != "contain":
                    assert cw == BOX[2]-BOX[0] and ch == BOX[3]-BOX[1]

