#!/usr/bin/env python3
"""Exercise the real Node updater and Python-TUF reader with synthetic policy."""

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("approval_fixture", ROOT / "scripts/tuf-approval.py")
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

CHECKER = Path(os.environ.get("BLUEPRINT_CHECKER", ROOT / "scripts/check-blueprint.mjs")).resolve()
TARGET = "blueprint-approval.json"
OLD = {"tagName": "v0.2.3", "sha": fixture.RELEASES["old"]["blueprint_digest"]}
NEW = {"tagName": "v0.2.4", "sha": fixture.RELEASES["new"]["blueprint_digest"]}
WORKFLOW = (
    "jobs:\n  blueprint:\n"
    "    uses: ai-primitives-attestations/aph-blueprint-ci/"
    f".github/workflows/reusable-collection.yml@{OLD['sha']}\n"
    f"    with:\n      blueprint-ref: {OLD['sha']}\n      publish: false\n"
)
GAPS = []


class TufUpdaterIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="tuf-updater-")
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.workflow = self.directory / "workflow.yml"
        self.workflow.write_text(WORKFLOW)
        self.log = self.directory / "gh-calls.jsonl"
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.signers = {role: fixture.CryptoSigner.generate_ed25519()
                        for role in ("root", "targets", "snapshot", "timestamp")}
        self.root = self.directory / "root.json"
        self.root.write_bytes(fixture.root_bytes(self.signers, self.now + timedelta(days=30)))
        self.fingerprint = hashlib.sha256(self.root.read_bytes()).hexdigest()
        self.server = fixture.PolicyServer()
        self.server.__enter__()
        self.addCleanup(self.server.__exit__)
        gh = self.directory / "gh"
        gh.write_text("""#!/usr/bin/env node
const fs = require('node:fs');
fs.appendFileSync(process.env.GH_CALL_LOG, JSON.stringify(process.argv.slice(2)) + '\\n');
if (process.env.GH_FIXTURE_DELAY) Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, Number(process.env.GH_FIXTURE_DELAY));
if (process.env.GH_FIXTURE_FAIL) process.exit(1);
if (process.argv[2] === 'release') {
  console.log(JSON.stringify({tagName:process.env.GH_FIXTURE_TAG,isDraft:process.env.GH_FIXTURE_DRAFT === '1',isPrerelease:false}));
} else {
  console.log(JSON.stringify({sha:process.env.GH_FIXTURE_SHA}));
}
""")
        gh.chmod(0o755)
        self.env = {
            **os.environ, "PATH": str(self.directory) + os.pathsep + os.environ["PATH"],
            "GH_CALL_LOG": str(self.log), "GH_FIXTURE_TAG": NEW["tagName"],
            "GH_FIXTURE_SHA": NEW["sha"], "PYTHONDONTWRITEBYTECODE": "1",
        }
        self.old = self.publish(1, OLD)
        self.current = self.publish(2, NEW)

    def publish(self, revision: int, release, *, expires=None, overrides=None,
                signers=None) -> dict[str, bytes]:
        policy = {
            "schemaVersion": 1, "repository": "ai-primitives-attestations/aph-blueprint-ci",
            "workflow": ".github/workflows/reusable-collection.yml", "release": release,
        }
        if overrides:
            policy.update(overrides)
        return fixture.policy_repository(
            self.signers if signers is None else signers, revision, TARGET, policy,
            self.now + timedelta(days=1) if expires is None else expires,
        )

    def run_checker(self, files: dict[str, bytes], *, update=True, cache="cache",
                    floor=2, fingerprint=None, root=None, env=None, url=None):
        self.server.files = files
        args = [
            "node", str(CHECKER), "--workflow", str(self.workflow),
            "--tuf-url", self.server.url if url is None else url,
            "--tuf-root", str(self.root if root is None else root),
            "--tuf-root-sha256", self.fingerprint if fingerprint is None else fingerprint,
            "--tuf-min-policy-version", str(floor),
            "--tuf-cache", str(self.directory / cache), "--tuf-python", sys.executable,
        ]
        if update:
            args.append("--update")
        return subprocess.run(args, env=self.env if env is None else env,
                              capture_output=True, text=True, timeout=45)

    def assert_rejected(self, files, expected: str, **kwargs) -> None:
        before = self.workflow.read_bytes()
        calls = self.log.read_bytes() if self.log.exists() else b""
        result = self.run_checker(files, **kwargs)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(expected, result.stderr)
        self.assertEqual(self.workflow.read_bytes(), before)
        self.assertEqual(self.log.read_bytes() if self.log.exists() else b"", calls,
                         "Policy rejection must not invoke GitHub or fall back to latest")

    def test_check_then_update_only_two_pins_and_withdrawal(self) -> None:
        result = self.run_checker(self.current, update=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("TUF-approved release", result.stdout)
        self.assertEqual(self.workflow.read_text(), WORKFLOW)
        result = self.run_checker(self.current)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.workflow.read_text(), WORKFLOW.replace(OLD["sha"], NEW["sha"]))
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(len(calls), 4)
        self.assertTrue(all(call[2] == NEW["tagName"] for call in calls if call[0] == "release"))
        self.assert_rejected(self.publish(3, None), "approval has been withdrawn")

    def test_retained_rollback_and_recovery_floor_after_cache_loss(self) -> None:
        result = self.run_checker(self.current)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_rejected(self.old, "BadVersionNumberError")
        (self.directory / "cache").rename(self.directory / "inaccessible-cache")
        self.assert_rejected(self.old, "below the provisioned recovery floor")
        result = self.run_checker(self.current)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_insufficient_floor_on_fresh_cache_is_a_known_gap(self) -> None:
        self.env.update(GH_FIXTURE_TAG=OLD["tagName"], GH_FIXTURE_SHA=OLD["sha"])
        self.workflow.write_text(WORKFLOW.replace(OLD["sha"], NEW["sha"]))
        result = self.run_checker(self.old, floor=1)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.workflow.read_text(), WORKFLOW)
        GAPS.append("Fresh cache plus stale floor accepts stale unexpired policy and can downgrade pins.")

    def test_tampered_target_and_expired_timestamp(self) -> None:
        altered = dict(self.current)
        target = altered[f"/targets/{TARGET}"]
        altered[f"/targets/{TARGET}"] = bytes([target[0] ^ 1]) + target[1:]
        self.assert_rejected(altered, "LengthOrHashMismatchError", cache="tampered")
        expired = self.publish(3, NEW, expires=self.now - timedelta(seconds=1))
        self.assert_rejected(expired, "ExpiredMetadataError", cache="expired")

    def test_wrong_fingerprint_and_unrelated_root(self) -> None:
        self.assert_rejected(self.current, "root fingerprint mismatch", fingerprint="0" * 64)
        signers = {role: fixture.CryptoSigner.generate_ed25519() for role in self.signers}
        root = self.directory / "unrelated-root.json"
        root.write_bytes(fixture.root_bytes(signers, self.now + timedelta(days=30)))
        self.assert_rejected(self.current, "UnsignedMetadataError", root=root,
                             fingerprint=hashlib.sha256(root.read_bytes()).hexdigest())

    def test_outage_does_not_reuse_cached_policy_or_call_latest(self) -> None:
        result = self.run_checker(self.current, update=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_rejected({}, "DownloadHTTPError")

    def test_invalid_signed_policy_scope_and_identity(self) -> None:
        cases = [
            ({"repository": "other/repository"}, "schema or scope"),
            ({"workflow": ".github/workflows/other.yml"}, "schema or scope"),
            ({"schemaVersion": True}, "schema or scope"),
            ({"unknown": "value"}, "schema or scope"),
            ({"release": {"tagName": "--malicious", "sha": NEW["sha"]}}, "release identity"),
            ({"release": {"tagName": NEW["tagName"], "sha": "not-a-sha"}}, "release identity"),
        ]
        for index, (overrides, expected) in enumerate(cases):
            with self.subTest(overrides=overrides):
                self.assert_rejected(self.publish(2, NEW, overrides=overrides),
                                     expected, cache=f"schema-{index}")

    def test_tag_substitution_and_github_failure_do_not_write(self) -> None:
        for changed in (
            {"GH_FIXTURE_SHA": OLD["sha"]},
            {"GH_FIXTURE_TAG": OLD["tagName"]},
            {"GH_FIXTURE_DRAFT": "1"},
            {"GH_FIXTURE_FAIL": "1"},
        ):
            with self.subTest(changed=changed):
                result = self.run_checker(self.current, env={**self.env, **changed})
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.workflow.read_text(), WORKFLOW)
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertTrue(all(call[2] == NEW["tagName"] for call in calls if call[0] == "release"))

    def test_expiry_during_github_lookup_prevents_write(self) -> None:
        policy = self.publish(2, NEW, expires=datetime.now(timezone.utc) + timedelta(seconds=6))
        result = self.run_checker(policy, env={**self.env, "GH_FIXTURE_DELAY": "4000"})
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("approval expired during the check", result.stderr)
        self.assertEqual(self.workflow.read_text(), WORKFLOW)

    def test_missing_required_target_does_not_call_github(self) -> None:
        files = fixture.policy_repository(self.signers, 2, "unrelated.json",
                                         {"unrelated": True}, self.now + timedelta(days=1))
        self.assert_rejected(files, "Required blueprint approval target is missing")

    def test_cache_authority_cannot_be_silently_rebound(self) -> None:
        result = self.run_checker(self.current, update=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_rejected(self.current, "different provisioned authority",
                             url="https://different-authority.invalid/")
        unbound = self.directory / "unbound"
        unbound.mkdir()
        (unbound / "root.json").write_bytes(self.root.read_bytes())
        self.assert_rejected(self.current, "unbound nonempty TUF cache", cache="unbound")

    def test_rotated_targets_key_and_retired_key(self) -> None:
        result = self.run_checker(self.current, update=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        rotated_signers = dict(self.signers)
        rotated_signers["targets"] = fixture.CryptoSigner.generate_ed25519()
        root = fixture.Metadata.from_bytes(self.root.read_bytes())
        root.signed.version = 2
        root.signed.revoke_key(self.signers["targets"].public_key.keyid, "targets")
        root.signed.add_key(rotated_signers["targets"].public_key, "targets")
        root.sign(self.signers["root"])
        rotated = self.publish(3, NEW, signers=rotated_signers)
        rotated["/metadata/2.root.json"] = root.to_bytes()
        result = self.run_checker(rotated)
        self.assertEqual(result.returncode, 0, result.stderr)
        retired = self.publish(4, NEW)
        retired["/metadata/2.root.json"] = root.to_bytes()
        self.assert_rejected(retired, "UnsignedMetadataError")

    def test_transport_and_provisioning_inputs_fail_without_github(self) -> None:
        for index, url in enumerate(("http://non-loopback.invalid/", "https://user:secret@example.invalid/",
                                     self.server.url + "?token=synthetic")):
            with self.subTest(url=url):
                self.assert_rejected(self.current, "without credentials or query",
                                     url=url, cache=f"url-{index}")
        self.assert_rejected(self.current, "positive integer", floor=0)

    @unittest.skipUnless(os.environ.get("TUF_LIVE_GITHUB") == "1", "Explicit live GitHub check not enabled")
    def test_live_approved_release_uses_real_github_and_updates_disposable_workflow(self) -> None:
        source = subprocess.check_output([
            "gh", "api",
            "repos/ai-primitives-attestations/aph-example-all-primitives/contents/"
            ".github/workflows/collection-ci.yml?ref=74bdf0566f95c15286dc27ad9b9042c0ac36f7b0",
            "-H", "Accept: application/vnd.github.raw+json",
        ], text=True, timeout=45)
        self.assertEqual(source.count(NEW["sha"]), 2)
        self.workflow.write_text(source.replace(NEW["sha"], OLD["sha"]))
        result = self.run_checker(self.current, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.workflow.read_text(), source)
        self.assertFalse(self.log.exists())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--fixtures", type=Path)
    args = parser.parse_args()
    if args.fixtures:
        args.fixtures.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        signers = {role: fixture.CryptoSigner.generate_ed25519()
                   for role in ("root", "targets", "snapshot", "timestamp")}
        root = fixture.root_bytes(signers, now + timedelta(days=30))
        (args.fixtures / "root.json").write_bytes(root)
        (args.fixtures / "root.sha256").write_text(hashlib.sha256(root).hexdigest() + "\n")
        policy = {
            "schemaVersion": 1, "repository": "ai-primitives-attestations/aph-blueprint-ci",
            "workflow": ".github/workflows/reusable-collection.yml", "release": NEW,
        }
        for relative, data in fixture.policy_repository(
            signers, 2, TARGET, policy, now + timedelta(days=1),
        ).items():
            path = args.fixtures / "current" / relative.lstrip("/")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TufUpdaterIntegration)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps({
            "successful": result.wasSuccessful(), "tests": result.testsRun,
            "failures": len(result.failures), "errors": len(result.errors),
            "skipped": len(result.skipped), "known_acceptance_gaps": GAPS,
            "live_github": os.environ.get("TUF_LIVE_GITHUB") == "1",
            "live_workflow_source": "aph-example-all-primitives@74bdf0566f95c15286dc27ad9b9042c0ac36f7b0",
            "scope": "Real updater on disposable workflows; synthetic same-host policy and provisioning.",
        }, indent=2) + "\n")
    raise SystemExit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
