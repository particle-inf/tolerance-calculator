"""DimensionInput 단위 테스트."""

import unittest

from dimension_input import DimensionInput
from dims_sample import sample_dimensions
from joint_type_selector import JointTypeSelector
from project_manager import ALLOWED_METHODS
from standards_library import StandardsLibrary


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = StandardsLibrary.load()
        cls.sel = JointTypeSelector.load(cls.lib)
        cls.di = DimensionInput(cls.sel)

    def dims(self, target, method):
        return sample_dimensions(self.sel.template(target, method))

    def codes(self, res):
        return {(e["section"], e["key"], e["code"]) for e in res.errors}


class TestValid(Case):
    def test_every_method_accepts_complete_sample(self):
        for t, ms in ALLOWED_METHODS.items():
            for m in ms:
                with self.subTest(rule=f"{t}/{m}"):
                    res = self.di.validate(t, m, self.dims(t, m))
                    self.assertTrue(res.ok, res.errors)
                    self.assertTrue(res.complete)

    def test_defaults_filled_and_kinds_kept(self):
        res = self.di.validate("sliding_bar", "one_side_press", self.dims("sliding_bar", "one_side_press"))
        f = self.lib.get("undercut.friction_angles")
        self.assertEqual(res.values["hook.alpha"], {"value": f.get("alpha_deg")})
        self.assertEqual(res.values["hook.b"], {"nominal": 1.0})
        self.assertEqual(res.values["slot.H1"]["kind"], "open")      # 템플릿 기본 치수 종류
        self.assertEqual(res.values["slot.H_lip"]["kind"], "wall")
        self.assertEqual(res.values["info.slot_hollow"], {"value": False})

    def test_user_kind_and_numeric_text(self):
        d = self.dims("sliding_bar", "sliding")
        d["slot.H1"] = {"nominal": "20.5", "kind": "closed"}
        res = self.di.validate("sliding_bar", "sliding", d)
        self.assertEqual(res.values["slot.H1"], {"nominal": 20.5, "kind": "closed"})

    def test_part_info_fields_are_optional(self):
        """부품 정보(CCD 2개, 중공 여부, 결합 길이)는 비워도 치수 입력을 마칠 수 있다."""
        for t, m in (("sliding_bar", "sliding"), ("sliding_bar", "one_side_press"), ("hardware", "hinge")):
            with self.subTest(rule=f"{t}/{m}"):
                d = {k: v for k, v in self.dims(t, m).items() if not k.startswith("info.")}
                res = self.di.validate(t, m, d)
                self.assertTrue(res.ok and res.complete, res.errors)
                self.assertNotIn("info.slot_ccd", res.values)
                self.assertNotIn("info.engagement", res.values)
                self.assertEqual(res.values["info.slot_hollow"], {"value": False})

    def test_extrusion_grade_kept_and_empty_grade_dropped(self):
        d = self.dims("sliding_bar", "sliding")
        d["slot.H1"] = {"nominal": 20, "kind": "open", "grade": "precision"}
        d["slot.H2"] = {"nominal": 10, "kind": "open", "grade": ""}
        res = self.di.validate("sliding_bar", "sliding", d)
        self.assertEqual(res.values["slot.H1"], {"nominal": 20.0, "kind": "open", "grade": "precision"})
        self.assertNotIn("grade", res.values["slot.H2"])            # 빈 등급 = 기본 등급을 따름

    def test_hardware_drawing_tolerance(self):
        d = self.dims("hardware", "sliding")
        d["hardware.R1"] = {"nominal": 18, "tol_plus": 0.1, "tol_minus": 0.05}
        res = self.di.validate("hardware", "sliding", d)
        self.assertEqual(res.values["hardware.R1"], {"nominal": 18.0, "tol_plus": 0.1, "tol_minus": 0.05})
        self.assertNotIn("kind", res.values["hardware.R1"])   # 하드웨어에는 압출 치수 종류 없음


class TestErrors(Case):
    def test_missing_and_bad_numbers(self):
        d = self.dims("sliding_bar", "sliding")
        del d["slot.H2"]
        d["slider.R2"] = {"nominal": "abc"}
        d["slider.R3"] = {"nominal": 0}
        res = self.di.validate("sliding_bar", "sliding", d)
        self.assertFalse(res.ok)
        self.assertEqual(self.codes(res), {("slot", "H2", "missing"), ("slider", "R2", "not_number"),
                                           ("slider", "R3", "not_positive")})

    def test_bad_kind(self):
        d = self.dims("sliding_bar", "sliding")
        d["slot.H1"]["kind"] = "기타"
        self.assertIn(("slot", "H1", "bad_kind"), self.codes(self.di.validate("sliding_bar", "sliding", d)))

    def test_bad_grade(self):
        d = self.dims("sliding_bar", "sliding")
        d["slot.H1"]["grade"] = "특급"
        self.assertIn(("slot", "H1", "bad_grade"), self.codes(self.di.validate("sliding_bar", "sliding", d)))

    def test_angle_range(self):
        d = self.dims("sliding_bar", "two_side_press")
        for bad in (0, 90, -5, 120):
            d["hook.beta"] = {"value": bad}
            with self.subTest(beta=bad):
                self.assertIn(("hook", "beta", "out_of_range"),
                              self.codes(self.di.validate("sliding_bar", "two_side_press", d)))

    def test_hardware_needs_tolerance_or_general(self):
        d = self.dims("hardware", "hinge")
        d["hinge.R1"] = {"nominal": 18}
        res = self.di.validate("hardware", "hinge", d)
        self.assertIn(("hinge", "R1", "tolerance_required"), self.codes(res))
        d["hinge.R1"] = {"nominal": 18, "tol_plus": -0.1, "tol_minus": 0.1}
        self.assertIn(("hinge", "R1", "bad_tolerance"), self.codes(self.di.validate("hardware", "hinge", d)))
        d["hinge.R1"] = {"nominal": 1, "tol_plus": 0.1, "tol_minus": 1.5}
        self.assertIn(("hinge", "R1", "bad_tolerance"), self.codes(self.di.validate("hardware", "hinge", d)))

    def test_shape_checks_from_template(self):
        d = self.dims("sliding_bar", "sliding")
        d["slot.H1"] = {"nominal": 9}      # H1 < H2
        d["slider.R1"] = {"nominal": 8}    # R1 = R2
        res = self.di.validate("sliding_bar", "sliding", d)
        self.assertIn(("slot", "H1", "shape"), self.codes(res))
        self.assertIn(("slider", "R1", "shape"), self.codes(res))

    def test_glass_choice(self):
        d = self.dims("sliding_bar", "one_side_press")
        d["glass.glass_t"] = {"value": 10}
        self.assertIn(("glass", "glass_t", "bad_choice"),
                      self.codes(self.di.validate("sliding_bar", "one_side_press", d)))

    def test_unknown_items_are_dropped_with_warning(self):
        d = self.dims("sliding_bar", "two_side_press")
        d["slot.H1"] = {"nominal": 20}     # 양측 압입형에는 슬롯 치수 항목이 없다
        res = self.di.validate("sliding_bar", "two_side_press", d)
        self.assertTrue(res.ok)
        self.assertNotIn("slot.H1", res.values)
        self.assertEqual(res.warnings[0]["code"], "ignored")


if __name__ == "__main__":
    unittest.main()


class TestToleranceOverride(Case):
    def test_extrusion_override_kept(self):
        d = self.dims("sliding_bar", "sliding")
        d["slot.H1"] = {"nominal": 20, "kind": "open", "tol_plus": 0.1, "tol_minus": "0.05"}
        res = self.di.validate("sliding_bar", "sliding", d)
        self.assertTrue(res.ok, res.errors)
        self.assertEqual(res.values["slot.H1"], {"nominal": 20.0, "kind": "open", "tol_plus": 0.1, "tol_minus": 0.05})
        self.assertNotIn("tol_plus", res.values["slot.H2"])          # 덮어쓰지 않은 치수는 공차표를 쓴다

    def test_extrusion_override_needs_both_and_non_negative(self):
        for bad in ({"tol_plus": 0.1}, {"tol_plus": -0.1, "tol_minus": 0.1}, {"tol_plus": 0.1, "tol_minus": 25}):
            with self.subTest(bad=bad):
                d = self.dims("sliding_bar", "sliding")
                d["slot.H1"] = {"nominal": 20, "kind": "open", **bad}
                res = self.di.validate("sliding_bar", "sliding", d)
                self.assertIn(("slot", "H1", "bad_tolerance"), self.codes(res))
