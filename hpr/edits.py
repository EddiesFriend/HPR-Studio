"""Compile art into immutable, verified candidates, outside the live installation."""
from __future__ import annotations

import json
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import uuid

from . import catalog, images, video, loading, decals, framing
from .media import Media, Input
from .snapshot import Snapshot, digest, now, readonly
from .tasks import Task
from .vault import require, HASH, RESOURCE, DASHBOARD_KEYS, PLATE_KEYS, immutable_copy, Conflict


def slot(key, variant):
    if (key in DASHBOARD_KEYS.values() or key in PLATE_KEYS.values()) and variant == "file":
        return key+".file"
    if not re.fullmatch(r"(?:[ldv]\d+|a[A-Za-z0-9_]+)", key, flags=re.ASCII) or \
            variant not in (("std","4k") if key.startswith("v") else ("file",)):
        raise ValueError("素材或版本不存在")
    return key+"."+variant


class Edits:
    def __init__(self, data: Path, media: Media):
        self.data = data
        self.media = media
        self.objects = data/"edits"
        self.objects.mkdir(exist_ok=True)
        require(self.objects.resolve()==self.objects, "草稿目录不能重定向")

    def location(self, rel, sha):
        require(RESOURCE.fullmatch(rel) and HASH.fullmatch(sha), "版本记录有误")
        return self.objects / (sha + Path(rel).suffix.lower())

    def open(self, entry, *, deep=False):
        loc = self.location(entry["rel"],entry["sha256"])
        require(loc.is_file() and loc.resolve(strict=True)==loc and loc.stat().st_size==entry["size"]
                and (not deep or digest(loc)==entry["sha256"]), "编辑副本缺失或已损坏，请重新导入")
        return loc

    def keep(self, path: Path, f: dict, info: dict, label: str, *, params=None, origin="edit"):
        sha = digest(path)
        final = self.location(f["rel"], sha)
        require(final.resolve()==final, "待用文件路径不安全")
        immutable_copy(path, final, sha)
        return dict(key=f["key"], variant=f["variant"], rel=f["rel"], sha256=sha,
                    expected=f["sha256"], baseline=f["baseline"], size=final.stat().st_size,
                    name=label, info={**info, 'format': info.get('format') or info.get('codec','')}, updated=now(), params=params or {}, origin=origin)

    def validate(self, rel: str, source: Path, baseline: Path, task=None):
        require(RESOURCE.fullmatch(rel), "不支持修改该文件")
        kind = catalog.identity(rel)[0]
        if kind=="plate":
            from . import plate
            return plate.validate(source,baseline,rel=rel)
        if kind=="dashboard":
            from . import dashboard
            return dashboard.validate(source,baseline)
        if kind=="loading":
            return loading.validate(source,baseline)
        if kind=="decal":
            return decals.validate(source,baseline,allow_icon=True)
        if kind=="video":
            info = video.validate(source,rad=self.media.rad,work=self.media.work,
                                  cancelled=task.cancelled if task else None)
            require(16<=info["width"]<=4096 and 16<=info["height"]<=2160 and
                    info["width"]%2==info["height"]%2==0 and 1<=info["fps"]<=60.01,
                    "视频规格超出已验证范围，请转换为不超过 4096 × 2160、60 FPS 的视频")
            return info
        raise ValueError("该分类只读")

    def regenerate_icon(self, path: Path, f: dict, task: Task):
        """Replace TEX I from the existing D/M without re-encoding either channel."""
        from . import category_icon
        require(not f["error"] and catalog.identity(f["rel"])[0]=="decal","请选择可用的车辆贴图")
        target=self.media.work/(uuid.uuid4().hex+".bin")
        try:
            raw=path.read_bytes()
            require(sha256(raw).hexdigest()==f["sha256"],"图案已改变，请重新扫描")
            task.check()
            with decals.preview(raw) as art:
                data=category_icon.replace_tex_icon(raw,art)
            with target.open("xb") as out:
                out.write(data)
            info=self.validate(f["rel"],target,path,task)
            task.check()
            return self.keep(target,f,info,"图标更新 · "+Path(path).stem,
                             params={"icon":True,"picker":True},origin="rebuild")
        finally:
            target.unlink(missing_ok=True)

    def prepare(self, source: Input, original: Path, f: dict, params: dict, task: Task, progress, pixels=None):
        kind, ref, variant, key=catalog.identity(f["rel"])
        require((variant,key)==(f["variant"],f["key"]) and not f["error"] and f["sha256"],
                "目标当前不可编辑，请先刷新索引")
        require(isinstance(params,dict) and kind in ("decal","loading","video"), "请选择可编辑的图案、加载图或视频")
        progress(.01,"准备源素材")
        source.check()
        task.check()
        target = self.media.work/(uuid.uuid4().hex+original.suffix.lower())
        try:
            info=f["info"]
            aperture=None
            if params.get("frameGame"):
                require(kind=="video","仅支持已校准的视频目标")
                aperture=framing.resolve(self.media.root,key,variant,info,params)
            if params.get("passthrough") is True:
                require(kind==source.kind, "直接导入需选择同类型的资源包")
                require(source.path.suffix.lower() in (".bin",".bndl",".bik",".bk2"), "请选择兼容的资源包")
                progress(.1,"核对资源结构和内容")
                verified = self.validate(f["rel"],source.path,original,task)
                task.check()
                source.check(deep=True)
                return self.keep(source.path,f,verified,source.path.name,params=params,origin="import")
            surface=None
            quality = params.get("quality")
            if kind == "loading":
                if quality is None:
                    quality = loading.spec(info)
                width, height, fmt = loading.target(info, quality)
                # Keep the original call path for ordinary BC1 targets.
                output = {} if quality == "standard" else {"spec": quality}
                progress_text = "编码单层 BC1 纹理" if fmt == "BC1" else "写入高清纹理"
            if kind=="loading" and source.kind=="picture" and pixels is not None:
                # Auto and explicit modes with the same output can share pixels.
                # Retain every rendering parameter, including matte and placement.
                settings={k:v for k,v in params.items() if k not in ("quality","autoQuality")}
                surface=(source.sha256,width,height,fmt,json.dumps(settings,sort_keys=True))
            if surface is not None and surface in pixels:
                progress(.50,progress_text)
                cached=pixels[surface]
                if not isinstance(cached,bytes):
                    # Beyond the small RAM cache, reuse the verified immutable
                    # candidate already needed for this batch. No extra disk copy.
                    raw=self.open(cached).read_bytes()
                    require(sha256(raw).hexdigest()==cached["sha256"],"编辑副本缺失或已损坏，请重新导入")
                    offset=cached["info"]["offset"]
                    cached=raw[offset:offset+cached["info"]["capacity"]]
                    del raw
                with target.open("xb") as out:
                    out.write(loading.with_pixels(original,cached,**output))
                task.check()
                progress(.86,"重新解析输出并校验")
                verified=self.validate(f["rel"],target,original,task)
            elif kind=="video":
                require(source.kind=="video","请选择视频文件")
                # Directory and encoding dimensions are independent. Respect the current target by default.
                w,h=info["width"],info["height"]
                if params.get("size") and params["size"]!="native":
                    w,h={"720":(1280,720),"1080":(1920,1080),"1440":(2560,1440),
                         "2160":(3840,2160)}.get(params["size"],(0,0))
                rate=float(params.get("fps") or min(info["fps"],60))
                verified=video.convert(source.path,target,width=w,height=h,fps=rate,
                           start=params.get("start",0),end=params.get("end"),
                           fit=params.get("fit","cover"),x=params.get("x",.5),y=params.get("y",.5),
                           zoom=params.get("zoom",1),audio=params.get("audio") is True,
                           volume=params.get("volume",1),rad=self.media.rad,work=self.media.work,aperture=aperture,
                           progress=lambda p,t:progress(.02+p*.93,t),cancelled=task.cancelled)
            else:
                require(source.kind in ("picture",kind), "请选择图片或同类型的资源包")
                if source.kind=="picture":
                    art=images.read_image(source.path)
                elif kind=="decal":
                    art=decals.preview(source.path)
                else:
                    art=loading.preview(source.path,width=source.info['width'])
                progress(.25,"适配画面和裁剪区域")
                task.check()
                is_decal=kind=="decal"
                size=(info["width"],info["height"]) if is_decal else (width,height)
                matte = params.get("matte", "#000000")
                if not isinstance(matte, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", matte):
                    raise ValueError("请选择有效的填充颜色")
                rendered=images.render(art,size,params,transparent=is_decal,
                                       viewport=None if is_decal else (width,round(width*9/16)))
                task.check()
                progress(.50,"生成颜色与控制图" if is_decal else progress_text)
                if is_decal:
                    # Only user-imported pictures qualify for portable designs.
                    # Capture the cropped canvas before game-specific compensation.
                    share_canvas = rendered if source.kind == "picture" else None
                    if params.get("compensate") is True:
                        rendered=decals.compensate_alpha(rendered)
                    encoded=decals.replace(original,rendered,update_icon=params.get("icon") is True)
                else:
                    encoded=loading.replace(original,rendered,**output)
                with target.open("xb") as out:
                    out.write(encoded)
                progress(.86,"重新解析输出并校验")
                verified=self.validate(f["rel"],target,original,task)
                if surface is not None:
                    length=verified["capacity"]
                    if sum(len(v) for v in pixels.values() if isinstance(v,bytes))+length<=64*1024*1024:
                        offset=verified["offset"]
                        pixels[surface]=encoded[offset:offset+length]
            task.check()
            source.check()
            progress(.97,"保存已校验的编辑副本")
            candidate=self.keep(target,f,verified,source.path.name,params=params)
            if kind == "decal" and share_canvas is not None:
                from .sharing import retain_decal
                candidate["artwork"] = retain_decal(self.media, share_canvas)
            if surface is not None:
                pixels.setdefault(surface,candidate)
            return candidate
        finally:
            target.unlink(missing_ok=True)

