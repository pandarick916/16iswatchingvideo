import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from vision.cache import (
    manifest_matches,
    read_result,
    result_path,
    source_fingerprint,
    write_manifest,
    write_result,
)


class CacheTests(unittest.TestCase):
    def test_result_roundtrip_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "result.json"
            write_result(path, {"clips": [1, 2], "text": "ok"})
            self.assertEqual(read_result(path), {"clips": [1, 2], "text": "ok"})
            path.write_text(path.read_text(encoding="utf-8").replace('"ok"', '"bad"'), encoding="utf-8")
            self.assertIsNone(read_result(path))

    def test_result_path_is_stable_for_same_identity(self):
        a = result_path(Path("cache"), {"b": 2, "a": 1})
        b = result_path(Path("other"), {"a": 1, "b": 2})
        self.assertEqual(a.name, b.name)
        self.assertNotEqual(a.name, result_path(Path("cache"), {"a": 1, "b": 3}).name)

    def test_source_fingerprint_changes_when_content_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "video.mp4"
            path.write_bytes(b"first-content")
            first = source_fingerprint(path)
            path.write_bytes(b"other-content")
            second = source_fingerprint(path)
            self.assertNotEqual(first["edge_sha256"], second["edge_sha256"])

    def test_manifest_matches_exact_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            write_manifest(path, {"schema": 1, "ok": True})
            self.assertTrue(manifest_matches(path, {"schema": 1, "ok": True}))
            self.assertFalse(manifest_matches(path, {"schema": 1, "ok": False}))
            self.assertFalse(manifest_matches(Path(tmp) / "missing.json", {"schema": 1}))


if __name__ == "__main__":
    unittest.main()
