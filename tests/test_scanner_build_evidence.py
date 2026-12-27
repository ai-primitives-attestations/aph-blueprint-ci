"""Verify scanner build evidence against real and altered package inputs."""

import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("scanner_build", ROOT / "scripts/scanner-build-evidence.py")
scanner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(scanner)


class ScannerBuildEvidenceTest(unittest.TestCase):
    def test_installed_package_must_match_integrity_checked_tarball(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            package_dir = root / "node_modules/@ai-primitives-hub/cli"
            package_dir.mkdir(parents=True)
            (package_dir / "index.js").write_bytes(b"correct")
            output = io.BytesIO()
            with tarfile.open(fileobj=output, mode="w:gz") as archive:
                data = b"correct"
                member = tarfile.TarInfo("package/index.js")
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))
            tarball = output.getvalue()
            entry = {
                "version": "0.2.3",
                "resolved": "https://registry.npmjs.org/@ai-primitives-hub/cli/-/cli-0.2.3.tgz",
                "integrity": "sha512-" + base64.b64encode(hashlib.sha512(tarball).digest()).decode(),
            }
            with patch.object(scanner, "fetch", return_value=tarball):
                self.assertEqual(scanner.check_package(root, "cli", entry)["version"], "0.2.3")
                (package_dir / "index.js").write_bytes(b"altered")
                with self.assertRaisesRegex(ValueError, "differs from signed tarball"):
                    scanner.check_package(root, "cli", entry)

    def test_missing_evidence_is_explicit(self):
        with tempfile.TemporaryDirectory() as name:
            result = scanner.collect(Path(name), Path(name) / "missing-lock.json")
            self.assertEqual(result["status"], "unverified")
            self.assertEqual(result["stage"], "lockfile")

    @unittest.skipUnless(os.environ.get("APH_CLI"), "actual declared CLI not supplied")
    def test_actual_provenance_git_signature_and_wrong_identity(self):
        root = Path(os.environ["APH_CLI"]).absolute().parents[2]
        result = scanner.collect(root, root / "package-lock.json")
        self.assertEqual(result["status"], "verified", result)
        self.assertEqual(len(result["packages"]), 4)
        self.assertEqual(result["executable"]["packagePath"], "bin/ai-primitives-hub.js")
        self.assertTrue(result["git"]["signature"].startswith("-----BEGIN PGP SIGNATURE-----"))
        self.assertEqual(result["git"]["signingKeyFingerprint"], scanner.GITHUB_KEY)
        untrusted_executable = scanner.collect(root, root / "package-lock.json", Path("/usr/bin/env"))
        self.assertEqual(untrusted_executable["status"], "unverified")
        self.assertEqual(untrusted_executable["stage"], "scanner executable")
        npm_root = Path(subprocess.check_output(["npm", "root", "-g"], text=True).strip())
        verifier = (
            "const fs=require('fs');const s=require(process.argv[1]);"
            "s.verify(JSON.parse(fs.readFileSync(0,'utf8')),"
            "{certificateIdentityURI:process.argv[2],"
            "certificateIssuer:process.argv[3]}).then(()=>process.exit(0)).catch(()=>process.exit(1));"
        )
        bundle = result["packages"][0]["buildProvenance"]
        wrong = subprocess.run(
            ["node", "-e", verifier, str(npm_root / "npm/node_modules/sigstore"),
             "https://github.com/example/untrusted", scanner.OIDC_ISSUER],
            input=json.dumps(bundle), capture_output=True, text=True,
        )
        self.assertNotEqual(wrong.returncode, 0)
        signature = bundle["dsseEnvelope"]["signatures"][0]
        signature_bytes = bytearray(base64.b64decode(signature["sig"]))
        signature_bytes[-1] ^= 1
        signature["sig"] = base64.b64encode(signature_bytes).decode()
        altered = subprocess.run(
            ["node", "-e", verifier, str(npm_root / "npm/node_modules/sigstore"),
             scanner.WORKFLOW_IDENTITY, scanner.OIDC_ISSUER],
            input=json.dumps(bundle), capture_output=True, text=True,
        )
        self.assertNotEqual(altered.returncode, 0)


if __name__ == "__main__":
    unittest.main()
