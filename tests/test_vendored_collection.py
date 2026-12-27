"""Qualify discovery and pinned-submodule packaging with the declared APH CLI."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures/vendor-source/skills/synthetic"


class VendoredCollection(unittest.TestCase):
    def run_command(self, *args, cwd=None, check=True):
        return subprocess.run(args, cwd=self.wrapper if cwd is None else cwd,
                              env=self.env, check=check, text=True, capture_output=True)

    def commit(self, directory):
        self.run_command("git", "add", ".", cwd=directory)
        self.run_command("git", "-c", "user.name=Synthetic Fixture",
                         "-c", "user.email=fixture@example.invalid",
                         "commit", "-qm", "Synthetic fixture\n\nCo-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>",
                         cwd=directory)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="vendored-collection-")
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.upstream = self.directory / "source"
        self.wrapper = self.directory / "wrapper"
        self.upstream.mkdir()
        self.wrapper.mkdir()
        self.env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": "/dev/null", "PYTHONDONTWRITEBYTECODE": "1"}
        self.cli = Path(os.environ["APH_CLI"]).resolve(strict=True)
        self.run_command("git", "init", "-q", cwd=self.upstream)
        shutil.copytree(FIXTURE, self.upstream / "skills/synthetic")
        shutil.copyfile(ROOT / "LICENSE", self.upstream / "LICENSE")
        (self.upstream / "unselected.md").write_text("Unselected synthetic source\n")
        self.commit(self.upstream)
        self.source_commit = self.run_command("git", "rev-parse", "HEAD", cwd=self.upstream).stdout.strip()
        self.run_command("git", "init", "-q")
        self.run_command("git", "remote", "add", "origin",
                         "https://github.com/ai-primitives-attestations/aph-example-all-primitives.git")
        (self.wrapper / ".gitignore").write_text("node_modules/\nout/\n")
        (self.wrapper / "package.json").write_text(
            '{"name":"synthetic-wrapper","version":"1.0.0","license":"MIT"}\n')
        shutil.copyfile(ROOT / "LICENSE", self.wrapper / "LICENSE")
        (self.wrapper / "collections").mkdir()
        (self.wrapper / "prompts").mkdir()
        (self.wrapper / "prompts/native.prompt.md").write_text("# Synthetic native prompt\n")
        (self.wrapper / "collections/native.collection.yml").write_text(
            "id: native\nname: Synthetic Native\ndescription: Synthetic native fixture.\n"
            "items:\n  - path: prompts/native.prompt.md\n    kind: prompt\n")
        (self.wrapper / "collections/wrapper.collection.yml").write_text(
            "id: wrapped-id\nname: Synthetic Wrapper\ndescription: Synthetic gitlink fixture.\n"
            "items:\n  - path: vendor/source/skills/synthetic/SKILL.md\n    kind: skill\n")
        self.run_command("git", "-c", "protocol.file.allow=always", "submodule", "add",
                         str(self.upstream), "vendor/source")
        self.commit(self.wrapper)
        self.install_cli_link(self.wrapper)

    def install_cli_link(self, directory):
        (directory / "node_modules/.bin").mkdir(parents=True)
        (directory / "node_modules/.bin/ai-primitives-hub").symlink_to(self.cli)
        (directory / "out").mkdir()

    def build(self, directory=None, check=True):
        return self.run_command(
            str(self.cli), "bundle", "build", "--collection-file", "collections/wrapper.collection.yml",
            "--version", "1.2.3", "--repo-slug", "ai-primitives-attestations-synthetic-wrapper",
            "--out-dir", "out/dist", "-o", "json", cwd=directory, check=check,
        )

    def verify_archive(self, build):
        data = json.loads(build.stdout)["data"]
        self.assertEqual(data["collectionId"], "wrapped-id")
        with ZipFile(data["zipAsset"]) as archive:
            for relative in ("SKILL.md", "references/checklist.md", "LICENSE"):
                actual = archive.read(f"vendor/source/skills/synthetic/{relative}")
                self.assertEqual(actual, (FIXTURE / relative).read_bytes())
            self.assertFalse(any(name.endswith("unselected.md") for name in archive.namelist()))
        return data

    def test_discover_all_and_package_exact_gitlink_resources(self):
        discovery = self.run_command("node", str(ROOT / "scripts/discover-collections.mjs"), check=False)
        self.assertEqual(discovery.returncode, 0, discovery.stdout + discovery.stderr)
        self.assertEqual(json.loads(discovery.stdout), {"include": [
            {"file": "collections/native.collection.yml", "id": "native", "suffix": "-native"},
            {"file": "collections/wrapper.collection.yml", "id": "wrapped-id", "suffix": "-wrapped-id"},
        ]})
        build = self.build()
        self.verify_archive(build)
        (self.wrapper / "out/build.json").write_text(build.stdout)
        self.run_command("python3", str(ROOT / "scripts/inventory.py"),
                         "--dist", "out/dist", "--collection", "collections/wrapper.collection.yml",
                         "--collection-id", "wrapped-id", "--build-metadata", "out/build.json",
                         "--version", "1.2.3", "--report", "out/evidence.json")
        evidence = json.loads((self.wrapper / "out/evidence.json").read_bytes())
        self.assertEqual(evidence["collection_id"], "wrapped-id")
        data = json.loads(build.stdout)
        data["data"]["collectionId"] = "different-id"
        (self.wrapper / "out/build.json").write_text(json.dumps(data))
        rejected = self.run_command("python3", str(ROOT / "scripts/inventory.py"),
                                    "--dist", "out/dist", "--collection", "collections/wrapper.collection.yml",
                                    "--collection-id", "wrapped-id", "--build-metadata", "out/build.json",
                                    "--version", "1.2.3", "--report", "out/rejected.json", check=False)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertFalse((self.wrapper / "out/rejected.json").exists())

    def test_mismatched_checkout_rejects_discovery_and_build_uses_original_pin(self):
        checkout = self.wrapper / "vendor/source"
        (checkout / "skills/synthetic/references/checklist.md").write_text("Changed synthetic source\n")
        self.commit(checkout)
        self.assertNotEqual(self.run_command("git", "rev-parse", "HEAD", cwd=checkout).stdout.strip(),
                            self.source_commit)
        discovery = self.run_command("node", str(ROOT / "scripts/discover-collections.mjs"), check=False)
        self.assertNotEqual(discovery.returncode, 0)
        self.assertIn("committed gitlinks", discovery.stderr)
        self.verify_archive(self.build())

    def test_missing_submodule_rejects_discovery_and_packaging(self):
        fresh = self.directory / "fresh"
        self.run_command("git", "clone", "-q", "--no-local", str(self.wrapper), str(fresh))
        self.run_command("git", "remote", "set-url", "origin",
                         "https://github.com/ai-primitives-attestations/aph-example-all-primitives.git",
                         cwd=fresh)
        self.install_cli_link(fresh)
        discovery = self.run_command("node", str(ROOT / "scripts/discover-collections.mjs"),
                                     cwd=fresh, check=False)
        self.assertNotEqual(discovery.returncode, 0)
        self.assertIn("committed gitlinks", discovery.stderr)
        build = self.build(fresh, check=False)
        self.assertNotEqual(build.returncode, 0)
        self.assertIn("submodule", (build.stdout + build.stderr).lower())


if __name__ == "__main__":
    unittest.main()
