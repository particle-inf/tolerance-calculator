"""FormErrorCorrector 단위 테스트. 기대값은 기준 데이터(JSON)의 진직도·비틀림 구간 표에서 꺼낸다."""

import unittest

from calc_trace_recorder import CalcTraceRecorder
from form_error_corrector import FormErrorCorrector, FormErrorError
from standards_library import StandardsLibrary


class TestFormErrorCorrector(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = StandardsLibrary.load()
        cls.fe = FormErrorCorrector(cls.lib)
        cls.bands = sorted((cls.lib.get(i) for i in cls.lib.ids("form_error.")), key=lambda v: v.get("upper_mm"))

    def test_sliding_reads_band_for_length(self):
        for b in self.bands:
            for length in ((b.get("lower_mm") + b.get("upper_mm")) / 2, b.get("upper_mm")):
                with self.subTest(band=b.id, length=length):
                    tr = CalcTraceRecorder()
                    f = self.fe.correct("sliding", length, tr)
                    self.assertTrue(f.applied)
                    self.assertEqual((f.straight, f.twist), (b.get("straight_mm"), b.get("twist_mm")))
                    self.assertAlmostEqual(f.total, b.get("straight_mm") + b.get("twist_mm"))
                    self.assertEqual(f.provisional, b.provisional)
                    self.assertIn(b.id, f.sources[0])
                    self.assertEqual(tr.find("form_error").unit, "FormErrorCorrector")
                    self.assertAlmostEqual(tr.find("form_error").value, f.total)

    def test_bands_grow_with_length(self):
        totals = [b.get("straight_mm") + b.get("twist_mm") for b in self.bands]
        self.assertEqual(totals, sorted(totals))
        self.assertEqual(self.bands[0].get("lower_mm"), 0.0)
        for a, b in zip(self.bands, self.bands[1:]):
            self.assertEqual(a.get("upper_mm"), b.get("lower_mm"))

    def test_not_applied_to_other_methods(self):
        for method in ("hinge", "one_side_press", "two_side_press"):
            with self.subTest(method=method):
                tr = CalcTraceRecorder()
                f = self.fe.correct(method, 1000, tr)
                self.assertFalse(f.applied)
                self.assertEqual(f.total, 0.0)
                self.assertIn("슬라이딩 결합이 아니", f.reason)

    def test_missing_length_is_not_applied_and_flagged(self):
        """결합 길이는 선택 입력이다. 비어 있으면 보정하지 않고 알린다."""
        tr = CalcTraceRecorder()
        f = self.fe.correct("sliding", None, tr)
        self.assertFalse(f.applied)
        self.assertTrue(f.missing_length)
        self.assertEqual(f.total, 0.0)
        self.assertIn("결합 길이", f.reason)
        self.assertFalse(self.fe.correct("hinge", None, CalcTraceRecorder()).missing_length)   # 경첩은 원래 미적용

    def test_errors(self):
        with self.assertRaises(FormErrorError) as cm:
            self.fe.correct("sliding", self.bands[-1].get("upper_mm") + 1, CalcTraceRecorder())
        self.assertEqual(cm.exception.code, "out_of_range")
        with self.assertRaises(FormErrorError) as cm:
            self.fe.correct("sliding", 0, CalcTraceRecorder())
        self.assertEqual(cm.exception.code, "bad_length")


if __name__ == "__main__":
    unittest.main()
