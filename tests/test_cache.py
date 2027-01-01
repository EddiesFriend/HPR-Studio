"""Isolation boundary for cache eviction. No game, published workspace or user media."""
from concurrent.futures import CancelledError, ThreadPoolExecutor
from hashlib import sha256
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace

from PIL import Image
import pytest

from hpr import cache, media, video
from hpr.catalog import stat_key
from hpr.store import Database, stamped
from hpr.tasks import Task

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / "tmp/cache-qa"
pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows handle and Media Foundation tests")


@pytest.fixture
def env(monkeypatch):
    assert QA.resolve() == QA
    QA.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=QA, prefix="缓存 检查-") as name:
        base = Path(name)
        assert base.resolve() == base and base.parent == QA
        for key in ("TEMP", "TMP", "TMPDIR"):
            monkeypatch.setenv(key, name)
        monkeypatch.setattr(tempfile, "tempdir", name)
        store = media.Media(base, base / "资料")
        db = Database(store.data / "index.sqlite3")
        pinned = set()
        gc = cache.Cache(store.data, db, protected=lambda: pinned.copy(), grace_seconds=0)
        try:
            yield SimpleNamespace(root=base, data=store.data, db=db, gc=gc, pinned=pinned, m=store)
        finally:
            db.close()


def poster(env, number=1, kind="picture", role="", claim=True):
    image = Image.new("RGB", (240, 140), (number % 255, 67, 191))
    key = sha256(str(number).encode()).hexdigest()
    path = env.m.cache / f"{kind}-{role}{key}-320-2.{'jpg' if kind in ('loading', 'video') else 'png'}"
    stage = path.with_suffix(".part")
    image.save(stage, format="JPEG" if path.suffix == ".jpg" else "PNG")
    identity = stat_key(stage)
    stage.replace(path)
    if claim:
        assert env.gc.created(path, identity=identity)
    return path

def movie(path):
    import av
    from fractions import Fraction
    with av.open(str(path), "w") as output:
        track = output.add_stream("h264_mf", rate=24)
        track.codec_context.width, track.codec_context.height, track.codec_context.pix_fmt = 320, 180, "yuv420p"
        track.codec_context.options = {"hw_encoding": "0", "rate_control": "quality", "quality": "80"}
        for n in range(12):
            frame = av.VideoFrame.from_image(Image.new("RGB", (320, 180), (7, 20*n, 100)))
            frame.pts, frame.time_base = n, Fraction(1, 24)
            output.mux(track.encode(frame))
        output.mux(track.encode(None))
    return path


def test_real_preview_roundtrip_and_scoped_budget(env):
    pic = env.root / "原始导入.png"
    Image.new("RGBA", (160, 92), (12, 77, 85, 200)).save(pic)
    snapshot = pic.read_bytes()
    clip = movie(env.root / "静音 原片.mp4")
    original = clip.read_bytes()
    key = sha256(snapshot).hexdigest()
    thumb = env.m.poster("picture", pic, key, 128)
    proxy = video.proxy(clip, env.m.movies, width=192, work=env.m.work)
    assert env.gc.created(thumb, identity=stat_key(thumb))
    assert env.gc.created(proxy, identity=proxy.stat())
    assert video.probe(proxy)["codec"] == "h264"
    size1, size2 = thumb.stat().st_size, proxy.stat().st_size
    usage = env.gc.usage()
    assert usage["thumbnails"] == {"count": 1, "bytes": size1}
    assert usage["proxies"] == {"count": 1, "bytes": size2}
    assert usage["bytes"] == size1 + size2 and usage["count"] == 2
    env.pinned.add(proxy)
    assert env.gc.prune(0, "proxies")["overLimit"] == size2
    assert env.gc.prune(0, "thumbnails")["removedBytes"] == size1
    assert not thumb.exists() and proxy.is_file()
    env.pinned.clear()
    report = env.gc.prune(0, "proxies")
    assert report["removedBytes"] == size2 and report["count"] == 0 and not proxy.exists()
    assert not env.db.entries("cache-v1")
    assert env.m.poster("picture", pic, key, 128) == thumb and thumb.is_file()
    assert video.proxy(clip, env.m.movies, width=192, work=env.m.work) == proxy and proxy.is_file()
    assert clip.read_bytes() == original and pic.read_bytes() == snapshot


@pytest.mark.parametrize("kind,role", [
    ("decal", ""), ("decal", "D"), ("decal", "I"), ("decal", "M"),
    ("picture", ""), ("extra", ""), ("loading", ""), ("video", ""),
])
def test_only_known_poster_conventions_are_managed(env, kind, role):
    path = poster(env, kind=kind, role=role)
    assert env.gc.touch(path)
    size = path.stat().st_size
    assert env.gc.prune(size)["removedCount"] == 0
    report = env.gc.prune(size - 1)
    assert not path.exists() and report["removedCount"] == 1 and report["removedBytes"] == size


def test_no_adoption_of_existing_valid_media_or_user_data(env):
    managed = poster(env, 1)
    manual = poster(env, 2, claim=False)
    # An exact filename and valid image do not establish ownership.
    assert not env.gc.touch(manual)
    saved = {manual: manual.read_bytes()}
    for folder in [env.m.cache, env.m.movies, env.m.work, env.data / "versions",
                   env.data / "queue", env.root / "backup", env.root / "evidence",
                   env.m.cache / "my-library", env.m.movies / "subfolder"]:
        folder.mkdir(exist_ok=True)
        path = folder / ("补拍.png" if folder == env.m.cache else manual.name)
        path.write_bytes(saved[manual])
        saved[path] = path.read_bytes()
        assert not env.gc.touch(path)
        assert not env.gc.created(path)
    for name in ["hold.part", ".hpr-other.tmp", "user.png", "picture-" + "c"*64 + "-96-1.png"]:
        path = env.m.cache / name
        path.write_bytes(b"manual")
        saved[path] = path.read_bytes()
        assert not env.gc.created(path)
    db = env.db
    db.put("user", manual.name, {"must": "survive"})
    report = cache.Cache(env.data, db, grace_seconds=0).prune(0)
    assert report["unmanagedCount"] >= 7 and report["removedCount"] == 1
    assert not managed.exists() and report["overLimit"] == 0
    assert db.get("user", manual.name) == {"must": "survive"}
    assert all(path.read_bytes() == content for path, content in saved.items())


@pytest.mark.parametrize("pattern", [
    "decal-X@-128-2.png", "extra-D@-128-2.png", "video-@-128-2.png",
    "loading-@-127-2.png", "picture-@-128-2.jpg", "picture-@-95-2.png",
    "picture-@-0256-2.png", "picture-@-2561-2.png", "picture-@-128-1.png",
    "picture-@-128-2.png.bak", "picture-@-128-2.webp", "picture-@-１２８-2.png",
    "picture-@-128-2.PNG", "video-@.mp4",
])
def test_whitelist_rejects_path_lookalikes(env, pattern):
    path = env.m.cache / pattern.replace("@", "3" * 64)
    Image.new("RGB", (60, 60)).save(path, format="PNG")
    assert not env.gc.created(path)
    assert env.gc.prune(0)["removedCount"] == 0 and path.is_file()


@pytest.mark.parametrize("bad", ["truncated", "wrong_format", "wrong_dimensions", "broken_mp4", "empty"])
def test_publication_rejects_damaged_or_unexpected_content(env, bad):
    path = poster(env, claim=False)
    if bad == "truncated":
        path.write_bytes(path.read_bytes()[:-8])
    elif bad == "wrong_format":
        Image.new("RGB", (24, 24)).save(path, format="JPEG")
    elif bad == "wrong_dimensions":
        Image.new("RGB", (512, 72)).save(path)
    elif bad == "broken_mp4":
        path = env.m.movies / ("video-" + "e"*64 + ".mp4")
        path.write_bytes(b"\0\0\0\x18ftypisom" + b"x"*32)
    else:
        path.write_bytes(b"")
    assert not env.gc.created(path)
    assert env.gc.prune(0)["removedCount"] == 0 and path.is_file()


def test_staging_identity_prevents_publication_race(env):
    path = poster(env, claim=False)
    original_stat, original_key = path.stat(), stat_key(path)
    substitute = env.root / "替换.png"
    substitute.write_bytes(path.read_bytes())
    os.utime(substitute, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
    substitute.replace(path)
    assert stat_key(path)[:2] == original_key[:2] and stat_key(path)[2] != original_key[2]
    assert not env.gc.created(path, identity=original_stat)
    assert not env.gc.created(path, identity=original_key)
    assert not env.gc.touch(path) and not env.gc.prune(0)["removedCount"] and path.is_file()


def test_lru_access_is_batched_persists_and_does_not_hash_on_hits(env, monkeypatch):
    times = iter(range(10**18, 10**18 + 1_000_000))
    monkeypatch.setattr(cache, "time", SimpleNamespace(time_ns=lambda: next(times)))
    old, newer, latest = [poster(env, n) for n in range(3)]
    original = env.db.rows
    calls = []
    def rows(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    with monkeypatch.context() as ctx:
        ctx.setattr(env.db, "rows", rows)
        ctx.setattr(cache, "_hash", lambda *a: pytest.fail("unnecessary disk hash"))
        with ThreadPoolExecutor(max_workers=8) as pool:
            assert all(pool.map(lambda _: env.gc.touch(old), range(300)))
        assert not calls
        env.gc.flush()
        assert len(calls) == 1
        assert env.gc.prune(env.gc.usage()["bytes"])["removedCount"] == 0
    gc = cache.Cache(env.data, env.db, grace_seconds=0)
    budget = old.stat().st_size + latest.stat().st_size
    result = gc.prune(budget)
    assert old.exists() and latest.exists() and not newer.exists()
    assert result["bytes"] == budget and result["overLimit"] == 0


def test_grace_and_input_or_ticket_protection(env, monkeypatch):
    clock = [100_000_000_000]
    monkeypatch.setattr(cache, "time", SimpleNamespace(time_ns=lambda: clock[0]))
    gc = cache.Cache(env.data, env.db, lambda: env.pinned.copy())
    one, two = poster(env, 1, claim=False), poster(env, 2, claim=False)
    assert gc.created(one) and gc.created(two)
    clock[0] += 14_000_000_000
    assert gc.prune(0)["protectedCount"] == 2
    assert gc.touch(one)
    clock[0] += 3_000_000_000
    env.pinned.add(two)
    result = gc.prune(0)
    assert result["protectedBytes"] == result["overLimit"] == result["bytes"]
    assert result["skipped"] == 2 and one.exists() and two.exists()
    clock[0] += 16_000_000_000
    assert gc.prune(0)["removedCount"] == 1
    assert not one.exists() and two.exists()
    env.pinned.clear()
    assert gc.prune(0)["removedCount"] == 1 and not two.exists()


def test_busy_file_and_readonly_are_not_forced(env):
    busy, locked = poster(env, 1), poster(env, 2)
    locked.chmod(0o444)
    try:
        with busy.open("rb") as stream:
            report = env.gc.prune(0)
            assert report["removedCount"] == 0 and report["skipped"] >= 1
            assert report["overLimit"] == busy.stat().st_size
            assert busy.exists() and stream.read(8).startswith(b"\x89PNG")
        assert env.gc.prune(0)["removedCount"] == 1 and locked.is_file()
    finally:
        locked.chmod(0o600)


def test_hardlinks_and_alternate_streams_are_not_lost(env):
    shared, edited = poster(env, 1), poster(env, 2)
    link = env.root / "另一条引用.png"
    os.link(shared, link)
    assert shared.stat().st_nlink > 1 and not env.gc.created(shared)
    before = edited.stat()
    extra = Path(str(edited) + ":manual-notes")
    extra.write_bytes(b"user metadata")
    os.utime(edited, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert not env.gc.created(edited)
    assert env.gc.prune(0)["removedCount"] == 0
    assert shared.is_file() and link.read_bytes() == shared.read_bytes()
    assert edited.is_file() and extra.read_bytes() == b"user metadata"


@pytest.mark.parametrize("redirect", ["leaf", "intermediate"])
def test_directory_junction_even_with_matching_receipt_is_not_followed(env, redirect):
    import _winapi
    path = poster(env)
    if redirect == "leaf":
        original, renamed = env.m.cache, env.root / "放置位置"
        original.rename(renamed)
        _winapi.CreateJunction(str(renamed), str(original))
    else:
        # Keep the database open in the real directory while accessing the
        # same files through an untrusted parent. Never redirect a real path.
        renamed, original = env.root, env.root / "别名"
        _winapi.CreateJunction(str(renamed), str(original))
    try:
        assert original.is_junction() and original.resolve() == renamed
        if redirect == "intermediate":
            shadow = original / env.data.name
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(env.db, "path", shadow / env.db.path.name)
                guarded = cache.Cache(shadow, env.db, grace_seconds=0)
                assert guarded.prune(0)["removedCount"] == 0
                assert not guarded.created(shadow / "thumbnails" / path.name)
        else:
            assert env.gc.prune(0)["removedCount"] == 0
            assert not env.gc.created(path)
        assert path.is_file()
    finally:
        assert (original.parent.resolve().is_relative_to(env.root) and original.is_junction()
                and original.resolve() == renamed and renamed.is_relative_to(env.root))
        original.rmdir()
    assert renamed.exists()


def test_same_content_replaced_file_is_not_the_owned_inode(env):
    path = poster(env)
    old = path.stat()
    new = env.root / "新的用户图片.png"
    new.write_bytes(path.read_bytes())
    os.utime(new, ns=(old.st_atime_ns, old.st_mtime_ns))
    new.replace(path)
    assert path.stat().st_ino != old.st_ino
    env.gc.touch(path)
    assert env.gc.prune(0)["unmanagedCount"] == 1 and path.exists()


def test_modified_same_size_same_mtime_same_inode_is_rehashed(env):
    path = poster(env)
    before = path.stat()
    data = bytearray(path.read_bytes())
    data[32] ^= 1
    path.write_bytes(data)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_ino == before.st_ino and path.stat().st_mtime_ns == before.st_mtime_ns
    report = env.gc.prune(0)
    assert report["removedBytes"] == 0 and report["skipped"] == 1
    assert path.read_bytes() == data and env.db.entries("cache-v1")


def test_broken_receipt_and_forged_path_cannot_trigger_unlink(env):
    one, two = poster(env, 1), poster(env, 2)
    k1, k2 = "thumbnails/" + one.name, "thumbnails/" + two.name
    row = env.db.get("cache-v1", k1)
    bad = "../backup/" + one.name
    env.db.put("cache-v1", bad, stamped({**row, "id": bad}))
    env.db.put("cache-v1", k1, {**row, "checksum": "0" * 64})
    with env.db.transaction() as conn:
        conn.execute("UPDATE kv SET data='{' WHERE section=? AND id=?", ("cache-v1", k2))
    env.gc.flush()
    report = env.gc.prune(0)
    assert not report["removedCount"] and report["unmanagedCount"] == 2
    assert one.exists() and two.exists()
    assert len(env.db.rows("SELECT id FROM kv WHERE section='cache-v1'")) == 3


@pytest.mark.parametrize("event", ["pin", "touch"])
def test_new_reader_during_hash_vetoes_disposition(env, monkeypatch, event):
    path = poster(env)
    digest = cache._hash
    def race(stream, task=None):
        result = digest(stream, task)
        if event == "touch":
            assert env.gc.touch(path)
        else:
            env.pinned.add(path)
        return result
    monkeypatch.setattr(cache, "_hash", race)
    assert env.gc.prune(0)["removedCount"] == 0 and path.is_file()


def test_no_path_based_fallback_after_disposition_failure(env, monkeypatch):
    path = poster(env)
    def unavailable(*args):
        raise PermissionError("cannot mark file")
    monkeypatch.setattr(cache, "_discard", unavailable)
    assert env.gc.prune(0)["removedCount"] == 0
    assert path.is_file() and env.db.entries("cache-v1")


def test_cancellation_during_second_entry_keeps_receipts_consistent(env, monkeypatch):
    files = [poster(env, n) for n in range(4)]
    task = Task("清理", "cache")
    original = cache._discard
    def cancel_after_first(stream):
        original(stream)
        task.cancel()
    monkeypatch.setattr(cache, "_discard", cancel_after_first)
    with pytest.raises(CancelledError):
        env.gc.prune(0, task=task)
    left = [p for p in files if p.exists()]
    assert len(left) == 3 and 0 < task.progress < 1
    assert {k.split("/")[1] for k in env.db.entries("cache-v1")} == {p.name for p in left}
    with pytest.raises(CancelledError):
        env.gc.prune(0, task=task)
    assert all(p.exists() for p in left)


def test_two_parallel_cleanups_only_report_confirmed_deletions_once(env):
    paths = [poster(env, n) for n in range(32)]
    size = sum(p.stat().st_size for p in paths)
    with ThreadPoolExecutor(max_workers=2) as pool:
        reports = list(pool.map(env.gc.prune, (0, 0)))
    assert sum(r["removedBytes"] for r in reports) == size
    assert sum(r["removedCount"] for r in reports) == len(paths)
    assert all(not p.exists() for p in paths) and not env.db.entries("cache-v1")


@pytest.mark.parametrize("limit,kind", [(-1, "all"), (True, "all"), (None, "all"),
                                        (1.1, "all"), (0, "backup"), (0, ".."), (0, None)])
def test_invalid_budget_never_touches_content(env, limit, kind):
    path = poster(env)
    with pytest.raises(ValueError):
        env.gc.prune(limit, kind)
    assert path.exists()


def test_manager_rejects_database_at_another_location(env):
    for path in [env.root, Path("."), env.data / ".." / env.data.name, Path(r"\\host\share")]:
        with pytest.raises(ValueError):
            cache.Cache(path, env.db)
    with pytest.raises(ValueError):
        cache.Cache(env.data, env.db, grace_seconds=float("nan"))

@pytest.fixture
def managed(env, monkeypatch):
    # Replace the clock, not the file APIs. No sleeps while testing actual
    # grace periods, tickets, and a newly opened media manager.
    clock = [10**18]
    monkeypatch.setattr(cache, "time", SimpleNamespace(time_ns=lambda: clock[0]))
    def advance():
        clock[0] += 20_000_000_000
    controller = media.Media(env.root, env.data, env.db)
    return SimpleNamespace(m=controller, gc=controller.cache_manager, advance=advance)


def test_media_database_records_only_fresh_outputs_and_pins_tickets(env, managed, monkeypatch):
    m, gc = managed.m, managed.gc
    clip = movie(env.root / "视频示例.mp4")
    original = clip.read_bytes()
    key = sha256(original).hexdigest()
    thumbnail = m.poster("video", clip, key, 160)
    first = m.play(clip, key, Task("播放", "preview"))
    token = first["url"].split("/")[1]
    proxy = m.file(token)
    assert gc.usage()["count"] == 2
    assert set(env.db.entries("cache-v1")) == {"thumbnails/" + thumbnail.name, "proxies/" + proxy.name}
    with monkeypatch.context() as patch:
        patch.setattr(gc, "created", lambda *a, **k: pytest.fail("adopted a cache hit"))
        patch.setattr(video, "_publish_new", lambda *a, **k: pytest.fail("rendered twice"))
        patch.setattr(video, "thumbnail", lambda *a, **k: pytest.fail("decoded twice"))
        assert m.poster("video", clip, key, 160) == thumbnail
        assert m.file(m.play(clip, key, Task("播放", "preview"))["url"].split("/")[1]) == proxy
    managed.advance()
    report = gc.prune(0)
    assert report["protectedCount"] == 1 and report["removedCount"] == 1
    assert not thumbnail.exists() and proxy.is_file() and m.file(token) == proxy
    managed.advance()
    m.clear()
    assert gc.prune(0)["removedCount"] == 1 and not proxy.exists()
    assert clip.read_bytes() == original
    with pytest.raises(FileNotFoundError):
        m.file(token)


def test_cached_input_stays_pinned_while_inspected_and_in_use(env, managed, monkeypatch):
    m, gc = managed.m, managed.gc
    original = env.root / "导入.png"
    Image.new("RGB", (190, 90), "lime").save(original)
    key = sha256(original.read_bytes()).hexdigest()
    poster_path = m.poster("picture", original, key, 128)
    managed.advance()
    read = media.read_image
    def check_pin(path):
        managed.advance()
        assert path == poster_path and gc.prune(0)["protectedCount"] == 1
        return read(path)
    monkeypatch.setattr(media, "read_image", check_pin)
    imported = m.accept(str(poster_path), "picture", Task("导入", "accept"))
    assert not m._inspecting
    managed.advance()
    assert gc.prune(0)["protectedCount"] == 2
    assert m.source(imported["id"]).path == poster_path
    managed.advance()
    m.clear()
    assert gc.prune(0)["removedCount"] == 2 and original.is_file()


def test_cancelled_cached_input_releases_pin(env, managed):
    pic = env.root / "测试.png"
    Image.new("RGB", (96, 96)).save(pic)
    path = managed.m.poster("picture", pic, sha256(pic.read_bytes()).hexdigest(), 96)
    task = Task("导入", "accept")
    task.cancel()
    with pytest.raises(CancelledError):
        managed.m.accept(str(path), "picture", task)
    assert not managed.m._inspecting
    managed.advance()
    assert managed.gc.prune(0)["removedCount"] == 1


@pytest.mark.parametrize("other", ["valid", "invalid", "replaced", "hardlinked"])
def test_media_preserves_conflicting_thumbnail_and_reuses_alternate(env, managed, other):
    m, gc = managed.m, managed.gc
    source = env.root / "源图.png"
    Image.new("RGBA", (240, 160), (5, 47, 31, 255)).save(source)
    key = sha256(source.read_bytes()).hexdigest()
    path = m.cache / f"picture-{key}-128-2.png"
    if other in ("replaced", "hardlinked"):
        assert m.poster("picture", source, key, 128) == path
    if other == "hardlinked":
        os.link(path, env.root / "保留.png")
    elif other == "invalid":
        path.write_bytes(b"manual incomplete bytes")
    else:
        saved = env.root / "green.png"
        Image.new("RGB", (80, 80), "green").save(saved)
        saved.replace(path)
    protected_bytes = path.read_bytes()
    generated = m.poster("picture", source, key, 128)
    assert generated != path and generated.is_file()
    assert m.poster("picture", source, key, 128) == generated
    m.cache_manager.flush()
    reopened = media.Media(env.root, env.data, env.db)
    assert reopened.poster("picture", source, key, 128) == generated
    managed.advance()
    assert reopened.cache_manager.prune(0)["removedCount"] == 1
    assert not generated.exists() and path.read_bytes() == protected_bytes


def test_media_never_replaces_manually_supplied_proxy(env, managed):
    m, gc = managed.m, managed.gc
    clip = movie(env.root / "用户影片.mp4")
    key = sha256(clip.read_bytes()).hexdigest()
    # The same rendered file without an ownership record simulates a preview
    # from a different installation. It must not be claimed or overwritten.
    unowned = video.proxy(clip, m.movies, width=1280, work=m.work)
    before = unowned.read_bytes()
    first = m.play(clip, key, Task("播放", "preview"))
    ours = m.file(first["url"].split("/")[1])
    assert ours != unowned and ours.is_file() and unowned.read_bytes() == before
    managed.advance()
    m.clear()
    report = gc.prune(0)
    assert report["unmanagedCount"] == 1 and report["removedCount"] == 1
    assert unowned.read_bytes() == before and not ours.exists()


def test_destination_occupied_during_render_is_preserved(env, managed, monkeypatch):
    m = managed.m
    source = env.root / "原始.png"
    Image.new("RGB", (96, 96)).save(source)
    key = sha256(source.read_bytes()).hexdigest()
    target = m.cache / f"picture-{key}-128-2.png"
    save = Image.Image.save
    def racing_save(*args, **kwargs):
        save(*args, **kwargs)
        target.write_bytes(b"written after preflight")
    monkeypatch.setattr(Image.Image, "save", racing_save)
    with pytest.raises(FileExistsError):
        m.poster("picture", source, key, 128)
    assert target.read_bytes() == b"written after preflight"
    assert not list(m.cache.glob("*.part")) and not env.db.entries("cache-v1")


def test_concurrent_poster_waits_for_disposition_check_and_reuses_file(env, managed, monkeypatch):
    from threading import Event
    m, gc = managed.m, managed.gc
    source = env.root / "源图.png"
    Image.new("RGBA", (144, 144), (23, 67, 14, 200)).save(source)
    key = sha256(source.read_bytes()).hexdigest()
    path = m.poster("picture", source, key, 128)
    managed.advance()
    before = stat_key(path)
    started, reader = Event(), Event()
    old_hash = cache._hash
    def hash_during_reader(*args):
        started.set()
        assert reader.wait(timeout=5)
        return old_hash(*args)
    clock = cache.time.time_ns
    def during_touch():
        # Signal from *inside* touch's lock so deletion cannot win the
        # interval between signalling the event and updating the timestamp.
        if started.is_set():
            reader.set()
        return clock()
    monkeypatch.setattr(cache, "_hash", hash_during_reader)
    monkeypatch.setattr(cache.time, "time_ns", during_touch)
    with ThreadPoolExecutor(max_workers=2) as pool:
        cleanup = pool.submit(gc.prune, 0)
        assert started.wait(timeout=5)
        read = pool.submit(m.poster, "picture", source, key, 128)
        assert cleanup.result(timeout=5)["removedCount"] == 0
        assert read.result(timeout=5) == path
    assert stat_key(path) == before and list(m.cache.iterdir()) == [path]


def test_unicode_supplementary_characters_in_workspace(env):
    data = env.root / ("中文" + "\U0001F4BE" * 5)
    db = Database(data / "index.sqlite3")
    try:
        m = media.Media(env.root, data, db)
        image = Image.new("RGB", (128, 128))
        path = m.poster("picture", env.root, "1"*64, 128, picture=image)
        assert m.cache_manager.usage()["count"] == 1
        assert cache.Cache(data, db, grace_seconds=0).prune(0)["removedCount"] == 1
        assert not path.exists()
    finally:
        db.close()


def test_validly_formatted_ledger_retargeted_to_different_file_is_not_trusted(env):
    p = poster(env)
    key = "thumbnails/" + p.name
    old = env.db.get("cache-v1", key)
    new = env.root / "手工.png"
    Image.new("RGB", (160, 144), "blue").save(new)
    new.replace(p)
    old.update(identity=cache._identity(p.stat()), sha256=sha256(p.read_bytes()).hexdigest())
    env.db.put("cache-v1", key, stamped(old))
    assert not env.gc.prune(0)["removedCount"] and p.is_file()


def test_incomplete_hash_after_cancellation_cannot_commit(env, monkeypatch):
    path = poster(env)
    task = Task("清理", "cache")
    original = cache._hash
    def interrupted(stream, task=None):
        task.cancel()
        return original(stream, task)
    monkeypatch.setattr(cache, "_hash", interrupted)
    with pytest.raises(CancelledError):
        env.gc.prune(0, task=task)
    assert path.is_file() and env.gc.usage()["count"] == 1
