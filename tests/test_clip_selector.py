import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from vision.clip_selector import (
    _split_transcript_chunks,
    build_selection_prompt,
    normalize_clip_ranges,
    select_important_ranges,
)


def _clips(ranges):
    return [
        {
            "start_ms": start,
            "end_ms": end,
            "reason": "demo",
            "evidence": "caption",
            "priority": 8,
        }
        for start, end in ranges
    ]


class ClipSelectorTests(unittest.TestCase):
    def test_normalize_pads_merges_and_splits(self):
        clips, warnings = normalize_clip_ranges(
            _clips([(-100, 2000), (1900, 25000)]),
            duration_seconds=30,
            padding_seconds=0,
            min_seconds=1,
            max_seconds=10,
            max_clips=8,
            max_total_seconds=0,
            add_sentinels=False,
        )
        self.assertEqual(
            [(clip["start_ms"], clip["end_ms"]) for clip in clips],
            [(0, 10000), (10000, 20000), (20000, 25000)],
        )
        self.assertEqual(warnings, [])

    def test_budget_keeps_sentinels_and_limits_candidates(self):
        raw = _clips([(10000 + i * 8000, 14000 + i * 8000) for i in range(6)])
        clips, warnings = normalize_clip_ranges(
            raw,
            duration_seconds=80,
            padding_seconds=0,
            min_seconds=1,
            max_seconds=10,
            max_clips=2,
            max_total_seconds=0,
        )
        self.assertEqual(sum(1 for clip in clips if not clip["sentinel"]), 2)
        self.assertEqual(sum(1 for clip in clips if clip["sentinel"]), 2)
        self.assertTrue(any("Unselected" in warning for warning in warnings))

    def test_out_of_range_and_bad_ranges_are_ignored(self):
        clips, warnings = normalize_clip_ranges(
            [{"start_ms": 5000, "end_ms": 1000}, {"start_ms": 999999, "end_ms": 1000000}, "x"],
            duration_seconds=10,
            padding_seconds=0,
            min_seconds=1,
            max_seconds=5,
            max_clips=4,
            add_sentinels=False,
        )
        self.assertEqual(clips, [])
        self.assertEqual(len(warnings), 3)

    def test_prompt_contains_raw_millisecond_evidence(self):
        prompt = build_selection_prompt(
            transcript_segments=[
                {"start_ms": 1200, "end_ms": 3400, "text": "hello", "timestamp_precision": "segment"}
            ],
            caption="title",
            duration_seconds=10,
            scene_timestamps=[2.0],
            profile="knowledge",
            custom_prompt=None,
            max_clips=3,
            max_total_seconds=0,
        )
        self.assertIn('"start_ms": 1200', prompt)
        self.assertIn('"end_ms": 3400', prompt)
        self.assertIn("只返回 JSON", prompt)

    def test_split_transcript_chunks_keeps_all_segments(self):
        segments = [
            {"start_ms": i * 1000, "end_ms": i * 1000 + 900, "text": "x" * 300}
            for i in range(10)
        ]
        chunks = _split_transcript_chunks(segments, 700)
        self.assertEqual(sum(len(chunk) for chunk in chunks), len(segments))
        self.assertGreater(len(chunks), 1)

    def test_long_transcript_uses_hierarchical_selection_and_cache(self):
        segments = [
            {
                "start_ms": i * 5000,
                "end_ms": i * 5000 + 4000,
                "text": "内容" * 300,
                "timestamp_precision": "segment",
            }
            for i in range(20)
        ]
        calls = []

        def fake_request(prompt, **kwargs):
            calls.append(prompt)
            return {"clips": _clips([(0, 8000)])}

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "selection-cache"
            kwargs = dict(
                transcript_segments=segments,
                caption="caption",
                duration_seconds=100,
                scene_timestamps=[5.0, 45.0],
                model="fake-model",
                profile="knowledge",
                custom_prompt=None,
                max_clips=4,
                max_total_seconds=0,
                cache_dir=cache,
                request_json=fake_request,
                backend="doubao",
                max_prompt_chars=1000,
            )
            clips, warnings, method = select_important_ranges(**kwargs)
            self.assertEqual(method, "agent-hierarchical")
            self.assertTrue(clips)
            self.assertGreaterEqual(len(calls), 2)
            first_call_count = len(calls)
            clips2, _, method2 = select_important_ranges(**kwargs)
            self.assertEqual(method2, "agent-hierarchical")
            self.assertEqual(clips2, clips)
            self.assertEqual(len(calls), first_call_count)


if __name__ == "__main__":
    unittest.main()
