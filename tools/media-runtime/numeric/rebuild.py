"""Rebuild the optional external-BLAS-free NumPy wheel from official pinned PyPI inputs."""
import argparse
from hashlib import file_digest
import tarfile
import urllib.request
import venv
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys


def digest(path):
    with path.open("rb") as fp:
        return file_digest(fp,"sha256").hexdigest()


def stage():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target",type=Path,help="New build directory")
    parser.add_argument("--inputs",type=Path,help="Directory containing the seven pinned input files")
    parser.add_argument("--offline",action="store_true",help="Require all inputs locally")
    args = parser.parse_args()
    if os.name!="nt" or sys.version_info[:2]!=(3,12) or sys.maxsize<=2**32:
        raise SystemExit("Use a Windows x64 CPython 3.12 interpreter")
    path = args.target.resolve()
    path.mkdir(parents=True,exist_ok=False)
    data = path/"downloads"
    data.mkdir()
    for k in ("TEMP","TMP","TMPDIR","HOME"):
        os.environ[k] = str(path)
    records = json.loads(Path(__file__).with_name("inputs.json").read_text("utf8"))
    wheels = []
    for row in records:
        name = row["filename"]
        if Path(name).name!=name or not row["url"].startswith("https://files.pythonhosted.org/"):
            raise ValueError("Unexpected source record")
        dest = data/name
        if args.inputs and (args.inputs/name).is_file():
            shutil.copyfile(args.inputs/name,dest)
        elif args.offline:
            raise FileNotFoundError(name)
        else:
            req = urllib.request.Request(row["url"],headers={"User-Agent":"HPR-Studio-source-build/1.0"})
            with urllib.request.urlopen(req,timeout=60) as resp:
                if resp.status!=200 or not resp.geturl().startswith("https://files.pythonhosted.org/"):
                    raise RuntimeError("Unexpected PyPI response")
                with dest.open("xb") as fp:
                    fp.write(resp.read(row["size"]+1))
        if dest.stat().st_size!=row["size"] or digest(dest)!=row["sha256"]:
            raise ValueError("Incorrect source bytes: "+name)
        if name.endswith(".whl"):
            wheels.append(str(dest))
    venv.EnvBuilder(with_pip=False).create(path/"env")
    subprocess.run([sys.executable,"-I","-B","-m","pip","--python",str(path/"env/Scripts/python.exe"),
                    "install","--disable-pip-version-check","--no-compile","--no-index","--no-deps",
                    "--no-cache-dir",*wheels],cwd=path,check=True)
    with tarfile.open(data/"numpy-2.3.5.tar.gz") as archive:
        archive.extractall(path,filter="data")
    return path



def launch():
    home = LAB/"env/Scripts"
    out = LAB/"wheels"
    out.mkdir(exist_ok=True)
    src = LAB/"numpy-2.3.5"
    vswhere = Path(os.environ["ProgramFiles(x86)"])/"Microsoft Visual Studio/Installer/vswhere.exe"
    rows = subprocess.check_output([str(vswhere), "-all","-products","*","-requires",
                                    "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                                    "-property","installationPath","-utf8"],encoding="utf8").splitlines()
    vc = Path(rows[0])/"VC"
    vcver = (vc/"Auxiliary/Build/Microsoft.VCToolsVersion.default.txt").read_text().strip()
    vc = vc/"Tools/MSVC"/vcver
    kits = Path(os.environ["ProgramFiles(x86)"])/"Windows Kits/10"
    sdk = max((p.name for p in (kits/"Include").glob("10.*") if (p/"um/windows.h").is_file()),
              key=lambda x:tuple(map(int,x.split("."))))
    win = Path(os.environ["SystemRoot"])
    env = {k:os.environ[k] for k in ("SYSTEMROOT","WINDIR","COMSPEC","PATHEXT","SYSTEMDRIVE",
                                     "NUMBER_OF_PROCESSORS","PROCESSOR_ARCHITECTURE","ProgramFiles(x86)",
                                     "ProgramFiles","ProgramW6432") if k in os.environ}
    temp = LAB/"work"
    temp.mkdir(exist_ok=True)
    base = Path(sys.base_prefix)
    env.update(CC="cl",CXX="cl",TEMP=str(temp),TMP=str(temp),TMPDIR=str(temp),HOME=str(temp),
               USERPROFILE=str(temp),PYTHONUTF8="0",PYTHONIOENCODING="utf-8",PYTHONDONTWRITEBYTECODE="1",
               PYTHONNOUSERSITE="1",VSLANG="1033",VSCMD_ARG_TGT_ARCH="x64",VSCMD_ARG_HOST_ARCH="x64",
               PATH=os.pathsep.join(map(str,[home,vc/"bin/Hostx64/x64",kits/"bin"/sdk/"x64",
                                                base,base/"DLLs",win/"System32",win])),
               INCLUDE=os.pathsep.join(map(str,[vc/"include",base/"include"]+
                                            [kits/"Include"/sdk/x for x in ("ucrt","shared","um","winrt","cppwinrt")])),
               LIB=os.pathsep.join(map(str,[vc/"lib/x64",base/"libs",kits/"Lib"/sdk/"ucrt/x64",kits/"Lib"/sdk/"um/x64"])))
    args = ["-Dallow-noblas=true","-Dblas-order=blas","-Dlapack-order=lapack",
            "-Ddisable-svml=true","-Ddisable-intel-sort=true","-Ddisable-highway=true","-Dcpu-dispatch=AVX2"]
    opts = {"setup-args":args,"build-dir":str(LAB/"build"),"compile-args":["-j4"]}
    body = "import mesonpy; print(mesonpy.build_wheel("+repr(str(out))+",config_settings="+repr(opts)+"))"
    with (LAB/"compile.log").open("wb") as log:
        result = subprocess.run([str(home/"python.exe"),"-I","-B","-c",body],cwd=src,env=env,stdout=log,
                                stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW|
                                subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    print((LAB/"compile.log").read_text("utf8",errors="replace")[-1200:],flush=True)
    if result.returncode:
        raise SystemExit(result.returncode)
    (LAB/"toolchain.json").write_text(json.dumps(dict(msvc=vcver,sdk=sdk,setup=args),indent=2))


if __name__=="__main__":
    LAB = stage()
    launch()
    wheel = next((LAB/"wheels").glob("*.whl"))
    info = json.loads((LAB/"toolchain.json").read_text("utf8"))
    info.update(filename=wheel.name,sha256=digest(wheel),size=wheel.stat().st_size)
    (LAB/"build-info.json").write_text(json.dumps(info,indent=2)+"\n", encoding="utf8")
    print("Rebuilt",wheel,flush=True)
