"""Read-only video inspection, local preview and isolated Bink rendering.

The application owns backup and commit. This module never edits an existing
game resource; convert() always requires a new staging file.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from hashlib import sha256
import math
import os
from pathlib import Path
from secrets import token_hex
import shutil
import struct
import tempfile
import threading
from typing import Iterator, TYPE_CHECKING

from PIL import Image

from .video_rad import (
    APP_DIR, RAD_URL, Cancel, Progress, VideoCancelled, VideoError, checkpoint,
    find_rad, report, require_rad, run_rad, span, verified_rad_bytes,
)

if TYPE_CHECKING:
    from .cache import Cache

__all__ = [
    "RAD_URL", "VideoCancelled", "VideoError", "configure_rad", "convert", "find_rad", "probe",
    "proxy", "thumbnail", "validate",
]

_HEADER = struct.Struct("<4s10I")
_BINKS = {b"BIKi", b"KB2j"}
_MAX_FRAMES = 1_000_000
_CACHE_LOCKS = tuple(threading.Lock() for _ in range(31))


def _bink(path: Path) -> dict:
    with path.open("rb") as f:
        size = os.fstat(f.fileno()).st_size
        head = f.read(_HEADER.size)
        if len(head) < _HEADER.size:
            raise VideoError("BIK 文件头不完整")
        magic, length, frames, peak, repeated, width, height, rate, scale, flags, tracks = _HEADER.unpack(head)
        if magic not in _BINKS:
            raise VideoError("仅接受与当前游戏样本一致的 BIKi 或 KB2j 版本")
        if size != length + 8 or not 0 < frames <= _MAX_FRAMES or repeated != frames:
            raise VideoError("BIK 文件长度或帧数不符")
        if not scale or not 0 < rate/scale <= 240 or not (0 < width <= 8192 and 0 < height <= 8192):
            raise VideoError("BIK 的分辨率或帧率无效")
        if tracks > 32:
            raise VideoError("BIK 音轨表异常")
        extension = 4 if magic == b"KB2j" else 0
        header_end = _HEADER.size + extension + tracks * 12 + 4*(frames+1)
        if header_end >= size:
            raise VideoError("BIK 缺少帧表或有效载荷")
        suffix = f.read(header_end - _HEADER.size)
        if len(suffix) != header_end - _HEADER.size:
            raise VideoError("读取 BIK 时文件已改变，请重新扫描")
    table = struct.unpack_from(f"<{frames+1}I", suffix, extension + 12*tracks)
    if not table[0] & 1 or (table[0] & ~1) != header_end or table[-1] != size:
        raise VideoError("BIK 首帧位置或末帧边界异常")
    prior = header_end
    largest, keys = 0, 1
    for offset in table[1:]:
        position = offset & ~1
        if position <= prior or position > size or position & 3:
            raise VideoError("BIK 帧表包含非法偏移")
        largest = max(largest, position-prior)
        keys += offset & 1
        prior = position
    if largest != peak:
        raise VideoError("BIK 最大帧长度与文件头不一致")
    audio_rates = [
        struct.unpack_from("<H", suffix, extension + 4*(tracks+i))[0]
        for i in range(tracks)
    ]
    return dict(
        codec=magic.decode("ascii"), width=width, height=height,
        fps=rate/scale, rate=rate, scale=scale, duration=frames*scale/rate,
        frames=frames, audio=tracks, audio_rates=audio_rates, flags=flags,
        keyframes=keys, size=size, peak_frame=peak,
    )


def probe(path: str | Path) -> dict:
    """Inspect a file by signature. BIK parsing includes the complete frame table."""
    p = Path(path)
    if not p.is_file():
        raise VideoError(f"找不到视频文件 {p.name}")
    with p.open("rb") as src:
        magic = src.read(4)
    if magic[:3] in (b"BIK", b"KB2") or p.suffix.lower() in (".bik", ".bk2"):
        return _bink(p)
    import av
    try:
        with av.open(str(p), mode="r", options={"protocol_whitelist": "file"}) as media:
            if not media.streams.video:
                raise VideoError("没有可用的视频轨道")
            v = media.streams.video[0]
            if not v.codec_context:
                raise VideoError("没有可用的视频解码器")
            rate = v.average_rate or v.guessed_rate or v.base_rate
            duration = float(v.duration*v.time_base) if v.duration and v.time_base else (media.duration or 0)/av.time_base
            w, h = v.codec_context.width, v.codec_context.height
            if not rate or not 0 < float(rate) <= 1000 or not 0 < duration or not (w and h):
                raise VideoError("无法读取有效的视频尺寸、时长或帧率")
            first = next(media.decode(v), None)
            if first is None or first.is_corrupt:
                raise VideoError("视频首帧损坏")
            sar = float(v.sample_aspect_ratio or 1)
            if not .001 <= sar <= 1000:
                raise VideoError("输入视频的像素宽高比无效")
            if abs(first.rotation) == 90:
                w, h = h, w
                sar = 1/sar
            return dict(
                codec=v.codec_context.name, width=w, height=h, rotation=first.rotation,
                pixel_aspect=sar, fps=float(rate),
                rate=rate.numerator, scale=rate.denominator, duration=duration,
                frames=v.frames or round(duration*rate), audio=len(media.streams.audio),
                audio_rates=[a.codec_context.sample_rate if a.codec_context else None for a in media.streams.audio],
                size=p.stat().st_size,
            )
    except av.error.FFmpegError as exc:
        raise VideoError("无法打开视频，文件可能已损坏或编码不受支持") from exc


@contextmanager
def _job(work: str | Path | None) -> Iterator[Path]:
    base = Path(work or APP_DIR / "tmp/video").resolve()
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base, prefix="hpr-") as folder:
        yield Path(folder)


def _safe_input(path: Path, job: Path, cancelled: Cancel | None) -> str:
    """Give RAD short ASCII filenames when a source path is not representable."""
    absolute = str(path.resolve(strict=True))
    if absolute.isascii() and len(absolute) < 240:
        return absolute
    alias = "input.bik"
    dst = job / alias
    if shutil.disk_usage(job).free < path.stat().st_size + 16*1024*1024:
        raise VideoError("临时目录空间不足，无法暂存视频")
    with path.open("rb") as src, dst.open("xb") as out:
        while chunk := src.read(4*1024*1024):
            checkpoint(cancelled)
            out.write(chunk)
    return alias


def _display_size(meta: dict, width: int) -> tuple[int, int]:
    if not 16 <= width <= 4096:
        raise VideoError("预览宽度超出范围")
    display_width = meta["width"] * meta.get("pixel_aspect", 1)
    w = min(width, display_width)
    aspect = meta["height"] / display_width
    if aspect > 1:
        w = min(w, round(width/aspect))
    return max(2, int(w)//2*2), max(2, round(w*aspect/2)*2)


def _av_frame(path: Path, at: float, size: tuple[int, int], cancelled: Cancel | None):
    import av
    try:
        with av.open(str(path), mode="r", options={"protocol_whitelist": "file"}) as media:
            video = media.streams.video[0]
            start = video.start_time or 0
            when = int(at / video.time_base) + start
            if at > 0:
                try:
                    media.seek(when, stream=video, backward=True, any_frame=False)
                except av.error.FFmpegError:
                    pass
            frame = None
            for frame in media.decode(video):
                checkpoint(cancelled)
                if frame.pts is None or frame.pts >= when:
                    break
            if frame is not None:
                w, h = size[::-1] if abs(frame.rotation) == 90 else size
                image = frame.reformat(width=w, height=h, format="rgb24").to_image()
                return image.rotate(frame.rotation, expand=True) if frame.rotation else image
    except av.error.FFmpegError as exc:
        raise VideoError("解码视频预览失败") from exc
    raise VideoError("视频没有可显示的帧")


def thumbnail(
    path: str | Path,
    width: int = 640,
    *,
    at: float | None = None,
    rad: str | Path | None = None,
    work: str | Path | None = None,
    cancelled: Cancel | None = None,
) -> Image.Image:
    """Decode one actual frame, choosing an early non-fade frame by default."""
    checkpoint(cancelled)
    p = Path(path)
    info = probe(p)
    size = _display_size(info, width)
    if at is None:
        at = min(2.2, info["duration"] * 0.34)
    if not math.isfinite(at) or at < 0:
        raise VideoError("预览时间无效")
    at = min(at, max(0.0, info["duration"] - 1/info["fps"]))
    if info["codec"] != "KB2j":
        return _av_frame(p, at, size, cancelled)
    tool = require_rad(rad)
    with _job(work) as job:
        src = _safe_input(p, job, cancelled)
        number = min(info["frames"], round(at*info["fps"])+1)
        png = run_rad(
            tool, "binkconv", src, "frame.png",
            [f"/Include({number})", f"/Scale{size[0]},{size[1]}", "/NoAudio"],
            job=job, progress=None, cancelled=cancelled, timeout=max(30, at * 3),
        )
        with Image.open(png) as image:
            if image.size != size:
                raise VideoError("RAD 返回了非预期的预览尺寸")
            return image.convert("RGB")


def _identity(path: Path) -> tuple:
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _media_digest(path: Path, cancelled: Cancel | None):
    hasher = sha256()
    with path.open("rb") as f:
        while chunk := f.read(4*1024*1024):
            checkpoint(cancelled)
            hasher.update(chunk)
    return hasher.hexdigest()


def _unchanged(path: Path, identity: tuple):
    if _identity(path) != identity:
        raise VideoError("处理期间源视频已更改，请重新载入素材")


def _publish_new(staged: Path, target: Path, cancelled: Cancel | None, *, replace_cache: bool = False):
    """Copy into a new sibling so Windows inherits the destination directory's ACL.

    TemporaryDirectory uses a private security descriptor on Windows. A rename
    from that directory, even on the same drive, can leave files inaccessible
    to a second Windows user. Only previously generated previews may be replaced.
    """
    checkpoint(cancelled)
    if target.is_symlink() or (target.exists() and not (replace_cache and target.is_file())):
        raise VideoError("输出路径已存在，请使用新的暂存位置")
    target.parent.mkdir(parents=True, exist_ok=True)
    copy = target.parent / f".hpr-{token_hex(16)}.tmp"
    handle = copy.open("xb")
    try:
        digest = sha256()
        with handle as dst, staged.open("rb") as src:
            while buf := src.read(4*1024*1024):
                checkpoint(cancelled)
                digest.update(buf)
                dst.write(buf)
            dst.flush()
            os.fsync(dst.fileno())
        identity = copy.stat()
        if staged.stat().st_size != identity.st_size or digest.hexdigest() != _media_digest(copy, cancelled):
            raise VideoError("输出文件复制校验失败")
        checkpoint(cancelled)
        if replace_cache:
            copy.replace(target)
        elif os.name == "nt":
            copy.rename(target)
        else:
            os.link(copy, target)
        return identity
    finally:
        copy.unlink(missing_ok=True)


def configure_rad(
    directory: str | Path,
    *,
    package: str | Path | None = None,
    work: str | Path | None = None,
    progress: Progress | None = None,
    cancelled: Cancel | None = None,
) -> Path:
    """Opt-in private local setup. Never run an installer or overwrite an existing tool."""
    checkpoint(cancelled)
    folder = Path(directory).resolve()
    target = folder / "radvideo64.exe"
    tool = find_rad(target)
    if tool:
        report(progress, 1, "RAD 视频工具已就绪")
        return tool
    if target.exists() or target.is_symlink():
        raise VideoError("该目录已存在未通过校验的工具，请在设置中另选可用的 radvideo64.exe。")
    executable = verified_rad_bytes(package, progress, cancelled)
    with _job(work) as job:
        stage = job / target.name
        with stage.open("xb") as file:
            file.write(executable)
            file.flush()
            os.fsync(file.fileno())
        require_rad(stage)
        _publish_new(stage, target, cancelled)
    configured = require_rad(target)
    report(progress, 1, "RAD 视频工具已就绪")
    return configured


def _check_space(folder: Path, amount: float):
    need = int(amount) + 32*1024*1024
    if shutil.disk_usage(folder).free < need:
        raise VideoError(f"视频处理所需临时空间约为 {need/1024**3:.2f} GB，当前空间不足")


def _rad_mp4(
    p: Path, job: Path, info: dict, size: tuple[int, int], tool: Path, *,
    max_fps: int, progress: Progress | None, cancelled: Cancel | None,
    frame_range: tuple[int, int] | None = None,
) -> Path:
    switches = [f"/Scale{size[0]},{size[1]}"]
    if frame_range is not None:
        first, stop = frame_range
        switches.append(f"/Include({first+1}-{stop})")
    if info["fps"] > max_fps:
        switches.append(f"/AdjustFrameRate{max_fps}")
    switches.append("/OutputSndRate48000" if info["audio"] else "/NoAudio")
    return run_rad(
        tool, "binkconv", _safe_input(p, job, cancelled), "decoded.mp4", switches,
        job=job, progress=progress, cancelled=cancelled,
        timeout=max(90, info["duration"] * 6),
    )


def _good_preview(p: Path, info: dict, size: tuple[int, int]):
    try:
        preview = probe(p)
        return (
            preview["codec"] == "h264" and
            (preview["width"], preview["height"]) == size and
            bool(preview["audio"]) == bool(info["audio"]) and
            abs(preview["duration"] - info["duration"]) <= max(.12, 2/info["fps"])
        )
    except (OSError, VideoError):
        return False


def proxy(
    path: str | Path,
    cache: str | Path,
    *,
    width: int = 1280,
    rad: str | Path | None = None,
    work: str | Path | None = None,
    progress: Progress | None = None,
    cancelled: Cancel | None = None,
    cache_manager: Cache | None = None,
    _pinned_digest=None,
) -> Path:
    """Provide a seekable H.264 proxy of the actual variant, reusing complete jobs."""
    from .video_filter import render_mp4

    checkpoint(cancelled)
    p = Path(path).resolve(strict=True)
    identity = _identity(p)
    info = probe(p)
    size = _display_size(info, width)
    cache = Path(cache) if cache_manager else Path(cache).resolve()
    # A restored file can be byte-identical to a previous preview even if its
    # path or modification time changed. Validate content before reusing it.
    # Media may own a deny-write handle and already have verified the SHA.
    # A standalone call still hashes before and after rendering.
    source_digest = _pinned_digest or _media_digest
    digest = source_digest(p, cancelled)
    key = sha256(repr(("v3", digest, size)).encode("utf-8")).hexdigest()
    dst = cache / f"video-{key}.mp4"
    lock = _CACHE_LOCKS[int(key[:8], 16) % len(_CACHE_LOCKS)]
    while not lock.acquire(timeout=.12):
        checkpoint(cancelled)
    with ExitStack() as held:
        held.callback(lock.release)
        checkpoint(cancelled)
        _unchanged(p, identity)
        if cache_manager:
            dst, hit = held.enter_context(cache_manager.destination(
                dst, lambda candidate: _good_preview(candidate, info, size)))
        else:
            hit = dst.is_file() and not dst.is_symlink() and _good_preview(dst, info, size)
        if hit:
            report(progress, 1, "预览已就绪")
            return dst
        with _job(work) as job:
            _check_space(job, info["duration"]*max(1_000_000, size[0]*size[1]))
            if info["codec"] == "KB2j":
                candidate = _rad_mp4(
                    p, job, info, size, require_rad(rad), max_fps=30,
                    progress=span(progress, 0, .97), cancelled=cancelled,
                )
            else:
                candidate = job / "preview.mp4"
                render_mp4(
                    p, candidate, width=size[0], height=size[1], fps=min(30, info["fps"]),
                    start=0, end=info["duration"], audio=bool(info["audio"]), for_preview=True,
                    progress=span(progress, 0, .97), cancelled=cancelled,
                )
            if not _good_preview(candidate, info, size):
                raise VideoError("预览文件的时长、画幅或音轨校验失败")
            _unchanged(p, identity)
            if source_digest(p, cancelled) != digest:
                raise VideoError("预览生成期间源文件内容已更改")
            checkpoint(cancelled)
            cache.mkdir(parents=True, exist_ok=True)
            published = _publish_new(candidate, dst, cancelled, replace_cache=cache_manager is None)
            if cache_manager:
                cache_manager.created(dst, identity=published)
        report(progress, 1, "预览已就绪")
        return dst


def validate(
    path: str | Path,
    *,
    rad: str | Path | None = None,
    work: str | Path | None = None,
    progress: Progress | None = None,
    cancelled: Cancel | None = None,
) -> dict:
    """Validate all BIKi frames and audio, or the KB2j index and an actual decode."""
    checkpoint(cancelled)
    p = Path(path)
    identity = _identity(p)
    info = _bink(p)
    report(progress, 0, "核对帧表与视频内容")
    if info["codec"] == "KB2j":
        thumbnail(p, 320, at=info["duration"]-1/info["fps"], rad=rad, work=work, cancelled=cancelled)
    else:
        import av
        decoded, samples = 0, 0
        try:
            with av.open(str(p), format="bink", options={"protocol_whitelist": "file"}) as media:
                for frame in media.decode():
                    checkpoint(cancelled)
                    if frame.is_corrupt or getattr(frame, "decode_error_flags", 0):
                        raise VideoError("视频存在损坏的画面或音频")
                    if isinstance(frame, av.VideoFrame):
                        if (frame.width, frame.height) != (info["width"], info["height"]):
                            raise VideoError("解码画幅与 BIK 文件头不符")
                        decoded += 1
                        if not decoded % 15:
                            report(progress, decoded/info["frames"], f"逐帧校验  {decoded} / {info['frames']}")
                    else:
                        samples += frame.samples
        except av.error.FFmpegError as exc:
            raise VideoError("BIK 解码失败，拒绝应用此文件") from exc
        if decoded != info["frames"] or bool(samples) != bool(info["audio"]):
            raise VideoError("BIK 实际帧数或音轨与文件头不符")
    checkpoint(cancelled)
    _unchanged(p, identity)
    report(progress, 1, "视频校验通过")
    return info


def convert(
    source: str | Path,
    output: str | Path,
    *,
    width: int,
    height: int,
    fps: float,
    start: float = 0,
    end: float | None = None,
    fit: str = "cover",
    x: float = .5,
    y: float = .5,
    zoom: float = 1,
    audio: bool = False,
    volume: float = 1,
    aperture: tuple[int, int, int, int] | None = None,
    rad: str | Path | None = None,
    work: str | Path | None = None,
    progress: Progress | None = None,
    cancelled: Cancel | None = None,
) -> dict:
    """Make a new fully checked BIKi file in the caller's staging area.

    x and y are 0…1 positions within the movable crop/padding. The input
    soundtrack is opt-in and never changes a game's separate SPS resources.
    """
    from .video_filter import render_mp4

    checkpoint(cancelled)
    p, target = Path(source).resolve(strict=True), Path(output)
    if target.exists() or target.is_symlink():
        raise VideoError("视频输出必须使用未占用的暂存路径")
    if not (isinstance(width, int) and isinstance(height, int)
            and 16 <= width <= 4096 and 16 <= height <= 2160
            and not (width % 2 or height % 2) and 1 <= fps <= 60):
        raise VideoError("输出尺寸需为 16 至 4096×2160 范围内的偶数，帧率需为 1 至 60")
    if fit not in ("cover", "contain", "stretch") or not (
        0 <= x <= 1 and 0 <= y <= 1 and 1 <= zoom <= 8 and 0 <= volume <= 2
    ):
        raise VideoError("视频裁剪、缩放或音量参数无效")
    tool = require_rad(rad)
    identity = _identity(p)
    info = probe(p)
    if end is None:
        end = info["duration"]
    if not (0 <= start < end <= info["duration"] + .001 and (end-start)*fps >= .99):
        raise VideoError("请选择视频范围内至少一帧的有效片段")
    duration = end-start
    frames = round(duration*fps)
    if frames > _MAX_FRAMES:
        raise VideoError("输出帧数过多，请缩短片段")
    keep_audio = bool(audio and volume > 0 and info["audio"])
    report(progress, 0, "核对源文件")
    source_digest = _media_digest(p, cancelled)
    _unchanged(p, identity)
    with _job(work) as job:
        _check_space(job, frames*width*height*.15 +
                     (duration*4_000_000 if info["codec"] == "KB2j" else 0))
        normalized = job / "input.mp4"
        original = p
        first_step = 0
        if info["codec"] == "KB2j":
            first_step = .15
            # Keep one source frame at either boundary so sub-frame trims and
            # resampling work without decoding the whole movie into an MP4.
            first = max(0, math.floor(start*info["fps"])-1)
            stop = min(info["frames"], math.ceil(end*info["fps"])+1)
            original = _rad_mp4(
                p, job, info, (info["width"], info["height"]), tool, max_fps=60,
                progress=span(progress, 0, first_step), cancelled=cancelled,
                frame_range=(first, stop),
            )
            start -= first / info["fps"]
            end -= first / info["fps"]
        # Normalise variable frame rates, unusual codecs, Unicode paths and
        # transforms once. RAD sees only simple relative names.
        encoded_frames = render_mp4(
            original, normalized, width=width, height=height, fps=fps,
            start=start, end=end, fit=fit, x=x, y=y, zoom=zoom, audio=keep_audio,
            volume=volume, aperture=aperture, progress=span(progress, first_step, .27), cancelled=cancelled,
        )
        # RAD's frame list is one-based and inclusive. Exclude the extra guard
        # frame that protects against its occasional MP4 duration rounding.
        switches = ["/Bink1Old", f"/Include(1-{encoded_frames})",
                    "/OutputSndRate48000" if keep_audio else "/NoSound"]
        result = run_rad(
            tool, "binkc", normalized.name, "output.bik", switches, job=job,
            progress=span(progress, .27, .92), cancelled=cancelled,
            timeout=max(180, frames*width*height/1_000_000 * 1.5),
        )
        rendered = validate(result, progress=span(progress, .92, .995), cancelled=cancelled)
        if not (
            rendered["codec"] == "BIKi"
            and (rendered["width"], rendered["height"]) == (width, height)
            and abs(rendered["fps"] - fps) <= .01 and rendered["frames"] == encoded_frames
            and rendered["audio"] == int(keep_audio)
            and (not keep_audio or rendered["audio_rates"] == [48000])
        ):
            raise VideoError("生成的 BIK 尺寸、帧率、帧数或音频与所选参数不符")
        _unchanged(p, identity)
        if _media_digest(p, cancelled) != source_digest:
            raise VideoError("转换期间源文件内容已更改")
        _publish_new(result, target, cancelled)
    report(progress, 1, "转换完成，已逐帧校验")
    return rendered
