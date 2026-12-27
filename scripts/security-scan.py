#!/usr/bin/env python3
"""Scan a built bundle and bind honest scan status and reports to its digest."""

import argparse
import hashlib
import importlib.util
import json
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path


spec = importlib.util.spec_from_file_location("bundle_sbom", Path(__file__).with_name("bundle-sbom.py"))
bundle_sbom = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle_sbom)
scanner_spec = importlib.util.spec_from_file_location(
    "scanner_build_evidence", Path(__file__).with_name("scanner-build-evidence.py")
)
scanner_build = importlib.util.module_from_spec(scanner_spec)
scanner_spec.loader.exec_module(scanner_build)

REPORTS = ("security-scan.json", "security-scan.md")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scan(archive, dist, cli, lockfile, timeout):
    dist.mkdir(parents=True, exist_ok=True)
    paths = [dist / name for name in REPORTS]
    build_path = dist / "scanner-build-evidence.json"
    for path in [*paths, build_path]:
        if path.exists():
            raise ValueError(f"refusing to overwrite scan report: {path}")

    started = datetime.now(timezone.utc).isoformat()
    build_evidence = scanner_build.collect(Path.cwd(), lockfile, cli)
    build_path.write_text(json.dumps(build_evidence, indent=2) + "\n", encoding="utf-8")
    command = [
        "security", "scan", "<bundle-root>", "--ci", "--ignore-trust", "none",
        "--include-doc-files", "--allow-empty", "--quiet",
        "--report-json", REPORTS[0], "--report-markdown", REPORTS[1],
    ]
    result = {"status": "failed", "error": None, "exitCode": None}
    report = None
    version = None
    node_version = None
    with tempfile.TemporaryDirectory(prefix="aph-bundle-scan-") as directory:
        root = Path(directory) / "bundle"
        root.mkdir()
        for name, data in bundle_sbom.contents(archive).items():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        try:
            version_result = subprocess.run(
                [str(cli), "--version"], capture_output=True, text=True, timeout=timeout, check=True
            )
            version = version_result.stdout.strip()
            node_version = subprocess.run(
                ["node", "--version"], capture_output=True, text=True, timeout=timeout, check=True
            ).stdout.strip()
            args = [
                str(cli), "security", "scan", str(root), "--ci", "--ignore-trust", "none",
                "--include-doc-files", "--allow-empty", "--quiet",
                "--report-json", str(paths[0].resolve()), "--report-markdown", str(paths[1].resolve()),
            ]
            completed = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
            result["exitCode"] = completed.returncode
            if completed.stdout:
                print(completed.stdout, end="")
            if completed.stderr:
                print(completed.stderr, end="")
            if paths[0].is_file():
                try:
                    report = json.loads(paths[0].read_text(encoding="utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    result["error"] = "Scanner JSON report is invalid."
            valid_report = (
                isinstance(report, dict)
                and report.get("complete") is True
                and isinstance(report.get("scanner"), str)
                and isinstance(report.get("version"), str)
                and isinstance(report.get("scanned_files"), list)
                and isinstance(report.get("summary"), dict)
                and isinstance(report.get("policy"), dict)
                and report["policy"].get("passed") is (completed.returncode == 0)
            )
            if completed.returncode in (0, 1) and valid_report and paths[1].is_file():
                result["status"] = "complete"
            elif isinstance(report, dict) and report.get("complete") is False:
                result["status"] = "incomplete"
                result["error"] = "Scanner reported incomplete coverage."
            elif result["error"] is None:
                result["error"] = "Scanner failed or did not produce both complete reports."
        except subprocess.TimeoutExpired:
            result["error"] = f"Scanner or version command timed out after {timeout} seconds."
        except (OSError, subprocess.CalledProcessError) as error:
            result["error"] = f"Scanner could not run: {type(error).__name__}."

    if result["status"] != "complete":
        print(f"::warning::Security scan {result['status']}: {result['error']}")
    if not isinstance(report, dict):
        paths[0].write_text(json.dumps({
            "scannerReportAvailable": False, "status": result["status"], "error": result["error"]
        }, indent=2) + "\n", encoding="utf-8")
    if not paths[1].is_file():
        paths[1].write_text(
            f"# Security scan unavailable\n\nStatus: **{result['status']}**. "
            f"{result['error']} This is not a scanner-generated report.\n",
            encoding="utf-8",
        )
    predicate = {
        "schemaVersion": 1,
        "status": result["status"],
        "error": result["error"],
        "exitCode": result["exitCode"],
        "scope": "all scanner-supported files in the built bundle ZIP; not runtime behavior",
        "archive": {"name": archive.name, "sha256": digest(archive)},
        "command": ["ai-primitives-hub", *command],
        "cliVersion": version,
        "nodeVersion": node_version,
        "scanner": {
            "name": report.get("scanner") if isinstance(report, dict) else None,
            "version": report.get("version") if isinstance(report, dict) else None,
            "compatibility": report.get("compatibility") if isinstance(report, dict) else None,
        },
        "lockfileSha256": digest(lockfile),
        "scannerBuildEvidence": {
            "name": build_path.name,
            "sha256": digest(build_path),
            "status": build_evidence["status"],
        },
        "startedAt": started,
        "finishedAt": datetime.now(timezone.utc).isoformat(),
        "reports": {path.name: {"sha256": digest(path)} for path in paths},
    }
    (dist / "security-scan-predicate.json").write_text(json.dumps(predicate, indent=2) + "\n", encoding="utf-8")
    print(f"Security scan status: {result['status']} (findings are informational).")


def verify(archive, dist):
    predicate = json.loads((dist / "security-scan-predicate.json").read_text(encoding="utf-8"))
    if predicate.get("schemaVersion") != 1 or predicate.get("status") not in ("complete", "incomplete", "failed"):
        raise ValueError("invalid security scan predicate status or schema")
    if predicate.get("archive") != {"name": archive.name, "sha256": digest(archive)}:
        raise ValueError("security scan predicate does not match bundle")
    if set(predicate.get("reports", {})) != set(REPORTS):
        raise ValueError("security scan predicate does not identify both reports")
    for name in REPORTS:
        if predicate["reports"][name] != {"sha256": digest(dist / name)}:
            raise ValueError(f"security scan report digest mismatch: {name}")
    build_record = predicate.get("scannerBuildEvidence", {})
    build_path = dist / "scanner-build-evidence.json"
    build_evidence = json.loads(build_path.read_text(encoding="utf-8"))
    if build_record != {
        "name": build_path.name, "sha256": digest(build_path), "status": build_evidence.get("status")
    } or build_evidence.get("status") not in ("verified", "unverified"):
        raise ValueError("scanner build evidence digest or status mismatch")
    if predicate["status"] == "complete":
        report = json.loads((dist / REPORTS[0]).read_text(encoding="utf-8"))
        exit_code = predicate.get("exitCode")
        if (report.get("complete") is not True or exit_code not in (0, 1)
                or not isinstance(report.get("policy"), dict)
                or report["policy"].get("passed") is not (exit_code == 0)):
            raise ValueError("complete scan status contradicts scanner report or exit code")
    print(f"Security scan evidence verified: {predicate['status']}.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--cli", type=Path, default=Path("node_modules/.bin/ai-primitives-hub"))
    parser.add_argument("--lockfile", type=Path, default=Path("package-lock.json"))
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    if args.verify:
        verify(args.archive, args.dist)
    else:
        scan(args.archive, args.dist, args.cli.resolve(), args.lockfile, args.timeout)


if __name__ == "__main__":
    main()
