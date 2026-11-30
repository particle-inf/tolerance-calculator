"""UndercutCalculator 단위 테스트.

기대값은 임시값 파일(data/provisional_values.json)의 expected_results에서 꺼낸다.
값은 기대값 표의 표시 자리수로 반올림해 비교한다.
"""

import copy
import json
import math
import unittest

from calc_trace_recorder import CalcTraceRecorder
from standards_library import DEFAULT_PATH, StandardsLibrary
from undercut_calculator import UndercutCalculator, UndercutError, UndercutInput


def library_with(change):
    data = json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))
    for v in data["values"]:
        change(v)
    return StandardsLibrary(data)


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = StandardsLibrary.load()
        cls.exp = cls.lib.expected_results()
        cls.a = cls.exp["assumptions"]
        cls.alloy = cls.lib.get(cls.a["material"]).get("alloy_temper")

    def run_case(self, c, lib=None, b=None, T_y=None):
        tr = CalcTraceRecorder()
        inp = UndercutInput(self.alloy, c["L_mm"], c["t_mm"],
                            self.a["b_mm"] if b is None else b, self.a["T_y_mm"] if T_y is None else T_y)
        return UndercutCalculator(lib or self.lib).calculate(inp, tr), tr


class TestExpectedResults(Case):
    def test_values_match_expected_table(self):
        self.assertEqual(self.lib.get("undercut.K_sb").get("judgment"), self.a["K_sb"])
        for c in self.exp["cases"]:
            with self.subTest(L=c["L_mm"], t=c["t_mm"]):
                r, _ = self.run_case(c)
                self.assertEqual(round(r.y_e, 3), c["y_e_mm"])
                self.assertEqual(round(r.y_eff_max, 3), c["y_eff_max_mm"])
                self.assertEqual(round(r.y_eff_max_ref, 3), c["y_eff_max_ref_Ksb_1_5_mm"])
                self.assertEqual(round(r.y_max, 2), c["y_max_mm"])
                self.assertEqual(round(r.y_min, 2), c["y_min_mm"])

    def test_conditions_match_expected_causes(self):
        for c in self.exp["cases"]:
            with self.subTest(L=c["L_mm"], t=c["t_mm"]):
                r, _ = self.run_case(c)
                self.assertEqual(not r.retention_possible, "잔류 걸림량 부족" in c["causes"])
                self.assertEqual(not r.range_ok, "공차 범위 부족" in c["causes"])

    def test_every_value_is_traced_with_formula(self):
        r, tr = self.run_case(self.exp["cases"][0])
        for key in ("material", "y_e", "y_eff_max", "y_eff_max_ref", "y_max", "F_req", "y_ret", "y_req",
                    "y_min", "retention_possible", "range_ok"):
            with self.subTest(key=key):
                e = tr.find(key)
                self.assertEqual(e.unit, "UndercutCalculator")
                self.assertTrue(e.formula and e.substituted)
        self.assertTrue(tr.find("y_e").sources)            # 재질표 출처
        mat = self.lib.material(self.alloy, r.inp.t_mm)
        self.assertEqual(tr.find("y_e").provisional, mat.provisional)
        self.assertEqual(tr.find("y_e").sources, tuple(mat.sources))
        self.assertIn("균열 측", tr.find("y_max").note)    # y_max 경고


class TestRules(Case):
    def test_required_force_is_per_mm_so_width_does_not_change_y_ret(self):
        c = self.exp["cases"][0]
        r1, _ = self.run_case(c, b=1.0)
        r20, _ = self.run_case(c, b=20.0)
        self.assertAlmostEqual(r1.y_ret, r20.y_ret, places=12)

    def test_hook_thickness_selects_material_band(self):
        bands = sorted((self.lib.get(i) for i in self.lib.ids("material.")), key=lambda v: v.get("thickness_upto_mm"))
        thick = bands[1]
        t = (thick.get("thickness_over_mm") + thick.get("thickness_upto_mm")) / 2
        r, tr = self.run_case({"L_mm": 50, "t_mm": t})
        self.assertEqual(r.sigma_y, thick.get("sigma_y_MPa"))
        self.assertIn(thick.id, tr.find("material").value)

    def test_small_y_min_std_lets_y_ret_govern(self):
        lib = library_with(lambda v: v["value"].update(mm=0.001) if v["id"] == "undercut.y_min_std" else None)
        r, _ = self.run_case(self.exp["cases"][1], lib=lib)
        self.assertAlmostEqual(r.y_req, r.y_ret)
        self.assertGreater(r.y_ret, 0.001)

    def test_self_locking_retaining_face(self):
        lib = library_with(lambda v: v["value"].update(beta_deg=80) if v["id"] == "undercut.friction_angles" else None)
        r, tr = self.run_case(self.exp["cases"][0], lib=lib)
        self.assertEqual(r.y_ret, 0.0)
        self.assertIn("자기 잠김", tr.find("y_ret").formula)

    def test_zero_tolerance_and_tight_range(self):
        c = self.exp["cases"][2]
        r0, _ = self.run_case(c, T_y=0.0)
        self.assertTrue(r0.range_ok)
        half = (r0.y_max - r0.y_min) / 2
        self.assertTrue(self.run_case(c, T_y=half)[0].range_ok)            # 경계값: 같으면 통과
        self.assertFalse(self.run_case(c, T_y=half + 0.001)[0].range_ok)

    def test_invalid_inputs(self):
        calc = UndercutCalculator(self.lib)
        for inp in (UndercutInput(self.alloy, 0, 1), UndercutInput(self.alloy, 10, -1),
                    UndercutInput(self.alloy, 10, 1, b_mm=0), UndercutInput(self.alloy, 10, 1, T_y_mm=-0.1),
                    UndercutInput(self.alloy, math.nan, 1), UndercutInput("", 10, 1)):
            with self.subTest(inp=inp), self.assertRaises(UndercutError) as c:
                calc.calculate(inp, CalcTraceRecorder())
            self.assertEqual(c.exception.code, "bad_input")


class TestDeformation(Case):
    def test_residual_and_permanent_set(self):
        r, tr = self.run_case(self.exp["cases"][1])
        big = UndercutCalculator(self.lib).deformation(r, r.y_max, tr, "max", "y_max")
        self.assertAlmostEqual(big["y_eff"], r.y_eff_max)
        self.assertAlmostEqual(big["y_p"], r.y_max - r.y_eff_max)
        self.assertAlmostEqual(big["root_strain_pct"], r.eps_p_allow * 100)  # y_max에서는 허용 변형률과 같다
        small = UndercutCalculator(self.lib).deformation(r, r.y_eff_max / 2, tr, "s", "작은 값")
        self.assertEqual(small["y_p"], 0.0)                                  # 탄성 범위면 영구 변형 없음
        self.assertTrue(tr.find("y_p_max").note)


if __name__ == "__main__":
    unittest.main()
