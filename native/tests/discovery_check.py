"""Inspect real HPR discovery without launching, writing or inventorying the game.

Provide an existing HPR Studio manifest for an optional comparison of source paths.
Only the --record flag writes the aggregate report to evidence/native.
"""
from __future__ import annotations

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import file_digest
import json
from pathlib import Path
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from hpr import discovery as d  # noqa: E402


def compare(root: Path, sources: dict[str, Path], manifest: Path) -> dict:
    saved = json.loads(manifest.read_text("utf-8"))
    previous = {key: Path(value) for key, value in saved["roots"].items()}
    if previous["game"].resolve(strict=True) != root:
        raise ValueError("Manifest belongs to another installation")
    try:
        d.validate_install(manifest.parent / "game")
    except ValueError:
        excluded = True
    else:
        excluded = False
    labels = sorted(previous.keys() & sources.keys())
    summary = {
        "same_paths": {key: previous[key].resolve(strict=True) == sources[key] for key in labels},
        "extra_manifest_roots": sorted(previous.keys() - sources.keys()),
        "additional_discovered_roots": sorted(sources.keys() - previous.keys()),
        "snapshot_rejected_as_install": excluded,
    }
    language = "Origin.OFR.50.0004030.dat"
    if "origin_local" in sources:
        file = sources["origin_local"] / language
        with file.open("rb") as stream:
            blob = file_digest(stream, 'sha256').hexdigest()
        record = saved["files"]["game"].get("__Installer/LOC/" + language, {})
        summary["origin_language_file"] = {
            "bytes":file.stat().st_size,
            "same_as_takeover_installer_file":blob == record.get("sha256") and file.stat().st_size == record.get("size"),
        }
    return summary


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    elapsed = []
    previous = None
    for _ in range(5):
        start = time.perf_counter()
        installations = d.discover()
        items = [(root, d.sources_for(root), d.game_build(root)) for root in installations]
        elapsed.append(round(1000 * (time.perf_counter() - start), 2))
        if previous is not None and items != previous:
            raise ValueError("The local discovery result changed between passes")
        previous = items
    entries = []
    for root, sources, build in items:
        info = {
            "folder_name":root.name, "build":build, "sources":list(sources),
            "present":all(path.is_dir() for path in sources.values()),
            "profile_config":{
                label:(directory / "config.NFS11Save").is_file()
                for label,directory in sources.items() if "profile" in label
            },
            "screenshots":{
                label:(directory / "screenshots").is_dir()
                for label,directory in sources.items() if label.startswith("steam_screens")
            },
        }
        if args.manifest:
            info["compared"] = compare(root, sources, args.manifest)
        entries.append(info)
    result = {
        "utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scope":"Read-only installation, HPR-specific directories, build metadata and path comparison.",
        "passes_ms":elapsed, "median_ms":statistics.median(elapsed),
        "installations":entries,
    }
    report = json.dumps(result, ensure_ascii=False, indent=2)
    if args.record:
        evidence = ROOT / "evidence" / "native"
        evidence.mkdir(parents=True, exist_ok=True)
        (evidence / "discovery.json").write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
