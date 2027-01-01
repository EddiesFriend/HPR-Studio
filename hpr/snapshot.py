"""Append-only, independently verified takeover snapshots. No restore side effects."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
from datetime import datetime
from pathlib import Path
from typing import Callable

BLOCK = 4 * 1024 * 1024
GAME_EXE = "NFS11Remastered.exe"
SAVE_PATH = Path("Criterion Games") / "Need for Speed(TM) Hot Pursuit Remastered"


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def readonly(path):
    os.chmod(path, stat.S_IREAD)


def write_once(path: Path, value):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, indent=2, ensure_ascii=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    readonly(path)


def inventory(root: Path, *, stamps=None, unique=False, cancel=None):
    """Optionally collect the filesystem change marker as well as the public inventory.

    Source trees can have legitimate hardlinks. Snapshot copies must be
    independent. A missing change counter never authorizes hash reuse.
    """
    from .catalog import file_version
    files = {}
    folders = []
    def visit(directory: Path):
        attrs = directory.lstat()
        if (not stat.S_ISDIR(attrs.st_mode) or getattr(attrs, "st_file_attributes", 0) & 1024
                or stat.S_ISLNK(attrs.st_mode)):
            raise ValueError(f"拒绝备份目录链接 {directory}")
        folders.append(directory.relative_to(root).as_posix())
        with os.scandir(directory) as entries:
            items = sorted(entries, key=lambda e: os.path.normcase(e.name))
        for item in items:
            if cancel and cancel():
                raise InterruptedError("已取消清点备份文件")
            path = directory / item.name
            s = item.stat(follow_symlinks=False)
            if getattr(s, "st_file_attributes", 0) & 1024 or stat.S_ISLNK(s.st_mode):
                raise ValueError(f"发现重解析点，无法确认真实边界 {path}")
            if stat.S_ISDIR(s.st_mode):
                visit(path)
            elif stat.S_ISREG(s.st_mode):
                rel = path.relative_to(root).as_posix()
                files[rel] = (s.st_size, s.st_mtime_ns, getattr(s, "st_file_attributes", 0))
                if stamps is not None:
                    (size, mtime, identity), marker = file_version(path, settle=True, unique=unique)
                    if (size, mtime) != (s.st_size, str(s.st_mtime_ns)):
                        raise OSError(f"清点时文件有变化 · {path}")
                    stamps[rel] = f"{size}:{mtime}:{identity}:{marker}" if marker else None
            else:
                raise ValueError(f"不支持的文件 {path}")
    visit(root)
    return folders, files


def _selected_inventory(root, selected, *, stamps, cancel):
    """Only inspect planned files. Never walk unrelated directories on the game disk."""
    from .catalog import file_version, mapped_path
    from .vault import CATEGORY, RESOURCE, HASH
    folders = {"."}
    files = {}
    for rel, expected in sorted(selected.items()):
        if cancel():
            raise InterruptedError("已取消清点备份文件")
        if not (RESOURCE.fullmatch(rel) or CATEGORY.fullmatch(rel)) or not HASH.fullmatch(expected):
            raise ValueError("备份目标超出可编辑范围")
        path = mapped_path(root, rel)
        info = path.lstat()
        (size, mtime, identity), marker = file_version(path, settle=True, unique=True)
        if (size, mtime) != (info.st_size, str(info.st_mtime_ns)):
            raise OSError(f"清点时文件有变化 · {rel}")
        stamps[rel] = f"{size}:{mtime}:{identity}:{marker}" if marker else None
        files[rel] = (size, info.st_mtime_ns, getattr(info, "st_file_attributes", 0))
        folders.update(p.as_posix() for p in Path(rel).parents)
    if len({r.casefold() for r in files}) != len(files):
        raise ValueError("备份包含重复路径")
    return sorted(folders, key=os.path.normcase), files


def _unchanged(root, tree, stamps, records, *, unique, cancel, selected=None):
    """Detect changes even to a file verified early in a multi-root operation."""
    after = {}
    current = (inventory(root, stamps=after, unique=unique, cancel=cancel)
               if selected is None else _selected_inventory(root, selected, stamps=after, cancel=cancel))
    if current != tree or stamps != after:
        raise OSError(f"校验期间目录或文件发生变化 · {root}")
    for rel, marker in after.items():
        if not marker:
            if cancel():
                raise InterruptedError("已取消校验")
            if digest(root/rel) != records[rel]["sha256"]:
                raise OSError(f"校验期间文件内容发生变化 · {root / rel}")


def make_snapshot(location: Path, sources: dict[str, Path],
                  progress: Callable = lambda *args: None, cancel: Callable = lambda: False,
                  *, before_seal: Callable = lambda: None, cache_root: Path | None = None,
                  build: dict | None = None, supplement: Snapshot | None = None,
                  seal_guard: Callable = lambda: None,
                  demand: bool = False, assets: dict[str, str] | None = None):
    """Create a new snapshot. A partial snapshot is never promoted, reused or removed."""
    started_at = now()
    location = location.resolve()
    if location.exists():
        raise FileExistsError(f"已有备份，拒绝重复创建 {location}")
    if demand and supplement is not None:
        raise ValueError("不能覆盖已关联的备份")
    if assets is not None:
        if (not assets or not supplement or not supplement.demand or supplement.supplement_of
                or sources != {"game": supplement.game} or location.parent != supplement.path.parent
                or set(map(str.casefold, assets)) & set(map(str.casefold, supplement.files))):
            raise ValueError("按需备份的文件或所属版本不正确")
        supplement.check_seal()
    elif supplement is None:
        if "game" not in sources or not (sources["game"] / GAME_EXE).is_file():
            raise ValueError("安装目录缺少游戏主程序")
    else:
        supplement.check_seal()
        if (not sources or "game" in sources or supplement.supplement_of
                or location.is_relative_to(supplement.path)
                or location.is_relative_to(supplement.game)
                or any(p.resolve().is_relative_to(supplement.game)
                       or p.resolve().is_relative_to(supplement.path)
                       or supplement.game.is_relative_to(p.resolve())
                       or supplement.path.is_relative_to(p.resolve()) for p in sources.values())):
            raise ValueError("补充备份只能包含独立的资料目录")
    if any(not key.isidentifier() or location.is_relative_to(path.resolve())
           or path.resolve().is_relative_to(location) for key, path in sources.items()):
        raise ValueError("备份目录不能与来源重叠")
    original = {key:{} for key in sources}
    copies = {key:{} for key in sources}
    selected = {} if demand else assets
    if demand:
        exe = sources["game"] / GAME_EXE
        proof = dict(sha256=digest(exe), size=exe.stat().st_size)
    trees = {k: (_selected_inventory(root, selected, stamps=original[k], cancel=cancel)
                 if k=="game" and selected is not None else inventory(root, stamps=original[k], cancel=cancel))
             for k, root in sources.items()}
    total = sum(size for _, files in trees.values() for size, _, _ in files.values())
    location.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(location.parent).free < total + 256 * 1024**2:
        raise OSError("备份的剩余空间不足")
    location.mkdir()
    meta = dict(schema=1, label="接管前版本", started_at=started_at, algorithm="SHA-256",
                roots={k: str(v.absolute()) for k, v in sources.items()}, bytes=total,
                count=sum(len(files) for _, files in trees.values()),
                directories={k: dirs for k, (dirs, _) in trees.items()}, files={})
    if build is not None:
        # Bind locally detected version identifiers to the manifest. Never
        # write these into, or reinterpret, a previously sealed manifest.
        meta["game_build"] = {k:build.get(k) for k in
                              ("platform", "appid", "buildid", "ea_version", "exe_bytes")}
    if demand:
        # A version fingerprint is never a restorable copy of the executable.
        meta.update(schema=2, scope="demand", executable=proof, label="按需备份")
    if assets is not None:
        meta.update(schema=2, scope="assets", label="首次修改前的素材",
                    supplement_of=supplement.seal["manifest_sha256"], game_root=str(supplement.game))
    elif supplement is not None:
        meta.update(label="新增存档与配置", supplement_of=supplement.seal["manifest_sha256"],
                    game_root=str(supplement.game))
    done = 0
    for key, root in sources.items():
        dirs, files = trees[key]
        for folder in dirs:
            (location / key / folder).mkdir()
        entries = meta["files"][key] = {}
        for rel, (size, mtime, flags) in files.items():
            src, dst = root / rel, location / key / rel
            sha = hashlib.sha256()
            with src.open("rb") as s, dst.open("xb") as d:
                while data := s.read(BLOCK):
                    if cancel():
                        raise InterruptedError("备份已中止，保留未完成副本")
                    sha.update(data)
                    d.write(data)
                    done += len(data)
                    progress(done, total * 3, "复制", rel)
                d.flush()
                os.fsync(d.fileno())
            shutil.copystat(src, dst)
            if dst.stat().st_size != size or src.stat().st_mtime_ns != mtime:
                raise OSError(f"复制时来源有变动 {src}")
            if assets is not None and sha.hexdigest() != assets[rel]:
                raise OSError(f"备份时目标文件已变化，请重新扫描 · {rel}")
            readonly(dst)
            entries[rel] = dict(size=size, mtime_ns=mtime, attributes=flags, sha256=sha.hexdigest())
    write_once(location / "manifest.json", meta)
    manifest_sha = digest(location / "manifest.json")
    # Independent second read of both sides, including files that were copied early.
    destinations = {}
    for key, root in sources.items():
        dirs, files = trees[key]
        destdirs, destfiles = destinations[key] = inventory(
            location / key, stamps=copies[key], unique=True, cancel=cancel)
        if set(dirs) != set(destdirs) or files.keys() != destfiles.keys():
            raise OSError(f"目录或文件集不一致 {key}")
        for rel, rec in meta["files"][key].items():
            if cancel():
                raise InterruptedError("校验已中止，保留未完成副本")
            if digest(location / key / rel) != rec["sha256"] or digest(root / rel) != rec["sha256"]:
                raise OSError(f"校验失败 {root / rel}")
            done += rec["size"] * 2
            progress(done, total * 3, "复核", rel)
        for directory in reversed(dirs):
            readonly(location / key / directory)
    summary = dict(verified_at=now(), started_at=started_at, label=meta["label"],
                   algorithm=meta["algorithm"], count=meta["count"], bytes=total,
                   manifest_sha256=manifest_sha,
                   method="复制时计算 SHA-256，复制后逐文件重读源和目标，复核完整目录树",
                   sources={k: dict(files=len(v), bytes=sum(r["size"] for r in v.values()),
                                    directories=len(trees[k][0])) for k, v in meta["files"].items()})
    if selected is not None:
        summary["method"]="复制时计算 SHA-256，独立复读源及副本，复核选定文件和备份目录"
    # Re-discovering profile locations may take time. Perform it before the
    # final census, while a concurrent write is still detectable.
    if cancel():
        raise InterruptedError("已中止封存，保留未完成副本")
    before_seal()
    for key, root in sources.items():
        if cancel():
            raise InterruptedError("已中止封存，保留未完成副本")
        records = meta["files"][key]
        _unchanged(root, trees[key], original[key], records, unique=False, cancel=cancel,
                   selected=selected if key=="game" else None)
        _unchanged(location/key, destinations[key], copies[key], records, unique=True, cancel=cancel)
    if demand and digest(exe) != proof["sha256"]:
        raise OSError("备份期间游戏主程序有变化")
    if digest(location / "manifest.json") != manifest_sha:
        raise OSError("校验期间备份清单发生变化")
    if cancel():
        raise InterruptedError("已中止封存，保留未完成副本")
    seal_guard()
    write_once(location / "verified.json", summary)
    readonly(location)
    if cache_root is not None:
        Snapshot(location).bind_cache(cache_root)._remember(copies)
    return summary


class Snapshot:
    def __init__(self, path: Path):
        self.path = path.resolve(strict=True)
        self.seal = json.loads((self.path / "verified.json").read_text(encoding="utf-8"))
        self.check_seal()
        self.meta = json.loads((self.path / "manifest.json").read_text(encoding="utf-8"))
        schema = self.meta.get("schema")
        scope = self.meta.get("scope")
        if ((schema,scope) not in ((1,None),(2,"demand"),(2,"assets"))
                or self.seal["count"] != sum(map(len, self.meta["files"].values()))):
            raise ValueError("接管前备份清单不完整")
        roots = self.meta["roots"]
        self.supplement_of = self.meta.get("supplement_of")
        self.demand = scope == "demand"
        self.asset_batch = scope == "assets"
        self._owners = {}
        if schema == 2:
            from .vault import CATEGORY, RESOURCE, HASH
            if "game" not in roots or set(roots) != set(self.meta["files"]):
                raise ValueError("按需备份清单不完整")
            self.game = Path(roots["game"])
            self.files = dict(self.meta["files"]["game"])
            if self.demand:
                proof = self.meta["executable"]
                if (self.files or self.supplement_of is not None
                        or not HASH.fullmatch(proof["sha256"]) or proof["size"] < 0):
                    raise ValueError("按需备份版本标识无效")
                self.files[GAME_EXE] = proof
            elif (not self.supplement_of or not HASH.fullmatch(self.supplement_of)
                  or len(roots) != 1 or not self.files or self.game != Path(self.meta["game_root"])
                  or any(not (RESOURCE.fullmatch(k) or CATEGORY.fullmatch(k))
                         or not HASH.fullmatch(v["sha256"]) for k,v in self.files.items())):
                raise ValueError("按需备份的文件或所属版本不正确")
        elif self.supplement_of is not None:
            if (not self.supplement_of or not roots or "game" in roots or
                    set(roots) != set(self.meta["files"]) or "game" in self.meta["files"]):
                raise ValueError("补充备份清单不完整")
            self.game = Path(self.meta["game_root"])
            self.files = {}
        else:
            self.game = Path(roots["game"])
            self.files = self.meta["files"]["game"]
        self._cache = None

    def include_assets(self, batches):
        """Join sealed manifests without modifying the immutable anchor or its tree."""
        if not batches:
            return
        names = {k.casefold() for k in self.files}
        for batch in batches:
            current = {k.casefold() for k in batch.files}
            if (not self.demand or not batch.asset_batch or self.game != batch.game
                    or batch.supplement_of != self.seal["manifest_sha256"]
                    or current & names or len(current) != len(batch.files)):
                raise ValueError("按需备份的文件或所属版本不正确")
            names.update(current)
            self._owners.update(dict.fromkeys(batch.files, batch))
            self.files.update(batch.files)

    def asset_path(self, rel):
        return self._owners.get(rel, self).path / "game" / rel

    def check_seal(self):
        marker = self.path / "verified.json"
        manifest = self.path / "manifest.json"
        if (marker.resolve(strict=True) != marker or manifest.resolve(strict=True) != manifest
                or json.loads(marker.read_text(encoding="utf-8")) != self.seal
                or digest(manifest) != self.seal["manifest_sha256"]):
            raise ValueError("接管前备份清单校验不通过")

    def verified_file(self, rel, source="game"):
        if source=="game" and rel in self._owners:
            batch = self._owners[rel]
            batch.check_seal()
            return batch.verified_file(rel)
        if source=="game" and self.demand:
            raise ValueError("该素材尚未建立首次修改前的备份")
        file = self.path / source / rel
        entry = self.meta["files"][source][rel]
        if (file.resolve(strict=True) != file or not file.is_relative_to(self.path / source)
                or file.stat().st_nlink != 1
                or file.stat().st_size != entry["size"] or digest(file) != entry["sha256"]):
            raise OSError(f"接管前备份内容校验失败 {rel}")
        return file

    def bind_cache(self, root: Path):
        """Optionally keep verified file stamps in this installation's private workspace.

        Nothing is added to the snapshot. The cache is disposable and specific
        to the snapshot's original manifest and its actual absolute path.
        """
        data = Path(root).absolute()
        if (data.resolve(strict=True) != data or not data.is_dir() or data.is_relative_to(self.path)
                or data.is_relative_to(self.game)
                or any(data.is_relative_to(Path(path)) for path in self.meta["roots"].values())):
            raise ValueError("校验缓存必须位于独立工作区")
        key = self.seal["manifest_sha256"] + "\n" + os.path.normcase(str(self.path))
        token = hashlib.sha256(key.encode("utf8")).hexdigest()
        self._cache = data / "snapshot-checks" / (token + ".json")
        return self

    @staticmethod
    def _cache_hash(token, stamps):
        raw = json.dumps([1, token, stamps], ensure_ascii=False, sort_keys=True, separators=(",",":"))
        return hashlib.sha256(raw.encode("utf8")).hexdigest()

    def _known(self):
        path = self._cache
        if path is None:
            return {}
        try:
            if path.resolve(strict=True) != path:
                return {}
            info = path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                    info.st_size > 2**20 + self.seal["count"]*2048):
                return {}
            doc = json.loads(path.read_bytes())
            stamps = doc["stamps"]
            if (doc.get("state") != "verified" or not isinstance(stamps, dict)
                    or set(stamps) != set(self.meta["files"])
                    or not all(isinstance(rows, dict) for rows in stamps.values())
                    or doc["sha256"] != self._cache_hash(path.stem, stamps)):
                return {}
            return stamps
        except (OSError, ValueError, TypeError, KeyError, RuntimeError):
            return {}

    def _remember(self, stamps):
        """Publish only after all roots, all hashes and the seal passed verification."""
        path = self._cache
        if path is None:
            return
        from .vault import save_json
        try:
            if path.resolve() != path or path.is_symlink():
                return
            if path.exists() and (not path.is_file() or path.lstat().st_nlink != 1):
                return
            save_json(path, {"state":"verified", "stamps":stamps,
                             "sha256":self._cache_hash(path.stem, stamps)})
        except (OSError, RuntimeError):
            # A read-only or unavailable cache means a full check next time.
            return

    def check_tree(self, progress=lambda *a: None, cancel=lambda: False):
        """Before a commit, hash all files without an exact verified change marker."""
        errors = self._verify(progress, cancel, live=False, previous=self._known())
        if errors:
            raise OSError("接管前备份复核失败 · " + errors[0])

    def verify(self, progress=lambda *a: None, cancel=lambda: False, *, live=False):
        """Explicit verification always re-reads all the bytes, regardless of cache."""
        return self._verify(progress, cancel, live=live, previous={})

    def _verify(self, progress, cancel, *, live, previous):
        self.check_seal()
        errors = []
        done = 0
        stamps = {}
        views = {}
        checked = False
        for key, records in self.meta["files"].items():
            root = Path(self.meta["roots"][key]) if live else self.path / key
            if root.resolve(strict=True) != root:
                raise OSError(f"备份路径异常 · {key}")
            current = stamps[key] = {}
            selected = ({k:v["sha256"] for k,v in records.items()}
                        if live and key=="game" and (self.demand or self.asset_batch) else None)
            dirs, found = tree = (inventory(root, stamps=current, unique=not live, cancel=cancel)
                                 if selected is None else _selected_inventory(root,selected,stamps=current,cancel=cancel))
            views[key] = root, tree
            errors.extend(f"{key}/{n} 新增" for n in found.keys() - records.keys())
            errors.extend(f"{key}/{n} 缺失" for n in records.keys() - found.keys())
            if set(dirs) != set(self.meta["directories"][key]):
                errors.append(f"{key} 目录结构发生变化")
            prior = previous.get(key, {})
            for n, r in records.items():
                if cancel():
                    raise InterruptedError("已取消备份复核")
                done += r["size"]
                if n not in found:
                    continue
                if current[n] and current[n] == prior.get(n) and found[n][0] == r["size"]:
                    continue
                checked = True
                if found[n][0] != r["size"] or digest(root / n) != r["sha256"]:
                    errors.append(f"{key}/{n} 内容变化")
                progress(done, self.meta["bytes"], "对照源文件" if live else "校验备份", n)
        if checked and not errors:
            for key, (root, tree) in views.items():
                _unchanged(root, tree, stamps[key], self.meta["files"][key], unique=not live, cancel=cancel,
                           selected={k:v["sha256"] for k,v in self.meta["files"][key].items()}
                           if live and key=="game" and (self.demand or self.asset_batch) else None)
            self.check_seal()
            if cancel():
                raise InterruptedError("已取消备份复核")
            if not live and stamps != previous:
                self._remember(stamps)
        return errors

