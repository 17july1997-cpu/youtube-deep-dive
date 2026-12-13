#!/usr/bin/env python3
"""
Fixture-based tests for frames.py. Generates small synthetic videos with ffmpeg
(no network, no real download) covering the content types the extractor must
handle: multi-shot "slides", near-static "talking head", continuously-changing
"animation". Run: python3 tests/test_frames.py
"""

import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import frames  # noqa: E402


def _ffmpeg(args):
    cp = subprocess.run(["ffmpeg", "-hide_banner", "-y", *args],
                        capture_output=True, text=True)
    if cp.returncode != 0:
        raise RuntimeError(f"fixture ffmpeg failed: {cp.stderr[-400:]}")


def make_slides(path, colors, seg=2, r=10, size="256x144"):
    """Concatenate solid-color segments -> a video with a hard cut per segment."""
    inputs, filters = [], []
    for i, c in enumerate(colors):
        inputs += ["-f", "lavfi", "-i", f"color=c={c}:s={size}:d={seg}:r={r}"]
        filters.append(f"[{i}:v]")
    fc = "".join(filters) + f"concat=n={len(colors)}:v=1:a=0[v]"
    _ffmpeg([*inputs, "-filter_complex", fc, "-map", "[v]",
             "-pix_fmt", "yuv420p", path])


def make_static(path, color="gray", d=10, r=10, size="256x144"):
    _ffmpeg(["-f", "lavfi", "-i", f"color=c={color}:s={size}:d={d}:r={r}",
             "-pix_fmt", "yuv420p", path])


def make_animation(path, d=20, r=15, size="256x144"):
    _ffmpeg(["-f", "lavfi", "-i", f"testsrc=d={d}:r={r}:s={size}",
             "-pix_fmt", "yuv420p", path])


class TestHelpers(unittest.TestCase):
    def test_parse_timecode(self):
        self.assertEqual(frames.parse_timecode("90"), 90.0)
        self.assertEqual(frames.parse_timecode("1:30"), 90.0)
        self.assertEqual(frames.parse_timecode("1:00:00"), 3600.0)
        self.assertIsNone(frames.parse_timecode(None))

    def test_fmt_ts(self):
        self.assertEqual(frames.fmt_ts(0), "00:00")
        self.assertEqual(frames.fmt_ts(75), "01:15")
        self.assertEqual(frames.fmt_ts(3661), "1:01:01")

    def test_frame_budget_scales_with_duration(self):
        short = frames.frame_budget(20, 100)
        longv = frames.frame_budget(1200, 100)
        self.assertLessEqual(short, longv)
        self.assertLessEqual(longv, 100)
        self.assertGreaterEqual(short, 12)


class TestExtraction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="frames_test_")
        cls.slides = os.path.join(cls.tmp, "slides.mp4")
        cls.static = os.path.join(cls.tmp, "static.mp4")
        cls.anim = os.path.join(cls.tmp, "anim.mp4")
        make_slides(cls.slides, ["red", "green", "blue", "yellow", "magenta", "cyan"])
        make_static(cls.static)
        make_animation(cls.anim)

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _out(self, name):
        d = os.path.join(self.tmp, name)
        os.makedirs(d, exist_ok=True)
        return d

    def test_probe_duration(self):
        meta = frames.probe(self.slides)
        self.assertAlmostEqual(meta["duration"], 12.0, delta=1.5)

    def test_scene_cuts_detected(self):
        m = frames.extract(self.slides, self._out("s1"), detail="balanced")
        # 6 color segments -> at least 5 distinct scene frames survive dedup
        self.assertGreaterEqual(m["count"], 5)
        self.assertTrue(m["strategy"].startswith("balanced"))

    def test_timestamps_monotonic_and_in_range(self):
        m = frames.extract(self.slides, self._out("s2"), detail="balanced")
        ts = [f["t"] for f in m["frames"]]
        self.assertEqual(ts, sorted(ts))
        self.assertGreaterEqual(ts[0], 0.0)
        self.assertLessEqual(ts[-1], m["duration"] + 1.0)

    def test_static_falls_back_to_uniform(self):
        m = frames.extract(self.static, self._out("st1"), detail="balanced")
        self.assertIn("uniform", m["strategy"])

    def test_dedup_collapses_identical_frames(self):
        deduped = frames.extract(self.static, self._out("d1"), detail="balanced",
                                 dedup=True)
        raw = frames.extract(self.static, self._out("d2"), detail="balanced",
                             dedup=False)
        # a solid-color clip: dedup should collapse to a handful; raw keeps more
        self.assertLess(deduped["count"], raw["count"])
        self.assertLessEqual(deduped["count"], 3)

    def test_budget_cap_respected(self):
        m = frames.extract(self.anim, self._out("b1"), detail="token-burner",
                           max_frames=8)
        self.assertLessEqual(m["count"], 8)

    def test_focus_window(self):
        m = frames.extract(self.slides, self._out("f1"), detail="balanced",
                           start="0:04", end="0:08")
        self.assertIsNotNone(m["focus"])
        for f in m["frames"]:
            self.assertGreaterEqual(f["t"], 3.0)
            self.assertLessEqual(f["t"], 9.0)

    def test_efficient_produces_frames(self):
        m = frames.extract(self.anim, self._out("e1"), detail="efficient")
        self.assertGreater(m["count"], 0)
        self.assertLessEqual(m["count"], 50)

    def test_frames_exist_on_disk(self):
        m = frames.extract(self.slides, self._out("x1"), detail="balanced")
        for f in m["frames"]:
            self.assertTrue(os.path.isfile(f["path"]), f["path"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
