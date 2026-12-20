"""Run with python scripts/test_plan.py."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from plan import LAYOUTS, MOTION_LAYOUTS, TEMPLATES, load_cards, select, single_prompt


class PoseTests(unittest.TestCase):
    def setUp(self):
        self.cards = load_cards()

    def test_catalog(self):
        for gear, prefix in (("board", "B"), ("ski", "S")):
            for code, card in self.cards.items():
                if code[0] in (prefix, "C"):
                    self.assertEqual(select(self.cards, gear, [code], True), [card])
                else:
                    with self.assertRaises(ValueError):
                        select(self.cards, gear, [code], True)

    def test_grids(self):
        for gear in ("board", "ski"):
            for mode in ("portrait", "motion", "series"):
                ids = LAYOUTS[gear, mode].split()
                shots = select(self.cards, gear, ids, mode in MOTION_LAYOUTS)
                self.assertEqual(len({s.code for s in shots}), 9)
                self.assertGreaterEqual(len({s.frame for s in shots}), 3)
                self.assertEqual(sum(s.action == "滑行" for s in shots),
                                 {"portrait":0, "motion":2, "series":3}[mode])
                self.assertEqual(shots[4].frame, "全身")

    def test_rejections(self):
        for codes in (["B09"], ["B99"], ["B01", "B05"], ["B05"] * 9,
                      "B01 B02 B03 B04 B05 B06 B07 B08 S01".split()):
            with self.assertRaises(ValueError):
                select(self.cards, "board", codes)

    def test_broken_catalog(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "poses.md"
            row = "|" + "|".join(self.cards["B04"]) + "|\n"
            for content in ("", row + row, row.replace("全身", "")):
                p.write_text(content, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_cards(p)

    def test_one_prompt_per_action(self):
        for code in ("B07", "B09", "B11", "S04", "S09", "S11", "S12", "C01"):
            gear = "ski" if code.startswith("S") else "board"
            shots = select(self.cards, gear, [code], True)
            lock = "仅本地记录的参考来源与衣饰"
            text = single_prompt(shots, gear, lock, True)
            self.assertIn(lock, text)
            self.assertIn(shots[0].pose, text)
            self.assertNotIn(shots[0].reject, text)
            for other in self.cards.values():
                if other.code != code:
                    self.assertNotIn(other.pose, text)

    def test_motion_series(self):
        for gear, expected in (("board", ["B11", "B09", "B10"]), ("ski", ["S11", "S09", "S12"])):
            codes = LAYOUTS[gear,"series"].split()
            self.assertEqual(codes[::4], expected)
            with self.assertRaises(ValueError):
                select(self.cards, gear, codes)
            for code in expected:
                with self.assertRaises(ValueError):
                    select(self.cards, "ski" if gear == "board" else "board", [code], True)
        backlight = single_prompt([self.cards["S12"]], "ski", "原片", True)
        self.assertNotIn("侧上方日光", backlight)
        self.assertNotIn("双手空出", backlight)
        self.assertNotIn("雪篮", single_prompt([self.cards["B11"]], "board", "原片"))

    def test_style_does_not_override_camera_or_snow(self):
        for code in ("C01", "C02", "B10", "S10", "S11", "S07", "B03"):
            c = self.cards[code]
            text = single_prompt([c], "ski" if code.startswith("S") else "board",
                                 "保持本人", template="trendy-wide-snow")
            self.assertIn(c.camera, text)
            self.assertNotIn("21-24mm", text)
            self.assertNotIn("贴雪低机位", text)
        for code in ("B06", "C03", "B13"):
            text = single_prompt([self.cards[code]], "board", "x", template="trendy-wide-snow")
            self.assertNotIn("空气清澈静止", text)
        higher = single_prompt([self.cards["B09"]], "board", "x", view="deck",
                               template="trendy-wide-snow")
        self.assertNotIn("低机位", higher)
        self.assertNotIn("贴雪斜仰", higher)

    def test_prompt_conflicts(self):
        b09 = [self.cards["B09"]]
        self.assertNotEqual(single_prompt(b09, "board", "x", view="deck"),
                            single_prompt(b09, "board", "x", view="edge"))
        with self.assertRaises(ValueError):
            single_prompt(b09, "board", "  ")
        with self.assertRaises(ValueError):
            single_prompt(b09 * 9, "board", "x")
        with self.assertRaises(ValueError):
            single_prompt([self.cards["C04"]], "board", "x", True)
        with self.assertRaises(ValueError):
            single_prompt([self.cards["S09"]], "ski", "x", view="edge")
        for tpl in TEMPLATES:
            out = single_prompt([self.cards["B12"]], "board", "x", template=tpl)
            self.assertIn(TEMPLATES[tpl], out)
        with self.assertRaises(ValueError):
            single_prompt([self.cards["B12"]], "board", "x", template="unknown")
        with self.assertRaises(ValueError):
            single_prompt([self.cards["C04"]], "board", "x", template="trendy-wide-snow")
        s12_tpl = single_prompt([self.cards["S12"]], "ski", "x", template="trendy-wide-snow")
        self.assertIn("单一低太阳逆光", s12_tpl)
        self.assertNotIn("21-24mm", s12_tpl)


if __name__ == "__main__":
    unittest.main()
