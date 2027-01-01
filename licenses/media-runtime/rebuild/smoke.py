"""No third-party Python dependency beyond the specified av directory.

Use CPython 3.12 x64: python -I -S -B smoke.py [PATH_TO_PARENT_OF_AV].
This is a functional check, not an enforced signature or version gate.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from fractions import Fraction
import io
import json
from pathlib import Path
import sys


def module_location(name):
    loader = ctypes.WinDLL("kernel32", use_last_error=True)
    loader.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    loader.GetModuleHandleW.restype = wintypes.HMODULE
    loader.GetModuleFileNameW.argtypes = [wintypes.HMODULE,wintypes.LPWSTR,wintypes.DWORD]
    loader.GetModuleFileNameW.restype = wintypes.DWORD
    handle = loader.GetModuleHandleW(name)
    if not handle:
        return None
    buf = ctypes.create_unicode_buffer(32768)
    if not loader.GetModuleFileNameW(handle,buf,len(buf)):
        raise ctypes.WinError(ctypes.get_last_error())
    return Path(buf.value).resolve()


def smoke(runtime):
    sys.path.insert(0,str(runtime))
    import av

    if Path(av.__file__).resolve().parent != (runtime/"av").resolve():
        raise RuntimeError("Imported av from outside the supplied runtime")
    payload = io.BytesIO()
    count = 30
    with av.open(payload,"w",format="mp4") as writer:
        stream = writer.add_stream("h264_mf",rate=30)
        codec = stream.codec_context
        codec.width, codec.height, codec.pix_fmt = 320,180,"yuv420p"
        stream.codec_context.options = {"hw_encoding":"0","rate_control":"quality","quality":"84"}
        for i in range(count):
            frame = av.VideoFrame(320,180,"yuv420p")
            frame.pts,frame.time_base = i,Fraction(1,30)
            for plane, value in zip(frame.planes,(32+i*6,128,128)):
                plane.update(bytes([value])*plane.buffer_size)
            writer.mux(stream.encode(frame))
        mf_modules = [name for name in ("mfplat.dll","mfh264enc.dll","msmpeg2venc.dll")
                      if module_location(name) is not None]
        writer.mux(stream.encode(None))
    payload.seek(0)
    with av.open(payload,"r",format="mp4") as reader:
        levels = [bytes(f.planes[0])[0] for f in reader.decode(video=0)]
    if len(levels)!=count or levels[-1]-levels[0]<150:
        raise RuntimeError("H.264 round trip did not preserve brightness or frame count")
    checked = []
    for path in (runtime/"av").glob("*"):
        if path.suffix.lower() not in (".dll",".pyd"):
            continue
        loaded = module_location(path.name)
        if loaded is None or loaded!=path.resolve():
            raise RuntimeError("Wrong library path for "+path.name)
        checked.append(path.name)
    return dict(pyav=av.__version__, ffmpeg=av.ffmpeg_version_info,
                licenses={name:meta["license"] for name,meta in av._core.library_meta.items()},
                loaded=sorted(checked), encoder="h264_mf",decoded_frames=len(levels),
                y_first=levels[0],y_last=levels[-1],mp4_bytes=len(payload.getvalue()),
                windows_modules_during_encode=mf_modules)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime",type=Path,nargs="?",default=Path(__file__).resolve().parents[1]/"runtime")
    args = parser.parse_args()
    print(json.dumps(smoke(args.runtime.resolve()),indent=2))
