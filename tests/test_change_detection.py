"""Incremental index integrity. Everything written by this suite lives under tmp/qa_studio."""
from hashlib import sha256
import os
from types import SimpleNamespace

import pytest
from PIL import Image

from hpr import catalog
from hpr.store import Database
from hpr.tasks import Task
from hpr.vault import Conflict
from research.qa_studio_fixtures import A, KA, definitions, isolated, lab, put, same_stamp, tiny


def _indexed(root):
    p = put(root/A, tiny(A))
    row, changed = catalog.inspect(root, A, None)
    assert changed and not row["error"] and catalog.matches_index(p, row)
    return p, row


def _require_counter(row):
    if not row["info"].get("_fileChange"):
        pytest.skip("This filesystem can only use the conservative rescan fallback")


def test_legacy_keys_and_cached_preview_after_external_rewrite(lab):
    studio = lab.start()
    p = lab.game/A
    row = studio.i.db.file(KA, "file")
    _require_counter(row)
    old_key = (row["size"], row["mtime"], row["identity"])
    request = dict(key=KA, sha=row["sha256"])
    poster = studio.poster(request, 128)
    with Image.open(poster) as im:
        assert im.getpixel((0, 0))[0] > 245

    # The external writer retains the inode and explicitly restores the last-write time.
    blue = tiny(A, 0x001f)
    same_stamp(p, blue)
    assert catalog.stat_key(p) == old_key
    assert not catalog.matches_index(p, row)
    with pytest.raises(Conflict):
        studio.poster(request, 128)
    result = lab.run("scan", deep=False)
    assert (result["changed"], result["reused"], result["errors"]) == (1, 1, 0)
    new = studio.i.db.file(KA, "file")
    assert new["sha256"] == sha256(blue).hexdigest() != row["sha256"]
    assert new["info"]["_fileChange"] != row["info"]["_fileChange"]
    assert catalog.matches_index(p, new)
    with pytest.raises(Conflict):
        studio.poster(request, 128)
    updated = studio.poster(dict(key=KA, sha=new["sha256"]), 128)
    assert updated != poster
    with Image.open(updated) as im:
        assert im.getpixel((0, 0))[2] > 245
    lab.close()
    reopened = lab.start()
    assert reopened.i.db.file(KA, "file") == new
    assert lab.run("scan", deep=False)["reused"] == 2


def test_fast_rewrites_in_place_are_seen_even_on_coarse_ntfs_ticks():
    with isolated() as root:
        path, row = _indexed(root)
        _require_counter(row)
        key = catalog.stat_key(path)
        for i in range(48):
            data = tiny(A, 0xF800 if i % 2 else 0x001F)
            st = path.stat()
            with path.open("r+b") as file:
                file.write(data)
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
            assert catalog.stat_key(path) == key
            assert not catalog.matches_index(path, row)
            row, changed = catalog.inspect(root, A, None, row)
            assert changed and not row["error"] and row["sha256"] == sha256(data).hexdigest()


@pytest.mark.parametrize("reason", ("legacy", "empty-hash", "parse-error", "other-file",
                                   "changed-baseline", "deep"))
def test_untrusted_or_forced_rows_are_reinspected(monkeypatch, reason):
    with isolated() as root:
        p, old = _indexed(root)
        base = None
        if reason == "legacy":
            old["info"].pop("_fileChange")
            assert not catalog.matches_index(p, old)
        elif reason == "empty-hash":
            old["sha256"] = ""
            assert not catalog.matches_index(p, old)
        elif reason == "parse-error":
            old["error"] = "diagnostic"
            assert not catalog.matches_index(p, old)
        elif reason == "other-file":
            old["rel"] = "UI/LOADING/1259205.BNDL"
        elif reason == "changed-baseline":
            base = SimpleNamespace(files={A: {"sha256": old["sha256"]}})
        original = catalog.digest
        calls = []
        monkeypatch.setattr(catalog, "digest", lambda x: calls.append(x) or original(x))
        row, changed = catalog.inspect(root, A, base, old, deep=reason == "deep")
        assert changed and not row["error"] and calls == [p]
        assert row["sha256"] == sha256(tiny(A)).hexdigest()
        assert row["baseline"] == (row["sha256"] if base else "")
        assert catalog.matches_index(p, row)


@pytest.mark.parametrize("with_baseline", [False, True])
def test_mutation_during_hash_never_publishes_mixed_metadata(monkeypatch, with_baseline):
    with isolated() as root:
        p, old = _indexed(root)
        _require_counter(old)
        base = SimpleNamespace(files={A: {"sha256": old["sha256"]}}) if with_baseline else None
        original = catalog.digest
        writes = []

        def race(path):
            value = original(path)
            if not writes:
                same_stamp(path, tiny(A, 0x001f))
                writes.append(path)
            return value

        monkeypatch.setattr(catalog, "digest", race)
        row, changed = catalog.inspect(root, A, base, old, deep=True)
        assert changed and writes == [p] and row["error"] and not row["sha256"]
        assert not catalog.matches_index(p, row)
        fresh, changed = catalog.inspect(root, A, base, row)
        assert changed and not fresh["error"] and fresh["sha256"] == original(p)


def test_stably_damaged_file_can_still_be_identified_for_recovery():
    with isolated() as root:
        p, old = _indexed(root)
        damaged = bytes(old["size"])
        same_stamp(p, damaged)
        base = SimpleNamespace(files={A: {"sha256": old["sha256"]}})
        row, changed = catalog.inspect(root, A, base, old)
        assert changed and row["error"] and row["sha256"] == sha256(damaged).hexdigest()
        assert not catalog.matches_index(p, row)
        assert catalog.inspect(root, A, base, row)[1]


@pytest.mark.skipif(os.name != "nt", reason="Windows metadata failure modes")
@pytest.mark.parametrize("failure", ["unsupported", "unavailable"])
def test_missing_change_time_never_authorizes_incremental_reuse(monkeypatch, failure):
    with isolated() as root:
        def no_counter(path):
            if failure == "unavailable":
                raise OSError("metadata handle unavailable")
            return path.lstat(), None

        monkeypatch.setattr(catalog, "_windows_stat", no_counter)
        p, old = _indexed(root)
        assert old["info"]["_fileChange"] is None
        blue = tiny(A, 0x001f)
        same_stamp(p, blue)
        row, changed = catalog.inspect(root, A, None, old)
        assert changed and not row["error"] and row["sha256"] == sha256(blue).hexdigest()
        assert catalog.inspect(root, A, None, row)[1]
        monkeypatch.setattr(catalog, "digest", lambda _: pytest.fail("Browsing must not rehash"))
        assert catalog.matches_index(p, row)


def test_hard_links_and_redirected_paths_cannot_be_reused():
    with isolated() as root:
        p, old = _indexed(root)
        try:
            os.link(p, root/"alias.bin")
        except OSError as e:
            pytest.skip(f"Hard links unavailable here: {e}")
        with pytest.raises(Conflict):
            catalog.mapped_path(root, A)
        row, changed = catalog.inspect(root, A, None, old)
        assert changed and row["error"] and not row["sha256"]
        with pytest.raises(Conflict):
            catalog.mapped_path(root, "UI/LOADING/../LOADING/1259204.BNDL")


def test_full_library_incremental_work_is_proportional_to_real_edits(monkeypatch):
    # Use work counts, not a wall-time threshold sensitive to the test machine.
    with isolated() as home:
        game, app = home/"game", home/"app"
        definitions(app)
        files = [f"UI/LOADING/{1259204+i}.BNDL" for i in range(1260)]
        for rel in files:
            put(game/rel, tiny(rel))
        db = Database(app/"index.sqlite3")

        def scan():
            return catalog.scan(db, game, None, app/"RESOURCE_MAP", Task("扫描", "scan"))

        try:
            initial = scan()
            assert initial["changed"] == 1260 and not initial["errors"]
            rows = db.physical()
            _require_counter(rows[A])
            reads, parses = [], []
            digest, parse = catalog.digest, catalog.loading.inspect
            monkeypatch.setattr(catalog, "digest", lambda x: reads.append(x) or digest(x))
            monkeypatch.setattr(catalog.loading, "inspect", lambda x: parses.append(x) or parse(x))
            assert all(catalog.matches_index(game/rel, row) for rel, row in rows.items())
            warm = scan()
            assert warm["reused"] == 1260 and not warm["errors"] and not reads and not parses
            edited = {files[index] for index in (3, 27, 815, 1259)}
            for rel in edited:
                same_stamp(game/rel, tiny(rel, 0x001f))
            assert {rel for rel, row in rows.items()
                    if not catalog.matches_index(game/rel, row)} == edited
            assert not reads and not parses
            report = scan()
            assert (report["changed"], report["reused"], report["errors"]) == (4, 1256, 0)
            assert len(reads) == len(parses) == 4
            assert set(reads) == set(parses) == {game/rel for rel in edited}
        finally:
            db.close()


@pytest.mark.skipif(os.name != "nt", reason="Windows share modes")
def test_locked_source_allows_decoders_but_rejects_writers_and_releases_on_error(lab, monkeypatch):
    studio = lab.start()
    path = lab.game/A
    key = studio.i.db.file(KA, "file")["sha256"]
    request = {"key": KA, "sha": key}
    preview = catalog.loading.preview
    attempts = []

    def race(p, **options):
        assert p.read_bytes() == tiny(A)
        with pytest.raises(PermissionError):
            p.open("r+b").close()
        attempts.append(path)
        if len(attempts) == 2:
            raise ValueError("interrupted decoder")
        return preview(p, **options)

    monkeypatch.setattr(catalog.loading, "preview", race)
    with path.open("r+b"), pytest.raises(Conflict):
        studio.poster(request, 128)
    assert not list(studio.media.cache.iterdir())
    first = studio.poster(request, 128)
    with pytest.raises(ValueError, match="interrupted decoder"):
        studio.poster(request, 256)
    assert attempts == [path, path] and list(studio.media.cache.iterdir()) == [first]
    same_stamp(path, tiny(A, 0x001f))
    # Simulate an old resolve result arriving after the source changed.
    with pytest.raises(Conflict):
        studio.media.poster("loading", path, key, 384)
    assert list(studio.media.cache.iterdir()) == [first]


@pytest.mark.skipif(os.name != "nt", reason="Windows share modes")
def test_direct_import_rehashes_every_time_and_rejects_same_size_edits(lab, monkeypatch):
    from hpr import video
    media = lab.start().media
    path = lab.game/A
    calls = []
    original = video._media_digest

    def count(p, cancelled):
        calls.append(p)
        with pytest.raises(PermissionError):
            p.open("r+b").close()
        return original(p, cancelled)

    monkeypatch.setattr(video, "_media_digest", count)
    for _ in range(2):
        imported = media.accept(str(path), "loading", Task("导入", "import"))
        media.source(imported["id"]).check(deep=True)
    assert calls == [path, path]
    same_stamp(path, tiny(A, 0x001f))
    with pytest.raises(Conflict):
        media.source(imported["id"])
    fresh = media.accept(str(path), "loading", Task("导入", "import"))
    assert media.source(fresh["id"]).sha256 == sha256(tiny(A, 0x001f)).hexdigest()


def test_refused_thumbnail_ticket_never_registers_an_import(lab, monkeypatch):
    media = lab.start().media
    path = lab.game/A
    def reject(thumb):
        assert thumb.is_file()
        raise Conflict("ticket refused")
    monkeypatch.setattr(media, "ticket", reject)
    with pytest.raises(Conflict, match="ticket refused"):
        media.accept(str(path), "loading", Task("导入", "import"))
    assert not media._inputs and not media._tokens and not media._inspecting
    assert path.read_bytes() == tiny(A)


def _movie(path):
    import av
    from fractions import Fraction
    with av.open(str(path), "w") as output:
        output.metadata["comment"] = "test-version-A"
        track = output.add_stream("h264_mf", rate=24)
        ctx = track.codec_context
        ctx.width, ctx.height, ctx.pix_fmt = 320, 180, "yuv420p"
        ctx.options = {"hw_encoding": "0", "rate_control": "quality", "quality": "80"}
        for i in range(8):
            frame = av.VideoFrame.from_image(Image.new("RGB", (320, 180), (16, 24*i, 108)))
            frame.pts, frame.time_base = i, Fraction(1, 24)
            output.mux(track.encode(frame))
        output.mux(track.encode(None))
    return path


@pytest.mark.skipif(os.name != "nt", reason="Windows share modes and Media Foundation")
def test_replay_reuses_only_verified_source_fingerprints_and_protects_decoder(lab, monkeypatch):
    from hpr import video, video_filter
    media = lab.start().media
    path = _movie(lab.home/"测试片段.mp4")
    assert b"test-version-A" in path.read_bytes()
    key = sha256(path.read_bytes()).hexdigest()
    original = video._media_digest
    renderer = video_filter.render_mp4
    reads, renders = [], []

    def count(p, cancelled):
        if p == path:
            reads.append(p)
        return original(p, cancelled)

    def guarded_render(p, *args, **kwargs):
        with pytest.raises(PermissionError):
            p.open("r+b").close()
        renders.append(p)
        return renderer(p, *args, **kwargs)

    monkeypatch.setattr(video, "_media_digest", count)
    monkeypatch.setattr(video_filter, "render_mp4", guarded_render)
    outputs = []
    for _ in range(3):
        playback = media.play(path, key, Task("播放", "preview"))
        outputs.append(media.file(playback["url"].split("/")[1]))
        assert media.unpin(playback["url"])
    assert reads == [path] and renders == [path] and len(set(outputs)) == 1
    media.clear()
    media.play(path, key, Task("播放", "preview"))
    assert reads == [path, path] and renders == [path]
    same_stamp(path, path.read_bytes().replace(b"test-version-A", b"test-version-B"))
    with pytest.raises(Conflict):
        media.play(path, key, Task("播放", "preview"))
    assert reads == [path] * 3 and renders == [path]
    assert list(media.movies.iterdir()) == [outputs[0]]


@pytest.mark.skipif(os.name != "nt", reason="Windows cache ownership and Media Foundation")
@pytest.mark.parametrize("kind", ["jpeg", "mp4"])
def test_same_stamp_valid_cache_rewrites_are_never_adopted_or_deleted(lab, kind, monkeypatch):
    from hpr import cache, video
    studio = lab.start()
    media = studio.media
    manager = media.cache_manager
    if kind == "mp4":
        path = _movie(lab.home/"测试片段.mp4")
        key = sha256(path.read_bytes()).hexdigest()

    def create():
        if kind == "jpeg":
            return media.ticket(studio.poster({"key": KA}, 128))
        return media.play(path, key, Task("播放", "preview"))["url"]

    url = create()
    token = url.split("/")[1]
    cached = media.file(token)
    original = cached.read_bytes()
    assert manager.matches(cached)
    # Keep a decodable preview, even the dimensions/duration and all legacy
    # file identity fields. Only the actual content checksum distinguishes it.
    if kind == "jpeg":
        assert original[6:10] == b"JFIF"
        replacement = original[:15] + bytes([original[15] ^ 2]) + original[16:]
    else:
        assert original[4:8] == b"ftyp"
        brand = b"iso2" if original[8:12] != b"iso2" else b"isom"
        replacement = original[:8] + brand + original[12:]
    same_stamp(cached, replacement)
    if kind == "jpeg":
        with Image.open(cached) as image:
            image.load()
    else:
        assert video.probe(cached)["codec"] == "h264"
    assert not manager.matches(cached)
    with pytest.raises(FileNotFoundError):
        media.file(token)
    with pytest.raises(Conflict):
        media.ticket(cached)
    assert media.unpin(url)
    alternate = create()
    alternate_path = media.file(alternate.split("/")[1])
    assert alternate_path != cached
    assert media.unpin(alternate)
    later = cache.time.time_ns() + 60_000_000_000
    monkeypatch.setattr(cache, "time", SimpleNamespace(time_ns=lambda: later))
    manager.prune(0)
    assert not alternate_path.exists() and cached.read_bytes() == replacement


@pytest.mark.skipif(os.name != "nt", reason="Windows cache ownership")
def test_reopened_preview_checks_ledger_once_per_content_version(lab, monkeypatch):
    from hpr import cache
    studio = lab.start()
    poster = studio.poster({"key": KA}, 160)
    lab.close()
    resumed = lab.start()
    reads = []
    original = cache._hash

    def count(stream, task=None):
        reads.append(1)
        return original(stream, task)

    monkeypatch.setattr(cache, "_hash", count)
    for _ in range(3):
        assert resumed.poster({"key": KA}, 160) == poster
        assert resumed.media.unpin(resumed.media.ticket(poster))
    assert len(reads) == 1
