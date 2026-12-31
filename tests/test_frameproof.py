import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from frameproof import inspect, PIXELS, analyze, sha256

class FrameProofTest(unittest.TestCase):
    def test_black_and_identical(self):
        black, frozen, delta = analyze([bytes(PIXELS), bytes(PIXELS), bytes([180])*PIXELS])
        self.assertEqual(black, [0, 1])
        self.assertEqual(frozen, [1])
        self.assertEqual(delta, [0, 180])

    def test_real_export(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "motion.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=160x90:rate=24:duration=2",
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
            before = sha256(path)
            r = inspect(path, duration=2, size=(160,90), codec="h264",
                        pixel_format="yuv420p", audio="none", samples=4,
                        expected_hash=before, full_decode=True)
            self.assertEqual(r["status"], "PASS")
            self.assertEqual(sha256(path), before)
            fail = inspect(path, duration=10, samples=2, audio="required", expected_hash="0"*64)
            self.assertEqual(fail["status"], "FAIL")
            broken = Path(t)/"broken.mp4"
            broken.write_bytes(b"not video")
            with self.assertRaises(subprocess.CalledProcessError):
                inspect(broken, samples=2)

    def test_black_clip(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t)/"black.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=black:size=160x90:rate=24:duration=2",
                            "-c:v", "libx264", str(path)], check=True)
            r = inspect(path, samples=3)
            self.assertEqual(r["status"], "PASS")
            self.assertEqual({w["type"] for w in r["warnings"]},
                             {"near_black_samples", "similar_adjacent_samples"})

if __name__ == "__main__":
    unittest.main()
