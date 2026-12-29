import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from text_renderer import _nearby_speech, render_multimodal_transcript


class RendererTests(unittest.TestCase):
    def test_interval_note_includes_all_overlapping_speech(self):
        segments = [
            {"start_ms": 1000, "end_ms": 3000, "text": "first"},
            {"start_ms": 3000, "end_ms": 5000, "text": "second"},
            {"start_ms": 9000, "end_ms": 10000, "text": "later"},
        ]
        result = _nearby_speech(2000, segments, end_ms=4500)
        self.assertIn("first", result)
        self.assertIn("second", result)
        self.assertNotIn("later", result)

    def test_renderer_lists_gaps_and_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "post_caption.txt").write_text("hello title\nline", encoding="utf-8")
            (root / "transcript.txt").write_text("spoken text\n", encoding="utf-8")
            notes = root / "visual_notes.jsonl"
            notes.write_text(
                json.dumps(
                    {
                        "id": "kf-0001",
                        "timestamp_ms": 2000,
                        "end_ms": 5000,
                        "visible_facts": ["a screen"],
                        "screen_text": ["Click"],
                        "frame_path": "frames/a.jpg",
                    },
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )
            selection = root / "clip_selection.json"
            selection.write_text(
                json.dumps(
                    {
                        "method": "agent",
                        "clips": [{"start_ms": 2000, "end_ms": 5000, "reasons": ["demo"]}],
                        "warnings": ["coverage note"],
                    }
                ),
                encoding="utf-8",
            )
            result = {
                "platform": "local_file",
                "id": "x",
                "duration_seconds": 10,
                "post_caption_path": str(root / "post_caption.txt"),
            }
            destination = render_multimodal_transcript(
                result,
                root,
                asr_result={"status": "done", "backend": "faster-whisper", "transcript_path": str(root / "transcript.txt")},
                vision_result={
                    "status": "done",
                    "mode": "agent-clips",
                    "visual_notes_path": str(notes),
                    "clip_selection_path": str(selection),
                    "warnings": ["coverage note"],
                },
            )
            text = destination.read_text(encoding="utf-8")
            self.assertIn("hello title", text)
            self.assertIn("spoken text", text)
            self.assertIn("未送入视觉模型的区间", text)
            self.assertIn("coverage note", text)
            self.assertIn("Click", text)


if __name__ == "__main__":
    unittest.main()
