"""ToleranceAssigner 단위 테스트. 공차 기대값은 기준 데이터(JSON)의 압출 공차표에서 꺼낸다."""

import unittest

from calc_trace_recorder import CalcTraceRecorder
from dimension_input import DimensionInput
from dims_sample import sample_dimensions
from joint_type_selector import JointTypeSelector
from standards_library import StandardsLibrary
from tolerance_assigner import ToleranceAssigner, ToleranceError


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = StandardsLibrary.load()
        cls.sel = JointTypeSelector.load(cls.lib)
        cls.di = DimensionInput(cls.sel)
        cls.ta = ToleranceAssigner(cls.lib, cls.sel)

    def values(self, target="sliding_bar", method="sliding", change=None):
        d = sample_dimensions(self.sel.template(target, method))
        d.update(change or {})
        res = self.di.validate(target, method, d)
        self.assertTrue(res.ok, res.errors)
        return res.values

    def test_extrusion_tolerance_from_table(self):
        v = self.values()
        tr = CalcTraceRecorder()
        tols = self.ta.assign("sliding_bar", "sliding", v, tr)
        self.assertEqual(set(tols), {"slot.H1", "slot.H2", "slot.H3", "slot.H_lip", "slider.R1", "slider.R2", "slider.R3"})
        for fid, t in tols.items():
            with self.subTest(fid=fid):
                lk = self.lib.extrusion_tolerance(v[fid]["nominal"], v[fid]["kind"])
                self.assertEqual((t.plus, t.minus), (lk.value["tol_mm"], lk.value["tol_mm"]))
                self.assertEqual(t.origin, "extrusion")
                self.assertEqual(t.provisional, lk.provisional)
                self.assertIn(lk.used[0].id, t.source)
                self.assertAlmostEqual(t.max, v[fid]["nominal"] + lk.value["tol_mm"])
                self.assertEqual(tr.find(f"tol.{fid}").unit, "ToleranceAssigner")
        self.assertEqual(tols["slot.H1"].part, "slot")
        self.assertEqual(tols["slider.R1"].part, "mate")

    def test_stored_override_used_and_marked(self):
        v = self.values(change={"slot.H1": {"nominal": 20, "kind": "open", "tol_plus": 0.1, "tol_minus": 0.05}})
        t = self.ta.assign("sliding_bar", "sliding", v, CalcTraceRecorder())["slot.H1"]
        self.assertEqual((t.plus, t.minus, t.origin, t.overridden), (0.1, 0.05, "override", True))
        self.assertAlmostEqual(t.center, 20.025)
        self.assertAlmostEqual(t.half, 0.075)

    def test_request_override_wins_over_stored(self):
        v = self.values(change={"slot.H1": {"nominal": 20, "kind": "open", "tol_plus": 0.1, "tol_minus": 0.05}})
        t = self.ta.assign("sliding_bar", "sliding", v, CalcTraceRecorder(),
                           {"slot.H1": {"tol_plus": 0.02, "tol_minus": 0.03}})["slot.H1"]
        self.assertEqual((t.plus, t.minus), (0.02, 0.03))
        self.assertIn("이번 계산", t.source)

    def test_none_override_returns_to_table_value(self):
        v = self.values(change={"slot.H1": {"nominal": 20, "kind": "open", "tol_plus": 0.1, "tol_minus": 0.05}})
        t = self.ta.assign("sliding_bar", "sliding", v, CalcTraceRecorder(), {"slot.H1": None})["slot.H1"]
        self.assertEqual(t.origin, "extrusion")
        self.assertEqual(t.plus, self.lib.extrusion_tolerance(20, "open").value["tol_mm"])

    def test_bad_overrides(self):
        v = self.values()
        for bad, code in (({"slot.H1": {"tol_plus": "x", "tol_minus": 0}}, "bad_override"),
                          ({"slot.H1": {"tol_plus": -1, "tol_minus": 0}}, "bad_override"),
                          ({"slot.H1": {"tol_plus": 0, "tol_minus": 30}}, "bad_override"),
                          ({"info.engagement": {"tol_plus": 0, "tol_minus": 0}}, "unknown_override")):
            with self.subTest(bad=bad):
                with self.assertRaises(ToleranceError) as cm:
                    self.ta.assign("sliding_bar", "sliding", v, CalcTraceRecorder(), bad)
                self.assertEqual(cm.exception.code, code)

    def test_hardware_uses_drawing_tolerance_not_extrusion(self):
        v = self.values("hardware", "sliding", {
            "hardware.R1": {"nominal": 18, "tol_plus": 0.05, "tol_minus": 0.1},
            "hardware.R2": {"nominal": 8, "tol_plus": 0.0, "tol_minus": 0.1},
            "hardware.R3": {"nominal": 5, "tol_plus": 0.1, "tol_minus": 0.1}})
        tols = self.ta.assign("hardware", "sliding", v, CalcTraceRecorder())
        r1 = tols["hardware.R1"]
        self.assertEqual((r1.plus, r1.minus, r1.origin, r1.kind), (0.05, 0.1, "drawing", None))
        self.assertEqual(tols["slot.H1"].origin, "extrusion")

    def test_general_tolerance_not_available_yet(self):
        v = self.values("hardware", "sliding")    # 예시 치수는 일반공차를 고른다
        with self.assertRaises(ToleranceError) as cm:
            self.ta.assign("hardware", "sliding", v, CalcTraceRecorder())
        self.assertEqual(cm.exception.code, "general_tolerance_pending")


if __name__ == "__main__":
    unittest.main()
