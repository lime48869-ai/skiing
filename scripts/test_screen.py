"""Unit tests use artificial landmarks and HSV arrays only."""

import unittest
from importlib.util import find_spec
from types import SimpleNamespace

from screen import CASE_SPECIFIC_PROFILES, board_gap, seated, validate_profiles, walk


def point(x, y, z=0.0, visible=1.0):
    return SimpleNamespace(x=x, y=y, z=z, visibility=visible)


class ScreeningTests(unittest.TestCase):
    def setUp(self):
        self.points = [point(0.4 if i % 2 else 0.6, 0.5) for i in range(33)]
        self.points[15].z = -0.2
        self.points[27:29] = [point(0.4, 0.8), point(0.6, 0.85, -0.15)]
        self.points[31:33] = [point(0.4, 0.83), point(0.6, 0.88, -0.15)]
        self.evidence, self.flags, self.unknown = {}, [], []

    def test_walk_both_directions(self):
        walk(self.points, self.evidence, self.flags, self.unknown)
        self.assertEqual(self.evidence["leading_foot"], "右")
        self.assertFalse(self.flags or self.unknown)
        self.points[27] = point(0.4, 0.90, -0.30)
        self.points[31].y = 0.92
        walk(self.points, self.evidence, self.flags, self.unknown)
        self.assertEqual(self.flags, ["lead"])
        self.assertIn("疑似顺拐", self.evidence["gait"])

    def test_conflicting_or_missing_landmarks(self):
        for index, field, value in [
            (15, "visibility", 0.1),
            (25, "x", 0.9),
            (32, "y", 1.2),
            (28, "z", 0.2),
            (31, "y", 0.88),
        ]:
            p = self.points[index]
            old = getattr(p, field)
            setattr(p, field, value)
            unknown = []
            walk(self.points, {}, self.flags, unknown)
            self.assertTrue(unknown)
            self.assertFalse(self.flags)
            setattr(p, field, old)

    def test_support_before_accessory(self):
        self.points[15:17] = [point(0.2, 0.55), point(0.8, 0.3)]
        seated(self.points, None, "seat-gold-left", self.evidence, self.flags, self.unknown)
        self.assertEqual(self.flags, ["support"])
        self.points[15].visibility = 0.1
        seated(self.points, None, "seat", {}, [], self.unknown)
        self.assertTrue(self.unknown)

    def test_profile_whitelist(self):
        for p in ([], {"B09": "seat"}, {"B04": "seat"}, {"C01": "walk"}):
            with self.assertRaises(ValueError):
                validate_profiles(p, ["C01", "B09"])
        self.assertEqual(CASE_SPECIFIC_PROFILES, frozenset({"seat-gold-left", "pink-edge"}))

    @unittest.skipUnless(find_spec("numpy"), "optional numpy")
    def test_board_gap_and_nonmatching_view(self):
        import numpy as np

        hsv = np.zeros((960, 720, 3), dtype=np.uint8)
        hsv[:280] = (110, 220, 140)
        hsv[600:690, 40:680] = (163, 190, 210)
        board_gap(hsv, self.evidence, self.flags, self.unknown)
        self.assertFalse(self.flags or self.unknown)
        hsv[690:741, 220:390] = (110, 190, 230)
        board_gap(hsv, {}, self.flags, self.unknown)
        self.assertEqual(self.flags, ["gap"])
        hsv[620:650] = 0
        board_gap(hsv, {}, [], self.unknown)
        self.assertTrue(self.unknown)
