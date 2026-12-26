import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile, ZipInfo

spec = importlib.util.spec_from_file_location("bundle_sbom", Path(__file__).parents[1] / "scripts/bundle-sbom.py")
sbom = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sbom)


class BundleSbomTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.archive = Path(temporary.name) / "bundle.zip"
        with ZipFile(self.archive, "w") as bundle:
            bundle.writestr("plugins/example-plugin/plugin.json", "{}")
            bundle.writestr("plugins/example-plugin/skills/check/SKILL.md", "# Skill")

    def test_exact_contents_and_modified_sbom(self):
        document = sbom.generate(self.archive)
        sbom.verify(self.archive, document)
        self.assertEqual(len(document["files"]), 2)
        changed = json.loads(json.dumps(document))
        changed["files"].pop()
        with self.assertRaisesRegex(ValueError, "files"):
            sbom.verify(self.archive, changed)
        changed = json.loads(json.dumps(document))
        changed["files"][0]["checksums"][1]["checksumValue"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "files"):
            sbom.verify(self.archive, changed)

    def test_modified_zip_rejected(self):
        document = sbom.generate(self.archive)
        with ZipFile(self.archive, "a") as bundle:
            bundle.writestr("unexpected.md", "extra")
        with self.assertRaisesRegex(ValueError, "SBOM does not match"):
            sbom.verify(self.archive, document)

    def test_unsafe_paths_and_symlinks_rejected(self):
        for name in ("../escape.md", "/absolute.md", "folder\\escape.md"):
            with self.subTest(name=name):
                with ZipFile(self.archive, "w") as bundle:
                    bundle.writestr(name, "unsafe")
                with self.assertRaisesRegex(ValueError, "Unsafe ZIP path"):
                    sbom.generate(self.archive)
        entry = ZipInfo("link")
        entry.external_attr = 0o120777 << 16
        with ZipFile(self.archive, "w") as bundle:
            bundle.writestr(entry, "target")
        with self.assertRaisesRegex(ValueError, "symlink"):
            sbom.generate(self.archive)


if __name__ == "__main__":
    unittest.main()
