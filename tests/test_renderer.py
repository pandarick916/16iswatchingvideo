import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from text_renderer import render_multimodal_transcript


class RendererTests(unittest.TestCase):
    def test_local_renderer_lists_transcript_and_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "post_caption.txt").write_text("hello title\nline", encoding="utf-8")
            (root / "transcript.txt").write_text("spoken text\n", encoding="utf-8")
            frames = root / "frames.jsonl"
            frames.write_text(json.dumps({
                "id": "kf-0001", "timestamp_ms": 2000,
                "path": "frames/kf-0001-0000002000.jpg", "sampling_reason": "interval",
                "quality": {"score": 0.987},
            }) + "\n", encoding="utf-8")
            result = {"platform": "local_file", "id": "x", "duration_seconds": 10,
                      "post_caption_path": str(root / "post_caption.txt")}
            destination = render_multimodal_transcript(
                result, root,
                asr_result={"status": "done", "backend": "faster-whisper", "transcript_path": str(root / "transcript.txt")},
                frames_result={"status": "done", "frame_count": 1, "frames_path": str(frames)},
            )
            text = destination.read_text(encoding="utf-8")
            self.assertIn("hello title", text)
            self.assertIn("spoken text", text)
            self.assertIn("## 关键帧", text)
            self.assertIn("frames/kf-0001-0000002000.jpg", text)
            self.assertIn("0.987", text)
            self.assertIn("本地", text)

    def test_local_renderer_reports_frame_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = {"platform": "local_file", "id": "x", "duration_seconds": 4}
            destination = render_multimodal_transcript(
                result, root,
                asr_result={"status": "failed", "backend": "faster-whisper", "error": "boom"},
                frames_result={"status": "failed", "error": "frame boom"},
            )
            text = destination.read_text(encoding="utf-8")
            self.assertIn("## 信息缺口", text)
            self.assertIn("ASR：boom", text)
            self.assertIn("关键帧：frame boom", text)


if __name__ == "__main__":
    unittest.main()
