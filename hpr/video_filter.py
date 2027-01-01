"""PyAV-only input normalisation and browser previews. No external FFmpeg binary."""
from __future__ import annotations

from fractions import Fraction
from pathlib import Path
import time

from .video_rad import Cancel, Progress, VideoError, checkpoint, report


def geometry(
    src_width: int, src_height: int, width: int, height: int, *,
    fit: str, x: float, y: float, zoom: float, sar: float = 1,
    aperture: tuple[int, int, int, int] | None = None,
) -> list[tuple[str, str]]:
    """Crop before rescaling. Avoid an enormous intermediate on extreme aspect ratios."""
    if fit not in ("cover", "contain", "stretch"):
        raise VideoError("画面适配方式无效")
    if not (0 <= x <= 1 and 0 <= y <= 1 and 1 <= zoom <= 8):
        raise VideoError("焦点或缩放比例超出范围")
    if min(src_width, src_height) < 2 or not 0 < sar < 1000:
        raise VideoError("输入视频的画面比例无效")
    full_w, full_h, dx, dy = width, height, 0, 0
    aspect = 1.0
    if aperture is not None:
        if (not isinstance(aperture, tuple) or len(aperture) != 4 or
                not all(type(n) is int and n % 2 == 0 for n in aperture)):
            raise VideoError("游戏取景范围无效")
        dx, dy, right, bottom = aperture
        if not (0 <= dx <= right - 16 <= full_w - 16 and 0 <= dy <= bottom - 16 <= full_h - 16):
            raise VideoError("游戏取景范围超出视频尺寸")
        width, height = right - dx, bottom - dy
        # The game maps this region to 16:9 with a small horizontal stretch.
        aspect = (16 / 9) * (height / width)
    sw, sh = src_width * sar, src_height
    sx, sy = width * aspect / sw, height / sh
    if fit != "stretch":
        sx = sy = (max if fit == "cover" else min)(sx, sy)
    sx /= aspect

    def axis(src, display, target, scale, focus):
        length = display * scale * zoom
        # All crop/pad offsets must be chroma aligned for 4:2:0 input and output.
        crop = max(2, min(src // 2, round(src*target/length/2))*2)
        start = int((src-crop) * focus/2)*2
        scaled = max(2, min(target, round(length/2)*2))
        pad = round((target-scaled)*focus/2)*2
        return crop, start, scaled, pad

    cw, left, out_w, px = axis(src_width, sw, width, sx, x)
    ch, top, out_h, py = axis(src_height, sh, height, sy, y)
    steps = []
    if cw != src_width or ch != src_height:
        steps.append(("crop", f"{cw}:{ch}:{left}:{top}"))
    if out_w != cw or out_h != ch:
        steps.append(("scale", f"{out_w}:{out_h}:flags=lanczos"))
    if out_w != full_w or out_h != full_h:
        steps.append(("pad", f"{full_w}:{full_h}:{dx+px}:{dy+py}:black"))
    return [*steps, ("setsar", "1"), ("format", "yuv420p")]


def _video_filters(frame, stream, width, height, rate, start, fit, x, y, zoom, count, rad, aperture):
    import av

    width_in, height_in = frame.width, frame.height
    sar = float(stream.sample_aspect_ratio or 1)
    filters = [
        ("settb", "AVTB"),
        ("setpts", f"PTS-({start:.9f})/TB"),
        ("fps", f"fps={rate.numerator}/{rate.denominator}:start_time=0:round=near"),
        ("trim", f"end_frame={count}"),
    ]
    # Some RAD/Media Foundation reads round the MP4 duration down by one frame.
    # Use a duplicate at the end of the intermediate only. The exact, inclusive
    # /Include list passed to RAD always excludes this guard frame.
    if rad:
        filters.append(("tpad", "stop_mode=clone:stop=1"))
    if abs(frame.rotation) == 90:
        filters.append(("transpose", "clock" if frame.rotation == -90 else "cclock"))
        width_in, height_in = height_in, width_in
        sar = 1/sar
    elif abs(frame.rotation) == 180:
        filters += [("hflip", None), ("vflip", None)]
    filters.extend(geometry(width_in, height_in, width, height, fit=fit, x=x, y=y, zoom=zoom, sar=sar,
                            aperture=aperture))
    graph = av.filter.Graph()
    graph.link_nodes(graph.add_buffer(template=frame), *(graph.add(*item) for item in filters), graph.add("buffersink"))
    graph.configure()
    return graph


def _audio_filters(frame, start, end, volume):
    import av

    graph = av.filter.Graph()
    source = graph.add_abuffer(sample_rate=frame.sample_rate, format=frame.format.name,
                               layout=frame.layout.name, time_base=frame.time_base)
    graph.link_nodes(
        source,
        graph.add("atrim", f"start={start:.9f}:end={end:.9f}"),
        graph.add("asetpts", f"PTS-({start:.9f})/TB"),
        graph.add("aresample", "48000:async=1:first_pts=0"),
        graph.add("aformat", "sample_fmts=fltp:channel_layouts=stereo"),
        graph.add("volume", f"{volume:.6f}"),
        graph.add("abuffersink"),
    )
    graph.configure()
    return graph


def render_mp4(
    source: Path, output: Path, *,
    width: int, height: int, fps: float, start: float, end: float,
    fit: str = "cover", x: float = .5, y: float = .5, zoom: float = 1,
    audio: bool = False, volume: float = 1, for_preview: bool = False,
    aperture: tuple[int, int, int, int] | None = None,
    progress: Progress | None = None, cancelled: Cancel | None = None,
) -> int:
    """Transcode a bounded clip. At most a few frames are buffered by the filter graph."""
    import av

    rate = Fraction(fps).limit_denominator(1001)
    expected = max(1, round((end-start)*rate))
    done = 0
    last = 0.0
    checkpoint(cancelled)
    text = "生成播放预览" if for_preview else "适配画面与音频"
    report(progress, 0, text)
    try:
        with av.open(str(source), "r", options={"protocol_whitelist": "file"}) as src, \
                av.open(str(output), "w", options={"movflags": "+faststart"}) as dst:
            video = src.streams.video[0]
            if video.codec_context is None:
                raise VideoError("无法解码此视频")
            first = float((video.start_time or 0) * video.time_base)
            clip_start, clip_end = first+start, first+end
            if start > 2:
                try:
                    src.seek(int(clip_start/video.time_base), stream=video, backward=True, any_frame=False)
                except av.error.FFmpegError:
                    pass
            out_video = dst.add_stream("h264_mf", rate=rate)
            out_video.codec_context.width = width
            out_video.codec_context.height = height
            out_video.codec_context.pix_fmt = "yuv420p"
            out_video.codec_context.gop_size = max(1, round(fps * 2))
            out_video.codec_context.options = {
                "hw_encoding": "0",
                "rate_control": "quality",
                "quality": "84" if for_preview else "95",
            }
            inputs = [video]
            out_audio = None
            if audio and src.streams.audio:
                inputs.append(src.streams.audio[0])
                out_audio = dst.add_stream("aac", rate=48000)
                out_audio.codec_context.layout = "stereo"
                out_audio.codec_context.bit_rate = 192000
            graphs = {}
            finished = set()
            next_audio_pts = 0

            def submit(stream, frame):
                nonlocal done, last
                graph = graphs[stream]
                try:
                    graph.push(frame)
                    while True:
                        checkpoint(cancelled)
                        item = graph.pull()
                        if stream is out_video:
                            item.pict_type = 0
                            done += 1
                            now = time.monotonic()
                            if now-last >= .15:
                                report(progress, min(done/expected, .999),
                                       f"{text}  {min(done, expected)} / {expected} 帧")
                                last = now
                        dst.mux(stream.encode(item))
                except av.error.BlockingIOError:
                    return
                except av.error.EOFError:
                    finished.add(stream)

            for packet in src.demux(inputs):
                checkpoint(cancelled)
                stream = out_video if packet.stream.type == "video" else out_audio
                if stream in finished:
                    continue
                for frame in packet.decode():
                    if frame.is_corrupt:
                        raise VideoError("输入视频存在损坏帧")
                    # One Bink audio packet can yield several decoded frames;
                    # only the first carries an explicit presentation time.
                    if stream is out_audio:
                        if frame.pts is None:
                            frame.pts = next_audio_pts
                        next_audio_pts = frame.pts + round(frame.samples/frame.sample_rate/frame.time_base)
                    if stream not in graphs:
                        graphs[stream] = (
                            _video_filters(frame, video, width, height, rate, clip_start,
                                           fit, x, y, zoom, expected, not for_preview, aperture)
                            if stream is out_video else _audio_filters(frame, clip_start, clip_end, volume)
                        )
                    submit(stream, frame)
                    if stream in finished:
                        break
                if len(finished) == len(inputs):
                    break
            if out_video not in graphs:
                raise VideoError("没有可用的视频帧")
            for stream in graphs:
                if stream not in finished:
                    submit(stream, None)
                dst.mux(stream.encode(None))
        done -= int(not for_preview)
        if done <= 0 or abs(done - expected) > max(2, 0.002*expected):
            raise VideoError(f"视频帧数异常，预期约 {expected} 帧，得到 {done} 帧")
    except av.error.FFmpegError as exc:
        raise VideoError(f"未能转换视频。请检查输入编码、时间范围与磁盘空间。{exc.strerror}") from exc
    report(progress, 1, text)
    return done
