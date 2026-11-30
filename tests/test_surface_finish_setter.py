"""SurfaceFinishSetter 단위 테스트. 두께·k 기대값은 기준 데이터(JSON)에서 꺼낸다."""

import unittest

from calc_trace_recorder import CalcTraceRecorder, num
from standards_library import StandardsLibrary
from surface_finish_setter import FinishError, SurfaceFinishSetter


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = StandardsLibrary.load()
        cls.fs = SurfaceFinishSetter(cls.lib)

    def test_options_list_every_grade_with_range(self):
        o = self.fs.options()
        self.assertEqual([t["code"] for t in o["types"]], ["none", "anodize", "fluoro", "powder"])
        self.assertEqual({g["id"] for g in o["grades"]}, set(self.lib.ids("coating.grade.")))
        qc = next(g for g in o["grades"] if g["id"] == "coating.grade.powder.QC12")
        self.assertEqual(qc["min_um"], self.lib.get("coating.grade.powder.QC12").get("min_um"))
        self.assertEqual(qc["max_um"], self.lib.get("coating.powder_max").get("um"))   # 상한은 분체 상한 값
        self.assertEqual(o["k"]["anodize"]["k"], self.lib.get("coating.anodize_k").get("ratio"))

    def test_none(self):
        self.assertEqual(self.fs.normalize(None, True), {})
        self.assertEqual(self.fs.normalize({"type": "none", "min_um": 5}, True), {})
        fr = self.fs.resolve({}, "slot", "슬롯", CalcTraceRecorder())
        self.assertEqual((fr.type, fr.k, fr.outer.max_um), ("none", 0.0, 0))

    def test_grade_resolves_range_k_and_sources(self):
        tr = CalcTraceRecorder()
        fr = self.fs.resolve({"type": "fluoro", "grade": "coating.grade.fluoro.AAMA2605"}, "mate", "바", tr)
        g = self.lib.get("coating.grade.fluoro.AAMA2605")
        k = self.lib.get("coating.k.fluoro").get("ratio")
        self.assertEqual((fr.outer.min_um, fr.outer.max_um), (g.get("min_um"), g.get("max_um")))
        self.assertEqual(fr.k, k)
        self.assertEqual(fr.inner, fr.outer)
        self.assertTrue(fr.provisional)
        self.assertTrue(any(s.startswith("coating.grade.fluoro.AAMA2605") for s in fr.sources))
        self.assertEqual(tr.find("finish.mate").value, f"k_B = {num(k)}")

    def test_custom_with_inner_for_slot(self):
        spec = {"type": "powder", "min_um": "60", "max_um": 120, "inner_min_um": 30, "inner_max_um": 80}
        s = self.fs.normalize(spec, allow_inner=True)
        self.assertEqual(s, {"type": "powder", "min_um": 60.0, "max_um": 120.0, "inner_min_um": 30.0, "inner_max_um": 80.0})
        fr = self.fs.resolve(s, "slot", "슬롯", CalcTraceRecorder())
        self.assertTrue(fr.inner_separate)
        self.assertEqual((fr.layer("inner").max_um, fr.layer("outer").max_um), (80.0, 120.0))

    def test_anodize_k_zero_warns(self):
        fr = self.fs.resolve({"type": "anodize", "grade": "coating.grade.anodize.AA15"}, "slot", "슬롯", CalcTraceRecorder())
        self.assertEqual(bool(fr.warnings), self.lib.get("coating.anodize_k").get("ratio") == 0)

    def test_errors(self):
        cases = [({"type": "chrome"}, True, "bad_type"),
                 ({"type": "powder", "grade": "coating.grade.anodize.AA10"}, True, "grade_type_mismatch"),
                 ({"type": "powder", "grade": "coating.powder_max"}, True, "unknown_grade"),
                 ({"type": "powder", "min_um": 60}, True, "bad_thickness"),
                 ({"type": "powder", "min_um": -1, "max_um": 5}, True, "bad_thickness"),
                 ({"type": "powder", "min_um": 90, "max_um": 60}, True, "bad_range"),
                 ({"type": "powder", "min_um": 60, "max_um": 90, "inner_min_um": 10, "inner_max_um": 20}, False,
                  "inner_not_allowed"),
                 ("powder", True, "bad_finish")]
        for spec, inner, code in cases:
            with self.subTest(spec=spec):
                with self.assertRaises(FinishError) as cm:
                    self.fs.normalize(spec, inner)
                self.assertEqual(cm.exception.code, code)


if __name__ == "__main__":
    unittest.main()
