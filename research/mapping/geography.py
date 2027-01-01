"""Reference checks for the event locator using locally verified road geometry."""
from __future__ import annotations

from pathlib import Path
import re


def verify_points(data: dict) -> dict:
    """Audit joined positions from the delivered index independently of BNDL extraction."""
    atlas = data["map"]
    left, top, width, height = atlas["viewBox"]
    roads, markers, locations = {}, {}, {}

    def insert(target, key, x, z):
        if not (left <= x <= left + width and top <= z <= top + height):
            raise ValueError(f"{key} outside map view")
        if target.setdefault(key, (x, z)) != (x, z):
            raise ValueError(f"Inconsistent location {key}")

    for road in atlas["roads"]:
        if road["id"] in roads or not re.fullmatch(r"[M,\d -]+", road["d"]):
            raise ValueError(f"Invalid road {road['id']}")
        roads[road["id"]] = road["name"]
    for item in data["events"]:
        insert(locations, item["location_id"], item["map_x"], item["map_z"])
        if not (len(item["anchors"]) == len(item["roads"]) == len(item["road_ids"])):
            raise ValueError(f"Missing anchors for {item['key']}")
        for name, road, anchor in zip(item["roads"], item["road_ids"], item["anchors"]):
            if roads[road] != name:
                raise ValueError(f"Road name mismatch for {item['key']}")
            insert(markers, anchor["id"], anchor["x"], anchor["z"])
    return {"roads": len(roads), "locations": len(locations), "anchors": len(markers)}


if __name__ == "__main__":
    import argparse
    import sys
    project = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(project))
    from hpr.event_check import extract
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True, help="Local PC installation (read only)")
    print(verify_points(extract(parser.parse_args().game)))
