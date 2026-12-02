"""ClearanceCalculator 단위 테스트.

- 수계산 대조: 공차·두께를 직접 정한 예시로 식을 확인한다 (기준값이 아님).
- 판정 기준(최소 요구 유격, 허용 최대 유격, 최소 겹침량)은 기준 데이터(JSON)에서 꺼낸다.
- 합성 사례: 간섭(분체 상한 포함)·덜컹거림·이탈·양호를 판정 엔진까지 통과시켜 기대 등급을 확인한다.
"""

import math
import unittest

from calc_trace_recorder import CalcTraceRecorder
from clearance_calculator import ClearanceCalculator, ClearanceError
from dimension_input import DimensionInput
from joint_type_selector import JointTypeSelector
from judgment_engine import JudgmentEngine
from standards_library import StandardsLibrary
from surface_finish_setter import FinishRange, Layer, SurfaceFinishSetter
from tolerance_assigner import AssignedTolerance, ToleranceAssigner

NONE = FinishRange("slot", "none", "표면처리 없음", None, "", 0.0, Layer(0, 0), Layer(0, 0), False)


def tol(fid, nominal, plus, minus, part=None):
    sym = fid.split(".")[1]
    return AssignedTolerance(fid, sym, sym, part or ("slot" if fid.startswith("slot") else "mate"), nominal, plus,
                             minus, "override", "open", "예시", False)


def tols(H, R):
    """H = {H1: (공칭, +, −), ...}, R = {R1: ...}"""
    out = {f"slot.{k}": tol(f"slot.{k}", *v) for k, v in H.items()}
    out.update({f"slider.{k}": tol(f"slider.{k}", *v) for k, v in R.items()})
    return out


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = StandardsLibrary.load()
        cls.cc = ClearanceCalculator(cls.lib)
        cls.c_req = cls.lib.get("clearance.min.sliding_bar").get("mm")
        cls.c_allow = cls.lib.get("clearance.max.sliding_bar").get("mm")
        cls.o_req = cls.lib.get("overlap.min.sliding_bar").get("mm")


class TestHandCalculation(Case):
    def setUp(self):
        self.t = tols({"H1": (20, 0.1, 0.1), "H2": (10, 0.1, 0.1), "H3": (8, 0.1, 0.1)},
                      {"R1": (19.5, 0.1, 0.1), "R2": (9.6, 0.05, 0.05), "R3": (7.6, 0.1, 0.1)})
        self.a = FinishRange("slot", "powder", "분체 도장", None, "직접 입력", 1.0, Layer(10, 20), Layer(10, 20), False)
        self.tr = CalcTraceRecorder()
        self.r = self.cc.calculate("sliding_bar/sliding", self.t, self.a, NONE, self.tr)

    def test_pair_worst_case_and_coating(self):
        c1 = self.r.pairs["C1"]
        self.assertAlmostEqual(c1.C_nom, 0.5)
        self.assertAlmostEqual(c1.C_max, 20.1 - 19.4)          # 0.7
        self.assertAlmostEqual(c1.C_min, 19.9 - 19.6)          # 0.3
        self.assertAlmostEqual(c1.C_min_eff, 0.3 - 2 * 20 / 1000)   # 0.26
        self.assertAlmostEqual(c1.C_max_eff, 0.7 - 2 * 10 / 1000)   # 0.68

    def test_pair_rss(self):
        c1 = self.r.pairs["C1"]
        center = 0.5 - 2 * 15 / 1000                          # 공차 가운데 − 두께 가운데 보정
        half = math.sqrt(0.1 ** 2 + 0.1 ** 2 + (2 * 5 / 1000) ** 2)
        self.assertAlmostEqual(c1.C_center_eff, center)
        self.assertAlmostEqual(c1.rss_half, half)
        self.assertAlmostEqual(c1.rss_min, center - half)
        self.assertTrue(c1.C_min_eff < c1.rss_min < c1.rss_max < c1.C_max_eff)   # RSS 범위는 최악조건 안쪽

    def test_lateral_takes_smaller_pair_and_vertical_is_c3(self):
        c1, c2, c3 = (self.r.pairs[k] for k in ("C1", "C2", "C3"))
        self.assertAlmostEqual(c2.C_max_eff, 10.1 - 9.55 - 0.02)   # 0.53 < C1 0.68
        self.assertAlmostEqual(self.r.lateral["max_eff"], c2.C_max_eff)
        self.assertEqual(self.r.lateral["governing"], "C2")
        self.assertAlmostEqual(self.r.vertical["max_eff"], c3.C_max_eff)

    def test_overlap(self):
        o = self.r.overlap
        self.assertAlmostEqual(o["nom"], (19.5 - 10) / 2)
        self.assertAlmostEqual(o["min"], (19.4 - 10.1) / 2)
        self.assertAlmostEqual(o["min_eff"], (19.4 - 10.1) / 2 + 10 / 1000)          # 한쪽, 가장 얇은 피막
        self.assertAlmostEqual(o["offset_min_eff"], o["min_eff"] - self.r.lateral["max_eff"] / 2)

    def test_conditions_and_trace(self):
        self.assertEqual(self.r.conditions["clearance_min_ok"]["worst"], 0.26 >= self.c_req)
        self.assertEqual(self.r.conditions["clearance_max_ok"]["worst"],
                         max(self.r.lateral["max_eff"], self.r.vertical["max_eff"]) <= self.c_allow)
        self.assertEqual(self.r.conditions["overlap_ok"]["worst"], self.r.overlap["min_eff"] >= self.o_req)
        for key in ("C1.max", "C1.min_eff", "C3.rss", "lateral_max_eff", "overlap.min_eff", "c_req",
                    "clearance_min_ok", "overlap_ok_rss", "coat.C1.max"):
            self.assertIn(key, self.tr.keys())
        self.assertTrue(self.tr.find("c_req").provisional == self.lib.get("clearance.min.sliding_bar").provisional)

    def test_unsupported_and_missing(self):
        with self.assertRaises(ClearanceError) as cm:
            self.cc.calculate("sliding_bar/two_side_press", self.t, NONE, NONE, CalcTraceRecorder())
        self.assertEqual(cm.exception.code, "not_sliding")
        t = dict(self.t)
        del t["slot.H3"]
        with self.assertRaises(ClearanceError) as cm:
            self.cc.calculate("sliding_bar/sliding", t, NONE, NONE, CalcTraceRecorder())
        self.assertEqual(cm.exception.code, "missing_dimension")


class TestSyntheticCases(Case):
    """합성 사례 (불량 유형별 경계값 + 양호). 치수 공차는 기준 데이터의 압출 공차표(보통·정밀 등급)에서 부여한다."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sel = JointTypeSelector.load(cls.lib)
        cls.di = DimensionInput(cls.sel)
        cls.ta = ToleranceAssigner(cls.lib, cls.sel)
        cls.fs = SurfaceFinishSetter(cls.lib)
        cls.je = JudgmentEngine.load()

    def run_case(self, slot, slider, finish=None, grade=None):
        """grade가 있으면 모든 치수에 그 압출 공차 등급을 지정한다 (없으면 기본 등급 = 보통 공차)."""
        extra = {"grade": grade} if grade else {}
        dims = {f"slot.{k}": {"nominal": v, **extra} for k, v in slot.items()}
        dims.update({f"slider.{k}": {"nominal": v, **extra} for k, v in slider.items()})
        dims.update({"info.slot_ccd": {"nominal": 61}, "info.mate_ccd": {"nominal": 40},
                     "info.engagement": {"nominal": 1000}})
        res = self.di.validate("sliding_bar", "sliding", dims)
        self.assertTrue(res.ok, res.errors)
        tr = CalcTraceRecorder()
        t = self.ta.assign("sliding_bar", "sliding", res.values, tr)
        a = self.fs.resolve(finish or {}, "slot", "슬롯", tr)
        b = self.fs.resolve(finish or {}, "mate", "바", tr)
        r = self.cc.calculate("sliding_bar/sliding", t, a, b, tr)
        return r, self.je.judge("sliding_bar/sliding", r.conditions, "worst_case_rss", tr)

    def good_slider(self, grade="standard", margin=0.05):
        """최악조건 최소 틈새가 최소 요구 유격보다 margin만큼 크도록 맞춘 슬라이더.
        공차는 기준 데이터의 압출 공차표(고른 등급)에서 꺼낸다."""
        t = lambda d, k: self.lib.extrusion_tolerance(d, k, grade).value["tol_mm"]
        H1, H2, H3 = 20.0, 10.0, 8.0
        R1 = H1 - t(H1, "open") - t(18, "closed") - self.c_req - margin
        R2 = H2 - t(H2, "open") - t(9, "wall") - self.c_req - margin
        R3 = H3 - t(H3, "open") - t(7, "wall") - self.c_req - margin
        return {"H1": H1, "H2": H2, "H3": H3, "H_lip": 2.0}, {"R1": R1, "R2": R2, "R3": R3}

    def test_good_case_with_precision_grade_passes(self):
        slot, slider = self.good_slider("precision")
        r, j = self.run_case(slot, slider, grade="precision")
        self.assertEqual(j.grade, "pass", j.to_dict())
        self.assertEqual({r.pairs["C2"].H.grade, r.pairs["C2"].R.grade}, {"precision"})

    def test_standard_grade_spread_fits_allowed_play(self):
        """보통 공차·표면처리 없음에서 좌우(C₂)·위아래(C₃) 틈새 변동 폭 2·(t_H + t_R)이
        허용 최대 유격 − 최소 요구 유격 안에 들어야 최악조건 합격이 가능하다."""
        slot, slider = self.good_slider("standard", margin=0)
        r, j = self.run_case(slot, slider)
        window = self.c_allow - self.c_req
        for key in ("C2", "C3"):
            with self.subTest(pair=key):
                spread = r.pairs[key].C_max - r.pairs[key].C_min
                self.assertLessEqual(spread, window + 1e-9,
                                     f"보통 공차로는 {key} 변동 폭 {spread:.3f} mm가 허용 범위 {window:.3f} mm보다 큽니다")

    def test_standard_grade_at_boundary_passes(self):
        """최소 틈새를 최소 요구 유격에 딱 맞추면 (여유 0) 보통 공차로도 최악조건 합격 (경계값)."""
        slot, slider = self.good_slider("standard", margin=0)
        r, j = self.run_case(slot, slider)
        self.assertEqual(j.grade, "pass", j.to_dict())

    def test_standard_grade_just_over_boundary_is_caution(self):
        """경계에서 틈새를 조금만 키우면 최악조건 최대 틈새가 넘는다. RSS로는 통과해 '주의'."""
        window = self.c_allow - self.c_req
        slot, slider = self.good_slider("standard", margin=0)
        r0, _ = self.run_case(slot, slider)
        spread = max(r0.pairs[k].C_max - r0.pairs[k].C_min for k in ("C2", "C3"))
        slot, slider = self.good_slider("standard", margin=window - spread + 0.01)
        r, j = self.run_case(slot, slider)
        self.assertFalse(r.conditions["clearance_max_ok"]["worst"])
        self.assertTrue(r.conditions["clearance_max_ok"]["rss"])
        self.assertEqual(j.grade, "caution")
        self.assertIn("덜컹거림", j.causes)

    def fit_to_min_clearance(self, slot, slider, finish, grade):
        """표면처리 보정 후 최소 틈새가 최소 요구 유격과 같아지도록 슬라이더 공칭 치수를 옮긴다 (설계자가 공칭을 맞추는 과정)."""
        r, _ = self.run_case(slot, slider, finish, grade)
        moved = dict(slider)
        for key, sym in (("C1", "R1"), ("C2", "R2"), ("C3", "R3")):
            moved[sym] = slider[sym] + (r.pairs[key].C_min_eff - self.c_req)
        return moved

    def test_precision_grade_usable_with_every_finish_for_typical_slot(self):
        """실제 설계 확인: 개구부·높이가 10 mm 이하인 일반 T슬롯이면 정밀 공차로 모든 표면처리 등급
        (두 부품에 같은 처리)에서 최악조건 합격이 가능하다. 설계자는 공칭 치수를 표면처리 두께만큼 옮긴다."""
        grades = [None] + self.lib.ids("coating.grade.")
        for g in grades:
            finish = {"type": self.lib.get(g).get("type"), "grade": g} if g else {}
            with self.subTest(finish=g or "없음"):
                slot, slider = self.good_slider("precision", margin=0)
                slider = self.fit_to_min_clearance(slot, slider, finish, "precision")
                r, j = self.run_case(slot, slider, finish, grade="precision")
                window = self.c_allow - self.c_req
                for key in ("C2", "C3"):
                    spread = r.pairs[key].C_max_eff - r.pairs[key].C_min_eff
                    self.assertLessEqual(spread, window + 1e-9, f"{key} 변동 폭 {spread:.3f} mm")
                self.assertEqual(j.grade, "pass", j.to_dict())

    def test_standard_grade_not_usable_with_coating(self):
        """보통 공차는 여유가 0이라 표면처리(두께 범위가 있는 경우)가 더해지면 최악조건 합격을 할 수 없다."""
        g = "coating.grade.powder.QC12"
        finish = {"type": "powder", "grade": g}
        slot, slider = self.good_slider("standard", margin=0)
        slider = self.fit_to_min_clearance(slot, slider, finish, None)
        r, j = self.run_case(slot, slider, finish)
        self.assertFalse(r.conditions["clearance_max_ok"]["worst"])
        self.assertNotEqual(j.grade, "pass")

    def test_interference_with_powder_max(self):
        slot, slider = self.good_slider("precision")
        r, j = self.run_case(slot, slider, {"type": "powder", "grade": "coating.grade.powder.QC12"}, grade="precision")
        self.assertFalse(r.conditions["clearance_min_ok"]["worst"])
        self.assertLess(r.pairs["C1"].C_min_eff, 0)                 # 분체 상한이면 간섭
        self.assertIn(j.grade, ("fail", "caution"))
        self.assertIn("간섭·뻑뻑함", j.causes)

    def test_rattle_when_max_clearance_too_large(self):
        slot, slider = self.good_slider("precision")
        slider = {k: v - 1.0 for k, v in slider.items()}           # 모든 틈새 +1 mm
        r, j = self.run_case(slot, slider, grade="precision")
        self.assertFalse(r.conditions["clearance_max_ok"]["worst"])
        self.assertIn(j.grade, ("fail", "caution"))
        self.assertIn("덜컹거림", j.causes)

    def test_pullout_when_overlap_small(self):
        slot, slider = self.good_slider("precision")
        slider = {**slider, "R1": slot["H2"] + 2 * self.o_req - 0.2}   # 공칭 겹침량이 기준보다 0.1 작다
        slot = {**slot, "H1": slider["R1"] + 0.35}                       # 머리 폭 틈새는 정상 범위
        r, j = self.run_case(slot, slider, grade="precision")
        self.assertFalse(r.conditions["overlap_ok"]["worst"])
        self.assertFalse(r.conditions["overlap_ok"]["rss"])
        self.assertEqual(j.grade, "fail")
        self.assertIn("이탈", j.causes)


if __name__ == "__main__":
    unittest.main()
