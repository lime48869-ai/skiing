"""Synthetic measurements only. No portrait files are needed."""

import unittest
from importlib.util import find_spec

from portrait import compare, dark_edge, geometry


class PortraitTests(unittest.TestCase):
    def setUp(self):
        self.base = {
            "yaw": 0,
            "pitch": 2,
            "gap": 0.01,
            "eye_chin": 0.8,
            "eye_chin_by_eyes": 1.2,
            "nose_share": 0.48,
        }

    def examine(self, first, second=None):
        flags, unknown, details = [], [], {}
        ref = [self.base] * 2
        sample = [{**self.base, **p} for p in (first, first if second is None else second)]
        compare(ref, sample, flags, unknown, details)
        return flags, unknown, details

    def test_comparable(self):
        flags, unknown, _ = self.examine({})
        self.assertFalse(flags or unknown)
        for scale in [0.90, 1.10]:
            flags, unknown, _ = self.examine(
                {"eye_chin": 0.8 * scale, "eye_chin_by_eyes": 1.2 * scale}
            )
            self.assertEqual(flags, ["height"])
            self.assertFalse(unknown)
        self.assertEqual(self.examine({"nose_share": 0.43})[0], ["midface"])

    def test_uncertain_angle_expression_or_inconsistent_scale(self):
        for sample in ({"yaw": 18}, {"pitch": 13}, {"gap": 0.07}):
            flags, unknown, detail = self.examine({}, sample)
            self.assertTrue(unknown)
            self.assertFalse(flags or detail)
        for sample in ({"eye_chin": 0.72}, {"eye_chin": 0.77, "eye_chin_by_eyes": 1.24}):
            flags, unknown, _ = self.examine(sample)
            self.assertTrue(unknown)
            self.assertFalse(flags)
        flags, unknown, _ = self.examine({"nose_share": 0.42}, {})
        self.assertTrue(unknown)
        self.assertFalse(flags)

    @unittest.skipUnless(find_spec("cv2"), "optional OpenCV")
    def test_roll_and_uniform_scale(self):
        import numpy as np

        points = np.zeros((478, 2))
        points[[33, 263, 234, 454, 2, 13, 14, 152]] = [
            [-30, 0],
            [30, 0],
            [-50, 20],
            [50, 20],
            [0, 38],
            [0, 55],
            [0, 56],
            [0, 80],
        ]
        for angle in (0, 0.12, -0.3):
            c, s = np.cos(angle), np.sin(angle)
            moved = points @ np.array([[c, s], [-s, c]]) * 2.3 + 500
            metrics = geometry(moved, np.eye(4))
            self.assertAlmostEqual(metrics["eye_chin"], 0.8)
            self.assertAlmostEqual(metrics["nose_share"], 0.475)

    @unittest.skipUnless(find_spec("numpy"), "optional numpy")
    def test_dark_collar(self):
        import numpy as np

        g = {"axis": [0, 1], "width": 200, "chin": [200, 100]}
        pixels = np.full((260, 400, 3), 160, dtype=np.uint8)
        self.assertIsNone(dark_edge(pixels, g))
        pixels[180:] = 30
        self.assertAlmostEqual(dark_edge(pixels, g), 0.4, delta=0.01)
        pixels[127:] = 25
        self.assertAlmostEqual(dark_edge(pixels, g), 0.135, delta=0.01)
        self.assertIsNone(dark_edge(pixels[:150], g))
