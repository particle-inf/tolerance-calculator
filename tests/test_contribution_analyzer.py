"""ContributionAnalyzer 단위 테스트. 공차·두께를 직접 정한 예시로 몫의 합과 식을 확인한다."""

import unittest

from calc_trace_recorder import CalcTraceRecorder
from clearance_calculator import ClearanceCalculator
from contribution_analyzer import ContributionAnalyzer
from form_error_corrector import FormError
from standards_library import StandardsLibrary
from surface_finish_setter import FinishRange, Layer
from tolerance_assigner import AssignedTolerance

NONE_A = FinishRange("slot", "none", "없음", None, "", 0.0, Layer(0, 0), Layer(0, 0), False)
POWDER_A = FinishRange("slot", "powder", "분체", None, "직접", 1.0, Layer(60, 200), Layer(60, 200), False)
POWDER_B = FinishRange("mate", "powder", "분체", None, "직접", 1.0, Layer(60, 200), Layer(60, 200), False)


def tol(fid, nominal, t):
    sym = fid.split(".")[1]
    return AssignedTolerance(fid, sym, sym, "slot" if fid.startswith("slot") else "mate", nominal, t, t,
                             "override", "open", "예시", False)


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc = ClearanceCalculator(StandardsLibrary.load())
        cls.ca = ContributionAnalyzer()

    def clearance(self, finish=(NONE_A, NONE_A), form=None):
        t = {"slot.H1": tol("slot.H1", 20, 0.3), "slot.H2": tol("slot.H2", 10, 0.25), "slot.H3": tol("slot.H3", 8, 0.25),
             "slider.R1": tol("slider.R1", 19, 0.1), "slider.R2": tol("slider.R2", 9.5, 0.1),
             "slider.R3": tol("slider.R3", 7.5, 0.1)}
        args = [form] if form else []
        return self.cc.calculate("sliding_bar/sliding", t, finish[0], finish[1], CalcTraceRecorder(), *args)


class TestPairs(Case):
    def test_shares_sum_to_spread_and_100_percent(self):
        form = FormError(True, 1000, 0.1, 0.1)
        r = self.clearance((POWDER_A, POWDER_B), form)
        tr = CalcTraceRecorder()
        out = self.ca.analyze(r, None, [], tr)
        self.assertEqual([g["key"] for g in out["groups"]], ["C1", "C2", "C3"])
        for g in out["groups"]:
            with self.subTest(pair=g["key"]):
                p = r.pairs[g["key"]]
                self.assertAlmostEqual(sum(i["worst"] for i in g["items"]), p.C_max_eff - p.C_min_eff)
                self.assertAlmostEqual(sum(i["worst_pct"] for i in g["items"]), 100)
                self.assertAlmostEqual(sum(i["rss_pct"] for i in g["items"] if i["rss_pct"] is not None), 100)
                self.assertEqual([i["worst"] for i in g["items"]], sorted((i["worst"] for i in g["items"]), reverse=True))
        c2 = {i["label"]: i for i in out["groups"][1]["items"]}
        self.assertAlmostEqual(c2["H2 H2 공차"]["worst"], 0.5)                  # 2·t_H
        self.assertAlmostEqual(c2["표면처리 A (슬롯) 두께 범위"]["worst"], 0.28)  # 2 면 × 0.14
        self.assertIsNone(c2["진직도·비틀림 (최소 틈새만)"]["rss_pct"])          # RSS에는 넣지 않음
        self.assertEqual(tr.find("C2.spread").unit, "ContributionAnalyzer")

    def test_zero_items_dropped(self):
        out = self.ca.analyze(self.clearance(), None, [], CalcTraceRecorder())
        labels = [i["label"] for i in out["groups"][0]["items"]]
        self.assertEqual(len(labels), 2)                     # 표면처리·진직도 없음 → 치수 공차 2개만

    def test_focus_follows_failed_condition(self):
        r = self.clearance()
        rows = [{"key": "clearance_max_ok", "status": "fail"}, {"key": "overlap_ok", "status": "ok"}]
        out = self.ca.analyze(r, None, rows, CalcTraceRecorder())
        self.assertEqual(out["focus"], "C1")                 # 최대 틈새 문제: 변동 폭이 가장 큰 쌍 (H₁ ±0.3)
        rows = [{"key": "clearance_min_ok", "status": "fail"}]
        smallest = min(r.pairs.values(), key=lambda p: p.C_min_eff).key
        self.assertEqual(self.ca.analyze(r, None, rows, CalcTraceRecorder())["focus"], smallest)   # 최소 틈새 문제
        self.assertIsNone(self.ca.analyze(r, None, [], CalcTraceRecorder())["focus"])


class TestStack(Case):
    def test_stack_shares(self):
        press = {"stack": {"T_y": 0.7, "components": [
            {"label": "H_y", "worst": 0.3, "rss_term": 0.3}, {"label": "R_y", "worst": 0.25, "rss_term": 0.25},
            {"label": "표면처리", "worst": 0.0, "rss_term": 0.0}, {"label": "유격", "worst": 0.15, "rss_term": 0.15}]}}
        out = self.ca.analyze(None, press, [{"key": "range_ok", "status": "fail"}], CalcTraceRecorder())
        g = out["groups"][0]
        self.assertEqual(out["focus"], "T_y")
        self.assertEqual([i["label"] for i in g["items"]], ["H_y", "R_y", "유격"])
        self.assertAlmostEqual(g["items"][0]["worst_pct"], 100 * 0.3 / 0.7)


if __name__ == "__main__":
    unittest.main()
