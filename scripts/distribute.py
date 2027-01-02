"""Offline, allowlisted Windows x64 distribution from a finished HPR Studio build."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import struct
from uuid import uuid4
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

ROOT = Path(__file__).resolve().parents[1]
VERSION = "1.3.3"
APP, SOURCE = "HPR Studio", "HPR Studio Source"
STEM = f"HPR-Studio-v{VERSION}-"
APP_ZIP, SOURCE_ZIP = STEM + "Windows-x64.zip", STEM + "Source.zip"
SUMS, FILES, SOURCES = "SHA256SUMS.txt", "FILES-SHA256.txt", "SOURCE-SHA256.txt"
DOCS = ("USER_GUIDE.md", "USER_GUIDE_EN.md", "RELEASE_NOTES.md", "LICENSE", "PLATE_GLYPHS_OFL.txt")
HOST = APP + ".exe"
DLLS = ("Microsoft.Web.WebView2.Core.dll", "WebView2Loader.dll")
DEFAULT_LICENSES = Path("tmp/licensed-release/licenses")
BASE = Path("tmp/engine_package/release-licenses")
BASE_SHA = "54d21b3e17e390db544f969776a9cb41f6f375b3c3c27e6654093c3ad8c01e72"
NOTICE_SHA = "bc1fe439770e75622ca5191cb78501eb9b200db22d4cf098736bbdb1f67756e1"
# Hash of sorted relative paths, joined with LF (no trailing LF). Review dependency changes.
ENGINE_NAMES_SHA = "01a365cc6bb8db0fa1c88a2fc998378ffa6ecd33dfe41d78ca79015e7831a945"
RUNTIME_AUDIT = "media-runtime/source/runtime-audit.json"
BASE_DELTA = (SUMS, "components.json", "THIRD-PARTY-NOTICES.md", "media-runtime/licenses/NOTICE.md")
SUPPLEMENTS = {
    "python/cpython/INCORPORATED-3.12.16.txt": "CPython",
    "python-pillow/Pillow/RAQM-13.0.0.txt": "Python/pillow",
    "unicode-org/Unicode/UNICODE-LICENSE-V3.txt": "CPython",
    "FFmpeg/FFmpeg/ADDITIONAL-NOTICES-9.1.txt": "media-runtime/licenses/FFmpeg",
}
STAMP = (2027, 1, 1, 0, 0, 0)
Bundle = dict[str, bytes]


def names(prefix: str, items: str, suffix: str = "") -> set[str]:
    return {prefix + name + suffix for name in items.split()}


MAPS = names("RESOURCE_MAP/", """
    decals events framing guides loading startup stock variant_names verification videos
""", ".json")
BACKEND = names("hpr/", """
    hud hud_alias hud_icons equipment_art peak_palette plate plate_api sharing sharing_codec
    __init__ annotations auto_quality dashboard dashboard_font dashboard_api dashboard_bundle dashboard_style bcn bulk cache catalog category_icon changes decal_labels decals discovery
    edits event_check exports framing images installation library loading location matcher media
    overrides pairing picker_state server snapshot stock store tasks vault video video_filter video_rad
""", ".py")
HOST_SRC = names("native/", """
    Browser.cs Dialogs.cs Language.cs Engine.cs ExportLocator.cs Program.cs StudioWindow.cs Welcome.cs
    app.manifest build.ps1
""") | {"branding/HprStudio.ico"}
FRONT = (names("web/", "index.html package.json package-lock.json tsconfig.json vite.config.ts")
         | names("web/src/", "hudScene hudTransfer plate plateModels platePaint plateTemplates plateFit plateUS plateUSGlyphs plateCN plateCNGlyphs plateJP plateJPGlyphs plateGlyph sharing api quality useQuality readoutColour dashboard dashboardFonts dashboardArt dashboardPaint dashboardScene compose framing guides main model navigation studio variants shuffle locale display uiEnglish engineEnglish resourceEnglish", ".ts")
         | names("web/src/", "App.vue theme.css plate.css sharing.css")
         | names("web/src/components/", """
             PlateDesigner PlateProperties Sharing Annotate BackupPrompt Backups DashboardDesigner DashboardProperties DashboardStage ReadoutControls ReadoutFont ReadoutColour Choice Dial Editor EventRows Export Gallery History Home ImportGroup
             Inspector MapView Mark Modal Pending PictureStage QualityControl Player QuickFind Research Review
             SchemeForm Schemes Settings Shot Startup VariantSelect Viewer
         """, ".vue"))
ENGINE_SRC = BACKEND | {"branding/HprStudio.ico", "web/package.json"} | names("scripts/", "engine_entry.py HprEngine.spec build_engine.ps1") | {
    "requirements-lock.txt", "tools/media-runtime/numeric/build-info.json",
    "tools/media-runtime/source/runtime-audit.json",
}
TESTS = names("tests/test_", """
    hud_layers hud_integration hud_icons peak_palette plate plate_integration sharing
    annotations assemble_notices bulk cache cache_options category_icon change_detection
    dashboard_bundle dashboard_style dashboard_font auto_quality loading_quality texture_quality dashboard_integration dashboard_layers decal_evidence decals discovery distribute event_check exports framing icon_edges integrity_boundary loading_limits
    matcher on_demand overrides pairing poster_rules safety_followup server stock studio_guard studio_library
    studio_media studio_media_images studio_queue studio_recovery studio_snapshots studio_store
    studio_versions vault vault_category video
""", ".py")
# Only first-party helpers needed by the tests. Never enumerate research/, tmp/ or evidence/.
HELPERS = (names("research/", "qa_studio_fixtures.py loading.py loading/study.py")
           | names("research/decals/", """
               bright build_map channel_probe grid_evidence layout match_grid measure positions ramp rectangle
           """, ".py")
           | names("research/decals/", "captions.tsv placements.tsv positions.tsv")
           | names("research/mapping/", "containers geography verify_event_check", ".py")
           | names("research/stock/", "audit manifest", ".py"))
CODE = (ENGINE_SRC | HOST_SRC | FRONT | TESTS | HELPERS
        | names("native/", "Audit.cs AuditPicker.cs audit.ps1 example.audit.json README.md")
        | names("native/tests/", """
            Contracts.cs discovery_check.py fullscreen.py PackagedProbe.cs pick_check.py PickContracts.cs
            probe.py run.py
        """)
        | names("scripts/", "assemble_notices.py distribute.py emblem.py")
        | names("docs/", "BUILD.md RUNTIME_NOTICES.md INTEGRITY_AUDIT.md")
        | names("tools/media-runtime/numeric/", "README.md inputs.json rebuild.py")
        | {"docs/dashboard.png", "research/dashboard/FORMAT.md", "RESOURCE_MAP/dashboard/containers.json", "branding/emblem.svg", "web/tests/plate.test.mjs", "web/tests/hud.test.mjs", "web/tests/dashboard.test.mjs", "web/tests/shuffle.test.mjs", "web/tests/asset-titles.test.mjs", ".gitignore", ".gitattributes"})



def require(ok, message: str) -> None:
    if not ok:
        raise ValueError(message)


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def clean_name(name: str) -> str:
    """Exact POSIX archive names that also unambiguously denote one Windows relative file."""
    require(isinstance(name, str) and bool(name), "Empty filename")
    for part in name.split("/"):
        require(part not in ("", ".", "..") and not part.endswith((" ", "."))
                and not PureWindowsPath(part).is_reserved()
                and not re.search(r'[\x00-\x1f<>:"\\|?*]', part), f"Unsafe name {name!r}")
    return name


def local(path: Path | str) -> Path:
    """Do not dereference a junction, symbolic link, hard-linked file or device."""
    rel = (ROOT / path).relative_to(ROOT)
    clean_name(rel.as_posix())
    require(not {"workspace", "backup", "node_modules", "runtime-env", ".git"}.intersection(
        part.casefold() for part in rel.parts), f"Protected location {rel}")
    here = ROOT
    for part in rel.parts:
        here /= part
        try:
            info = here.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                and (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
                f"Redirected or non-regular item {rel}")
    return here


def read(path: Path | str) -> bytes:
    p = local(path)
    with p.open("rb") as stream:
        before = os.fstat(stream.fileno())
        data = stream.read()
    after = local(p).stat()
    require(os.path.samestat(before, after) and before.st_size == len(data) == after.st_size
            and before.st_mtime_ns == after.st_mtime_ns, f"File changed while reading {p.name}")
    return data


def save(path: Path, data: bytes) -> None:
    target = local(path)
    target.parent.mkdir(exist_ok=True, parents=True)
    with local(target).open("xb") as stream:
        stream.write(data)


def tree(folder: Path) -> set[str]:
    folder = local(folder)
    result = set()
    for p in folder.iterdir():
        if local(p).is_dir():
            inner = tree(p)
            require(inner, f"Unexpected empty directory {p.name}")
            result.update(p.name + "/" + name for name in inner)
        else:
            result.add(clean_name(p.name))
    return result


def inventory(actual, expected, label: str) -> None:
    delta = set(expected) ^ set(actual)
    require(not delta, f"{label} missing or unexpected files {sorted(delta)[:5]}")


def sums(files: Bundle, prefix: str = "") -> bytes:
    return "".join(f"{digest(files[key])}  {prefix}{clean_name(key)}\n"
                   for key in sorted(files, key=str.casefold)).encode()


def parse_sums(payload: bytes) -> dict[str, str]:
    rows, seen = {}, set()
    for line in payload.decode("utf-8").splitlines():
        code, name = line.split("  ", 1)
        key = clean_name(name).casefold()
        require(re.fullmatch(r"[0-9a-f]{64}", code) and key not in seen, "Invalid SHA-256 list")
        seen.add(key)
        rows[name] = code
    require(rows, "Empty SHA-256 list")
    return rows


def validate_licenses(files: Bundle, pin: str = NOTICE_SHA) -> None:
    require(digest(files[SUMS]) == pin, "Unreviewed licenses checksum list")
    expected = parse_sums(files[SUMS])
    inventory(files, set(expected) | {SUMS}, "Notices")
    for name, code in expected.items():
        require(digest(files[name]) == code, f"Notice mismatch {name}")


def license_files(folder: Path) -> Bundle:
    directory = local(folder)
    require(directory.name == "licenses" and directory.relative_to(ROOT).parts[0] in
            ("tmp", "dist", "build", "licenses"), "Specify a reviewed licenses directory")
    manifest = read(directory / SUMS)
    require(digest(manifest) == NOTICE_SHA, "Run assemble_notices.py first")
    expected = set(parse_sums(manifest)) | {SUMS}
    inventory(tree(directory), expected, "Notices")
    files = {name: read(directory / name) for name in expected}
    validate_licenses(files)
    return files


def subset(files: Bundle, prefix: str) -> Bundle:
    return {name[len(prefix):]: data for name, data in files.items() if name.startswith(prefix)}


def numeric_licenses(files: Bundle) -> Bundle:
    # Keep the relative links in the standalone NumPy rebuild instructions valid.
    return {"tools/" + key: data for key, data in files.items()
            if key.startswith("media-runtime/licenses/NumPy/")}


def prepare_build() -> int:
    """Restore assembler inputs in an unpacked source tree, without a second large source archive."""
    approved = license_files(Path("licenses"))
    overrides = {name: read(Path("packaging/base-licenses") / name) for name in BASE_DELTA}
    require(digest(overrides[SUMS]) == BASE_SHA, "Unreviewed base license metadata")
    base = {name: approved[name] for name in parse_sums(overrides[SUMS])}
    base.update(overrides)
    validate_licenses(base, BASE_SHA)
    inputs = {BASE / name: data for name, data in base.items()}
    for rel, directory in SUPPLEMENTS.items():
        inputs[Path("research/external") / rel] = approved[directory + "/" + Path(rel).name]
    # Resume only if every existing input is already identical. No overwriting or deletion.
    if local(BASE).exists():
        require(tree(BASE) <= set(base), "Unexpected existing files in the base notice folder")
    for p, data in inputs.items():
        require(not local(p).exists() or read(p) == data, f"Conflicting existing notice {p}")
    for p, data in inputs.items():
        if not local(p).exists():
            save(p, data)
        require(read(p) == data, f"Notice staging failed {p}")
    return len(inputs)


def pe64(data: bytes, name: str) -> None:
    require(data[:2] == b"MZ" and len(data) >= 64, f"Missing Windows executable {name}")
    offset, = struct.unpack_from("<I", data, 60)
    require(offset >= 64 and data[offset:offset + 6] == b"PE\0\0d\x86", f"Expected x64 PE in {name}")


def check_host(data: bytes) -> None:
    pe64(data, HOST)
    for marker in ("HPR Studio", "HPRStudio.Desktop.67d7ed1a", "HprEngine.exe", VERSION + ".0"):
        require(marker.encode("utf-16le") in data, f"Unrecognized {HOST}")
    for marker in ("--audit", "AuditPicker", "CapturePreviewAsync", "CallDevToolsProtocolMethodAsync",
                   "ExecuteScriptWithResultAsync", "AddScriptToExecuteOnDocumentCreatedAsync",
                   "runtime-env", "-m hpr.server"):
        require(marker.encode() not in data and marker.encode("utf-16le") not in data,
                f"Development host marker {marker}")


def check_icon(host: bytes, icon: bytes) -> None:
    """All original PNG frames must be present in the native PE icon resources."""
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    require(icon[:6] == struct.pack("<HHH", 0, 1, len(sizes)) and len(icon) >= 6 + 16 * len(sizes),
            "Invalid icon header")
    for i, size in enumerate(sizes):
        w, h, length, offset = struct.unpack_from("<BB6xII", icon, 6 + 16 * i)
        data = icon[offset:offset + length]
        require((w or 256) == (h or 256) == size and length == len(data) and
                data.startswith(b"\x89PNG\r\n\x1a\n") and data in host, f"Missing {size}px application icon")


def check_engine_names(paths) -> None:
    joined = "\n".join(sorted(clean_name(name) for name in paths))
    require(digest(joined.encode()) == ENGINE_NAMES_SHA, "Unreviewed engine payload inventory")


def engine_files(payload: Path) -> Bundle:
    manifest = local(payload)
    require(re.fullmatch(r"tmp/engine_package/run-[0-9a-f]{12}/payload\.json",
                         manifest.relative_to(ROOT).as_posix()), "Select the build's payload.json")
    report = json.loads(read(manifest.with_name("self-test.json")))
    expected = dict(studio=VERSION, dashboard=13, python="3.12.16", numpy="2.3.5", pillow="13.0.0", psutil="7.2.2",
                    pyav="19.1.0", ffmpeg="9.1", encoder="h264_mf", previewFrames=30)
    require(report.get("ok") is True and report.get("alpha16") is True
            and all(report.get(k) == v for k, v in expected.items())
            and len(report["licenses"]) == 7
            and set(report["licenses"].values()) == {"LGPL version 2.1 or later"},
            "Engine build self-test missing, changed or unsuccessful")
    rows = json.loads(read(manifest))
    require(isinstance(rows, list), "Expected a payload list")
    check_engine_names(row["path"] for row in rows)
    inventory(tree(Path("engine")), [row["path"] for row in rows], "Engine")
    files = {}
    for row in rows:
        path = "engine/" + row["path"]
        data = read(path)
        require(len(data) == row["bytes"] and digest(data) == row["sha256"],
                f"Engine build mismatch {path}")
        files[path] = data
    return files


def web_names(index: bytes) -> set[str]:
    html = index.decode("utf-8-sig")
    refs = re.findall(r"""\b(?:src|href)\s*=\s*["']([^"']*)["']""", html, flags=re.I)
    require(len(refs) == 2 and {Path(ref).suffix for ref in refs} == {".js", ".css"}
            and all(re.fullmatch(r"\./assets/index-[\w-]{6,32}\.(js|css)", ref, re.ASCII)
                    for ref in refs), "Unexpected Vite assets in web/dist/index.html")
    return {"index.html", *(ref[2:] for ref in refs)}


def inspect_text(name: str, data: bytes) -> None:
    """Review first-party packaging inputs. Third-party license texts keep their original attribution."""
    if name == "docs/dashboard.png":
        # One reviewed editor screenshot for the bilingual README. A new
        # capture needs the same privacy and artwork review before release.
        require(digest(data) == "915b452f79ffba0fd673c2774bbdcce12a04693e50f872b4912d7a572bc7944e",
                "Unexpected dashboard screenshot")
        return
    if name == "branding/HprStudio.ico":
        require(data.startswith(b"\0\0\1\0"), "Invalid studio icon")
        return
    text = data.decode("utf-8-sig")
    require(text.strip() and "\0" not in text, f"Empty or binary source {name}")
    require(not re.search(
        r"(?:[a-z]:[/\\]+(?:users|documents and settings|steamlibrary|steam[/\\]+(?:steamapps|"
        r"depotcache|userdata)|hpr studio)\b|(?<!\d)7656119\d{10}(?!\d))",
        text, flags=re.I), f"Review local path or personal account in {name}")
    if name.endswith((".py", ".spec")):
        compile(data, name, "exec")
    if name.endswith(".json"):
        require(json.loads(data) not in (None, {}, []), f"Missing JSON data {name}")
    if name.startswith("web/dist/"):
        require("sourceMappingURL=" not in text, f"Unexpected source map {name}")


def check_inputs(runtime: Bundle, source: Bundle) -> None:
    """Validate both payloads independently, including the part shared by the two archives."""
    licenses = subset(runtime, "licenses/")
    validate_licenses(licenses)
    components = json.loads(licenses["components.json"])["components"]
    sdk, = (item for item in components if item["scope"] == "webview2-sdk")
    for name in DLLS:
        require(digest(runtime[name]) == sdk["sdk_binary_sha256"][name], f"Wrong WebView2 DLL {name}")
    check_host(runtime[HOST])
    check_icon(runtime[HOST], source["branding/HprStudio.ico"])
    engine = subset(runtime, "engine/")
    check_engine_names(engine)
    pe64(engine["HprEngine.exe"], "HprEngine.exe")
    audit = json.loads(licenses[RUNTIME_AUDIT])["files"]
    for key, row in audit.items():
        data = engine["_internal/" + key]
        require(len(data) == row["bytes"] and digest(data) == row["sha256"], f"Media mismatch {key}")
    web = {"web/dist/" + key for key in web_names(runtime["web/dist/index.html"])}
    shared = {*MAPS, *DOCS, *("licenses/" + key for key in licenses)}
    inventory(runtime, {HOST, *DLLS, *web, *shared, *("engine/" + key for key in engine)}, "Portable")
    for key in shared:
        require(source[key] == runtime[key], f"Source/runtime disagreement {key}")
    numeric = numeric_licenses(licenses)
    require(all(source[k] == data for k, data in numeric.items()), "NumPy notice mismatch")
    inventory(source, {*CODE, *shared, *numeric, "README.md", *("packaging/base-licenses/" + key for key in BASE_DELTA)},
              "Source")
    require(b"# HPR Studio" in source["README.md"] and source["LICENSE"].startswith(b"MIT License"), "Missing source introduction or license")
    for name in CODE | MAPS | set(DOCS) | {"README.md"}:
        inspect_text(name, source[name])
    for name in web:
        inspect_text(name, runtime[name])
    base = subset(source, "packaging/base-licenses/")
    require(digest(base[SUMS]) == BASE_SHA, "Unexpected base license metadata")
    validate_licenses({**{k: licenses[k] for k in parse_sums(base[SUMS])}, **base}, BASE_SHA)
    require(source["tools/media-runtime/source/runtime-audit.json"] == licenses[RUNTIME_AUDIT],
            "Media audit differs from the accompanying rebuild materials")
    require(digest(source["RESOURCE_MAP/stock.json"]).encode() in source["hpr/stock.py"],
            "Stock index is not the reviewed build")
    require(f'__version__ = "{VERSION}"'.encode() in source["hpr/__init__.py"]
            and f'AssemblyVersion("{VERSION}.0")'.encode() in source["native/Program.cs"]
            and json.loads(source["web/package.json"])["version"] == VERSION, "Inconsistent version")
    lock = json.loads(source["web/package-lock.json"])["packages"]
    require(lock[""]["dependencies"] == json.loads(source["web/package.json"])["dependencies"],
            "Web lock mismatch")
    for item in components:
        name, version = item["name"], item["version"]
        if item["scope"].startswith("web-"):
            require(lock["node_modules/" + name]["version"] == version, f"Web version mismatch {name}")
        if name in {"pillow", "psutil", "av", "numpy", "pyinstaller"}:
            require(f"{name}=={version}" in source["requirements-lock.txt"].decode("utf-8-sig").lower().splitlines(),
                    f"Python version mismatch {name}")


def check_fresh(output: str, inputs: set[str]) -> None:
    stamp = local(output).stat().st_mtime_ns
    stale = [key for key in sorted(inputs) if local(key).stat().st_mtime_ns > stamp]
    require(not stale, f"Rebuild {output} after editing {stale[:3]}")


def collect(payload: Path, notices: Path) -> tuple[Bundle, Bundle]:
    """No recursive harvesting of arbitrary development files."""
    for folder, pattern in (("hpr", "*.py"), ("tests", "test_*.py"), ("native", "*.cs"),
                            ("native/tests", "*.*"), ("web/src", "**/*.*")):
        declared = {name for name in CODE if name.startswith(folder + "/")
                    and (folder == "web/src" or str(Path(name).parent.as_posix()) == folder)
                    and Path(name).match(pattern.replace("**/", ""))}
        found = {local(p).relative_to(ROOT).as_posix() for p in local(folder).glob(pattern)
                 if p.is_file() and p.suffix != ".pyc"}
        inventory(found, declared, folder)
    shared = {name: read(name) for name in {*MAPS, *DOCS}}
    licenses = license_files(notices)
    shared.update({"licenses/" + key: data for key, data in licenses.items()})
    source = {**shared, **numeric_licenses(licenses), "README.md": read("README.md"), **{name: read(name) for name in CODE}}
    for key in BASE_DELTA:
        source["packaging/base-licenses/" + key] = read(BASE / key)
    check_fresh(HOST, HOST_SRC)
    check_fresh("engine/HprEngine.exe", ENGINE_SRC)
    check_fresh("web/dist/index.html", FRONT)
    dist = Path("web/dist")
    expected = web_names(read(dist / "index.html"))
    inventory(tree(dist), expected, "Web")
    runtime = {**shared, **{name: read(name) for name in (HOST, *DLLS)},
               **{"web/dist/" + key: read(dist / key) for key in expected}, **engine_files(payload)}
    check_inputs(runtime, source)
    return runtime, source


def write_archive(path: Path, folder: str, files: Bundle) -> None:
    with ZipFile(local(path), "x") as archive:
        for name in sorted(files, key=str.casefold):
            info = ZipInfo(clean_name(folder + "/" + name), STAMP)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            kind = ZIP_STORED if name.endswith((".xz", ".gz", ".zip")) else ZIP_DEFLATED
            archive.writestr(info, files[name], compress_type=kind, compresslevel=6)


def read_archive(path: Path, folder: str, listing: bytes) -> Bundle:
    """Verify archive members directly. Never unpack incoming paths."""
    expected = parse_sums(listing)
    files = {}
    with ZipFile(local(path)) as archive:
        rows = archive.infolist()
        require(len(rows) == len(expected) and sum(row.file_size for row in rows) <= 512 << 20,
                "Invalid archive item count or size")
        for row in rows:
            name = clean_name(row.filename)
            require(name == row.orig_filename and name in expected and name.startswith(folder + "/")
                    and row.external_attr >> 16 == 0o100644 and row.date_time == STAMP
                    and not row.extra and not row.comment and not row.flag_bits & 1,
                    f"Unexpected archive member {name}")
            data = archive.read(row)
            require(digest(data) == expected.pop(name), f"Bad archive data {name}")
            files[name[len(folder) + 1:]] = data
    require(not expected, "Missing archive members")
    return files


def verify(path: Path) -> tuple[int, int]:
    directory = local(path)
    checks = parse_sums(read(directory / SUMS))
    inventory(checks, {*DOCS, APP_ZIP, SOURCE_ZIP, FILES, SOURCES}, "Release checksums")
    for name, code in checks.items():
        require(digest(read(directory / name)) == code, f"Release checksum mismatch {name}")
    runtime = read_archive(directory / APP_ZIP, APP, read(directory / FILES))
    source = read_archive(directory / SOURCE_ZIP, SOURCE, read(directory / SOURCES))
    check_inputs(runtime, source)
    inventory(tree(directory / APP), runtime, "Expanded app")
    for name, data in runtime.items():
        require(read(directory / APP / name) == data, f"Expanded file mismatch {name}")
    for name in DOCS:
        require(read(directory / name) == runtime[name], f"Release documentation differs {name}")
    return len(runtime), len(source)


def destination(path: Path) -> Path:
    folder = local(path)
    rel = folder.relative_to(ROOT)
    require(rel.as_posix() in {"release", f"release/v{VERSION}"} or len(rel.parts) == 3 and rel.parts[:2] == ("tmp", "packaging-lab"),
            "Use a new release or tmp/packaging-lab/<name> directory")
    if folder.exists():
        raise FileExistsError(f"Will not overwrite {rel}")
    return folder


def publish(output: Path, payload: Path, notices: Path) -> tuple[int, int]:
    folder = destination(output)
    runtime, source = collect(payload, notices)
    folder.parent.mkdir(parents=True, exist_ok=True)
    parent = ROOT if folder.parent == ROOT else local(folder.parent)
    # mkdtemp's owner-only ACL survives the final rename on Windows. Build
    # under the destination's inherited permissions, including when an
    # isolated build account creates the files for the interactive user.
    stage = parent / (".hpr-partial-" + uuid4().hex)
    stage.mkdir()
    for name, data in runtime.items():
        save(stage / APP / name, data)
    write_archive(stage / APP_ZIP, APP, runtime)
    write_archive(stage / SOURCE_ZIP, SOURCE, source)
    public = {name: runtime[name] for name in DOCS}
    public[FILES], public[SOURCES] = sums(runtime, APP + "/"), sums(source, SOURCE + "/")
    for name, data in public.items():
        save(stage / name, data)
    public[APP_ZIP], public[SOURCE_ZIP] = read(stage / APP_ZIP), read(stage / SOURCE_ZIP)
    save(stage / SUMS, sums(public))
    del runtime, source, public
    counts = verify(stage)
    stage.rename(destination(output))
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="New release or tmp/packaging-lab/<name>")
    action.add_argument("--verify", type=Path, help="Read-only verification of an unpacked delivery")
    action.add_argument("--prepare-build", action="store_true", help="Restore notice inputs in an unpacked source tree")
    parser.add_argument("--engine-manifest", type=Path)
    parser.add_argument("--licenses", type=Path)
    args = parser.parse_args()
    if args.output and not args.engine_manifest:
        parser.error("--output requires --engine-manifest")
    if not args.output and (args.engine_manifest or args.licenses):
        parser.error("Use build inputs with --output only")
    try:
        if args.prepare_build:
            print(f"Verified {prepare_build()} notice inputs for assemble_notices.py")
            return
        if args.verify:
            path = args.verify
            counts = verify(path)
        else:
            path = args.output
            counts = publish(path, args.engine_manifest, args.licenses or DEFAULT_LICENSES)
        print(f"Verified version {VERSION}, {counts[0]} app files and {counts[1]} source files.")
        print(read(path / SUMS).decode().strip())
    except (KeyError, ValueError, TypeError, OSError, BadZipFile, SyntaxError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
