#!/usr/bin/env python3
"""Create fail-closed evidence inventory for a governed collection bundle."""

import argparse
import hashlib
import json
from pathlib import Path


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--collection", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    assets = {
        path.relative_to(args.dist).as_posix(): {
            "sha256": digest(path),
            "size": path.stat().st_size,
        }
        for path in args.dist.rglob("*")
        if path.is_file()
    }
    zip_assets = sorted(name for name in assets if name.endswith(".zip"))
    manifest_assets = sorted(name for name in assets if name.endswith("deployment-manifest.yml"))
    if len(zip_assets) != 1 or len(manifest_assets) != 1:
        raise ValueError("bundle output must contain exactly one ZIP and manifest")

    collection_id = Path(args.collection).stem
    if collection_id.endswith(".collection"):
        collection_id = collection_id[: -len(".collection")]
    report = {
        "experiment": "APH-Blueprint",
        "collection": args.collection,
        "collection_id": collection_id,
        "version": args.version,
        "zip_asset": zip_assets[0],
        "manifest_asset": manifest_assets[0],
        "assets": assets,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
