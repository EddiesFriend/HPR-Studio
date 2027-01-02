"""Synthetic PC plate bundle tests. No disc assets or fonts are included."""
import hashlib
import struct
import zlib

from PIL import Image
import pytest

from hpr import catalog, plate, plate_api, vault
from hpr.edits import slot


def _sample(monkeypatch):
    ids = [*plate._PLATE, *range(1, 48)]
    names = b"".join(f'<Resource id="{k:08x}"/>'.encode() for k in ids)
    monkeypatch.setattr(plate, "_NAMES", hashlib.sha256(names).hexdigest())
    prefix = bytearray(48 + len(ids)*80)
    meta = len(prefix)
    pixels = bytearray()
    for i, rid in enumerate(ids):
        desc = bytearray(96)
        w, h = plate.SIZE if rid in plate._PLATE else (8, 8)
        code = plate._PLATE.get(rid, 71)
        desc[12], desc[44], desc[48], desc[61] = 7, code, 16 if code == 71 else 0, w.bit_length()
        struct.pack_into("<4H", desc, 52, w, h, 1, 1)
        n = plate._pad(plate._length(w, h, w.bit_length(), code), 128)
        packed, packet = zlib.compress(desc), zlib.compress(bytes(n))
        struct.pack_into("<20I", prefix, 48+i*80, rid, 0, 0, 0, 0x30000060, 0x40000000+n,
                         0, 0, len(packed), len(packet), 0, 0, len(prefix)-meta, len(pixels), 0, 0, 0, 1, 0, 0)
        prefix.extend(packed)
        prefix.extend(bytes(-len(prefix) % 16))
        pixels.extend(packet)
        pixels.extend(bytes(-len(pixels) % 128))
    prefix.extend(bytes(-len(prefix) % 128))
    gpu, xml = len(prefix), len(prefix)+len(pixels)
    struct.pack_into("<4s11I", prefix, 0, b"bnd2", 3, 1, xml, len(ids), 48, meta, gpu, xml, xml, 9, 0)
    return bytes(prefix+pixels+names)


def test_allowlist_and_distinct_assignments():
    assert {v: k for k, v in plate.PATHS.items()} == vault.PLATE_KEYS
    assert len(plate.PATHS) == 17
    for k, name in plate.PATHS.items():
        assert vault.RESOURCE.fullmatch(name)
        assert catalog.identity(name) == ("plate", k[1:], "file", k)
        assert slot(k, "file") == k+".file"
    for wrong in ("VEHICLES/VEH_1111341_GR.BIN", "VEHICLES/VEH_1111342_MS.BIN", "VEHICLETEX.BIN",
                  "VEHICLES/VEH_1111341_MS.BIN/../a", "VEHICLES/VEHICLETEX.BIN.part"):
        assert not vault.RESOURCE.fullmatch(wrong)


def test_pairwise_replace_and_single_restore_are_lossless(monkeypatch):
    data = _sample(monkeypatch)
    orig = plate.PlateBundle(data)
    first = orig.replace({"racer": Image.new("RGB", plate.SIZE, "#00FF00")})
    a = plate.PlateBundle(first)
    assert plate.validate(a, data, components={"racer"})["mips"] == 10
    assert a.image().getpixel((50, 50)) == (0, 255, 0, 255)
    assert a.fingerprint("cop") == orig.fingerprint("cop")
    for rid in set(a._streams) - set(plate.PAIRS["racer"]):
        assert a._stream(rid) == orig._stream(rid)
    second = a.replace({"cop": Image.new("RGBA", plate.SIZE, "navy")})
    b = plate.PlateBundle(second)
    assert b.fingerprint("racer") == a.fingerprint("racer")
    with pytest.raises(ValueError):
        plate.validate(b, orig, components={"racer"})
    c = plate.PlateBundle(b.restore(orig, ["racer"]))
    assert c.fingerprint("cop") == b.fingerprint("cop")
    assert c.fingerprint("racer") == orig.fingerprint("racer")
    assert c.restore(orig, ["cop"]) == data
    assert plate.preview(b).size == (512, 512)


def test_reject_non_plate_change_even_if_structure_parses(monkeypatch):
    data = _sample(monkeypatch)
    orig = plate.PlateBundle(data)
    # Another valid compression of an unrelated texture. Comparing raw pixels
    # alone would allow this unrelated change through.
    packet = orig._stream(1)
    changed = zlib.compress(zlib.decompress(packet), level=1)
    assert len(changed) == len(packet)
    _, start, end = orig._streams[1]
    edited = data[:start]+changed+data[end:]
    assert edited != data
    assert plate.inspect(edited)["width"] == 512
    with pytest.raises(ValueError):
        plate.validate(edited, orig)
    with pytest.raises(ValueError):
        plate.validate(data, rel=plate.PATHS["p2"])
    for pos in [0, 12, 16, 24, 32, 48, 48+20, 48+36, 48+52, start, -2]:
        broken = bytearray(data)
        broken[pos] ^= 0x01
        with pytest.raises(ValueError):
            plate.inspect(bytes(broken))
    for invalid in [Image.new("RGBA", plate.SIZE), Image.new("RGB", (1, 1))]:
        with pytest.raises(ValueError):
            orig.replace({"cop": invalid})
    with pytest.raises(ValueError):
        orig.replace({"eu": Image.new("RGB", plate.SIZE)})


def test_portable_recipe_validation():
    base = dict(template="jp-fuji", number="13-20", header="富士山", kana="か", series="300", ink="#24aaff")
    valid = dict(version=1, targets={"cop": base, "eu": base}, wide=["p6", "p10"])
    plate.check_design(valid)
    plate.check_design(dict(version=1, targets={"racer": {"template": "cn-blue", "number": "沪B·Y0231"}}))
    for change in [dict(source="../folder"), dict(template="external"), dict(number="H"*15),
                   dict(ink="red"), dict(header="/test.png"), dict(series="abc"), dict(flipX="off"),
                   dict(angle=float("nan")), dict(zoom=501), dict(size=True), dict(payload="unknown")]:
        with pytest.raises(ValueError):
            plate.check_design({**valid, "targets": {"eu": {**base, **change}}})
    for change in [dict(version=True), dict(wide=[]), dict(wide=["p1"]), dict(targets={"racer": base}),
                   dict(wide=["p6", "p6"]), dict(wide=["p6", "p20"]), dict(targets={"unknown":base})]:
        with pytest.raises(ValueError):
            plate.check_design({**valid, **change})


def test_repeat_reference_only_works_within_one_wide_batch():
    def item(k, val):
        return {"key": k, "params": {"images": {"eu": val}}}
    url = "data:image/png;base64,AA=="
    second = item("p3", "same")
    assert plate_api.expand([item("p2", url), second])[1] == item("p3", url)
    assert second == item("p3", "same")
    with pytest.raises(vault.Conflict):
        plate_api.expand([second])
    with pytest.raises(vault.Conflict):
        plate_api.expand([item("p1", url), second])

    other = "data:image/png;base64,AQ=="
    batch = [item("p2", url), item("p5", other), item("p9", "same:p5"), item("p10", "same")]
    assert plate_api.expand(batch)[2:] == [item("p9", other), item("p10", url)]
    for value in ("same:p9", "same:p1", "same:../p5"):
        with pytest.raises(vault.Conflict):
            plate_api.expand([item("p5", url), item("p9", value)])


def test_regional_mount_and_prior_packs():
    from hpr import sharing_codec as codec
    for ident in ("cn-night", "cn-blue", "us-ca", "jp-fuji", "studio-solid"):
        recipe = dict(template=ident, number="京A·F0236")
        designs = dict(plate=dict(version=1, targets={"cop": recipe}))
        raw, manifest = codec.create("test", "", "", designs, {})
        assert manifest["minimum"] == "1.3.2"
        assert codec.decode(raw)[0]["designs"] == designs
    for ident in ("cn-yellow-double", "cn-yellow", "cn-green", "us-ca", "jp-shinagawa"):
        recipe = dict(template=ident, number="TEST", mount="custom", mountZoom=94, mountX=-22, mountY=4,
                      backing="#243547", face="regional")
        if ident.startswith("jp-"):
            recipe["jpType"] = "kei-business"
        designs = dict(plate=dict(version=1, targets={"eu": recipe}, wide=["p6"]))
        raw, manifest = codec.create("test", "", "", designs, {})
        assert manifest["minimum"] == "1.3.3"
        assert codec.decode(raw)[0]["designs"] == designs
        with pytest.raises(ValueError):
            codec.validate({**manifest, "minimum": "1.3.2"})
        for invalid in ({"mount": "url"}, {"template": "cn-night"}, {"template": "studio-solid"},
                        {"mountX": 101}, {"mountZoom": False}, {"jpType": "xml"}, {"backing": "#000"}):
            with pytest.raises(ValueError):
                plate.check_design(dict(version=1, targets={"eu": {**recipe, **invalid}}))
