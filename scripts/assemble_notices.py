"""Assemble a fresh, offline Windows x64 notice set from reviewed inputs."""
from __future__ import annotations

import argparse
import json
import stat
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
BASE = Path("tmp/engine_package/release-licenses")
OUTPUT = Path("tmp/licensed-release/licenses")
SUMS = "SHA256SUMS.txt"
# Includes the reviewed media rebuild scripts and archives. Re-audit before changing.
BASE_SHA256 = "54d21b3e17e390db544f969776a9cb41f6f375b3c3c27e6654093c3ad8c01e72"
EXTRAS = (
    (("CPython",), "CPython 第三方许可附录",
     "python/cpython/INCORPORATED-3.12.16.txt", "CPython",
     "https://github.com/python/cpython/blob/v3.12.16/Doc/license.rst#L298",
     "d4f3b2147ce2d4b6a4671b208523669923778b9a3f609aab753c41d34540698a"),
    (("pillow",), "Pillow 内置 Raqm 的 MIT 许可",
     "python-pillow/Pillow/RAQM-13.0.0.txt", "Python/pillow",
     "https://github.com/python-pillow/Pillow/blob/13.0.0/src/thirdparty/raqm/COPYING",
     "f6baa5c872ed0c35cde377735f930d97a23e08065d87cf34d766b3aad5beed1e"),
    (("CPython", "pillow"), "CPython 与 Raqm 的 Unicode 数据许可",
     "unicode-org/Unicode/UNICODE-LICENSE-V3.txt", "CPython",
     "https://www.unicode.org/license.txt",
     "e7a93b009565cfce55919a381437ac4db883e9da2126fa28b91d12732bc53d96"),
    (("ffmpeg",), "FFmpeg 内部组件的补充署名与许可",
     "FFmpeg/FFmpeg/ADDITIONAL-NOTICES-9.1.txt", "media-runtime/licenses/FFmpeg",
     "https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz",
     "161c58de667abf74f4672b61210c8c5f7a665955c94f86c0c61b67519d20716f"),
)


def local(path: Path) -> Path:
    """Keep reads and writes in this project without following redirects."""
    rel = (ROOT / path).relative_to(ROOT)
    if not rel.parts or rel.parts[0].casefold() in {"backup", "workspace"}:
        raise ValueError(f"Invalid release path: {rel}")
    current = ROOT
    for name in rel.parts:
        if name.endswith((" ", ".")) or ":" in name or Path(name).is_reserved():
            raise ValueError(f"Invalid path component: {name}")
        current /= name
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Redirected path: {current}")
    return current


def paths(directory: Path) -> set[str]:
    result = set()
    for path in directory.iterdir():
        if local(path).is_dir():
            result.update(path.name + "/" + name for name in paths(path))
        else:
            result.add(path.name)
    return result


def verified(path: Path, digest: str) -> bytes:
    data = local(path).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256: {path}")
    return data


def dependencies(components: list[dict], data: dict[str, bytes]) -> None:
    web = json.loads(local(Path("web/package-lock.json")).read_bytes())["packages"]
    lock = local(Path("requirements-lock.txt")).read_text("utf-8-sig").lower().splitlines()
    sdk = Path("tools/wv2")
    version = ElementTree.parse(local(sdk / "Microsoft.Web.WebView2.nuspec")).findtext(".//{*}version")
    names = {row["name"] for row in components if row["scope"].startswith("web-")}
    manifest = json.loads(local(Path("web/package.json")).read_bytes())
    if manifest["dependencies"] != web[""]["dependencies"] or not set(manifest["dependencies"]) <= names:
        raise ValueError("Review front-end dependency changes")
    for item in components:
        name, scope, declared = item["name"], item["scope"], item["version"]
        if scope.startswith("web-") and web["node_modules/" + name]["version"] != declared:
            raise ValueError(f"Review front-end notice: {name}")
        if name in {"pillow", "psutil", "av", "numpy", "pyinstaller"} and f"{name}=={declared}" not in lock:
            raise ValueError(f"Review Python notice: {name}")
        if scope == "webview2-sdk":
            if version != declared:
                raise ValueError("Review WebView2 version")
            for dll, digest in item["sdk_binary_sha256"].items():
                folder = "lib/net462" if dll.endswith(".Core.dll") else "runtimes/win-x64/native"
                verified(sdk / folder / dll, digest)
            for row in item["notices"]:
                verified(sdk / Path(row["file"]).name, row["sha256"])
        if scope == "media":
            source = item["source"]
            payload = data["media-runtime/source/" + source["url"].rsplit("/", 1)[1]]
            if len(payload) != source["size"] or sha256(payload).hexdigest() != source["sha256"]:
                raise ValueError(f"Review media source: {name}")
        for row in item.get("notices", []):
            payload = data[row["file"]]
            if len(payload) != row["size"] or sha256(payload).hexdigest() != row["sha256"]:
                raise ValueError(f"Review notice: {row['file']}")


def assemble(base: Path = BASE) -> dict[str, bytes]:
    base = local(base)
    manifest = verified(base / SUMS, BASE_SHA256).decode("utf-8")
    files = {name: digest for digest, name in (line.split("  ", 1) for line in manifest.splitlines())}
    if paths(base) != set(files) | {SUMS}:
        raise ValueError("Unexpected or missing files in the reviewed notice set")
    data = {name: verified(base / name, digest) for name, digest in files.items()}
    inventory = json.loads(data["components.json"])
    items = inventory["components"]
    credits = ["", "## 补充署名与许可", ""]
    for owners, title, source, folder, url, digest in EXTRAS:
        name = folder + "/" + Path(source).name
        payload = verified(Path("research/external") / source, digest)
        data[name] = payload
        record = {"file": name, "url": url, "size": len(payload), "sha256": digest}
        for owner in owners:
            item, = (row for row in items if row["name"] == owner)
            item.setdefault("notices", []).append(record)
        credits.append(f"- [{title}]({name}) · [来源]({url})")
    dependencies(items, data)
    data["components.json"] = (json.dumps(inventory, indent=2) + "\n").encode()
    data["THIRD-PARTY-NOTICES.md"] += ("\n".join(credits) + "\n").encode()
    data["media-runtime/licenses/NOTICE.md"] += (
        "\n[FFmpeg 内部组件的其他许可和署名](FFmpeg/ADDITIONAL-NOTICES-9.1.txt) 随本目录提供。\n"
    ).encode()
    data[SUMS] = "".join(f"{sha256(data[path]).hexdigest()}  {path}\n"
                         for path in sorted(data, key=str.casefold)).encode()
    return data


def check(directory: Path, data: dict[str, bytes]) -> None:
    directory = local(directory)
    unexpected = paths(directory) ^ set(data)
    if unexpected:
        raise ValueError(f"Unexpected or missing files: {sorted(unexpected)[:3]}")
    for name, payload in data.items():
        verified(directory / name, sha256(payload).hexdigest())


def publish(destination: Path, data: dict[str, bytes], base: Path = BASE) -> Path:
    target = local(destination)
    parts = [name.casefold() for name in target.relative_to(ROOT).parts]
    if parts[0] not in {"tmp", "dist", "build", "release", "releases"} or target.name != "licenses":
        raise ValueError("Use a new licenses subdirectory under tmp, build, dist, release or releases")
    if target.is_relative_to(local(base)) or any(
            p in {"backup", "workspace", "engine", "licenses"} or p.startswith("release-licenses")
            for p in parts[:-1]):
        raise ValueError(f"Protected release path: {target}")
    if target.exists():
        raise FileExistsError(f"Will not overwrite {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="notice-", dir=target.parent) as scratch:
        stage = Path(scratch) / "licenses"
        for name, payload in data.items():
            path = local(stage / name)
            if not path.is_relative_to(stage):
                raise ValueError(f"Not a relative notice path: {name}")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(payload)
        check(stage, data)
        stage.rename(target)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=BASE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, default=OUTPUT)
    mode.add_argument("--check", type=Path, help="Read-only verification of an assembled licenses folder")
    args = parser.parse_args()
    try:
        data = assemble(args.base)
        if args.check:
            check(args.check, data)
            folder = local(args.check)
        else:
            folder = publish(args.output, data, args.base)
    except (OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Verified {len(data)} files in {folder.relative_to(ROOT)}")
    print(f"SHA-256 ({SUMS}): {sha256(data[SUMS]).hexdigest()}")


if __name__ == "__main__":
    main()
