import json
import tempfile
import unittest
from pathlib import Path

from scripts.workspace_manifest import build_manifest, compare_manifests


class WorkspaceManifestTest(unittest.TestCase):
    def test_manifest_is_stable_and_excludes_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("alpha")
            (root / "skip").mkdir()
            (root / "skip" / "b.txt").write_text("beta")
            first = build_manifest(root, {"skip"})
            second = build_manifest(root, {"skip"})
            self.assertEqual(first, second)
            self.assertEqual([x["path"] for x in first["files"]], ["a.txt"])

    def test_compare_tracks_content_after_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "old").mkdir()
            (root / "old" / "a.txt").write_text("alpha")
            before = build_manifest(root, set())
            (root / "new").mkdir()
            (root / "old" / "a.txt").rename(root / "new" / "a.txt")
            after = build_manifest(root, set())
            result = compare_manifests(before, after)
            self.assertTrue(result["content_preserved"])
            self.assertEqual(result["missing"], [])
            self.assertEqual(result["added"], [])

    def test_compare_detects_changed_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "a.txt"
            path.write_text("alpha")
            before = build_manifest(root, set())
            path.write_text("changed")
            after = build_manifest(root, set())
            result = compare_manifests(before, after)
            self.assertFalse(result["content_preserved"])
            self.assertEqual(len(result["missing"]), 1)
            self.assertEqual(len(result["added"]), 1)


if __name__ == "__main__":
    unittest.main()
