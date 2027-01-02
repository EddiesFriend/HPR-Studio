"""File transactions for supported cosmetic asset families.

An immutable baseline guards every target. Each write has a separately verified
before-image and a durable plan. Recovery refuses to overwrite third-party changes.
"""
from __future__ import annotations
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import uuid

import psutil

from .snapshot import GAME_EXE, Snapshot, digest, now, write_once, readonly

# Shared pages are never generic replaceable resources. Their delta is
# authorized separately, by exact icon ID, even for historical restores.
CATEGORY = re.compile(r"DECALLIBRARY/CAT_\d+_\d+_UI\.BIN", re.I | re.ASCII)
# Slot numbers are persisted in drafts and schemes. Keep the order stable and
# never derive this allow-list from disk contents or editable mapping files.
DASHBOARD_PATHS = (
    *(f"UI/GROUPS/{n}.BNDL" for n in (
        1091104, 1091124, 1091125, 204710, 204780, 224740, 256241, 590257, 597558, 649577, 821138)),
    *(f"UI/LAYOUTS/{n}.BNDL" for n in (792144, 792539, 792252, 792513)),
)
DASHBOARD_KEYS = {rel: f"h{i}" for i, rel in enumerate(DASHBOARD_PATHS, 1)}
# Only these files have been observed reloading on re-entry from a career menu.
HOT_DASHBOARD = frozenset(("UI/GROUPS/256241.BNDL", "UI/GROUPS/204710.BNDL"))
# Re-entry verified independently for local layouts and readouts on this pair.
HOT_DASHBOARD_STYLES = frozenset(("UI/GROUPS/256241.BNDL", "UI/GROUPS/204710.BNDL"))
PALETTE_PATH = "UI/UICONFIG.BNDL"
# Only this model reloaded both plates after returning to Garage > Select Faction.
HOT_PLATE = "VEHICLES/VEH_1111341_MS.BIN"
PLATE_PATH = "VEHICLES/VEHICLETEX.BIN"
PLATE_KEYS = {PLATE_PATH:"p1", **{
    f"VEHICLES/VEH_{n}_MS.BIN": f"p{i}" for i, n in enumerate((
        1065149, 1065267, 1111099, 1111287, 1111341, 1111395, 1111494, 1111611,
        1111618, 1111785, 380630, 380673, 380888, 529537, 745251, 745296), 2)}}
RESOURCE = re.compile(
    r"(?:DECALLIBRARY/TEX_\d+_\d+_DL\.BIN|UI/LOADING/\d+\.BNDL|UI/MOVIES(?:_4K)?/\d+\.BIK|"
    + "|".join(map(re.escape, (*DASHBOARD_PATHS, *PLATE_KEYS, PALETTE_PATH))) + ")",
    flags=re.I | re.ASCII,
)
HASH = re.compile("[a-f0-9]{64}", re.ASCII)


class Conflict(RuntimeError):
    """The user or another program changed a guarded file."""


class Busy(RuntimeError):
    """A writer or game has the file open."""


def running():
    return any((p.info["name"] or "").lower() == GAME_EXE.lower()
               for p in psutil.process_iter(["name"]))


def save_json(path: Path, value):
    """Replace one of our own mutable metadata files, never a game file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with tmp.open("x", encoding="utf8", newline="\n") as f:
            json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf8"))


def require(condition, message):
    if not condition:
        raise Conflict(message)


def _check_access(target: Path):
    """Probe with zero sharing, without changing existing handles or file contents."""
    if os.name == "nt":
        from ctypes import wintypes as w
        dll = ctypes.WinDLL("kernel32", use_last_error=True)
        fn = dll.CreateFileW
        fn.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
        fn.restype = w.HANDLE
        handle = fn(str(target), 0x80000000 | 0x10000, 0, None, 3, 0x80, None)
        if handle == ctypes.c_void_p(-1).value:
            code = ctypes.get_last_error()
            if code in (32, 33):
                raise Busy(f"资源正被占用，请先离开相关画面或退出游戏 · {target.name}")
            raise PermissionError(f"无法独占读取和替换 {target.name}（Windows {code}）")
        dll.CloseHandle(w.HANDLE(handle))
    else:
        with target.open("rb"):
            pass
    if not os.access(target, os.W_OK):
        raise PermissionError(f"资源为只读，未修改 · {target.name}")


@contextmanager
def _deny_writes(path: Path, *, allow_rename=True):
    """Hold a read handle during final verification without displacing other readers."""
    if os.name != "nt":
        yield
        return
    from ctypes import wintypes as w
    dll = ctypes.WinDLL("kernel32", use_last_error=True)
    fn = dll.CreateFileW
    fn.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    fn.restype = w.HANDLE
    # FILE_SHARE_READ | FILE_SHARE_DELETE lets our same-volume rename finish
    # while preventing in-place edits between the final read and the swap.
    handle = fn(str(path), 0x80000000, 0x5 if allow_rename else 0x1, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        code = ctypes.get_last_error()
        raise Busy(f"文件可能正在写入，已暂停 · {path.name}（Windows {code}）")
    try:
        yield
    finally:
        dll.CloseHandle(w.HANDLE(handle))


def _copy_verified(src, dst, expected):
    with src.open("rb") as source, dst.open("xb") as dest:
        shutil.copyfileobj(source, dest, 4 * 1024**2)
        dest.flush()
        os.fsync(dest.fileno())
    require(digest(dst) == expected, f"复制后校验失败 · {src.name}")


def _file_id(path):
    """The same-volume rename must preserve the identity of our staged file."""
    info = path.lstat()
    require(path.is_file() and info.st_nlink == 1 and info.st_ino
            and not getattr(info, "st_file_attributes", 0) & 1024
            and not path.is_symlink() and path.resolve(strict=True) == path,
            f"文件标识异常，已停止 · {path.name}")
    return f"{info.st_dev}:{info.st_ino}"


def immutable_copy(src, dst, expected):
    if dst.exists():
        require(digest(dst) == expected, f"历史副本损坏 · {dst.name}")
        return
    temp = dst.with_name(uuid.uuid4().hex + ".part")
    try:
        _copy_verified(src, temp, expected)
        temp.rename(dst)
        readonly(dst)
    finally:
        temp.unlink(missing_ok=True)


@dataclass(frozen=True)
class Change:
    rel: str
    source: Path
    expected: str       # hash known at review time
    output: str         # approved output, never re-baselined on application
    mtime: int | None = None
    icon_ids: tuple[int, ...] = ()


def check_dashboard_delta(source, current, rel):
    """Reject losing unrelated content, including on a full baseline restore."""
    from . import dashboard
    try:
        changed = set()
        dashboard.validate(source, current, rel=rel, changed_styles=changed)
        return changed
    except ValueError as exc:
        raise Conflict("仪表盘包内还有其他改动或结构异常，已停止替换。请保留文件副本，检查其他模组后重新扫描。"
                       + " · " + Path(rel).name) from exc


class Vault:
    def __init__(self, snapshot: Snapshot, game: Path, data: Path, *, version_guard=None,
                 supplements=()):
        self.base = snapshot
        self.version_guard = version_guard
        self.game = game.resolve(strict=True)
        require(not snapshot.supplement_of and self.game == snapshot.game.resolve(strict=True),
                "备份与当前游戏安装目录不对应")
        self.root = data.resolve()
        require(not self.root.is_relative_to(self.game) and not self.root.is_relative_to(snapshot.path),
                "工作区不得位于安装目录或首次备份内")
        self.logs = self.root / "transactions"
        self.objects = self.root / "before"
        for path in (self.logs, self.objects):
            path.mkdir(parents=True, exist_ok=True)
            require(path.resolve() == path and not path.is_symlink(), "工作目录不能重定向")
        self.base.bind_cache(self.root)
        self.supplements = tuple(supplements)
        for extra in self.supplements:
            require(extra.supplement_of == snapshot.seal["manifest_sha256"] and extra.game == self.game,
                    "补充备份与当前接管版本不对应")
            extra.bind_cache(self.root)
        self.mutex = threading.Lock()

    def check_backups(self, progress=lambda *a: None, cancel=lambda: False):
        """Verify the anchor and every sealed profile and asset batch."""
        archives = (self.base, *self.supplements)
        total = sum(s.seal["bytes"] for s in archives)
        offset = 0
        for archive in archives:
            archive.check_tree(
                lambda n, _total, phase, name:progress(offset+n,total,phase,name), cancel)
            offset += archive.seal["bytes"]

    @contextmanager
    def _exclusive(self):
        if not self.mutex.acquire(blocking=False):
            raise Busy("另一批资源正在提交")
        try:
            with (self.root/"commit.lock").open("a+b") as lock:
                if os.name == "nt":
                    import msvcrt
                    lock.seek(0)
                    try:
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    except OSError as ex:
                        raise Busy("另一个实例正在处理游戏文件") from ex
                yield
        finally:
            self.mutex.release()

    def target(self, rel):
        require((RESOURCE.fullmatch(rel) or CATEGORY.fullmatch(rel)) and rel in self.base.files, f"非已备案的素材路径 · {rel}")
        path = self.game / rel
        s = path.lstat()
        require(path.is_file() and not path.is_symlink() and s.st_nlink == 1
                and not getattr(s, "st_file_attributes", 0) & 1024
                and path.resolve(strict=True) == path, f"拒绝处理重定向或多链接资源 · {rel}")
        return path

    def check_version(self):
        if self.version_guard:
            self.version_guard()
        self.base.check_seal()
        exe = self.game / GAME_EXE
        ref = self.base.files[GAME_EXE]
        require(exe.stat().st_size == ref["size"] and digest(exe) == ref["sha256"],
                "游戏主程序版本已改变，已暂停写入。请重新扫描并为此安装版本建立新的独立备份。")

    def journal(self, tid):
        require(re.fullmatch("[a-f0-9]{32}", tid), "交易编号无效")
        return self.logs / (tid + ".json")

    @staticmethod
    def _plan_digest(job):
        # Mutable status and completion timestamps are not part of the write set.
        data = {k:job[k] for k in ("id","seal","armed","order","started_at","label","hot","context")}
        fixed = ("rel","before","after","mtime_before","size_before","size_after")
        if job["armed"]:
            fixed += ("stage_id",)
        data["items"] = [{k:item[k] for k in (fixed + (("icon_ids",) if "icon_ids" in item else ()))}
                         for item in job["items"]]
        return hashlib.sha256(json.dumps(data,sort_keys=True,allow_nan=False).encode("utf8")).hexdigest()

    def _read_job(self, tid):
        path = self.journal(tid)
        require(path.resolve(strict=True) == path, "交易记录不能重定向")
        try:
            doc = read_json(path)
            require(doc["id"] == tid and type(doc["armed"]) is bool and doc["items"]
                    and doc["state"] in ("committing","committed","rolled_back","interrupted")
                    and self._plan_digest(doc) == doc["plan_sha256"], "交易内容校验失败")
            return doc
        except (KeyError, TypeError, ValueError, RecursionError) as err:
            raise Conflict("交易记录不完整，请检查 " + path.name) from err

    def history(self):
        records = []
        for path in self.logs.glob("*.json"):
            try:
                records.append(self._read_job(path.stem))
            except (Conflict, OSError):
                records.append(dict(id=path.stem, order=0, label="损坏的写入记录", state="damaged",
                                    items=[], started_at="", hot=False, context={},
                                    error=f"写入记录校验不通过 · {path.name}，已暂停写入，请检查磁盘或恢复本地记录。"))
        return sorted(records, key=lambda j: j["order"], reverse=True)

    def pending_recovery(self):
        return [j for j in self.history() if j["state"] in ("committing", "interrupted", "damaged")]

    def baseline(self, rel, expected):
        self.target(rel)
        rec = self.base.files[rel]
        return Change(rel, self.base.verified_file(rel), expected, rec["sha256"], rec["mtime_ns"])

    def previous(self, tid, rel):
        log = self._read_job(tid)
        require(log["state"] == "committed", "只能撤销已完成的修改")
        require(log.get("seal") == self.base.seal["manifest_sha256"], "记录属于另一个接管版本")
        item = next((i for i in log["items"] if i["rel"] == rel), None)
        require(item and HASH.fullmatch(item["before"]), "该历史版本不存在")
        self.target(rel)
        return Change(rel, self.previous_path(rel,item["before"]), item["after"], item["before"], item["mtime_before"],
                      tuple(item.get("icon_ids", ())))

    def previous_path(self, rel, value):
        # For a demand snapshot the first preimage *is* the sealed asset.
        # Never point history at a live file or create a second large BIK.
        if self.base.demand and self.base.files.get(rel,{}).get("sha256")==value:
            return self.base.asset_path(rel)
        return self.objects / value

    @staticmethod
    def _stage(target, tid):
        return target.with_name("." + target.name + ".hpr-" + tid + ".tmp")

    @staticmethod
    def _install(staged, path, expected, new_hash):
        staged_id = _file_id(staged)
        current_id = _file_id(path)
        _check_access(staged)
        _check_access(path)
        with _deny_writes(staged):
            require(digest(staged) == new_hash, f"临时文件已改变 · {staged.name}")
            # NTFS requires all destination handles closed at MoveFileEx.
            # Release ours only after both identities and all bytes check out.
            with _deny_writes(path):
                require(digest(path) == expected, f"提交前资源发生变化 · {path.name}")
                require(staged_id == _file_id(staged) and current_id == _file_id(path),
                        f"提交前文件发生切换 · {path.name}")
            os.replace(staged, path)
            require(_file_id(path) == staged_id and digest(path) == new_hash, f"写入后复核失败 · {path.name}")

    def _rollback(self, job):
        errors = []
        for item in reversed(job["items"]):
            try:
                path = self.target(item["rel"])
                stage = self._stage(path, job["id"])
                # A pending forward stage belongs to a target we have not
                # replaced. A third party may independently have installed
                # even the exact same candidate. Never undo that change.
                if stage.exists() or stage.is_symlink():
                    sid = _file_id(stage)
                    staged_hash = digest(stage)
                    require(staged_hash in (item["before"], item["after"])
                            and (staged_hash == item["before"] or
                                 not item.get("stage_id") or sid == item["stage_id"]),
                            f"临时文件已改变，保留待复查 · {stage.name}")
                    stage.unlink()
                    if staged_hash == item["after"]:
                        continue
                if not job.get("armed"):
                    continue
                current = digest(path)
                if current == item["before"]:
                    continue
                require(current == item["after"] and item.get("stage_id") == _file_id(path),
                        f"有外部修改，未覆盖 · {path.name}")
                backup = self.previous_path(item["rel"],item["before"])
                require(HASH.fullmatch(item["before"]) and digest(backup) == item["before"],
                        f"回滚副本不可用 · {path.name}")
                _copy_verified(backup, stage, item["before"])
                os.utime(stage, ns=(item["mtime_before"], item["mtime_before"]))
                self._install(stage, path, current, item["before"])
            except Exception as ex:
                errors.append(str(ex))
        job.update(state="interrupted" if errors else "rolled_back", errors=errors, finished_at=now())
        save_json(self.journal(job["id"]), job)
        if errors:
            raise Conflict("部分文件需要复查，保留了修改前的副本。" + " · ".join(errors))

    def recover(self, tid):
        with self._exclusive():
            if running():
                raise Busy("请先退出游戏再恢复中断的修改")
            job = self._read_job(tid)
            require(job["id"] == tid and job["state"] in ("committing", "interrupted"), "没有中断任务")
            self.check_version()
            require(job.get("seal") == self.base.seal["manifest_sha256"], "中断的修改不属于当前接管版本")
            self._rollback(job)
            return job

    def commit(self, changes: list[Change], label: str, validator, *, hot=False,
               progress=lambda p, s: None, cancel=lambda: False, context=None):
        """All expensive parsing/conversion occurs outside the commit window."""
        import time
        with self._exclusive():
            require(changes and len(changes) == len({c.rel.lower() for c in changes}),
                    "请选择不同的有效资源")
            require(not self.pending_recovery(), "存在未完成的写入，请先在备份管理中恢复")
            if not hot and running():
                raise Busy("游戏仍在运行，请退出游戏或使用延迟应用")
            self.check_version()
            tid = uuid.uuid4().hex
            self.check_backups(
                lambda done,total,phase,rel:progress(.10 * done / max(total,1), phase+" · "+rel),
                cancel)
            job = dict(id=tid, label=label, state="committing", started_at=now(), order=time.time_ns(),
                       seal=self.base.seal["manifest_sha256"], armed=False,
                       hot=hot, items=[], context=context or {})
            space_game = space_data = 0
            for i, c in enumerate(changes):
                if cancel():
                    raise InterruptedError("已取消准备，尚未提交")
                target = self.target(c.rel)
                _check_access(target)
                require(HASH.fullmatch(c.output) and HASH.fullmatch(c.expected), "缺少文件校验值")
                require(digest(target) == c.expected, f"目标已被其他程序修改，请刷新并复核 · {target.name}")
                require(c.source.is_file() and digest(c.source) == c.output, f"候选文件已改变 · {c.rel}")
                base = self.base.verified_file(c.rel)
                trusted = c.output == self.base.files[c.rel]["sha256"]
                if CATEGORY.fullmatch(c.rel):
                    from . import category_icon
                    require(isinstance(c.icon_ids, tuple) and c.icon_ids, "缺少授权的选择页图标")
                    category_icon.validate(c.source, target, icon_ids=c.icon_ids)
                else:
                    require(not c.icon_ids, "仅分类包可携带图标范围")
                    if c.rel.upper() == PALETTE_PATH:
                        from .peak_palette import parse
                        from .stock import _EXE_SHA256
                        require(not hot and self.base.files[GAME_EXE]["sha256"] == _EXE_SHA256,
                                "独立色表需要退出游戏并使用已验证的版本")
                        for source in (base, target, c.source):
                            parse(source)
                    elif c.rel.upper() in PLATE_KEYS:
                        from . import plate
                        if hot:
                            from .stock import _EXE_SHA256
                            require(c.rel.upper() == HOT_PLATE
                                    and self.base.files[GAME_EXE]["sha256"] == _EXE_SHA256,
                                    "车牌修改需要先退出游戏")
                        plate.validate(c.source, target, rel=c.rel)
                        if not trusted:
                            plate.validate(c.source, base, rel=c.rel)
                    elif c.rel.upper() in DASHBOARD_KEYS:
                        from .stock import _EXE_SHA256
                        if hot:
                            require(c.rel.upper() in HOT_DASHBOARD
                                    and self.base.files[GAME_EXE]["sha256"] == _EXE_SHA256,
                                    "该版本请在游戏关闭后应用")
                        # A trusted earlier file can still discard newly added HUD
                        # resources. Verify both sides, never just the candidate.
                        changed_styles = set()
                        if not trusted:
                            from . import dashboard
                            dashboard.validate(c.source, base, rel=c.rel, changed_styles=changed_styles)
                        if c.expected != self.base.files[c.rel]["sha256"]:
                            changed_styles = check_dashboard_delta(c.source, target, c.rel)
                        if changed_styles:
                            require(self.base.files[GAME_EXE]["sha256"] == _EXE_SHA256,
                                    "该游戏版本尚未验证仪表盘文字和配色修改")
                            require(not hot or (c.rel.upper() in HOT_DASHBOARD_STYLES
                                                and not any(key.startswith("hud") for key in changed_styles)),
                                    "此场景的仪表盘文字和配色请退出游戏后应用")
                    elif not trusted:
                        validator(c.rel, c.source, base)
                meta = target.stat()
                if c.output != c.expected:
                    space_game += c.source.stat().st_size
                    if self.previous_path(c.rel,c.expected).parent==self.objects:
                        space_data += meta.st_size
                    job["items"].append(dict(rel=c.rel, before=c.expected, after=c.output,
                                            mtime_before=meta.st_mtime_ns, mtime_after=c.mtime,
                                            size_before=meta.st_size, size_after=c.source.stat().st_size))
                    if c.icon_ids:
                        job["items"][-1]["icon_ids"] = list(c.icon_ids)
                progress(.10 + (i+1)/len(changes)*.26, f"核对版本与备份 · {target.name}")
            if not job["items"]:
                raise ValueError("所选文件与当前版本完全相同，无需写入")
            from .peak_palette import check_commit
            bound = check_commit(self, changes, hot)
            reserve = 64*1024**2
            same_disk = self.root.stat().st_dev==self.game.stat().st_dev
            needed = space_game + (space_data if same_disk else 0) + max(i["size_before"] for i in job["items"]) + reserve
            require(shutil.disk_usage(self.root).free >= space_data+reserve
                    and shutil.disk_usage(self.game).free >= needed, "可用空间不足，未对游戏进行修改")
            for item in job["items"]:
                dest=self.previous_path(item["rel"],item["before"])
                if dest.parent==self.objects:
                    immutable_copy(self.target(item["rel"]),dest,item["before"])
                else:
                    require(self.base.verified_file(item["rel"])==dest, "首次修改前的素材副本损坏")
            path = self.journal(tid)
            job["plan_sha256"] = self._plan_digest(job)
            save_json(path, job)  # durable intent *before* creating any file in the game tree
            staged = []
            try:
                entries = {c.rel: c for c in changes}
                for i, item in enumerate(job["items"]):
                    if cancel():
                        raise InterruptedError("已取消应用")
                    c = entries[item["rel"]]
                    target = self.target(c.rel)
                    stage = self._stage(target, tid)
                    require(not stage.exists(), "意外的临时文件冲突")
                    staged.append(stage)
                    _copy_verified(c.source, stage, c.output)
                    item["stage_id"] = _file_id(stage)
                    if c.mtime is not None:
                        os.utime(stage, ns=(c.mtime, c.mtime))
                    progress(.4+.3*(i+1)/len(job["items"]), f"准备就绪 · {target.name}")
                self.check_version()
                if not hot and running():
                    raise Busy("游戏刚刚启动，已暂停写入")
                if cancel():
                    raise InterruptedError("已取消应用")
                # Read-only palette dependencies include unprotected files. Keep
                # the exact versions stable without copying unrelated UI groups.
                for rel, value in bound.items():
                    require(digest(self.game/rel) == value, "颜色依赖在提交前已改变")
                job["armed"] = True
                job["plan_sha256"] = self._plan_digest(job)
                save_json(path, job)  # persist identity of every eligible file before the first move
                for i, (item, stage) in enumerate(zip(job["items"], staged)):
                    target = self.target(item["rel"])
                    require(_file_id(stage) == item["stage_id"], f"临时文件已切换 · {target.name}")
                    self._install(stage, target, item["before"], item["after"])
                    item["mtime_after"] = target.stat().st_mtime_ns
                    progress(.7+.3*(i+1)/len(staged), f"写入并复核 · {target.name}")
                # A different program can edit an early item while later files
                # are being installed. Hold the entire set stable through the
                # durable completion marker, including against atomic renames.
                with ExitStack() as guards:
                    for rel, value in bound.items():
                        guards.enter_context(_deny_writes(self.game/rel, allow_rename=False))
                        require(digest(self.game/rel) == value, "颜色依赖在提交期间已改变")
                    for item in job["items"]:
                        target = self.target(item["rel"])
                        guards.enter_context(_deny_writes(target, allow_rename=False))
                        require(_file_id(target) == item["stage_id"] and digest(target) == item["after"],
                                f"整批复核时发现其他修改 · {target.name}")
                    self.check_version()
                    job.update(state="committed", finished_at=now())
                    save_json(path, job)
                return job
            except BaseException as exc:
                job.update(error=str(exc))
                self._rollback(job)
                raise

