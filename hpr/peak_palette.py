"""Append-only visual entries for the PC palette. No public key may change.

The payload is generated from a locally verified stock config. Strip a previous
extension and require both the exact stock fingerprint AND reproduction of the
entire input with the claimed colours, including padding and import records.
"""
from hashlib import sha256
from pathlib import Path
import re
import struct
import zlib

from .dashboard_bundle import _HEADER, _ENTRY, _MASK, _inflate, _check, Bundle
from .dashboard_style import _CHANNELS, _LAYOUT, _GEAR_COLORS, _check_record

PATH = "UI/UICONFIG.BNDL"
KEY = "aPeak"
STOCK = "b6fb5ab9e0e9ef9661fd518666fc63cc7124b49f6ed3d33d91b1c7558d6c03e5"
_ERROR = "界面色表不是已验证的版本，已保留现有文件。请改用内置极速提示色。"
_ORIGINAL = 61
_IMPORT = 0x1950
_META = 13088
_LIMIT = 15
_RECORD = (249074, 0x01000000, 249069, 0x01010000)


def _parts(blob):
    _check(151000 <= len(blob) <= 160000, _ERROR)
    h = _HEADER.unpack_from(blob)
    _check(h[:3] == (b"bnd2", 3, 1) and h[4:7] == (163, 48, _META)
           and h[3] == h[7] == h[8] == h[9] < len(blob) and h[10:] == (47, 0), _ERROR)
    start, pos, payloads = _META, None, {}
    for at in range(48, _META, _ENTRY.size):
        r = _ENTRY.unpack_from(blob, at)
        _check(_META+r[12] == start and 0 < r[8] <= h[3]-start, _ERROR)
        payloads[at] = blob[start:start+r[8]]
        start += r[8]
        start += -start % 16
        if r[:4] == _RECORD:
            _check(pos is None and 7472 <= r[4] & _MASK <= 12000, _ERROR)
            pos = at
            raw = _inflate(payloads[at], r[4] & _MASK)
            offset = r[16]
    _check(pos is not None and start+(-start % 128) == h[3], _ERROR)
    return (blob[:_META], payloads, pos, blob[h[3]:]), raw, offset


def _pack(parts, raw, offset, n):
    header, payloads, pos, xml = parts
    out = bytearray(header)
    struct.pack_into("<I",out,pos+16,len(raw)|0x40000000)
    struct.pack_into("<I",out,pos+64,offset)
    struct.pack_into("<I",out,pos+72,_ORIGINAL+1+n)
    for at, block in payloads.items():
        if at == pos:
            block = zlib.compress(raw, 9)
        struct.pack_into("<I",out,at+32,len(block))
        struct.pack_into("<I",out,at+48,len(out)-_META)
        out.extend(block)
        out.extend(bytes(-len(out)%16))
    out.extend(bytes(-len(out)%128))
    for at in (12,28,32,36):
        struct.pack_into("<I",out,at,len(out))
    return bytes(out)+xml


def build(stock, colours):
    colours = tuple(colours)
    _check(sha256(stock).hexdigest() == STOCK and len(colours) <= _LIMIT
           and len(set(colours)) == len(colours), _ERROR)
    if not colours:
        return stock
    parts, orig, offset = _parts(stock)
    _check(offset == _IMPORT and struct.unpack_from("<QII",orig,48) == (64,61,8), _ERROR)
    raw = bytearray(orig[:_IMPORT])
    imports = bytearray(orig[_IMPORT:])
    # One free pointer before the first object. For larger sets relocate only
    # the pointer table, leaving all original objects at their exact offsets.
    n, table = len(colours), 64
    if n > 1:
        table = len(raw)
        raw += orig[64:64+61*8] + bytes(8*n)
        raw += bytes(-len(raw)%16)
    struct.pack_into("<QI",raw,48,table,61+n)
    prototype, = struct.unpack_from("<Q",orig,64+49*8)
    for index, value in enumerate(colours,61):
        _check(re.fullmatch(r"#[0-9A-F]{6}",value) and value not in _GEAR_COLORS, _ERROR)
        name = ("HP"+value[1:]).encode("ascii")
        _check(name not in orig, _ERROR)
        p = len(raw)
        struct.pack_into("<Q",raw,table+8*index,p)
        raw += orig[prototype:prototype+48]
        struct.pack_into("<Q",raw,p+16,p+48)
        raw += struct.pack("<II",28,9) + b"".join(_CHANNELS[c] for c in bytes.fromhex(value[1:]))
        raw += struct.pack("<fI",1,index)+name+b"\0"
        raw += bytes(-len(raw)%16)
        imports += struct.pack("<4I",*_RECORD[2:],p|0x80000000,0)
    return _pack(parts, raw+imports, len(raw), n)


def parse(source):
    if isinstance(source, bytes):
        blob = source
    else:
        path = Path(source)
        _check(path.stat().st_size <= 160000, _ERROR)
        blob = path.read_bytes()
    if sha256(blob).hexdigest() == STOCK:
        return blob, ()
    try:
        parts, raw, offset = _parts(blob)
        table, count, stride = struct.unpack_from("<QII",raw,48)
        _check(61 < count <= 61+_LIMIT and stride == 8 and table in (64,_IMPORT)
               and offset+16*(count+1) == len(raw), _ERROR)
        clean = bytearray(raw[:_IMPORT])
        struct.pack_into("<QI", clean, 48, 64, 61)
        clean[0x228:0x230] = bytes(8)
        stock = _pack(parts, clean+raw[offset:offset+16*62], _IMPORT, 0)
        _check(sha256(stock).hexdigest() == STOCK, _ERROR)
        colours = []
        for index in range(61,count):
            p, = struct.unpack_from("<Q",raw,table+index*8)
            _check(_IMPORT <= p < offset and p%16 == 0, _ERROR)
            colours.append("#"+raw[p+78:p+84].decode("ascii"))
        _check(build(stock,colours) == blob, _ERROR)
        return stock, tuple(colours)
    except (ValueError, struct.error, zlib.error, OverflowError) as exc:
        raise ValueError(_ERROR) from exc


def references(source):
    """Collect only paired mph/km/h fields in known, checked animation tracks."""
    b = Bundle(source)
    found = set()
    for rid in {_LAYOUT|792144, _LAYOUT|792539} & b._records.keys():
        raw = b._record_bytes(rid)
        if b"TO,HP" not in raw:
            continue
        value = _check_record(rid,raw)["speed","overspeed"]
        _check(value != "stock" and value not in _GEAR_COLORS, _ERROR)
        found.add(value)
    return found


def compile_plan(game, proposed, base):
    """Resolve every actual reader after overlaying only this transaction.

    Untouched readers are hash pins, not writes or new demand backups. An
    unrecognized config blocks custom colours but never an unrelated dial edit.
    """
    from .catalog import mapped_path
    from .snapshot import digest
    from .vault import DASHBOARD_PATHS
    changed = set(proposed).intersection(DASHBOARD_PATHS)
    if not changed:
        return None
    def live(rel):
        path = mapped_path(game, rel)
        _check(path.stat().st_size < 32<<20, _ERROR)
        return path
    before = {rel:references(live(rel)) for rel in changed}
    after = {rel:references(proposed[rel]) for rel in changed}
    if before == after and not any(before.values()):
        return None
    # Unchanged files may be referenced by another scheme or edited externally.
    pins = {}
    def read_pin(rel, fn):
        path = live(rel)
        value = digest(path)
        result = fn(path)
        _check(digest(path) == value, "仪表盘资源已变化，请重新检查")
        pins[rel] = value
        return result
    needed = set().union(*after.values())
    for rel in DASHBOARD_PATHS:
        if rel not in changed:
            needed.update(read_pin(rel, references))
    stock, existing = read_pin(PATH, parse)
    protected = ()
    if PATH in base.files:
        _, protected = parse(base.verified_file(PATH))
    else:
        protected = existing
    # Do not silently clean pre-existing entries from a user's installation.
    required = list(protected) + sorted(needed.difference(protected))
    if not required and not existing:
        return None
    candidate = build(stock, required)
    return candidate, pins, required


def check_commit(vault, changes, hot):
    from .vault import DASHBOARD_PATHS
    proposed = {c.rel:c.source for c in changes}
    if PATH not in proposed and not proposed.keys() & set(DASHBOARD_PATHS):
        return {}
    result = compile_plan(vault.game, proposed, vault.base)
    if result is None:
        _check(PATH not in proposed, _ERROR)
        return {}
    expected, pins, _ = result
    _check(not hot, "自定义极速色请退出游戏后应用")
    if PATH in proposed:
        _check(proposed[PATH].stat().st_size == len(expected) and proposed[PATH].read_bytes() == expected,
               "仪表盘与独立颜色有变化，请重新核对")
        pins.pop(PATH)
    else:
        _check(sha256(expected).hexdigest() == pins[PATH], "缺少必要的极速提示颜色定义")
    return pins
