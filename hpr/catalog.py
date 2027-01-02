"""Fingerprint only changed physical files. Scene maps remain independently replaceable JSON."""
from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import stat
import time

from . import decals, loading, video, event_check, overrides
from .snapshot import Snapshot, digest, now
from .stock import Stock
from .store import Database
from .tasks import Task, explain
from .vault import HASH, RESOURCE, DASHBOARD_KEYS, PLATE_KEYS, PALETTE_PATH, read_json, require

FOLDERS = (
    ("DECALLIBRARY", ".bin"),
    ("UI/LOADING", ".bndl"),
    ("UI/MOVIES", ".bik"),
    ("UI/MOVIES_4K", ".bik"),
    ("UI/GROUPS", ".bndl"),
    ("UI/LAYOUTS", ".bndl"),
)
# Dashboard artwork repeats in race-specific groups and in shared layouts.
# Display the scope in the review sheet, history, and custom configurations.
_DASHBOARD_SCENES = {
    "1091104": ("线上武装竞速", "Online Arms Race"),
    "1091124": ("线上最高通缉 · 警察", "Online Most Wanted · Cop"),
    "1091125": ("线上最高通缉 · 车手", "Online Most Wanted · Racer"),
    "204710": ("热力追踪 · 警察", "Hot Pursuit · Cop"),
    "204780": ("热力追踪 · 车手", "Hot Pursuit · Racer"),
    "224740": ("拦截 · 警察", "Interceptor · Cop"),
    "256241": ("线下竞速与对决", "Offline Race & Duel"),
    "590257": ("计时、快速反应与挑战赛", "Time Trial, Rapid Response & Gauntlet"),
    "597558": ("自由驾驶", "Free Drive"),
    "649577": ("线上竞速", "Online Race"),
    "821138": ("拦截 · 车手", "Interceptor · Racer"),
    "792144": ("车手共用表盘", "Shared Racer Dial"),
    "792539": ("警察共用表盘", "Shared Cop Dial"),
    "792252": ("车手车损", "Racer Health"),
    "792513": ("警察车损", "Cop Health"),
}
FILE_SCHEMA = 2
AUXILIARY = re.compile(r"DECALLIBRARY/(?:CAT|ICO)_[A-Z0-9_]+\.BIN", re.I | re.ASCII)
_CHANGE = "_fileChange"


if os.name == "nt":
    import _winapi
    import ctypes
    from ctypes import wintypes as w
    import msvcrt

    class _BasicInfo(ctypes.Structure):
        _fields_ = [("created", ctypes.c_int64), ("accessed", ctypes.c_int64),
                    ("written", ctypes.c_int64), ("changed", ctypes.c_int64), ("flags", w.DWORD)]

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _get_info = _kernel.GetFileInformationByHandleEx
    _get_info.argtypes = (w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD)
    _get_info.restype = w.BOOL
    _volume = _kernel.GetVolumeInformationByHandleW
    _volume.argtypes = (w.HANDLE, w.LPWSTR, w.DWORD, w.LPDWORD, w.LPDWORD, w.LPDWORD, w.LPWSTR, w.DWORD)
    _volume.restype = w.BOOL
    _clock = _kernel.GetSystemTimeAsFileTime
    _clock.argtypes = (w.LPVOID,)
    _clock.restype = None

    def _filetime():
        tick = ctypes.c_int64()
        _clock(ctypes.byref(tick))
        return tick.value

    def _windows_stat(path):
        """Query identity and ChangeTime on one handle, allowing existing readers and writers."""
        # FILE_READ_ATTRIBUTES, all three sharing flags, OPEN_REPARSE_POINT.
        h = _winapi.CreateFile(str(path), 0x80, 7, 0, _winapi.OPEN_EXISTING, 0x00200000, 0)
        try:
            fd = msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            _winapi.CloseHandle(h)
            raise
        try:
            meta = os.fstat(fd)
            info = _BasicInfo()
            fs = ctypes.create_unicode_buffer(32)
            if (_get_info(h, 0, ctypes.byref(info), ctypes.sizeof(info)) and info.changed > 0
                    and _volume(h, None, 0, None, None, None, fs, len(fs))
                    and fs.value in ("NTFS", "ReFS")):
                return meta, info.changed
            return meta, None
        finally:
            os.close(fd)


def _key(meta):
    return meta.st_size, str(meta.st_mtime_ns), str(meta.st_ino)


def stat_key(path: Path) -> tuple[int, str, str]:
    return _key(path.stat())


def file_version(path: Path, *, settle=False, unique=True):
    """Return the legacy identity and an optional filesystem change marker.

    A caller reading an arbitrary user input may permit hardlinks. Indexed
    game resources and cache files always require a unique directory entry.
    """
    if os.name == "nt":
        try:
            meta, changed = _windows_stat(path)
        except OSError:
            # An unavailable counter must never enable reuse on incremental scans.
            meta, changed = path.lstat(), None
        if settle and changed and changed == _filetime():
            # NTFS can coalesce several closes into one clock tick. A freshly
            # written file must cross that tick *before* its bytes are indexed.
            # Normal rescans and browser requests never need this wait.
            for _ in range(20):
                time.sleep(.001)
                if changed != _filetime():
                    break
            else:
                raise OSError("无法确认素材写入时间，请稍后重新扫描")
    else:
        meta = path.lstat()
        changed = meta.st_ctime_ns
    require(_regular(meta, unique=unique), "目录重定向或文件类型不符")
    marker = f"{meta.st_dev:x}:{changed:x}" if changed and meta.st_ino else None
    return _key(meta), marker


def _matches(row, version):
    sid, marker = version
    info = row.get("info")
    return (not row.get("error") and isinstance(info, dict) and _CHANGE in info
            and info[_CHANGE] == marker and sid == (row["size"], row["mtime"], row["identity"])
            and isinstance(row.get("sha256"), str) and bool(HASH.fullmatch(row["sha256"])))


def matches_index(path: Path, row: dict) -> bool:
    """Lightweight check for a current thumbnail. Never a substitute for commit-time SHA-256."""
    try:
        return _matches(row, file_version(path))
    except (OSError, RuntimeError):
        return False


def _regular(meta, *, unique=True):
    return (stat.S_ISREG(meta.st_mode) and (not unique or meta.st_nlink == 1)
            and not getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def mapped_path(game: Path, rel: str) -> Path:
    p = game / rel
    require(p.is_relative_to(game) and _regular(p.lstat()) and p.resolve(strict=True) == p,
            "目录重定向或文件类型不符")
    return p


def identity(rel: str):
    p = Path(rel)
    if rel.upper() == PALETTE_PATH:
        return "extra", "Peak", "file", "aPeak"
    if rel.upper() in PLATE_KEYS:
        key = PLATE_KEYS[rel.upper()]
        return "plate", key[1:], "file", key
    if rel.upper() in DASHBOARD_KEYS:
        key = DASHBOARD_KEYS[rel.upper()]
        return "dashboard", key[1:], "file", key
    if rel.upper().startswith("DECALLIBRARY/"):
        match = re.fullmatch(r"TEX_(\d+)_\d+_DL", p.stem, re.I | re.ASCII)
        if not match:
            return "extra", p.stem, "file", "a"+p.stem
        return "decal", match[1], "file", "d"+match[1]
    if rel.upper().startswith("UI/LOADING/"):
        return "loading", p.stem, "file", "l"+p.stem
    return "video", p.stem, ("4k" if "_4K/" in rel.upper() else "std"), "v"+p.stem


def _dashboard_info(p):
    from . import dashboard
    return {**dashboard.inspect(p), "hud132": True}


def inspect(game, rel, base: Snapshot | None, previous=None, *, deep=False):
    kind, ref, variant, key = identity(rel)
    metadata = (base.files.get(rel) if base else None) or {}
    row = dict(rel=rel, key=key, variant=variant, size=0, mtime="", identity="",
               baseline=metadata.get("sha256", ""), sha256="", info={}, error="")
    try:
        p = mapped_path(game, rel)
        sid, marker = version = file_version(p, settle=True)
        size, stamp, inode = sid
        row.update(size=size, mtime=stamp, identity=inode)
        if (previous and not deep and marker and previous.get("rel") == rel
                and previous["baseline"] == row["baseline"] and _matches(previous, version)):
            if kind == "dashboard" and not previous["info"].get("hud132") and not previous["error"]:
                info = {**previous["info"], **_dashboard_info(p)}
                require(file_version(p) == version, "读取过程中素材被修改，请刷新索引")
                return {**previous,"info":info}, False
            if kind == "loading" and "switchable" not in previous["info"]:
                # Populate the old index once. A manual batch setting must skip
                # custom headers even when their dimensions match a stock mode.
                info = previous["info"]
                can_switch = loading.switchable(info, p)
                require(file_version(p) == version, "读取过程中素材被修改，请刷新索引")
                return {**previous, "info": {**info, "switchable": can_switch}}, False
            return previous, False
        if key == "aPeak":
            info = dict(name="极速提示色表",format="UIColourPalette")
        elif kind in ("extra", "decal"):
            info = decals.inspect(p)
            if kind == "decal":
                require(str(info["resource_ids"]["D"]) == ref, "贴图包名与主图资源号不一致")
        elif kind == "plate":
            from . import plate
            info = plate.validate(p, rel=rel)
        elif kind == "dashboard":
            info = _dashboard_info(p)
        elif kind == "loading":
            info = loading.inspect(p)
            require(info["id"] == ref, "内部加载图与外部文件名不一致")
        else:
            info = video.probe(p)
            info["format"] = info["codec"]
            require(p.suffix.lower() == ".bik" and info["codec"] in ("BIKi","KB2j"), "视频格式不兼容")
        if kind != "extra":
            require(RESOURCE.fullmatch(rel), "文件名不在支持范围")
        row.update(info={**info, _CHANGE: marker}, sha256=digest(p))
        require(file_version(p) == version, "读取过程中素材被修改，请刷新索引")
    except Exception as e:
        row["error"] = explain(e)
        row["sha256"] = ""
        # A damaged but still identifiable regular file can be preserved as
        # evidence and restored, never used as a template for a normal edit.
        if row["baseline"] and row["identity"] and RESOURCE.fullmatch(rel):
            try:
                path = mapped_path(game, rel)
                value = digest(path)
                if file_version(path) == version:
                    row["sha256"] = value
            except (OSError, RuntimeError, ValueError):
                pass
    return row, True


def paths(game: Path, base=None, stock: Stock | None = None):
    seen = {}
    for rel in (*PLATE_KEYS, PALETTE_PATH):
        if (game / rel).is_file():
            seen[rel.casefold()] = rel
    for folder, suffix in FOLDERS:
        root = game / folder
        if not root.exists():
            continue
        require(root.resolve() == root and root.is_dir(), "素材目录重定向，已停止扫描")
        for item in sorted(root.iterdir()):
            if item.suffix.lower() == suffix:
                rel = item.relative_to(game).as_posix()
                if RESOURCE.fullmatch(rel) or AUXILIARY.fullmatch(rel):
                    seen[rel.casefold()] = rel
    # Keep missing files visible. An optional 4K override may have existed
    # only at takeover. A stock installation with its real standard slot
    # should not report a phantom broken video after the override is removed.
    if base:
        present = set(seen)
        for rel in base.files:
            if RESOURCE.fullmatch(rel):
                name = rel.casefold()
                if stock is not None and name not in present and name.startswith("ui/movies_4k/"):
                    standard = "ui/movies/" + name.rsplit("/", 1)[1]
                    if (standard in present and stock.includes(standard) is True
                            and stock.includes(rel) is False):
                        continue
                # Canonical spelling matters for the takeover allow-list.
                seen[name] = rel
    return list(seen.values())


def _ordered(values):
    return list(dict.fromkeys(v for v in values if v))


class Definitions:
    """Read-only factual data. Neither user maps nor file names can set writing privileges."""
    def __init__(self, folder: Path, game: Path | None = None):
        self.decals = read_json(folder / "decals.json")
        reference = read_json(folder / "events.json")
        d = event_check.resolve(game, reference) if game is not None else reference
        self.verification = d.get("verification",{})
        self.events, self.map = d["events"], d["map"]
        before = {row["key"]: row for row in reference["events"]}
        self.reference_events = {
            row["key"] for row in self.events
            if event_check.same_event(before.get(row["key"], {}), row, ignore_position=True)
            and all(reference["raster_ids"].get(i) == d["raster_ids"].get(i)
                    for i in row["loading_ids"])
        }
        self.by_loading = defaultdict(list)
        for event in self.events:
            for num in event["loading_ids"]:
                self.by_loading[num].append(event)
        v = read_json(folder / "videos.json")
        self.videos = v["videos"]
        labels = folder / "variant_names.json"
        names = read_json(labels) if labels.is_file() else {}
        self.variant_names = names.get("videos", {}) if names.get("schema") == 1 else {}
        self.support = {"screens":v["screens"], "sps":v["sps"]}
        self.observations = read_json(folder / "verification.json")
        custom = folder / "loading.json"
        self.loading = read_json(custom) if custom.is_file() else {}

    def describe(self, f, *, variants=None):
        kind, ref, _, key = identity(f["rel"])
        info = f["info"]
        result = dict(key=key, ref=ref, kind=kind, name=ref, name_en="", category="未分类",
                      basis="unidentified", events=[], scenes=[], evidence=[], notes=[], meta={})
        if kind == "loading":
            events = self.by_loading[ref]
            lead = next((e for e in events if e["scene"]=="生涯"), events[0] if events else None)
            result.update(events=[e["key"] for e in events], scenes=_ordered(e["scene"] for e in events),
                          basis="structure" if events else "unidentified", category="赛事加载图",
                          evidence=["CHALLENGEINSTANCES 的加载纹理引用与各入口清单交叉匹配"] if events else [])
            if events and self.verification.get("state")=="fallback":
                result.update(basis="takeover",evidence=["接管时映射，当前内容未核对"])
            if lead:
                result.update(name=lead["name_en"].title(), name_en=lead["name_en"])
            result["name"] = self.loading.get(ref, {}).get("name") or result["name"]
        elif kind == "decal":
            preset = self.decals.get(Path(f["rel"]).name.upper(), {})
            d = {**preset, **info}
            result.update(name=preset.get("name",d.get("name",ref)), name_en=preset.get("name_en", d.get("name_en","")),
                          category=d.get("category","未分类"), scenes=["车库","涂装编辑器"],
                          basis="structure" if info or preset else "unidentified",
                          evidence=["贴图资源名、内部 ID 与分类缩略图索引"] if preset else [],
                          meta={k:d[k] for k in ("category_id","category_en","tab_hint","slot","row","column",
                              "slot_confidence","slot_candidates","slot_source","slot_score","tint_suffix",
                              "slot_match","slot_selected","slot_placed","slot_peer_placement",
                              "special_mask","cat_file","same_artwork","stem","folder","page") if k in d})
            if d.get("slot_confidence") == "grid":
                result.update(basis="grid")
                result["evidence"].append("已与游戏选择页图标对位")
            elif d.get("slot_confidence") == "placed":
                result.update(basis="game")
                result["evidence"].append("已在游戏车辆上放置定位")
        elif key == "aPeak":
            result.update(name="极速提示色表", name_en="Top speed palette", category="驾驶界面", basis="structure")
        elif kind == "plate":
            from .plate import wide_name
            result.update(name="长车牌 · " + wide_name(key) if key != "p1" else "共享车牌",
                          name_en="Wide plate · " + wide_name(key, True) if key != "p1" else "Shared plates", category="车牌",
                          basis="structure" if info else "unidentified", scenes=["车库", "驾驶"])
        elif kind == "dashboard":
            zh, en = _DASHBOARD_SCENES[Path(f["rel"]).stem]
            result.update(name="仪表盘 · " + zh, name_en="Dashboard · " + en, category="仪表盘",
                          basis="structure" if info else "unidentified", scenes=["驾驶", zh])
        elif kind == "video":
            v = self.videos.get(ref, {})
            for prop in ("name","name_en","scenes","screens","basis","category","notes","evidence"):
                if prop in v:
                    result[prop] = v[prop]
            result["meta"] = {k:v[k] for k in ("sps_same_duration_only","sps_signal_comparison","attract_audio","startup_strings") if k in v}
            # The two folders are merged by number. Describing just the first
            # scanned row must not determine the title of the other file.
            names = self.variant_names.get(ref)
            if names:
                result.update(name=names["name"], name_en=names["name_en"])
                result["meta"]["variant_names"] = {
                    variant: entry for variant, entry in names["variants"].items()
                    if variant in ("std", "4k") and HASH.fullmatch(entry.get("sha256", ""))
                    and entry["sha256"] == v.get("variants", {}).get(variant, {}).get("sha256")
                }
                result["notes"] = ["参考样本 · " + note for note in result["notes"]]
        else:
            result.update(name=info.get("name",ref), category="分类与控件", basis="structure" if info else "unidentified")
        obs = self.observations.get("observations", {}).get(key)
        if obs and kind=="loading":
            # A mod can replace the contents of the same challenge slot
            # without changing either its location key or its loading ID.
            confirmed=[e for e in obs.get("confirmedEvents",[])
                       if e in result["events"] and e in self.reference_events]
            if self.verification.get("state")=="fallback" or (obs.get("confirmedEvents") and not confirmed):
                result["historicalObservation"]=obs
                obs=None
            elif confirmed and confirmed != obs["confirmedEvents"]:
                result["historicalObservation"] = obs
                obs = {**obs, "confirmedEvents": confirmed, "summary": " · ".join(
                    e["name_en"] for e in events if e["key"] in confirmed)}
        if (obs and kind == "video" and variants is not None and obs.get("verifiedVariants")
                and variants.isdisjoint(obs["verifiedVariants"])):
            result["historicalObservation"] = obs
            obs = None
        if obs:
            result["observation"] = obs
            result["basis"] = obs["level"]
        family = self.observations.get("families", {}).get(kind)
        if family:
            result["family"] = family
        return result


def scan(db: Database, game: Path, base: Snapshot | None, definitions: Path, task: Task, *, deep=False):
    t0 = time.monotonic()
    game = game.resolve(strict=True)
    task.update(.001, "读取赛事、贴图与菜单关联")
    maps = Definitions(definitions,game)
    last = db.get("system", "scan", {})
    reusable = last.get("game")==str(game) and last.get("schema")==FILE_SCHEMA
    previous = db.physical() if reusable else {}
    files = paths(game, base, Stock(definitions, game))
    variants = defaultdict(set)
    for rel in files:
        kind, _, variant, key = identity(rel)
        if kind == "video":
            variants[key].add(variant)
    rows, assets, seen, changes = [], {}, set(), 0
    def get(rel):
        task.check()
        return inspect(game, rel, base, previous.get(rel), deep=deep)
    with ThreadPoolExecutor(3) as workers:
        for i, (f, changed) in enumerate(workers.map(get, files)):
            task.check()
            rows.append(f)
            changes += int(changed)
            if (f["key"],f["variant"]) in seen:
                raise ValueError("同一编号对应了多个文件，请先检查 " + f["rel"])
            seen.add((f["key"],f["variant"]))
            if f["key"] not in assets:
                assets[f["key"]] = maps.describe(f, variants=variants.get(f["key"]))
            task.update(.03+.91*(i+1)/len(files), f"扫描 {i+1} / {len(files)} · {Path(f['rel']).name}")
    task.update(.96, "更新素材和场景索引")
    task.check()
    report = dict(schema=FILE_SCHEMA, game=str(game), completed=now(), seconds=round(time.monotonic()-t0,3),
                  parsed=sum(not f["error"] for f in rows), errors=sum(bool(f["error"]) for f in rows),
                  files=len(rows), counts=dict(Counter(a["kind"] for a in assets.values())), changed=changes,
                  mapping=maps.verification, overrides=overrides.inspect(game), reused=len(rows)-changes, seal=base.seal["manifest_sha256"] if base else "")
    db.replace_catalog(assets, rows, maps.events, maps.support, report, maps.map)
    return report

