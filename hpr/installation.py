"""A game install and its local, independently anchored history."""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
import shutil
import sqlite3
import time
import uuid

from . import catalog, discovery
from .snapshot import Snapshot, make_snapshot, GAME_EXE, digest, now
from .stock import Stock
from .store import Database
from .tasks import Task, explain
from .vault import Vault, require, running, read_json, Conflict, RESOURCE


def safe_dir(base: Path, *parts):
    target=base.joinpath(*parts)
    require(target.is_relative_to(base) and target.resolve()==target, "工作区路径不安全")
    target.mkdir(exist_ok=True, parents=True)
    return target


def summary(base):
    if not base:
        return None
    return {**base.seal, "path":str(base.path),"roots":base.meta["roots"]}


def _saved_owner(root, data):
    """Recover a lost primary marker without adopting the next game the user opens."""
    index=data/"index.sqlite3"
    if not index.exists():
        return None
    require(index.resolve()==index and index.is_file() and index.stat().st_nlink==1,
            "无法安全识别现有素材索引")
    conn=sqlite3.connect(index.as_uri()+"?mode=ro",uri=True)
    try:
        records={key:json.loads(raw) for key,raw in conn.execute(
            "SELECT id,data FROM kv WHERE section='system' AND id IN ('installation','anchor')")}
    finally:
        conn.close()
    if records.get("installation"):
        owner=Path(records["installation"])
        require(owner.is_absolute(),"工作区的安装目录记录不完整")
        return owner
    # Before the installation ID was introduced, a sealed archive may be
    # the only remaining proof of which game owns the drafts and queue.
    anchor=records.get("anchor",{}).get("id")
    backups=root/"backup"
    if anchor and backups.is_dir() and backups.resolve()==backups:
        for folder in backups.iterdir():
            if not folder.is_dir() or folder.resolve()!=folder:
                continue
            try:
                prior=Snapshot(folder)
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if not prior.supplement_of and prior.seal["manifest_sha256"]==anchor:
                return prior.game
    raise Conflict("无法确认旧工作区属于哪个安装目录。请先找回 workspace/primary.json 或原接管备份。")


def workspace_path(root: Path, game: Path):
    """Always reuse the same profile for an installation. Do not share its queue."""
    data = safe_dir(root,"workspace")
    primary = data/"primary.json"
    require(primary.resolve()==primary and not primary.is_symlink(), "工作区标识不能重定向")
    if not primary.exists():
        from .vault import save_json
        save_json(primary,dict(game=str(_saved_owner(root,data) or game)))
    if Path(read_json(primary)["game"])==game:
        return data
    token=hashlib.sha256(str(game).casefold().encode("utf-8")).hexdigest()[:24]
    return safe_dir(data,"installs",token)


def check_targets(game, paths):
    # update/ may shadow a particular base asset. Never target its contents.
    from .overrides import inspect as inspect_overrides
    report=inspect_overrides(game)
    require(not report["uncertain"], "无法完整核对 update 目录，请先检查权限、重复路径和文件链接")
    shadow=set(report["files"])
    for rel in paths:
        require(rel.upper() not in shadow, "update 下存在同名素材，读取顺序未确认，未改写 · "+rel)


class Installation:
    def __init__(self, root: Path, game: Path):
        self.root=root.resolve(strict=True)
        self.game=discovery.validate_install(game)
        require(not self.root.is_relative_to(self.game) and not self.game.is_relative_to(self.root/"backup"),
                "请将工具、首次备份与游戏目录分开")
        self.defs = self.root/"RESOURCE_MAP"
        self.data = workspace_path(self.root,self.game)
        self.backups=safe_dir(self.root,"backup")
        index=self.data/"index.sqlite3"
        require(index.resolve()==index and (not index.exists() or index.stat().st_nlink==1),
                "素材索引不能重定向或共享链接")
        self.db=Database(index)
        try:
            with self.db.transaction() as conn:
                owner=self.db.get("system","installation")
                if owner is None:
                    self.db.put_in(conn,"system","installation",str(self.game))
                else:
                    require(Path(owner)==self.game,"当前索引属于其他安装目录，请检查 workspace/primary.json")
            self.stock=Stock(self.defs,self.game)
            self.build=discovery.game_build(self.game)
            self._connect()
        except BaseException:
            self.db.close()
            raise

    def _connect(self, requested=None):
        """Keep an existing pin. On a fresh workspace prefer the earliest matching archive."""
        self.problems=[]
        self.base=self.vault=None
        self.profiles=[]
        self._extra={}
        self._builds={}
        self._missing_receipts=set()
        pinned=self.db.get("system","anchor")
        anchors={}
        for path in sorted(self.backups.iterdir()):
            if not path.is_dir() or path.resolve()!=path:
                continue
            if not (path/"verified.json").is_file():
                self.problems.append(path.name+" · 缺少校验完成标记")
                continue
            try:
                archive=Snapshot(path)
                if archive.game!=self.game:
                    continue
                stamp=archive.seal["manifest_sha256"]
                if archive.supplement_of:
                    self._extra.setdefault(archive.supplement_of,{})[stamp]=archive
                else:
                    self._builds[stamp]=discovery.archive_build(archive)
                    anchors[stamp]=archive
            except Exception as exc:
                self.problems.append(path.name+" · "+explain(exc))
        self.snapshots=sorted(anchors.values(),key=lambda s:(s.seal["started_at"],s.path.name))
        current=digest(self.game/GAME_EXE) if anchors else None
        if requested:
            require(requested in anchors, "新备份未通过复核")
            self.base=anchors[requested]
        elif pinned:
            self.base=anchors.get(pinned["id"])
            if not self.base:
                self.problems.append("已关联的首次备份缺失或损坏。写入已停用，请将备份放回原处。")
        elif self.snapshots:
            self.base=self._matching(current) or self._matching(current, allow_legacy=True) or self.snapshots[0]
        if self.base:
            stamp=self.base.seal["manifest_sha256"]
            self.profiles=list(self._extra.get(stamp,{}).values())
            self.vault=Vault(self.base,self.game,self.data,version_guard=self.check_metadata,
                             supplements=self.profiles)
            # A sealed version takes precedence over observations made later
            # when opening this workspace, including for pre-upgrade pins.
            observed=pinned["build"] if pinned and pinned["id"]==stamp else self.build
            self.reference={**observed,**self._builds[stamp]}
            if not pinned or requested:
                self.db.put("system","anchor",dict(id=stamp,build=self.reference))
            receipts="profile_archives:"+stamp
            known=set(self.db.get("system",receipts,[]))
            found=set(self._extra.get(stamp,{}))
            self._missing_receipts=known-found
            if found-known:
                self.db.put("system",receipts,sorted(known|found))
            if self._missing_receipts:
                self.problems.append("已关联的补充备份缺失或损坏。请将完整的补充备份目录放回 backup 后重新打开工作室。")
        self._update_coverage(current)

    def _matching(self, current, *, allow_legacy=False):
        """A missing Steam build ID cannot authorize switching back to a historical build."""
        for archive in self.snapshots:
            if archive is self.base or archive.files[GAME_EXE]["sha256"]!=current:
                continue
            proof=self._builds[archive.seal["manifest_sha256"]]
            if not allow_legacy and self.build.get("buildid") and not proof.get("buildid"):
                continue
            if all(self.build.get(k)==v for k,v in proof.items()):
                return archive
        return None

    def _refresh_profiles(self):
        self.missing_profiles=(discovery.uncovered_profiles(
            discovery.sources_for(self.game), [self.base,*self.profiles]) if self.base else {})

    def _update_coverage(self, current):
        self.version_changed=self.different(self.build,current)
        self.matching_backup=self._matching(current) if self.version_changed else None
        self._refresh_profiles()

    def different(self, build, current=None):
        if not self.base:
            return False
        return (any(build.get(k)!=self.reference.get(k)
                    for k in ("platform","buildid","ea_version","exe_bytes"))
                or self.base.files[GAME_EXE]["sha256"]!=(current or digest(self.game/GAME_EXE)))

    def update_build(self):
        self.build=discovery.game_build(self.game)
        self._update_coverage(digest(self.game/GAME_EXE) if self.base else None)

    def check_metadata(self):
        require(self.db.get("system","anchor",{}).get("id")==self.base.seal["manifest_sha256"],
                "已关联备份发生切换，请重新打开工作室")
        current=discovery.game_build(self.game)
        for key in ("platform","buildid","ea_version"):
            require(current.get(key)==self.reference.get(key), "检测到游戏版本变化，请先重新检查安装目录并核对版本备份")
        if current.get("state") is not None:
            require(current["state"] in (4,4+64,4+128,4+128+64), "Steam 安装状态正在变化，请稍后再试")

    def check_install(self):
        require(self.base and self.vault, "尚未关联通过校验的接管前版本，请先建立完整备份")
        require(self.db.get("system","anchor",{}).get("id")==self.base.seal["manifest_sha256"],
                "已关联备份发生切换，请重新打开工作室")
        require(self.db.get("system","unsafe")!=self.base.seal["manifest_sha256"],
                "备份复核未通过，已暂停写入")
        require(not self.vault.pending_recovery(),"上次写入未完成，请先在备份管理里恢复")
        self.vault.check_version()
        require(not self._missing_receipts, "补充备份缺失或损坏，请先恢复相应备份目录")
        self._refresh_profiles()
        require(not self.missing_profiles, "发现未备份的存档或配置目录。请退出游戏，在备份管理中补充存档与配置。")

    @staticmethod
    def _verify_set(archives,task):
        total=sum(s.seal["bytes"] for s in archives)
        offset=0
        errors=[]
        for archive in archives:
            def progress(done,_size,phase,name):
                task.update((offset+done)/max(total,1),phase+" · "+name)
            issues=archive.verify(progress=progress,cancel=task.cancelled)
            errors.extend(archive.path.name+" / "+msg for msg in issues)
            offset+=archive.seal["bytes"]
        return errors

    def _record_verified(self,errors):
        stamp=self.base.seal["manifest_sha256"]
        result=dict(id=stamp,when=now(),ok=not errors,
                    count=sum(s.seal["count"] for s in (self.base,*self.profiles)),
                    profiles=sorted(s.seal["manifest_sha256"] for s in self.profiles),
                    errorCount=len(errors), errors=errors[:80])
        self.db.put("system","verified",result)
        return result

    def create(self, task: Task, *, new_version=False):
        require(not running(),"请先退出游戏，再备份安装目录和档案")
        self.update_build()
        require(self.build.get("state") in (None,4), "Steam 安装状态正在变化，请稍后再试")
        supplement=None
        reuse=None
        if self.base:
            require(new_version and not self.vault.pending_recovery(), "已有首次备份，不能重复创建或覆盖")
            if self.version_changed:
                require(not self.db.entries("queue"), "切换接管版本前请取消尚未完成的队列")
                reuse=self.matching_backup
            else:
                require(not self._missing_receipts, "补充备份缺失或损坏，请先恢复相应备份目录")
                require(self.missing_profiles,"游戏版本和存档目录没有变化，首次备份会继续保留")
                require(self.db.get("system","unsafe")!=self.base.seal["manifest_sha256"],
                        "备份复核未通过，已暂停补充备份")
                self.vault.check_version()
                task.update(.003,"复核已有备份与目录")
                def checked(done,total,phase,name):
                    task.update(.004+.59*done/max(1,total),"复核已有备份 · "+name)
                self.vault.check_backups(progress=checked, cancel=task.cancelled)
                supplement=self.base
        else:
            require(not self.db.get("system","anchor"), "请先修复缺失或损坏的首次备份")
        collected=discovery.sources_for(self.game)
        sources=discovery.uncovered_profiles(collected,[self.base,*self.profiles]) if supplement else collected
        offset=.6 if supplement else .01
        task.update(offset,"检查游戏、存档与可用空间")
        name=time.strftime("%Y-%m-%d-%H%M%S")+"-"+uuid.uuid4().hex[:6]
        def before_seal():
            require(set(discovery.sources_for(self.game).values())==set(collected.values()),
                    "存档或配置目录在备份期间发生变化，已停止封存。请重新检查目录后再备份。")
            if supplement:
                self.vault.check_version()
        def seal_guard():
            require(not running(), "游戏在备份期间启动，已停止封存")
            current=discovery.game_build(self.game)
            require(all(current.get(k)==self.build.get(k) for k in
                        ("platform","buildid","ea_version","state","exe_bytes")),
                    "安装版本在备份期间发生变化，已停止封存")
            if self.base:
                require(self.db.get("system","anchor",{}).get("id")==self.base.seal["manifest_sha256"],
                        "已关联备份发生切换，请重新打开工作室")
            task.protect()

        if reuse:
            target=reuse.seal["manifest_sha256"]
            linked=self._extra.get(target,{})
            require(not set(self.db.get("system","profile_archives:"+target,[]))-linked.keys(),
                    "历史版本的补充备份缺失，请先恢复对应目录")
            archives=[reuse,*linked.values()]
            for archive in archives:
                archive.bind_cache(self.data)
            errors=self._verify_set(archives,task)
            require(not errors,"历史版本的备份复核未通过 · "+" ".join(errors[:1]))
            require(digest(self.game/GAME_EXE)==reuse.files[GAME_EXE]["sha256"],
                    "核对期间主程序有变化，请重新扫描")
            before_seal()
            seal_guard()
            result=dict(reuse.seal,reused=True)
        else:
            result=make_snapshot(self.backups/name,sources,
                                 lambda v,n,s,p:task.update(offset+(.945-offset)*v/max(n,1),s+" · "+p),task.cancelled,
                                 before_seal=before_seal, cache_root=self.data, build=self.build,
                                 supplement=supplement, seal_guard=seal_guard)
            target=supplement.seal["manifest_sha256"] if supplement else result["manifest_sha256"]
        with self.db.lock:
            self._connect(target)
            if supplement:
                require(result["manifest_sha256"] in self._extra.get(target,{}),"新增资料备份未通过复核")
            self._record_verified([])
            if self.db.get("system","unsafe")==target:
                self.db.remove("system","unsafe")
        return result

    def verify(self,task: Task):
        require(self.base, "尚无首次备份")
        stamp=self.base.seal["manifest_sha256"]
        try:
            require(not self._missing_receipts,"补充备份缺失，请先恢复相应备份目录")
            errors=self._verify_set([self.base,*self.profiles],task)
        except InterruptedError:
            raise
        except Exception as exc:
            errors=[explain(exc)]
        result=self._record_verified(errors)
        if errors:
            self.db.put("system","unsafe",stamp)
            raise Conflict("备份复核未通过 · "+errors[0])
        if self.db.get("system","unsafe")==stamp:
            self.db.remove("system","unsafe")
        return result

    def verify_stock(self, task: Task):
        """Cache only verdicts bound to build, relative path and content SHA-256."""
        if not self.stock.available or not self.base:
            return {}
        base=self.base
        seal=base.seal["manifest_sha256"]
        cached=self.db.get("system","stock",{})
        rows=[k for k in base.files if RESOURCE.fullmatch(k)]
        # Existing v1.1 workspaces have no verdict for the newly allowed HUD
        # files. An identical game build does not imply an unchanged target set.
        if (cached.get("seal")==seal and cached.get("build")==self.stock.build
                and set(cached.get("files", {}))==set(rows)):
            return cached
        out=dict(seal=seal,build=self.stock.build,files={})
        for i,rel in enumerate(rows):
            task.check()
            task.update((i+1)/len(rows),"比对本机 Steam 清单 · "+Path(rel).name)
            verdict=self.stock.matches(rel,base.path/"game"/rel)
            out["files"][rel]=verdict
        require(base is self.base and self.stock.available,"安装信息有变，已中止比对")
        out.update(matched=sum(v is True for v in out["files"].values()),total=len(rows),when=now())
        self.db.put("system","stock",out)
        return out

    def status(self):
        def describe(archive):
            if not archive:
                return None
            stamp=archive.seal["manifest_sha256"]
            return {**summary(archive),"capturedBuild":dict(self._builds[stamp]),
                    "profileBackups":[summary(b) for b in self._extra.get(stamp,{}).values()]}

        history=self.vault.history() if self.vault else []
        problems=list(self.problems)
        if self.db.damaged_pause():
            problems.append("队列暂停设置损坏，已停止自动应用。请检查待应用内容，再手动恢复队列。")
        problems.extend(j["error"] for j in history if j["state"]=="damaged")
        verified=self.db.get("system","verified")
        if verified and (not self.base or verified.get("id")!=self.base.seal["manifest_sha256"]
                or verified.get("profiles",[])!=sorted(self._extra.get(self.base.seal["manifest_sha256"],{}))):
            verified=None
        if self.version_changed:
            problems.append("安装版本已改变，请复核并重新关联相符的历史备份。" if self.matching_backup else
                            "安装版本已改变，应用前请为此版本建立新备份。")
        elif self.missing_profiles:
            problems.append("发现未备份的存档或配置目录。请退出游戏，在备份管理中补充存档与配置。")
        if self.base and self.db.get("system","unsafe")==self.base.seal["manifest_sha256"]:
            problems.append("备份复核未通过，已暂停写入。")
        return dict(game=str(self.game),build=self.build,backup=describe(self.base),
                    otherBackups=[describe(b) for b in self.snapshots if b!=self.base],
                    problems=list(dict.fromkeys(problems)), versionChanged=self.version_changed,
                    profilesChanged=bool(self.missing_profiles),
                    missingProfiles=[str(path) for path in self.missing_profiles.values()],
                    profileBackups=[summary(b) for b in self.profiles],
                    matchingBackup=describe(self.matching_backup),
                    verified=verified, data=str(self.data),
                    free=shutil.disk_usage(self.data).free,
                    gameFree=shutil.disk_usage(self.game).free,
                    interrupted=[j["id"] for j in history if j["state"] in ("interrupted","committing")],
                    history=history,scan=self.db.get("system","scan",{}))

