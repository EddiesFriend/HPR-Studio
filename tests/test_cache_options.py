"""Per-install cache budget and protected retention through the public dispatcher."""
from PIL import Image
import pytest

from research.qa_studio_fixtures import hashes, lab
from hpr.library import DEFAULT_CACHE_MIB


def test_local_preferences_and_budget_survive_reopen(lab):
    app=lab.start()
    before=hashes(lab.game)
    s=lab.run("cache")
    assert s["limit"]==DEFAULT_CACHE_MIB and s["bytes"]==0 and 512 in s["choices"]
    assert lab.run("cache",op="limit",mib=512)["limit"]==512
    app.action("pref",{"compact":True})
    assert lab.run("cache")["limit"]==512
    lab.close()
    app=lab.start()
    assert lab.run("cache")["limit"]==512
    assert app.library()["preferences"]["compact"]
    assert hashes(lab.game)==before


@pytest.mark.parametrize("options",[
    {"op":"limit","mib":True},{"op":"limit","mib":-1},{"op":"limit","mib":"512"},
    {"op":"bogus"},{"op":"clear","confirmed":False},{"op":"clear","confirmed":1},
    {"op":"clear","kind":"../", "confirmed":True}
])
def test_bad_requests(lab,options):
    lab.start()
    lab.run("cache",expected="failed",**options)
    assert lab.run("cache")["limit"]==DEFAULT_CACHE_MIB


def test_clear_only_known_and_inactive(lab):
    app=lab.start()
    before=hashes(lab.game)
    target=app.media.cache/("picture-"+"a"*64+"-320-2.png")
    side=target.parent/"other.mp4"
    side.write_bytes(b"unclaimed")
    Image.new("RGB",(240,140),(0,55,203)).save(target)
    manager=app.media.cache_manager
    assert manager.created(target)
    manager._grace=0
    ticket=app.media.ticket(target)
    out=lab.run("cache",op="clear",kind="thumbnails",confirmed=True)
    assert out["removedCount"]==0 and out["protectedCount"]==1
    assert app.action("unpin",{"url":ticket})
    assert not app.action("unpin",{"url":ticket})
    lab.run("cache",op="clear",kind="proxies",confirmed=True)
    assert target.exists()
    out=lab.run("cache",op="clear",confirmed=True)
    assert out["removedCount"]==1 and out["unmanagedCount"]==1
    assert side.read_bytes()==b"unclaimed" and not target.exists()
    assert hashes(lab.game)==before

