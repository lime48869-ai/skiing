"""Run with python scripts/test_plan.py."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from plan import LAYOUTS, load_cards, select, single_prompt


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
            for mode in ("portrait", "motion"):
                ids = LAYOUTS[gear, mode].split()
                shots = select(self.cards, gear, ids, mode == "motion")
                self.assertEqual(len({s.code for s in shots}), 9)
                self.assertGreaterEqual(len({s.frame for s in shots}), 3)
                self.assertEqual(any(s.action == "滑行" for s in shots), mode == "motion")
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
        for code in ("B07", "B09", "S04", "S09", "C01"):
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


if __name__ == "__main__":
    unittest.main()
