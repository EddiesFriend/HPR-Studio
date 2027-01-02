"""Desktop library. All mutations run on the Jobs writer lane; reads are snapshots."""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
import threading
import time
import uuid

from . import annotations, catalog, discovery, matcher, video, pairing, exports, picker_state, bulk, framing, auto_quality
from .changes import Changes, external, last_entries, policy
from .edits import Edits, slot
from .installation import Installation, safe_dir
from .location import application_root
from .media import Media, local_file, INPUTS
from .snapshot import digest, now
from .tasks import Jobs, Task, explain
from .store import draft_revision, check_draft
from .vault import require, read_json, save_json, running, Conflict, Busy, DASHBOARD_KEYS, PLATE_KEYS


CACHE_LIMITS=(256,512,1024,2048,4096,8192,16384,32768)
DEFAULT_CACHE_MIB=4096


def cache_mib(db):
    value=db.get("system","cache-limit",DEFAULT_CACHE_MIB)
    return value if type(value) is int and value in CACHE_LIMITS else DEFAULT_CACHE_MIB


class Studio:
    def __init__(self, root: Path):
        self.root=application_root(root)
        self.workspace=safe_dir(self.root,"workspace")
        self.config=self.workspace/"settings.json"
        self.jobs=Jobs()
        self.i=None
        self.media=None
        self.changes=None
        self.lock=threading.RLock()
        self.revision=0
        self.ready=False
        self.problem=""
        self.options=[]
        self.paused=False
        self.game_on=running()
        self.stop=threading.Event()
        self._thread=None
        self._queue_at=0.
        self._budget_at=0.
        self._picker_cache={}

    def start(self,game=None):
        self.initial=self.jobs.submit("open","识别游戏并核对素材",lambda t:self.open(game,t))
        self._thread=threading.Thread(target=self._monitor,daemon=True)
        self._thread.start()

    def begin_close(self):
        """Stop dispatching new work before waiting for open HTTP connections."""
        self.stop.set()
        self.jobs.begin_close()

    def close(self):
        self.begin_close()
        if self._thread:
            self._thread.join(timeout=4)
        self.jobs.close()
        with self.lock:
            if self.i:
                self._flush_media()
                self.i.db.close()

    def _flush_media(self):
        if self.media and self.media.cache_manager:
            try:
                self.media.cache_manager.flush()
            except Exception:
                logging.warning("Cannot save preview recency",exc_info=True)

    def _budget(self):
        """Check at idle only. The monitor never competes with an edit for the writer."""
        if not self.ready or time.monotonic()<self._budget_at or self.stop.is_set():
            return
        if any(not j["finished"] for j in self.jobs.recent()):
            return
        self._budget_at=time.monotonic()+120.
        with self.lock:
            if not self.i or not self.media or not self.media.cache_manager:
                return
            cache=self.media.cache_manager
            limit=cache_mib(self.i.db)<<20
            cache.flush()
            if cache.usage()["bytes"]>limit and not self.stop.is_set():
                def trim(t):
                    if self.media and self.media.cache_manager is cache:
                        return cache.prune(limit,task=t)
                self.jobs.submit("cache_trim","管理本地预览缓存",trim,key="preview-budget")

    def cache_options(self,d,t):
        cache=self.media.cache_manager
        request=d.get("op","status")
        if request not in ("status","limit","clear"):
            raise ValueError("未知的缓存操作")
        db=self.i.db
        limit=cache_mib(db)
        if request=="limit":
            limit=d.get("mib")
            if type(limit) is not int or limit not in CACHE_LIMITS:
                raise ValueError("请选择有效的缓存容量")
            t.check()
            db.put("system","cache-limit",limit)
        if request=="clear":
            if d.get("confirmed") is not True:
                raise ValueError("请确认清理预览缓存")
            result=cache.prune(0,kind=d.get("kind","all"),task=t)
        elif request=="limit":
            result=cache.prune(limit<<20,task=t)
        else:
            result=cache.usage()
        return dict(**result,limit=limit,choices=CACHE_LIMITS)

    def touch(self):
        with self.lock:
            self.revision+=1

    def check(self):
        require(self.ready and self.i and self.changes,"请先连接有效的游戏安装目录")

    def open(self,game,task: Task):
        task.update(.01,"识别本机游戏安装")
        try:
            settings=read_json(self.config) if self.config.is_file() else {}
            if not isinstance(settings,dict) or any(
                    not isinstance(settings.get(k,""),str) for k in ("game","rad")):
                raise ValueError("配置格式不受支持")
        except (ValueError,RecursionError):
            # Never discard an unreadable configuration or silently detach a library.
            original=self.config.with_name("settings-"+uuid.uuid4().hex+".invalid")
            with original.open("xb") as out:
                out.write(self.config.read_bytes())
            settings={}
            logging.warning("Malformed preferences kept in %s",original)
        if game is None:
            if settings.get("game"):
                try:
                    game=discovery.validate_install(Path(settings["game"]))
                except ValueError as e:
                    self.problem=explain(e)
                    self.options=[str(x) for x in discovery.discover()]
                    self.touch()
                    return
            else:
                self.options=[str(x) for x in discovery.discover()]
                if len(self.options)!=1:
                    self.problem="请选择游戏安装目录，以便读取素材。" if not self.options else "检测到多个安装目录，请选择要管理的游戏。"
                    self.touch()
                    return
                game=self.options[0]
        game=discovery.validate_install(Path(game))
        if self.i and self.i.game==game:
            return self.scan(task)
        with self.lock:
            if self.i:
                require(not self.i.db.entries("queue"),"当前安装有待应用任务，请先完成或取消")
        task.update(.03,"读取首次备份与修改日志")
        i=Installation(self.root,game)
        try:
            media=Media(self.root,i.data,i.db)
            media.rad=video.find_rad(settings.get("rad")) or video.find_rad(self.root/"tools/rad") or video.find_rad()
            service=Changes(i,Edits(i.data,media))
            service.reconcile()
            task.check()
            task.update(.06,"核实游戏版本")
            if i.base and i.vault:
                try:
                    i.check_install()
                except (ValueError,OSError,Conflict) as e:
                    i.problems.append(explain(e))
            report=catalog.scan(i.db,i.game,i.base,i.defs,task)
            save_json(self.config,dict(game=str(i.game),rad=str(media.rad or "")))
        except BaseException:
            i.db.close()
            raise
        with self.lock:
            previous=self.i
            self._flush_media()
            self._budget_at=time.monotonic()+20.
            self._picker_cache.clear()
            self.i,self.media,self.changes=i,media,service
            self.paused=i.db.get("system","queue_paused") is True
            self.ready=True
            self.problem=""
            if previous:
                previous.db.close()
            self.touch()
        if i.base:
            self.schedule_stock()
        return report

    def schedule_stock(self):
        i=self.i
        def handle(t):
            stats=i.verify_stock(t)
            self.touch()
            return {k:v for k,v in stats.items() if k not in ("files","assetHashes")}
        if not self.stop.is_set():
            try:
                self.jobs.submit("stock","核对 Steam 本地资源清单",handle,key="stock:"+str(i.game),parallel=True)
            except Busy:
                # The next scan can retry. A completed write must stay successful.
                logging.debug("Local manifest check deferred")

    def scan(self,task,deep=False):
        self.check()
        i=self.i
        i.update_build()
        # A user can restore the original backup directory while Studio is
        # running. Refresh the pinned association as well as the asset index.
        if not i.base or i._missing_receipts:
            with i.db.lock:
                i._connect()
            if i.vault:
                self.changes.reconcile()
        report=catalog.scan(i.db,i.game,i.base,i.defs,task,deep=deep)
        self.touch()
        if i.base:
            self.schedule_stock()
        return report

    def _monitor(self):
        last_on=time.monotonic()
        while not self.stop.wait(1.5):
            try:
                self.game_on=running()
                self._budget()
                if self.game_on:
                    last_on=time.monotonic()
                    continue
                if not self.ready or self.paused or time.monotonic()-last_on<4.5 or self.jobs.busy("open","backup","queue_apply","recover","scan","apply","verify"):
                    continue
                with self.lock:
                    i=self.i
                    if not i or not i.vault or i.vault.pending_recovery():
                        continue
                    if i.db.damaged_pause():
                        self.paused=True
                        self.touch()
                        continue
                    plans=i.db.entries("queue")
                    for tid,plan in reversed(list(plans.items())):
                        if plan["state"]=="waiting":
                            def run(t,tid=tid,i=i,capture=plan.get("backupCount")):
                                try:
                                    if i is self.i and not self.paused:
                                        result=self.changes.drain(tid,t)
                                        if capture and result:
                                            self.schedule_stock()
                                        return result
                                finally:
                                    self.touch()
                            self.jobs.submit("queue_apply","退出后应用 · "+plan["label"],run,key="q:"+tid)
                            break
            except Exception:
                logging.exception("Deferred queue check failed")

    def state(self):
        with self.lock:
            return dict(ready=self.ready,revision=self.revision,gameOn=self.game_on,paused=self.paused,
                        problem=self.problem,options=self.options,jobs=self.jobs.recent())

    def library(self):
        with self.lock:
            self.check()
            i=self.i
            stock_ready,stock_reason=i.stock.available,i.stock.reason
            with i.db.lock:
                assets=i.db.assets()
                files=i.db.physical()
                notes=i.db.entries("note")
                drafts=i.db.entries("draft")
                schemes=i.db.entries("scheme")
                queue=i.db.entries("queue")
                records=i.status()
                links=i.db.events()
                certified=i.db.get("system","stock",{})
                current_seal=i.base.seal["manifest_sha256"] if i.base else ""
                consistent=current_seal and certified.get("seal")==current_seal and stock_ready
                known=i.db.entries("stock_copy")
                latest=last_entries(records["history"],current_seal)
                for key,asset in assets.items():
                    asset["files"]={}
                    asset["note"]=notes.get(key,{})
                for f in files.values():
                    asset=assets[f["key"]]
                    key=slot(f["key"],f["variant"])
                    rel=f["rel"]
                    f["external"]=external(f,latest)
                    f["previous"]=latest.get(rel,("",))[0]
                    f["modified"]=bool(f["baseline"] and f["sha256"]!=f["baseline"])
                    proven=consistent and (not i.base.demand or
                                           certified.get("assetHashes",{}).get(rel)==f["baseline"])
                    f["stock"]=certified["files"].get(rel) if proven else None
                    f["stockCopy"]=bool(f["stock"] is True or (stock_ready and key in known))
                    f["hot"],f["instruction"]=policy(asset,f["variant"])
                    if f["hot"] and not stock_ready:
                        f["hot"],f["instruction"]=None,"本安装版本未验证热替换，请退出游戏后应用。"
                    if asset["kind"]=="extra":
                        f["hot"],f["instruction"]=None,"请在对应的车辆贴图内同步选择页图标。编辑器控件仅供查看。"
                    if f["error"]:
                        f["hot"],f["instruction"]=None,"请先退出游戏并检查文件。"
                    f["draft"]=drafts.get(key)
                    if f["draft"]:
                        f["draftRev"]=draft_revision(f["draft"])
                    asset["files"][f["variant"]]=f
                picker_state.attach(i,assets,files,self._picker_cache)
                startup=i.defs/"startup.json"
                guides=i.defs/"guides.json"
                return dict(revision=self.revision,assets=list(assets.values()),events=links,details=records,
                            rad=str(self.media.rad or ""),queue=list(queue.values()),schemes=list(schemes.values()),
                            stock={**{k:v for k,v in certified.items() if k not in ("files","assetHashes")},
                                   "available":stock_ready,"reason":stock_reason},
                            sources={k:str(p) for k,p in discovery.sources_for(i.game).items()},
                            preferences=i.db.get("system","preferences",{}),
                            startup=read_json(startup) if startup.exists() else None,
                            guides=read_json(guides) if guides.is_file() and guides.stat().st_size <= 500_000 else None,
                            framing=framing.load(i.root),
                            imports=[dict(id=k,when=v["when"],count=len(v["notes"]))
                                     for k,v in i.db.entries("import_backup").items()])

    def resolve(self,s,checking=False):
        """Return a physical source only after matching the indexed file's identity."""
        with self.lock:
            self.check()
            i=self.i
            origin=s.get("from","current")
            if origin=="input":
                ref=self.media.source(s["id"])
                return ref.kind,ref.check(),ref.sha256
            key=s["key"]
            variant=s.get("variant","file")
            f=i.db.file(key,variant)
            kind=catalog.identity(f["rel"])[0]
            if origin=="current":
                p=catalog.mapped_path(i.game,f["rel"])
                require(not f["error"] and catalog.matches_index(p,f),
                        "游戏文件已改变，请重新扫描")
                sha=f["sha256"]
            elif origin in ("draft","scheme"):
                token=slot(key,variant)
                entry=i.db.get("draft",token) if origin=="draft" else i.db.get("scheme",s["id"],{}).get("items",{}).get(token)
                require(entry and entry["rel"]==f["rel"], "该版本不可用")
                if origin=="draft":
                    check_draft(s,entry)
                p,sha=self.changes.edits.open(entry,deep=checking),entry["sha256"]
            else:
                change=self.changes.resolve(f,s)
                p,sha=change.source,change.output
            require(not s.get("sha") or sha==s["sha"],"预览版本已更新")
            return kind,p,sha

    def picker_image(self,s):
        from .category_icon import export
        slot_id=int(s["icon"])
        require(s.get("variant")=="file" and s.get("key","").startswith("aCAT_"),"无效的分类图标")
        if s.get("from")=="icons":
            p=self.changes.page_preview(s["id"],s["key"],slot_id)
        else:
            require(s.get("from") in ("current","history","baseline"),"该图标版本不可预览")
            kind,p,sha=self.resolve(s,checking=True)
            if s["from"]=="history":
                f=self.i.db.file(s["key"],"file")
                require(slot_id in self.i.vault.previous(s["id"],f["rel"]).icon_ids,"该图标不在本次修改内")
            require(kind=="extra" and digest(p)==sha, "图标版本已变化")
        return export(p,icon_id=slot_id,fmt="PNG")

    def poster(self,s,width,role=""):
        kind,p,sha=self.resolve(s)
        if kind=="dashboard":
            from .dashboard_font import from_game
            return self.media.poster(kind,p,sha,width,role=role,stop=self.stop.is_set,fonts=from_game(self.i.game))
        return self.media.poster(kind,p,sha,width,role=role,stop=self.stop.is_set)

    def preview(self,s,task):
        kind,p,sha=self.resolve(s,checking=True)
        require(kind=="video", "请选择视频")
        # Proxies are downsampled. Keep the original geometry and content
        # identity for version-specific captions and calibrated framing.
        info=video.probe(p)
        result=self.media.play(p,sha,task)
        return {**result,"original":info,"sha":sha}


    def stage(self,items,task: Task,display=None,*,publish=None):
        self.check()
        require(isinstance(items,list) and 1<=len(items)<=2500,"请选择要准备的素材")
        done={}
        revisions={}
        i=self.i
        if any(isinstance(x, dict) and x.get("key") in PLATE_KEYS.values() for x in items):
            from . import plate_api
            items = plate_api.expand(items)
        # Recompute the estimate independently, including the live disk figures.
        # Do this before staging even the first member of a mixed import.
        plan=auto_quality.plan(i,self.media,items,display)
        if plan:
            require(plan["space"]["enough"], "可用空间不足，请降低加载图画质或释放磁盘空间")
        assets=i.db.assets() if any(x.get("key","").startswith("d") for x in items if isinstance(x,dict)) else {}
        seen=set()
        # Private to this transaction. No stale encoding can cross imports.
        pixels={} if len(items)>1 else None
        reserved=pairing.reserved(i.db)
        for n,item in enumerate(items):
            task.check()
            key,variant=item["key"],item.get("variant","file")
            f=i.db.file(key,variant)
            ident=slot(key,variant)
            require(ident not in done, "批量操作包含重复目标")
            if "baseSha" in item:
                require(item["baseSha"] == f["sha256"], "选择后游戏素材已变化，请核对目标后再导入")
            old=i.db.get("draft",ident)
            revisions[ident]=draft_revision(old)
            check_draft(item,old)
            if "draftSha" in item:
                require(item["draftSha"] == (old["sha256"] if old else None),
                        "待用版本已变化，请核对后重新准备")
            require(f["rel"] not in reserved,"该项已在退出队列，请先取消排队再重新编辑")
            path=catalog.mapped_path(i.game,f["rel"])
            require(digest(path)==f["sha256"],"素材发生变化，请重新扫描")
            if key.startswith("d"):
                pairing.picker_enabled(item.get("params",{}))
            start=n/len(items)
            progress=task.portion(start,(n+1)/len(items),f"{n+1} / {len(items)} · " if len(items)>1 else "")
            if key in DASHBOARD_KEYS.values() or key in PLATE_KEYS.values():
                if key in PLATE_KEYS.values():
                    from . import plate_api as designer
                else:
                    from . import dashboard_api as designer
                options = {"cache":pixels} if key in PLATE_KEYS.values() else {}
                additions, previous = designer.stage(self,item,task,progress,**options)
                require(not done.keys() & additions.keys(), "批量操作包含重复目标")
                done.update(additions)
                revisions.update(previous)
                continue
            if item.get("rebuild") is True:
                require(not item.get("params") or item.get("params")=={"icon":True,"picker":True},
                        "更新图标会同时生成包内缩略图和选择页图标")
                require("source" not in item and key.startswith("d") and item.get("sha")==f["sha256"],
                        "当前图案有变动，请重新选择")
                progress(.15,"从当前图案生成选择页图标")
                draft=self.changes.edits.regenerate_icon(path,f,task)
            else:
                src=self.media.source(item["source"])
                if (src.path,src.sha256) not in seen:
                    src.check(deep=True)
                    seen.add((src.path,src.sha256))
                params=item.get("params",{})
                if key.startswith("l") and params.get("quality")=="auto":
                    row=plan["outputs"][key]
                    params={**params, "quality":row["quality"], "autoQuality":row["auto"]}
                draft=self.changes.edits.prepare(src,path,f,params,task,progress,pixels)
                if key.startswith("l"):
                    row=plan["outputs"][key]
                    require(draft["size"]==row["size"] and all(
                        draft["info"][field]==row[field] for field in ("width","height","format")),
                        "生成的加载图与预计规格不符，请重新扫描")
            if i.base and not i.awaiting(f):
                first=i.base.verified_file(f["rel"])
                if not key.startswith("v"):
                    self.changes.edits.validate(f["rel"],self.changes.edits.open(draft),first,task)
            require(f["sha256"]==digest(path), "处理期间目标已变化，未更新待应用列表")
            pairing.bind_version(i,self.changes.edits,assets,f,draft)
            require(draft.get("category") not in reserved,"该分类的选择页图标已在退出队列，请先取消排队")
            done[ident]=draft
        task.protect()
        with i.db.transaction() as c:
            # Removing a draft can run concurrently with a lengthy conversion.
            # Publish nothing if any member has been withdrawn or replaced.
            for ident,entry in done.items():
                require(revisions[ident]==draft_revision(i.db.get("draft",ident)),
                        "转换期间待应用列表已变化，本批未更新。请重新核对。")
                i.db.put_in(c,"draft",ident,entry)
                if entry.get("artwork") and ident.startswith("d"):
                    i.db.put_in(c,"shared_decal",ident+"."+entry["sha256"],entry)
            if publish is not None:
                publish(c,done)
        self.touch()
        return dict(count=len(done),ids=list(done))

    def save_scheme(self,data,task):
        db=self.i.db
        name=annotations.string(data["name"],72)
        require(name,"请填写方案名称")
        targets=data.get("items",[])
        require(isinstance(targets,list) and 1<=len(targets)<=2500,"请选择要保存的素材版本")
        entries={}
        assets=db.assets()
        for n,target in enumerate(targets):
            task.update(n/len(targets),"核对方案内容")
            task.check()
            key,variant=target["key"],target.get("variant","file")
            identifier=slot(key,variant)
            f=db.file(key,variant)
            origin=target.get("from","draft")
            require(origin in ("current","draft"),"请选择当前使用或待用版本")
            require(identifier not in entries,"同一目标在方案中只能选择一个版本")
            if origin=="current":
                kind,p,sha=self.resolve(target)
                require(kind!="extra" and digest(p)==sha,"当前版本有变，请重新选择")
                entries[identifier]=self.changes.edits.keep(p,f,f["info"],Path(f["rel"]).name,origin="current")
                require(entries[identifier]["sha256"]==sha,"当前版本已变化，请重试")
                pairing.bind_version(self.i,self.changes.edits,assets,f,entries[identifier],current=True)
            else:
                entry=db.get("draft",identifier)
                require(entry,"待应用项已不存在")
                check_draft(target,entry)
                require(target.get("sha",entry["sha256"])==entry["sha256"],"待用版本已改变，请重新选择")
                self.changes.edits.open(entry,deep=True)
                entries[identifier]=entry
        task.protect()
        uid=uuid.uuid4().hex
        scheme=dict(id=uid,name=name,description=annotations.string(data.get("description",""),330),
                    updated=now(),items=entries)
        db.put("scheme",uid,scheme)
        self.touch()
        return dict(id=uid,count=len(entries))

    def mapping(self,action,data,task):
        i=self.i
        if action in ("map_read","map_import"):
            p=local_file(data.get("path"),{".json"})
            require(p.stat().st_size<=32*1024**2,"请使用工作室导出的映射文件")
            with p.open("rb") as stream:
                raw=stream.read(32*1024**2+1)
            require(len(raw)<=32*1024**2, "映射过大")
            digest_now=hashlib.sha256(raw).hexdigest()
            try:
                doc=json.loads(raw)
            except (ValueError,RecursionError) as e:
                raise ValueError("无法读取映射，请检查文件是否完整") from e
            parsed=annotations.parse_map(i.db,doc)
            if action=="map_read":
                return dict(count=len(parsed),sha256=digest_now,
                            replace=len(set(parsed).intersection(i.db.entries("note"))))
            require(data.get("sha256")==digest_now,"映射文件有变，请重新选择")
            task.protect()
            count=annotations.import_map(i.db,doc)
            self.touch()
            return dict(count=count)
        if action=="map_undo":
            old=i.db.get("import_backup",data["id"])
            require(old,"找不到导入前的记录")
            task.protect()
            with i.db.transaction() as c:
                i.db.put_in(c,"import_backup",uuid.uuid4().hex,dict(when=now(),notes=i.db.entries("note")))
                c.execute("DELETE FROM kv WHERE section='note'")
                for k,v in old["notes"].items():
                    i.db.put_in(c,"note",k,v)
            self.touch()
            return dict(count=len(old["notes"]))
        folder=safe_dir(i.data,"exports")
        stamp=time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:4]
        if action=="map_export":
            path=folder/("HPR-映射-"+stamp+".json")
            doc=annotations.export_map(i.db)
            with path.open("x",encoding="utf8") as fp:
                json.dump(doc,fp,ensure_ascii=False,indent=2)
            return dict(output=str(path),count=len(doc["notes"]))
        if action=="sheet":
            return matcher.sheet(i.db,i.game,folder/("赛事加载图-"+stamp+".png"),task)
        if action=="match":
            if "source" in data:
                loaded=self.media.source(data["source"])
                require(loaded.kind=="picture", "请选择一张游戏截图")
                src=loaded.check(deep=True)
                ranked=matcher.match(i.db,i.game,src,i.data/"signatures",task)
                loaded.check(deep=True)
                return ranked
            src=local_file(data["path"],INPUTS["picture"])
            return matcher.match(i.db,i.game,src,i.data/"signatures",task)
        raise ValueError("映射功能不存在")


    def maintain(self,action,d,t):
        i=self.i
        if action=="backup":
            result=i.create(t,new_version=d.get("newVersion") is True,mode=d.get("mode","full"))
            self.scan(t)
            return result
        if action=="verify":
            try:
                return i.verify(t)
            finally:
                self.touch()
        if action=="recover":
            require(i.vault,"请先选择有效的备份")
            t.protect()
            job=i.vault.recover(d["id"])
            self.changes.refresh([x["rel"] for x in job["items"]])
            self.touch()
            return job
        if action=="rad":
            selected=None if d.get("configure") is True else local_file(d.get("path"),{".exe"})
            if selected is None or selected.name.casefold()=="radtools.exe":
                # Local installers are treated strictly as data. The same pair of
                # pinned hashes applies to the network and the offline path.
                folder=safe_dir(self.root,"tools","rad")
                path=video.configure_rad(folder,package=selected,work=self.media.work,progress=t.update,cancelled=t.cancelled)
            else:
                path=video.find_rad(selected)
                require(path,"请使用经核对的 RAD Video Tools 64 位版本")
            self.media.rad=path
            save_json(self.config,dict(game=str(i.game),rad=str(path)))
            self.touch()
            return dict(path=str(path))
        if action=="stock_import":
            f=i.db.file(d["key"],d.get("variant","file"))
            require(i.vault,"请在备份管理中启用按需备份或建立完整备份")
            path=local_file(d.get("path"),{Path(f["rel"]).suffix.lower()})
            require(i.stock.matches(f["rel"],path) is True, "文件与相应版本的 Steam 本地清单不符，未导入")
            initial=catalog.mapped_path(i.game,f["rel"]) if i.awaiting(f) else i.base.verified_file(f["rel"])
            info=self.changes.edits.validate(f["rel"],path,initial,t)
            copied=self.changes.edits.keep(path,f,info,path.name,origin="stock")
            require(i.stock.matches(f["rel"],self.changes.edits.open(copied)) is True,"原版候选复核失败")
            i.db.put("stock_copy",slot(f["key"],f["variant"]),copied)
            self.touch()
            return dict(name=path.name)

    def action(self,action,d):
        if not isinstance(d,dict):
            raise ValueError("请求内容有误")
        if action=="state":
            return self.state()
        if action=="library":
            return self.library()
        if action=="job":
            return self.jobs.get(d["id"]).public(True)
        if action=="cancel":
            return self.jobs.get(d["id"]).cancel()
        if action=="discover":
            return [str(x) for x in discovery.discover()]
        if action=="connect":
            require(not any(not j["finished"] for j in self.jobs.recent()),"请先等待或取消当前任务")
            path=Path(d.get("path",""))
            require(path.is_absolute() and not str(path).startswith(("\\\\","//")), "请选择本地游戏目录")
            return {"job":self.jobs.submit("open","打开本地游戏库",lambda t:self.open(path,t))}
        self.check()
        require(not self.jobs.busy("open"),"正在重新连接游戏目录，稍后再试")
        i=self.i
        db=i.db
        logic=self.changes
        if action=="quality_display":
            return auto_quality.detect(i.game)
        if action=="quality_plan":
            return auto_quality.plan(i,self.media,d["items"],d.get("display"))
        if action=="rad_intro":
            # This independent flag survives fast closes, delayed UI preference writes
            # and rescans. It records the prompt only, never consent to download.
            if self.media.rad:
                return False
            with db.transaction() as c:
                return c.execute("INSERT OR IGNORE INTO kv VALUES ('system','rad_intro','true',?)",
                                 (now(),)).rowcount==1
        if action=="pref":
            display=d.get("qualityDisplay","")
            auto_quality.override(display)
            prefs=dict(compact=d.get("compact") is True, scale=max(.7,min(1.65,float(d.get("scale",1)))),
                       qualityDisplay=display or "",
                       mode="list" if d.get("mode")=="list" else "grid",
                       motion=d.get("motion") is not False, defaultMovie="std" if d.get("defaultMovie")=="std" else "4k",
                       checker=d.get("checker") if d.get("checker") in ("dark","light") else "pattern",
                       theme="cool" if d.get("theme")=="cool" else "amber",
                       recent=annotations.text_list(d.get("recent",[]),30,64))
            db.put("system","preferences",prefs)
            return True
        if action=="unpin":
            return self.media.unpin(d.get("url"))
        if action=="roads":
            return db.get("system","roads",{})
        if action=="support":
            require(d["group"] in ("sps","screens"),"未知的关联信息")
            return db.support(d["group"])
        if action=="annotate":
            result=annotations.edit(db,d["key"],d.get("patch"))
            self.touch()
            return result
        if action=="discard":
            items=d.get("items",[])
            require(isinstance(items,list) and 0<len(items)<=2500,"请确认要移出的条目")
            with db.transaction() as c:
                reserved=pairing.reserved(db)
                for s in items:
                    key=slot(s["key"],s.get("variant","file"))
                    draft=db.get("draft",key)
                    check_draft(s,draft)
                    require(draft and s.get("sha")==draft["sha256"],"待应用项有变化，请刷新")
                    require(draft["rel"] not in reserved,"该项在退出队列内，请先取消排队")
                    c.execute("DELETE FROM kv WHERE section='draft' AND id=?",(key,))
            self.touch()
            return len(items)
        if action=="pause":
            self.paused=d.get("paused") is True
            db.put("system","queue_paused",self.paused)
            return self.paused
        if action=="unqueue":
            logic.cancel(d["id"])
            self.touch()
            return True
        if action in ("scheme_hide","scheme_restore","scheme_rename"):
            req=d["id"]
            scheme=db.get("scheme",req)
            require(scheme,"方案不存在")
            if action=="scheme_rename":
                name=annotations.string(d["name"],72)
                require(name,"请填写方案名称")
                scheme.update(name=name)
            else:
                scheme.update(hidden=action=="scheme_hide")
            db.put("scheme",req,scheme)
            self.touch()
            return True

        def submit(title,handler,key="",parallel=False):
            return dict(job=self.jobs.submit(action,title,handler,key=key,parallel=parallel))

        if action == "sharing":
            from . import sharing
            return submit("创意分享",lambda t:sharing.handle(self,d,t))
        if action == "plate":
            from . import plate_api
            return submit("车牌设计器",lambda t:plate_api.handle(self,d,t))
        if action in ("dashboard","dashboard_load","dashboard_save","dashboard_export","dashboard_art"):
            from . import dashboard_api
            title,handler={
                "dashboard":("读取仪表盘组件",dashboard_api.read),
                "dashboard_load":("打开仪表盘草稿",dashboard_api.load),
                "dashboard_art":("读取仪表盘原图",dashboard_api.artwork),
                "dashboard_save":("保存仪表盘草稿",dashboard_api.save),
                "dashboard_export":("导出仪表盘组件",dashboard_api.export),
            }[action]
            return submit(title,lambda t:handler(self,d,t))
        if action=="scan":
            return submit("重新扫描游戏素材",lambda t:self.scan(t,d.get("deep") is True),key="scan")
        if action=="gather":
            return submit("读取并匹配多份素材",lambda t:bulk.inspect(i,self.media,d,t))
        if action=="import":
            return submit("读取本地素材",lambda t:self.media.accept(d.get("path"),d.get("kind"),t),parallel=True)
        if action=="play":
            return submit("准备可拖动的视频预览",lambda t:self.preview(d,t),parallel=True,
                          key="play:"+json.dumps(d,sort_keys=True))
        if action=="cache":
            return submit("管理本地预览缓存",lambda t:self.cache_options(d,t))
        if action=="export":
            return submit("导出本地素材",lambda t:exports.export(self,d,t))
        if action=="stage":
            return submit("转换并校验素材",lambda t:self.stage(d["items"],t,d.get("display")))
        if action=="scheme":
            return submit("保存自定义方案",lambda t:self.save_scheme(d,t))
        if action=="review":
            label=annotations.string(d.get("label","应用素材"),90) or "应用素材"
            return submit("检查修改范围",lambda t:logic.review(d["items"],label,t))
        if action=="apply":
            def perform(t):
                plan=logic.authorize(d["id"],d.get("mode","now"),d.get("externalOK"),d.get("left"))
                if plan["mode"]=="after":
                    self.touch()
                    return dict(queued=True,id=plan["id"])
                try:
                    result=logic.apply(plan,t)
                    if plan.get("backupCount"):
                        self.schedule_stock()
                    return result
                finally:
                    self.touch()
            return submit("保存现有版本并应用",perform)
        maps={"map_export":"导出本机映射","map_import":"合并映射与标注","map_read":"核对映射文件",
              "map_undo":"恢复导入前标注","sheet":"提取加载图并生成总览","match":"匹配游戏截图"}
        if action in maps:
            return submit(maps[action],lambda t:self.mapping(action,d,t),parallel=action=="match")
        admin={"verify":"完整复核首次备份","recover":"恢复中断的修改","backup":"建立并校验备份",
               "rad":"配置本地视频工具","stock_import":"核对原版候选"}
        if action in admin:
            return submit(admin[action],lambda t:self.maintain(action,d,t))
        raise ValueError("未识别的操作")

