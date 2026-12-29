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
        subprocess.run([
            shutil.which("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=4",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(cls.video),
        ], check=True, timeout=120)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _run(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=240, check=False,
        )

    def _metadata(self, out_dir):
        matches = list(Path(out_dir).rglob("metadata.json"))
        return matches[0], json.loads(matches[0].read_text(encoding="utf-8"))

    def test_local_no_asr_no_frames(self):
        out = self.root / "out-basic"
        completed = self._run(str(self.video), "--output-dir", str(out), "--asr", "none", "--no-frames")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        metadata_file, metadata = self._metadata(out)
        self.assertEqual(metadata["status"], "done")
        self.assertEqual(metadata["frames"]["status"], "skipped")
        self.assertTrue((metadata_file.parent / "multimodal_transcript.md").is_file())

    def test_local_subtitle_file_without_cloud(self):
        srt = self.root / "captions.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nhello world\n", encoding="utf-8")
        out = self.root / "out-subtitle"
        completed = self._run(
            str(self.video), "--output-dir", str(out), "--subtitle-file", str(srt),
            "--asr", "auto", "--no-frames",
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        metadata_file, metadata = self._metadata(out)
        self.assertEqual(metadata["asr"]["backend"], "local-subtitle-file")
        transcript = (metadata_file.parent / "transcript.txt").read_text(encoding="utf-8")
        self.assertIn("hello world", transcript)

    def test_keyframes_are_extracted_locally(self):
        out = self.root / "out-frames"
        completed = self._run(
            str(self.video), "--output-dir", str(out), "--asr", "none",
            "--frame-interval", "1.5", "--max-frames", "6",
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        metadata_file, metadata = self._metadata(out)
        self.assertEqual(metadata["status"], "done")
        self.assertEqual(metadata["frames"]["status"], "done")
        frames_file = metadata_file.parent / "frames.jsonl"
        self.assertTrue(frames_file.is_file())
        records = [json.loads(line) for line in frames_file.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(records)
        self.assertIn("quality", records[0])
        self.assertTrue((metadata_file.parent / "multimodal_transcript.md").is_file())


if __name__ == "__main__":
    unittest.main()
