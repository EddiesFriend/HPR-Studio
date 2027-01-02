"""Local IDs for menu-shared HUD sprites, limited to two measured PC GROUPS assets."""
from __future__ import annotations

from hashlib import sha256
import struct
from weakref import WeakKeyDictionary
import zlib

from .dashboard_bundle import Bundle, _check

# Original IDs are also loaded by FEEDBACKGROUPS before driving. These two
# unused slots preserve table order. No external references or global assets
# are rewritten. Source indices and the XML record are fixed width.
IDS = {0x4D4545AA: 0x4D4545D1, 0x81EF4534: 0x81EF45D2}
_REVERSE = {v: k for k, v in IDS.items()}
# SHA-256 over the complete ordered (object ID, normalized descriptor) pairs
# for each local raster reference set. This includes every import and offset.
_REFERENCES = {
    0x4D4545AA: {
        "6681962911ab2354bcf859ac10c622ce83941710f78ed9fd161c03f676e1bb26",
        "3067b707cabf218e9136699ba1455efe9431db33501468c61593c9864d526434",
        "d03bc6ebaea94ec5904f78493b45ed0b7d0b5c0031e4bb6aae05b065162f982d",
        "7a7eadb0c2a1ecf068195beb182f93f2ae92adbeb46e266d9ec5c2bb04ed1bf6",
        "5f39fe084269ed96baef3103570cd2e49dd1eb469b019385d379fc055dd097bc",
        "af0b6b1991bb550b6a4df8c085684ff658ec3d5185b5cc10faadcd7d2bddf391",
        "f0aa72cf0edb745d715d116c252c4eaed4b75738e3d329a82659c7d009d67929",
        "6f34515cbbc5343d00c28dc7354fceccb25cd105587e01f1f9cf7d8abd2a189c",
        "5e01e8fbd6956a6cea5fdc1564de0e65566134c5009a0ed21196f4a7eace44d3",
        "f68b64080790a85406a16ed0fabbeb79802fffce3e5d984a247be56c681d29c7",
    },
    0x81EF4534: {
        "44f328c8c80dce28ae998359c01f58f954871aa9ba8fb35e386fb41dc5a27007",
        "ee19d6c066a47697480d89422bed309f78f5736deb7a6aa0b6fa2d5b70b85b8f",
    },
}
_UNKNOWN = "信息底板的本地引用与已知版本不符"
# A Bundle owns immutable bytes. Drop normalized data as soon as the caller
# releases that exact instance, even if a later file has the same name.
_PLAIN: WeakKeyDictionary[Bundle, Bundle] = WeakKeyDictionary()
_IMPORTS: WeakKeyDictionary[Bundle, dict] = WeakKeyDictionary()


def active(b: Bundle) -> set[int]:
    return {_REVERSE[rid] for rid in _REVERSE.keys() & b.rasters.keys()}


def _imports(b: Bundle) -> dict[int, dict[int, int]]:
    """Only index complete, reversible local reference sets.

    Inspect all import slots. An additional consumer, an occupied alias or
    a third-party object edit disables that panel without touching the other.
    """
    cached = _IMPORTS.get(b)
    if cached is not None:
        return cached
    targets = IDS | _REVERSE
    refs = {r: {} for r in targets.keys() & b.rasters.keys() if targets[r] not in b._records}
    hashes = {r: sha256() for r in refs}
    for rid, record in b._records.items():
        offset, kind, count = struct.unpack_from("<3I", b._data, record.entry + 64)
        # Wave entries use the high byte as an asset flag, not a count.
        if not count or (kind, offset, count) == (129, 0, 0x01000000):
            continue
        raw = b._record_bytes(rid)
        end = offset + count * 16
        if end > len(raw):
            return {}
        for i, (old, at, flags) in enumerate(struct.iter_unpack("<QII", raw[offset:end])):
            if old not in targets:
                continue
            refs.pop(targets[old], None)
            if old not in refs:
                continue
            if ((rid >> 32, kind, count, i, at, flags) != (0x01000000, 19, 3, 1, 0x80000030, 0)
                    or zlib.compress(raw, 9) != b._record(rid)):
                del refs[old]
                continue
            data = bytearray(raw)
            struct.pack_into("<Q", data, offset + 16, _REVERSE.get(old, old))
            hashes[old].update(struct.pack("<Q", rid))
            hashes[old].update(data)
            refs[old][rid] = offset + 16
    result = {old: entries for old, entries in refs.items()
              if hashes[old].hexdigest() in _REFERENCES[_REVERSE.get(old, old)]}
    _IMPORTS[b] = result
    return result


def unavailable(b: Bundle) -> set[int]:
    return IDS.keys() - _imports(b).keys()


def _rewrite(b: Bundle, mapping: dict[int, int]) -> Bundle:
    if not mapping:
        return b
    imports = _imports(b)
    _check(mapping.keys() <= imports.keys(), _UNKNOWN)
    descriptors = {}
    for old, new in mapping.items():
        for rid, position in imports[old].items():
            data = bytearray(b._record_bytes(rid))
            struct.pack_into("<Q", data, position, new)
            descriptors[rid] = zlib.compress(data, 9)
    out = bytearray(b._repack_records(descriptors))
    xml, = struct.unpack_from("<I", out, 12)
    pattern = b'<Resource id="%08x" type="RwRaster"'
    for old, new in mapping.items():
        struct.pack_into("<Q", out, b._records[old].entry, new)
        _check(out[xml:].count(pattern % old) == 1, _UNKNOWN)
        out[xml:] = out[xml:].replace(pattern % old, pattern % new)
    return Bundle(bytes(out))


def canonical(b: Bundle) -> Bundle:
    selected = active(b)
    if not selected:
        return b
    result = _PLAIN.get(b)
    if result is None:
        result = _rewrite(b, {IDS[original]: original for original in selected})
        _PLAIN[b] = result
    return result


def localize(b: Bundle, selected: set[int]) -> Bundle:
    _check(selected <= IDS.keys(), _UNKNOWN)
    return _rewrite(b, {r: IDS[r] for r in selected})


def shape(b: Bundle) -> str:
    return canonical(b)._structure_id()
