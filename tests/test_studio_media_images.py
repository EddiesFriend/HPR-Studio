"""Studio image/media regression on isolated, temporary data.

Images are generated in tmp/qa_media. No game or workspace access.
"""
from __future__ import annotations

from pathlib import Path
import struct
import tempfile
import zlib

import numpy as np
from PIL import Image, ImageCms
import pytest

from hpr import images, media
from hpr.snapshot import digest
from hpr.tasks import Task


ROOT = Path(__file__).resolve().parents[1]
QA = ROOT/"tmp/qa_media"


@pytest.fixture
def qa(monkeypatch):
    assert QA.resolve() == QA
    QA.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="check-", dir=QA) as scratch:
        path = Path(scratch)
        assert path.resolve().parent == QA
        for name in ("TEMP","TMP","TMPDIR"):
            monkeypatch.setenv(name, scratch)
        monkeypatch.setattr(tempfile, "tempdir", scratch)
        yield path


@pytest.fixture
def reader(qa):
    return media.Media(qa, qa/"isolated")


def job():
    return Task("测试", "test")


def source(m, path, kind="picture"):
    imported = m.accept(str(path), kind, job())
    assert imported["bytes"] == path.stat().st_size
    assert imported["name"] == path.name and imported["kind"] == kind
    assert imported["url"].startswith("media/")
    ref = m.source(imported["id"])
    assert ref.check(deep=True) == path and ref.info == imported["info"]
    return imported


def png16(path, channels, values, key=None):
    """Make a full precision PNG fixture without pre-quantizing its tRNS key."""
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
    color = {1:0,3:2}[channels]
    pixels = np.asarray(values,dtype=">u2")
    if pixels.ndim<3:
        pixels=pixels.reshape((1,-1,channels))
    height,width,_=pixels.shape
    head = struct.pack(">2I5B",width,height,16,color,0,0,0)
    data = b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",head)
    if key is not None:
        data += chunk(b"tRNS",np.asarray(key,dtype=">u2").tobytes())
    scan = b"".join(b"\0"+row.tobytes() for row in pixels)
    path.write_bytes(data+chunk(b"IDAT",zlib.compress(scan))+chunk(b"IEND",b""))


@pytest.mark.parametrize("ext", ["jpg","jpeg","png","bmp","gif","tga","tiff","webp","dds"])
def test_image_import_formats(qa,reader,ext):
    path = qa/("编辑 样本 甲."+ext)
    Image.new("RGB",(39,22),(48,132,221)).save(path)
    r = source(reader,path)
    assert (r["info"]["width"],r["info"]["height"]) == (39,22)
    thumb = reader.file(r["url"].split("/")[1])
    assert thumb.parent == reader.cache and thumb.suffix == ".png"
    with Image.open(thumb) as decoded:
        assert decoded.mode=="RGBA" and decoded.size==(39,22)
        assert decoded.getpixel((11,11)) == pytest.approx((48,132,221,255),abs=5)


def test_icc_rgb_transparency_key_and_orientation(qa):
    img = Image.new("RGB",(17,9),(7,33,49))
    img.putpixel((1,2),(93,41,220))
    path = qa/"透明色.png"
    exif = Image.Exif()
    exif[274]=6
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    img.save(path,transparency=(7,33,49),icc_profile=icc,exif=exif)
    sha = digest(path)
    result = images.read_image(path)
    assert result.mode=="RGBA" and result.size==(9,17)
    assert result.getpixel((0,0))==(7,33,49,0)
    assert result.getpixel((6,1))==(93,41,220,255)
    assert result.getbbox()==(6,1,7,2)
    assert digest(path)==sha


@pytest.mark.parametrize("mode", ["P","RGBA","RGB","L","LA"])
def test_icc_explicit_alpha_or_color_key(qa,mode):
    image = Image.new(mode,(8,4))
    if mode=="P":
        image.putpalette([17,80,232, 109,87,26])
        image.info["transparency"]=bytes((31,224))
        image.putpixel((2,1),1)
    elif mode=="RGBA":
        image.putpixel((2,1),(91,74,63,75))
    elif mode=="RGB":
        image.putpixel((2,1),(11,94,133))
    elif mode=="LA":
        image.putpixel((2,1),(101,87))
    else:
        image.info["transparency"]=0
        image.putpixel((2,1),240)
    p = qa/"颜色.png"
    image.save(p,icc_profile=ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    with Image.open(p) as original:
        expected = original.convert("RGBA")
    assert images.read_image(p).tobytes()==expected.tobytes()


def test_damaged_profile_preserves_pixels(qa):
    p = qa/"invalid-profile.png"
    Image.new("RGBA",(3,2),(19,178,86,108)).save(p,icc_profile=b"invalid")
    assert images.read_image(p).getpixel((0,0))==(19,178,86,108)


def test_png16_gray_range_and_exact_key(qa):
    p = qa/"16位.png"
    png16(p,1,[0,1,127,128,256,257,16384,32768,49152,65535],key=[127])
    actual = np.asarray(images.read_image(p))
    assert actual[0,:,0].tolist()==[0,0,0,0,1,1,64,128,191,255]
    assert actual[0,:,3].tolist()==[255,255,0,255,255,255,255,255,255,255]


def test_png16_rgb_key_before_rounding(qa):
    p = qa/"RGB16-key.png"
    # Exactly one pixel is transparent despite rounding to the same displayed RGB.
    key = (32768,257,8224)
    png16(p,3,[key,(32769,257,8224),(0,0,0),(65535,65535,65535)],key=key)
    assert np.asarray(images.read_image(p))[0].tolist()==[
        [128,1,32,0],[128,1,32,255],[0,0,0,255],[255,255,255,255]]


def test_png16_streaming_decoder_crosses_read_boundaries(qa):
    p=qa/"large-key.png"
    data=np.random.default_rng(405).integers(0,65536,(281,385,3),dtype=np.uint16)
    key=data[47,52].copy()
    png16(p,3,data,key)
    assert p.stat().st_size>2*256*1024
    actual=np.asarray(images.read_image(p))
    assert np.array_equal(actual[:,:,:3],np.rint(data/257).astype(np.uint8))
    assert np.array_equal(actual[:,:,3]==0,np.all(data==key,axis=2))


@pytest.mark.parametrize("dtype",["<u2",">u2"])
def test_tiff16_range(qa,dtype):
    p = qa/"16bit.tiff"
    Image.fromarray(np.array([[0,257,32768,65535]],dtype=dtype)).save(p)
    assert np.asarray(images.read_image(p))[0,:,0].tolist()==[0,1,128,255]


def test_bounds_are_checked_before_decode(qa,monkeypatch):
    file = qa/"wide.png"
    Image.new("L",(32769,1),22).save(file)
    with pytest.raises(ValueError,match="图片过大"):
        images.read_image(file)
    Image.new("RGB",(100,80)).save(file)
    monkeypatch.setattr(images,"MAX_PIXELS",7999)
    with pytest.raises(ValueError,match="图片过大"):
        images.read_image(file)


def test_editor_render_geometry_and_source_unchanged():
    art=Image.new("RGBA",(80,40),"#ff0000")
    art.paste((0,0,255,255),(40,0,80,40))
    pixels=art.tobytes()
    def render(**opts):
        return images.render(art,(100,100),opts,transparent=True)
    assert render().getbbox()==(0,25,100,75)
    assert render(fit="stretch").getbbox()==(0,0,100,100)
    assert render(fit="cover").getbbox()==(0,0,100,100)
    assert render(angle=90).getbbox()==(25,0,75,100)
    assert render(angle=90).getpixel((50,10))==(255,0,0,255)
    assert render(angle=-90).getpixel((50,10))==(0,0,255,255)
    assert render(x=-.5).getbbox()==(0,25,50,75)
    assert render(x=.1,y=.2,zoom=.4).getbbox()==(40,60,80,80)
    assert render(angle=360).tobytes()==render().tobytes()
    assert art.size==(80,40) and art.tobytes()==pixels


def test_loading_matte_and_decal_alpha_are_separate():
    art=Image.new("RGBA",(20,10),(254,64,32,128))
    out=images.render(art,(40,40),{"fit":"contain","matte":"#123456"})
    assert out.mode=="RGB" and out.getpixel((12,2))==(18,52,86)
    assert out.getpixel((20,19))==pytest.approx((136,58,59),abs=1)
    decal=images.render(art,(40,40),transparent=True)
    assert decal.mode=="RGBA" and decal.getpixel((20,19))[-1]==128
    assert decal.getpixel((12,2))[-1]==0


def test_transparent_and_offscreen_decal_rejected():
    with pytest.raises(ValueError,match="可见图案"):
        images.render(Image.new("RGBA",(20,12)),(24,24),transparent=True)
    with pytest.raises(ValueError,match="可见图案"):
        images.render(Image.new("RGB",(20,12),"white"),(24,24),{"x":2},transparent=True)


@pytest.mark.parametrize("params",[
    [],False,{"zoom":0},{"zoom":.029},{"zoom":40.1},{"x":-41},{"x":None},{"angle":True},
    {"fit":"other"},{"angle":361},{"angle":-361},{"y":float("inf")},{"x":float("nan")},
    {"zoom":"NaN"},{"angle":{}},{"y":[]},{"y":"invalid"},pytest.param({"zoom":10**499},id="overflow"),
])
def test_invalid_render_params_are_localized(params):
    with pytest.raises(ValueError,match=r"[\u4e00-\u9fff]"):
        images.render(Image.new("RGB",(22,17)),(50,30),params)
