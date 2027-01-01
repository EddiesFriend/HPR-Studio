"""Fetch the exact public inputs for an isolated 64-bit Windows build.
No installer or package manager. Nothing is extracted into a Python environment.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import urllib.request

ROOT = Path(__file__).resolve().parents[3]
TEMP = ROOT / "tmp/media-runtime"
SOURCE = ROOT / "tools/media-runtime/source"
ART = ROOT / "evidence/media-runtime"
HERE = Path(__file__).resolve().parent
DIST = ROOT / "tools/media-runtime"
FILES = {
    "dav1d_source": ("https://code.videolan.org/videolan/dav1d/-/archive/1.5.5/dav1d-1.5.5.tar.gz",
                     "76ad07ab121d68407b64a6f50f540c90ca0b066d178bdc9adbea14acf4ce25a9", 3_000_000),
    "dav1d_headers": ("https://conda.anaconda.org/conda-forge/win-64/dav1d-devel-1.5.5-h7a3f0e1_0.conda",
                      "cd18b4e598b2ea2144a40d33ec82ee0675f0cfc88bae70e5eee76e11d5d815dc", 34_128),
    "dav1d": ("https://conda.anaconda.org/conda-forge/win-64/libdav1d7-1.5.5-h7a3f0e1_0.conda",
              "51e0bb208b7a2209b74e3169eb28fd3c2ccc7748f9c8e636769f0e509180f23f", 713_337),
    "pkgconf": ("https://repo.msys2.org/mingw/mingw64/mingw-w64-x86_64-pkgconf-1~3.0.12-1-any.pkg.tar.zst",
                "944dbd88c54d9371426b7108db7accb41f0c1c06d3942314fb09513eee06c428", 1_500_000),
    "ffmpeg": ("https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz",
               "1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433", 20_000_000),
    "zlib": ("https://github.com/madler/zlib/releases/download/v1.4/zlib-1.4.tar.gz",
             "02dd159783677a749c04adbdd02b55b8a2bcc7e054f51b76b549199a916ad584", 1_507_140),
    "av_source": ("https://files.pythonhosted.org/packages/63/8f/2fde0455ca6da60fbb9a6f0e0d6b90f969ebd017207ffe83f4b5991513aa/av-19.1.0.tar.gz",
                  "ad3b5d28670c1fe1ea8d4754f723ed9a05748fc882ff1af41455c9c76e6262b8", 4_253_410),
    "av": ("https://conda.anaconda.org/conda-forge/win-64/av-19.1.0-np2py312he4a3fa3_0.conda",
           "eb5fdc5e2df1992210280aec8a0d721e786fbeaa905c7d283b4e624ae450203f", 848_603),
    "make": ("https://repo.msys2.org/msys/x86_64/make-4.4.1-3-x86_64.pkg.tar.zst",
             "af0bdba17f06fe037f0194069adaa31a8fe45f1a11381501896aea1fae37bd5d", 1_500_000),
    "nasm": ("https://repo.msys2.org/mingw/mingw64/mingw-w64-x86_64-nasm-3.02-1-any.pkg.tar.zst",
             "63493c3f1ee2ea71727acfc338c53a6f5a18d1c2c21cdb5d39dea227756e2fe4", 3_000_000),
}


def digest(path: Path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def path_for(key: str) -> Path:
    folder = SOURCE if key in ("av_source", "ffmpeg", "zlib", "dav1d_source") else TEMP/"downloads"
    return folder / FILES[key][0].rsplit("/", 1)[-1]


def check(key: str) -> Path:
    path = path_for(key)
    if not path.is_file() or path.is_symlink() or digest(path) != FILES[key][1]:
        raise ValueError("Expected verified input: " + path.name)
    return path


def fetch(key: str) -> dict:
    url, sha, cap = FILES[key]
    final = path_for(key)
    final.parent.mkdir(exist_ok=True, parents=True)
    if not final.exists():
        request = urllib.request.Request(url, headers={"User-Agent": "HPR-Studio-LGPL-source-check/1.0"})
        with NamedTemporaryFile(dir=TEMP, delete=False) as stage:
            part = Path(stage.name)
            with urllib.request.urlopen(request, timeout=45) as response:
                if not response.geturl().startswith("https://") or response.status != 200:
                    raise ValueError("Unexpected upstream transport")
                while chunk := response.read(128*1024):
                    if stage.tell()+len(chunk) > cap:
                        raise ValueError("Download exceeds limit for " + key)
                    stage.write(chunk)
        if digest(part) != sha:
            raise RuntimeError("Digest mismatch on " + key)
        part.rename(final)
    path = check(key)
    print(key, "verified", path.stat().st_size, flush=True)
    return dict(name=key, url=url, sha256=sha, size=path.stat().st_size,
                path=path.relative_to(ROOT).as_posix())


def main():
    for p in (TEMP, ART, SOURCE):
        p.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(fetch, FILES))
    (ART/"public-inputs.json").write_text(json.dumps(rows, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
