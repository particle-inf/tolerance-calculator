"""CalcTraceRecorder 단위 테스트."""

import math
import unittest

from calc_trace_recorder import CalcTraceRecorder, num


class TestRecorder(unittest.TestCase):
    def test_record_returns_value_and_keeps_order(self):
        tr = CalcTraceRecorder()
        v = tr.record("U", "a", "가", "a = 1 + 1", "1 + 1", 2, "mm", ["출처1"], True, "메모")
        tr.record("U", "b", "나", "b = a", "2", 2.5)
        self.assertEqual(v, 2)
        self.assertEqual(tr.keys(), ["a", "b"])
        e = tr.find("a")
        self.assertEqual((e.unit, e.formula, e.substituted, e.uom, e.sources, e.provisional, e.note),
                         ("U", "a = 1 + 1", "1 + 1", "mm", ("출처1",), True, "메모"))

    def test_find_returns_last_and_missing_raises(self):
        tr = CalcTraceRecorder()
        tr.record("U", "x", "", "", "", 1)
        tr.record("U", "x", "", "", "", 2)
        self.assertEqual(tr.find("x").value, 2)
        with self.assertRaises(KeyError):
            tr.find("없음")

    def test_provisional_if_any_entry_is(self):
        tr = CalcTraceRecorder()
        tr.record("U", "a", "", "", "", 1)
        self.assertFalse(tr.provisional)
        tr.record("U", "b", "", "", "", 1, provisional=True)
        self.assertTrue(tr.provisional)

    def test_to_list_is_plain_data(self):
        tr = CalcTraceRecorder()
        tr.record("U", "a", "가", "f", "s", 1.5, "mm", ("x",))
        self.assertEqual(tr.to_list()[0]["sources"], ["x"])
        self.assertEqual(tr.to_list()[0]["value"], 1.5)


class TestNum(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(num(110), "110")
        self.assertEqual(num(69000), "69,000")
        self.assertEqual(num(1.5), "1.5")
        self.assertEqual(num(0.08857142), "0.0886")
        self.assertEqual(num(2.0), "2")
        self.assertEqual(num(True), "예")
        self.assertEqual(num(math.inf), "∞")
        self.assertEqual(num(-0.00001), "0")


if __name__ == "__main__":
    unittest.main()
