"""Bind one editable TEX to a single I slot in a shared selection page.

TEX I, the picker thumbnail and the car itself are distinct. We never
install an entire category from a draft. Even a historical version only
contributes the selected slots, preserving concurrent art on that page.
"""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import os
import uuid

from . import catalog, category_icon
from .snapshot import digest
from .vault import CATEGORY, HASH, Change, require, immutable_copy, Conflict


def paths(plan):
    """A linked edit owns both sides, even when only one needs a write."""
    return {item["rel"] for item in plan["items"]}.union(plan.get("dependencies",{}),plan.get("palettePins",{}))


def reserved(db):
    return {rel for plan in db.entries("queue").values() for rel in paths(plan)}


def binding(file, assets, db, *, required=True):
    """A name in a map cannot authorize a write. Verify both actual I identifiers."""
    name = assets.get(file["key"],{}).get("meta",{}).get("cat_file")
    if not name:
        require(not required, "本图案缺少已识别的分类页，可取消图标同步后只更换图案")
        return None
    rel = "DECALLIBRARY/" + name
    require(CATEGORY.fullmatch(rel), "分类索引格式不正确")
    row = db.file(catalog.identity(rel)[3], "file")
    item = file["info"]
    if item.get("kind") != "TEX" and file["error"] and not required:
        return None
    require(row["rel"] == rel and not row["error"] and item.get("kind") == "TEX"
            and row["info"].get("kind") == "CAT", "图案与分类索引不可用")
    icon = item["resource_ids"]["I"]
    ids = row["info"]["resource_ids"]
    require(type(icon) is int and ids.count(icon) == 1 and row["info"]["internal_ids"][ids.index(icon)]
            == item["internal_ids"]["I"], "图案与分类页内部编号不一致")
    return row,icon


def _path(edits, value):
    require(isinstance(value,str) and HASH.fullmatch(value), "分类副本缺少校验值")
    path = edits.objects/(value+".bin")
    require(path.resolve() == path and not path.is_symlink(), "分类副本不能重定向")
    return path


def blob(edits, value):
    path=_path(edits,value)
    require(path.is_file() and path.stat().st_nlink == 1 and digest(path)==value, "分类图标副本损坏，请重新准备")
    return path


def _pin(edits,data):
    value=sha256(data).hexdigest()
    path=_path(edits,value)
    if not path.exists():
        tmp=path.with_name(uuid.uuid4().hex+".work")
        try:
            with tmp.open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            immutable_copy(tmp,path,value)
        finally:
            tmp.unlink(missing_ok=True)
    return value,blob(edits,value)


def _read_live(install,page):
    path=catalog.mapped_path(install.game,page["rel"])
    data=path.read_bytes()
    require(sha256(data).hexdigest()==page["sha256"],"选择页在外部发生变化，请重新扫描后核对")
    return data


def _fingerprint(raw, icon):
    return category_icon.slot_hashes(raw,[icon])[icon]


def picker_enabled(params):
    """Validate the decal switches before encoding or binding a candidate."""
    require(isinstance(params,dict) and all(type(params[k]) is bool for k in ("icon","picker") if k in params),
            "图案缩略图和选择页同步选项必须为开关")
    require(params.get("icon") or not params.get("picker"),"同步选择页前请先启用图案缩略图")
    # If omitted, follow the TEX icon setting when a known binding exists.
    return params.get("icon") is True and params.get("picker") is not False


def bind_version(install,edits,assets,file,entry,*,current=False):
    """Attach picker evidence to a scheme snapshot or a freshly prepared TEX."""
    params=entry.get("params",{})
    if not file["key"].startswith("d") or (not current and not picker_enabled(params)):
        return
    pair=binding(file,assets,install.db,required=params.get("picker") is True)
    if not pair:
        return
    page,icon=pair
    raw=_read_live(install,page)
    before=_fingerprint(raw,icon)
    # Before the first backup, the exact current page must become the baseline.
    # A freshly prepared TEX must also agree with the actual resource URI.
    projected=raw if current else category_icon.sync(raw,[edits.open(entry,deep=True)])
    entry.update(category=page["rel"],iconId=icon,categoryBefore=before,
                 categoryBaseline=page["baseline"] or page["sha256"],categorySha=_pin(edits,projected)[0],
                 categoryFingerprint=before if projected==raw else _fingerprint(projected,icon))



PICKER_HINT = "先退出整个涂装编辑器，回到选色或车库。重新打开涂装编辑器查看图标和图案。切换分类不会清空旧图标。已保存的涂装若仍显示旧图，在车库检查后另存到空位再装备。"


class Pages:
    """Plan at most one file write per page across any number of decals."""

    def __init__(self, install, edits, assets):
        self.i,self.edits,self.assets=install,edits,assets
        self.pending=defaultdict(list)
        self.pages={}
        self.links={}
        self.history={}

    def _log(self,tid):
        if tid not in self.history:
            job=self.i.vault._read_job(tid)
            require(job["state"]=="committed" and job["seal"]==self.i.base.seal["manifest_sha256"],
                    "该记录不属于当前备份")
            self.history[tid]=job
        return self.history[tid]

    @staticmethod
    def _history_page(job, key):
        pages=[x for x in job["context"].get("sources",[])
               if x.get("from")=="icons" and x.get("variant")=="file"
               and isinstance(x.get("owners"),list) and key in x["owners"]]
        require(len(pages)<=1, "历史图标所属分类不唯一")
        return pages[0] if pages else None

    def only_history(self, file, selector):
        if selector["from"]!="history" or not file["key"].startswith("d"):
            return False
        job=self._log(selector["id"])
        if any(x["rel"]==file["rel"] for x in job["items"]):
            return False
        return self._history_page(job,file["key"]) is not None

    def add(self, f, sel, change, *, entry=None):
        origin=sel["from"]
        if not f["key"].startswith("d"):
            return False
        if origin in ("draft","scheme"):
            require(entry, "图案版本已变化，请重新检查")
            params=entry.get("params",{})
            if not entry.get("categorySha"):
                require(not entry.get("category") and params.get("picker") is not True,
                        "未找到已关联的图标版本，请重新准备")
                return False
            require(params.get("picker") is not False and params.get("icon") is not False,
                    "选择页设置与已保存图标不一致，请重新准备")
        if origin=="history":
            job=self._log(sel["id"])
            # Only the owners actually recorded as changing a page may roll it back.
            affected=self._history_page(job,f["key"])
            if not affected:
                return False
        pair=binding(f,self.assets,self.i.db,required=origin not in ("baseline","stock"))
        if not pair:
            return False
        page,icon=pair
        rel=page["rel"]
        initial=self.i.awaiting(page)
        if initial and origin=="baseline":
            # A stand-alone TEX edit never took ownership of the shared page.
            return False
        require(rel in self.i.base.files or (initial and origin in ("draft","scheme")),
                "关联分类页不在接管前备份中")
        if origin in ("draft","scheme"):
            baseline=page["sha256"] if initial else self.i.base.files[rel]["sha256"]
            require(entry.get("categoryBaseline")==baseline and (initial or page["baseline"]==baseline),
                    "分类页的接管版本不同，请重新导入")
            require(entry.get("category")==rel and entry.get("iconId")==icon, "关联图标索引已变化")
            saved=blob(self.edits,entry["categorySha"])
            require(_fingerprint(saved,icon)==entry.get("categoryFingerprint"),"已保存的图标不匹配")
        stamp=expected=None
        from_tex=False
        if origin=="baseline":
            source=self.i.base.verified_file(rel)
            stamp=self.i.base.files[rel]["mtime_ns"]
        elif origin=="history":
            require(affected["key"]==page["key"],"图标所属分类发生变化")
            prior=self.i.vault.previous(sel["id"],rel)
            require(icon in prior.icon_ids and prior.source.resolve()==prior.source and
                    digest(prior.source)==prior.output,"上次写入前的分类副本不完整")
            source,stamp=prior.source,prior.mtime
        elif origin=="scheme":
            source=saved
        else:
            # A newly compiled TEX, a verified stock version or an existing
            # TEX selected explicitly for icon repair.
            source=change.source
            from_tex=True
            if origin=="draft":
                expected=entry.get("categoryBefore")
                require(isinstance(expected,str) and HASH.fullmatch(expected), "草稿图标索引已变化")
                require(sha256(category_icon.export(source,fmt="DDS")).hexdigest()==entry.get("categoryFingerprint"),
                        "待应用图案的缩略图不匹配")
        self.pages[rel]=page
        self.links[f["key"]]=(f,page)
        self.pending[rel].append((icon,f["key"],source,from_tex,stamp,expected))
        return True

    def dependencies(self, active, written):
        """Pin unchanged TEX/CAT counterparts, without adding fictional journal writes."""
        return {row["rel"]:row["sha256"] for key, pair in self.links.items()
                if (key,"file") in active for row in pair if row["rel"] not in written}

    def finish(self, task, is_external):
        out=[]
        for rel,requests in sorted(self.pending.items()):
            task.check()
            page=self.pages[rel]
            raw=_read_live(self.i,page)
            if not self.i.awaiting(page):
                self.i.base.verified_file(rel)
            ids=[x[0] for x in requests]
            require(len(set(ids))==len(ids),"同一选择页图标存在多个来源")
            guarded=[r[0] for r in requests if r[5]]
            before=category_icon.slot_hashes(raw,guarded) if guarded else {}
            copies=defaultdict(list)
            textures=[]
            for icon,key,src,use_tex,stamp,expected in requests:
                task.check()
                if expected:
                    require(before[icon]==expected,"编辑后对应选择页图标发生变化，请重新检查并准备")
                if use_tex:
                    textures.append(src)
                else:
                    copies[src].append(icon)
            new=category_icon.sync(raw,textures) if textures else raw
            for donor,group in copies.items():
                new=category_icon.copy_icons(new,donor,group)
            changed=category_icon.diff(new,raw)
            if not changed:
                continue
            category_icon.validate(new,raw,icon_ids=ids)
            active=[r for r in requests if r[0] in changed]
            owners=[r[1] for r in active]
            require(len(active)==len(changed),"分类图标变更超出所选范围")
            value,path=_pin(self.edits,new)
            stamp=next((r[4] for r in active if r[4] is not None and digest(r[2])==value),None)
            if value==page["baseline"]:
                stamp=self.i.base.files[rel]["mtime_ns"]
            hot="picker" if self.i.stock.available else None
            out.append(dict(key=page["key"],variant="file",rel=rel,name=f"选择页图标 · {len(owners)} 项",
                before=page["sha256"],after=value,beforeSize=len(raw),afterSize=path.stat().st_size,
                external=is_external(page),hot=hot,instruction=PICKER_HINT if hot else "退出游戏后更新选择页图标。",
                iconIds=list(changed),owners=owners,mtime=stamp,**{"from":"icons"}))
        return out

