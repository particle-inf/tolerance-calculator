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

    # ---------------------------------------------------------- 공차 등급 (보통 / 정밀)
    def test_default_grade_is_used_when_dimension_has_none(self):
        v = self.values()
        for g in ("standard", "precision"):
            with self.subTest(default=g):
                tr = CalcTraceRecorder()
                t = self.ta.assign("sliding_bar", "sliding", v, tr, default_grade=g,
                                   default_grade_source="기본값 테스트")["slot.H1"]
                lk = self.lib.extrusion_tolerance(v["slot.H1"]["nominal"], v["slot.H1"]["kind"], g)
                self.assertEqual((t.plus, t.grade, t.grade_origin), (lk.value["tol_mm"], g, "default"))
                self.assertIn(lk.used[0].id, t.source)
                self.assertIn("기본값 테스트", t.source)
                self.assertIn("기본 등급", tr.find("tol.slot.H1").formula)

    def test_dimension_grade_wins_over_default(self):
        v = self.values(change={"slot.H1": {"nominal": 20, "kind": "open", "grade": "precision"}})
        tols = self.ta.assign("sliding_bar", "sliding", v, CalcTraceRecorder(), default_grade="standard")
        t = tols["slot.H1"]
        self.assertEqual((t.grade, t.grade_origin), ("precision", "dimension"))
        self.assertEqual(t.plus, self.lib.extrusion_tolerance(20, "open", "precision").value["tol_mm"])
        self.assertEqual(tols["slot.H2"].grade, "standard")        # 다른 치수는 기본 등급
        self.assertEqual(t.to_dict()["grade_label"], "정밀 공차")

    def test_trial_grade_wins_and_clears_stored_override(self):
        v = self.values(change={"slot.H1": {"nominal": 20, "kind": "open", "tol_plus": 0.5, "tol_minus": 0.5,
                                            "grade": "standard"}})
        t = self.ta.assign("sliding_bar", "sliding", v, CalcTraceRecorder(),
                           {"slot.H1": {"grade": "precision"}})["slot.H1"]
        self.assertEqual((t.origin, t.grade, t.grade_origin), ("extrusion", "precision", "trial"))
        self.assertEqual(t.plus, self.lib.extrusion_tolerance(20, "open", "precision").value["tol_mm"])

    def test_trial_empty_grade_means_default_even_if_dimension_has_grade(self):
        v = self.values(change={"slot.H1": {"nominal": 20, "kind": "open", "grade": "precision"}})
        t = self.ta.assign("sliding_bar", "sliding", v, CalcTraceRecorder(), {"slot.H1": {"grade": ""}},
                           default_grade="standard")["slot.H1"]
        self.assertEqual((t.grade, t.grade_origin), ("standard", "default"))

    def test_none_override_keeps_dimension_grade(self):
        v = self.values(change={"slot.H1": {"nominal": 20, "kind": "open", "grade": "precision",
                                            "tol_plus": 0.5, "tol_minus": 0.5}})
        stored = self.ta.assign("sliding_bar", "sliding", v, CalcTraceRecorder())["slot.H1"]
        self.assertEqual((stored.origin, stored.grade), ("override", None))     # 덮어쓴 공차가 등급보다 우선
        t = self.ta.assign("sliding_bar", "sliding", v, CalcTraceRecorder(), {"slot.H1": None})["slot.H1"]
        self.assertEqual((t.origin, t.grade, t.grade_origin), ("extrusion", "precision", "dimension"))

    def test_bad_grades(self):
        v = self.values()
        with self.assertRaises(ToleranceError) as cm:
            self.ta.assign("sliding_bar", "sliding", v, CalcTraceRecorder(), {"slot.H1": {"grade": "특급"}})
        self.assertEqual(cm.exception.code, "bad_override")
        with self.assertRaises(ToleranceError) as cm:
            self.ta.assign("sliding_bar", "sliding", v, CalcTraceRecorder(), default_grade="특급")
        self.assertEqual(cm.exception.code, "bad_grade")

    def test_hardware_dimension_rejects_grade(self):
        v = self.values("hardware", "sliding", {
            "hardware.R1": {"nominal": 18, "tol_plus": 0.05, "tol_minus": 0.1},
            "hardware.R2": {"nominal": 8, "tol_plus": 0.0, "tol_minus": 0.1},
            "hardware.R3": {"nominal": 5, "tol_plus": 0.1, "tol_minus": 0.1}})
        with self.assertRaises(ToleranceError) as cm:
            self.ta.assign("hardware", "sliding", v, CalcTraceRecorder(), {"hardware.R1": {"grade": "precision"}})
        self.assertEqual(cm.exception.code, "bad_override")

    def test_hardware_uses_drawing_tolerance_not_extrusion(self):
        v = self.values("hardware", "sliding", {
            "hardware.R1": {"nominal": 18, "tol_plus": 0.05, "tol_minus": 0.1},
            "hardware.R2": {"nominal": 8, "tol_plus": 0.0, "tol_minus": 0.1},
            "hardware.R3": {"nominal": 5, "tol_plus": 0.1, "tol_minus": 0.1}})
        tols = self.ta.assign("hardware", "sliding", v, CalcTraceRecorder())
        r1 = tols["hardware.R1"]
        self.assertEqual((r1.plus, r1.minus, r1.origin, r1.kind), (0.05, 0.1, "drawing", None))
        self.assertEqual(tols["slot.H1"].origin, "extrusion")

    def test_general_tolerance_from_iso_2768(self):
        v = self.values("hardware", "sliding")    # 예시 치수는 일반공차를 고른다
        for cls in ("f", "m", "c"):
            with self.subTest(cls=cls):
                tr = CalcTraceRecorder()
                tols = self.ta.assign("hardware", "sliding", v, tr, general_class=cls, general_class_source="테스트 등급")
                for fid in ("hardware.R1", "hardware.R2", "hardware.R3"):
                    t = tols[fid]
                    lk = self.lib.general_tolerance(v[fid]["nominal"], cls)
                    self.assertEqual((t.plus, t.minus, t.origin), (lk.value["tol_mm"], lk.value["tol_mm"], "general"))
                    self.assertEqual(t.provisional, lk.provisional)
                    self.assertIn("general_tol." + cls, t.source)
                    self.assertIn("테스트 등급", t.source)
                self.assertEqual(tols["slot.H1"].origin, "extrusion")      # 슬롯은 압출 공차 그대로

    def test_general_tolerance_errors(self):
        v = self.values("hardware", "sliding", {"hardware.R3": {"nominal": 0.3, "general_tolerance": True}})
        with self.assertRaises(ToleranceError) as cm:       # 0.5 mm 이하는 KS B ISO 2768-1 범위 밖
            self.ta.assign("hardware", "sliding", v, CalcTraceRecorder())
        self.assertEqual(cm.exception.code, "general_tolerance_out_of_range")
        with self.assertRaises(ToleranceError) as cm:
            self.ta.assign("hardware", "sliding", self.values("hardware", "sliding"), CalcTraceRecorder(),
                           general_class="x")
        self.assertEqual(cm.exception.code, "bad_class")


if __name__ == "__main__":
    unittest.main()
