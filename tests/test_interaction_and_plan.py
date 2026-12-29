import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from vision.interaction import VisionInteractionError, confirm_cloud_upload, format_upload_preview
from vision.planner import build_vision_plan


def _plan(backend="longcat", mode="full-video", stage="vision", items=None):
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "src.mp4"
        source.write_bytes(b"x")
        return build_vision_plan(
            mode=mode,
            backend=backend,
            model="m",
            profile="knowledge",
            source_path=source,
            upload_items=items
            if items is not None
            else [
                {
                    "kind": "video",
                    "id": "v1",
                    "path": str(Path(tmp) / "nested" / "clip.mp4"),
                    "size_bytes": 10,
                    "duration_seconds": 3,
                    "contains_audio": True,
                }
            ],
            stage=stage,
        )


class InteractionAndPlanTests(unittest.TestCase):
    def test_longcat_video_plan_requires_public_hosting(self):
        self.assertTrue(_plan(backend="longcat", mode="full-video")["public_hosting"]["required"])
        self.assertTrue(_plan(backend="longcat", mode="agent-clips", stage="clip-analysis")["public_hosting"]["required"])
        self.assertFalse(_plan(backend="longcat", mode="agent-clips", stage="selection")["public_hosting"]["required"])
        self.assertFalse(_plan(backend="longcat", mode="keyframes")["public_hosting"]["required"])
        self.assertFalse(_plan(backend="doubao", mode="full-video")["public_hosting"]["required"])

    def test_plan_hides_local_directories(self):
        plan = _plan()
        self.assertEqual(plan["upload_items"][0]["path"], "clip.mp4")
        self.assertEqual(plan["upload_scope"]["file_count"], 1)
        self.assertEqual(plan["upload_scope"]["audio_file_count"], 1)

    def test_public_upload_requires_separate_confirmation_in_noninteractive_mode(self):
        plan = _plan()
        with self.assertRaises(VisionInteractionError):
            confirm_cloud_upload(plan, confirmed=True, plan_only=False, interactive=False)
        self.assertTrue(
            confirm_cloud_upload(
                plan, confirmed=True, plan_only=False, public_confirmed=True, interactive=False
            )
        )
        self.assertFalse(
            confirm_cloud_upload(plan, confirmed=False, plan_only=True, interactive=False)
        )

    def test_doubao_plan_needs_only_cloud_confirmation(self):
        plan = _plan(backend="doubao")
        self.assertTrue(confirm_cloud_upload(plan, confirmed=True, plan_only=False, interactive=False))

    def test_preview_mentions_public_host(self):
        self.assertIn("Uguu", format_upload_preview(_plan()))


if __name__ == "__main__":
    unittest.main()
