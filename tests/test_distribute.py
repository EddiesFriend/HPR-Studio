"""Pure packaging tests. All writes stay inside the per-test temporary directory."""
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts import assemble_notices as notices
from scripts import distribute as pack


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(pack, "ROOT", tmp_path)
    return tmp_path


@pytest.mark.parametrize("name", [
    "", ".", "../file", "foo/../bad", "bad//path", "/absolute", "//server/share",
    r"C:\file", r"\\server\share\folder", "folder/file:extra", "foo/aux.txt", "a/COM1",
    "file.", "file ", "line\nbreak", "foo/./bar", "hpr\\escape.py", "bad\x00tail",
])
def test_windows_and_zip_ambiguity_rejected(name):
    with pytest.raises(ValueError):
        pack.clean_name(name)


@pytest.mark.parametrize("path", [
    "../release", "backup", "workspace", "tmp", "tmp/packaging-lab", "tmp/packaging-lab/backup",
    "tmp/packaging-lab/name/sub", "engine", "node_modules", "runtime-env", "release/child",
])
def test_only_fresh_public_or_lab_output(project, path):
    with pytest.raises(ValueError):
        pack.destination(Path(path))
    assert not list(project.iterdir())


def test_redirect_and_alias_rejected(project):
    original = project / "test.txt"
    original.write_bytes(b"owned")
    alias = project / "alias.txt"
    try:
        os.link(original, alias)
    except OSError as exc:
        pytest.skip(f"Hard links unavailable {exc}")
    with pytest.raises(ValueError, match="Redirected"):
        pack.read(alias)
    assert original.read_bytes() == b"owned"


def test_existing_results_untouched_even_when_inputs_missing(project):
    public = project / "release"
    public.mkdir()
    keep = public / "earlier"
    keep.write_bytes(b"do not touch")
    with pytest.raises(FileExistsError):
        pack.publish(Path("release"), Path("unavailable"), Path("unavailable"))
    assert keep.read_bytes() == b"do not touch"


def test_catalog_is_explicit_and_compilable():
    # This also exercises the clean source archive, which has no binaries or private fixtures.
    assert notices.BASE_SHA256 == pack.BASE_SHA
    assert {row[2]: row[3] for row in notices.EXTRAS} == pack.SUPPLEMENTS
    assert len(pack.MAPS) == 10 and {"RESOURCE_MAP/framing.json", "RESOURCE_MAP/variant_names.json"} <= pack.MAPS
    assert "native/Audit.cs" in pack.CODE and "native/AuditPicker.cs" in pack.CODE
    assert pack.TESTS == {p.relative_to(pack.ROOT).as_posix() for p in (pack.ROOT / "tests").glob("test_*.py")}
    assert pack.BACKEND == {p.relative_to(pack.ROOT).as_posix() for p in (pack.ROOT / "hpr").glob("*.py")}
    for name in pack.CODE | pack.MAPS:
        assert name == "docs/dashboard.png" or not name.endswith((".dll", ".whl", ".exe", ".pyd", ".bik", ".bndl", ".bin",
                                  ".jpg", ".jpeg", ".png", ".dds", ".sqlite", ".db"))
        assert not set(Path(name).parts).intersection({"tmp", "backup", "workspace", "dist", "node_modules",
                                                      "external", "evidence", "screenshots"})
        pack.inspect_text(name, pack.read(name))


def test_source_only_license_inputs_match_if_present():
    path = Path("licenses") if (pack.ROOT / "licenses" / pack.SUMS).is_file() else pack.DEFAULT_LICENSES
    if not (pack.ROOT / path / pack.SUMS).is_file():
        pytest.skip("Run the license assembly first")
    files = pack.license_files(path)
    assert len(files) == 89 and pack.numeric_licenses(files)
    assert files[pack.RUNTIME_AUDIT] == pack.read("tools/media-runtime/source/runtime-audit.json")
    changed = dict(files)
    changed["components.json"] += b"\n"
    with pytest.raises(ValueError, match="Notice mismatch"):
        pack.validate_licenses(changed)
    changed[pack.SUMS] = pack.sums({k: v for k, v in changed.items() if k != pack.SUMS})
    with pytest.raises(ValueError, match="Unreviewed"):
        pack.validate_licenses(changed)


def test_assembler_inputs_not_overwritten_on_conflict(project, monkeypatch):
    # Tiny, separate notice set exercises the restoration algorithm, not the release pins.
    base = {"base.txt": b"base"}
    base[pack.SUMS] = pack.sums(base)
    approved = {"base.txt": b"updated", "credit/new.txt": b"credit"}
    monkeypatch.setattr(pack, "BASE_SHA", pack.digest(base[pack.SUMS]))
    monkeypatch.setattr(pack, "BASE_DELTA", tuple(base))
    monkeypatch.setattr(pack, "SUPPLEMENTS", {"one/new.txt": "credit"})
    monkeypatch.setattr(pack, "license_files", lambda path: approved)
    for key, data in base.items():
        pack.save(Path("packaging/base-licenses") / key, data)
    assert pack.prepare_build() == 3
    assert pack.prepare_build() == 3
    assert pack.read(pack.BASE / "base.txt") == b"base"
    extra = project / "research/external/one/new.txt"
    extra.write_bytes(b"keep this")
    with pytest.raises(ValueError, match="Conflicting"):
        pack.prepare_build()
    assert extra.read_bytes() == b"keep this"


def test_build_bindings_and_personal_data_markers(project):
    with pytest.raises(ValueError, match="payload"):
        pack.engine_files(Path("outside/payload.json"))
    with pytest.raises(ValueError, match="inventory"):
        pack.check_engine_names(["HprEngine.exe", "_internal/RADVideo.exe"])
    with pytest.raises(ValueError, match="account"):
        pack.inspect_text("fake.md", b"Q:\\User" + b"s\\sample-name\\Desktop")
    with pytest.raises(ValueError, match="account"):
        pack.inspect_text("fake.md", b"7656119" + b"0" * 10)
    with pytest.raises(ValueError, match="Unexpected dashboard screenshot"):
        pack.inspect_text("docs/dashboard.png", b"An unreviewed image")
    with pytest.raises(ValueError, match="binary"):
        pack.inspect_text("fake.py", b"x\0x")
    first, second = project / "a.bin", project / "code.py"
    first.write_bytes(b"build")
    second.write_bytes(b"newer")
    os.utime(first, (1_600_000_000, 1_600_000_000))
    with pytest.raises(ValueError, match="Rebuild"):
        pack.check_fresh(first.name, {second.name})


def test_host_rejects_renamed_developer_markers():
    pe = b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0d\x86"
    header = pe + "HPR Studio HPRStudio.Desktop.67d7ed1a HprEngine.exe 1.3.1.0".encode("utf-16le")
    pack.check_host(header)
    for marker in (b"CapturePreviewAsync", b"AuditPicker", "--audit".encode("utf-16le"),
                   "runtime-env".encode("utf-16le")):
        with pytest.raises(ValueError, match="Development"):
            pack.check_host(header + marker)
    with pytest.raises(ValueError, match="x64"):
        pack.check_host(header.replace(b"d\x86", b"L\x01"))


def test_executable_must_include_native_icon_frames():
    icon = (pack.ROOT / "branding/HprStudio.ico").read_bytes()
    pack.check_icon(icon[6 + 16 * 9:], icon)
    for missing in (icon[:-1], bytes(128)):
        with pytest.raises(ValueError, match="application icon"):
            pack.check_icon(missing, icon)
    with pytest.raises(ValueError, match="header"):
        pack.check_icon(icon, b"\0\0\1\0")


def test_vite_assets_are_only_local_referenced_production_files():
    index = b'<script src="./assets/index-1a2b3c.js"></script><link href="./assets/index-d4e5f6.css">'
    assert pack.web_names(index) == {"index.html", "assets/index-1a2b3c.js", "assets/index-d4e5f6.css"}
    for wrong in (index.replace(b"./assets/", b"../assets/"), index + b'<script src="x.js">',
                  index.replace(b".js", b".js.map"), index.replace(b".css", b".png")):
        with pytest.raises(ValueError):
            pack.web_names(wrong)
    with pytest.raises(ValueError, match="source map"):
        pack.inspect_text("web/dist/main.js", b"//@ sourceMappingURL=file.js.map")


def test_duplicate_case_and_out_of_folder_archive_rejected(project):
    files = {"File": b"1", "file": b"2"}
    with pytest.raises(ValueError):
        pack.parse_sums(pack.sums(files))
    archive = project / "separate.zip"
    pack.write_archive(archive, "Another", files={"file": b"1"})
    with pytest.raises(ValueError):
        pack.read_archive(archive, "Expected", pack.sums({"Another/file": b"1"}))
    assert not (project / "Another").exists()


@pytest.fixture
def publication(project, monkeypatch):
    """Isolate the ZIP writer, checksum verification and no-replace commit from build requirements."""
    manual = {name: ("测试 " + name).encode("utf8") for name in pack.DOCS}
    app = {**manual, "project/sub/data.dat": bytes(range(256))}
    source = {**manual, "code.py": b"print(1)"}
    monkeypatch.setattr(pack, "collect", lambda payload, notices: (app, source))
    def match(actual, archived):
        assert actual == app and archived == source
    monkeypatch.setattr(pack, "check_inputs", match)
    return project


def publish(folder):
    return pack.publish(folder, Path("payload"), Path("notices"))


def test_publication_inherits_parent_and_rejects_existing_stage(publication, monkeypatch):
    creation_modes = []
    mkdir = os.mkdir
    def record(path, mode=0o777, **kwargs):
        mkdir(path, mode, **kwargs)
        if Path(path).name.startswith(".hpr-partial-"):
            creation_modes.append(mode)
    monkeypatch.setattr(os, "mkdir", record)
    assert publish(Path("release")) == (len(pack.DOCS) + 1,) * 2
    assert creation_modes == [0o777]  # Windows treats 0700 as a private DACL.

    fixed = pack.uuid4()
    stage = publication / "tmp/packaging-lab" / (".hpr-partial-" + fixed.hex)
    stage.mkdir(parents=True)
    monkeypatch.setattr(pack, "uuid4", lambda: fixed)
    with pytest.raises(FileExistsError):
        publish(Path("tmp/packaging-lab/duplicate"))
    assert list(stage.iterdir()) == []


def test_zip_reproducibility_scope_chinese_paths_and_read_only_verify(publication):
    primary = Path("release")
    secondary = Path("tmp/packaging-lab/中文 目录")
    assert publish(primary) == publish(secondary) == (len(pack.DOCS) + 1,) * 2
    for name in (pack.SUMS, pack.APP_ZIP, pack.SOURCE_ZIP, pack.FILES, pack.SOURCES, *pack.DOCS):
        assert pack.read(primary / name) == pack.read(secondary / name)
    for package in (pack.APP_ZIP, pack.SOURCE_ZIP):
        with ZipFile(publication / primary / package) as archive:
            assert archive.testzip() is None
            assert all(member.date_time == pack.STAMP for member in archive.infolist())
    pack.save(primary / "FINAL_REPORT.md", b"separate")
    pack.save(primary / "screenshots/review.png", b"separate")
    assert pack.verify(primary) == (len(pack.DOCS) + 1,) * 2
    assert not any("screenshots" in str(key) for key in pack.parse_sums(pack.read(primary / pack.SUMS)))


@pytest.mark.parametrize("kind", ["runtime", "source", "expanded", "extra", "guide", "list"])
def test_changed_delivery_is_rejected(publication, kind):
    public = Path("release")
    publish(public)
    paths = {"runtime": pack.APP_ZIP, "source": pack.SOURCE_ZIP, "expanded": pack.APP + "/" + pack.DOCS[0],
             "extra": pack.APP + "/unplanned.dat", "guide": pack.DOCS[1], "list": pack.SOURCES}
    target = publication / public / paths[kind]
    target.write_bytes(b"changed")
    with pytest.raises(ValueError):
        pack.verify(public)
    assert target.read_bytes() == b"changed"


def test_interrupted_build_does_not_publish_half_a_release(publication, monkeypatch):
    def stop(*args):
        raise OSError("stopped before commit")
    monkeypatch.setattr(pack, "write_archive", stop)
    with pytest.raises(OSError, match="stopped"):
        publish(Path("release"))
    assert not (publication / "release").exists()
    assert len(list(publication.glob(".hpr-partial-*"))) == 1
