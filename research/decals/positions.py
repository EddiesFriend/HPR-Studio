"""Attach only reviewed menu positions, verifying capture provenance and TEX identities."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from research.decals.build_map import dump, check  # noqa: E402

SLOTS = Path(__file__).with_name("positions.tsv")
PLACEMENTS = Path(__file__).with_name("placements.tsv")
COLUMNS = ("category", "slot", "file", "internal_d", "confidence", "score", "capture", "sha256")
MAP = ROOT / "RESOURCE_MAP" / "decals.json"
FRAMES = ROOT / "evidence" / "game" / "frames"


def attach(catalog, *, check_frames=True):
    by_category = Counter(r["category_id"] for r in catalog.values())
    matched = defaultdict(list)
    distinct = defaultdict(set)
    file_hashes = {}
    for entry in catalog.values():
        for key in ("column", "row", "slot_source", "slot_score", "slot_confidence", "slot_candidates",
                    "slot_match", "slot_selected", "slot_placed", "slot_peer_placement"):
            entry.pop(key, None)
        entry["slot"] = None
    with SLOTS.open(encoding="utf-8") as stream:
        rows = csv.DictReader(stream, delimiter="\t")
        check(tuple(rows.fieldnames or ()) == COLUMNS, "Position table has unexpected columns")
        entries = list(rows)
    for row in entries:
        key, slot, tab = row["file"], int(row["slot"]), int(row["category"])
        info = catalog[key]
        check(info["internal_ids"]["D"] == row["internal_d"] and info["category_id"] == tab, key)
        check(1 <= slot <= by_category[tab] and row["confidence"] in {"placed", "grid", "ambiguous"}, row)
        check(0 < float(row["score"]) <= 1.0, row)
        check(Path(row["capture"]).name == row["capture"], row)
        capture = FRAMES / row["capture"]
        if check_frames:
            if capture not in file_hashes:
                file_hashes[capture] = hashlib.sha256(capture.read_bytes()).hexdigest()
            check(file_hashes[capture] == row["sha256"], capture)
        if row["confidence"] != "ambiguous":
            check(slot not in distinct[tab], row)
            distinct[tab].add(slot)
        matched[key].append(row)
    for key, rows in matched.items():
        first = rows[0]
        info = catalog[key]
        confidence = first["confidence"]
        info.update(slot_confidence=confidence, slot_source="evidence/game/frames/"+first["capture"],
                    slot_score=float(first["score"]))
        if confidence == "ambiguous":
            check(all(r["confidence"] == confidence for r in rows), rows)
            options = sorted({int(r["slot"]) for r in rows})
            check(len(options) == len(rows) and not distinct[info["category_id"]].intersection(options), rows)
            info["slot_candidates"] = options
        else:
            check(len(rows) == 1, rows)
            n = int(first["slot"])
            info.update(slot=n, column=(n-1)//3 + 1, row=(n-1)%3 + 1, slot_match="visual")
    confirmed = set()
    with PLACEMENTS.open(encoding="utf-8") as stream:
        placements = csv.DictReader(stream, delimiter="\t")
        columns = ("file", "category", "slot", "selected", "selected_sha256", "placed", "placed_sha256")
        check(tuple(placements.fieldnames or ()) == columns, "Placement table has unexpected columns")
        for record in placements:
            key = record["file"]
            row = catalog[key]
            check(row["slot_confidence"] == "placed" and row["slot"] == int(record["slot"]), key)
            check(key not in confirmed and row["category_id"] == int(record["category"]), key)
            confirmed.add(key)
            for kind in ("selected", "placed"):
                source = FRAMES / record[kind]
                check(source.name == record[kind], key)
                if check_frames:
                    check(hashlib.sha256(source.read_bytes()).hexdigest() == record[kind+"_sha256"], key)
                row["slot_"+kind] = "evidence/game/frames/"+source.name
            row["slot_match"] = "marker"
            # A marked on-car placement disambiguates the other matching
            # icon by elimination. Do not credit the peer with a game test.
            for other in row.get("same_artwork", ()):
                peer = catalog[other]
                if peer["category_id"] == row["category_id"]:
                    check(peer["slot_confidence"] == "grid" and peer["slot"] != row["slot"], other)
                    peer.update(slot_match="paired", slot_peer_placement=key)
    check({k for k, row in catalog.items() if row.get("slot_confidence") == "placed"} == confirmed,
          "Missing on-car test reference")
    return dict(Counter(r.get("slot_confidence") or "unmapped" for r in catalog.values()))


if __name__ == "__main__":
    index = json.loads(MAP.read_text(encoding="utf-8"))
    print(attach(index))
    dump(MAP, index)
