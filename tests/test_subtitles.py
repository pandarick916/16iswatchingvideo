import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from subtitles import import_subtitle_file, normalize_ass, normalize_timed_text


class SubtitleTests(unittest.TestCase):
    def test_srt_with_html_entities_and_tags(self):
        content = (
            "1\n00:00:01,000 --> 00:00:02,500\n<v Speaker>Tom &amp; Jerry</v>\n\n"
            "2\n00:00:03,000 --> 00:00:04,000\nline two\n"
        )
        records = normalize_timed_text(content)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["text"], "Tom & Jerry")
        self.assertAlmostEqual(records[0]["start"], 1.0)
        self.assertAlmostEqual(records[0]["end"], 2.5)

    def test_vtt_short_timestamps(self):
        content = "WEBVTT\n\n00:01.000 --> 00:02.000\nhello\n"
        records = normalize_timed_text(content)
        self.assertEqual(records[0]["text"], "hello")
        self.assertAlmostEqual(records[0]["start"], 1.0)

    def test_ass_events(self):
        content = """[Script Info]
Title: x
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:01.20,0:00:03.40,Default,,0,0,0,,{\\b1}Hello\\Nworld
"""
        records = normalize_ass(content)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["text"], "Hello world")
        self.assertAlmostEqual(records[0]["start"], 1.2)
        self.assertAlmostEqual(records[0]["end"], 3.4)

    def test_import_subtitle_file_writes_normalized_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subtitle = root / "captions.srt"
            subtitle.write_text("1\n00:00:00,000 --> 00:00:01,000\nhello\n", encoding="utf-8")
            result = import_subtitle_file(subtitle, root)
            self.assertEqual(result["status"], "done")
            self.assertEqual(result["backend"], "local-subtitle-file")
            payload = json.loads((root / "local_subtitles.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["segments"][0]["text"], "hello")

    def test_import_rejects_empty_or_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad = root / "empty.srt"
            bad.write_text("not a subtitle", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                import_subtitle_file(bad, root)
            unknown = root / "captions.txt"
            unknown.write_text("x", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                import_subtitle_file(unknown, root)


if __name__ == "__main__":
    unittest.main()
