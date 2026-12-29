import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from providers import detect_provider
from providers import generic


class ProviderRegistryTests(unittest.TestCase):
    def test_specific_providers_win_over_generic(self):
        self.assertEqual(detect_provider("https://www.youtube.com/watch?v=abc").__name__, "providers.youtube")
        self.assertEqual(detect_provider("https://www.bilibili.com/video/BV1xx").__name__, "providers.bilibili")
        self.assertEqual(detect_provider("https://v.douyin.com/abc").__name__, "providers.douyin")
        self.assertEqual(detect_provider("https://www.xiaohongshu.com/explore/1").__name__, "providers.xiaohongshu")
        self.assertEqual(detect_provider("https://example.com/watch?v=1").__name__, "providers.generic")

    def test_generic_only_accepts_http_urls(self):
        self.assertTrue(generic.supports("https://example.com/v"))
        self.assertTrue(generic.supports("http://example.com/v"))
        self.assertFalse(generic.supports("file:///tmp/v.mp4"))
        self.assertFalse(generic.supports("ftp://example.com/v"))
        self.assertFalse(generic.supports("not a url"))


if __name__ == "__main__":
    unittest.main()
