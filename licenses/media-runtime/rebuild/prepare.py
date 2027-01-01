"""Unpack the selected LGPL build inputs safely. Does not install into the active Python."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
from zipfile import ZipFile

from sources import SOURCE, TEMP, DIST, check, digest


def tar_exe():
    candidates = [shutil.which("bsdtar"), shutil.which("tar")]
    for path in candidates:
        if path and "zstd" in subprocess.check_output([path,"--version"], text=True).lower():
            return path
    raise RuntimeError("Need a libarchive bsdtar binary with zstd support")


def keep(path: Path, data: bytes):
    if not any(path.resolve().is_relative_to(folder.resolve()) for folder in (DIST,TEMP)):
        raise ValueError("Not a local runtime build path")
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with path.open("xb") as f:
            f.write(data)
    if path.read_bytes() != data:
        raise RuntimeError("Refusing to overwrite a differing file: " + path.name)


def unpack_tools():
    exe = tar_exe()
    for key, member in [("make","usr/bin/make.exe"), ("nasm", "mingw64/bin/nasm.exe"),
                        ("pkgconf","mingw64/bin/pkg-config.exe"), ("pkgconf","mingw64/bin/libpkgconf-8.dll")]:
        out = subprocess.check_output([exe, "-xOf", str(check(key)), member])
        if not out.startswith(b"MZ") or len(out)>8_000_000:
            raise ValueError("Unexpected build tool " + key)
        keep(TEMP/"bin"/Path(member).name, out)


def unpack_pyav():
    exe = tar_exe()
    with ZipFile(check("av")) as src:
        pkg = src.read(next(n for n in src.namelist() if n.startswith("pkg-")))
        meta = src.read(next(n for n in src.namelist() if n.startswith("info-")))
    def get(data, member):
        return subprocess.check_output([exe,"-xOf","-",member], input=data)
    files = json.loads(get(meta,"info/paths.json"))["paths"]
    for f in files:
        rel = PurePosixPath(f["_path"])
        if rel.parts[:2] != ("Lib","site-packages") or "__pycache__" in rel.parts or rel.suffix == ".pyc":
            continue
        if rel.parts[2] not in {"av", "av-19.1.0.dist-info"} or ".." in rel.parts:
            raise ValueError("Unexpected package path")
        if f["path_type"] != "hardlink":
            raise ValueError("Unexpected link")
        content = get(pkg, str(rel))
        if hashlib.sha256(content).hexdigest() != f["sha256"]:
            raise ValueError("Incorrect conda package file hash")
        keep(DIST/"runtime"/Path(*rel.parts[2:]), content)
    for item in subprocess.check_output([exe,"-tf","-"],input=meta).decode().splitlines():
        relative = PurePosixPath(item)
        if relative.parts[:2] in (("info","recipe"),("info","licenses")) or item in ("info/index.json", "info/hash_input.json"):
            if ".." in relative.parts or not relative.is_relative_to("info"):
                raise ValueError("Unexpected recipe path")
            keep(SOURCE/"av-conda"/Path(*relative.parts[1:]), get(meta,item))
    recipe = (SOURCE/"av-conda/recipe/recipe.yaml").read_text("utf8")
    if digest(check("av_source")) not in recipe:
        raise ValueError("PyAV source does not match conda-forge build recipe")


def unpack_dav1d():
    exe = tar_exe()
    for key in ("dav1d", "dav1d_headers"):
        with ZipFile(check(key)) as src:
            pkg = src.read(next(n for n in src.namelist() if n.startswith("pkg-")))
            meta = src.read(next(n for n in src.namelist() if n.startswith("info-")))
        def get(data, member):
            return subprocess.check_output([exe, "-xOf", "-", member], input=data)
        for item in json.loads(get(meta,"info/paths.json"))["paths"]:
            rel = PurePosixPath(item["_path"])
            if not rel.is_relative_to("Library") or ".." in rel.parts or item["path_type"] != "hardlink":
                raise ValueError("Unexpected dav1d package file")
            raw = get(pkg,str(rel))
            if hashlib.sha256(raw).hexdigest() != item["sha256"]:
                raise ValueError("Bad conda member")
            if rel.name=="dav1d.pc":
                lines = raw.decode("utf8").splitlines()
                lines[0] = "prefix=../dav1d"
                raw = ("\n".join(filter(None, lines))+"\n").encode()
            keep(TEMP/"dav1d"/Path(*rel.parts[1:]),raw)
        if key == "dav1d":
            for item in subprocess.check_output([exe,"-tf","-"],input=meta).decode().splitlines():
                rel = PurePosixPath(item)
                if rel.parts[:2] in (("info","recipe"),("info","licenses")) or item in ("info/index.json", "info/hash_input.json"):
                    if ".." in rel.parts or not rel.is_relative_to("info"):
                        raise ValueError("Unexpected dav1d recipe member")
                    keep(SOURCE/"dav1d-conda"/Path(*rel.parts[1:]), get(meta,item))
    recipe = (SOURCE/"dav1d-conda/recipe/recipe.yaml").read_text("utf8")
    if digest(check("dav1d_source")) not in recipe:
        raise ValueError("Wrong dav1d source for recipe")


def extract(key, folder, *, suffix=""):
    archive = check(key)
    target = TEMP / (folder+suffix)
    marker = TEMP / (folder+suffix+".extracted")
    if target.is_dir() and marker.is_file() and marker.read_text("ascii") == digest(archive):
        return
    if target.exists():
        raise FileExistsError(f"Incomplete or unknown source tree at {target}")
    with tarfile.open(archive) as src:
        members = src.getmembers()
        if not all(PurePosixPath(member.name).is_relative_to(folder) and ".." not in PurePosixPath(member.name).parts for member in members):
            raise ValueError("Unexpected source layout")
        if suffix:
            members = [member.replace(name=folder+suffix+member.name[len(folder):],deep=False) for member in members]
        src.extractall(TEMP, members=members, filter="data")
    marker.write_text(digest(archive), "ascii")
    print(key, len(members), "source files", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true")
    opts = parser.parse_args()
    unpack_tools()
    unpack_pyav()
    extract("zlib","zlib-1.4")
    if opts.baseline:
        extract("ffmpeg","ffmpeg-9.1")
    else:
        unpack_dav1d()
        extract("ffmpeg","ffmpeg-9.1", suffix="-av1")


if __name__ == "__main__":
    main()
