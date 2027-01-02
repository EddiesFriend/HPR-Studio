"""Opt-in PC fixture tests. All writes are to disposable game copies."""
from hashlib import sha256
import os
from pathlib import Path

import pytest
from PIL import Image

from hpr import dashboard, dashboard_api, dashboard_style, peak_palette as peak, stock, vault
from hpr.dashboard_bundle import Bundle
from hpr.tasks import Task
from research import qa_studio_fixtures as qa
from research.qa_studio_fixtures import lab


def fixture(rel):
    base = os.environ.get("HPR_DASHBOARD_GAME")
    if not base or not (Path(base) / rel).is_file():
        pytest.skip("Set HPR_DASHBOARD_GAME to an unmodified PC resource snapshot")
    return (Path(base) / rel).read_bytes()


def test_palette_canonical_and_tamper():
    source = fixture(peak.PATH)
    for n in (1, 2, 5, 13, 15):
        names = tuple(f"#32E9{i:02X}" for i in range(n))
        result = peak.build(source, names)
        assert peak.parse(result) == (source, names)
        for location in (4, 120, 17600, -1):
            corrupt = bytearray(result)
            corrupt[location] ^= 1
            with pytest.raises(ValueError):
                peak.parse(bytes(corrupt))
    for bad in (["#FF0000"], ["#FF66CC"]*2, ["TO,FOO"], ["#ff66cc"], ["#1234567"]):
        with pytest.raises(ValueError):
            peak.build(source, bad)


@pytest.mark.parametrize("mode",["demand","full"])
def test_palette_references_clear_last_and_replay(lab, monkeypatch, mode):
    for rel in (*vault.DASHBOARD_PATHS,peak.PATH):
        qa.put(lab.game/rel, fixture(rel))
    monkeypatch.setattr(stock.Stock, "build", property(lambda _: "10351285"))
    monkeypatch.setattr(stock, "_EXE_SHA256", sha256((lab.game/qa.EXE).read_bytes()).hexdigest())
    st = lab.start()
    lab.run("backup", **({"mode":"demand"} if mode=="demand" else {}))
    db = st.i.db
    ui = lab.game/peak.PATH

    def stage(keys, colour, extras=False):
        state = lab.run("dashboard",key="h1")
        styles = {"speed":{"overspeed":colour}}
        images = {}
        if extras:
            styles.update(gear={"palette":"#A855F7"},hudBountyText={"color":"#E0BB4F","size":92})
            images["hudWeapon"] = dashboard_api._url(Image.new("RGBA",(582,306),"#37639F"))
            images["needle"] = dashboard_api._url(Image.new("RGBA",(18,252),"#32E9D1"))
        params = dict(group=state["group"],revisions={k:None for k in vault.DASHBOARD_KEYS.values()},
                      keys=keys,styles=styles,images=images)
        lab.run("stage",items=[dict(key="h1",baseSha=state["sha"],params=params)])
    def apply(keys, **options):
        review = lab.review(*keys, **options)
        assert not review["canHot"]
        return lab.run("apply", id=review["id"])
    def refs():
        return peak.parse(ui)[1]
    stage(["h7"], "#FF66CC")
    scheme = lab.run("scheme",name="A",items=[{"key":"h7"}])
    review = lab.review("h7")
    assert review["items"][0]["from"] == "palette"
    assert review["backupCount"] == (2 if mode=="demand" else 0)
    lab.running = True
    assert lab.run("apply",id=review["id"],mode="after")["queued"]
    lab.running = False
    first = st.changes.drain(review["id"],Task("q","queue_apply"))
    assert refs() == ("#FF66CC",)
    stage(["h1"], "#32E9D1", True)
    second = apply(["h1"])
    assert set(refs()) == {"#FF66CC","#32E9D1"}
    assert peak.references(lab.game/db.file("h1","file")["rel"]) == {"#32E9D1"}
    apply(["h7"], **{"from":"history","id":first["id"]})
    assert refs() == ("#32E9D1",)
    apply(["h7"], **{"from":"scheme","id":scheme["id"]})
    assert set(refs()) == {"#FF66CC","#32E9D1"}
    apply(["h1"], **{"from":"history","id":second["id"]})
    assert refs() == ("#FF66CC",)
    apply(["h7"], **{"from":"baseline"})
    assert ui.read_bytes() == fixture(peak.PATH)
    assert not st.i.vault.pending_recovery()
    for rel in vault.DASHBOARD_PATHS:
        assert (lab.game/rel).read_bytes() == fixture(rel)
    stage(["h7"], "#2CFF29")
    review = lab.review("h7")
    ui.write_bytes(ui.read_bytes() + b"external")
    lab.run("apply",id=review["id"],expected="conflict")
    assert ui.read_bytes().endswith(b"external")
    assert (lab.game/db.file("h7","file")["rel"]).read_bytes() == fixture(vault.DASHBOARD_PATHS[6])
