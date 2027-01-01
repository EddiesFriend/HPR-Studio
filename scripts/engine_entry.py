"""Console entry for the WebView2 host. Standard input EOF requests a clean shutdown."""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True


def check(condition, text):
    if not condition:
        raise RuntimeError(text)


def self_test():
    """Exercise the actual frozen libraries without opening a game, service or workspace."""
    from fractions import Fraction
    from io import BytesIO
    import sqlite3
    import struct
    from tempfile import TemporaryDirectory
    import zlib

    import av
    import numpy as np
    from PIL import Image, ImageCms
    import psutil

    from hpr import __version__, dashboard, dashboard_api, images, server, video
    check(len(dashboard.metadata()) == 13 and callable(dashboard_api.stage), "Dashboard components")

    base = Path(av.__file__).resolve().parent
    if getattr(sys, "frozen", False):
        check(base == Path(sys._MEIPASS).resolve() / "av", "Unexpected PyAV location")
    codecs = {"h264_mf", "aac", "binkvideo", "binkaudio_dct", "binkaudio_rdft", "libdav1d", "hevc"}
    check(codecs <= set(av.codecs_available), "Required codec missing")
    check(not set(av.codecs_available).intersection({"libx264", "libx265", "libopenh264"}),
          "Unexpected external video encoder")
    libs = {k: obj["license"] for k, obj in av._core.library_meta.items()}
    check(len(libs) == 7 and all("LGPL" in name for name in libs.values()), "Unexpected FFmpeg build")
    with sqlite3.connect(":memory:") as db:
        check(db.execute("select 42").fetchone() == (42,), "SQLite self-test")
    db.close()
    check(server.parse_range("bytes=0-1", 512) == (0, 1), "Range handling")
    check(ImageCms.createProfile("sRGB") is not None, "Pillow color management")
    for fmt in images.FORMATS:
        sample = BytesIO()
        Image.new("RGB", (24, 16), (38, 74, 131)).save(sample, format=fmt)
        sample.seek(0)
        with Image.open(sample, formats=(fmt,)) as image:
            check(image.convert("RGB").size == (24, 16), "Image format " + fmt)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag+data))

    with TemporaryDirectory(prefix="hpr-engine-") as name:
        folder = Path(name)
        # Two distinct 16-bit samples round to the same displayed RGB.
        # A transparent key must affect only the exact match.
        key = struct.pack(">3H", 32768, 257, 8224)
        scanline = b"\0" + key + struct.pack(">3H", 32769, 257, 8224)
        png = folder / "rgb16.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n" +
                        chunk(b"IHDR", struct.pack(">2I5B", 2, 1, 16, 2, 0, 0, 0)) +
                        chunk(b"tRNS", key) + chunk(b"IDAT", zlib.compress(scanline)) +
                        chunk(b"IEND", b""))
        check(np.asarray(images.read_image(png))[0, :, 3].tolist() == [0, 255], "16-bit PNG alpha")
        source = folder / "sample.mp4"
        with av.open(str(source), "w") as writer:
            stream = writer.add_stream("mpeg4", rate=30)
            context = stream.codec_context
            context.width, context.height, context.pix_fmt = 320, 180, "yuv420p"
            audio = writer.add_stream("aac", rate=48000)
            audio.codec_context.layout = "stereo"
            for index in range(30):
                frame = av.VideoFrame(320, 180, "yuv420p")
                frame.pts, frame.time_base = index, Fraction(1, 30)
                for plane, value in zip(frame.planes, (32 + index*6, 128, 128)):
                    plane.update(bytes([value])*plane.buffer_size)
                writer.mux(stream.encode(frame))
                silent = av.AudioFrame("fltp", "stereo", 1600)
                silent.pts, silent.time_base, silent.sample_rate = index*1600, Fraction(1, 48000), 48000
                for plane in silent.planes:
                    plane.update(bytes(plane.buffer_size))
                writer.mux(audio.encode(silent))
            writer.mux(stream.encode(None))
            writer.mux(audio.encode(None))
        preview = video.proxy(source, folder / "cache", width=320, work=folder)
        desc = video.probe(preview)
        check(desc["codec"] == "h264" and desc["audio_rates"] == [48000], "H.264 or AAC unavailable")
        with av.open(str(preview)) as reader:
            levels = [bytes(frame.planes[0])[0] for frame in reader.decode(video=0)]
        check(len(levels) == 30 and levels[-1]-levels[0] > 140, "H.264 round trip")
        check(video.thumbnail(preview, 160, at=.8, work=folder).size == (160, 90), "Thumbnail seek")

    paths = [Path(m.path) for m in psutil.Process().memory_maps()]
    modules = sorted(path.name for path in paths if path.parent == base)
    check(len(modules) == 9 and not any("av.libs" in path.parts for path in paths),
          "Loaded an unexpected media library")
    return {"ok": True, "studio": __version__, "dashboard": len(dashboard.PARTS), "python": sys.version.split()[0], "numpy": np.__version__, "pillow": Image.__version__,
            "psutil": psutil.__version__, "pyav": av.__version__, "ffmpeg": av.ffmpeg_version_info,
            "libraries": modules, "licenses": libs, "formats": list(images.FORMATS), "alpha16": True,
            "encoder": "h264_mf", "previewFrames": len(levels), "audioRates": desc["audio_rates"]}


def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace", write_through=True)
    if sys.argv[1:] == ["--self-test"]:
        print(json.dumps(self_test(), ensure_ascii=False, separators=(",", ":")), flush=True)
        return
    if len(sys.argv) != 1:
        raise SystemExit("Usage: HprEngine.exe [--self-test]")
    from hpr.server import main as serve

    # Only the host gets this process's stdout. hpr.server issues exactly one
    # private loopback URL and drains work after its stdin pipe reaches EOF.
    serve()


if __name__ == "__main__":
    main()
