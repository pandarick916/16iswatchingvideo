import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "download_video.py"
sys.path.insert(0, str(ROOT / "scripts"))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg/ffprobe required")
class LocalEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.video = cls.root / "sample.mp4"
        subprocess.run(
            [
                shutil.which("ffmpeg"),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=320x180:rate=10:duration=4",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=4",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(cls.video),
            ],
            check=True,
            timeout=120,
        )

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _run(self, *args):
        combined = [sys.executable, str(SCRIPT), *args]
        return subprocess.run(
            combined,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=240,
            check=False,
        )

    def _outputs(self, out_dir):
        return list(Path(out_dir).rglob("metadata.json"))

    def test_local_no_asr_no_vision(self):
        out = self.root / "out-basic"
        completed = self._run(str(self.video), "--output-dir", str(out), "--asr", "none", "--vision", "none")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        metadata_file = self._outputs(out)[0]
        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
        self.assertEqual(metadata["status"], "done")
        self.assertTrue((metadata_file.parent / "multimodal_transcript.md").is_file())

    def test_local_subtitle_file_is_used_without_cloud_key(self):
        srt = self.root / "captions.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nhello world\n", encoding="utf-8")
        out = self.root / "out-subtitle"
        completed = self._run(
            str(self.video), "--output-dir", str(out), "--subtitle-file", str(srt), "--asr", "auto", "--vision", "none"
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        metadata_file = self._outputs(out)[0]
        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
        self.assertEqual(metadata["asr"]["backend"], "local-subtitle-file")
        transcript = (metadata_file.parent / "transcript.txt").read_text(encoding="utf-8")
        self.assertIn("hello world", transcript)

    def test_keyframe_plan_only_stops_before_cloud(self):
        out = self.root / "out-plan"
        completed = self._run(
            str(self.video),
            "--output-dir",
            str(out),
            "--asr",
            "none",
            "--vision",
            "doubao",
            "--vision-mode",
            "keyframes",
            "--vision-plan-only",
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        metadata_file = self._outputs(out)[0]
        folder = metadata_file.parent
        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
        self.assertEqual(metadata["status"], "planned")
        self.assertTrue((folder / "frames.jsonl").is_file())
        plan = json.loads((folder / "vision_plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan["cloud_upload"]["status"], "planned")
        first_frame = json.loads((folder / "frames.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertIn("quality", first_frame)


if __name__ == "__main__":
    unittest.main()
