import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from asr import _normalize_words, _resolve_model, _write_normalized_segments


class AsrTests(unittest.TestCase):
    def test_local_model_defaults(self):
        self.assertEqual(_resolve_model("faster-whisper", None), "small")
        self.assertEqual(_resolve_model("faster-whisper", "medium"), "medium")
        self.assertEqual(_resolve_model("whisper", None), "base")
        self.assertEqual(_resolve_model("whisper", "auto"), "base")

    def test_word_normalization(self):
        words = _normalize_words([
            {"word": " hello", "start": 0.02, "end": 0.5, "probability": 0.91234},
            {"word": " ", "start": 0.5, "end": 0.51, "probability": 0.2},
        ])
        self.assertEqual(words, [{"word": "hello", "start_ms": 20, "end_ms": 500, "probability": 0.9123}])
        self.assertEqual(_normalize_words(None), [])

    def test_normalized_segments_keep_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw.json"
            raw.write_text(json.dumps({
                "segments": [{
                    "start": 0.02, "end": 0.82, "text": "你好",
                    "words": [
                        {"word": "你", "start": 0.02, "end": 0.3, "probability": 0.9},
                        {"word": "好", "start": 0.3, "end": 0.8, "probability": 0.88},
                    ],
                }],
            }, ensure_ascii=False), encoding="utf-8")
            transcript = root / "transcript.txt"
            transcript.write_text("你好\n", encoding="utf-8")
            segments = root / "segments.jsonl"
            _write_normalized_segments(raw, transcript, segments, "faster-whisper")
            record = json.loads(segments.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(record["start_ms"], 20)
            self.assertEqual(record["timestamp_precision"], "segment")
            self.assertEqual(record["words"][0]["word"], "你")


if __name__ == "__main__":
    unittest.main()
