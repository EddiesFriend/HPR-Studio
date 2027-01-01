"""HPR instrument artwork, limited to known UVs in PC HUD resources.

All coordinates are in the stored raster's own pixel lattice. Disjoint regions
are calculated from geometry, never inferred from the colour of an edited
pixel. This keeps future partial restores independent of a user's theme.
"""
from __future__ import annotations

import base64
from functools import lru_cache
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw

from .dashboard_bundle import Bundle
from .vault import DASHBOARD_PATHS as RELS

KEY = "h1"
DIAL = 0x9EA62FD5
SIZE = (612, 464)
DIGITS = ((121,369),(99,275),(127,182),(184,114),(273,72),
          (370,72),(458,114),(517,182),(543,275),(521,367))
LAYERS = {
    "face": ("自定义背景", "Background"),
    "outer": ("外圈", "Outer rim"),
    "inner": ("内圈", "Inner rim"),
    "ticks": ("转速刻度", "Tick marks"),
    "numbers": ("转速数字", "RPM digits"),
    "panels": ("速度与挡位框", "Readout frames"),
}
PARTS = {
    **{k:(DIAL, *SIZE, *label) for k,label in LAYERS.items()},
    "needle": (0x292259A9,18,252,"转速指针","Needle"),
    "bottle": (0xFBA0B311,96,96,"氮气图标","Nitrous icon"),
    "wrench": (0x3F3EBCE7,64,64,"维修图标","Repair icon"),
    "healthBase": (0x10292836,153,398,"车损弧底","Damage track"),
    "boost": (0xD4AA1061,128,256,"氮气弧线","Nitrous arc"),
    "redline": (0xC629AA8F,256,256,"红线区域","Redline"),
    "health": (0xEDA161FE,64,128,"车损弧线","Damage arc"),
}
COMPONENTS = tuple(PARTS)
ALPHA = {"redline","boost","health"}
RIDS = frozenset(p[0] for p in PARTS.values())
MAIN = frozenset(PARTS[k][0] for k in ("face","needle","bottle","boost","redline"))
RIGHT = RIDS - MAIN


def _rects(rows):
    mask = Image.new("L", SIZE)
    pen = ImageDraw.Draw(mask)
    for box,radius,stroke in rows:
        pen.rounded_rectangle(box,radius,outline=255,width=stroke)
    return np.asarray(mask) != 0


@lru_cache(maxsize=1)
def _masks():
    y,x = np.ogrid[:SIZE[1], :SIZE[0]]
    dist = np.hypot(x-322, y-289)
    angle = np.degrees(np.arctan2(x-322, 289-y))
    sweep = np.abs(angle) < 112.75
    inner_dist = np.hypot(x-322,y-287)
    # The rectangular readouts share a transparent face with the printed
    # rings. Reserve only the narrow bezels, not the view through the glass.
    panels = _rects([((277,143,369,219),13,7),((184,223,460,357),13,7)])
    numbers = _rects([((cx-18,cy-16,cx+17,cy+15),4,20) for cx,cy in DIGITS])
    inner = (abs(inner_dist-165)<4.1) | ((abs(dist-175.7)<2.7)&sweep)
    outer = ((abs(dist-280.4)<3.9) | (abs(dist-268.1)<2.5)) & sweep
    ticks = np.zeros_like(outer)
    for a in (-111.8,-86.7,-61.9,-37.2,-12.8,12.2,37,61.8,86.7,111.8):
        ticks |= ((abs(angle-a)<1.04)&(dist>244)&(dist<282))
        if abs(a)<100:
            ticks |= ((abs(angle-a)<1.25)&(dist>175)&(dist<194))
    # Retain the left track as part of the rim. Do not paste a photograph
    # into the outer rectangular padding, the sweep gap or adjacent artwork.
    track = (dist>292)&(dist<324)&(angle>=-114.5)&(angle<-36)
    active = ((dist<286) & sweep) | (inner_dist<172)
    group = np.zeros_like(x+y, dtype=np.uint8)
    group[active] = 1
    group[outer|track] = 2
    group[inner] = 3
    group[ticks] = 4
    group[numbers] = 5
    group[panels] = 6
    return {k: Image.fromarray((group==i).astype('uint8')*255)
            for i,k in enumerate(LAYERS,1)}


@lru_cache(maxsize=6)
def _mask_uri(key):
    mask = _masks()[key]
    out = BytesIO()
    Image.merge('LA',(mask,mask)).save(out,format='PNG',compress_level=2)
    return "data:image/png;base64,"+base64.b64encode(out.getvalue()).decode("ascii")


def _open(source):
    bundle = source if isinstance(source,Bundle) else Bundle(source)
    if bundle.rasters.keys() & RIDS not in (RIDS, MAIN, RIGHT):
        raise ValueError("仪表盘组件组合不完整")
    return bundle


def metadata(source=None):
    present = RIDS if source is None else _open(source).rasters.keys()
    return {k:dict(width=w,height=h,zh=zh,en=en,group="face" if rid==DIAL else "part",
                   mask=_mask_uri(k) if k in LAYERS else "",alphaOnly=k in ALPHA)
            for k,(rid,w,h,zh,en) in PARTS.items() if rid in present}


def inspect(source):
    b = _open(source)
    names = [k for k,p in PARTS.items() if p[0] in b.rasters]
    return dict(width=648,height=512,format="HUD",components=names,editable=True)


def render_components(source):
    b = _open(source)
    out = {}
    if DIAL in b.rasters:
        dial = b.image(DIAL).crop((0,0,*SIZE))
        for k,mask in _masks().items():
            layer = Image.new("RGBA",SIZE)
            layer.paste(dial,(0,0),mask)
            out[k] = layer
    for k,(rid,w,h,*_) in PARTS.items():
        if rid != DIAL and rid in b.rasters:
            out[k] = b.image(rid).crop((0,0,w,h))
    return out


def preview(source,component=""):
    b = _open(source)
    if component:
        if component not in PARTS or PARTS[component][0] not in b.rasters:
            raise ValueError("当前仪表盘不含此组件")
        return render_components(b)[component]
    # One representative pose, including the three material masks. Keep
    # the same 1280x720 layout anchors as the interactive preview. No
    # simulated speed text here: exported PNGs represent local artwork.
    canvas = Image.new("RGBA",(648,512))
    blue, red = (178,253,255), (237,49,28)
    for key,box,tint in (("redline",(324,-7,384,394),red),
                         ("face",(0,0,612,464),None),
                         ("healthBase",(493,13,150,408),None),
                         ("boost",(-7,28,194,384),blue),
                         ("health",(494,38,174,371),red),
                         ("bottle",(57,415,97,97),blue),
                         ("wrench",(474,421,107,107),red)):
        rid,w,h,*_ = PARTS[key]
        if rid not in b.rasters:
            continue
        x,y,rw,rh=box
        part = b.image(rid).crop((0,0,w,h))
        if key in ALPHA:
            mask=part.getchannel("A")
            part=Image.new("RGBA",part.size,tint)
            if key=="redline":
                # A representative 7,300 rpm threshold, not a new redline.
                yy,xx=np.ogrid[y:y+rh,x:x+rw]
                angle=np.degrees(np.arctan2(xx-322,290-yy))
                alpha=np.asarray(mask.resize((rw,rh),Image.Resampling.LANCZOS)).copy()
                alpha[(angle<70)|(angle>112.3)] = 0
                part=part.resize((rw,rh))
                mask=Image.fromarray((alpha*.65).astype("uint8"))
            part.putalpha(mask)
        elif tint:
            part = _tint(part,tint)
        canvas.alpha_composite(part.resize((rw,rh),Image.Resampling.LANCZOS),(x,y))
    if PARTS["needle"][0] in b.rasters:
        needle = b.image(PARTS["needle"][0]).crop((0,0,18,252))
        arm = Image.new("RGBA",canvas.size)
        arm.alpha_composite(_tint(needle,red).resize((14,267),Image.Resampling.LANCZOS), (317,17))
        canvas.alpha_composite(arm.rotate(-53,center=(324,284),resample=Image.Resampling.BICUBIC))
    return canvas


def _tint(im, rgb):
    a = np.asarray(im).copy()
    a[:,:,:3] = a[:,:,:3].astype(np.uint16)*np.array(rgb,dtype=np.uint16)//255
    return Image.fromarray(a)


def _encode_mask(image, binary):
    # These three textures supply coverage to tinted UI materials. Explicit
    # transparent BC1 indices preserve cut-outs (opaque RGB DXT1 would not).
    a = np.asarray(image.getchannel("A"))
    if binary:
        blocks = (a<128).reshape(64,4,64,4).transpose(0,2,1,3).reshape(-1,16)
        out = np.zeros((len(blocks),2),dtype="<u4")
        out[:,1] = (blocks.astype(np.uint32)*3 << (2*np.arange(16,dtype=np.uint32))).sum(1)
        return out.tobytes()
    m = Image.new("RGBA",image.size)
    m.putalpha(image.getchannel("A"))
    f = BytesIO()
    m.save(f, format="DDS",pixel_format="DXT5")
    return f.getvalue()[128:]


def _allowed(rid, keys, size):
    usable = Image.new("L",size)
    for key in keys:
        if PARTS[key][0]!=rid:
            continue
        if key in LAYERS:
            usable.paste(255,(0,0,*SIZE),_masks()[key])
        else:
            usable.paste(255,(0,0,*PARTS[key][1:3]))
    return usable


def validate(source, original=None, *, components=None):
    b = _open(source)
    if original is not None:
        prev = _open(original)
        keys = COMPONENTS if components is None else tuple(components)
        if not set(keys)<=PARTS.keys():
            raise ValueError("未知的仪表盘组件")
        changed = b.validate_against(prev,{PARTS[k][0] for k in keys})
        for rid in changed:
            r = b.rasters[rid]
            if r.code != 87:
                continue
            region = _allowed(rid,keys,(r.w,r.h))
            diff = np.frombuffer(b.pixels(rid),'<u4') != np.frombuffer(prev.pixels(rid),'<u4')
            if np.any(diff & (np.asarray(region).ravel()==0)):
                raise ValueError("仪表盘修改超出组件可用区域")
    return inspect(b)


def replace(source, images, restore=None):
    """Patch only requested component masks. Restore reads the donor's own pixels."""
    b = _open(source)
    restore = restore or {}
    keys = set(images)|set(restore)
    if not keys or keys-PARTS.keys() or set(images)&set(restore):
        raise ValueError("请选择有效且不重复的仪表盘组件")
    if any(PARTS[k][0] not in b.rasters for k in keys):
        raise ValueError("当前仪表盘不含此组件")
    donors = {}
    edited,packed = {},{}
    for key in keys:
        rid,w,h,*_ = PARTS[key]
        if key in restore:
            path = restore[key]
            if path not in donors:
                donors[path] = _open(path)
            donor = donors[path]
            if rid not in donor.rasters:
                raise ValueError("待恢复的仪表盘组件不兼容")
            if rid!=DIAL:
                # Bring only the visible rectangle back for padded BGRA assets.
                if b.rasters[rid].code!=87:
                    packed[rid] = donor.pixels(rid)
                    continue
            im = donor.image(rid).crop((0,0,w,h))
        else:
            im = images[key]
            if not isinstance(im,Image.Image) or im.size!=(w,h) or im.mode!="RGBA":
                raise ValueError("仪表盘图片尺寸或格式不匹配")
        if key in ALPHA:
            packed[rid] = _encode_mask(im,key=="redline")
            continue
        if rid not in edited:
            edited[rid] = b.image(rid)
        edited[rid].paste(im,(0,0),_masks().get(key))
    packed.update({rid: im.tobytes("raw","BGRA") for rid,im in edited.items()})
    output = b.replace(packed)
    for donor in donors.values():
        ids = {rid for rid,data in packed.items() if rid in donor.rasters and data==donor.pixels(rid)}
        if ids:
            output = Bundle(output).restore_from(donor,ids)
    validate(output,b,components=keys)
    return output

