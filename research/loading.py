"""Run against read-only installation. Generate indexing evidence and independent copy-only controls."""
from __future__ import annotations

import io
import json
import math
import os
from pathlib import Path
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from hpr import images, loading
from hpr.snapshot import digest

ROOT = Path(__file__).resolve().parents[1]
L = Path(os.environ.get("HPR_GAME") or ROOT / "backup/2027-01-01/game") / "UI/LOADING"
DEST = ROOT / "evidence/loading"
OUT = ROOT / "tmp/loading"
REF = ROOT / "evidence/reference/roadsters.jpg"


def marker(colour, code):
    img = Image.new("RGB", (2560, 1440), colour)
    draw = ImageDraw.Draw(img)
    for x in range(0, 2560, 160):
        draw.line((x, 0, x, 1440), "#273444", 2)
    for y in range(0, 1440, 80):
        draw.line((0, y, 2560, y), "#273444", 2)
        draw.text((2300, y+5), f"{y} / 1440", "white", font=font(32))
    draw.ellipse((1450,320,2110,980), "#162028", "white", 12)
    draw.text((1780,600), code, "white", anchor="mm", font=font(170))
    draw.text((1780,737), "HPR   /   STUDIO", "#ff8b3a", anchor="mm", font=font(55))
    draw.rectangle((160,760,1350,1050), "#161b20")
    draw.text((220,775), "1259204", "#ff872d", font=font(170))
    draw.text((220,959), "ROADSTERS REBORN   /   IMAGE TEST", "white", font=font(49))
    return img


def font(size):
    return ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", size)


def audit(path):
    t = time.perf_counter()
    source = path.read_bytes()
    info = loading.validate(source)
    if info["id"] != path.stem:
        raise RuntimeError(path)
    im = loading.preview(source, width=640)
    raw = loading.preview(source, raw=True).convert("RGB")
    rebuilt = loading.replace(source, raw)
    decoded = loading.preview(rebuilt, raw=True).convert("RGB")
    # Observe error on a fixed full-colour grid for the second (lossy) encoding.
    error = np.asarray(decoded)[::5, ::5, :].astype(np.float32) - np.asarray(raw)[::5, ::5, :]
    info.update(file=path.name, sha256=digest(path), size=path.stat().st_size,
                roundtrip_rms=round(float(np.mean(error**2)**.5), 3),
                elapsed_ms=round(1000*(time.perf_counter()-t)))
    im.save(DEST/"previews"/(path.stem+".jpg"), quality=90)
    return info, images.descriptor(im)


def controls():
    target = (L/"1259204.BNDL").read_bytes()
    results = []
    for i, (size, fmt) in enumerate([((7680,4320),"JPEG"), ((4096,4096),"PNG"),
                                     ((1080,1920),"WEBP"), ((640,260),"JPEG")]):
        path = OUT / ("控制样本 "+str(i)+"."+fmt.lower())
        ref = marker(["#0a738a","#c44025","#5839b4","#238464"][i], f"A{i}")
        if i == 0:
            sample = ref.resize(size, images.FILTER)
        elif i == 1:
            sample = Image.fromarray(np.random.default_rng(42).integers(0,256,(4096,4096,3),dtype="uint8"))
        else:
            sample = ref.resize(size, images.FILTER)
        sample.save(path, quality=95)
        del sample
        canvas = images.render(images.read_image(path), (2560,1440))
        built = loading.replace(target,canvas)
        results.append(dict(dimensions=size,input=fmt,bytes=path.stat().st_size,out=len(built),
                            encoded=loading.validate(built,target)["capacity"]))
        if i == 0:
            (OUT/"1259204-A.BNDL").write_bytes(built)
            loading.preview(built).save(DEST/"marker-a.jpg", quality=95)
    for name, colour in [("B","#ce4735"),("C","#5735b2"),("D","#238361")]:
        (OUT/("1259204-"+name+".BNDL")).write_bytes(loading.replace(target,marker(colour,name)))
    rejects = {}
    for name, offset, b in [("wrong_compression", 0xAC,b"M"), ("mipmap",0xbd,b"\x02"),
                             ("capacity",0x44,b"\x01"),("skew",0x1c,b"\x08"),
                             ("other_resource_id",0x30,b"\x00"),("width",0xb5,b"\x04"),
                             ("corrupt_header",0,b"0"),("truncated",-1,None)]:
        data=target[:offset] if b is None else target[:offset]+b+target[offset+1:]
        try:
            loading.validate(data,target)
        except ValueError as ex:
            rejects[name] = str(ex)
        else:
            raise AssertionError(name)
    return results, rejects


def run():
    (DEST/"previews").mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    files=sorted(L.glob("*.BNDL"))
    t=time.perf_counter()
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(audit,files))
    elapsed = time.perf_counter()-t
    records = [r for r, _ in results]
    sheet = Image.new("RGB",(6*320,math.ceil(len(files)/6)*202),"#131619")
    d = ImageDraw.Draw(sheet)
    regular=font(15)
    for i,f in enumerate(files):
        x,y= (i%6)*320,(i//6)*202
        with Image.open(DEST/"previews"/(f.stem+".jpg")) as picture:
            sheet.paste(picture.resize((314,176),images.FILTER),(x+3,y))
        d.text((x+8,y+179),f.stem,"#efefef",font=regular)
    sheet.save(DEST/"index.jpg",quality=93)
    matches=images.correlate(Image.open(REF), {r["id"]:v for r,v in results})
    data=dict(count=len(records),cpu_workers=3,seconds=round(elapsed,2),matches=matches,
              rms_median=statistics.median(r["roundtrip_rms"] for r in records))
    print(data, flush=True)
    data['controls'],data['rejects']=controls()
    data['items']=records
    (DEST/"audit.json").write_text(json.dumps(data, ensure_ascii=False, indent=2),encoding="utf-8")
    print('Controls:',data['controls'],data['rejects'])


if __name__ == "__main__":
    run()

