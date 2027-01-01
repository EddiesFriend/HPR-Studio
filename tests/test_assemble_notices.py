"""Offline release QA. Only write disposable notice trees in this project's tmp/."""
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import pytest

from scripts import assemble_notices as notices


@pytest.fixture
def scratch():
    with TemporaryDirectory(prefix="notice-test-", dir=notices.ROOT / "tmp") as folder:
        yield Path(folder)


@pytest.fixture(scope="module")
def bundle():
    return notices.assemble()


def test_exact_supplements_sources_links_and_files(bundle):
    assert len(bundle) == 89
    hashes = dict(line.split("  ", 1)[::-1] for line in bundle[notices.SUMS].decode().splitlines())
    assert hashes == {p: sha256(b).hexdigest() for p, b in bundle.items() if p != notices.SUMS}
    assert not any(p.endswith((".exe", ".dll", ".pyd", ".db", ".bin", ".bik")) for p in bundle)
    rows = json.loads(bundle["components.json"])["components"]
    assert len(rows) == 22
    for owners, _, source, folder, url, digest in notices.EXTRAS:
        path = folder + "/" + Path(source).name
        assert hashes[path] == digest
        assert path in bundle["THIRD-PARTY-NOTICES.md"].decode()
        assert {row["name"] for row in rows for rec in row.get("notices", [])
                if rec == {"file": path, "size": len(bundle[path]), "url": url, "sha256": digest}} == set(owners)
    for path, content in bundle.items():
        if path.endswith(".md"):
            for link in re.findall(r"(?<!!)\[[^\]]+\]\(([^ )]+)\)", content.decode("utf-8-sig")):
                if "://" not in link:
                    target = (notices.ROOT / "tmp" / "notice-links" / path).parent.joinpath(link).resolve()
                    assert target.relative_to(notices.ROOT / "tmp" / "notice-links").as_posix() in bundle


def test_reproducible_and_preserves_inputs(bundle, scratch):
    left = notices.publish(scratch / "one/licenses", bundle)
    right = notices.publish(scratch / "two/licenses", notices.assemble())
    notices.check(left, bundle)
    notices.check(right, bundle)
    with pytest.raises(FileExistsError):
        notices.publish(left, bundle)
    assert (left / notices.SUMS).read_bytes() == (right / notices.SUMS).read_bytes()
    assert sha256((notices.ROOT / notices.BASE / notices.SUMS).read_bytes()).hexdigest() == notices.BASE_SHA256


def test_check_rejects_rewritten_checksums_missing_and_extra_files(scratch):
    expected = {"item.txt": b"original", notices.SUMS: b"original hashes"}
    folder = notices.publish(scratch / "licenses", expected)
    (folder / "item.txt").write_bytes(b"changed")
    (folder / notices.SUMS).write_text(sha256(b"changed").hexdigest() + "  item.txt\n")
    with pytest.raises(ValueError, match="SHA-256"):
        notices.check(folder, expected)
    with pytest.raises(ValueError, match="missing"):
        notices.check(folder, {**expected, "another.txt": b""})
    with pytest.raises(ValueError, match="Unexpected"):
        notices.check(folder, {notices.SUMS: b""})


@pytest.mark.parametrize("index", range(4))
def test_rejects_unreviewed_supplement(monkeypatch, index):
    sources = list(notices.EXTRAS)
    sources[index] = (*sources[index][:-1], "0" * 64)
    monkeypatch.setattr(notices, "EXTRAS", sources)
    with pytest.raises(ValueError, match="SHA-256"):
        notices.assemble()


def test_rejects_unreviewed_base(scratch):
    (scratch / notices.SUMS).write_bytes(b"unreviewed")
    with pytest.raises(ValueError, match="SHA-256"):
        notices.assemble(scratch)


def test_rejects_dependency_drift(bundle):
    inventory = json.loads(bundle["components.json"])["components"]
    for package in ("vue", "pillow", "Microsoft.Web.WebView2"):
        item = next(x for x in inventory if x["name"] == package)
        original = item["version"]
        item["version"] = "9.invalid"
        with pytest.raises(ValueError, match="Review"):
            notices.dependencies(inventory, bundle)
        item["version"] = original


def test_refuses_protected_destinations_and_escapes(scratch):
    for destination in ("../licenses", "licenses", "release-licenses-t1/licenses",
                        "workspace/licenses", "backup/licenses", "engine/licenses"):
        path = scratch / destination if destination != "licenses" else Path(destination)
        with pytest.raises(ValueError):
            notices.publish(path, {"unused.txt": b""})
    with pytest.raises(ValueError):
        notices.publish(scratch / "child/licenses", {"unused.txt": b""}, scratch)
    with pytest.raises(ValueError):
        notices.publish(scratch / "bad/licenses", {"../../escaped.txt": b""})
    assert not (scratch / "bad/licenses").exists()
    assert not (scratch / "bad/escaped.txt").exists()
