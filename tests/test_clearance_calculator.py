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
from form_error_corrector import FormErrorCorrector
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
        self.assertEqual(cm.exception.code, "not_supported")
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
        cls.fe = FormErrorCorrector(cls.lib)
        cls.length = 1000.0                                          # 결합 길이 ℓ (mm)
        cls.delta = sum(cls.lib.form_error(cls.length).value.values())   # 진직도 + 비틀림

    def run_case(self, slot, slider, finish=None, grade=None):
        """화면과 같은 순서로 계산한다: 공차 부여 → 표면처리 → 진직도·비틀림(결합 길이 ℓ) → 틈새 → 판정.
        grade가 있으면 모든 치수에 그 압출 공차 등급을 지정한다 (없으면 기본 등급 = 보통 공차)."""
        extra = {"grade": grade} if grade else {}
        dims = {f"slot.{k}": {"nominal": v, **extra} for k, v in slot.items()}
        dims.update({f"slider.{k}": {"nominal": v, **extra} for k, v in slider.items()})
        dims.update({"info.slot_ccd": {"nominal": 61}, "info.mate_ccd": {"nominal": 40},
                     "info.engagement": {"nominal": self.length}})
        res = self.di.validate("sliding_bar", "sliding", dims)
        self.assertTrue(res.ok, res.errors)
        tr = CalcTraceRecorder()
        t = self.ta.assign("sliding_bar", "sliding", res.values, tr)
        a = self.fs.resolve(finish or {}, "slot", "슬롯", tr)
        b = self.fs.resolve(finish or {}, "mate", "바", tr)
        form = self.fe.correct("sliding", self.length, tr)
        r = self.cc.calculate("sliding_bar/sliding", t, a, b, tr, form)
        return r, self.je.judge("sliding_bar/sliding", r.conditions, "worst_case_rss", tr)

    def good_slider(self, grade="standard", margin=0.05):
        """최악조건 최소 틈새(진직도·비틀림 포함)가 최소 요구 유격보다 margin만큼 크도록 맞춘 슬라이더.
        공차는 기준 데이터의 압출 공차표(고른 등급)에서 꺼낸다."""
        t = lambda d, k: self.lib.extrusion_tolerance(d, k, grade).value["tol_mm"]
        H1, H2, H3 = 20.0, 10.0, 8.0
        gap = self.c_req + margin + self.delta
        R1 = H1 - t(H1, "open") - t(18, "closed") - gap
        R2 = H2 - t(H2, "open") - t(9, "wall") - gap
        R3 = H3 - t(H3, "open") - t(7, "wall") - gap
        return {"H1": H1, "H2": H2, "H3": H3, "H_lip": 2.0}, {"R1": R1, "R2": R2, "R3": R3}

    def test_good_case_with_precision_grade_passes(self):
        slot, slider = self.good_slider("precision")
        r, j = self.run_case(slot, slider, grade="precision")
        self.assertEqual(j.grade, "pass", j.to_dict())
        self.assertEqual({r.pairs["C2"].H.grade, r.pairs["C2"].R.grade}, {"precision"})

    def spread_with_form(self, r, key):
        """최악조건 틈새 변동 폭 (표면처리·진직도·비틀림 포함) = C_max,eff − C_min,eff."""
        return r.pairs[key].C_max_eff - r.pairs[key].C_min_eff

    def test_standard_grade_spread_alone_fits_allowed_play(self):
        """보통 공차·표면처리 없음의 치수 공차만의 변동 폭 2·(t_H + t_R)은 허용 범위(허용 최대 − 최소 요구) 안이다."""
        slot, slider = self.good_slider("standard", margin=0)
        r, j = self.run_case(slot, slider)
        window = self.c_allow - self.c_req
        for key in ("C2", "C3"):
            with self.subTest(pair=key):
                self.assertLessEqual(r.pairs[key].C_max - r.pairs[key].C_min, window + 1e-9)

    def test_standard_grade_fails_once_form_error_is_added(self):
        """보통 공차는 여유가 0이라, 진직도·비틀림(결합 길이 ℓ)이 최소 틈새를 줄이면 최악조건 합격을 할 수 없다.
        최소 틈새를 기준에 딱 맞추면 최대 틈새가 δ만큼 넘쳐 '덜컹거림'이 된다."""
        self.assertGreater(self.delta, 0)
        slot, slider = self.good_slider("standard", margin=0)
        r, j = self.run_case(slot, slider)
        self.assertTrue(r.conditions["clearance_min_ok"]["worst"])
        self.assertFalse(r.conditions["clearance_max_ok"]["worst"])
        self.assertNotEqual(j.grade, "pass")
        self.assertIn("덜컹거림", j.causes)
        window = self.c_allow - self.c_req
        self.assertGreater(self.spread_with_form(r, "C2"), window)

    def test_form_error_reduces_only_min_clearance(self):
        slot, slider = self.good_slider("precision")
        r, _ = self.run_case(slot, slider, grade="precision")
        for key, p in r.pairs.items():
            with self.subTest(pair=key):
                self.assertAlmostEqual(p.form_delta, self.delta)
                self.assertAlmostEqual(p.C_min_eff, p.C_min - p.coat.reduce_max - self.delta)
                self.assertAlmostEqual(p.C_max_eff, p.C_max - p.coat.reduce_min)       # 최대 틈새는 그대로
                self.assertAlmostEqual(p.rss_min, p.C_center_eff - p.rss_half - self.delta)
        self.assertTrue(r.form["applied"])
        self.assertTrue(any("진직도·비틀림" in n for n in r.notes))

    def fit_to_min_clearance(self, slot, slider, finish, grade):
        """표면처리 보정 후 최소 틈새가 최소 요구 유격과 같아지도록 슬라이더 공칭 치수를 옮긴다 (설계자가 공칭을 맞추는 과정)."""
        r, _ = self.run_case(slot, slider, finish, grade)
        moved = dict(slider)
        for key, sym in (("C1", "R1"), ("C2", "R2"), ("C3", "R3")):
            moved[sym] = slider[sym] + (r.pairs[key].C_min_eff - self.c_req)
        return moved

    def test_precision_grade_real_design_by_finish(self):
        """실제 설계 확인 (결합 길이 ℓ, 두 부품에 같은 표면처리, 개구부·높이 10 mm 이하 T슬롯).
        설계자가 공칭 치수를 표면처리·진직도만큼 옮겼을 때, 최악조건 변동 폭(표면처리·진직도·비틀림 포함)이
        허용 범위 안이면 합격, 넘으면 합격할 수 없다. 표면처리 없음·아노다이징·불소는 정밀 공차로 합격해야 한다."""
        window = self.c_allow - self.c_req
        must_pass = {None} | {g for g in self.lib.ids("coating.grade.") if self.lib.get(g).get("type") != "powder"}
        for g in [None] + self.lib.ids("coating.grade."):
            finish = {"type": self.lib.get(g).get("type"), "grade": g} if g else {}
            with self.subTest(finish=g or "없음"):
                slot, slider = self.good_slider("precision", margin=0)
                slider = self.fit_to_min_clearance(slot, slider, finish, "precision")
                r, j = self.run_case(slot, slider, finish, grade="precision")
                fits = all(self.spread_with_form(r, k) <= window + 1e-9 for k in ("C2", "C3"))
                self.assertEqual(j.grade == "pass", fits, j.to_dict())
                if g in must_pass:
                    self.assertTrue(fits, f"{g or '없음'}: 변동 폭 {self.spread_with_form(r, 'C2'):.3f} mm")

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


class TestHardwareCases(Case):
    """하드웨어 슬라이딩·경첩 결합 합성 사례. 슬롯은 압출 공차표(보통 공차), 하드웨어는 도면 공차."""

    T_HW = 0.05      # 하드웨어 도면 공차 (예시, ±)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sel = JointTypeSelector.load(cls.lib)
        cls.di = DimensionInput(cls.sel)
        cls.ta = ToleranceAssigner(cls.lib, cls.sel)
        cls.fs = SurfaceFinishSetter(cls.lib)
        cls.je = JudgmentEngine.load()
        cls.fe = FormErrorCorrector(cls.lib)
        get = lambda i: cls.lib.get(i).get("mm")
        cls.hw = {"c_req": get("clearance.min.hardware"), "c_allow": get("clearance.max.hardware"),
                  "o_req": get("overlap.min.hardware"), "c_insert": get("clearance.min_insert.hinge")}

    def run_hw(self, method, slot, mate, length=100.0):
        sec = "hardware" if method == "sliding" else "hinge"
        dims = {f"slot.{k}": {"nominal": v} for k, v in slot.items()}
        dims.update({f"{sec}.{k}": {"nominal": v, "tol_plus": self.T_HW, "tol_minus": self.T_HW} for k, v in mate.items()})
        dims.update({"info.slot_ccd": {"nominal": 61}, "info.engagement": {"nominal": length}})
        res = self.di.validate("hardware", method, dims)
        self.assertTrue(res.ok, res.errors)
        tr = CalcTraceRecorder()
        t = self.ta.assign("hardware", method, res.values, tr)
        a = self.fs.resolve({}, "slot", "슬롯", tr)
        b = self.fs.resolve({}, "mate", "하드웨어", tr)
        form = self.fe.correct(method, length, tr)
        rule = f"hardware/{method}"
        r = self.cc.calculate(rule, t, a, b, tr, form)
        return r, self.je.judge(rule, r.conditions, "worst_case_rss", tr), form

    def slot_tol(self, d):
        return self.lib.extrusion_tolerance(d, "open").value["tol_mm"]

    def test_hardware_sliding_good_passes_with_form_error(self):
        slot = {"H1": 20.0, "H2": 10.0, "H3": 8.0, "H_lip": 2.0}
        delta = sum(self.lib.form_error(100).value.values())
        gap = self.hw["c_req"] + 0.1 + delta
        mate = {k: slot[h] - self.slot_tol(slot[h]) - self.T_HW - gap for k, h in (("R1", "H1"), ("R2", "H2"), ("R3", "H3"))}
        r, j, form = self.run_hw("sliding", slot, mate)
        self.assertTrue(form.applied)
        self.assertEqual(j.grade, "pass", j.to_dict())
        self.assertAlmostEqual(r.pairs["C2"].C_min_eff, self.hw["c_req"] + 0.1)
        self.assertEqual(r.pairs["C1"].R.origin, "drawing")

    def test_hardware_sliding_pullout_when_overlap_small(self):
        slot = {"H1": 20.0, "H2": 10.0, "H3": 8.0, "H_lip": 2.0}
        mate = {"R1": 10.0 + 2 * self.hw["o_req"] - 0.4, "R2": 9.0, "R3": 7.0}     # 공칭 겹침량이 기준보다 0.2 작다
        r, j, _ = self.run_hw("sliding", slot, mate)
        self.assertFalse(r.conditions["overlap_ok"]["worst"])
        self.assertEqual(j.grade, "fail")
        self.assertIn("빠짐", j.causes)

    def hinge_mate(self, slot, insert_gap):
        return {"R1": slot["H1"] - self.slot_tol(slot["H1"]) - self.T_HW - self.hw["c_insert"] - 0.2,
                "R2": slot["H2"] - self.slot_tol(slot["H2"]) - self.T_HW - insert_gap}

    def test_hinge_good_passes_without_form_error(self):
        slot = {"H1": 20.0, "H2": 10.0, "H3": 8.0, "H_lip": 2.0}
        r, j, form = self.run_hw("hinge", slot, self.hinge_mate(slot, self.hw["c_insert"] + 0.2), length=1000)
        self.assertFalse(form.applied)                                  # 경첩에는 진직도·비틀림을 쓰지 않는다
        self.assertEqual(set(r.pairs), {"C1", "C2"})
        self.assertIsNone(r.vertical)
        self.assertEqual(set(r.conditions), {"insert_clearance_ok", "clearance_max_ok", "overlap_ok"})
        self.assertEqual(j.grade, "pass", j.to_dict())

    def test_hinge_insert_clearance_below_minimum_fails(self):
        """합성 사례: 경첩 삽입 틈새 < 최소 → 삽입 불가, 불합격."""
        slot = {"H1": 20.0, "H2": 10.0, "H3": 8.0, "H_lip": 2.0}
        r, j, _ = self.run_hw("hinge", slot, self.hinge_mate(slot, self.hw["c_insert"] - 0.1))
        self.assertFalse(r.conditions["insert_clearance_ok"]["worst"])
        self.assertFalse(r.conditions["insert_clearance_ok"]["rss"])
        self.assertEqual(j.grade, "fail")
        self.assertIn("삽입 불가", j.causes)

    def test_hinge_wobble_over_limit(self):
        slot = {"H1": 20.0, "H2": 10.0, "H3": 8.0, "H_lip": 2.0}
        mate = self.hinge_mate(slot, self.hw["c_insert"] + 0.2)
        mate = {k: v - self.hw["c_allow"] for k, v in mate.items()}       # 모든 틈새 + 허용 흔들림
        mate["R1"] = max(mate["R1"], 10.0 + 2 * self.hw["o_req"] + 0.5)  # 겹침량은 충분하게
        r, j, _ = self.run_hw("hinge", slot, mate)
        self.assertFalse(r.conditions["clearance_max_ok"]["worst"])
        self.assertIn("처짐·흔들림", j.causes)


if __name__ == "__main__":
    unittest.main()
