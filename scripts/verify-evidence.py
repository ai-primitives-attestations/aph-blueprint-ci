#!/usr/bin/env python3
"""Verify downloaded bundle evidence before publication."""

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
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
    checked = {}
    for name, expected in evidence["assets"].items():
        path = args.dist / name
        if not path.is_file():
            raise ValueError(f"missing downloaded asset: {name}")
        actual_size = path.stat().st_size
        actual_digest = digest(path)
        if actual_size != expected["size"]:
            raise ValueError(f"size mismatch: {name}")
        if actual_digest != expected["sha256"]:
            raise ValueError(f"digest mismatch: {name}")
        checked[name] = {
            "size": actual_size,
            "sha256": actual_digest,
            "verified": True,
        }
    report = {
        "gate": "downloaded-evidence",
        "collection": evidence["collection"],
        "collection_id": evidence["collection_id"],
        "version": evidence["version"],
        "assets": checked,
        "accepted": True,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
