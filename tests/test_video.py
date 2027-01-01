"""Small synthetic colour bars exercise the code paths without any game writes."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import av
import numpy as np
from PIL import Image

from hpr import video
from hpr.video_filter import geometry, render_mp4

ROOT = Path(__file__).resolve().parents[1]
TEMP = ROOT / "tmp/video"
RAD = os.name == "nt" and video.find_rad() is not None


def media(path: Path, *, audio: bool = True, variant: int = 0, rotation=0, variable=False,
          sar=None, measurement_noise=False) -> None:
    """Moving colour bars. Use silence or a seeded noise signal for gain tests."""
    rng = np.random.default_rng(42)
    with av.open(str(path), "w") as dst:
        stream = dst.add_stream("mpeg4", rate=25)
        stream.codec_context.width, stream.codec_context.height = 320, 240
        stream.codec_context.pix_fmt = "yuv420p"
        if rotation:
            stream.set_display_rotation(rotation)
        if sar is not None:
            stream.codec_context.sample_aspect_ratio = sar
        stream.codec_context.bit_rate = 1_600_000
        sound = dst.add_stream("aac", rate=44100) if audio else None
        if sound:
            sound.codec_context.layout = "stereo"
        for i in range(60):
            if variable and i % 3 == 2:
                continue
            pixels = np.zeros((240, 320, 3), np.uint8)
            pixels[:, :80, variant % 3] = 255
            pixels[:, 80:240, (variant+1) % 3] = 255
            pixels[:, 240:, (variant+2) % 3] = 255
            pixels[112:128, i*5:i*5+12] = 255
            frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
            frame.pts = i
            frame.time_base = Fraction(1, 25)
            dst.mux(stream.encode(frame))
            if sound:
                noise = (rng.normal(0, .06, size=(2, 1764)).astype(np.float32) if measurement_noise
                         else np.zeros((2, 1764), np.float32))
                packet = av.AudioFrame.from_ndarray(noise, format="fltp", layout="stereo")
                packet.sample_rate = 44100
                packet.pts = i*1764
                packet.time_base = Fraction(1, 44100)
                dst.mux(sound.encode(packet))
        dst.mux(stream.encode(None))
        if sound:
            dst.mux(sound.encode(None))


class VideoCase(unittest.TestCase):
    def setUp(self):
        TEMP.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(dir=TEMP, prefix="video-test-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.input = self.base / "含 空格 影片.mp4"
        self.work = self.base / "临时目录"
        self.output = self.base / "编码 结果.bik"
        self.cache = self.base / "代理 缓存"
        media(self.input)
        self.before = sha256(self.input.read_bytes()).hexdigest()

    def render(self, **changes):
        options = dict(source=self.input, output=self.output, width=320, height=180, fps=30,
                       start=.15, end=.95, work=self.work)
        options.update(changes)
        return video.convert(**options)

    def assert_clean(self):
        if self.work.is_dir():
            self.assertEqual(list(self.work.iterdir()), [])
        self.assertEqual(sha256(self.input.read_bytes()).hexdigest(), self.before)

    def assert_progress(self, entries):
        self.assertGreaterEqual(len(entries), 2)
        self.assertEqual(entries, sorted(entries))
        self.assertEqual(entries[0], 0)
        self.assertEqual(entries[-1], 1)


class MediaTests(VideoCase):
    def test_metadata_and_frame(self):
        info = video.probe(self.input)
        self.assertEqual((info["width"], info["height"], info["frames"]), (320, 240, 60))
        self.assertEqual(info["audio_rates"], [44100])
        self.assertEqual(info["fps"], 25)
        self.assertAlmostEqual(info["duration"], 2.4)
        img = video.thumbnail(self.input, width=160, at=.8)
        self.assertEqual((img.mode, img.size), ("RGB", (160, 120)))
        self.assertGreater(img.getpixel((75, 10))[1], 240)
        self.assertEqual(video.thumbnail(self.input, at=50).size, (320, 240))
        self.assertRaises(video.VideoError, video.thumbnail, self.input, at=float("nan"))
        self.assertRaises(video.VideoCancelled, video.thumbnail, self.input, cancelled=lambda: True)

    def test_reject_corrupt_import_and_bad_settings(self):
        self.output.write_bytes(b"garbage")
        self.assertRaises(video.VideoError, video.probe, self.output)
        self.assertRaises(video.VideoError, video.probe, self.base/"missing.bik")
        self.assertRaises(video.VideoError, self.render)
        self.assertEqual(self.output.read_bytes(), b"garbage")
        self.output.unlink()
        for patch_data in ({"width": 301}, {"fps": 0}, {"fit": "invalid"},
                           {"x": -1}, {"volume": 2.5}, {"zoom": float("nan")}):
            with self.subTest(params=patch_data):
                self.assertRaises(video.VideoError, self.render, **patch_data)
                self.assertFalse(self.output.exists())
        self.assertRaises(video.VideoCancelled, self.render, cancelled=lambda: True)
        self.assert_clean()

    def test_rotation_and_variable_frame_rate(self):
        portrait = self.base / "竖屏.mp4"
        media(portrait, audio=False, rotation=90, variable=True)
        info = video.probe(portrait)
        self.assertEqual((info["width"], info["height"], info["rotation"]), (240, 320, 90))
        self.assertEqual(info["frames"], 40)
        shown = video.thumbnail(portrait, width=160, at=.4)
        self.assertEqual(shown.size, (120, 160))
        self.assertGreater(shown.getpixel((60, 15))[2], 230)
        result = self.base / "normalized.mp4"
        frames = render_mp4(portrait, result, width=120, height=160, fps=30, start=.45, end=1.25,
                            for_preview=True)
        self.assertEqual(frames, 24)
        self.assertGreater(video.thumbnail(result, at=.4).getpixel((60, 15))[2], 230)

    def test_non_square_pixels(self):
        anamorphic = self.base / "anamorphic.mp4"
        media(anamorphic, audio=False, sar=Fraction(4, 3))
        self.assertAlmostEqual(video.probe(anamorphic)["pixel_aspect"], 4/3)
        self.assertEqual(video.thumbnail(anamorphic, width=160).size, (160, 90))
        preview = video.proxy(anamorphic, self.cache, width=160, work=self.work)
        self.assertEqual(video.thumbnail(preview, width=160).size, (160, 90))

    def test_geometry(self):
        def crop(fit, x=.5, y=.5, zoom=1, sar=1):
            return dict(geometry(320, 240, 160, 90, fit=fit, x=x, y=y, zoom=zoom, sar=sar))

        self.assertEqual(crop("cover", y=0)["crop"], "320:180:0:0")
        self.assertEqual(crop("cover", y=1)["crop"], "320:180:0:60")
        self.assertEqual(crop("contain", x=1)["pad"], "160:90:40:0:black")
        self.assertEqual(crop("stretch", x=0, y=1, zoom=2)["crop"], "160:120:0:120")
        self.assertNotIn("pad", crop("contain", sar=4/3))

    def test_fit_and_zoom_actual_pixels(self):
        def image(fit, x=.5, zoom=1):
            dst = self.base / f"{fit}-{x}.mp4"
            count = render_mp4(self.input, dst, width=160, height=90, fps=30, start=.4, end=.8,
                               fit=fit, x=x, zoom=zoom, for_preview=True)
            self.assertEqual(count, 12)
            return video.thumbnail(dst, at=.2)
        self.assertLess(max(image("contain").getpixel((5, 15))), 10)
        self.assertGreater(image("stretch").getpixel((5, 15))[0], 240)
        self.assertGreater(image("cover", 0, 2).getpixel((50, 15))[0], 240)
        self.assertGreater(image("cover", 1, 2).getpixel((110, 15))[2], 240)

    def test_preview_cache_and_content_change(self):
        entries = []
        def preview():
            return video.proxy(self.input, self.cache, width=160, work=self.work,
                               progress=lambda x, _: entries.append(x))
        a = preview()
        self.assert_progress(entries)
        self.assertEqual(video.probe(a)["audio_rates"], [48000])
        entries.clear()
        original_mtime = a.stat().st_mtime_ns
        self.assertEqual(a, preview())
        self.assertEqual(a.stat().st_mtime_ns, original_mtime)
        self.assertEqual(entries, [1])
        a.write_bytes(b"incomplete")
        self.assertEqual(a, preview())
        self.assertEqual(video.probe(a)["frames"], 60)
        self.assert_clean()
        old = self.input.stat()
        media(self.input, variant=1)
        os.utime(self.input, ns=(old.st_atime_ns, old.st_mtime_ns))
        b = preview()
        self.assertNotEqual(a, b)

    def test_parallel_cache_build(self):
        def preview(_):
            return video.proxy(self.input, self.cache, width=160, work=self.work)
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(preview, range(3)))
        self.assertEqual(len(set(results)), 1)
        self.assertEqual(len(list(self.cache.iterdir())), 1)
        self.assert_clean()

    def test_cancellation_and_disk_space(self):
        progress = []
        self.assertRaises(video.VideoCancelled, video.proxy, self.input, self.cache,
                          progress=lambda n, text: progress.append(n),
                          cancelled=lambda: bool(progress) and progress[-1] > 0, work=self.work)
        self.assertFalse(self.cache.exists())
        usage = shutil.disk_usage(self.base)._replace(free=128)
        with patch.object(video.shutil, "disk_usage", return_value=usage):
            self.assertRaises(video.VideoError, video.proxy, self.input, self.cache, work=self.work)
        self.assertFalse(self.cache.exists())
        self.assert_clean()

    def test_unsupported_tool(self):
        tool = self.base / "radvideo64.exe"
        tool.write_bytes(b"MZ invalid")
        self.assertIsNone(video.find_rad(tool))
        self.assertRaises(video.VideoError, self.render, rad=tool)
        self.assert_clean()

    def test_setup_rejects_unknown_archive_and_cancel(self):
        install = self.base / "本地 工具"
        self.assertRaises(video.VideoError, video.configure_rad, install, package=self.input)
        self.assertRaises(video.VideoCancelled, video.configure_rad, install, cancelled=lambda: True)
        self.assertFalse(install.exists())
        install.mkdir()
        existing = install / "radvideo64.exe"
        existing.write_bytes(b"pre-existing")
        self.assertRaises(video.VideoError, video.configure_rad, install, package=self.input)
        self.assertEqual(existing.read_bytes(), b"pre-existing")
        self.assert_clean()

    @unittest.skipUnless((TEMP / "RADTools.exe").is_file(), "Requires the official installer in tmp/video")
    def test_verified_offline_setup(self):
        install = self.base / "本地 工具"
        events = []
        tool = video.configure_rad(install, package=TEMP / "RADTools.exe", work=self.work,
                                   progress=lambda n, _: events.append(n))
        self.assert_progress(events)
        self.assertEqual(list(install.iterdir()), [tool])
        self.assertEqual(video.find_rad(install), tool)
        self.assertEqual(video.configure_rad(install, package=self.base/"not-needed.exe"), tool)
        self.assert_clean()

    def test_copy_validation_and_abort_clean_up_private_files(self):
        stage = self.base / "input"
        stage.write_bytes(b"test copy")
        with patch.object(video, "_media_digest", return_value="digest mismatch"):
            self.assertRaises(video.VideoError, video._publish_new, stage, self.output, None)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.base.glob(".hpr-*.tmp")), [])
        self.assertEqual(stage.read_bytes(), b"test copy")

    @unittest.skipUnless(os.name == "nt", "Windows access control")
    def test_published_file_does_not_retain_private_directory_acl(self):
        with TemporaryDirectory(dir=self.base) as tmp:
            source = Path(tmp) / "source"
            source.write_bytes(b"test ACL")
            video._publish_new(source, self.output, None)
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        result = subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-Command",
             "$acl=[System.IO.File]::GetAccessControl($env:HPR_TEST_FILE); "
             "if ($acl.AreAccessRulesProtected -or $true -notin $acl.Access.IsInherited) {exit 1}"],
            env={**os.environ, "HPR_TEST_FILE": str(self.output)}, timeout=15,
            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


@unittest.skipUnless(RAD, "Requires a local signed RAD Video Tools installation on Windows")
class ConversionTests(VideoCase):
    def test_roundtrip_audio_and_muting(self):
        events = []
        meta = self.render(audio=True, volume=.65, progress=lambda p, _: events.append(p))
        self.assert_progress(events)
        self.assertEqual(meta["audio_rates"], [48000])
        self.assertEqual(meta["codec"], "BIKi")
        self.assertEqual(meta["frames"], 24)
        self.assertEqual(meta["duration"], .8)
        self.assertEqual(video.validate(self.output), meta)
        proxy = video.proxy(self.output, self.cache, width=160, work=self.work)
        self.assertEqual(video.probe(proxy)["audio_rates"], [48000])
        self.assertGreater(video.thumbnail(proxy, at=.7).getpixel((12, 10))[0], 210)
        muted = self.render(source=self.output, output=self.base/"muted.bik",
                            start=0, end=.8, audio=True, volume=0)
        self.assertEqual(muted["audio"], 0)
        self.assert_clean()

    def test_epic_signature_route(self):
        # Simulate an official build not covered by the known-good file digest.
        from hpr import video_rad
        tool = video.find_rad()
        video_rad._is_tool.cache_clear()
        try:
            with patch.object(video_rad, "VERIFIED_RAD", "not-in-manifest"):
                self.assertEqual(video.find_rad(tool), tool)
        finally:
            video_rad._is_tool.cache_clear()

    def test_bink_audio_gain(self):
        source = self.base / "测量信号.mp4"
        media(source, measurement_noise=True)

        def rms(volume):
            dst = self.base / f"gain-{volume}.bik"
            self.render(source=source, output=dst, audio=True, volume=volume)
            with av.open(str(dst)) as track:
                signal = np.concatenate([frame.to_ndarray() for frame in track.decode(audio=0)], axis=1)
            return float(np.sqrt((signal**2).mean()))
        full, half = rms(1), rms(.5)
        self.assertGreater(full, .01)
        self.assertAlmostEqual(half/full, .5, delta=.06)
        self.assert_clean()

    def test_exact_frame_counts(self):
        # Media Foundation previously rounded these inputs down by one.
        for i, (fps, n, audio) in enumerate(((30000/1001, 16, False), (60000/1001, 40, False),
                                             (24, 40, True), (30, 40, True), (60, 40, True),
                                             (25, 1, False))):
            with self.subTest(fps=fps, n=n, audio=audio):
                meta = self.render(output=self.base/f"{i}.bik", fps=fps, audio=audio,
                                   start=.15, end=.15+n/fps)
                self.assertEqual(meta["frames"], n)
                self.assertAlmostEqual(meta["fps"], fps, delta=.0001)
                self.assertEqual(meta["audio"], int(audio))
        self.assert_clean()

    def test_header_and_index_validation(self):
        self.render()
        raw = self.output.read_bytes()
        damaged = self.base / "bad.bik"
        for i, value in ((0, b"BIKz"), (4, 0), (8, 0), (12, 8), (16, 1), (20, 0),
                         (24, 0), (28, 0), (32, 0), (40, 50), (44, 124),
                         (48, 0), (44+4*24, len(raw)+4)):
            with self.subTest(offset=i):
                modified = bytearray(raw)
                modified[i:i+4] = value if isinstance(value, bytes) else struct.pack("<I", value)
                damaged.write_bytes(modified)
                self.assertRaises(video.VideoError, video.probe, damaged)
        for incomplete in (raw[:-4], raw[:27], raw[:4], raw+b"\x00"*4):
            damaged.write_bytes(incomplete)
            self.assertRaises(video.VideoError, video.probe, damaged)
        # The table still agrees with the file size. Decoding must detect the
        # damaged compressed data rather than trusting the container alone.
        first, next_frame = (n & ~1 for n in struct.unpack_from("<2I", raw, 44))
        damaged.write_bytes(raw[:first] + bytes([255])*(next_frame-first) + raw[next_frame:])
        self.assertEqual(video.probe(damaged)["frames"], 24)
        self.assertRaises(video.VideoError, video.validate, damaged)
        self.assert_clean()

    def test_cancel_rad_and_validation(self):
        for limit in (.27, .92, .99):
            events = []
            with self.subTest(limit=limit):
                self.assertRaises(video.VideoCancelled, self.render,
                                  progress=lambda n, _: events.append(n),
                                  cancelled=lambda: bool(events) and events[-1] >= limit)
                self.assertFalse(self.output.exists())
                self.assert_clean()

    def test_change_during_encode_aborts_commit(self):
        def on_progress(p, _):
            if p > .9:
                stamp = self.input.stat().st_mtime_ns
                os.utime(self.input, ns=(stamp, stamp+10_000_000))
        self.assertRaises(video.VideoError, self.render, progress=on_progress)
        self.assertFalse(self.output.exists())
        self.assert_clean()

    def test_no_clobber_if_output_created_mid_encode(self):
        def on_progress(p, _):
            if p > .9 and not self.output.exists():
                self.output.write_bytes(b"reserved by another user")
        self.assertRaises(video.VideoError, self.render, progress=on_progress)
        self.assertEqual(self.output.read_bytes(), b"reserved by another user")
        self.assert_clean()


def test_public_movie_catalog_only_contains_manifest_variants():
    root = ROOT / "RESOURCE_MAP"
    library = json.loads((root / "videos.json").read_bytes())
    labels = json.loads((root / "variant_names.json").read_bytes())
    stock = json.loads((root / "stock.json").read_bytes())
    expected = {p for p in stock["resources"] if p.startswith("UI/MOVIES")}
    actual = [entry["path"].upper() for movie in library["videos"].values()
              for entry in movie["variants"].values()]
    assert "snapshot" not in library and len(library["videos"]) == 96
    assert len(actual) == len(expected) == 180 and set(actual) == expected
    assert set(library["videos"]["1254886"]["variants"]) == {"std"}
    for number, name in labels["videos"].items():
        variants = library["videos"][number]["variants"]
        assert set(name["variants"]) == set(variants)
        for variant, entry in name["variants"].items():
            assert entry["sha256"] == variants[variant]["sha256"]


@unittest.skipUnless(os.environ.get("HPR_VIDEO_SNAPSHOT"), "Requires HPR_VIDEO_SNAPSHOT=<sealed backup path>")
class SnapshotTests(unittest.TestCase):
    def test_catalogue_and_all_covers(self):
        from hpr.snapshot import Snapshot, digest
        snap = Snapshot(Path(os.environ["HPR_VIDEO_SNAPSHOT"]))
        library = json.loads((ROOT / "RESOURCE_MAP/videos.json").read_text("utf-8"))
        # Verify the seal and each real file. No private snapshot identity is
        # needed in a distributable catalog of stock video metadata.
        snap.check_seal()
        self.assertEqual(len(library["videos"]), 96)
        self.assertEqual(len(library["screens"]), 33)
        self.assertEqual(len(library["sps"]), 139)
        self.assertEqual(len(library["screens"]["MAIN_MENU"]["movies"]), 6)
        self.assertEqual(len(library["screens"]["ONLINE"]["movies"]), 10)
        checked = set()
        for n, row in library["videos"].items():
            with self.subTest(movie=n):
                for key, data in row["variants"].items():
                    checked.add(data["path"].upper())
                    self.assertEqual(data["sha256"], snap.files[data["path"]]["sha256"])
                    self.assertEqual(digest(ROOT/data["cover"]), data["cover_sha256"])
                    with Image.open(ROOT/data["cover"]) as image:
                        image.verify()
                    path = snap.verified_file(data["path"])
                    meta = video.probe(path)
                    for field, value in meta.items():
                        self.assertEqual(value, data[field])
        self.assertEqual(len(checked), 180)
        # Validate any additional local videos directly against the sealed
        # local source. Their identifying data is never part of the package.
        from hpr.vault import RESOURCE
        local = {path.upper(): path for path in snap.files
                 if path.upper().endswith(".BIK") and RESOURCE.fullmatch(path)}
        for rel in local.keys() - checked:
            path = snap.verified_file(local[rel])
            metadata = video.validate(path)
            if rel == "UI/MOVIES_4K/1254886.BIK":
                self.assertEqual(metadata["codec"], "BIKi")
            checked.add(rel)
        self.assertEqual(checked, set(local))

    @unittest.skipUnless(RAD, "Requires RAD")
    def test_real_bink2_decode_and_convert(self):
        from hpr.snapshot import Snapshot, digest
        snap = Snapshot(Path(os.environ["HPR_VIDEO_SNAPSHOT"]))
        rel = "UI/MOVIES/1272088.BIK"
        source = snap.path / "game" / rel
        self.assertEqual(digest(source), snap.files[rel]["sha256"])
        with TemporaryDirectory(dir=TEMP, prefix="video-test-") as folder:
            dst = Path(folder) / "片段.bik"
            self.assertEqual(video.validate(source, work=folder)["codec"], "KB2j")
            info = video.convert(source, dst, width=480, height=270, fps=30, start=.2, end=.6,
                                 fit="cover", work=folder)
            self.assertEqual(info["codec"], "BIKi")
            self.assertEqual(info["frames"], 12)
            self.assertEqual(video.validate(dst), info)
        self.assertEqual(digest(source), snap.files[rel]["sha256"])


if __name__ == "__main__":
    unittest.main()
