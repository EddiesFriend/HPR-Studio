"""Exercise live extraction entirely on a disposable copy of the takeover metadata.

Run from the project root with python -I -S -B research/mapping/verify_event_check.py
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import statistics
from struct import pack_into, unpack_from
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from hpr import event_check
from research.mapping.geography import verify_points

INDEX = ROOT / "RESOURCE_MAP/events.json"
SNAPSHOT = ROOT / "backup/2027-01-01/game"
CI = "GAMELOGIC/CHALLENGEINSTANCES.BNDL"
ENTRY = "321312@695655"


@contextmanager
def local_copy(baseline):
    """Copy only known fixed metadata and raster files from this project's test references."""
    with TemporaryDirectory(prefix="event-copy-", dir=HERE) as tmp:
        game = Path(tmp) / "副本 A"
        source = SNAPSHOT.resolve(strict=True)
        items = list(baseline["source_sha256"])
        items.extend(f"UI/LOADING/{ref}.BNDL" for ref in baseline["raster_ids"])
        for name in items:
            src = (source / name).resolve(strict=True)
            out = (game / name).resolve()
            if not src.is_relative_to(source) or not out.is_relative_to(game):
                raise ValueError("Test resource outside fixture")
            out.parent.mkdir(exist_ok=True, parents=True)
            with src.open("rb") as a, out.open("xb") as b:
                shutil.copyfileobj(a, b)
        yield game


@contextmanager
def temporary_edit(path, data):
    """Test-only mutations, with size and modification time preserved where possible."""
    parent = path.resolve(strict=True).relative_to(HERE)
    if not (len(parent.parts) >= 3 and parent.parts[0].startswith("event-copy-")
            and parent.parts[1] == "副本 A" and path.stat().st_nlink == 1):
        raise ValueError("Edits are restricted to a disposable test copy")
    stamp = path.stat()
    original = path.read_bytes()
    try:
        path.write_bytes(data)
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        yield
    finally:
        path.write_bytes(original)
        os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))


def stream_position(data, resource_id, namespace=None):
    """Independent raw offset check for this specific, uncompressed PC snapshot."""
    signature, version, pc, _, count, directory, start = unpack_from("<4s6I", data)
    assert (signature, version, pc, unpack_from("<I", data, 40)[0]) == (b"bnd2", 3, 1, 8)
    rows = [directory + i * 80 for i in range(count)]
    target, = [row for row in rows if unpack_from("<I", data, row)[0] == resource_id
               and (namespace is None or unpack_from("<I", data, row+4)[0] == namespace)]
    return start + unpack_from("<I", data, target + 48)[0]


def offsets(data, baseline):
    """Check every published row directly before editing the independent fixture."""
    start = stream_position(data, baseline["challenge_list_id"])
    fields = {}
    for event in baseline["events"]:
        p = start + event["record_offset"]
        assert unpack_from("<I", data, p + 0x1C)[0] == int(event["id"])
        assert unpack_from("<I", data, p + 0xBC)[0] == int(event["loading_ids"][0])
        assert event["key"] not in fields
        fields[event["key"]] = p
    return fields


def reassign_all(data, baseline):
    altered = bytearray(data)
    ids = sorted(map(int, baseline["raster_ids"]))
    replacement = dict(zip(ids, ids[1:] + ids[:1]))
    for p in set(offsets(data, baseline).values()):
        image = unpack_from("<I", data, p + 0xBC)[0]
        pack_into("<I", altered, p + 0xBC, replacement[image])
    return altered


def measure(game, baseline):
    start = perf_counter()
    data = event_check.resolve(game, baseline)
    elapsed = round((perf_counter() - start) * 1000, 3)
    result = data["verification"]
    summary = {name: value for name, value in result.items()
               if name not in ("source_sha256", "loading_changes")}
    summary["elapsed_ms"] = elapsed
    summary["example"] = next((c for c in result["loading_changes"] if c["key"] == ENTRY), None)
    return summary


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    baseline = json.loads(INDEX.read_text(encoding="utf8"))
    protected = SNAPSHOT / CI
    original = protected.read_bytes()
    digest = sha256(original).hexdigest()
    assert baseline["source_sha256"][CI] == digest
    positions = offsets(original, baseline)
    report = {
        "scope": "Programmatic edits on a disposable project copy. No installed game or save access.",
        "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "isolated": bool(sys.flags.isolated and sys.flags.no_site),
        "module_sha256": sha256((ROOT / "hpr/event_check.py").read_bytes()).hexdigest(),
        "index_sha256": sha256(INDEX.read_bytes()).hexdigest(),
        "challenge_bundle_sha256": digest, "challenge_bundle_size": len(original),
        "record_count": len(set(positions.values())), "entry_count": len(positions),
        "location_check": verify_points(event_check.extract(SNAPSHOT)),
    }
    timings = []
    for _ in range(3):
        start = perf_counter()
        data = event_check.resolve(SNAPSHOT, baseline)
        timings.append(round((perf_counter() - start) * 1000, 3))
        assert data.pop("verification")["state"] == "same"
        assert event_check.reference_index(data) == baseline
    report.update(equal_to_packaged=True, read_ms=timings, median_ms=statistics.median(timings))
    with local_copy(baseline) as game:
        ci = game / CI
        stamp = ci.stat()
        cases = {}
        for name, code, expected, count in (
            ("one", 1259310, "refreshed", 1),
            ("all", None, "refreshed", 421),
            ("missing_id", 4294967295, "fallback", None),
        ):
            if code is None:
                modified = reassign_all(original, baseline)
            else:
                modified = bytearray(original)
                pack_into("<I", modified, positions[ENTRY] + 0xBC, code)
            with temporary_edit(ci,modified):
                assert (stamp.st_ino,stamp.st_size,stamp.st_mtime_ns) == (
                    ci.stat().st_ino,ci.stat().st_size,ci.stat().st_mtime_ns)
                result = measure(game,baseline)
                assert result["state"] == expected and result["changed_loadings"] == count
                result["modified_sha256"] = sha256(modified).hexdigest()
                cases[name] = result
        assert ci.read_bytes() == original
        cases["restored"] = measure(game,baseline)
        assert cases["restored"]["state"] == "same"
        report.update(cases=cases, same_size_mtime_and_file_id=True)
    assert protected.read_bytes() == original
    report.update(original_unchanged=True)
    output = HERE / ("event-check-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".json")
    with output.open("x",encoding="utf8") as f:
        json.dump(report,f,ensure_ascii=False,indent=2)
        f.write("\n")
    print(output)


if __name__ == "__main__":
    main()
