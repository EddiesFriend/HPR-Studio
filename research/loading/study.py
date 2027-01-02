"""Independent HPR PC loading-screen format and controlled comparison checks.

Read only the pre-existing baseline, local transaction objects and evidence.
All malformed candidates are bytes objects, never files. No game discovery or launch.
"""
from __future__ import annotations

from datetime import datetime
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import struct
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont, PngImagePlugin

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
from hpr import images, loading  # noqa: E402
from hpr.edits import Edits  # noqa: E402
from hpr.media import Media  # noqa: E402
from hpr.snapshot import digest  # noqa: E402
from hpr.tasks import Task  # noqa: E402
from research.loading import marker  # noqa: E402  (drawing function only)


OUT=ROOT/"evidence/loading_limits"
WORK=ROOT/"tmp/qa_loading"
FRAMES=ROOT/"evidence/game/frames"
TRIALS=ROOT/"evidence/trials"
SNAPSHOT=ROOT/"backup/2027-01-01/game/UI/LOADING"
REL="UI/LOADING/1259204.BNDL"
ANCHORS={
    "pre":"16971e0af2a676428cb978448b16be33c7a0cfb9d6d0ffc6eac1a0906fb8c1a0",
    "A0":"c6210f985853ff5a5f72b8bfd3d63082a48e5ad46b777f56f946f4a443d4dfef",
    "B":"3ab29b26edb5b0f2501d1e7b705640375770aa8420a17790a96f41bdbf7e7cdf",
}
FRONT=256
CAPACITY=2048*2048//2
TAIL=128
END=FRONT+CAPACITY
TOTAL=END+TAIL
LENGTH_MASK=0x0FFFFFFF


def check(ok, message):
    if not ok:
        raise ValueError(message)


def get_json(relative):
    return json.loads((ROOT/relative).read_text(encoding="utf-8"))


def publish(name,obj):
    OUT.mkdir(exist_ok=True,parents=True)
    check(OUT.resolve()==OUT,"Evidence must remain local")
    with tempfile.NamedTemporaryFile("w",dir=OUT,encoding="utf-8",newline="\n",delete=False) as f:
        json.dump(obj,f,ensure_ascii=False,allow_nan=False,indent=2)
        f.write("\n")
    Path(f.name).replace(OUT/name)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def frozen(name):
    path=TRIALS/"before"/ANCHORS[name]
    check(path.resolve()==path and path.stat().st_size==TOTAL,"Missing research copy")
    data=path.read_bytes()
    check(sha(data)==ANCHORS[name],"Changed research copy")
    return data


def u32(data,offset):
    return struct.unpack_from("<I",data,offset)[0]


def block_counts(payload):
    """In BC1 only code 3 in the c0 <= c1 palette selects transparent black."""
    blocks=np.frombuffer(payload,dtype="<u2").reshape(-1,4)
    short=blocks[:,0]<=blocks[:,1]
    selectors=blocks[short,2:4]
    alpha=(selectors & (selectors>>1) & 0x5555) != 0
    return dict(blocks=int(len(blocks)),threeColor=int(short.sum()),
                transparentBlocks=int(np.any(alpha,axis=1).sum()))


def layout(data):
    """Independent inspection of this exact 111-file layout, before the product parser."""
    check(len(data)==TOTAL,"BNDL length")
    head=struct.unpack_from("<4s11I",data)
    check(head==(b"bnd2",3,1,END,1,48,128,256,END,END,8,0),"Header shape")
    record=struct.unpack_from("<20I",data,48)
    expected=(0,0,0,0x30000060,0x40200000,0,0,0x40000060,0x70200000,0x70000000,
              0x70000000,0,0,0,0,0,1,0,0)
    check(record[1:]==expected,"Entry shape or length mismatch")
    check(u32(data,0x8c)==7 and u32(data,0xac)==71 and
          struct.unpack_from("<4H",data,0xb4)==(2048,2048,1,1) and data[0xbd]==1,"Texture shape")
    check(data[224:256]==bytes(32),"Metadata padding")
    xml=data[END:].rstrip(b"\0")
    entry=re.fullmatch(rb'<ResourceStringTable>\s*<Resource id="([0-9a-fA-F]{16})" type="RwRaster" name="(\d{7})"/>\s*</ResourceStringTable>\s*',xml)
    check(entry and int(entry[1],16)==record[0],"Embedded resource ID")
    normalized=bytearray(data[:FRONT]+data[END:])
    normalized[48:52]=bytes(4)
    for group in (1,2):
        a,b=entry.span(group)
        normalized[FRONT+a:FRONT+b]=b"0"*(b-a)
    body=data[FRONT:END]
    return dict(id=entry[2].decode(),internalId=f"{record[0]:08X}",containerSha256=sha(data),
                payloadSha256=sha(body),maskedHeaderTailSha256=sha(normalized),xmlBytes=len(xml),
                **block_counts(body))


def inventory():
    prior=get_json("evidence/loading/audit.json")
    stock=get_json("evidence/stock/comparison.json")
    catalog=get_json("RESOURCE_MAP/stock.json")
    # The sealed loading study predates the dashboard, plate and palette paths. Authenticate
    # today's entire reference and reproduce the exact reference from that study.
    from hpr.stock import _REFERENCE_SHA256
    from hpr.vault import DASHBOARD_KEYS, PLATE_KEYS, PALETTE_PATH
    check(digest(ROOT/"RESOURCE_MAP/stock.json")==_REFERENCE_SHA256,"Current stock fingerprint")
    prior_catalog={**catalog,"resources":dict(catalog["resources"])}
    for rel in set(DASHBOARD_KEYS) | set(PLATE_KEYS) | {PALETTE_PATH}:
        prior_catalog["resources"].pop(rel)
    old_table=(json.dumps(prior_catalog,ensure_ascii=False,indent=2)+"\n").encode("utf-8")
    check(sha(old_table)==stock["definition_sha256"],"Stock fingerprint")
    check(catalog["build"]==stock["build"]=="10351285","Wrong build")
    check(SNAPSHOT.resolve()==SNAPSHOT,"Refuse redirected sources")
    prior_by_id={r["id"]:r for r in prior["items"]}
    rows=[]
    for path in sorted(SNAPSHOT.glob("*.BNDL")):
        check(path.resolve()==path,"Refuse redirected file")
        raw=path.read_bytes()
        row=layout(raw)
        check(row["id"]==path.stem and row["containerSha256"]==prior_by_id[path.stem]["sha256"],
              "Earlier audit does not match protected source")
        ref=catalog["resources"]["UI/LOADING/"+path.name]
        check(ref["size"]==TOTAL and hashlib.sha1(raw,usedforsecurity=False).hexdigest()==ref["sha1"],
              "File differs from build-specific Steam manifest")
        rows.append(row)
    check(len(rows)==len(prior_by_id)==111 and len({r["id"] for r in rows})==111,"File count")
    templates={r["maskedHeaderTailSha256"] for r in rows}
    check(len(templates)==1,"Unexpected metadata differences")
    verified=dict(count=len(rows),build=stock["build"],matchingStockRecords=len(rows),
                  matchedPriorAudit=len(rows),maskedHeaderTailSha256=next(iter(templates)),
                  uniquePayloads=len({r["payloadSha256"] for r in rows}),
                  uniqueInternalIds=len({r["internalId"] for r in rows}),
                  blocks=sum(r["blocks"] for r in rows),
                  threeColor=sum(r["threeColor"] for r in rows),
                  transparentBlocks=sum(r["transparentBlocks"] for r in rows),
                  mtimeGroupsFromStockAudit=stock["supported"]["loading_mtime_utc_plus_8"])
    return dict(summary=verified,files=rows)


def crossing(im,center,span,threshold):
    white=(np.asarray(im.convert("RGB"))>threshold).all(axis=2)
    cx,cy=center
    sizes=[]
    for line,c,r in ((white[cy-2:cy+3,:].mean(0),cx,span[0]),
                     (white[:,cx-2:cx+3].mean(1),cy,span[1])):
        coords=np.flatnonzero(line>.5)
        valid=coords[np.abs(coords-c)<=r]
        check(len(valid)>1,"Missing white edges")
        sizes.append(int(valid[-1]-valid[0]+1))
    return sizes


def ring(im):
    w,h=im.size
    return crossing(im,(round(w*1780/2560),round(h*650/1440)),(w*386/2560,h*386/1440),180)


def roi(im):
    rgb=np.asarray(im.convert("RGB"),dtype=np.float32)
    regions=[(935,192,1450,665),(100,515,895,700)]
    return np.vstack([rgb[y:b,x:r].reshape(-1,3) for x,y,r,b in regions])


def compare(actual,nominal):
    a,b=roi(actual),roi(nominal)
    difference=np.abs(a-b)
    return dict(meanAbsRgb=round(float(difference.mean()),4),
                p95AbsRgb=round(float(np.quantile(difference,.95)),3),
                grayCorrelation=round(float(np.corrcoef(a.mean(axis=1),b.mean(axis=1))[0,1]),5))


def field():
    logs=[]
    for p in (TRIALS/"transactions").glob("*.json"):
        txn=json.loads(p.read_text(encoding="utf8"))
        for change in txn["items"]:
            if change["rel"]==REL:
                check(txn["state"]=="committed" and txn["hot"],"Wrong trial")
                logs.append((txn,change))
    logs.sort(key=lambda item:item[0]["order"])
    check(len(logs)==3,"Unexpected 1259204 transaction count")
    frame_log=[json.loads(s) for s in (FRAMES/"base1.jsonl").read_text(encoding="utf-8").splitlines() if s.strip()]
    check(sum("start" in s for s in frame_log)==1,"Multiple capture sessions")
    shots={s["label"]:s for s in frame_log if "label" in s}
    sources={name:frozen(name) for name in ANCHORS}
    candidates={k:loading.preview(v,width=1707) for k,v in sources.items()}
    rows=[]
    previous="pre"
    for index,(name,frame) in enumerate((("A0","loadA4"),("B","loadB1"),("pre","restartF3"))):
        txn,change=logs[index]
        check(change["before"]==ANCHORS[previous] and change["after"]==ANCHORS[name],"Transaction chain")
        check(change["size_before"]==change["size_after"]==TOTAL,"Container length changed")
        if name=="pre":
            check(change["mtime_after"]==logs[0][1]["mtime_before"],"Modification time not restored")
        item=shots[frame]
        when=datetime.fromisoformat(item["when"])
        gap=(when-datetime.fromisoformat(txn["finished_at"])).total_seconds()
        check(gap>1,"Photo cannot be linked to this transaction")
        if index+1<len(logs):
            check(when<datetime.fromisoformat(logs[index+1][0]["started_at"]),"Photo after next change")
        shot=FRAMES/f"base1-{frame}.jpg"
        with Image.open(shot) as im:
            check(im.size==(1707,960),"Unexpected screenshot")
            scores={k:compare(im,v) for k,v in candidates.items()}
            check(min(scores,key=lambda n:scores[n]["meanAbsRgb"])==name,"Photo and hashes disagree")
            geometry=None
            if name!="pre":
                geometry=dict(surface=ring(loading.preview(sources[name],raw=True)),
                              projected=ring(candidates[name]),observed=ring(im))
        original,edited=sources[previous],sources[name]
        check(original[:FRONT]==edited[:FRONT] and original[END:]==edited[END:],"Bytes beyond BC1 changed")
        block1=np.frombuffer(original[FRONT:END],dtype="<u8")
        block2=np.frombuffer(edited[FRONT:END],dtype="<u8")
        rows.append(dict(target=name,transaction=txn["id"],label=txn["label"],photo=shot.name,
                         photoSha256=digest(shot),secondsAfterRecordedCommit=round(gap,3),
                         before=ANCHORS[previous],after=ANCHORS[name],sameHeaderAndTail=True,
                         changedBlocks=int((block1!=block2).sum()),comparison=scores,ring=geometry))
        previous=name
    followup=get_json("evidence/game/base1-after.json")["changes"]["game"]
    check(REL.lower() not in {name.replace("\\","/").lower() for name in followup},"Asset left changed")
    return dict(rows=rows,restoredTimestamp=True,noFurtherChangeInExitAudit=True)


def encode(image,fmt="PNG",**kwargs):
    buf=BytesIO()
    image.save(buf,format=fmt,**kwargs)
    return buf.getvalue()


def fixed_png(image,length=32768):
    # Use a legal, ignored tEXt chunk to keep file length constant across pixel counts.
    def padded(n):
        extra=PngImagePlugin.PngInfo()
        extra.add_text("padding","x"*n,zip=False)
        return encode(image,pnginfo=extra,compress_level=9)
    n=length-len(padded(0))
    check(n>=0,"Choose a larger common file length")
    data=padded(n)
    check(len(data)==length,"PNG input length mismatch")
    return data


class Editor:
    """Use the current editor on a private, disposable copy, not a writable installation."""
    def __init__(self,folder):
        self.folder=Path(folder).resolve()
        check(self.folder.is_relative_to(WORK) and self.folder!=WORK,"Use a private study directory")
        self.media=Media(self.folder,self.folder/"local")
        self.edits=Edits(self.media.data,self.media)
        self.template=self.folder/"1259204.BNDL"
        self.template.write_bytes(frozen("pre"))
        self.target=dict(key="l1259204",variant="file",rel=REL,error="",sha256=ANCHORS["pre"],
                         baseline=ANCHORS["pre"],info=loading.inspect(self.template))

    def compile(self,label,source,suffix=".png",fit="contain"):
        check(re.fullmatch("[a-z0-9_-]+",label) and suffix in (".png",".dds"),"Use a fixture name")
        path=self.folder/(label+suffix)
        with path.open("xb") as handle:
            handle.write(source)
        task=Task("离线验证","limits")
        ref=self.media.accept(str(path),"picture",task)
        src=self.media.source(ref["id"])
        rgba=images.read_image(path)
        decoded=sha(rgba.tobytes())
        opts=dict(fit=fit,matte="#06080c")
        entry=self.edits.prepare(src,self.template,self.target,opts,task,task.portion(.3,1.))
        result=self.edits.open(entry,deep=True).read_bytes()
        info=loading.validate(result,self.template)
        check(info["id"]=="1259204" and info["capacity"]==CAPACITY and len(result)==TOTAL,"Output shape")
        check(digest(self.template)==ANCHORS["pre"] and digest(path)==sha(source),"Fixture source changed")
        return dict(name=label,fit=fit,inputBytes=len(source),dimensions=list(rgba.size),
                    pixelCount=rgba.width*rgba.height,inputSha256=sha(source),rgbaSha256=decoded,
                    outputSha256=sha(result),payloadBytes=info["capacity"],containerBytes=len(result),
                    validated=True),result


def input_controls():
    WORK.mkdir(parents=True,exist_ok=True)
    check(WORK.resolve()==WORK,"Refuse redirected work folder")
    results={}
    with tempfile.TemporaryDirectory(dir=WORK,prefix="experiment-") as path:
        editor=Editor(path)
        sizes=[]
        original=marker("#ce4735","B")
        for level in (0,9):
            image_bytes=encode(original,compress_level=level)
            row,_=editor.compile(f"bytes-{level}",image_bytes,fit="cover")
            # Reproduce the historic 2560×1440 test using its Pillow BC1 codec.
            # The current editor is measured independently by editor.compile above.
            source=images.read_image(Path(path)/(row["name"]+".png"))
            check(source.size == (2560, 1440), "Unexpected trial marker dimensions")
            square=source.convert("RGB").resize((2048,2048), Image.Resampling.LANCZOS)
            legacy=loading.with_pixels(editor.template,square.tobytes("bcn",1))
            row.update(compressLevel=level,trialCanvasSha256=sha(legacy),
                       matchesObservedB=sha(legacy)==ANCHORS["B"])
            sizes.append(row)
        results["fileBytes"]=sizes
        counts=[]
        for w,h in ((320,180),(2560,1440)):
            direct=fixed_png(Image.new("RGB",(w,h),"#147aaa"))
            row,_=editor.compile("pixels-"+str(w),direct)
            counts.append(row)
        results["pixelCount"]=counts
        ratios=[]
        for w,h in ((1024,576),(768,768),(576,1024)):
            sample=Image.new("RGB",(w,h),"#174a70")
            cx,cy=w//2,h//2
            r=min(w,h)//4
            ImageDraw.Draw(sample).ellipse((cx-r,cy-r,cx+r-1,cy+r-1),"white")
            source=fixed_png(sample)
            for fit in ("contain","cover","stretch"):
                row,result=editor.compile(f"aspect-{w}-{fit}",source,fit=fit)
                raw=loading.preview(result,raw=True)
                restored=loading.preview(result,width=2048)
                def measure(im):
                    center=(im.width//2,im.height//2)
                    return crossing(im,center,center,170)
                row.update(surfaceCircle=measure(raw),displayCircle=measure(restored),
                           cornerRgb=list(restored.getpixel((16,16))))
                ratios.append(row)
        results["aspectRatio"]=ratios
        formats=[]
        image=Image.new("RGBA",(512,288),"red")
        image.paste((0,0,255,255),(256,0,512,288))
        for fmt in ("DXT1","DXT5"):
            source=encode(image,"DDS",pixel_format=fmt)
            check(source[84:88]==fmt.encode(),"DDS encoder output")
            row,result=editor.compile("input-"+fmt.lower(),source,".dds")
            row.update(inputFormat=fmt,outputDxgi=u32(result,0xac))
            formats.append(row)
        results["ddsFormat"]=formats
        primaries=Image.new("RGB",(512,288))
        for n,rgb in enumerate(((255,0,0),(0,255,0),(0,0,255),(255,255,255))):
            primaries.paste(rgb,(128*n,0,128*(n+1),288))
        row,result=editor.compile("channels",encode(primaries))
        raw=loading.preview(result,raw=True)
        samples=[]
        for x in (256,768,1280,1792):
            offset=FRONT+8*((1024//4)*512+x//4)
            foreground,background,selectors=struct.unpack_from("<HHI",result,offset)
            samples.append(dict(x=x,y=1024,c0=f"{foreground:04x}",c1=f"{background:04x}",
                                selector=selectors&3,rgba=list(raw.getpixel((x,1024)))))
        row["swatches"]=samples
        results["channels"]=row
    return results


def with_payload(base,payload,*,skip=0):
    """Change only lengths and derived offsets alongside the controlled variable."""
    front=bytearray(base[:FRONT])
    for offset in (0x44,0x54):
        struct.pack_into("<I",front,offset,(u32(front,offset)&~LENGTH_MASK)|len(payload))
    struct.pack_into("<I",front,0x1c,FRONT+skip)
    for offset in (0x0c,0x20,0x24):
        struct.pack_into("<I",front,offset,FRONT+skip+len(payload))
    return bytes(front)+bytes(skip)+payload+base[END:]


def at(data,offset,syntax,*values):
    result=bytearray(data)
    struct.pack_into("<"+syntax,result,offset,*values)
    return bytes(result)


def variations(base):
    # No mutated BNDL is ever written or passed to the game.
    body=base[FRONT:END]
    yield "reference",base
    yield "actual-replacement",frozen("B")
    yield "minus-16-blocks",with_payload(base,body[:-128])
    yield "plus-16-blocks",with_payload(base,body+bytes(128))
    yield "different-index-lengths",at(base,0x54,"I",u32(base,0x54)-128)
    yield "wrong-dxgi-only",at(base,0xac,"I",72)
    image=loading.preview(base,raw=True)
    bc3=image.tobytes("bcn",3)
    check(len(bc3)==2*CAPACITY,"Unexpected BC3 size")
    yield "bc3",at(with_payload(base,bc3),0xac,"I",77)
    next_mip=image.resize((1024,1024),Image.Resampling.LANCZOS).convert("RGB").tobytes("bcn",1)
    check(len(next_mip)==CAPACITY//4,"Unexpected mip size")
    yield "second-mip",at(with_payload(base,body+next_mip),0xbd,"B",2)
    yield "non-aligned-block",with_payload(base,body,skip=16)
    yield "aligned-extra-padding",with_payload(base,body,skip=128)
    yield "same-size-reshaped",at(base,0xb4,"HH",4096,1024)
    yield "unknown-descriptor-padding",at(base,0xe0,"B",1)
    yield "wrong-platform",at(base,0x08,"I",2)
    yield "compressed-flag-only",at(base,0x28,"I",9)
    yield "id-mismatch",at(base,0x30,"I",u32(base,0x30)^1)
    renamed=base[:END]+base[END:].replace(b'name="1259204"',b'name="1259205"')
    check(renamed!=base,"Missing resource name")
    yield "other-name",renamed
    yield "one-missing-pad-byte",base[:-1]
    # Same length and IDs. Palette selector 0 is black, 3 is transparent with equal endpoints.
    blank=struct.pack("<HHI",0,0,0)
    invisible=struct.pack("<HHI",0,0,0xffffffff)
    yield "solid-black",with_payload(base,blank*(CAPACITY//8))
    yield "one-transparent-block",with_payload(base,invisible+body[8:])
    yield "fully-transparent",with_payload(base,invisible*(CAPACITY//8))


def mutation_controls():
    base=frozen("pre")
    rows=[]
    for name,data in variations(base):
        start,end=u32(data,0x1c),u32(data,0x0c)
        row=dict(name=name,fileBytes=len(data),containerSha256=sha(data),bodyStart=start,
                 pixelBytes=end-start,tableLength=u32(data,0x44)&LENGTH_MASK,
                 packedLength=u32(data,0x54)&LENGTH_MASK,dxgi=u32(data,0xac),
                 resolution=list(struct.unpack_from("<HH",data,0xb4)),mips=data[0xbd],
                 matchesOriginalExtent=data[:start]==base[:FRONT] and data[end:]==base[END:])
        try:
            loading.inspect(data)
        except ValueError as ex:
            row.update(inspect=False,inspectError=str(ex))
        else:
            row["inspect"]=True
            alpha=loading.preview(data,raw=True).getchannel("A")
            row["decodedTransparentPixels"]=alpha.histogram()[0]
            check(row["decodedTransparentPixels"]>=block_counts(data[start:end])["transparentBlocks"],
                  "Independent BC1 audit disagrees with alpha decoding")
        try:
            loading.validate(data,base)
        except ValueError as ex:
            row.update(validated=False,validationError=str(ex))
        else:
            row["validated"]=True
        rows.append(row)
    return rows


def main():
    stored=inventory()
    experiments=input_controls()
    structures=mutation_controls()
    observations=field()
    prior=get_json("evidence/loading/audit.json")
    payload={"schema":1,"scope":"local format and conversion controls, plus previously recorded game photos",
             "baseline":stored["summary"],"referenceSha256":ANCHORS,"controls":experiments,
             "variants":structures,"game":observations,
             "earlierStudy":{"input":prior["controls"],"rejected":prior["rejects"]},
             "sha256":{rel:digest(ROOT/rel) for rel in (
                 "hpr/loading.py","hpr/images.py","hpr/media.py","hpr/edits.py",
                 "research/loading.py","research/loading/study.py","evidence/loading/audit.json",
                 "evidence/stock/comparison.json","RESOURCE_MAP/stock.json",
                 "evidence/game/frames/base1.jsonl","evidence/game/base1-after.json")}}
    publish("inventory.json",stored)
    publish("audit.json",payload)
    print(json.dumps(stored["summary"],ensure_ascii=False))
    print("Editor controls",sum(len(v) if isinstance(v,list) else 1 for v in experiments.values()))
    print("Structural cases",len(structures),"Rejected",sum(not v["validated"] for v in structures))
    print("Previously observed screen states",len(observations["rows"]))


if __name__=="__main__":
    main()
