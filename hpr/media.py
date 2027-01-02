"""Only decoded, size-bounded previews or locally generated MP4s can be served."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from hashlib import sha256
import math
import os
from pathlib import Path
import secrets
import threading
import uuid

from PIL import Image

from . import video, loading, decals
from .cache import Cache
from .catalog import file_version, stat_key
from .images import read_image
from .snapshot import digest
from .store import Database
from .tasks import Task
from .vault import HASH, require, read_json, Conflict

IMAGE_TYPES = {".jpg",".jpeg",".png",".webp",".bmp",".tif",".tiff",".dds",".tga",".gif"}
VIDEO_TYPES = {".bik",".bk2",".mp4",".mov",".m4v",".avi",".mkv",".webm",".wmv",".mpg",".mpeg",".mts",".ts"}
INPUTS = {"picture":IMAGE_TYPES, "video":VIDEO_TYPES, "decal":{".bin"}, "loading":{".bndl"}}


@contextmanager
def _read_only(path: Path):
    """Keep one read-share handle live while separate decoders open the source."""
    if os.name != "nt":
        yield
        return
    import _winapi
    try:
        # FILE_SHARE_READ only. Block writes and rename through every alias.
        handle = _winapi.CreateFile(str(path), _winapi.GENERIC_READ, 1, 0, _winapi.OPEN_EXISTING,
                                    0x00200000, 0)  # FILE_FLAG_OPEN_REPARSE_POINT
    except PermissionError as exc:
        raise Conflict("素材正在写入或不可读，请稍后重试") from exc
    try:
        require(path.resolve(strict=True) == path, "素材路径已重定向，请重新选择")
        yield
    finally:
        _winapi.CloseHandle(handle)


def local_file(value, allowed) -> Path:
    if not isinstance(value, str) or not value or len(value)>32000 or "\0" in value:
        raise ValueError("请选择有效的本地文件")
    raw = Path(value)
    # Never silently fetch a URL or an SMB path as part of a preview.
    if not raw.is_absolute() or str(raw).startswith(("\\\\","//")) or ":" in str(raw)[2:]:
        raise ValueError("请使用本地磁盘中的文件")
    p = raw.resolve(strict=True)
    if not p.is_file() or p.suffix.lower() not in allowed or str(p).startswith(("\\\\","//")):
        raise ValueError("此文件类型不受支持")
    return p


@dataclass(frozen=True)
class Input:
    path: Path
    kind: str
    identity: tuple
    sha256: str
    info: dict
    marker: str | None = None

    def check(self, deep=False) -> Path:
        sid, marker = file_version(self.path, unique=False)
        require(sid==self.identity and (not self.marker or marker==self.marker)
                and (not deep or digest(self.path)==self.sha256),
                "源文件已改变，请重新导入")
        return self.path


class Media:
    """A short-lived, random token grants access only to one prepared output."""
    def __init__(self, root: Path, data: Path, db: Database | None = None):
        self.root, self.data = root, data
        self.work = data/"temp"
        self.cache = data/"thumbnails"
        self.movies = data/"proxies"
        self.rad = None
        for p in (self.cache, self.work, self.movies):
            p.mkdir(parents=True, exist_ok=True)
            require(p.resolve()==p, "请将工作区放在本地独立目录")
        self._lock = threading.RLock()
        self._renders = [threading.Lock() for _ in range(64)]
        self._readers = threading.BoundedSemaphore(4)
        self._rad_readers = threading.BoundedSemaphore(2)
        self._tokens = {}
        self._inputs = {}
        self._inspecting = {}
        self._checked_posters = {}
        self._checked_sources = {}
        self.cache_manager = Cache(data, db, self._protected) if db is not None else None
        self._covers = {}
        self._cover_times = {}
        self._timed_keys = {}
        library = root/"RESOURCE_MAP/videos.json"
        if library.exists():
            for num, v in read_json(library).get("videos",{}).items():
                if not isinstance(v,dict) or not num.isdecimal():
                    continue
                for variant, report in v.get("variants",{}).items():
                    if variant not in ("std","4k") or not isinstance(report,dict):
                        continue
                    key, seed = report.get("sha256"), report.get("cover_sha256")
                    if not isinstance(key,str) or not HASH.fullmatch(key):
                        continue
                    # The public package has no game images. Use the measured time
                    # only for identical bytes, never for a same-name replacement.
                    pos, duration = report.get("cover_second"), report.get("duration")
                    if (type(pos) in (float,int) and type(duration) in (float,int)
                            and 0 <= pos < duration < 1e9 and math.isfinite(pos)):
                        self._cover_times[key] = float(pos)
                        if not math.isclose(pos, min(2.2,duration*.34), abs_tol=1e-6):
                            stamp = key + "@" + float(pos).hex()
                            self._timed_keys[key] = sha256(stamp.encode("ascii")).hexdigest()
                    p = root / "evidence/video/covers" / variant / (num+".jpg")
                    if isinstance(seed,str) and HASH.fullmatch(seed) and p.is_file():
                        self._covers[key] = (p, seed)

    def _protected(self):
        """Snapshot only. Do not hold the media lock during disk or cache I/O."""
        with self._lock:
            return ({path for path, _ in self._tokens.values()} |
                    {item.path for item in self._inputs.values()} | set(self._inspecting.values()))

    def clear(self):
        with self._lock:
            self._tokens.clear()
            self._inputs.clear()
            self._checked_posters.clear()
            self._checked_sources.clear()

    def _verify_source(self, path, expected, stop):
        """Called under _read_only. Always hash a new user import in full."""
        version = file_version(path, settle=True, unique=False)
        reusable = os.name == "nt" and version[1]
        if reusable and expected:
            with self._lock:
                if self._checked_sources.get(path) == (version, expected):
                    return version, expected
        key = video._media_digest(path, stop)
        require((expected is None or key == expected)
                and file_version(path, unique=False) == version, "素材已改变，请重新扫描或导入")
        if reusable:
            with self._lock:
                if len(self._checked_sources) >= 2048 and path not in self._checked_sources:
                    del self._checked_sources[next(iter(self._checked_sources))]
                self._checked_sources[path] = version, key
        return version, key

    def ticket(self, path: Path):
        known = self.cache_manager and self.cache_manager.touch(path)
        require(path.parent in (self.cache, self.movies) and path.resolve(strict=True)==path
                and path.is_file() and path.suffix in (".jpg",".png",".mp4",".webp"), "请重新生成预览")
        version = file_version(path, settle=True)
        if known:
            require(self.cache_manager.matches(path, version), "预览内容已改变，请重新生成")
        token = secrets.token_urlsafe(24)
        with self._lock:
            if len(self._tokens) >= 4096:
                del self._tokens[next(iter(self._tokens))]
            self._tokens[token]=(path, version)
        return "media/"+token

    def unpin(self, url: str):
        if not isinstance(url,str) or not url.startswith("media/"):
            return False
        with self._lock:
            return self._tokens.pop(url[6:],None) is not None

    def file(self, token: str):
        with self._lock:
            ref = self._tokens.get(token)
        if not ref:
            raise FileNotFoundError("预览已失效")
        p, sid = ref
        if self.cache_manager:
            self.cache_manager.touch(p)
        if p.resolve(strict=True)!=p or file_version(p)!=sid:
            raise FileNotFoundError("预览已改变")
        return p

    def source(self, token: str):
        with self._lock:
            s = self._inputs.get(token)
        if not s:
            raise ValueError("导入凭据已过期，请重新选择文件")
        if self.cache_manager:
            self.cache_manager.touch(s.path)
        s.check()
        return s

    @contextmanager
    def scoped_picture(self, path: Path, sha: str, info: dict, task: Task):
        """Hold a checked, decoded package picture only through the current job.

        No thumbnail or persistent edit token is needed for this job. Keep the
        temporary token separate in lifetime from the user's import history.
        """
        require(path.parent == self.work and path.suffix == ".png"
                and path.resolve(strict=True) == path and HASH.fullmatch(sha),
                "分享图片路径有误")
        with _read_only(path):
            (sid, marker), key = self._verify_source(path, sha, task.cancelled)
            item = Input(path, "picture", sid, key, dict(info), marker)
            token = secrets.token_urlsafe(24)
            with self._lock:
                self._inputs[token] = item
            try:
                yield token
            finally:
                with self._lock:
                    self._inputs.pop(token, None)
                    self._checked_sources.pop(path, None)

    def accept(self, value: str, kind: str, task: Task):
        if kind not in INPUTS:
            raise ValueError("无法识别的素材类型")
        p = local_file(value, INPUTS[kind])
        if self.cache_manager and p.parent in (self.cache, self.movies):
            # A user can select an earlier preview as input. Protect it even
            # before the potentially long validation has issued a token.
            token = uuid.uuid4().hex
            with self._lock:
                self._inspecting[token] = p
            try:
                self.cache_manager.touch(p)
                return self._accept(p, kind, task)
            finally:
                with self._lock:
                    self._inspecting.pop(token, None)
        return self._accept(p, kind, task)

    def _accept(self, p: Path, kind: str, task: Task):
        with _read_only(p):
            return self._read_input(p, kind, task)

    def _read_input(self, p: Path, kind: str, task: Task):
        task.update(.05, "检查素材")
        task.check()
        (sid, marker), key = self._verify_source(p, None, task.cancelled)
        task.check()
        if kind=="video":
            info = video.probe(p)
            if p.suffix.lower() in (".bik",".bk2") and info["codec"] not in ("BIKi","KB2j"):
                raise ValueError("不兼容的 Bink 文件")
        elif kind=="decal":
            info = decals.inspect(p)
            require(info["kind"]=="TEX", "只能导入完整的 TEX 图案包")
        elif kind=="loading":
            info = loading.inspect(p)
        else:
            img = read_image(p)
            info = dict(width=img.width,height=img.height,format=p.suffix[1:].upper())
        task.update(.27, "生成导入预览")
        task.check()
        candidate = Input(p, kind, sid, key, info, marker)
        thumb = self.poster(kind, p, key, 1920 if kind!="video" else 960,
                            picture=img if kind=="picture" else None, stop=task.cancelled)
        candidate.check()
        token = secrets.token_urlsafe(24)
        task.check()
        url = self.ticket(thumb)
        with self._lock:
            if len(self._inputs)>=256:
                del self._inputs[next(iter(self._inputs))]
            self._inputs[token]=candidate
        return dict(id=token,name=p.name,kind=kind,info=info,bytes=sid[0],url=url)

    def _remember_poster(self, path, identity):
        with self._lock:
            if len(self._checked_posters) >= 4096 and path not in self._checked_posters:
                del self._checked_posters[next(iter(self._checked_posters))]
            self._checked_posters[path] = identity

    def _valid_poster(self, path, width):
        """Validate existing cache data once per file identity, never the user's input."""
        try:
            identity = file_version(path, settle=True)
            with self._lock:
                if identity[1] and self._checked_posters.get(path) == identity:
                    return True
            png = path.suffix == ".png"
            tail = b"IEND\xae\x42\x60\x82" if png else b"\xff\xd9"
            if identity[0][0] <= len(tail):
                return False
            with path.open("rb") as stream:
                stream.seek(-len(tail), os.SEEK_END)
                if stream.read() != tail:
                    return False
                stream.seek(0)
                with Image.open(stream, formats=("PNG" if png else "JPEG",)) as pic:
                    if pic.width > width or pic.height > (width if png else width*3):
                        return False
                    pic.load()
            if file_version(path) != identity:
                return False
            self._remember_poster(path, identity)
            return True
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            return False

    def poster(self, kind: str, path: Path, sha: str, width: int, *, role="", picture=None, stop=None, fonts=None):
        """Cache by bytes, never by file modification time alone."""
        proof = kind=="loading" and width in (2048, 2560, 3840)
        require(isinstance(width,int) and (96<=width<=2560 or proof or (kind=='picture' and width==32768)) and HASH.fullmatch(sha), "预览参数错误")
        require(kind in {"video","picture","decal","loading","extra","dashboard","plate"} and
                (role=="" or kind=="decal" and role in ("D","I","M")), "预览通道无效")
        # The full viewer must not introduce a second lossy encode after BC1.
        # Small gallery thumbnails keep their existing JPEG cache.
        lossless = proof or kind in {"extra","decal","picture","dashboard","plate"}
        suffix = ".png" if lossless else ".jpg"
        identity = self._timed_keys.get(sha,sha) if kind=="video" else sha
        if kind == "dashboard":
            identity = sha256(("dashboard-v131-"+sha+(fonts.stamp if fonts else "")).encode("ascii")).hexdigest()
        dest = self.cache/f"{kind}-{role}{identity}-{width}-2{suffix}"
        def checkpoint():
            if stop and stop():
                raise InterruptedError("预览已取消")
        checkpoint()
        with self._renders[int(sha[:2],16)%len(self._renders)]:
            with self._readers, ExitStack() as held:
                checkpoint()
                if self.cache_manager:
                    dest, hit = held.enter_context(self.cache_manager.destination(
                        dest, lambda candidate: self._valid_poster(candidate, width)))
                else:
                    require(dest.resolve()==dest, "缩略图缓存路径不安全")
                    hit = dest.is_file() and self._valid_poster(dest, width)
                if hit:
                    checkpoint()
                    return dest
                checkpoint()
                # A predecoded picture was checked and pinned by _read_input.
                # Every file-based render must bind actual bytes to the cache key.
                source = None
                if kind != "picture" or picture is None:
                    held.enter_context(_read_only(path))
                    source, _ = self._verify_source(path, sha, stop)
                if kind=="video":
                    seeded = self._covers.get(sha)
                    pic = None
                    if seeded and width<=720 and seeded[0].is_file():
                        with _read_only(seeded[0]):
                            if digest(seeded[0]) == seeded[1]:
                                with Image.open(seeded[0]) as im:
                                    pic = im.convert("RGB")
                    if pic is None:
                        with self._rad_readers:
                            timing = {"at":self._cover_times[sha]} if sha in self._cover_times else {}
                            pic = video.thumbnail(path, width, rad=self.rad, work=self.work, cancelled=stop, **timing)
                elif kind=="plate":
                    from . import plate
                    pic = plate.preview(path)
                elif kind=="dashboard":
                    from . import dashboard
                    pic = dashboard.preview(path, fonts=fonts) if fonts else dashboard.preview(path)
                elif kind=="loading":
                    pic = loading.preview(path, width=width)
                elif kind=="picture":
                    pic = picture if picture is not None else read_image(path)
                elif role:
                    pic = decals.raster(path, role)
                else:
                    pic = decals.preview(path, width)
                if kind=='picture' and width==32768:
                    # Full-size colour-managed source for the dashboard. No resampling.
                    pass
                elif kind in ("video","loading"):
                    pic.thumbnail((width,width*3), Image.Resampling.LANCZOS)
                else:
                    pic.thumbnail((width,width), Image.Resampling.LANCZOS, reducing_gap=2.0)
                temporary = self.cache / (uuid.uuid4().hex+".part")
                try:
                    with temporary.open("xb") as stream:
                        if lossless:
                            pic.save(stream, format="PNG", compress_level=2)
                        else:
                            pic.convert("RGB").save(stream, format="JPEG", quality=94, subsampling=0)
                    identity = stat_key(temporary)
                    checkpoint()
                    if source is not None:
                        require(file_version(path, unique=False) == source
                                and (os.name == "nt" or digest(path) == sha), "预览期间素材已改变")
                    if self.cache_manager:
                        temporary.rename(dest)  # Windows fails if a competing file appeared.
                        self.cache_manager.created(dest, identity=identity)
                    else:
                        os.replace(temporary, dest)
                    self._remember_poster(dest, file_version(dest, settle=True))
                finally:
                    temporary.unlink(missing_ok=True)
        return dest

    def play(self, path: Path, sha: str, task: Task):
        task.update(.01,"核对视频文件")
        task.check()
        require(isinstance(sha, str) and HASH.fullmatch(sha), "视频版本无效")
        with _read_only(path):
            version, key = self._verify_source(path, sha, task.cancelled)
            def pinned_digest(p, cancelled):
                video.checkpoint(cancelled)
                require(p == path and file_version(p, unique=False) == version,
                        "播放期间视频已改变")
                return key
            proxy=video.proxy(path,self.movies,width=1280,rad=self.rad,work=self.work,
                              progress=task.portion(.02,.99),cancelled=task.cancelled,
                              cache_manager=self.cache_manager,
                              _pinned_digest=pinned_digest if os.name == "nt" else None)
        task.check()
        with _read_only(proxy):
            info = video.probe(proxy)
            return dict(url=self.ticket(proxy),info=info)

