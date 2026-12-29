import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from artifact_metadata import redact_error_text, sanitize_metadata_tree
from asr_config import load_saved_environment
from settings import config_dir, env_file


class MetadataAndConfigTests(unittest.TestCase):
    def test_error_redaction(self):
        value = "Authorization: Bearer abc123 https://cdn.example.com/v.mp4?token=secret"
        redacted = redact_error_text(value)
        self.assertNotIn("abc123", redacted)
        self.assertNotIn("token=secret", redacted)
        self.assertIn("https://cdn.example.com/v.mp4", redacted)

    def test_metadata_tree_removes_raw_dump_and_abs_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = {
                "raw_ytdlp_metadata": {"secret": True},
                "video": {"path": str(root / "sub" / "video.mp4")},
                "url": "https://example.com/file?sig=abc",
                "error": "api_key=abc123",
            }
            cleaned = sanitize_metadata_tree(data, artifact_root=root)
            self.assertNotIn("raw_ytdlp_metadata", cleaned)
            self.assertEqual(cleaned["video"]["path"], "sub/video.mp4")
            self.assertEqual(cleaned["url"], "https://example.com/file")
            self.assertNotIn("abc123", cleaned["error"])

    def test_config_dir_can_be_overridden(self):
        previous = os.environ.get("WATCH16_CONFIG_DIR")
        try:
            os.environ["WATCH16_CONFIG_DIR"] = r"D:\tmp\watch16"
            self.assertEqual(str(config_dir()), r"D:\tmp\watch16")
            self.assertEqual(env_file().name, "env")
        finally:
            if previous is None:
                os.environ.pop("WATCH16_CONFIG_DIR", None)
            else:
                os.environ["WATCH16_CONFIG_DIR"] = previous

    def test_saved_siliconflow_key_loads_without_executing_shell(self):
        previous = os.environ.pop("SILICONFLOW_API_KEY", None)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "env"
                path.write_text("export SILICONFLOW_API_KEY='test-key-value'\n", encoding="utf-8")
                load_saved_environment(path)
                self.assertEqual(os.environ.get("SILICONFLOW_API_KEY"), "test-key-value")
        finally:
            os.environ.pop("SILICONFLOW_API_KEY", None)
            if previous is not None:
                os.environ["SILICONFLOW_API_KEY"] = previous


if __name__ == "__main__":
    unittest.main()
