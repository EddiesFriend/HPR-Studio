"""Read-only event mapping from the selected PC installation.

The runtime and the research export intentionally use the same reader. No
profile, executable, developer tools, or texture payload is required. The
comparison anchor is the first takeover index, not a claim of stock content.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from math import ceil, isfinite
import os
from pathlib import Path
import re
import stat
from statistics import fmean
from struct import error as StructError, unpack_from
from typing import Iterator
from xml.etree.ElementTree import ParseError, fromstring
from zlib import decompressobj, error as ZlibError


def _physical(path: Path) -> bool:
    try:
        return path.resolve(strict=True) == path
    except RuntimeError as error:  # pathlib before 3.13 on a symlink loop
        raise ValueError("游戏目录或文件存在循环链接") from error


def _file(root: Path, name: str, *, directory=False) -> Path:
    """Use fixed or numeric relative names only and refuse redirected inputs."""
    relative = Path(name)
    require(not relative.anchor and '..' not in relative.parts, "资源路径无效")
    path = root / relative
    info = path.lstat()
    regular = stat.S_ISDIR(info.st_mode) if directory else (
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    require(regular and not getattr(info, "st_file_attributes", 0) & 1024
            and _physical(path), f"不支持重定向或链接的资源 {name}")
    return path


def _root(game: Path) -> Path:
    root = Path(game).absolute()
    require(_physical(root) and root.is_dir(), "请选择实际游戏安装目录")
    return root


def _metadata(game: Path, name: str) -> bytes:
    path = _file(game, name)
    with path.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        require(0 < size <= 32 * 1024**2, f"元数据大小异常 {name}")
        data = stream.read(size + 1)
        require(len(data) == size, f"读取期间文件大小有变化 {name}")
        return data


def _xml(data: bytes):
    text = data.decode("utf-8-sig")
    require("<!" not in text, "Unexpected XML declaration")
    return fromstring(text)


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def span(data: bytes, offset: int, length: int) -> bytes:
    require(0 <= offset <= offset + length <= len(data),
            f"Out-of-bounds read at {offset:#x} + {length:#x} in {len(data):#x} bytes")
    return data[offset:offset + length]


def u32(data: bytes, offset: int = 0) -> int:
    require(0 <= offset <= len(data) - 4, f"Invalid 32-bit field at {offset:#x}")
    return unpack_from("<I", data, offset)[0]


def array(data: bytes, offset: int, stride: int) -> list[int]:
    """Offsets of the entries in one count + stride PC array."""
    base, count, actual = unpack_from("<QII", data, offset)
    require(0 < stride == actual and count <= 65536 and base + count * actual <= len(data),
            f"Invalid array at {offset:#x}: {base:#x}, {count} × {actual}")
    return [base + i * stride for i in range(count)]


def pointers(data: bytes, offset: int) -> list[int]:
    result = [unpack_from("<Q", data, p)[0] for p in array(data, offset, 8)]
    require(all(p + 0x30 <= len(data) for p in result), "Invalid instance offset")
    return result


@dataclass(frozen=True)
class Resource:
    id: int
    namespace: int
    kind: int
    data: bytes
    link_offset: int
    link_count: int

    @property
    def links(self) -> dict[int, int]:
        """Map a reference's position within this record to its target GameChanger ID."""
        result = {}
        for i in range(self.link_count):
            target, _, position, _ = unpack_from("<4I", self.data, self.link_offset + i * 16)
            position &= 0x7FFFFFFF
            require(position < self.link_offset and position not in result,
                    f"Duplicate or invalid link in {self.id} at {position:#x}")
            result[position] = target
        return result


def records(data: bytes) -> Iterator[Resource]:
    """Decode stream 0 of each resource. Surface pixels and other streams are unused."""
    require(len(data) >= 0x30, "Truncated bnd2 header")
    sig, v, platform, _, count, table, start, limit, _, _, flags = unpack_from("<4s10I", data)
    require((sig, v, platform) == (b"bnd2", 3, 1), "Expected PC bnd2 v3")
    require(0x2C <= table <= table + count * 0x50 <= start <= limit <= len(data),
            "Incorrect directory or stream bounds")
    expanded = 0
    require(count <= 10000, "Unexpected metadata record count")
    for i in range(count):
        h = unpack_from("<20I", data, table + 0x50 * i)
        length, disk_size = h[4] & 0x0FFFFFFF, h[8] & 0x0FFFFFFF
        offset = start + h[12]
        expanded += length
        require(expanded <= 128 * 1024**2, "Metadata expansion limit exceeded")
        require(offset + disk_size <= limit and length <= 16 * 1024**2,
                f"Invalid stream 0 lengths in metadata entry {i}")
        body = span(data, offset, disk_size)
        if flags & 1:
            decoder = decompressobj()
            body = decoder.decompress(body, length + 1)
            require(decoder.eof and not decoder.unconsumed_tail and not decoder.unused_data,
                    f"Invalid zlib record {i}")
        require(len(body) == length, f"Record {i} length mismatch")
        count_links = h[18] & 0xFFFF
        require(not count_links or h[16] + 16 * count_links <= length,
                f"Broken references in metadata entry {i}")
        yield Resource(h[0], h[1], h[17], body, h[16], count_links)


class Reader:
    def __init__(self, root: Path):
        self.root = Path(root).absolute()
        self.checking = ""
        self.sources: dict[str, str] = {}
        self.rasters: dict[str, str] | None = None

    def read(self, name: str) -> list[Resource]:
        self.checking = name
        data = _metadata(self.root, name)
        self.sources[name] = sha256(data).hexdigest()
        rows = list(records(data))
        self.checking = ""
        return rows

    def language(self, number: int) -> dict[int, str]:
        row, = self.read(f"UI/LANGUAGE/{number:04d}.BNDL")
        b = row.data
        id_, count, keys, strings = unpack_from("<IIQQ", b)
        require(row.kind == 0x201 and id_ == number and count <= 100_000 and
                24 <= keys <= keys + 4 * count <= strings <= strings + 16 * count <= len(b),
                f"Invalid language table {number}")
        text = {}
        total = 0
        for i in range(count):
            key = u32(b, keys + 4 * i)
            position, length = unpack_from("<QI", b, strings + i * 16)
            total += length
            require(length <= 65536 and total <= 16 * 1024**2, "Unexpected language data size")
            value = span(b, position, length * 2).decode("utf-16le").rstrip("\x00")
            require(key not in text, f"Duplicate language key {key}")
            text[key] = value.replace("\xa0", " ").strip()
        return text


class GeneSys:
    """Index typed instances by their definition resource, not by display names."""
    def __init__(self, rows: list[Resource]):
        self.defs: dict[str, Resource] = {}
        self.instances: dict[str, dict[int, Resource]] = {}
        types: dict[tuple[int, int], str] = {}
        for row in rows:
            if row.kind != 0x12:
                continue
            name = span(row.data, 21, 51).split(b"\x00")[0].decode("ascii")
            require(name not in self.defs, f"Duplicate definition {name}")
            self.defs[name] = row
            # Some off-scope gameplay rules share ID and type across different
            # namespaces. Only index unambiguous type pairs for this reader.
            pair = row.id, u32(row.data)
            types[pair] = name if pair not in types else ""
        self._types = types
        for row in rows:
            if row.kind != 0x13:
                continue
            definition = row.links[0], u32(row.data, 0x18)
            name = types.get(definition)
            if not name:
                # E.g. a dependency defined by a different bundle.
                continue
            if row.namespace == 0x1000000:
                instances = self.instances.setdefault(name, {})
                require(row.id not in instances, f"Duplicate {name} ID {row.id}")
                instances[row.id] = row

    def verify(self, name: str, fields: dict[int, int]) -> None:
        """Reject shifted fields before extracting IDs. Offsets include the instance header."""
        definition = self.defs[name]
        b = definition.data
        require(self._types[(definition.id, u32(b))] == name, f"Ambiguous definition {name}")
        offset, count = u32(b, 8), u32(b, 16)
        require(offset + 20 * count <= len(b), f"Invalid field definitions for {name}")
        found = {}
        for j in range(offset, offset + 20 * count, 20):
            field, _, _, rel, _ = unpack_from("<5I", b, j)
            require(rel + 0x30 not in found, f"Overlapping {name} definitions")
            found[rel + 0x30] = field
        for position, code in fields.items():
            require(found.get(position) == code, f"{name} schema changed at {position:#x}")

    def matches(self, row: Resource, p: int, name: str) -> bool:
        definition = self.defs[name]
        return (u32(row.data, p + 0x18) == u32(definition.data) and
                unpack_from("<Q", row.data, p + 0x10)[0] == p + 0x30)


def block(b: bytes, start: int, count: int, size: int) -> range:
    end = start + size * count
    require(count <= 65536 and 0 <= start <= end <= len(b), "Road or marker array exceeds resource")
    return range(start, end, size)


def read_markers(reader: Reader) -> dict[int, tuple[int, int]]:
    row, = (r for r in reader.read("TRIGGERS.BNDL") if r.kind == 0x202)
    b = row.data
    require(u32(b) == 8, "Unrecognized trigger version")
    # Both volumes (48 bytes) and starting positions (32 bytes) carry XYZ and an ID.
    result = {}
    for off, stride in ((8, 48), (0x28, 32)):
        for j in block(b, u32(b, off), u32(b, off + 8), stride):
            x, _, z, key = unpack_from("<3fI", b, j)
            # Identical IDs in different tables need disambiguation. They are not
            # referenced by the supported challenge records, so fail on use.
            if key in result:
                result[key] = None
            else:
                result[key] = round(x), round(z)
    return {k: pair for k, pair in result.items() if pair is not None}


def map_paths(reader: Reader, en: dict[int, str], *,
              road_names: dict[int, str] | None = None) -> tuple[dict[int, int], dict]:
    """Join two independent resources by road, segment, and control-point identity."""
    data, = (r for r in reader.read("GAMELOGIC/ROADDATA.BNDL") if r.kind == 0x203)
    roadmap, = (r for r in reader.read("UI/ROADMAP.BNDL") if r.kind == 0x208)
    b, m = data.data, roadmap.data
    require((u32(b), u32(m)) == (9, 7), "Unrecognized RoadData or RoadMapData version")
    start_b, end_b, count_b = unpack_from("<QQI", b, 8)
    require(count_b <= 4096 and start_b + count_b * 64 <= end_b <= len(b), "Invalid RoadData table")
    source_roads, points, road_name_ids = {}, {}, {}
    point_count = 0
    for j in block(b, start_b, count_b, 64):
        road_id, name_id = unpack_from("<II", b, j + 0x20)
        require(road_id not in road_name_ids, "Duplicate road ID")
        road_name_ids[road_id] = name_id
        start, count, kind = unpack_from("<QHH", b, j + 0x30)
        ordered = []
        for k in block(b, start, count, 40):
            segment_id = u32(b, k + 16)
            require(segment_id not in points, "Duplicate road segment")
            ordered.append(segment_id)
            samples = block(b, u32(b, k + 24), u32(b, k + 32), 32)
            point_count += len(samples)
            require(point_count <= 200_000, "Unexpected road point count")
            points[segment_id] = [span(b, n, 12) for n in samples]
        source_roads[road_id] = kind, ordered

    segment_ids, segment_points, adj = [], [], []
    ends = defaultdict(list)
    for i, j in enumerate(block(m, u32(m, 24), u32(m, 32), 48)):
        segment_id = u32(m, j + 16)
        offsets = block(m, u32(m, j + 24), u32(m, j + 32), 16)
        require([span(m, k, 12) for k in offsets] == points[segment_id],
                f"Road xyz values disagree for section {segment_id}")
        xyz = [unpack_from("<3f", m, k) for k in offsets]
        require(len(xyz) >= 2 and all(isfinite(v) for pt in xyz for v in pt),
                f"Invalid section points for {segment_id}")
        coords = [(x, z) for x, _, z in xyz]
        segment_ids.append(segment_id)
        segment_points.append(coords)
        a, c = unpack_from("<HH", m, j + 40)
        adj.append((a, c))
        ends[a].append((i, coords[0]))
        ends[c].append((i, coords[-1]))
    require(len(segment_ids) == len(set(segment_ids)) and set(segment_ids) == points.keys(),
            "RoadMapData and RoadData section tables disagree")

    hubs = {}
    for node, j in enumerate(block(m, u32(m, 40), u32(m, 48), 24)):
        indices = [u32(m, k) for k in block(m, u32(m, j + 8), u32(m, j + 16), 4)]
        require(indices and sorted(indices) == sorted(i for i, _ in ends[node]),
                f"RoadMapData junction {node} has inconsistent connections")
        # Roads leave small gaps at junctions. Use a shared centre for those
        # gaps only. This is a visual aid, not the game's driving route.
        hubs[node] = tuple(fmean(axis) for axis in zip(*(p for _, p in ends[node])))
    require(hubs.keys() == ends.keys(), "RoadMapData has unknown junctions")

    drawn = []
    drawn_ids = set()
    all_indices = set()
    for j in block(m, u32(m, 8), u32(m, 16), 48):
        road_id, name_id = unpack_from("<II", m, j + 16)
        indices = [u32(m, k) for k in block(m, u32(m, j + 24), u32(m, j + 32), 4)]
        require(road_id not in drawn_ids, "Duplicate RoadMapData road")
        drawn_ids.add(road_id)
        kind, ordered = source_roads[road_id]
        require(name_id == road_name_ids[road_id] and ordered == [segment_ids[i] for i in indices],
                f"Road identity or section order disagree for road {road_id}")
        commands = []
        for index in indices:
            a, c = adj[index]
            path = [hubs[a], *segment_points[index], hubs[c]]
            commands.append("M" + " ".join(f"{round(x)},{round(z)}" for x, z in path))
        all_indices.update(indices)
        name = en[name_id] if road_names is None else road_names[road_id]
        drawn.append({
            "id": road_id, "name": name,
            "kind": "main" if kind == 1 else ("shortcut" if "SHORTCUT" in name else "junction"),
            "d": "".join(commands),
        })
    require(len(drawn) == len(source_roads) and len(all_indices) == len(segment_ids),
            "Incomplete RoadMapData coverage")
    xs, zs = zip(*(p for road in segment_points for p in road))
    # Square view with room for highlighted markers and rounded line caps.
    side = ceil(max(max(xs) - min(xs), max(zs) - min(zs)) * 1.09 / 100) * 100
    left, top = (round((max(ax) + min(ax) - side) / 2) for ax in (xs, zs))
    return road_name_ids, {
        "viewBox": [left, top, side, side], "roads": drawn,
        "counts": {"roads": len(drawn), "sections": len(segment_ids),
                   "junctions": len(hubs), "points": len(xs)},
    }


# This local release has English and Traditional Chinese, but no Simplified Chinese file.
# Only the user-facing labels below are Studio terminology. Retain the game's own values.
MODE_ZH = {
    "RACE": "竞速", "HOT PURSUIT": "热力追踪", "INTERCEPTOR": "拦截",
    "RAPID RESPONSE": "快速反应", "TIME TRIAL": "计时赛", "PREVIEW": "试驾",
    "FREEDRIVE": "自由驾驶", "DUEL": "对决", "GAUNTLET": "挑战",
    "MOST WANTED": "最高通缉", "ARMS RACE": "武装竞速",
}
WEATHER_ZH = {
    "Cloud": "多云", "Lightning": "雷电", "SunSet": "日落", "Wet": "湿地",
    "Moon": "月夜", "Rain": "雨", "Snow": "雪", "Sun": "晴",
}


def verify_schema(ci: GeneSys, game: GeneSys) -> None:
    # Field identifiers come from GeneSysDefinition entries. Checking these is
    # preferable to counting files or silently interpreting another game build.
    ci.verify("ChallengeInstance", {
        0x30: 0x58BEB7AF, 0xBC: 0x6475C080, 0xC4: 0xE42B9AC3, 0xC8: 0xC82FB141,
        0x108: 0x67DEA92A, 0x128: 0x4E616D65, 0x15C: 0xB4E09E08, 0x168: 0x3F3C2FFC,
        0x194: 0x1A53B730, 0x1B0: 0xDA6AC384, 0x1BC: 0x0194DACF,
    })
    ci.verify("ChallengeDefinition", {0x40: 0x32D8B2B1, 0x50: 0x9E316529})
    ci.verify("Location", {0x30: 0xC7FC9558, 0x54: 0x0AFF900C, 0x58: 0x526F6164})
    game.verify("EventLocation", {
        0x30: 0x21FB2D82, 0x60: 0xA6D26C56, 0x64: 0x4E616D65, 0x6C: 0xA156CAA3,
        0x78: 0xF6789B72, 0x79: 0x9E316529,
    })
    game.verify("EventList", {0x30: 0xA1D523C0})
    game.verify("TierDefinition", {0x30: 0x21FB2D82, 0x50: 0x4E616D65, 0x54: 0x06A5A541})
    game.verify("GameModeDefinition", {0x36C: 0x4E616D65, 0x370: 0x4F90496D})


def loadings(root: Path) -> dict[int, str]:
    """Read the small raster directory and XML identity, never the image pixels."""
    root = _root(root)
    folder = _file(root, "UI/LOADING", directory=True)
    result = {}
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() != ".bndl" or not path.stem.isdecimal():
            continue
        require(bool(re.fullmatch("[1-9][0-9]{0,9}", path.stem)), "加载图编号格式无效")
        path = _file(root, f"UI/LOADING/{path.name}")
        with path.open("rb") as f:
            size = os.fstat(f.fileno()).st_size
            sig, ver, platform, tail, count, table, head, body = unpack_from("<4s7I", f.read(32))
            require((sig, ver, platform, count) == (b"bnd2", 3, 1, 1)
                    and 48 <= table <= table + 0x50 <= head < body < tail < size <= 64 << 20,
                    f"Unexpected loading package {path.name}")
            f.seek(table)
            header = f.read(0x50)
            rid = unpack_from("<Q", header)[0]
            require(rid and u32(header, 0x44) == 1, f"Not a raster: {path.name}")
            f.seek(tail)
            trailer = f.read(4097)
            require(len(trailer) == size - tail <= 4096, f"Unexpected name table: {path.name}")
            xml = _xml(trailer.rstrip(b"\0"))
            resource = xml.find("Resource")
            require(xml.tag == "ResourceStringTable" and len(xml) == 1 and resource is not None
                    and resource.get("name") == path.stem and int(resource.get("id", "0"), 16) == rid
                    and resource.get("type") == "RwRaster",
                    f"Loading name/ID mismatch: {path.name}")
            require(int(path.stem) not in result, f"Duplicate loading stem {path.stem}")
            result[int(path.stem)] = f"{rid:016x}"
    require(result and len(result) == len(set(result.values())), "加载图编号为空或资源标识重复")
    return dict(sorted(result.items()))


def challenge_names(reader: Reader) -> dict[int, str]:
    result = {}
    for r in reader.read("GAMELOGIC/CHALLENGEDEFINITIONS.BNDL"):
        if r.kind == 0x70:
            xml = _xml(span(r.data, 4, u32(r.data)).rstrip(b"\x00"))
            if xml.tag == "ChallengeDefinition":
                require(r.id not in result, f"Duplicate challenge definition {r.id}")
                result[r.id] = xml.attrib["Name"]
    return result


def weather_icons(reader: Reader, layouts: set[int]) -> dict[int, str]:
    """Resolve both icon slots from the names embedded in the two career HUD layouts."""
    require(0 < len(layouts) <= 16, "Unexpected number of career layouts")
    labels = {}
    for layout in sorted(layouts):
        rows = reader.read(f"UI/LAYOUTS/{layout}.BNDL")
        row, = (r for r in rows if r.id == layout and r.kind == 0x13)
        slots = defaultdict(list)
        for m in re.finditer(rb'Weather ([A-Za-z]+)( 2)?\x00', row.data):
            label = m[1].decode("ascii")
            if label in WEATHER_ZH:
                key = u32(row.data, m.start() - 0x240)
                slots[key].append(label)
        require(all(len(values) == 2 and values[0] == values[1] for values in slots.values()),
                f"Weather icon slots disagree in {layout}")
        this = {key: values[0] for key, values in slots.items()}
        require(this and (not labels or this == labels), "Career layout weather labels disagree")
        labels = this
    return labels


def event_ids(row: Resource) -> list[int]:
    entries = array(row.data, 0x30, 4)
    require(len(entries) <= 4096, "Unexpected event list size")
    return [u32(row.data, j) for j in entries]


def tier_data(game: GeneSys) -> dict[int, tuple[int, int, int, int]]:
    result = {}
    for t in game.instances["TierDefinition"].values():
        event_list = t.links[0x30]
        for i in event_ids(game.instances["EventList"][event_list]):
            require(i not in result, f"Duplicate career tier for event {i}")
            result[i] = t.data[0x54], t.id, u32(t.data, 0x50), event_list
    return result


def _valid_location(ci: GeneSys, row: Resource, links: dict[int, int], offset: int) -> bool:
    """A route can carry an exact copy of another challenge's Location.

    Some replacement careers retain the original inline data pointer in that
    copy. Do not dereference an arbitrary pointer or accept a partial match.
    Both offsets must name typed Location records in this same bundle, the
    original must be self-contained and all header and payload bytes must agree.
    """
    definition = ci.defs["Location"]
    if links.get(offset) != definition.id:
        return False
    if ci.matches(row, offset, "Location"):
        return True
    source = unpack_from("<Q", row.data, offset + 0x10)[0] - 0x30
    # Eleven 4-byte fields after the 0x30 header plus alignment.
    return (u32(definition.data, 16) == 11 and links.get(source) == definition.id
            and max(offset, source) + 0x60 <= row.link_offset
            and ci.matches(row, source, "Location")
            and span(row.data, source, 0x60) == span(row.data, offset, 0x60))


def locations(game: GeneSys, en: dict[int, str]) -> list[dict]:
    result = []
    for row in game.instances["InstanceList"].values():
        b, links = row.data, row.links
        for p in pointers(b, 0x30):
            if links.get(p) != game.defs["EventLocation"].id:
                continue
            require(game.matches(row, p, "EventLocation"), "Malformed location record")
            require(len(result) < 256 and b[p + 0x78] in (0, 1) and b[p + 0x79] in (0, 1),
                    "Unexpected location flags or count")
            list_id = links[p + 0x30]
            x, _, z = unpack_from("<3f", b, p + 0x6C)
            result.append({
                "location_id": str(u32(b, p + 0x1C)), "location_list_id": str(row.id),
                "event_list_id": str(list_id), "region": en[u32(b, p + 0x64)],
                "map_x": x, "map_z": z, "cop": b[p + 0x78], "online": b[p + 0x79],
                "freedrive_id": u32(b, p + 0x60),
                "event_ids": event_ids(game.instances["EventList"][list_id]),
            })
    return result


def _extract(reader: Reader) -> dict:
    root = _root(reader.root)
    ci = GeneSys(reader.read("GAMELOGIC/CHALLENGEINSTANCES.BNDL"))
    game = GeneSys(reader.read("GAMELOGIC/GAMEPLAY.BNDL"))
    verify_schema(ci, game)
    en, zh = reader.language(1), reader.language(12)
    definitions = challenge_names(reader)
    roads, atlas = map_paths(reader, en)
    markers = read_markers(reader)
    reader.checking = "UI/LOADING"
    images = loadings(root)
    reader.rasters = {str(k): v for k, v in images.items()}
    reader.checking = ""
    tiers = tier_data(game)
    locations_all = locations(game, en)
    require(len({loc["location_id"] for loc in locations_all}) == len(locations_all)
            and sum(len(loc["event_ids"]) for loc in locations_all) <= 8192,
            "Duplicate locations or unexpected number of challenges")
    row, = ci.instances["InstanceList"].values()
    b, refs = row.data, row.links
    offset: dict[int, int] = {}
    for p in pointers(b, 0x30):
        require(ci.matches(row, p, "ChallengeInstance") and
                refs.get(p) == ci.defs["ChallengeInstance"].id, f"Unexpected child at {p:#x}")
        cid = u32(b, p + 0x1C)
        require(cid not in offset, f"Duplicate challenge instance {cid}")
        offset[cid] = p
    require(0 < len(offset) <= 8192, "Unexpected number of challenges")
    layouts = {u32(b, offset[i] + field) for i in tiers for field in (0x15C, 0x194)}
    icons = weather_icons(reader, layouts)
    trigger_roads = defaultdict(set)

    def event(cid: int, location: dict, scene: str, position: int | None) -> dict:
        p = offset[cid]
        image = u32(b, p + 0xBC)
        require(image in images, f"Challenge {cid} references missing loading image {image}")
        title_key = u32(b, p + 0x128)
        challenge_definition = refs[p + 0x30]
        definition = ci.instances["ChallengeDefinition"][challenge_definition]
        kind = definitions[challenge_definition]
        online = scene == "线上多人"
        require(bool(definition.data[0x50]) == online, f"Online flag mismatch in {cid}")
        mode_id = u32(definition.data, 0x40)
        mode_record = game.instances["GameModeDefinition"][mode_id]
        base_key = u32(mode_record.data, 0x36C)
        # Rapid Response and Time Trial share a mode, with separate Cop and Racer names.
        if not location["cop"] and u32(mode_record.data, 0x370):
            base_key = u32(mode_record.data, 0x370)
        label_key = u32(b, p + 0xC8) or base_key
        require(en[label_key] in MODE_ZH, f"Unrecognized game mode {en[label_key]}")
        # A duel converted to an ordinary race may retain the old menu label.
        # The distinct DuelDefinition remains authoritative for real duels.
        if kind == "RaceDefinition" and en[label_key] == "DUEL" and en[base_key] == "RACE":
            label_key = base_key
        if online:
            faction = "车手" if kind in ("OnlineRaceDefinition", "OnlineArmsRaceDefinition") else "车手 / 警察"
        else:
            faction = ("车手", "警察")[location["cop"]]
        road_ids, anchors = [], []
        resolved_by_trigger = False
        locations_used = pointers(b, p + 0x108)
        require(len(locations_used) <= 128, "Unexpected number of route markers")
        for j in locations_used:
            require(_valid_location(ci, row, refs, j),
                    f"Invalid track entry at {j:#x}")
            # The first field points to a trigger volume. A single-anchor
            # pursuit can instead carry only a player marker in field +0x54.
            trigger = u32(b, j + 0x30) or u32(b, j + 0x54)
            x, z = markers[trigger]
            road = u32(b, j + 0x58)
            if not road and scene == "自由驾驶" and len(locations_used) == 1:
                # Fox Lair Pass can omit its road ID. Other linked challenges
                # use this exact trigger. Never choose the closest road by eye.
                candidates = trigger_roads[trigger]
                require(len(candidates) == 1, f"Ambiguous patrol marker {trigger}")
                road, = candidates
                require(en[roads[road]] == location["region"] == en[title_key],
                        f"Patrol road and location disagree for {cid}")
                resolved_by_trigger = True
            elif scene != "自由驾驶":
                trigger_roads[trigger].add(road)
            road_ids.append(road)
            anchors.append({"id": trigger, "x": x, "z": z})
        names = [en[roads[i]] for i in road_ids]
        icons_used = [icons[u32(b, p + at)] for at in (0x1BC, 0x1C0) if u32(b, p + at)]
        name = en[title_key]
        item = {
            "id": str(cid), "key": f'{cid}@{location["location_id"]}',
            "name_en": name, "name_zh": zh[title_key],
            "faction": faction, "scene": scene, "mode": MODE_ZH[en[label_key]],
            "mode_en": en[label_key], "base_mode_en": en[base_key],
            "region": location["region"], "track": " → ".join(names), "roads": names,
            "tier": "", "position": position, "map_x": location["map_x"], "map_z": location["map_z"],
            "loading_ids": [str(image)], "status": "structure",
            "evidence": f"CHALLENGEINSTANCES.BNDL · {row.id} / {cid} +0xBC → {image}",
            "location_id": location["location_id"], "location_list_id": location["location_list_id"],
            "event_list_id": location["event_list_id"] if position else None,
            "record_offset": p, "title_key": title_key, "definition_id": challenge_definition,
            "definition": kind, "game_mode_id": mode_id, "road_ids": road_ids, "anchors": anchors,
            "hours": round(unpack_from("<f", b, p + 0x1B0)[0], 4),
            "weather": [WEATHER_ZH[name] for name in icons_used], "weather_icons": icons_used,
        }
        if scene == "生涯":
            cop, tier_id, tier_name, tier_list = tiers[cid]
            require(cop == location["cop"], f"Conflicting faction flags for {cid}")
            item.update(tier=en[tier_name], tier_id=tier_id, tier_list_id=tier_list,
                        tier_zh=zh[tier_name], briefing_key=u32(b, p + 0xC4))
        if resolved_by_trigger:
            item["road_source"] = "shared_trigger"
        return item

    events = []
    for loc in sorted(locations_all, key=lambda loc: loc["online"]):
        for position, cid in enumerate(loc["event_ids"], start=1):
            scene = "线上多人" if loc["online"] else "生涯"
            events.append(event(cid, loc, scene, position))
    # MP location records also point to their map's patrol ID. Count the two
    # playable career faction selections, without claiming a separate online race.
    for loc in locations_all:
        if not loc["online"] and loc["freedrive_id"]:
            item = event(loc["freedrive_id"], loc, "自由驾驶", None)
            require(item["definition"] == "PatrolDefinition", "Unexpected free drive definition")
            events.append(item)

    patrols = {int(e["id"]) for e in events if e["scene"] == "自由驾驶"}
    require(all(not loc["freedrive_id"] or loc["freedrive_id"] in patrols for loc in locations_all),
            "Patrol references disagree between locations")
    career = {int(e["id"]) for e in events if e["scene"] == "生涯"}
    described = {i for i, p in offset.items() if u32(b, p + 0xBC) and u32(b, p + 0xC4)}
    # The reviewed SP 1.0.1 location list omits one cop event (572344).
    # Its tier/briefing still exist. This exception belongs only to the menu
    # bundle, independent of which challenge file was installed last.
    hidden = ({572344} if reader.sources["GAMELOGIC/GAMEPLAY.BNDL"] ==
              "2b69ddd2a3fa7208de9fef491ef13983d802e5dc707bea42d73f5c87073bdee3" else set())
    require(set(tiers) == described and career == described - hidden,
            "Tier, career locations and briefing IDs disagree")
    linked = {int(e["id"]) for e in events}
    excluded = []
    for i, p in offset.items():
        if i not in linked:
            image = u32(b, p + 0xBC)
            title = u32(b, p + 0x128)
            # A dormant definition may reference a language pack not present.
            # Preserve the key for inspection without inventing a playable name.
            excluded.append({
                "id": str(i), "name_en": en.get(title, ""), "record_offset": p,
                **({"title_key": title} if title not in en else {}),
                "loading_ids": [str(image)] if image else [],
                "reason": "未进入地点清单" if image else "加载图字段为零",
            })
    return {
        "schema": 1, "source_sha256": reader.sources, "challenge_list_id": row.id,
        "raster_ids": reader.rasters,
        "events": events, "excluded": excluded, "map": atlas,
    }


def _validate_index(data: dict) -> None:
    """No partially joined rows can be promoted to current mappings."""
    rows = data["events"]
    require(rows and len({row["key"] for row in rows}) == len(rows), "赛事入口键重复或为空")
    left, top, w, h = data["map"]["viewBox"]

    def inside(x, z):
        return left <= x <= left + w and top <= z <= top + h

    for row in rows:
        require(inside(row["map_x"], row["map_z"]) and row["anchors"]
                and all(inside(a["x"], a["z"]) for a in row["anchors"]),
                f'赛事 {row["id"]} 的位置超出地图范围')
        require(0 <= row["hours"] <= 24 and row["name_en"] and row["region"] and row["track"],
                f'赛事 {row["id"]} 缺少有效的时间或地点')
    for row in data["excluded"]:
        require(all(i in data["raster_ids"] for i in row["loading_ids"]),
                f'未收录挑战 {row["id"]} 引用了缺失的加载图')


def _checked(reader: Reader) -> dict:
    data = _extract(reader)
    _validate_index(data)
    # A patch, mod or installation update can arrive while the scan runs.
    # Re-read the small join inputs and identities before returning a single set.
    for name, expected in reader.sources.items():
        reader.checking = name
        require(sha256(_metadata(reader.root, name)).hexdigest() == expected,
                f"扫描期间元数据已变化，请重新扫描 {name}")
    reader.checking = "UI/LOADING"
    require({str(k): v for k, v in loadings(reader.root).items()} == data["raster_ids"],
            "扫描期间加载图标识有变化，请重新扫描")
    reader.checking = ""
    return data


def extract(game: Path) -> dict:
    """Validate and read the complete local map, including its drawing paths."""
    return _checked(Reader(game))


def _reference_map(atlas: dict) -> dict:
    """Keep an exact check for every road without distributing its coordinates."""
    rows = []
    for road in atlas["roads"]:
        item = road.copy()
        item["path_sha256"] = sha256(item.pop("d").encode("ascii")).hexdigest()
        rows.append(item)
    return {**atlas, "roads": rows}


def reference_index(data: dict) -> dict:
    """Project an extracted index into the form shipped in RESOURCE_MAP."""
    return {**data, "map": _reference_map(data["map"])}


_READ_ERRORS = (OSError, ValueError, LookupError, OverflowError, StructError, ZlibError, ParseError)


def _reference_roads(game: Path, baseline: dict) -> dict:
    """Recover the reference drawing locally if unrelated event metadata failed.

    Use both road files, even if language data is missing. Require all path
    fingerprints to agree with the reference markers before combining them.
    Never promote the unverified event list on the strength of this check.
    """
    ref = baseline["map"]
    if not ref:
        return {}
    try:
        reader = Reader(_root(game))
        names = {r["id"]: r["name"] for r in ref["roads"]}
        _, atlas = map_paths(reader, {}, road_names=names)
        require(_reference_map(atlas) == ref, "Reference road geometry differs")
        for name, digest in reader.sources.items():
            require(sha256(_metadata(reader.root, name)).hexdigest() == digest,
                    "Road data changed during the read")
        return atlas
    except _READ_ERRORS:
        # Keep the reference marker positions, event search and loading links.
        return {"viewBox": ref["viewBox"].copy(), "roads": [],
                "counts": dict.fromkeys(ref["counts"], 0)}


def _error_text(error: Exception) -> str:
    if isinstance(error, OSError):
        name = Path(error.filename).name if error.filename else ""
        reason = "缺少文件" if isinstance(error, FileNotFoundError) else "无法读取文件"
        return f"{reason} {name}".strip()
    if isinstance(error, LookupError):
        return f"缺少资源引用或索引越界 {str(error)[:80]}"
    return str(error)[:240] or type(error).__name__


def _different_rasters(indexed: dict[str, str], measured: dict[str, str]) -> list[str]:
    return [f"UI/LOADING/{ref}.BNDL" for ref in sorted(indexed.keys() | measured.keys())
            if indexed.get(ref) != measured.get(ref)]


def same_event(before: dict, after: dict, *, ignore_position=False) -> bool:
    """Repacking can relocate records. Menu order matters for the change log
    but an otherwise identical event still references the same visual asset.
    """
    if before == after:
        return True
    if not before or not after:
        return False
    current = {**after, "record_offset": before["record_offset"]}
    if ignore_position:
        current["position"] = before["position"]
    return current == before


def resolve(game: Path, baseline: dict) -> dict:
    """Read the selected game and return one document with a verification report.

    The caller supplies the packaged, trusted index. It is never modified. On
    error the copy explicitly loses 'structure' on every row. Partial joins and
    inferred file or event deltas are never passed off as verified data.
    """
    require(baseline.get("schema") == 1, "不支持的接管时映射版本")
    previous = baseline["source_sha256"]
    reader = Reader(game)
    try:
        current = _checked(reader)
    except _READ_ERRORS as error:
        fallback = deepcopy(baseline)
        fallback["map"] = _reference_roads(game, baseline)
        for row in fallback["events"]:
            row["status"] = "takeover"
        changed = {name for name, digest in reader.sources.items() if previous.get(name) != digest}
        if reader.rasters is not None:
            changed.update(_different_rasters(baseline["raster_ids"], reader.rasters))
        if reader.checking:
            changed.add(reader.checking)
        fallback["verification"] = {
            "state": "fallback", "summary": "接管时映射，当前内容未核对",
            "error": _error_text(error), "changed_sources": sorted(changed),
            "changed_events": None, "changed_loadings": None, "loading_changes": [],
            "source_sha256": reader.sources, "checked_events": 0,
        }
        return fallback

    same = reference_index(current) == baseline
    sources = current["source_sha256"]
    changed = sorted(name for name in sources.keys() | previous.keys()
                     if sources.get(name) != previous.get(name))
    changed.extend(_different_rasters(baseline["raster_ids"], current["raster_ids"]))
    before = {row["key"]: row for row in baseline["events"]}
    after = {row["key"]: row for row in current["events"]}
    changed_events = 0
    changes = []
    for key in sorted(before.keys() | after.keys()):
        prior, new = before.get(key, {}), after.get(key, {})
        changed_events += not same_event(prior, new)
        old_ids, ids = prior.get("loading_ids", []), new.get("loading_ids", [])
        if old_ids != ids:
            changes.append(dict(key=key, before=old_ids.copy(), after=ids.copy()))
    verdict = "与接管时映射一致" if same else f"已重建映射，{len(changes)} 项加载图关联有变化"
    current["verification"] = {
        "state": "same" if same else "refreshed", "summary": f"已核对 {len(after)} 个入口，{verdict}",
        "error": "", "changed_sources": changed, "changed_events": changed_events,
        "changed_loadings": len(changes), "loading_changes": changes,
        "source_sha256": sources.copy(), "checked_events": len(after),
    }
    return current
