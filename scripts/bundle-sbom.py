#!/usr/bin/env python3
"""Describe actual ZIP contents in SPDX 2.3 without claiming runtime dependencies."""

import argparse
import hashlib
import json
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from zipfile import ZipFile


def contents(archive: Path) -> dict[str, bytes]:
    result = {}
    with ZipFile(archive) as bundle:
        entries = bundle.infolist()
        if len(entries) > 10000 or sum(item.file_size for item in entries) > 100 * 1024 * 1024:
            raise ValueError("ZIP exceeds inventory limits")
        for item in entries:
            name = item.filename
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or "\\" in name:
                raise ValueError(f"Unsafe ZIP path: {name}")
            if item.is_dir():
                continue
            if name in result or stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError(f"Duplicate or symlink ZIP entry: {name}")
            result[name] = bundle.read(item)
    if not result:
        raise ValueError("ZIP has no files")
    return result


def generate(archive: Path) -> dict:
    files = contents(archive)
    archive_digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    sha1s = [hashlib.sha1(data).hexdigest() for data in files.values()]
    verification_code = hashlib.sha1("".join(sorted(sha1s)).encode("ascii")).hexdigest()
    file_records = []
    for index, (name, data) in enumerate(sorted(files.items())):
        file_records.append({
            "SPDXID": f"SPDXRef-File-{index}",
            "fileName": f"./{name}",
            "checksums": [
                {"algorithm": "SHA1", "checksumValue": hashlib.sha1(data).hexdigest()},
                {"algorithm": "SHA256", "checksumValue": hashlib.sha256(data).hexdigest()},
            ],
            "licenseConcluded": "NOASSERTION",
            "licenseInfoInFiles": ["NOASSERTION"],
            "copyrightText": "NOASSERTION",
        })
    return {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": f"{archive.name} packaged-file inventory",
        "documentNamespace": f"https://spdx.org/spdxdocs/aph-bundle-{archive_digest}-{uuid.uuid4()}",
        "creationInfo": {
            "created": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "creators": ["Tool: aph-blueprint-bundle-sbom-1"],
        },
        "comment": "Packaged files only. Does not infer runtime dependencies, licenses, or vulnerability status.",
        "packages": [{
            "SPDXID": "SPDXRef-Bundle",
            "name": archive.name,
            "downloadLocation": "NOASSERTION",
            "filesAnalyzed": True,
            "packageVerificationCode": {"packageVerificationCodeValue": verification_code},
            "checksums": [{"algorithm": "SHA256", "checksumValue": archive_digest}],
            "licenseConcluded": "NOASSERTION",
            "licenseDeclared": "NOASSERTION",
            "licenseInfoFromFiles": ["NOASSERTION"],
            "copyrightText": "NOASSERTION",
        }],
        "files": file_records,
        "relationships": [
            {"spdxElementId": "SPDXRef-DOCUMENT", "relationshipType": "DESCRIBES", "relatedSpdxElement": "SPDXRef-Bundle"},
            *[
                {"spdxElementId": "SPDXRef-Bundle", "relationshipType": "CONTAINS", "relatedSpdxElement": item["SPDXID"]}
                for item in file_records
            ],
        ],
    }


def verify(archive: Path, document: dict) -> None:
    expected = generate(archive)
    prefix = f"https://spdx.org/spdxdocs/aph-bundle-{hashlib.sha256(archive.read_bytes()).hexdigest()}-"
    namespace = document.get("documentNamespace", "")
    if not isinstance(namespace, str) or not namespace.startswith(prefix):
        raise ValueError("SBOM does not match ZIP: documentNamespace")
    uuid.UUID(namespace[len(prefix):])
    for key in ("spdxVersion", "dataLicense", "SPDXID", "name", "packages", "files", "relationships"):
        if document.get(key) != expected[key]:
            raise ValueError(f"SBOM does not match ZIP: {key}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        verify(args.archive, json.loads(args.output.read_text(encoding="utf-8")))
        print("SBOM file inventory and ZIP checksum verified")
    else:
        args.output.write_text(json.dumps(generate(args.archive), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
