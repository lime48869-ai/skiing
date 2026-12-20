import unittest

from plan import LAYOUTS
from series import directions


class TestSeries(unittest.TestCase):
    def test_projections(self):
        for foot, front, back in (("左", "右", "左"), ("右", "左", "右")):
            shots = directions(foot)
            self.assertEqual(set(shots), set(LAYOUTS["board", "series"].split()))
            for code, nose, tail in (("B09", front, back), ("B11", back, front), ("B10", front, back)):
                self.assertIn(f"本人{foot}脚领滑，在画面{nose}", shots[code])
                self.assertIn(f"尾雪向画面{tail}", shots[code])
                self.assertNotIn("空固定器", shots[code])

    def test_off_board(self):
        shots = directions("右")
        for code in ("B02", "B03", "B05", "B06"):
            self.assertIn("仅板上两套空固定器", shots[code])
        self.assertIn("左侧空手前摆", shots["B02"])
        self.assertIn("右侧手掌搭高膝", shots["B06"])
        with self.assertRaises(ValueError):
            directions("不明")
