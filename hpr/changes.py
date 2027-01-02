"""Review a concrete set of content hashes before granting write or deferred consent."""
from __future__ import annotations
from pathlib import Path
from threading import RLock
import time
import uuid

from . import catalog, pairing, loading, peak_palette
from .edits import Edits,slot
from .installation import Installation, check_targets
from .snapshot import now, digest
from .tasks import Task, explain
from .store import stamped, check_draft
from .vault import (Change, Conflict, PLATE_KEYS, HOT_PLATE, HASH, read_json, require, running, Busy,
                    DASHBOARD_KEYS, HOT_DASHBOARD, HOT_DASHBOARD_STYLES, check_dashboard_delta)

HOT = {
    "loading":"先离开加载画面。下次进入关联赛事，或在比赛中重新开始后查看。",
    "decal":"退回空白图层，重新选择并放到车身。若同步选择页图标，请退出整个涂装编辑器再进入。已保存的涂装若仍显示旧图，在车库检查后另存到空位再装备。",
    "main":"先进入生涯或车库。回到主菜单后等待轮换到该视频。",
    "online":"先返回主菜单。重新进入线上多人菜单后等待轮换。",
    "career":"先回到主菜单。重新进入生涯地图查看。",
}
COLD="尚未验证运行中替换。请在游戏关闭后应用。"


def policy(asset,variant,*,rel=None,stock=None):
    if asset.get("kind") == "plate" or (rel and rel.upper() in PLATE_KEYS):
        if (asset.get("kind") == "plate" and asset.get("key") == PLATE_KEYS[HOT_PLATE]
                and variant == "file" and rel and rel.upper() == HOT_PLATE
                and stock is not None and stock.build == "10351285" and stock.available):
            return "plate","从车库退到选择阵营页，应用后重新选择 Porsche 959 查看前后长牌。"
        return None,COLD
    if asset.get("kind") == "dashboard" or (rel and rel.upper() in DASHBOARD_KEYS):
        # The library separately suppresses hot actions on unverified installs.
        # Review and application pass the concrete path and live build as well.
        target = next((path for path in HOT_DASHBOARD
                       if DASHBOARD_KEYS[path] == asset.get("key")), None)
        if (asset.get("kind") == "dashboard" and target
                and variant == "file" and (rel is None or rel.upper() == target)
                and (stock is None or stock.build == "10351285")):
            if target == "UI/GROUPS/204710.BNDL":
                return "dashboard","退出赛事，回到警察任务选择界面后应用，再进入同一赛事。实测 Escape to the Beach。"
            return "dashboard","退出赛事，回到生涯地图后应用，再进入同一赛事。实测 Roadsters Reborn。"
        return None,COLD
    direct=asset.get("observation",{})
    family=asset.get("family",{})
    if direct.get("verifiedVariants") and variant not in direct["verifiedVariants"]:
        return None,COLD
    tag=direct.get("hot") or family.get("hot")
    if tag in HOT:
        note=HOT[tag]
        if not direct.get("hot"):
            note+=" 同结构样本已实测，本项未单独验证。"
        return tag,note
    return None,COLD


def last_entries(history,seal):
    """Use the last known committed version even when an external file looks familiar."""
    result={}
    for log in history:
        if log["state"]=="committed" and log.get("seal")==seal:
            for item in log["items"]:
                result.setdefault(item["rel"],(log["id"],item["after"]))
    return result


def external(f, latest):
    expected=latest.get(f["rel"],("",f["baseline"]))[1]
    return bool(expected and f["sha256"] and f["sha256"]!=expected)


def target_name(item):
    # The identity of a loading/movie slot survives a replacement. The
    # recorded description of its reference frame does not.
    key=item["key"]
    return key[1:] if key.startswith(("l","v")) and key[1:].isdecimal() else item["name"]


class Changes:
    def __init__(self, install: Installation, edits: Edits):
        self.i=install
        self.db=install.db
        self.edits=edits
        self._reviews={}
        self._lock=RLock()

    def resolve(self, f, selector, detail=False):
        """Resolve by known asset key only. Never accept a client-supplied path or hash."""
        origin=selector.get("from","draft")
        key=slot(f["key"],f["variant"])
        rel=f["rel"]
        req=f["sha256"]
        vault=self.i.vault
        initial=detail and origin in ("draft","scheme") and self.i.awaiting(f)
        require(vault and HASH.fullmatch(req) and (rel in vault.base.files or initial),
                "当前文件未受首次备份保护")
        require(not f["error"] or origin in ("baseline","stock"),
                "当前文件损坏，请先退出游戏并从通过核验的副本恢复")
        if origin in ("baseline","stock"):
            change=vault.baseline(rel,req)
            if origin=="stock" and self.i.stock.matches(rel,change.source) is not True:
                entry=self.db.get("stock_copy",key)
                require(entry and entry["rel"]==rel, "无此编号的可信原版副本")
                path=self.edits.open(entry,deep=True)
                require(self.i.stock.matches(rel,path) is True,"原版校验不符")
                change=Change(rel,path,req,entry["sha256"])
            return change
        if origin=="history":
            change=vault.previous(selector["id"],rel)
            # Revisiting an older backup is deliberate and reviewed against today's content.
            return Change(rel,change.source,req,change.output,change.mtime)
        if origin=="draft":
            entry=self.db.get("draft",key)
            require(entry,"待应用项已更改，请刷新")
            require(entry["expected"]==req, "编辑后目标已改变。请比较当前版本，重新准备该项。")
        elif origin=="scheme":
            scheme=self.db.get("scheme",selector.get("id",""))
            require(scheme and key in scheme["items"],"方案或该项已不存在")
            entry=scheme["items"][key]
        else:
            raise ValueError("不支持该来源")
        before_first=not entry["baseline"] and entry["expected"]==f["baseline"]
        if initial and origin=="scheme":
            require(entry["expected"]==req, "编辑后目标已改变。请比较当前版本，重新准备该项。")
        require(entry["rel"]==rel and (entry["baseline"]==f["baseline"] or before_first),
                "素材目标或接管版本不同，请重新导入")
        return Change(rel,self.edits.open(entry,deep=detail),req,entry["sha256"])

    def review(self, selectors, label, task, *, replay=False):
        if not isinstance(selectors,list) or not 1<=len(selectors)<=2500:
            raise ValueError("请选择至少一项素材")
        self.i.check_install()
        assets=self.db.assets()
        latest=last_entries(self.i.vault.history(),self.i.base.seal["manifest_sha256"])
        seen=set()
        entries=[]
        dashboard_writes={}
        textures={}
        selected=[]
        revisions={}
        pages=pairing.Pages(self.i,self.edits,assets)
        for n,s in enumerate(selectors):
            task.check()
            if not isinstance(s,dict):
                raise ValueError("请重新选择资源")
            key=s["key"]
            variant=s.get("variant","file")
            ident=slot(key,variant)
            require(ident not in seen, "目标重复，请只选择一个版本")
            seen.add(ident)
            f=self.db.file(key,variant)
            if not replay:
                task.update((n+.25)/len(selectors),"核对目标与版本 · "+Path(f["rel"]).name)
            require(key in assets and assets[key]["kind"]!="extra", "辅助资源只读")
            # Read-only review may see an as-yet unprotected resource. The
            # vault itself still rejects any path without a sealed copy.
            target=(catalog.mapped_path(self.i.game,f["rel"]) if self.i.awaiting(f)
                    else self.i.vault.target(f["rel"]))
            require(digest(target)==f["sha256"], "目标文件已变化，请重新扫描后再比较")
            sel={"from":s.get("from","draft"),"key":key,"variant":variant}
            if sel["from"] in ("history","scheme"):
                sel["id"]=s["id"]
            selected.append(sel)
            if pages.only_history(f,sel):
                require(pages.add(f,sel,None), "未找到该图案的历史图标")
                continue
            change=self.resolve(f,sel,detail=True)
            chosen=None
            if sel["from"]=="draft":
                chosen=self.db.get("draft",ident)
                check_draft(s,chosen)
                require(s.get("sha",change.output)==change.output,"待用素材有变化，请重新选择")
                require(chosen and chosen["sha256"]==change.output,"草稿已变化，请重新检查")
                # Bind the intent as well as the binary. A new picker choice can
                # leave the entire TEX byte-identical to the previous draft.
                revisions[ident]=stamped(chosen)["checksum"]
            if key.startswith("d"):
                if sel["from"]=="scheme":
                    chosen=self.db.get("scheme",sel["id"])["items"][ident]
                pages.add(f,sel,change,entry=chosen)
            if change.output==change.expected:
                continue
            require(change.source.is_file() and digest(change.source)==change.output, "目标版本文件已损坏")
            if not replay and key.startswith("l"):
                # UI-only metadata. Never alter persisted consent/replay records.
                try:
                    surface=loading.inspect(change.source)
                except ValueError:
                    # A sealed original or undo file may use a third-party layout.
                    # Missing display metadata must not block a verified restore.
                    if sel["from"] not in ("baseline","history","stock"):
                        raise
                else:
                    textures[key]={k:surface[k] for k in ("width","height","format","capacity")}
            changed_styles = set()
            if key in PLATE_KEYS.values():
                from . import plate
                plate.validate(change.source, target, rel=f["rel"])
                if f["baseline"] and f["baseline"] not in (change.expected, change.output):
                    plate.validate(change.source, self.i.base.verified_file(f["rel"]), rel=f["rel"])
            if f["rel"].upper() in DASHBOARD_KEYS:
                # Reject out-of-scope changes before offering confirmation or
                # putting anything in the exit queue. The vault checks again.
                changed_styles = check_dashboard_delta(change.source, target, f["rel"])
                dashboard_writes[f["rel"]] = change.source
                require(not changed_styles or self.i.stock.build == "10351285",
                        "该游戏版本尚未验证仪表盘文字和配色修改")
                if f["baseline"] and f["baseline"] not in (change.expected, change.output):
                    check_dashboard_delta(change.source, self.i.base.verified_file(f["rel"]), f["rel"])
            mode,instruction=policy(assets[key],variant,rel=f["rel"],stock=self.i.stock)
            if changed_styles and (f["rel"].upper() not in HOT_DASHBOARD_STYLES
                                   or any(key.startswith("hud") for key in changed_styles)):
                mode,instruction=None,COLD
            if f["error"]:
                mode,instruction=None,"目标解析失败，仅支持退出游戏后从受信任副本恢复。"
            elif not self.i.stock.available:
                mode,instruction=None,"此游戏版本未验证运行中替换。请在游戏关闭后应用。"
            entries.append(dict(**sel, name=assets[key]["name"],rel=f["rel"],before=f["sha256"],
                                after=change.output,beforeSize=f["size"],afterSize=change.source.stat().st_size,
                                external=bool(f["error"]) or external(f,latest),hot=mode,instruction=instruction))
        paired=pages.finish(task,lambda row:external(row,latest))
        entries.extend(paired)
        if not entries:
            require(not replay,"目标版本已变化，请重新检查")
            raise ValueError("选中的内容已在使用，无需写入")
        palette = peak_palette.compile_plan(self.i.game, dashboard_writes, self.i.base)
        pins = {}
        if palette:
            raw, pins, colours = palette
            rel = peak_palette.PATH
            row = self.db.file(peak_palette.KEY, "file")
            require(row["rel"] == rel and row["sha256"] == pins[rel] and self.i.stock.build == "10351285",
                    "界面色表已变化，请重新扫描核对")
            for e in entries:
                if e["rel"] in dashboard_writes:
                    e.update(hot=None, instruction="自定义极速色请退出游戏后应用")
            value, candidate = pairing._pin(self.edits, raw)
            if row["sha256"] != value:
                pins.pop(rel)
                side = dict(key=peak_palette.KEY,variant="file",name="极速提示色表",rel=rel,
                            before=row["sha256"],after=value,beforeSize=row["size"],afterSize=len(raw),
                            external=external(row,latest),hot=None,instruction=COLD,colours=colours,
                            **{"from":"palette"})
                if colours:
                    entries.insert(0,side)
                else:
                    entries.append(side)
        active={(e["key"],e["variant"]) for e in entries if e["from"] not in ("icons","palette")}
        active.update((key,"file") for e in paired for key in e["owners"])
        written={e["rel"] for e in entries}
        dependencies=pages.dependencies(active,written)
        check_targets(self.i.game,written.union(dependencies))
        if self.i.base.demand:
            rows=self.db.physical()
            unprotected=[rows[r]["size"] for r in written.union(dependencies) if self.i.awaiting(rows[r])]
        else:
            unprotected=[]
        active_ids={slot(*ref) for ref in active}
        review=dict(id=uuid.uuid4().hex,when=now(),created=time.time(),label=label,items=entries,
                    skipped=len(selectors)-len(active),backupCount=len(unprotected),backupBytes=sum(unprotected),
                    seal=self.i.base.seal["manifest_sha256"],running=running(),canHot=all(e["hot"] for e in entries),
                    external=any(e["external"] for e in entries),dependencies=dependencies,
                    draftRevisions={k:v for k,v in revisions.items() if k in active_ids})
        if palette:
            review["palettePins"] = pins
        if paired or dependencies or palette:
            review["selected"]=[s for s in selected if (s["key"],s["variant"]) in active]
        if replay:
            return review
        with self._lock:
            self._reviews={k:v for k,v in self._reviews.items() if time.time()-v["created"]<1800}
            self._reviews[review["id"]]=review
        # Keep the approval and replay rows byte-for-byte comparable with
        # previously authorized queues, including mixed batches with icons.
        return {**review,"items":[{**row,"name":target_name(row),
                **({"texture":textures[row["key"]]} if row["key"] in textures else {})} for row in entries]}

    def page_preview(self,tid,key,icon):
        with self._lock:
            review=self._reviews.get(tid)
            require(review and 0<=time.time()-review["created"]<1800,"确认已失效，请重新检查")
            row=next((v for v in review["items"] if v["from"]=="icons" and v["key"]==key
                      and icon in v["iconIds"]),None)
            require(row,"本次未包含该选择页图标")
            return pairing.blob(self.edits,row["after"])

    def _check_drafts(self,plan):
        selected=plan.get("selected",plan["items"])
        expected={slot(s["key"],s["variant"]) for s in selected if s["from"]=="draft"}
        revisions=plan.get("draftRevisions",{})
        require(expected==set(revisions),"待应用版本记录不完整，请取消排队并重新确认")
        for ident,revision in revisions.items():
            draft=self.db.get("draft",ident)
            require(draft and stamped(draft)["checksum"]==revision,"待应用项或图标设置已变化，请重新确认")

    def authorize(self,tid,mode,external_ok,scene_left):
        # Check and reserve the exact revisions without racing a discard.
        with self._lock,self.db.lock:
            review=self._reviews.get(tid)
            require(review and 0<=time.time()-review["created"]<1800,"确认已失效，请重新检查目标")
            require(mode in ("now","live","after"),"应用方式无效")
            require(not review["external"] or external_ok is True,"检测到外部修改，请核对版本并确认保留副本")
            if mode=="live":
                require(review["canHot"] and scene_left is True,"请确认已经离开相关场景，或改为退出后应用")
            if mode=="now":
                require(not running(), "游戏仍在运行，请选择退出后应用")
            self._check_drafts(review)
            require(pairing.paths(review).isdisjoint(pairing.reserved(self.db)),
                    "目标或关联文件已在队列内，请先取消先前的任务")
            plan={**review,"mode":mode,"authorized":now(),"state":"waiting"}
            self._reviews.pop(tid)
            if mode=="after":
                self.db.put("queue",tid,stamped(plan))
            return plan

    def refresh(self,rels):
        values=[]
        for rel in rels:
            row,_=catalog.inspect(self.i.game,rel,self.i.base,deep=True)
            values.append(row)
        with self.db.transaction() as c:
            self.db.put_files(c,values)
        return values

    @staticmethod
    def _approval(plan):
        # A blocked queue may record an error after the filesystem commit.
        # Its selected versions and exact draft revisions must not change.
        return stamped({k:v for k,v in plan.items() if k not in ("state","error")})["checksum"]

    @staticmethod
    def _matches_job(plan,job):
        context=job.get("context",{})
        return (context.get("review")==plan["id"] and context.get("mode")==plan["mode"]
                and context.get("authorized")==plan["authorized"] and job.get("seal")==plan["seal"]
                and ("approval" not in context or context["approval"]==Changes._approval(plan))
                and [(x["rel"],x["before"],x["after"],x.get("iconIds",[])) for x in plan["items"]]
                ==[(x["rel"],x["before"],x["after"],x.get("icon_ids",[])) for x in job["items"]])

    def _check_record(self,plan):
        queued=plan["mode"]=="after"
        section="queue" if queued else "finishing"
        other="finishing" if queued else "queue"
        saved=self.db.get(section,plan["id"])
        require(saved==stamped(plan) and not self.db.get(other,plan["id"])
                and (not queued or not self.db.damaged_pause()),
                "应用记录已变化或损坏，已停止自动处理。请核对队列、草稿和修改历史。")

    def _finish(self,plan,job):
        require(self._matches_job(plan,job),"写入内容与对账记录不符，已保留草稿和历史")
        self.refresh([item["rel"] for item in job["items"]])
        with self.db.transaction() as c:
            self._check_record(plan)
            # Never discard an unrelated or newer draft during scheme/history
            # application, nor during reconciliation after an interrupted commit.
            for ident,revision in plan.get("draftRevisions",{}).items():
                draft=self.db.get("draft",ident)
                if draft and stamped(draft)["checksum"]==revision:
                    c.execute("DELETE FROM kv WHERE section='draft' AND id=?",(ident,))
            section="queue" if plan["mode"]=="after" else "finishing"
            c.execute("DELETE FROM kv WHERE section=? AND id=?",(section,plan["id"]))
        return dict(id=job["id"], count=len(job["items"]), hot=job["hot"],
                    instructions=list(dict.fromkeys(x["instruction"] for x in plan["items"])) if job["hot"] else [])

    def apply(self, plan, task: Task):
        self.i.check_install()
        live=plan["mode"]=="live"
        require(plan["seal"]==self.i.base.seal["manifest_sha256"], "首次备份已变化，请重新检查目标")
        assets=self.db.assets()
        changes=[]
        self._check_drafts(plan)
        targets=pairing.paths(plan)
        check_targets(self.i.game,targets)
        if peak_palette.PATH in targets:
            # A changed config is a conflict even if the external version no longer parses.
            expected = next((row["before"] for row in plan["items"] if row["rel"] == peak_palette.PATH),
                            plan.get("palettePins", {}).get(peak_palette.PATH))
            require(digest(catalog.mapped_path(self.i.game, peak_palette.PATH)) == expected,
                    "界面色表已变化，请重新扫描核对")
        if plan.get("selected") or plan.get("dependencies") or any(x["from"] in ("icons","palette") for x in plan["items"]):
            # Recompile from selected owners, not a client-provided page path.
            verified=self.review(plan.get("selected"),plan["label"],task,replay=True)
            def current_names(items):
                # Only the built-in h1 name changed between 1.2.0 and 1.2.1.
                return [{**row,"name":"仪表盘 · 线上武装竞速"} if row.get("key")=="h1"
                        and row.get("name")=="仪表盘 · 线上军备竞赛" else row for row in items]
            require(current_names(verified["items"])==current_names(plan["items"]) and
                    all(verified.get(k)==plan.get(k) for k in ("dependencies","draftRevisions","palettePins")),
                    "图案或关联图标已变化，请重新确认")
        if self.i.base.demand:
            # Do not trust submitted paths. Re-resolve queued items by key
            # before allocating a new backup, even for a single selection.
            expected=dict(plan.get("dependencies",{}))
            for item in plan["items"]:
                f=self.db.file(item["key"],item["variant"])
                require(f["rel"]==item["rel"] and f["sha256"]==item["before"],"文件版本有变，已停止应用")
                expected[f["rel"]]=item["before"]
            self.i.protect_targets(expected,task)
        for n,item in enumerate(plan["items"]):
            task.check()
            task.update(.09*(n+1)/len(plan["items"]), "复核确认过的目标 · "+target_name(item))
            f=self.db.file(item["key"],item["variant"])
            require(f["rel"]==item["rel"] and f["sha256"]==item["before"],"文件版本有变，已停止应用")
            if item["from"]=="palette":
                require(not live and item["key"]==peak_palette.KEY and f["rel"]==peak_palette.PATH,
                        "极速色表同步需要退出游戏")
                changes.append(Change(f["rel"],pairing.blob(self.edits,item["after"]),item["before"],item["after"]))
                continue
            if item["from"]=="icons":
                require(not live or (item["hot"]=="picker" and self.i.stock.available),
                        "本安装版本未验证选择页热替换")
                changes.append(Change(f["rel"],pairing.blob(self.edits,item["after"]),item["before"],
                                      item["after"],item.get("mtime"),tuple(item["iconIds"])))
                continue
            if live:
                tag,_=policy(assets[item["key"]],item["variant"],rel=f["rel"],stock=self.i.stock)
                require(tag and tag==item["hot"] and self.i.stock.available,"该版本请在游戏关闭后应用")
            ch=self.resolve(f,item)
            require(ch.output==item["after"] and ch.expected==item["before"],"候选文件或草稿发生变化，请重新检查")
            changes.append(ch)
        pins = peak_palette.check_commit(self.i.vault,changes,live)
        require(pins == plan.get("palettePins",{}), "色表或关联场景有变化，请重新检查")
        def check_links():
            check_targets(self.i.game,targets)
            for rel,expected in plan.get("dependencies",{}).items():
                require(digest(self.i.vault.target(rel))==expected,"关联文件在提交期间发生变化 · "+rel)

        def progress(percent,detail):
            # The vault can still roll back at 100% before sealing the job.
            # Recheck after potentially slow validation and after installation.
            boundary=round(percent,8)
            if (boundary>=.70 and task.cancellable) or boundary>=1:
                self._check_record(plan)
                check_links()
            if boundary>=.70 and task.cancellable:
                task.protect()
            task.update(.31+.64*percent if plan.get("backupCount") else .09+.86*percent,detail)
        if plan["mode"]!="after":
            self.db.put("finishing",plan["id"],stamped(plan))
        try:
            self._check_record(plan)
            job=self.i.vault.commit(changes,plan["label"],lambda r,p,b:self.edits.validate(r,p,b,task),
                hot=live,progress=progress,cancel=task.cancelled,
                context=dict(review=plan["id"],authorized=plan["authorized"],mode=plan["mode"],
                             approval=self._approval(plan),
                             sources=[{k:x[k] for k in ("from","key","variant","owners") if k in x}
                                      for x in plan["items"]]))
        except BaseException:
            if plan["mode"]!="after":
                with self.db.transaction() as c:
                    if self.db.get("finishing",plan["id"])==stamped(plan):
                        c.execute("DELETE FROM kv WHERE section='finishing' AND id=?",(plan["id"],))
            raise
        task.update(.96,"刷新当前版本与历史记录")
        try:
            return self._finish(plan,job)
        except Exception as err:
            raise Conflict("游戏文件已写入并复核，索引更新中断。请重启工作室以完成对账，勿重复提交。") from err

    def cancel(self,tid):
        with self._lock:
            plan=self.db.get("queue",tid)
            require(plan and plan["state"]!="applying","这项任务已经开始，请在任务列表中查看进度")
            self.db.remove("queue",tid)

    def drain(self, tid, task: Task):
        with self._lock,self.db.transaction() as c:
            plan=self.db.get("queue",tid)
            if not plan or plan["state"]!="waiting" or running() or self.db.get("system","queue_paused"):
                return None
            plan=stamped({**plan,"state":"applying"})
            self.db.put_in(c,"queue",tid,plan)
        try:
            return self.apply(plan,task)
        except BaseException as exc:
            with self.db.transaction() as c:
                if self.db.get("queue",tid)==plan:
                    self.db.put_in(c,"queue",tid,stamped({**plan,"state":"blocked","error":explain(exc)}))
            raise

    def reconcile(self):
        """On restart never replay a committed batch or silently retry a partially applied one."""
        if not self.i.vault:
            return
        committed={j.get("context",{}).get("review"):j for j in self.i.vault.history() if j["state"]=="committed"}
        finishing=self.db.entries("finishing")
        queued=self.db.entries("queue")
        warning="对账记录与写入历史不符，已停止自动处理。请核对当前素材和草稿。"
        for tid,plan in finishing.items():
            if not plan["items"] or tid in queued:
                self.i.problems.append(plan.get("error") or warning)
            elif tid not in committed:
                if not self.i.vault.pending_recovery():
                    with self.db.transaction() as c:
                        if self.db.get("finishing",tid)==plan:
                            c.execute("DELETE FROM kv WHERE section='finishing' AND id=?",(tid,))
            else:
                try:
                    self._finish(plan,committed[tid])
                except (Conflict,OSError,ValueError) as err:
                    self.i.problems.append(warning+" · "+explain(err))
        for tid,plan in queued.items():
            if not plan["items"]:
                continue
            if tid in finishing:
                reason=warning
            elif tid in committed:
                try:
                    self._finish(plan,committed[tid])
                    continue
                except (Conflict,OSError,ValueError) as err:
                    reason=warning+" · "+explain(err)
            elif plan["state"]=="applying":
                reason="上次操作中断，请检查历史记录后重新确认"
            else:
                continue
            with self.db.transaction() as c:
                if self.db.get("queue",tid)==plan:
                    self.db.put_in(c,"queue",tid,stamped({**plan,"state":"blocked","error":reason}))

