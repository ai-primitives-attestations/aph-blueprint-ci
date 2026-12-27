"""Exercise informational scan outcomes and evidence bindings."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/security-scan.py"


class SecurityScanTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="security-scan-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.archive = self.root / "collection.zip"
        self.dist = self.root / "dist"
        self.lockfile = self.root / "package-lock.json"
        self.lockfile.write_text('{"lockfileVersion":3}\n')
        with ZipFile(self.archive, "w") as archive:
            archive.writestr(
                "plugin/skills/example/SKILL.md",
                "---\nname: example\ndescription: Synthetic scan test.\n---\n"
                "Install pnpm using `npm i -g pnpm`.\n",
            )
        self.cli = self.root / "fake-cli"
        self.cli.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, pathlib, sys\n"
            "if '--version' in sys.argv:\n"
            " print('ai-primitives-hub fixture'); sys.exit(0)\n"
            "if os.environ.get('INCOMPLETE'):\n"
            " pathlib.Path(sys.argv[sys.argv.index('--report-json')+1]).write_text("
            "json.dumps({'complete': False, 'scanner': 'fixture'}))\n"
            " sys.exit(65)\n"
            "pathlib.Path(sys.argv[sys.argv.index('--report-json')+1]).write_text("
            "json.dumps({'complete': True, 'scanner': 'fixture', 'version': '1', "
            "'scanned_files': ['SKILL.md'], 'summary': {}, 'policy': {'passed': False}}))\n"
            "pathlib.Path(sys.argv[sys.argv.index('--report-markdown')+1]).write_text('# Findings\\n')\n"
            "sys.exit(1)\n"
        )
        self.cli.chmod(0o755)

    def run_scan(self, cli=None, extra_env=None):
        return subprocess.run(
            ["python3", str(SCRIPT), "--archive", str(self.archive), "--dist", str(self.dist),
             "--lockfile", str(self.lockfile), "--cli", str(cli or self.cli)],
            capture_output=True, text=True, env={**os.environ, **(extra_env or {})},
        )

    def verify(self):
        return subprocess.run(
            ["python3", str(SCRIPT), "--archive", str(self.archive), "--dist", str(self.dist), "--verify"],
            capture_output=True, text=True,
        )

    def predicate(self):
        return json.loads((self.dist / "security-scan-predicate.json").read_text())

    def test_findings_exit_one_is_complete_and_tampering_is_rejected(self):
        self.assertEqual(self.run_scan().returncode, 0)
        self.assertEqual(self.predicate()["status"], "complete")
        self.assertEqual(self.predicate()["exitCode"], 1)
        self.assertEqual(self.verify().returncode, 0)
        build_path = self.dist / "scanner-build-evidence.json"
        original_build = build_path.read_bytes()
        build_path.write_text('{"status":"verified"}\n')
        self.assertNotEqual(self.verify().returncode, 0)
        build_path.write_bytes(original_build)
        (self.dist / "security-scan.md").write_text("modified\n")
        self.assertNotEqual(self.verify().returncode, 0)

    def test_incomplete_and_missing_scanners_are_explicit_nonblocking_failures(self):
        self.assertEqual(self.run_scan(extra_env={"INCOMPLETE": "1"}).returncode, 0)
        self.assertEqual(self.predicate()["status"], "incomplete")
        self.assertIn("not a scanner-generated report", (self.dist / "security-scan.md").read_text())
        self.assertEqual(self.verify().returncode, 0)
        for path in self.dist.iterdir():
            path.unlink()
        self.assertEqual(self.run_scan(cli=self.root / "missing").returncode, 0)
        self.assertEqual(self.predicate()["status"], "failed")
        self.assertFalse(json.loads((self.dist / "security-scan.json").read_text())["scannerReportAvailable"])
        self.assertEqual(self.verify().returncode, 0)

    @unittest.skipUnless(os.environ.get("APH_CLI"), "actual declared CLI not supplied")
    def test_actual_scanner_reports_nested_skill_high_finding_without_blocking(self):
        self.assertEqual(self.run_scan(cli=Path(os.environ["APH_CLI"])).returncode, 0)
        predicate = self.predicate()
        report = json.loads((self.dist / "security-scan.json").read_text())
        self.assertEqual(predicate["status"], "complete")
        self.assertEqual(predicate["exitCode"], 1)
        self.assertGreater(report["summary"]["by_severity"]["HIGH"], 0)
        self.assertIn("plugin/skills/example/SKILL.md", report["scanned_files"])
        self.assertEqual(self.verify().returncode, 0)


if __name__ == "__main__":
    unittest.main()
