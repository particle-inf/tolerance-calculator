"""CoupledSideLinker 단위 테스트.

- 수계산 대조: 공차·두께를 직접 정한 예시로 ΔC, T_y, 실제 걸림량 범위의 식을 확인한다.
- 기준값(유리 두께 공차, 가스켓 공차·압축 허용 범위, 양측 연동 반영 비율)은 기준 데이터(JSON)에서 꺼낸다.
- 합성 사례: 편측 압입형에서 유리 흔들림·조립 불가·걸림량 범위 밖을 판정 엔진까지 통과시켜 기대 등급을 확인한다.
"""

import math
import unittest

from calc_trace_recorder import CalcTraceRecorder
from clearance_calculator import ClearanceCalculator
from coupled_side_linker import CoupledSideLinker, CouplingError
from judgment_engine import JudgmentEngine
from standards_library import StandardsLibrary
from surface_finish_setter import FinishRange, Layer
from tolerance_assigner import AssignedTolerance

NONE_A = FinishRange("slot", "none", "표면처리 없음", None, "", 0.0, Layer(0, 0), Layer(0, 0), False)
NONE_B = FinishRange("mate", "none", "표면처리 없음", None, "", 0.0, Layer(0, 0), Layer(0, 0), False)
POWDER_A = FinishRange("slot", "powder", "분체", None, "직접", 1.0, Layer(60, 200), Layer(40, 120), True)
POWDER_B = FinishRange("mate", "powder", "분체", None, "직접", 1.0, Layer(60, 200), Layer(60, 200), False)


def tol(fid, nominal, t):
    sym = fid.split(".")[1]
    part = "slot" if fid.startswith(("slot", "catch")) else "mate"
    return AssignedTolerance(fid, sym, sym, part, nominal, t, t, "override", "open", "예시", False)


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = StandardsLibrary.load()
        cls.cs = CoupledSideLinker(cls.lib)
        cls.cc = ClearanceCalculator(cls.lib)
        cls.je = JudgmentEngine.load()
        cls.t8 = cls.lib.glass_tolerance(8).value["tol_mm"]
        cls.tk = cls.lib.get("gasket.section_tol").get("tol_mm")
        rng = cls.lib.get("gasket.compression_range")
        cls.allow = rng.get("max_mm") - rng.get("min_mm")
        cls.ratio = cls.lib.get("coupling.ratio").get("ratio")

    def clearance(self, t_slot=0.1, t_bar=0.1, gap=0.3, finish=(NONE_A, NONE_B)):
        """H₁ 20, H₂ 10, H₃ 8 슬롯과 최소 틈새가 gap인 슬라이더."""
        H = {"H1": 20.0, "H2": 10.0, "H3": 8.0}
        t = {f"slot.{k}": tol(f"slot.{k}", v, t_slot) for k, v in H.items()}
        for k, h in (("R1", "H1"), ("R2", "H2"), ("R3", "H3")):
            t[f"slider.{k}"] = tol(f"slider.{k}", H[h] - t_slot - t_bar - gap, t_bar)
        return self.cc.calculate("sliding_bar/one_side_press", t, *finish, CalcTraceRecorder())


class TestSlidingSide(Case):
    def test_delta_c_hand_calculation(self):
        clr = self.clearance()
        tr = CalcTraceRecorder()
        out = self.cs.sliding_side(clr, 8, tr)
        lat = clr.lateral
        expected = (lat["max_eff"] - lat["min_eff"]) + 2 * self.t8 + 2 * self.tk
        self.assertAlmostEqual(out["values"]["delta_C"], expected)
        self.assertAlmostEqual(lat["max_eff"] - lat["min_eff"], 2 * (0.1 + 0.1))   # 한 쌍 변동 폭
        h = (lat["rss_max"] - lat["rss_min"]) / 2
        self.assertAlmostEqual(out["values"]["delta_C_rss"], 2 * math.sqrt(h * h + self.t8 ** 2 + self.tk ** 2))
        self.assertAlmostEqual(out["values"]["compression_allow"], self.allow)
        self.assertEqual(tr.find("delta_C").unit, "CoupledSideLinker")

    def test_glass_fit_fails_when_spread_exceeds_compression_range(self):
        """합성 사례: 슬라이딩측 공차가 커서 ΔC가 가스켓 압축 허용 범위를 넘으면 유리 흔들림."""
        t = (self.allow - 2 * self.t8 - 2 * self.tk) / 4 + 0.05        # ΔC가 허용 범위보다 0.2 크게
        out = self.cs.sliding_side(self.clearance(t_slot=t, t_bar=t), 8, CalcTraceRecorder())
        self.assertFalse(out["conditions"]["glass_fit_ok"]["worst"])
        out = self.cs.sliding_side(self.clearance(), 8, CalcTraceRecorder())
        self.assertTrue(out["conditions"]["glass_fit_ok"]["worst"])

    def test_assembly_needs_non_negative_min_clearance(self):
        out = self.cs.sliding_side(self.clearance(gap=-0.05), 8, CalcTraceRecorder())
        self.assertFalse(out["conditions"]["slide_assembly_ok"]["worst"])
        out = self.cs.sliding_side(self.clearance(gap=0.0), 8, CalcTraceRecorder())
        self.assertTrue(out["conditions"]["slide_assembly_ok"]["worst"])          # 경계값: 틈새 0

    def test_unknown_glass(self):
        with self.assertRaises(CouplingError) as cm:
            self.cs.sliding_side(self.clearance(), 10, CalcTraceRecorder())
        self.assertEqual(cm.exception.code, "unknown_glass")


class TestUndercutStack(Case):
    def test_stack_hand_calculation_without_finish(self):
        clr = self.clearance()
        st = self.cs.undercut_stack(tol("catch.Hy", 12, 0.25), tol("hook.Rt", 6, 0.2), NONE_A, NONE_B, clr,
                                    CalcTraceRecorder())
        couple = self.ratio * clr.lateral["max_eff"] / 2
        self.assertAlmostEqual(st.T_y, 0.25 + 0.2 + 0 + couple)
        self.assertAlmostEqual(st.T_y_rss, math.sqrt(0.25 ** 2 + 0.2 ** 2 + couple ** 2))
        self.assertEqual(st.coat_center, 0.0)

    def test_stack_without_sliding_side(self):
        """양측 압입형: 슬라이딩측 유격 항이 없다."""
        st = self.cs.undercut_stack(tol("catch.Hy", 12, 0.25), tol("hook.Rt", 6, 0.2), POWDER_A, POWDER_B, None,
                                    CalcTraceRecorder())
        coat_half = ((120 - 40) + (200 - 60)) / 2 / 1000
        self.assertEqual(len(st.components), 3)
        self.assertAlmostEqual(st.T_y, 0.25 + 0.2 + coat_half)

    def test_stack_with_powder_uses_slot_inner_face(self):
        clr = self.clearance(finish=(POWDER_A, POWDER_B))
        st = self.cs.undercut_stack(tol("catch.Hy", 12, 0.25), tol("hook.Rt", 6, 0.2), POWDER_A, POWDER_B, clr,
                                    CalcTraceRecorder())
        coat_half = ((120 - 40) + (200 - 60)) / 2 / 1000          # 슬롯은 채널 안쪽 면 (40~120 µm)
        couple = self.ratio * clr.lateral["max_eff"] / 2
        self.assertAlmostEqual(st.T_y, 0.25 + 0.2 + coat_half + couple)
        self.assertAlmostEqual(st.coat_center, ((40 + 120) / 2 + (60 + 200) / 2) / 1000)


class TestUndercutRange(Case):
    def stack(self):
        return self.cs.undercut_stack(tol("catch.Hy", 12, 0.25), tol("hook.Rt", 6, 0.2), POWDER_A, POWDER_B,
                                      self.clearance(finish=(POWDER_A, POWDER_B)), CalcTraceRecorder())

    def test_drawing_value_plus_coating_center(self):
        st = self.stack()
        out = self.cs.undercut_range(st, 1.0, 9.9, 0.1, 5.0, CalcTraceRecorder())
        self.assertEqual(out["source"], "drawing")
        self.assertAlmostEqual(out["y_center"], 1.0 + st.coat_center)
        self.assertAlmostEqual(out["y_act_min"], 1.0 + st.coat_center - st.T_y)
        self.assertAlmostEqual(out["y_act_max"], 1.0 + st.coat_center + st.T_y)

    def test_auto_value_tells_drawing_value(self):
        st = self.stack()
        out = self.cs.undercut_range(st, None, 2.0, 0.1, 5.0, CalcTraceRecorder())
        self.assertEqual(out["source"], "auto")
        self.assertAlmostEqual(out["y_center"], 2.0)
        self.assertAlmostEqual(out["y_drawing"], 2.0 - st.coat_center)

    def test_limits(self):
        """합성 사례: 실제 걸림량이 y_min 아래면 잔류 걸림량 부족, y_max 위면 훅 균열 위험."""
        st = self.stack()
        y_min, y_max = 0.5, 0.5 + 2 * st.T_y + 0.2
        ok = self.cs.undercut_range(st, None, y_min + st.T_y + 0.1, y_min, y_max, CalcTraceRecorder())["conditions"]
        self.assertTrue(ok["undercut_min_ok"]["worst"] and ok["undercut_max_ok"]["worst"])
        low = self.cs.undercut_range(st, None, y_min + st.T_y - 0.01, y_min, y_max, CalcTraceRecorder())["conditions"]
        self.assertFalse(low["undercut_min_ok"]["worst"])
        high = self.cs.undercut_range(st, None, y_max - st.T_y + 0.01, y_min, y_max, CalcTraceRecorder())["conditions"]
        self.assertFalse(high["undercut_max_ok"]["worst"])
        rules = {c["key"]: c for c in self.je.rules["methods"]["sliding_bar/one_side_press"]["conditions"]}
        self.assertEqual(rules["undercut_min_ok"]["cause"], "잔류 걸림량 부족")
        self.assertEqual(rules["undercut_max_ok"]["cause"], "훅 균열 위험")


if __name__ == "__main__":
    unittest.main()
