"""Users install with no local artwork. Use composition hints only for the matching file."""
from hashlib import sha256
import json
from PIL import Image
import pytest

from hpr import media
from hpr.snapshot import digest


def register(root, key, time):
    doc = {"videos":{"1254910":{"variants":{"4k":{
        "sha256":key, "duration":12, "cover_second":time
    }}}}}
    path = root / "RESOURCE_MAP/videos.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(doc),encoding="utf-8")
    return media.Media(root,root/"work")


@pytest.mark.parametrize("invalid",["4.2", -1, 13, float("nan"), 12, None, True])
def test_invalid_poster_hint(tmp_path, invalid):
    m = register(tmp_path,"a"*64,invalid)
    assert not m._cover_times


def test_signed_content_and_cache_names(tmp_path, monkeypatch):
    sample = tmp_path / "1254910.BIK"
    sample.write_bytes(b"image selection")
    key = digest(sample)
    calls = []
    def capture(path, width, **options):
        calls.append((path,width,options.get("at")))
        return Image.new("RGB",(width,width//2),(22,105,128))
    monkeypatch.setattr(media.video,"thumbnail",capture)
    first = register(tmp_path,key,2.2)
    p = first.poster("video",sample,key,640)
    assert key in p.name
    second = register(tmp_path,key,4.2)
    q = second.poster("video",sample,key,640)
    assert q != p and key not in q.name
    assert second.poster("video",sample,key,640)==q
    assert calls==[(sample,640,2.2),(sample,640,4.2)]
    sample.write_bytes(b"new video")
    third = second.poster("video",sample,digest(sample),640)
    assert third not in (p,q) and calls[-1]==(sample,640,None)
    assert len(calls)==3


def test_wrong_source_after_time_key(tmp_path,monkeypatch):
    path = tmp_path / "movie"
    path.write_bytes(b"other")
    key = sha256(b"source").hexdigest()
    m = register(tmp_path,key,3.4)
    monkeypatch.setattr(media.video,"thumbnail",lambda *a,**k:pytest.fail("unverified source"))
    with pytest.raises(media.Conflict):
        m.poster("video",path,key,720)

