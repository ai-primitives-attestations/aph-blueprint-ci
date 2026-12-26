#!/usr/bin/env python3
"""Qualify synthetic TUF approval policy against two existing public releases."""

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import tempfile
from threading import Thread
import time

from securesystemslib.signer import CryptoSigner
from tuf.api.exceptions import (
    BadVersionNumberError,
    DownloadHTTPError,
    ExpiredMetadataError,
    LengthOrHashMismatchError,
    UnsignedMetadataError,
)
from tuf.api.metadata import MetaFile, Metadata, Root, Snapshot, TargetFile, Targets, Timestamp
from tuf.ngclient import Updater

REPOSITORY = "ai-primitives-attestations/aph-example-all-primitives"
WORKFLOW = "ai-primitives-attestations/aph-blueprint-ci/.github/workflows/reusable-collection.yml"
TARGET = "approval.json"
RELEASES = {
    "old": {
        "tag": "all-primitives-v1.0.2",
        "source_digest": "2850b6ec36bb3c8cc7b253e9d05273b9ef7f3983",
        "blueprint_digest": "867340d022bf9bf0ee60c9877b7b0d3b55e86c3e",
        "zip_sha256": "bb50e8e30e913296664cdfb83ecbca385f394d27516157c3fbfb72ee1f9f6809",
    },
    "new": {
        "tag": "all-primitives-v1.0.3",
        "source_digest": "8b640320bb3520b497dae5866b5d821835f02e2f",
        "blueprint_digest": "d0b159866afb98920166450cfacb6a6d75d45891",
        "zip_sha256": "24516b150b0884c090329a3e7277ab89d9a956979d1831a6a74e6ca81b873261",
    },
}
ASSETS = (
    "all-primitives.bundle.zip", "deployment-manifest.yml", "bundle.spdx.json",
    "toolchain.spdx.json", "provenance.sigstore.json", "sbom.sigstore.json",
)


class PolicyRejected(ValueError):
    """The authenticated policy does not authorize this operation."""


def command(*args: str) -> str:
    return subprocess.check_output(args, text=True)


def verify_existing_release(directory: Path, release: dict[str, str]) -> None:
    command("gh", "release", "verify", release["tag"], "--repo", REPOSITORY)
    archive = directory / ASSETS[0]
    if hashlib.sha256(archive.read_bytes()).hexdigest() != release["zip_sha256"]:
        raise ValueError("downloaded ZIP differs from the experiment's pinned subject")
    for asset in ASSETS:
        command("gh", "release", "verify-asset", release["tag"], str(directory / asset),
                "--repo", REPOSITORY)
    identity = (
        "--repo", REPOSITORY, "--signer-workflow", WORKFLOW,
        "--signer-digest", release["blueprint_digest"],
        "--source-digest", release["source_digest"], "--source-ref", "refs/heads/main",
        "--deny-self-hosted-runners",
    )
    for asset in ASSETS[:4]:
        command("gh", "attestation", "verify", str(directory / asset),
                "--bundle", str(directory / "provenance.sigstore.json"), *identity)
    verification = json.loads(command(
        "gh", "attestation", "verify", str(archive),
        "--bundle", str(directory / "sbom.sigstore.json"),
        "--predicate-type", "https://spdx.dev/Document/v2.3", "--format", "json",
        *identity,
    ))
    sbom = json.loads((directory / "bundle.spdx.json").read_bytes())
    if not verification or not all(
        item["verificationResult"]["statement"]["predicate"] == sbom
        for item in verification
    ):
        raise ValueError("signed SBOM predicate differs from the downloaded document")
    command("python3", str(Path(__file__).with_name("bundle-sbom.py")),
            "--archive", str(archive), "--output", str(directory / "bundle.spdx.json"),
            "--verify")


def signed(value, signer: CryptoSigner) -> bytes:
    metadata = Metadata(value)
    metadata.sign(signer)
    return metadata.to_bytes()


def root_bytes(signers: dict, expires: datetime) -> bytes:
    root = Root(expires=expires, consistent_snapshot=False)
    for role, signer in signers.items():
        root.add_key(signer.public_key, role)
    return signed(root, signers["root"])


def repository(signers: dict, revision: int, approved: list[dict],
               expires: datetime) -> dict[str, bytes]:
    return policy_repository(signers, revision, TARGET,
                             {"repository": REPOSITORY, "approved": approved}, expires)


def policy_repository(signers: dict, revision: int, target: str, policy: dict,
                      expires: datetime) -> dict[str, bytes]:
    policy_bytes = json.dumps(policy, sort_keys=True).encode()
    targets = Targets(version=revision, expires=expires)
    targets.targets[target] = TargetFile.from_data(target, policy_bytes, ["sha256"])
    targets_data = signed(targets, signers["targets"])
    snapshot = Snapshot(version=revision, expires=expires, meta={
        "targets.json": MetaFile.from_data(revision, targets_data, ["sha256"]),
    })
    snapshot_data = signed(snapshot, signers["snapshot"])
    timestamp = Timestamp(version=revision, expires=expires,
                          snapshot_meta=MetaFile.from_data(revision, snapshot_data, ["sha256"]))
    return {
        "/metadata/targets.json": targets_data,
        "/metadata/snapshot.json": snapshot_data,
        "/metadata/timestamp.json": signed(timestamp, signers["timestamp"]),
        f"/targets/{target}": policy_bytes,
    }


class PolicyServer:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.requests: Counter = Counter()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                owner.requests[self.path] += 1
                data = owner.files.get(self.path)
                self.send_response(404 if data is None else 200)
                self.end_headers()
                if data is not None:
                    self.wfile.write(data)

            def log_message(self, format: str, *args) -> None:
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = Thread(target=self.http.serve_forever)
        self.url = f"http://127.0.0.1:{self.http.server_port}/"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args) -> None:
        self.http.shutdown()
        self.thread.join()
        self.http.server_close()


def fetch_policy(state: Path, provisioned_root: bytes, root_sha256: str,
                 server: PolicyServer, minimum_policy_version: int = 1) -> dict:
    if hashlib.sha256(provisioned_root).hexdigest() != root_sha256:
        raise PolicyRejected("bootstrap fingerprint mismatch")
    metadata_dir = state / "metadata"
    target_dir = state / "targets"
    metadata_dir.mkdir(parents=True, exist_ok=True)
    target_dir.mkdir(exist_ok=True)
    updater = Updater(
        str(metadata_dir), server.url + "metadata/", str(target_dir),
        server.url + "targets/",
        bootstrap=None if (metadata_dir / "root.json").exists() else provisioned_root,
    )
    updater.refresh()
    targets = Metadata.from_file(str(metadata_dir / "targets.json"))
    if targets.signed.version < minimum_policy_version:
        raise PolicyRejected("policy below provisioned recovery floor")
    info = updater.get_targetinfo(TARGET)
    if info is None:
        raise PolicyRejected("required approval target is missing")
    policy = json.loads(Path(updater.download_target(info)).read_bytes())
    if (set(policy) != {"repository", "approved"}
            or policy["repository"] != REPOSITORY
            or not isinstance(policy["approved"], list)
            or any(item not in RELEASES.values() for item in policy["approved"])):
        raise PolicyRejected("invalid experiment approval policy")
    return policy


def authorize(policy: dict, candidate: dict, archive: bytes) -> None:
    if candidate not in policy["approved"]:
        raise PolicyRejected("release or blueprint digest is not currently approved")
    if hashlib.sha256(archive).hexdigest() != candidate["zip_sha256"]:
        raise PolicyRejected("candidate bytes do not match approved digest")


def qualify(old_dir: Path, new_dir: Path, output: Path) -> None:
    started = time.monotonic()
    started_at = datetime.now(timezone.utc).replace(microsecond=0)
    evidence = {"old": old_dir, "new": new_dir}
    for name, release in RELEASES.items():
        verify_existing_release(evidence[name], release)
    archives = {name: (path / ASSETS[0]).read_bytes() for name, path in evidence.items()}
    now = datetime.now(timezone.utc).replace(microsecond=0)
    signers = {role: CryptoSigner.generate_ed25519()
               for role in ("root", "targets", "snapshot", "timestamp")}
    root = root_bytes(signers, now + timedelta(days=30))
    root_hash = hashlib.sha256(root).hexdigest()
    old = repository(signers, 1, [RELEASES["old"]], now + timedelta(days=1))
    current = repository(signers, 2, [RELEASES["new"]], now + timedelta(days=1))
    withdrawn = repository(signers, 3, [], now + timedelta(days=1))
    rotated_signers = dict(signers)
    rotated_signers["targets"] = CryptoSigner.generate_ed25519()
    rotated_root = Metadata.from_bytes(root)
    rotated_root.signed.version = 2
    rotated_root.signed.revoke_key(signers["targets"].public_key.keyid, "targets")
    rotated_root.signed.add_key(rotated_signers["targets"].public_key, "targets")
    rotated_root.sign(signers["root"])
    rotated = repository(rotated_signers, 4, [RELEASES["new"]], now + timedelta(days=1))
    rotated["/metadata/2.root.json"] = rotated_root.to_bytes()
    retired = repository(signers, 5, [RELEASES["new"]], now + timedelta(days=1))
    retired["/metadata/2.root.json"] = rotated_root.to_bytes()
    outcomes = []

    def check(role: str, case: str, operation, error=None, outcome="accept") -> None:
        expected_errors = () if error is None else (error,)
        try:
            operation()
        except expected_errors as exception:
            detail = str(exception)
        else:
            if error is not None:
                raise AssertionError(f"{role}/{case}: expected {error.__name__}")
            detail = "operation completed"
        outcomes.append({"role": role, "case": case, "outcome": outcome, "detail": detail})
        print(f"{role}: {case}: {outcome}")

    with tempfile.TemporaryDirectory(prefix="aph-tuf-approval-") as temporary, PolicyServer() as server:
        base = Path(temporary)
        for role in ("server", "client"):
            state = base / role

            def fetch(files, cache=state, floor=1, bootstrap=root, fingerprint=root_hash):
                server.files = files
                return fetch_policy(cache, bootstrap, fingerprint, server, floor)

            def accept(files, name, cache=state, floor=1, candidate=None, archive=None):
                policy = fetch(files, cache, floor)
                authorize(policy, RELEASES[name] if candidate is None else candidate,
                          archives[name] if archive is None else archive)

            check(role, "initial-approved-old", lambda: accept(old, "old"))
            cached_policy = fetch(old)
            check(role, "updated-approved-new", lambda: accept(current, "new"))
            check(role, "authentic-old-after-update", lambda: accept(current, "old"),
                  PolicyRejected, "reject")
            wrong_pin = dict(RELEASES["new"], blueprint_digest=RELEASES["old"]["blueprint_digest"])
            check(role, "unapproved-blueprint-pin",
                  lambda: accept(current, "new", candidate=wrong_pin), PolicyRejected, "reject")
            altered_archive = bytes([archives["new"][0] ^ 1]) + archives["new"][1:]
            check(role, "modified-release-bytes",
                  lambda: accept(current, "new", archive=altered_archive), PolicyRejected, "reject")
            check(role, "retained-state-metadata-rollback", lambda: fetch(old),
                  BadVersionNumberError, "reject")
            altered = dict(current)
            target = altered[f"/targets/{TARGET}"]
            altered[f"/targets/{TARGET}"] = bytes([target[0] ^ 1]) + target[1:]
            check(role, "tampered-target", lambda: fetch(altered),
                  LengthOrHashMismatchError, "reject")
            expired = repository(signers, 3, [RELEASES["new"]], now - timedelta(seconds=1))
            check(role, "expired-timestamp", lambda: fetch(expired),
                  ExpiredMetadataError, "reject")
            check(role, "withdrawn-release", lambda: accept(withdrawn, "new"),
                  PolicyRejected, "reject")
            check(role, "fresh-client-stale-unexpired-policy",
                  lambda: accept(old, "old", base / f"{role}-fresh"), outcome="accept-gap")
            lost_state = base / f"{role}-lost"
            fetch(current, lost_state)
            lost_state.rename(base / f"{role}-inaccessible-cache")
            check(role, "lost-cache-stale-unexpired-policy",
                  lambda: accept(old, "old", lost_state), outcome="accept-gap")
            check(role, "cached-policy-before-expiry-after-withdrawal",
                  lambda: authorize(cached_policy, RELEASES["old"], archives["old"]),
                  outcome="accept-gap")
            check(role, "recovery-floor-rejects-stale",
                  lambda: accept(old, "old", base / f"{role}-recovery", floor=3),
                  PolicyRejected, "reject")
            check(role, "recovery-floor-observes-withdrawal",
                  lambda: accept(withdrawn, "new", base / f"{role}-recovery", floor=3),
                  PolicyRejected, "reject")
            check(role, "stale-recovery-floor",
                  lambda: accept(old, "old", base / f"{role}-stale-floor", floor=1),
                  outcome="accept-gap")
            check(role, "rotated-targets-key", lambda: accept(rotated, "new"))
            check(role, "recovery-floor-accepts-reapproved-new",
                  lambda: accept(rotated, "new", base / f"{role}-recovery", floor=4))
            cached_root = Metadata.from_file(str(state / "metadata/root.json"))
            if (cached_root.signed.version != 2
                    or cached_root.signed.roles["targets"].keyids
                    != [rotated_signers["targets"].public_key.keyid]):
                raise AssertionError("rotated targets authority was not persisted")
            check(role, "retired-targets-key", lambda: fetch(retired),
                  UnsignedMetadataError, "reject")
            check(role, "online-refresh-unavailable", lambda: fetch({}),
                  DownloadHTTPError, "reject")
            check(role, "incorrect-bootstrap-fingerprint",
                  lambda: fetch(current, base / f"{role}-bad-pin", fingerprint="0" * 64),
                  PolicyRejected, "reject")
            other_signers = {name: CryptoSigner.generate_ed25519() for name in signers}
            other_root = root_bytes(other_signers, now + timedelta(days=30))
            check(role, "wrong-trust-root",
                  lambda: fetch(current, base / f"{role}-wrong-root", bootstrap=other_root,
                                fingerprint=hashlib.sha256(other_root).hexdigest()),
                  UnsignedMetadataError, "reject")
        request_count = sum(server.requests.values())

    output.mkdir(parents=True, exist_ok=True)
    (output / "provisioned-root.json").write_bytes(root)
    (output / "provisioned-root.sha256").write_text(root_hash + "\n")
    (output / "recovery-floor.json").write_text(json.dumps({
        "minimum_policy_version": 3,
        "provisioning": "synthetic harness input, not an independently authenticated channel",
    }, indent=2) + "\n")
    for name, files in (("initial", old), ("current", current), ("withdrawn", withdrawn),
                        ("rotated", rotated), ("retired-key", retired)):
        for relative, data in files.items():
            path = output / "public-metadata" / name / relative.lstrip("/")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    report = {
        "experiment": "TUF approval policy for existing APH releases",
        "started_at": started_at.isoformat(),
        "duration_seconds": round(time.monotonic() - started, 3),
        "tuf_version": version("tuf"),
        "gh_version": command("gh", "--version").splitlines()[0],
        "root_sha256": root_hash,
        "verified_release_subjects": RELEASES,
        "existing_evidence": "Both releases: six native assets, four provenance subjects, signed SBOM and ZIP composition.",
        "metadata_http_requests": request_count,
        "counts": dict(Counter(item["outcome"] for item in outcomes)),
        "results": outcomes,
        "limitations": [
            "All publishers, role keys, consumers and recovery records share one host and administrator.",
            "Root fingerprints and recovery floors simulate separately authenticated provisioning; custody is not demonstrated.",
            "HTTP is loopback only; no public metadata hosting, independent service or network isolation is demonstrated.",
            "Fresh and state-lost clients can accept stale unexpired policy; a stale recovery floor does not fix this.",
            "Cached approval is not immediate revocation; strict refresh fails closed when metadata is unavailable.",
            "No collection install, updater integration, SLSA level, content safety or removal of installed content is demonstrated.",
            "The older release's original workflow failed after publication; this qualification does not relabel that run successful.",
            "Only targets-key rotation is tested, not root-key rotation or compromise recovery.",
        ],
    }
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    rows = "\n".join(f"| {item['role']} | {item['case']} | {item['outcome']} |"
                     for item in outcomes)
    (output / "summary.md").write_text(
        "# TUF approval-policy qualification\n\n"
        f"Existing release verification completed. {len(outcomes)} expected outcomes; "
        f"counts: `{report['counts']}`. Acceptance gaps are not security successes.\n\n"
        "| Consumer | Case | Outcome |\n| --- | --- | --- |\n" + rows + "\n\n"
        "## Limits\n\n" + "\n".join(f"- {item}" for item in report["limitations"]) + "\n"
    )
    print(f"{len(outcomes)} expected outcomes; report: {output / 'report.json'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-dir", required=True, type=Path)
    parser.add_argument("--new-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    qualify(args.old_dir.resolve(strict=True), args.new_dir.resolve(strict=True), args.output)


if __name__ == "__main__":
    main()
