"""UndercutNominal 단위 테스트. 기대값은 임시값 파일의 expected_results에서 꺼낸다."""

import unittest

from calc_trace_recorder import CalcTraceRecorder
from standards_library import StandardsLibrary
from undercut_calculator import UndercutCalculator, UndercutInput
from undercut_nominal import NominalError, UndercutNominal


class TestNominal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = StandardsLibrary.load()
        cls.exp = cls.lib.expected_results()
        cls.a = cls.exp["assumptions"]
        cls.alloy = cls.lib.get(cls.a["material"]).get("alloy_temper")

    def decide(self, c, method):
        tr = CalcTraceRecorder()
        r = UndercutCalculator(self.lib).calculate(
            UndercutInput(self.alloy, c["L_mm"], c["t_mm"], self.a["b_mm"], self.a["T_y_mm"]), tr)
        return r, UndercutNominal().decide(r, method, tr), tr

    def test_both_methods_match_expected_table(self):
        for c in self.exp["cases"]:
            for method in ("A", "B"):
                with self.subTest(L=c["L_mm"], t=c["t_mm"], method=method):
                    _, n, _ = self.decide(c, method)
                    self.assertEqual(round(n.nominal_A, 2), c["y_nom_A_mm"])
                    self.assertEqual(round(n.nominal_B, 2), c["y_nom_B_mm"])

    def test_applied_and_other(self):
        c = self.exp["cases"][1]
        _, a, _ = self.decide(c, "A")
        _, b, tr = self.decide(c, "B")
        self.assertEqual((a.applied, a.other), (a.nominal_A, a.nominal_B))
        self.assertEqual((b.applied, b.other), (b.nominal_B, b.nominal_A))
        self.assertEqual(tr.find("method").value, "B")

    def test_method_B_keeps_y_min_at_worst_case(self):
        for c in self.exp["cases"]:
            with self.subTest(L=c["L_mm"], t=c["t_mm"]):
                r, n, _ = self.decide(c, "B")
                self.assertAlmostEqual(n.y_low, r.y_min)
                self.assertEqual(n.within, r.range_ok)   # B는 공통 조건과 같은 결과

    def test_method_A_is_centered(self):
        for c in self.exp["cases"]:
            with self.subTest(L=c["L_mm"], t=c["t_mm"]):
                r, n, _ = self.decide(c, "A")
                self.assertAlmostEqual(n.applied - r.y_min, r.y_max - n.applied)
                self.assertEqual(n.within, r.range_ok)

    def test_bad_method(self):
        r, _, tr = self.decide(self.exp["cases"][0], "A")
        with self.assertRaises(NominalError) as c:
            UndercutNominal().decide(r, "C", tr)
        self.assertEqual(c.exception.code, "bad_method")


if __name__ == "__main__":
    unittest.main()
