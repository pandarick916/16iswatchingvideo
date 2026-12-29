import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from vision.frame_quality import score_image


class FrameQualityTests(unittest.TestCase):
    def test_sharp_image_scores_higher_than_blur(self):
        try:
            from PIL import Image, ImageDraw, ImageFilter
        except ImportError:
            self.skipTest("Pillow not installed")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sharp = Image.new("L", (320, 180), 0)
            draw = ImageDraw.Draw(sharp)
            for x in range(0, 320, 10):
                for y in range(0, 180, 10):
                    if ((x // 10) + (y // 10)) % 2 == 0:
                        draw.rectangle((x, y, x + 9, y + 9), fill=255)
            sharp_path = root / "sharp.png"
            sharp.save(sharp_path)
            blurred = sharp.filter(ImageFilter.GaussianBlur(12))
            blurred_path = root / "blurred.png"
            blurred.save(blurred_path)
            sharp_score = score_image(sharp_path)
            blurred_score = score_image(blurred_path)
            self.assertIsNotNone(sharp_score)
            self.assertIsNotNone(blurred_score)
            self.assertGreater(sharp_score["score"], blurred_score["score"])


if __name__ == "__main__":
    unittest.main()
