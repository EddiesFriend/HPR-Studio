"""Image processing controls, only using generated test inputs and a temporary cache."""
from hashlib import sha256
from struct import unpack

import numpy as np
from PIL import Image
import pytest

from hpr import bcn, cache, images, media


def decode(payload, size, code=1):
    return Image.frombytes("RGBA", size, payload, "bcn", (code,))


def gradient(w=257,h=255):
    y, x = np.indices((h,w))
    return Image.fromarray(np.dstack((x,255-x,y,x*y)).astype("uint8"))


def mse(a,b):
    delta = np.asarray(a, dtype=np.float32) - np.asarray(b)
    return float((delta**2).mean())


@pytest.mark.parametrize("size", [(1,1), (2,2), (7,4), (128,128), (519,603)])
def test_block_lengths_repeatable_and_opaque(size):
    image = gradient(*size)
    original = image.tobytes()
    blocks = ((size[0]+3)//4)*((size[1]+3)//4)
    for code,encode,expected in [(1,bcn.encode_bc1,8*blocks),(3,bcn.encode_bc3,16*blocks)]:
        payload = encode(image)
        assert len(payload)==expected
        assert encode(image)==payload
        result=decode(payload,size,code)
        if code==1:
            assert result.getchannel("A").getextrema()==(255,255)
    assert image.tobytes()==original


@pytest.mark.parametrize("rgb,endpoint", [("#ff0000",0xf800),("#00ff00",0x07e0),
                                         ("#0000ff",0x001f),("#ffffff",0xffff),("#000000",0)])
def test_exact_565_endpoints_do_not_select_transparent(rgb,endpoint):
    image=Image.new("RGB",(4,4),rgb)
    blob=bcn.encode_bc1(image)
    assert unpack("<HHI",blob)==(endpoint,endpoint,0)
    assert decode(blob,image.size).convert("RGB").tobytes()==image.tobytes()


def test_coverage_does_not_fit_hidden_colours_into_edges():
    image=Image.new("RGBA",(4,4),(248,10,180,0))
    image.putpixel((1,1),(50,233,209,128))
    for colour in (bcn.encode_bc1(image,coverage=image.getchannel("A")),bcn.encode_bc3(image)):
        sample=decode(colour,image.size,1 if len(colour)==8 else 3)
        assert sample.getpixel((1,1))[:3]==pytest.approx((50,233,209),abs=2)
        if len(colour)==16:
            assert sample.getpixel((1,1))[3]==128
            assert sample.getpixel((0,0))[3]==0
    with pytest.raises(ValueError):
        bcn.encode_bc1(image,coverage=Image.new('L',(3,6)))
    with pytest.raises(ValueError):
        bcn.encode_control(image)


def test_gradient_improvement_and_mask_reserved_channels():
    image=gradient(256,256)
    rgb=image.convert('RGB')
    old=decode(rgb.tobytes('bcn',1),image.size)
    new=decode(bcn.encode_bc1(rgb),image.size)
    assert mse(rgb,new.convert('RGB'))<.75*mse(rgb,old.convert('RGB'))
    alpha=image.getchannel("A")
    control=decode(bcn.encode_control(alpha),image.size)
    assert control.getextrema()==((0,0),(0,255),(255,255),(255,255))
    old_mask=Image.merge("RGB",(Image.new('L',image.size),alpha,Image.new('L',image.size,255)))
    old_green=decode(old_mask.tobytes('bcn',1),image.size).getchannel('G')
    assert mse(alpha,control.getchannel("G"))<=mse(alpha,old_green)
    bc3_alpha=decode(bcn.encode_bc3(image),image.size,3).getchannel('A')
    old_alpha=decode(image.tobytes('bcn',3),image.size,3).getchannel('A')
    assert mse(alpha,bc3_alpha)<mse(alpha,old_alpha)


def test_fractional_crop_and_texture_stretch_in_one_pass():
    image=gradient(256,144).convert('RGB')
    source=image.tobytes()
    rendered=images.render(image,(128,128),viewport=(128,72))
    assert rendered.tobytes()==image.resize((128,128),Image.Resampling.LANCZOS).tobytes()
    crop=images.render(image,(128,128),{"zoom":2,"x":.125},viewport=(128,72))
    assert crop.tobytes()==image.resize((128,128),Image.Resampling.LANCZOS,box=(48,36,176,108)).tobytes()
    assert image.tobytes()==source


@pytest.mark.parametrize("angle", [-90,90,180,270,360])
def test_right_angles_match_exact_rotations(angle):
    image=gradient(64,64)
    rotated=images.render(image,image.size,{"angle":angle},transparent=True)
    assert rotated.tobytes()==image.rotate(-angle).tobytes()


def test_float_premultiplication_avoids_low_alpha_fringes():
    colour=(44,127,238)
    image=Image.new("RGBA",(128,96),(*colour,1))
    image.paste((*colour,3),(64,0,128,96))
    image.paste((255,0,0,0),(0,0,4,96))
    scaled=images.resize_rgba(image,(32,24))
    visible=np.asarray(scaled)
    assert np.all(visible[visible[:,:,3]>0,:3]==colour)


def test_studio_bgra8_dds_readback_matches_general_decoder(tmp_path):
    image=gradient(87,33)
    header=images.bgra_dds_header(*image.size)
    data=header+image.tobytes("raw","BGRA")
    path=tmp_path/"texture.dds"
    path.write_bytes(data)
    with Image.open(path) as general:
        assert images.read_image(path).tobytes()==general.tobytes()==image.tobytes()
    # Noncanonical headers use Pillow's checked parser.
    path.write_bytes(header[:32]+b'X'+data[33:])
    assert images.read_image(path).tobytes()==image.tobytes()
    for malformed in (data[:-4],data+b"extra"):
        path.write_bytes(malformed)
        with pytest.raises(ValueError,match="无法读取图片"):
            images.read_image(path)


@pytest.mark.parametrize("width", [2048,2560,3840])
def test_viewer_keeps_decoded_colour_without_recompressing_to_jpeg(tmp_path,monkeypatch,width):
    sample=tmp_path/"texture.bndl"
    sample.write_bytes(b"isolated preview input")
    source_hash=sha256(sample.read_bytes()).hexdigest()
    decoded=gradient(124,68).convert("RGB")
    monkeypatch.setattr(media.loading,'preview',lambda *_args,**_kw:decoded.copy())
    m=media.Media(tmp_path,tmp_path/"cache")
    small=m.poster("loading",sample,source_hash,480)
    full=m.poster("loading",sample,source_hash,width)
    assert small.suffix==".jpg" and full.suffix==".png"
    assert cache._name("thumbnails",full.name)
    assert cache._name("thumbnails",f"loading-{source_hash}-2048-2.jpg")
    assert not cache._name("thumbnails",f"loading-{source_hash}-3839-2.png")
    assert not cache._name("thumbnails",f"video-{source_hash}-3840-2.png")
    with Image.open(full) as im:
        assert im.tobytes()==decoded.tobytes()


def test_dashboard_thumbnail_rebuilt_without_overwriting_older_cache(tmp_path,monkeypatch):
    from hpr import dashboard
    source=tmp_path/"hud"
    source.write_bytes(b"same resource, changed rendering")
    digest=sha256(source.read_bytes()).hexdigest()
    m=media.Media(tmp_path,tmp_path/"cache")
    prior=m.cache/f"dashboard-{digest}-480-2.png"
    Image.new("RGB",(80,80),"red").save(prior)
    monkeypatch.setattr(dashboard,"preview",lambda _:Image.new("RGB",(80,80),"blue"))
    current=m.poster("dashboard",source,digest,480)
    assert current!=prior and prior.exists() and cache._name("thumbnails",current.name)
    with Image.open(current) as im:
        assert im.getpixel((20,20))==(0,0,255)
