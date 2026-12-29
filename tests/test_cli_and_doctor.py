import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from download_video import build_parser
from doctor import environment_report


class CliAndDoctorTests(unittest.TestCase):
    def test_parser_defaults_and_new_flags(self):
        args = build_parser().parse_args(["https://example.com/v"])
        self.assertIsNone(args.asr_model)
        self.assertIsNone(args.subtitle_file)
        self.assertFalse(args.confirm_public_upload)
        self.assertEqual(args.asr, "auto")
        self.assertEqual(args.vision, "auto")
        args = build_parser().parse_args(
            ["x.mp4", "--asr", "faster-whisper", "--confirm-public-upload", "--doctor"]
        )
        self.assertTrue(args.doctor)
        self.assertEqual(args.asr, "faster-whisper")

    def test_doctor_report_has_required_shape(self):
        report = environment_report()
        self.assertEqual(report["app"], "16iswatchingvideo")
        self.assertIn("ready_for_core_workflow", report)
        self.assertIn("ffmpeg", report["commands"])
        self.assertIn("SILICONFLOW_API_KEY", report["credentials_present"])
        self.assertNotIn("sk-", json.dumps(report))

    def test_cli_doctor_exit_code_is_explainable(self):
        completed = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "download_video.py"), "--doctor"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        self.assertIn(completed.returncode, (0, 1))
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["app"], "16iswatchingvideo")


if __name__ == "__main__":
    unittest.main()
