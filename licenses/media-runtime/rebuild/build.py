"""Build a local CPU-only Windows FFmpeg runtime with the Windows MF AVC encoder.

Prerequisites: Git for Windows, existing MSVC x64 tools and Windows SDK, plus
the checked sources and build tools extracted by sources.py and prepare.py.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from sources import TEMP, DIST, SOURCE, ART
from prepare import keep


FLAGS = [
    "--target-os=win32", "--arch=x86_64", "--toolchain=msvc", "--prefix=stage",
    "--enable-shared", "--disable-static", "--disable-debug", "--disable-doc",
    "--disable-programs", "--disable-autodetect", "--disable-network",
    "--disable-gpl", "--disable-version3", "--disable-nonfree", "--disable-sdl2",
    "--disable-devices", "--disable-hwaccels", "--enable-w32threads",
    "--enable-mediafoundation", "--enable-zlib",
    "--disable-protocols", "--enable-protocol=file",
    "--disable-encoders", "--enable-encoder=aac,h264_mf,png,mjpeg,ffv1,mpeg4,pcm_s16le,rawvideo",
    "--disable-muxers", "--enable-muxer=mp4,mov,matroska,avi,wav,image2,null",
    "--disable-demuxers",
    "--enable-demuxer=bink,mov,matroska,avi,mpegts,mpegps,mpegvideo,m4v,h264,hevc,vvc,asf,asf_o,flv,live_flv,dv,ogg,wav,mp3,aac,flac,ape,ac3,eac3,dts,mjpeg,gif,apng,image2,image2pipe,rawvideo,ivf,obu,av1,mxf",
    "--disable-decoders",
    "--enable-decoder=bink,binkaudio_dct,binkaudio_rdft,h264,hevc,vvc,mpeg4,h263,h263i,h263p,mpeg1video,mpeg2video,msmpeg4v1,msmpeg4v2,msmpeg4v3,wmv1,wmv2,wmv3,vc1,vp6,vp6a,vp6f,vp8,vp9,av1,flv,dvvideo,ffv1,huffyuv,prores,dnxhd,rawvideo,mjpeg,png,apng,gif,webp,bmp,targa,tiff,qtrle,cfhd,theora,aac,aac_latm,ac3,eac3,alac,dca,flac,mp1*,mp2*,mp3*,opus,vorbis,wavpack,wmav1,wmav2,wmapro,wmalossless,pcm_*,adpcm_*,ape",
    "--extra-cflags=-I../zlib-1.4", "--extra-ldflags=-LIBPATH:../zlib-1.4",
]
FF = TEMP / "ffmpeg-9.1"
Z = TEMP / "zlib-1.4"
PROFILE = ""


def make_environment():
    vswhere = Path(os.environ["ProgramFiles(x86)"])/"Microsoft Visual Studio/Installer/vswhere.exe"
    paths = subprocess.check_output([str(vswhere), "-all", "-products", "*", "-requires",
                                   "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                                   "-property", "installationPath", "-utf8"], encoding="utf-8").splitlines()
    if not paths:
        raise RuntimeError("MSVC x64 build tools required")
    vs = Path(paths[0])/"VC"
    vcver = (vs/"Auxiliary/Build/Microsoft.VCToolsVersion.default.txt").read_text().strip()
    vc = vs/"Tools/MSVC"/vcver
    kits = Path(os.environ["ProgramFiles(x86)"])/"Windows Kits/10"
    sdk = max((p.name for p in (kits/"Include").glob("10.*")
               if (p/"um/mfapi.h").is_file() and (kits/"Lib"/p.name/"um/x64/mfplat.lib").is_file()),
              key=lambda s: tuple(map(int, s.split("."))))
    win = Path(os.environ["SystemRoot"])
    git = Path(shutil.which("git")).resolve().parents[1]
    libs = [vc/"lib/x64", kits/"Lib"/sdk/"ucrt/x64", kits/"Lib"/sdk/"um/x64"]
    include = [vc/"include"] + [kits/"Include"/sdk/s for s in ("ucrt","shared","um","winrt","cppwinrt")]
    tools = [TEMP/"bin", vc/"bin/Hostx64/x64", kits/"bin"/sdk/"x64", git/"usr/bin", git/"mingw64/bin",
             win/"System32", win, Path(sys.base_prefix)/"DLLs"]
    # FFmpeg configure writes a dump of its environment. Do not pass unrelated settings.
    env = {k:os.environ[k] for k in ("SYSTEMROOT","WINDIR","COMSPEC","PATHEXT","SYSTEMDRIVE",
                                     "NUMBER_OF_PROCESSORS","PROCESSOR_ARCHITECTURE") if k in os.environ}
    env.update(PATH=os.pathsep.join(map(str, tools)), INCLUDE=os.pathsep.join(map(str,include)),
               LIB=os.pathsep.join(map(str,libs)), VSLANG="1033", LANG="C", LC_ALL="C",
               TEMP=str(TEMP), TMP=str(TEMP), TMPDIR=str(TEMP), HOME=str(TEMP), USERPROFILE=str(TEMP))
    if PROFILE:
        env["PKG_CONFIG_LIBDIR"] = "../dav1d/lib/pkgconfig"
        env["PATH"] = str(TEMP/"dav1d/bin") + os.pathsep + env["PATH"]
    (ART/("toolchain"+PROFILE+".json")).write_text(json.dumps(
        dict(msvc=vcver, sdk=sdk, flags=FLAGS, git=subprocess.check_output(["git", "--version"], text=True).strip()),
        indent=2)+"\n", encoding="utf-8")
    return env, git/"usr/bin/bash.exe", vc/"bin/Hostx64/x64/nmake.exe"


def command(name, argv, env, cwd):
    path = TEMP/(name+PROFILE+".log")
    print("Started", name, flush=True)
    start = time.monotonic()
    with path.open("wb") as fp:
        proc = subprocess.run(list(map(str,argv)), env=env, cwd=cwd, stdout=fp, stderr=subprocess.STDOUT,
                              creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    print(name, proc.returncode, "%.1fs" % (time.monotonic()-start), flush=True)
    if proc.returncode:
        print(path.read_text(encoding="utf-8",errors="replace")[-1600:])
        raise SystemExit(1)


def build(step, jobs):
    env, bash, nmake = make_environment()
    shell = [bash, "--noprofile", "--norc", "-c"]
    if step in ("zlib","all"):
        command("zlib", [nmake, "/NOLOGO", "/A", "/f", "win32/Makefile.msc",
                         "CFLAGS=-nologo -MT -W3 -O2", "zlib.lib"], env, Z)
    if step in ("configure","all"):
        # With only the Chinese MSVC language pack, the cl.exe vendor string
        # is preceded by translated text. Adapt only the compiler identification.
        source = (FF/"configure").read_text("utf8")
        configured = source.replace("grep -q ^Microsoft", "grep -q 'Microsoft (R)'", 2)
        configured = configured.replace("grep ^Microsoft | head -n1", "grep 'Microsoft (R)' | head -n1 | LC_ALL=C tr -cd ' -~'", 1)
        patch = "".join(difflib.unified_diff(source.splitlines(True), configured.splitlines(True),
                                             fromfile="a/configure",tofile="b/configure"))
        keep(SOURCE/"msvc-localization.patch", patch.encode("utf8"))
        (FF/"configure-local").write_text(configured, encoding="utf8", newline="\n")
        script = 'set -e; type cl link nasm make; export TMPDIR=/tmp; exec bash ./configure-local "$@"'
        command("configure", [*shell,script,"configure",*FLAGS], env, FF)
        require = {"CONFIG_GPL":0,"CONFIG_VERSION3":0,"CONFIG_NONFREE":0,"CONFIG_LIBX264":0,
                   "CONFIG_LIBX265":0,"CONFIG_MEDIAFOUNDATION":1,"CONFIG_H264_MF_ENCODER":1,
                   "CONFIG_BINK_DEMUXER":1,"CONFIG_BINK_DECODER":1,"CONFIG_BINKAUDIO_DCT_DECODER":1,
                   "CONFIG_BINKAUDIO_RDFT_DECODER":1, "CONFIG_ZLIB":1,"CONFIG_AAC_ENCODER":1}
        if PROFILE:
            require.update(CONFIG_LIBDAV1D=1, CONFIG_LIBDAV1D_DECODER=1)
        config = (FF/"config.h").read_text() + (FF/"config_components.h").read_text()
        missing = [k for k,v in require.items() if f"#define {k} {v}\n" not in config]
        if missing:
            raise RuntimeError("Required settings missing: " + ", ".join(missing))
    if step in ("compile","all"):
        command("compile", [*shell, f"export TMPDIR=/tmp; exec make -j{jobs}"], env, FF)
    if step in ("deploy","all"):
        runtime = DIST/"runtime" if PROFILE else TEMP/"baseline/runtime"
        if not PROFILE:
            for path in (DIST/"runtime").rglob("*"):
                if path.is_file() and path.suffix not in (".dll",".pyc"):
                    keep(runtime/path.relative_to(DIST/"runtime"), path.read_bytes())
        wanted = ("avutil-61","avformat-63","avcodec-63","avdevice-63","avfilter-12","swscale-10","swresample-7")
        for identifier in wanted:
            name = identifier+".dll"
            src = FF/("lib"+identifier.split("-")[0])/name
            keep(runtime/"av"/name, src.read_bytes())
        if PROFILE:
            keep(runtime/"av/dav1d.dll", (TEMP/"dav1d/bin/dav1d.dll").read_bytes())
            keep(DIST/"licenses/dav1d/COPYING", (SOURCE/"dav1d-conda/licenses/COPYING").read_bytes())
        for name in ("LICENSE.md","COPYING.LGPLv2.1"):
            keep(DIST/"licenses/FFmpeg"/name, (FF/name).read_bytes())
        # The conda recipe also carries an unused ARM-only build helper. Keep
        # its full terms next to its source, separate from the shipped DLLs.
        if PROFILE:
            keep(SOURCE/"dav1d-conda/recipe/COPYING.GPLv2", (FF/"COPYING.GPLv2").read_bytes())
        credits = []
        for filename in ("jfdctfst.c", "jfdctint_template.c", "jrevdct.c"):
            origin = FF/"libavcodec"/filename
            head = origin.read_bytes().split(b" * This file contains",1)[0]
            if b"Independent JPEG Group" not in head or len(head)>4096:
                raise RuntimeError("Unexpected IJG license header")
            credits.append(b"FFmpeg 9.1 / libavcodec/"+filename.encode()+b"\n"+head+b" */\n")
        keep(DIST/"licenses/FFmpeg/IJG-notices.txt", b"\n".join(credits))
        for name in ("LICENSE","README"):
            if (Z/name).is_file():
                keep(DIST/"licenses/zlib"/name, (Z/name).read_bytes())
        for path in (DIST/"runtime/av-19.1.0.dist-info/licenses").iterdir():
            keep(DIST/"licenses/PyAV"/path.name, path.read_bytes())
        print("Runtime deployed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=["zlib","configure","compile","deploy","all"])
    parser.add_argument("-j", type=int, choices=range(1,17), default=4)
    parser.add_argument("--baseline", action="store_true", help="Build the original no-AV1 comparison")
    args = parser.parse_args()
    if not args.baseline:
        PROFILE = "-av1"
        FF = TEMP/"ffmpeg-9.1-av1"
        FLAGS += [
            "--enable-libdav1d", "--enable-decoder=libdav1d",
            "--disable-filters",
            "--enable-filter=scale,crop,pad,format,setsar,settb,setpts,fps,trim,tpad,transpose,hflip,vflip,atrim,asetpts,aresample,aformat,volume",
        ]
    build(args.step, args.j)
