# -*- mode: python ; coding: utf-8 -*-
"""Onedir build for Native/Engine.cs. The application assets stay outside the engine."""
from pathlib import Path
from hashlib import file_digest
from importlib.metadata import version
import json
import re
import sys
from zipfile import ZipFile


root = Path(SPECPATH).resolve().parent
media = root / "tools" / "media-runtime"
runtime = media / "runtime"
if sys.platform != "win32" or sys.version_info[:2] != (3,12) or sys.maxsize <= 2**32:
    raise SystemExit("HprEngine needs a Windows x64 CPython 3.12 interpreter")
lock = (root / "requirements-lock.txt").read_text("utf-8-sig").splitlines()
for package in ("pyinstaller","pyinstaller-hooks-contrib","pillow","numpy","psutil"):
    if not any(item.casefold() == (package + "==" + version(package)).casefold() for item in lock):
        raise SystemExit(f"Check the installed {package} version against requirements-lock.txt")
transform = (root/"hpr/video_filter.py").read_text("utf8")
if "h264_mf" not in transform or "libx264" in transform:
    raise SystemExit("Apply the Media Foundation adapter to hpr/video_filter.py first")

# Never analyze the development wheel. It carries a separate FFmpeg and
# x264/x265 dependency chain. Preserve the approved, independently replaceable
# package in its original layout after the normal binary analysis is complete.
manifest = json.loads((media/"source/runtime-audit.json").read_text("utf8"))["files"]
if not manifest or not (runtime/"av/__init__.py").is_file():
    raise SystemExit("Missing release media runtime")
media_files = []
for key, info in sorted(manifest.items()):
    relative = Path(key)
    if relative.is_absolute() or ".." in relative.parts or relative.parts[0] not in ("av", "av-19.1.0.dist-info"):
        raise SystemExit(f"Unexpected audited media path {key}")
    source = runtime/relative
    if source.is_symlink() or source.resolve(strict=True) != source:
        raise SystemExit(f"Unsafe media path {key}")
    with source.open("rb") as fp:
        if file_digest(fp, "sha256").hexdigest() != info["sha256"]:
            raise SystemExit(f"Release media input changed. Review and refresh runtime-audit.json for {key}")
    media_files.append((str(relative), str(source), "DATA"))

# Use our NumPy 2.3.5 wheel built with its bundled LAPACK implementation.
# Extract it only under PyInstaller's temporary work tree. Do not change the
# local virtual environment or use the separate wheel's bundled MSVCP DLL.
numeric = Path(workpath).resolve() / "numeric"
profile = json.loads((media / "numeric/build-info.json").read_text("utf8"))
wheel = media / "numeric/numpy-2.3.5-cp312-cp312-win_amd64.whl"
with wheel.open("rb") as fp:
    if file_digest(fp, "sha256").hexdigest() != profile["sha256"]:
        raise SystemExit("Unexpected NumPy release wheel. Check numeric/build-info.json")
with ZipFile(wheel) as archive:
    for member in archive.infolist():
        rel = Path(member.filename)
        if rel.is_absolute() or ".." in rel.parts or rel.parts[0] not in ("numpy", "numpy-2.3.5.dist-info"):
            raise SystemExit("Unexpected member in the release wheel")
        if not {"tests", "doc", "docsrc"}.intersection(rel.parts):
            archive.extract(member, numeric)
sys.path.insert(0,str(numeric))

analysis = Analysis(
    [str(root/"scripts/engine_entry.py")],
    pathex=[str(numeric),str(root)], binaries=[], datas=[],
    hiddenimports=["importlib.abc", "importlib.machinery", "PIL._imagingft", "PIL._imagingcms",
                   "PIL._webp", "PIL.ImageDraw", "PIL.ImageFont", "PIL.DdsImagePlugin"],
    excludes=["av", "tkinter", "_tkinter", "PIL._imagingtk", "PIL.ImageTk", "PIL.AvifImagePlugin", "PIL._avif",
              "IPython", "pytest", "pip", "pydoc", "setuptools", "numpy.tests", "numpy.testing", "numpy.f2py",
              "matplotlib", "scipy", "PyInstaller", "test", "tests"],
    noarchive=False, optimize=0,
)
# On Windows 10+ UCRT is a system component. Leave the separately licensed
# Microsoft VC++ redistributable with the system, too. Never pull Windows
# runtime shims out of some unrelated application's PATH entry.
def supplied_by_windows(item):
    name = Path(item[0]).name.lower()
    return name.startswith(("api-ms-win-", "ext-ms-win-")) or name in {
        "ucrtbase.dll", "vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll",
    }

analysis.binaries = [item for item in analysis.binaries if not supplied_by_windows(item)]
allowed = [Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve(), Path(workpath).resolve()]
for name, source, kind in [*analysis.binaries,*analysis.datas]:
    if not any(Path(source).resolve().is_relative_to(prefix) for prefix in allowed):
        raise SystemExit(f"Unexpected dependency outside the Python build and work folders: {name}")
    if Path(name).parts[0].casefold() == "numpy" and not Path(source).resolve().is_relative_to(numeric):
        raise SystemExit("Unexpected competing NumPy build")
    normalized = name.replace("\\","/").lower()
    if (normalized.startswith(("numpy.libs/", "av/", "av.libs/", "av-", "workspace/", "backup/", "resource_map/", "tools/"))
            or normalized.endswith((".bin",".bndl",".bik",".bk2",".sqlite",".sqlite3",".db",".sps"))
            or re.search(r"(^|/)(?:av(?:codec|format|device|filter|util)-|sw(?:scale|resample)-|"
                         r"(?:lib)?(?:x264|x265|openh264|dav1d)|radvideo|bink|ffmpeg|ffprobe)",normalized)):
        raise SystemExit(f"Unexpected payload in automatic collection: {name}")
from PyInstaller.utils.win32.versioninfo import (
    VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct, VarFileInfo, VarStruct,
)
release = json.loads((root/"web/package.json").read_text("utf-8"))["version"]
if not re.fullmatch(r"\d+\.\d+\.\d+", release):
    raise SystemExit("Expected a numeric release version")
file_version = (*map(int,release.split(".")), 0)
pe_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=file_version, prodvers=file_version, mask=63, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0,0)),
    kids=[
        StringFileInfo([StringTable("040904b0", [
            StringStruct("FileDescription","HPR Studio Engine"),
            StringStruct("ProductName","HPR Studio"),
            StringStruct("OriginalFilename","HprEngine.exe"),
            StringStruct("FileVersion",release + ".0"),
            StringStruct("ProductVersion",release),
        ])]),
        VarFileInfo([VarStruct("Translation",[0x409,1200])]),
    ],
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz, analysis.scripts, [("X utf8", None, "OPTION")],
    name="HprEngine", exclude_binaries=True, console=True, icon=str(root/"branding/HprStudio.ico"), version=pe_info,
    contents_directory="_internal", debug=False, strip=False, upx=False,
)
assembled = COLLECT(exe, analysis.binaries, analysis.datas, media_files, strip=False, upx=False, name="engine")
