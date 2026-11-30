"""ForceEstimator 단위 테스트. 기대값은 임시값 파일의 expected_results에서 꺼낸다."""

import json
import math
import unittest

from calc_trace_recorder import CalcTraceRecorder
from force_estimator import ForceEstimator
from standards_library import DEFAULT_PATH, StandardsLibrary
from undercut_calculator import UndercutCalculator, UndercutInput


def library_with(value_id, **changes):
    data = json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))
    for v in data["values"]:
        if v["id"] == value_id:
            v["value"].update(changes)
    return StandardsLibrary(data)


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = StandardsLibrary.load()
        cls.exp = cls.lib.expected_results()
        cls.a = cls.exp["assumptions"]
        cls.alloy = cls.lib.get(cls.a["material"]).get("alloy_temper")

    def result(self, c, lib=None, b=None):
        tr = CalcTraceRecorder()
        r = UndercutCalculator(lib or self.lib).calculate(
            UndercutInput(self.alloy, c["L_mm"], c["t_mm"], b or self.a["b_mm"], self.a["T_y_mm"]), tr)
        return r, tr


class TestInsertion(Case):
    def test_w_ins_at_y_max_matches_expected(self):
        for c in self.exp["cases"]:
            with self.subTest(L=c["L_mm"], t=c["t_mm"]):
                r, tr = self.result(c)
                f = ForceEstimator().insertion(r, r.y_max, tr, "max", "y_max")
                self.assertEqual(round(f["W_ins_per_mm"], 2), c["W_ins_N_per_mm"])
                self.assertTrue(f["plastic_cap"])      # 실제 걸림량에서는 소성 상한에 머문다
                self.assertIn("상한", tr.find("P_max").note)

    def test_elastic_below_yield(self):
        r, tr = self.result(self.exp["cases"][1])
        f = ForceEstimator().insertion(r, r.y_e / 2, tr, "s", "작은 처짐")
        self.assertFalse(f["plastic_cap"])
        self.assertAlmostEqual(f["P"], r.inp.b_mm * r.inp.t_mm ** 3 * r.E * (r.y_e / 2) / (4 * r.inp.L_mm ** 3))

    def test_force_scales_with_width_but_per_mm_does_not(self):
        c = self.exp["cases"][0]
        r1, t1 = self.result(c, b=1.0)
        r10, t10 = self.result(c, b=10.0)
        f1 = ForceEstimator().insertion(r1, r1.y_max, t1, "m", "y_max")
        f10 = ForceEstimator().insertion(r10, r10.y_max, t10, "m", "y_max")
        self.assertAlmostEqual(f10["W_ins_N"], 10 * f1["W_ins_N"])
        self.assertAlmostEqual(f10["W_ins_per_mm"], f1["W_ins_per_mm"])

    def test_self_locking_insertion_face(self):
        lib = library_with("undercut.friction_angles", alpha_deg=80)
        r, tr = self.result(self.exp["cases"][0], lib=lib)
        f = ForceEstimator().insertion(r, r.y_max, tr, "m", "y_max")
        self.assertTrue(f["self_locking"])
        self.assertEqual(f["W_ins_per_mm"], math.inf)


class TestHandAssembly(Case):
    def test_matches_expected_causes(self):
        hand = self.lib.get("undercut.hand_assembly_limit")
        for c in self.exp["cases"]:
            with self.subTest(L=c["L_mm"], t=c["t_mm"]):
                r, tr = self.result(c)
                fe = ForceEstimator()
                ok = fe.hand_assembly(fe.insertion(r, r.y_max, tr, "max", "y_max"), hand.get("N_per_mm"), tr,
                                      hand.source, hand.provisional)
                self.assertEqual(not ok, "손 조립 곤란" in c["causes"])
                self.assertEqual(tr.find("hand_ok").provisional, hand.provisional)

    def test_boundary_equal_is_ok(self):
        r, tr = self.result(self.exp["cases"][1])
        fe = ForceEstimator()
        ins = fe.insertion(r, r.y_max, tr, "m", "y_max")
        self.assertTrue(fe.hand_assembly(ins, ins["W_ins_per_mm"], tr))
        self.assertFalse(fe.hand_assembly(ins, ins["W_ins_per_mm"] - 0.001, tr))


class TestPullout(Case):
    def test_pullout_at_y_ret_equals_required_force(self):
        # y_min,std를 아주 작게 하면 y_req = y_ret. 그 걸림량에서의 이탈력은 요구 이탈력과 같아야 한다 (식의 역관계)
        lib = library_with("undercut.y_min_std", mm=0.001)
        r, tr = self.result(self.exp["cases"][1], lib=lib, b=5.0)
        f = ForceEstimator().pullout(r, r.y_ret, tr, "ret", "y_ret")
        self.assertAlmostEqual(f["W_out_N"], r.W_req * r.inp.b_mm, places=9)
        self.assertAlmostEqual(f["W_out_per_mm"], r.W_req, places=9)

    def test_pullout_grows_with_residual_undercut(self):
        r, tr = self.result(self.exp["cases"][1])
        fe = ForceEstimator()
        small = fe.pullout(r, r.y_eff_max / 2, tr, "a", "작음")["W_out_N"]
        large = fe.pullout(r, r.y_eff_max, tr, "b", "큼")["W_out_N"]
        self.assertGreater(large, small)

    def test_self_locking_retaining_face(self):
        lib = library_with("undercut.friction_angles", beta_deg=80)
        r, tr = self.result(self.exp["cases"][0], lib=lib)
        self.assertTrue(ForceEstimator().pullout(r, r.y_eff_max, tr, "x", "x")["self_locking"])


if __name__ == "__main__":
    unittest.main()
