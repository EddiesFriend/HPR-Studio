"""No game bytes or fonts are redistributed. Local inputs are optional and read-only."""
from base64 import b64decode
from io import BytesIO
import os
from pathlib import Path
import struct

import pytest
from PIL import Image

from hpr import dashboard_api, dashboard_font as font, media
from hpr.dashboard_style import FONTS


@pytest.mark.parametrize("part,default,other,base,large", [
    ("speed", "speed", "gear", 32, 36), ("gear", "gear", "speed", 16, 18),
    ("odo", "speed", "gear", 12, 12)])
def test_font_locale_overrides(part, default, other, base, large):
    for locale in ("", "en", "de", "fr", "it", "nl", "es"):
        assert font._resolve(part, "stock", locale) == (default, base)
        assert font._resolve(part, "alternate", locale) == (other, base)
    for locale in ("zh", "ja", "ru", "pl", "cs", "hu"):
        points = 14 if locale in ("pl", "cs", "hu") and part == "odo" else large
        for choice in ("stock", "alternate"):
            assert font._resolve(part, choice, locale) == (locale if locale in ("zh", "ja") else "east", points)
        for override in FONTS:
            assert font._resolve(part, override, locale) == (override, points)


def test_readouts_no_local_atlas(tmp_path, monkeypatch):
    monkeypatch.setattr(font, "locale_hint", lambda: "zh")
    game = tmp_path / "demo"
    directory = game / "UI/FONTS"
    directory.mkdir(parents=True)
    p = directory / "232329.BNDL"
    p.write_bytes(b"bad header")
    missing = font.from_game(game)
    assert missing.locale == "zh" and missing.faces == {}
    assert not font.draw(None, missing, "speed", {"font": "stock"}, "186", "#FFFFFF")
    monkeypatch.setattr(font, "locale_hint", lambda: "en")
    assert font.from_game(game).stamp != missing.stamp
    assert p.read_bytes() == b"bad header"


def test_odometer_preview_uses_game_decimal_mark_not_font(monkeypatch):
    from hpr import dashboard
    shown = []
    def draw(_canvas, _book, _part, _options, text, _color):
        shown.append(text)
        return True
    monkeypatch.setattr(font, "draw", draw)
    for lang, selection in (("ru", "speed"), ("ru", "stock"), ("pl", "gear"),
                            ("en", "east"), ("zh", "stock")):
        book = font.FontBook({}, lang, "local")
        dashboard._readouts(None, {"odo": {"font": selection, "color": "#FFFFFF"}}, "#FFFFFF", book)
    assert shown == ["985,2", "985,2", "985,2", "11,985.2", "11,985.2"]


def test_odometer_digit_slots_keep_punctuation_at_natural_width():
    strip = Image.new("LA", (2, 4), (255, 255))
    glyphs = {"0": [0, 2, 4, 0, 0, 6], ".": [0, 2, 4, 0, 0, 3]}
    book = font.FontBook({"zh": (strip, glyphs, 12)}, "en", "local")
    target = Image.new("RGBA", (648, 468))
    options = dict(font="zh", x=0, y=0, size=100)
    assert font.draw(target, book, "odo", options, "0.0", "#FFFFFF")
    left_edges = [i for i in range(1, target.width)
                  if target.getpixel((i,375))[3] and not target.getpixel((i-1,375))[3]]
    assert left_edges == [294, 314, 329]


def _fake_description():
    chars = sorted(font.CHARACTERS)
    ends = 0x2C0 + 32 * len(chars)
    data = bytearray(ends + 16)
    struct.pack_into("<5fIQQ", data, 16, 2., 2., 0., 0., 0., len(chars), 0x2C0, 0x290)
    struct.pack_into(f"<{len(chars)}H", data, 0x290, *map(ord, chars))
    struct.pack_into("<129H", data, 0x38, *(sum(ord(ch)<i for ch in chars) for i in range(129)))
    for i, char in enumerate(chars):
        struct.pack_into("<7fI", data, 0x2C0+32*i, -1/16 if char == "," else 0,
                         0., .5, .5, 0., .125, .5, 0x203E8)
    return data


def test_readout_bounds_alignment_uv_alpha_and_advance(monkeypatch):
    data = _fake_description()
    raw = (b"\xff\x00" + bytes(14))*16  # solid BC3 alpha
    monkeypatch.setattr(font, "_streams", lambda *_: (data, 16, 16, raw))
    strip, metrics, em = font.sample(b"", 232329)
    assert em == 8 and metrics["1"][1:] == [8, 8, 0., 2., 8.]
    x = metrics[","][0]
    assert strip.getpixel((x, 0)) == (255, 0)
    assert strip.getpixel((x+1, 0)) == (255, 255)
    target = Image.new("RGBA", (648, 512))
    options = dict(font="stock", opacity=75, x=0, y=0, size=100)
    book = font.FontBook({"speed": (strip, metrics, em)}, "", "local")
    assert font.draw(target, book, "speed", options, "186", "#32E9D1")
    assert target.getpixel((317, 308)) == (50, 233, 209, 191)
    for off, fmt, value in ((0x10, "f", float("nan")), (0x24, "I", 10000), (0x28, "Q", 0),
                            (0x30, "Q", 0x291), (0x38+2*ord("R"), "H", 14),
                            (0x138, "H", 15), (0x290, "H", ord("1")), (0x2C0, "f", -1.),
                            (0x2C4, "f", float("inf")), (0x2C8, "f", 1.5), (0x2D8, "f", -1.)):
        data = _fake_description()
        struct.pack_into("<"+fmt, data, off, value)
        with pytest.raises(ValueError):
            font.sample(b"", 232329)


def test_poster_cache_key_includes_local_glyphs(tmp_path, monkeypatch):
    from hashlib import sha256
    from hpr import dashboard
    media_server = media.Media(tmp_path, tmp_path / "media")
    p = tmp_path / "dashboard"
    p.write_bytes(b"cache identity")
    digest = sha256(p.read_bytes()).hexdigest()
    monkeypatch.setattr(dashboard, "preview", lambda path, fonts: Image.new(
        "RGBA", (48, 48), "red" if fonts.locale == "en" else "blue"))
    def render(locale):
        return media_server.poster("dashboard", p, digest, 128, fonts=font.FontBook({}, locale, locale))
    first, second = render("en"), render("ja")
    assert first != second and first == render("en")
    with Image.open(second) as image:
        assert image.getpixel((4, 4)) == (0, 0, 255, 255)


@pytest.mark.parametrize("key", FONTS)
def test_local_glyphs_match_full_atlas(key):
    root = os.getenv("HPR_FONT_GAME", os.getenv("HPR_DASHBOARD_GAME"))
    if not root or not (Path(root) / "UI/FONTS").is_dir():
        pytest.skip("Set HPR_FONT_GAME to a local resource copy with UI/FONTS")
    fid = FONTS[key]
    path = Path(root) / "UI/FONTS" / f"{fid}.BNDL"
    raw = path.read_bytes()
    with pytest.raises(ValueError):
        font.sample(raw, fid + 1)
    with pytest.raises(ValueError):
        font.sample(raw[:len(raw)//2], fid)
    book = font.from_game(Path(root))
    out = book.previews(dashboard_api._url)[key]
    assert set(out["glyphs"]) == set(font.CHARACTERS)
    info, width, height, pixels = font._streams(raw, fid)
    atlas = Image.frombytes("RGBA", (width, height), pixels[:width*height], "bcn", (3,)).getchannel("A")
    with Image.open(BytesIO(b64decode(out["strip"].split(",")[1]))) as image:
        strip = image.getchannel("A")
    count, rows, codes = struct.unpack_from("<IQQ", info, 0x24)
    chars = struct.unpack_from(f"<{count}H", info, codes)
    for ch, (offset, w, h, *_) in out["glyphs"].items():
        u, v = struct.unpack_from("<ff", info, rows + 32*chars.index(ord(ch)))
        x, y = round(u*width), round(v*height)
        actual = strip.crop((offset, 0, offset+w, h))
        assert actual.tobytes() == atlas.crop((x, y, x+w, y+h)).tobytes()
    assert path.read_bytes() == raw
