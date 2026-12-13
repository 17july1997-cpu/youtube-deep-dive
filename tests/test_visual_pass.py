#!/usr/bin/env python3
"""
Offline tests for visual_pass.py: source validation, local-file orchestration,
per-run token budget, and cleanup safety. No network. Live YouTube download is
verified separately (Stage 5 e2e). Run: python3 tests/test_visual_pass.py
"""

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import visual_pass as vp  # noqa: E402
from test_frames import make_slides  # noqa: E402


class TestClassify(unittest.TestCase):
    def test_local_file(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
            kind, path = vp.classify_source(f.name)
            self.assertEqual(kind, "local")
            self.assertTrue(os.path.isabs(path))

    def test_youtube_hosts(self):
        for url in ["https://youtu.be/abcdef12345",
                    "https://www.youtube.com/watch?v=abcdefg1234",
                    "https://m.youtube.com/watch?v=abcdefg1234"]:
            kind, _ = vp.classify_source(url)
            self.assertEqual(kind, "youtube", url)

    def test_rejects_non_youtube(self):
        with self.assertRaises(vp.VisualError):
            vp.classify_source("https://vimeo.com/12345")

    def test_rejects_playlist_without_video(self):
        with self.assertRaises(vp.VisualError):
            vp.classify_source("https://www.youtube.com/playlist?list=PLxyz")

    def test_accepts_video_in_playlist_context(self):
        kind, _ = vp.classify_source("https://www.youtube.com/watch?v=abcdefg1234&list=PLx")
        self.assertEqual(kind, "youtube")

    def test_accepts_shorts(self):
        kind, url = vp.classify_source("https://www.youtube.com/shorts/abcdefg1234")
        self.assertEqual(kind, "youtube")
        self.assertIn("watch?v=abcdefg1234", url)

    def test_rejects_multi_v(self):
        with self.assertRaises(vp.VisualError):
            vp.classify_source("https://www.youtube.com/watch?v=abcdefg1234&v=zzzzzzz1234")

    def test_rejects_youtu_be_ambiguous(self):
        with self.assertRaises(vp.VisualError):
            vp.classify_source("https://youtu.be/abcdefg1234?v=zzzzzzz1234")

    def test_rejects_channel_and_feed(self):
        for bad in ["https://www.youtube.com/@somechannel",
                    "https://www.youtube.com/feed/subscriptions",
                    "https://www.youtube.com/results?search_query=cats"]:
            with self.assertRaises(vp.VisualError):
                vp.classify_source(bad)


class TestTokenEstimate(unittest.TestCase):
    def test_scales_with_count(self):
        self.assertLess(vp._estimate_tokens(10, 512, 288),
                        vp._estimate_tokens(50, 512, 288))

    def test_scales_with_dimensions(self):
        # portrait (measured) must estimate higher than the old 16:9 assumption
        self.assertLess(vp._estimate_tokens(20, 512, 288),
                        vp._estimate_tokens(20, 512, 910))


class TestOrchestration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="vp_test_")
        cls.slides = os.path.join(cls.tmp, "slides.mp4")
        make_slides(cls.slides, ["red", "green", "blue", "yellow", "magenta", "cyan"])

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_local_run_extracts_and_cleans(self):
        m = vp.run(self.slides, detail="balanced")
        self.assertGreater(m["count"], 0)
        self.assertIn("est_image_tokens", m)
        self.assertTrue(os.path.isdir(m["workdir"]))
        for fr in m["frames"]:
            self.assertTrue(os.path.isfile(fr["path"]))
        vp.cleanup(m["workdir"])
        self.assertFalse(os.path.isdir(m["workdir"]))

    def test_token_budget_refuses(self):
        with self.assertRaises(vp.VisualError):
            vp.run(self.slides, detail="balanced", token_budget=5)

    def test_token_budget_override(self):
        m = vp.run(self.slides, detail="balanced", token_budget=5,
                   allow_overrun=True)
        self.assertGreater(m["count"], 0)
        vp.cleanup(m["workdir"])

    def test_failure_cleans_workdir(self):
        # nonexistent local file that is also not a URL -> error before workdir use
        with self.assertRaises(vp.VisualError):
            vp.run("/no/such/file.mp4")

    def test_end_only_focus_local(self):
        # end-only focus must not crash (regression: e - s with s=None)
        m = vp.run(self.slides, end="0:06")
        self.assertGreater(m["count"], 0)
        vp.cleanup(m["workdir"])

    def test_rejects_bad_detail(self):
        with self.assertRaises(vp.VisualError):
            vp.run(self.slides, detail="ultra")

    def test_rejects_bad_resolution(self):
        with self.assertRaises(vp.VisualError):
            vp.run(self.slides, resolution=99999)


class TestPreflight(unittest.TestCase):
    def test_passes_when_tools_present(self):
        vp.preflight(need_ytdlp=True)  # ffmpeg/ffprobe/yt-dlp are installed here

    def test_reports_missing_with_manual_hint(self):
        import shutil as _sh
        real = vp.shutil.which
        vp.shutil.which = lambda t: None
        try:
            with self.assertRaises(vp.VisualError) as cm:
                vp.preflight(need_ytdlp=True)
            msg = str(cm.exception)
            self.assertIn("missing required tool", msg)
            self.assertNotIn("installing", msg.lower())  # never claims to install
        finally:
            vp.shutil.which = real


class TestCleanupSafety(unittest.TestCase):
    def test_refuses_foreign_dir(self):
        d = tempfile.mkdtemp(prefix="not_ytdd_")
        try:
            with self.assertRaises(vp.VisualError):
                vp.cleanup(d)
            self.assertTrue(os.path.isdir(d))
        finally:
            import shutil
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
