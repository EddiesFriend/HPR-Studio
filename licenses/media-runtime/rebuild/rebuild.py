"""Rebuild in a NEW target. No installation or mutation of this copy.
Python 3.12 x64, Git for Windows, MSVC + Windows SDK, bsdtar with zstd.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.dont_write_bytecode=True
from sources import FILES, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path,help="A new, non-existing work directory")
    parser.add_argument("--inputs",type=Path,help="Optional directory of the six verified conda/MSYS2 inputs")
    parser.add_argument("--offline",action="store_true",help="Fail before building if any cached input is absent")
    parser.add_argument("-j",type=int,choices=range(1,17),default=4)
    args = parser.parse_args()
    if os.name!="nt" or sys.version_info[:2]!=(3,12) or sys.maxsize<=2**32:
        raise SystemExit("Use a CPython 3.12 x64 interpreter on Windows")
    here = Path(__file__).resolve().parent
    source = here.parent/"source"
    if not source.is_dir():
        raise SystemExit("Keep rebuild and source side by side")
    root = args.target.resolve()
    root.mkdir(parents=True,exist_ok=False)
    dist = root/"tools/media-runtime"
    scripts = dist/"rebuild"
    temp = root/"tmp/media-runtime"
    for folder in (dist/"source",scripts,temp/"downloads"):
        folder.mkdir(parents=True,exist_ok=True)
    for name in ("sources.py","prepare.py","build.py","rebuild.py"):
        shutil.copyfile(here/name,scripts/name)
    for key,(url,sha,_) in FILES.items():
        name = url.rsplit("/",1)[1]
        included = key in ("ffmpeg","av_source","dav1d_source","zlib")
        parent = source if included else args.inputs
        if parent and (parent/name).is_file():
            if digest(parent/name)!=sha:
                raise ValueError("Invalid source digest for "+name)
            destination = (dist/"source" if included else temp/"downloads")/name
            shutil.copyfile(parent/name,destination)
        elif included or args.offline:
            raise SystemExit("Missing verified input "+name)
    env = dict(os.environ)
    env.update(TEMP=str(temp),TMP=str(temp),TMPDIR=str(temp),HOME=str(temp),
               PYTHONDONTWRITEBYTECODE="1",PYTHONNOUSERSITE="1")
    for name,argv in [("sources.py",[]),("prepare.py",[]),("build.py",["all","-j",str(args.j)])]:
        subprocess.run([sys.executable,"-B",str(scripts/name),*argv],cwd=root,
                       check=True,env=env,creationflags=subprocess.CREATE_NO_WINDOW)
    print("Rebuilt modules:",dist/"runtime",flush=True)


if __name__=="__main__":
    main()
