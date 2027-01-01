"""Compare an immutable takeover snapshot to the installed build's local depot metadata.

No content is copied or downloaded. Only summaries and a resource checksum table
are written. Steam metadata is read for local version validation only.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from hpr.snapshot import BLOCK, GAME_EXE, Snapshot  # noqa: E402
from hpr.vault import RESOURCE  # noqa: E402
from research.stock.manifest import BUILD, DEPOT, check, definition, installed  # noqa: E402


def encode(data) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def verify(path, expected):
    """One full pass verifies both the backup's SHA-256 and the depot's SHA-1."""
    check(path.is_file() and not path.is_symlink() and path.stat().st_size == expected["size"],
          "Missing or resized backup file")
    sha = hashlib.sha1(usedforsecurity=False)
    seal = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(BLOCK):
            sha.update(block)
            seal.update(block)
    check(seal.hexdigest() == expected["sha256"], "Backup file differs from SHA-256 receipt")
    return expected["size"], sha.hexdigest()


def audit(snapshot, depots, definition_bytes):
    specs = definition(depots)
    catalog = specs["resources"]
    check(encode(specs) == definition_bytes, "Metadata changed before verification")
    groups = defaultdict(list)
    for depot, (_, files) in depots.items():
        for key, item in files.items():
            groups[key].append((depot, (item.size, item.sha1)))
    seen = set()
    expected_pairs = {(v["size"], v["sha1"]) for v in catalog.values()}
    lengths = {size for size, _ in expected_pairs}
    stats = defaultdict(Counter)
    summary = Counter()
    by_depot = defaultdict(Counter)
    loading = defaultdict(Counter)
    different, unknown, aliases, other_mismatches = [], [], [], []
    candidates = defaultdict(list)
    total_bytes = scanned = 0
    matches_exe = False
    # Prioritize the executable and editable assets. Ignore no comparison files.
    ordered = sorted(snapshot.files.items(), key=lambda row: (
        0 if row[0].casefold() == GAME_EXE.casefold() else
        1 if row[0].startswith(("UI/LOADING/", "DECALLIBRARY/")) else
        2 if RESOURCE.fullmatch(row[0]) else 3, row[0]))
    for index, (rel, info) in enumerate(ordered):
        key = rel.casefold()
        check(key not in seen and not Path(rel).is_absolute() and ".." not in Path(rel).parts,
              "Invalid or duplicate path in snapshot")
        seen.add(key)
        path = snapshot.path / "game" / rel
        check(path.resolve(strict=True).is_relative_to(snapshot.path / "game"), "Outside snapshot")
        pair = verify(path, info)
        scanned += 1
        total_bytes += pair[0]
        if pair in expected_pairs:
            candidates[pair].append(rel if RESOURCE.fullmatch(rel) else "other_game_file")
        available = groups.get(key, ())
        matching = [source for source, record in available if pair == record]
        status = "match" if matching else ("different" if available else "unlisted")
        summary[status] += 1
        for source, record in available:
            by_depot[source]["match" if pair == record else "different"] += 1
        if len(available) > 1:
            aliases.append({"path": rel, "depot_matches": matching})
        if key == GAME_EXE.casefold():
            check(DEPOT in matching, "Executable SHA-1 differs from the target build")
            matches_exe = True
        if status == "different" and not RESOURCE.fullmatch(rel):
            other_mismatches.append({"path": rel, "size": info["size"],
                                     "same_size": any(pair[0] == row[0] for _, row in available),
                                     "snapshot_sha256": info["sha256"]})
        if RESOURCE.fullmatch(rel):
            group = rel.upper().rsplit("/", 1)[0]
            stats[group][status] += 1
            if group == "UI/LOADING":
                day = datetime.fromtimestamp(info["mtime_ns"] / 1e9, timezone(timedelta(hours=8))).date()
                loading[day.isoformat()][status] += 1
            if not matching:
                record = {"path": rel, "size": pair[0], "snapshot_sha256": info["sha256"]}
                if available:
                    different.append(record)
                else:
                    unknown.append(record)
        if index in (0, 1030, 1198) or index % 4000 == 3999:
            print("Checked", scanned, total_bytes, dict(summary), dict(stats), flush=True)

    missing = set(groups)-seen
    for key in missing:
        for depot, _ in groups[key]:
            by_depot[depot]["missing"] += 1
    missing_targets = [file for file in catalog if file.casefold() not in seen]
    check(matches_exe and scanned == len(snapshot.files), "Executable or game file scan incomplete")
    verify_external = {}
    for source, files in snapshot.meta["files"].items():
        if source == "game":
            continue
        hits = possible = 0
        for rel, info in files.items():
            if info["size"] not in lengths:
                continue
            path = snapshot.path / source / rel
            check(path.resolve(strict=True).is_relative_to(snapshot.path / source), "Outside snapshot")
            possible += 1
            pair = verify(path, info)
            if pair in expected_pairs:
                candidates[pair].append(source)
                hits += 1
        verify_external[source] = {"files": len(files), "same_size": possible, "exact_matches": hits}
    for record in different:
        item = catalog[record["path"].upper()]
        record["other_exact_copies"] = candidates[(item["size"], item["sha1"])]
    snapshot.check_seal()
    return {
        "scope": "Takeover backup only. Matched local Steam content records. No publisher signature asserted.",
        "build": BUILD, "definition_sha256": hashlib.sha256(definition_bytes).hexdigest(),
        "executable": {**specs["exe"], "verified": True, "snapshot_sha256": snapshot.files[GAME_EXE]["sha256"]},
        "depot_metadata": [{**info, "counts": by_depot[dep]} for dep, (info, _) in depots.items()],
        "snapshot": {"label": snapshot.meta["label"], "manifest_sha256": snapshot.seal["manifest_sha256"],
                     "game_file_count": scanned, "game_bytes": total_bytes, "verified_sha256": scanned},
        "combined": {"depot_paths": len(groups), "counts": summary, "missing": len(missing),
                     "overlaps": aliases, "other_differences": other_mismatches},
        "supported": {"definition_paths": len(catalog), "backup_paths": sum(sum(c.values()) for c in stats.values()),
                      "counts": stats, "missing_targets": missing_targets, "different": different,
                      "unlisted": unknown, "other_sources": verify_external,
                      "loading_mtime_utc_plus_8": loading,
                      "restorable_differences": sum(bool(r["other_exact_copies"]) for r in different)},
    }


def main(steamapps, depotcache, backup):
    snap = Snapshot(backup)
    depots = installed(steamapps, depotcache)
    body = encode(definition(depots))
    output = ROOT / "RESOURCE_MAP" / "stock.json"
    evidence = ROOT / "evidence" / "stock" / "comparison.json"
    report = audit(snap, depots, body)
    if output.exists():
        check(output.read_bytes() == body, "Existing reference is different, will not overwrite")
    else:
        with output.open("xb") as stream:
            stream.write(body)
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_bytes(encode(report))
    print("Metadata SHA-256", report["definition_sha256"], report["combined"])
    print("Alternate copies", report["supported"]["restorable_differences"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--steamapps", type=Path, required=True)
    parser.add_argument("--depotcache", type=Path, required=True)
    parser.add_argument("--backup", type=Path, required=True)
    main(**vars(parser.parse_args()))
