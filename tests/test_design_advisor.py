"""DesignAdvisor 단위 테스트.

- 규칙 확인: 공칭 조정(범위 가운데), 정밀 공차, 공차 직접 지정, 겹침량, 훅 치수 탐색이 식대로 만들어지는지.
- evaluate는 가짜 함수로 넘겨 호출 횟수와 정렬을 확인한다. 실제 다시 계산한 예상 판정이 적용 결과와 같은지는
  WebApp 테스트(test_web_app)에서 확인한다.
"""

import dataclasses
import unittest

from calc_trace_recorder import CalcTraceRecorder
from clearance_calculator import ClearanceCalculator
from design_advisor import DesignAdvisor
from standards_library import StandardsLibrary
from surface_finish_setter import FinishRange, Layer
from tolerance_assigner import AssignedTolerance

NONE = FinishRange("slot", "none", "없음", None, "", 0.0, Layer(0, 0), Layer(0, 0), False)
POWDER = FinishRange("slot", "powder", "분체", None, "직접", 1.0, Layer(60, 400), Layer(60, 400), False)


def tol(fid, nominal, t, grade="standard", origin="extrusion"):
    sym = fid.split(".")[1]
    return AssignedTolerance(fid, sym, sym, "slot" if fid.startswith("slot") else "mate", nominal, t, t,
                             origin, "open", "예시", True, grade, "default")


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = StandardsLibrary.load()
        cls.cc = ClearanceCalculator(cls.lib)
        cls.da = DesignAdvisor(cls.lib)
        cls.c_req = cls.lib.get("clearance.min.sliding_bar").get("mm")
        cls.c_allow = cls.lib.get("clearance.max.sliding_bar").get("mm")

    def tols(self, R=(19.0, 9.5, 7.5), t_slot=0.1, t_bar=0.1, grade="precision"):
        t = {"slot.H1": tol("slot.H1", 20, t_slot, grade), "slot.H2": tol("slot.H2", 10, t_slot, grade),
             "slot.H3": tol("slot.H3", 8, t_slot, grade)}
        t.update({f"slider.R{i}": tol(f"slider.R{i}", v, t_bar, grade) for i, v in enumerate(R, 1)})
        return t

    def run_advice(self, tols, finish=NONE):
        tr = CalcTraceRecorder()
        r = self.cc.calculate("sliding_bar/sliding", tols, finish, finish, tr)
        rows = [{"key": k, "label": k, "status": "ok" if v["worst"] else "fail"} for k, v in r.conditions.items()]
        calls = []

        def evaluate(changes):
            calls.append(changes)
            return {"grade": "pass", "grade_label": "합격", "causes": []}
        props = self.da.advise({"rule": "sliding_bar/sliding", "values": {}, "tolerances": tols, "clearance": r,
                                "press": None, "rows": rows}, evaluate, tr)
        return r, props, calls, tr


class TestClearance(Case):
    def test_no_advice_when_all_ok(self):
        r, props, calls, _ = self.run_advice(self.tols(R=(19.5, 9.5, 7.5)))
        self.assertTrue(all(c["worst"] for c in r.conditions.values()))
        self.assertEqual((props, calls), ([], []))

    def test_shift_centers_clearance_in_window(self):
        """간섭(최소 틈새 부족) + 변동 폭은 범위 안 → 결합 상대 공칭을 옮겨 범위 가운데로."""
        tols = self.tols(R=(19.9, 9.9, 7.9))
        r, props, calls, tr = self.run_advice(tols)
        shift = next(p for p in props if p["key"] == "shift")
        ch = {c["fid"]: c for c in shift["changes"]}
        # 옮긴 치수로 다시 계산하면 C₂·C₃가 [하한, 상한] 가운데에 온다
        new = dict(tols)
        for fid, c in ch.items():
            new[fid] = dataclasses.replace(tols[fid], nominal=c["to"])
        r2 = self.cc.calculate("sliding_bar/sliding", new, NONE, NONE, CalcTraceRecorder())
        for k in ("C2", "C3"):
            with self.subTest(pair=k):
                p = r2.pairs[k]
                self.assertAlmostEqual(p.C_min_eff - self.c_req, self.c_allow - p.C_max_eff, places=2)
        self.assertGreaterEqual(r2.pairs["C1"].C_min_eff, self.c_req - 1e-9)
        self.assertTrue(all(c["delta"] < 0 for c in ch.values()))         # 결합 상대를 줄인다
        small = next(p for p in props if p["key"] == "shift_min")       # 최소 조정 안은 덜 옮긴다
        for c in small["changes"]:
            self.assertLess(abs(c["delta"]), abs(ch[c["fid"]]["delta"]) + 1e-9)
        self.assertEqual(len(calls), len(props))
        self.assertEqual(tr.find("proposal1").unit, "DesignAdvisor")

    def test_wide_tolerance_proposes_precision_and_direct_tolerance(self):
        """보통 공차(±0.25)로 변동 폭 1.0 + 분체 → 허용 범위를 넘음 → 정밀 공차 / 공차 직접 지정."""
        tols = self.tols(t_slot=0.25, t_bar=0.25, grade="standard")
        r, props, calls, _ = self.run_advice(tols, POWDER)
        keys = [p["key"] for p in props]
        self.assertNotIn("shift", keys)
        tol_prop = next((p for p in props if p["key"] == "tolerance"), None)
        if tol_prop:
            for c in (c for c in tol_prop["changes"] if c["what"] == "tol"):
                self.assertGreater(c["to"], 0)
                self.assertEqual(c["to"], round(c["to"], 2))               # 0.01 mm 단위로 내림
        self.assertTrue({"precision", "tolerance", "finish_limit"} & set(keys))

    def test_finish_alone_exceeds_window(self):
        """표면처리 두께 범위만으로 허용 범위를 넘으면 치수로는 못 고친다고 알린다 (변경 없음, 예상 판정 없음)."""
        thick = FinishRange("slot", "powder", "분체", None, "직접", 1.0, Layer(0, 600), Layer(0, 600), False)
        r, props, calls, _ = self.run_advice(self.tols(), thick)
        lim = next(p for p in props if p["key"] == "finish_limit")
        self.assertEqual(lim["changes"], [])
        self.assertIsNone(lim["expected"])

    def test_overlap_with_interference_gets_combined_proposal(self):
        tols = self.tols(R=(10.8, 9.9, 7.5))                               # 목 틈새 C₂ 간섭 + 겹침량 부족
        tols["slot.H1"] = tol("slot.H1", 11.2, 0.1, "precision")
        r, props, calls, _ = self.run_advice(tols)
        self.assertFalse(r.conditions["overlap_ok"]["worst"])
        self.assertFalse(r.conditions["clearance_min_ok"]["worst"])
        keys = [p["key"] for p in props]
        self.assertIn("overlap", keys)
        combo = next(p for p in props if p["key"].startswith("overlap+"))
        ch = {c["fid"]: c for c in combo["changes"]}
        self.assertGreater(ch["slider.R1"]["delta"], 0)                   # 머리 폭은 키우고
        self.assertGreaterEqual(ch["slot.H1"]["delta"], ch["slider.R1"]["delta"] - 1e-9)  # 머리 폭 틈새 C₁이 줄지 않게
        self.assertIn("slider.R2", ch)                                    # 목 틈새 간섭도 함께 고친다


class TestPress(Case):
    def test_hook_search_finds_passing_geometry(self):
        """훅 10×1.2 (잔류 걸림량 부족·손 조립 곤란)에서 같은 T_y로 통과하는 L·t를 찾는다."""
        values = {"hook.L": {"nominal": 10.0}, "hook.t": {"nominal": 1.2}, "hook.b": {"nominal": 1.0}}
        press = {"alloy": "A6063-T5", "values": {"alpha_deg": 30, "beta_deg": 45},
                 "stack": {"T_y": 0.78, "T_y_rss": 0.5, "coat_center": 0.0}}
        best = self.da._search_hook({"press": press, "values": values})
        self.assertTrue(best)
        for k, (L, t) in best.items():
            with self.subTest(kind=k):
                self.assertTrue(L != 10.0 or t != 1.2)
                if k == "L":
                    self.assertEqual(t, 1.2)
                if k == "t":
                    self.assertEqual(L, 10.0)


if __name__ == "__main__":
    unittest.main()
