"""Real HPR loading-screen cases. Only independent copies under tmp_path are changed."""
from concurrent.futures import CancelledError
from dataclasses import dataclass
from pathlib import Path
import os
import shutil

import pytest
from PIL import Image, ImageOps

from hpr import catalog, loading, matcher
from hpr.store import Database
from hpr.tasks import Task
from hpr.vault import Conflict

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "backup/2027-01-01/game"
REFERENCE = ROOT / "evidence/reference/roadsters.jpg"
SAMPLE = ("1259204", "1259205", "1259221", "1259228")


@dataclass
class Library:
    db: Database
    game: Path
    cache: Path
    output: Path

    def preview(self, task=None):
        return matcher.sheet(self.db, self.game, self.output, task or Task("预览", "sheet"))

    def match(self, task=None):
        return matcher.match(self.db, self.game, REFERENCE, self.cache, task or Task("匹配", "match"))


@pytest.fixture
def library(tmp_path):
    folder = tmp_path / "game/UI/LOADING"
    folder.mkdir(parents=True)
    if not REFERENCE.is_file() or not (SNAPSHOT / "UI/LOADING").is_dir():
        pytest.skip("Requires the protected HPR sample set and reference screenshot.")
    game = (tmp_path / "game").resolve()
    files = []
    definitions = catalog.Definitions(ROOT / "RESOURCE_MAP")
    for ref in SAMPLE:
        rel = f"UI/LOADING/{ref}.BNDL"
        shutil.copyfile(SNAPSHOT / rel, game / rel)
        entry = catalog.inspect(game, rel, None)[0]
        assert not entry["error"]
        files.append(entry)
    db = Database(tmp_path / "index.sqlite3")
    try:
        assets = {item["key"]:definitions.describe(item) for item in files}
        db.replace_catalog(assets, files, definitions.events, {}, {"game":str(game)}, {})
        yield Library(db, game, tmp_path / "cache", tmp_path / "exports" / "加载画面.png")
    finally:
        db.close()


def test_candidate_only_and_cache_hits(library, monkeypatch):
    before = library.db.conn.total_changes
    results = library.match()
    assert len(results) == len(SAMPLE)
    assert results[0]["key"] == "l1259204" and results[0]["score"] > .99
    assert all(row.keys() == {"key","score"} and 0 <= row["score"] <= 1 for row in results)
    assert results == sorted(results, key=lambda r:-r["score"])
    assert len(list(library.cache.rglob("*.rgb"))) == len(SAMPLE)
    monkeypatch.setattr(loading, "preview", lambda *a, **k: pytest.fail("Unexpected cache miss"))
    assert library.match() == results
    assert library.db.conn.total_changes == before


def test_same_size_same_time_edit_still_detected(library, monkeypatch):
    library.match()
    rel = "UI/LOADING/1259204.BNDL"
    path = library.game / rel
    stamp = catalog.stat_key(path)
    data = bytearray(path.read_bytes())
    data[100024] ^= 4
    path.write_bytes(data)
    os.utime(path, ns=(path.stat().st_atime_ns, int(stamp[1])))
    assert catalog.stat_key(path) == stamp
    with pytest.raises(Conflict, match="刷新"):
        library.match()
    new = catalog.inspect(library.game, rel, None, deep=True)[0]
    assert not new["error"]
    with library.db.transaction() as conn:
        library.db.put_files(conn, [new])
    decoded = []
    original = loading.preview

    def track(blob, **kwargs):
        decoded.append(loading.inspect(blob)["id"])
        return original(blob, **kwargs)

    monkeypatch.setattr(loading, "preview", track)
    assert library.match()[0]["key"] == "l1259204"
    assert decoded == ["1259204"]
    assert len(list(library.cache.rglob("*.rgb"))) == len(SAMPLE)+1


def test_bad_cache_bytes_are_ignored_and_not_overwritten(library):
    previous = library.match()
    path = next(library.cache.rglob("*.rgb"))
    blob = path.read_bytes()
    other = blob[:-1] + bytes([blob[-1] ^ 1])
    path.write_bytes(other)
    assert library.match() == previous
    assert path.read_bytes() == other


@pytest.mark.parametrize("case", ["moved", "extra", "index", "wrong-game", "error", "path"])
def test_stale_files_abort_both_actions(library, case):
    game, db = library.game, library.db
    if case == "moved":
        (game / "UI/LOADING/1259204.BNDL").rename(game / "moved.BNDL")
    if case == "extra":
        (game / "UI/LOADING/9000000.BNDL").write_bytes(b"x")
    if case == "index":
        with db.transaction() as sql:
            sql.execute("DELETE FROM files WHERE key='l1259204'")
    if case == "wrong-game":
        db.put("system", "scan", {"game":str(game / "other")})
    if case == "error":
        with db.transaction() as sql:
            sql.execute("UPDATE files SET error='损坏' WHERE key='l1259204'")
    if case == "path":
        with db.transaction() as sql:
            sql.execute("UPDATE files SET rel='../outside.BNDL' WHERE key='l1259204'")
    with pytest.raises(Conflict):
        library.match()
    with pytest.raises(Conflict):
        library.preview()
    assert not library.output.exists()


def test_sheet_labels_order_and_dimensions(library, monkeypatch):
    library.db.put("note", "l1259204", {"name":"我的海岸  " + "大" * 70})
    seen = []
    add = matcher._Sheet.add

    def watch(self, index, entry, thumb):
        seen.append((entry.ref, entry.name))
        add(self, index, entry, thumb)

    monkeypatch.setattr(matcher._Sheet, "add", watch)
    task = Task("预览", "sheet")
    result = library.preview(task)
    assert [n for n, name in seen] == list(SAMPLE)
    assert seen[0][1].startswith("我的海岸")
    assert seen[1][1] == "荒原车队"
    assert not task.cancel()
    assert result == {"count":len(SAMPLE), "output":str(library.output), "folder":str(library.output.with_suffix(""))}
    assert {p.stem for p in Path(result["folder"]).iterdir()} == set(SAMPLE)
    with Image.open(result["output"]) as sheet:
        assert sheet.format == "PNG" and sheet.width > 4 * 368
        sheet.verify()
    for ref in SAMPLE:
        with Image.open(Path(result["folder"]) / (ref+".png")) as frame:
            assert frame.format == "PNG" and frame.size == (1280,720)
            frame.verify()


@pytest.mark.parametrize("folder", [False, True])
def test_never_replace_existing_export(library, folder):
    target = library.output.with_suffix("") / "original.txt" if folder else library.output
    target.parent.mkdir(parents=True)
    target.write_bytes(b"user file")
    with pytest.raises(FileExistsError):
        library.preview()
    assert target.read_bytes() == b"user file"


@pytest.mark.parametrize("kind", ["match", "sheet"])
def test_early_and_midway_cancellation(library, kind):
    class Interrupt(Task):
        def update(self, percent, detail):
            super().update(percent,detail)
            if percent > .05:
                self.cancel()

    action = library.match if kind == "match" else library.preview
    task = Task("取消", kind)
    task.cancel()
    with pytest.raises(CancelledError):
        action(task)
    with pytest.raises(CancelledError):
        action(Interrupt("取消", kind))
    assert not library.output.exists()
    if library.output.parent.exists():
        assert not list(library.output.parent.iterdir())


@pytest.mark.parametrize("change", ["filename", "notes"])
def test_recheck_after_decoding_and_before_publish(library, change):
    class Intervene(Task):
        def update(self, percent, detail):
            super().update(percent,detail)
            if percent == .9:
                if change == "filename":
                    library.output.write_bytes(b"new user content")
                else:
                    library.db.put("note", "l1259204", {"name":"rename during export"})
    with pytest.raises(FileExistsError if change == "filename" else Conflict):
        library.preview(Intervene("保存", "sheet"))
    if change == "filename":
        assert library.output.read_bytes() == b"new user content"
    else:
        assert not library.output.exists()
    assert not library.output.with_suffix("").exists()


@pytest.mark.parametrize("user_changed", [False, True])
def test_last_rename_failure_only_removes_own_picture(library, monkeypatch, user_changed):
    original = Path.rename

    def fail(path, destination):
        if path.name == "gallery":
            if user_changed:
                library.output.write_bytes(b"changed independently")
            raise OSError("test rename")
        return original(path, destination)

    monkeypatch.setattr(Path, "rename", fail)
    with pytest.raises(OSError, match="test rename"):
        library.preview()
    assert not library.output.with_suffix("").exists()
    if user_changed:
        assert library.output.read_bytes() == b"changed independently"
    else:
        assert not library.output.exists()


def test_no_writes_in_game(library):
    task = Task("防护", "guard")
    with pytest.raises(ValueError):
        matcher.sheet(library.db, library.game, library.game / "bad.png", task)
    with pytest.raises(ValueError):
        matcher.match(library.db, library.game, REFERENCE, library.game / "cache", task)
    assert not (library.game / "bad.png").exists()
    assert not (library.game / "cache").exists()


def test_masked_screenshot_and_center_crop(library, tmp_path):
    with Image.open(REFERENCE) as reference:
        for i, frame in enumerate([ImageOps.pad(reference,(1024,480)), ImageOps.fit(reference,(540,540)),
                                   ImageOps.fit(reference,(960,320)), reference.crop((0,200,2560,1240))]):
            path = tmp_path / f"view-{i}.jpg"
            frame.save(path, quality=78)
            result = matcher.match(library.db,library.game,path,library.cache,Task("裁剪","match"))
            assert result[0]["key"] == "l1259204" and result[0]["score"] > .95, (path, result[:2])
