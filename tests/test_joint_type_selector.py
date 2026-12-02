"""JointTypeSelector 단위 테스트. 템플릿은 data/joint_templates.json, 기본값은 임시값 파일에서 꺼낸다."""

import copy
import json
import unittest

from joint_type_selector import DEFAULT_TEMPLATES_PATH, JointTypeSelector, SelectorError
from project_manager import ALLOWED_METHODS, JOINT_METHODS, JOINT_TARGETS
from standards_library import StandardsLibrary


class TestSelector(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = StandardsLibrary.load()
        cls.sel = JointTypeSelector.load(cls.lib)
        cls.raw = json.loads(DEFAULT_TEMPLATES_PATH.read_text(encoding="utf-8"))

    def test_targets_and_methods_use_project_terms(self):
        self.assertEqual([t["code"] for t in self.sel.targets()], list(JOINT_TARGETS))
        for target, methods in ALLOWED_METHODS.items():
            with self.subTest(target=target):
                got = self.sel.methods(target)
                self.assertEqual([m["code"] for m in got], list(methods))
                self.assertEqual([m["label"] for m in got], [JOINT_METHODS[m] for m in methods])
                self.assertTrue(all(m["has_template"] for m in got))

    def test_method_not_allowed_for_target(self):
        with self.assertRaises(SelectorError) as c:
            self.sel.template("hardware", "two_side_press")
        self.assertEqual(c.exception.code, "INVALID_METHOD_FOR_TARGET")
        with self.assertRaises(SelectorError) as c:
            self.sel.methods("로봇")
        self.assertEqual(c.exception.code, "INVALID_TARGET")

    def test_sections_per_method(self):
        names = lambda t, m: [s["name"] for s in self.sel.template(t, m)["sections"]]
        self.assertEqual(names("sliding_bar", "sliding"), ["slot", "slider", "info"])
        self.assertEqual(names("sliding_bar", "one_side_press"), ["slot", "slider", "catch", "hook", "glass", "info"])
        self.assertEqual(names("sliding_bar", "two_side_press"), ["catch", "hook", "info"])
        self.assertEqual(names("hardware", "sliding"), ["slot", "hardware", "info"])
        self.assertEqual(names("hardware", "hinge"), ["slot", "hinge", "info"])

    def test_extrusion_dims_have_kind_and_hardware_dims_have_drawing_tolerance(self):
        for t, ms in ALLOWED_METHODS.items():
            for m in ms:
                for sec in self.sel.template(t, m)["sections"]:
                    for f in sec["fields"]:
                        with self.subTest(rule=f"{t}/{m}", field=f"{sec['name']}.{f['key']}"):
                            if sec["name"] in ("hardware", "hinge"):
                                self.assertEqual(f.get("tolerance"), "drawing")   # 하드웨어에 압출 공차 쓰지 않음
                                self.assertIsNone(f.get("dim_kind"))
                            elif sec["name"] in ("slot", "slider"):
                                self.assertIn(f.get("dim_kind"), ("wall", "open", "closed"))

    def test_defaults_and_choices_from_standards(self):
        hook = next(s for s in self.sel.template("sliding_bar", "two_side_press")["sections"] if s["name"] == "hook")
        f = self.lib.get("undercut.friction_angles")
        alpha = next(x for x in hook["fields"] if x["key"] == "alpha")
        self.assertEqual(alpha["default"], f.get("alpha_deg"))
        self.assertEqual(alpha["default_provisional"], f.provisional)
        glass = next(s for s in self.sel.template("sliding_bar", "one_side_press")["sections"] if s["name"] == "glass")
        gt = next(x for x in glass["fields"] if x["key"] == "glass_t")
        self.assertEqual(sorted(c["value"] for c in gt["choices"]),
                         sorted(self.lib.get(i).get("thickness_mm") for i in self.lib.ids("glass.")))

    def test_target_specific_field(self):
        info = lambda t, m: [f["key"] for s in self.sel.template(t, m)["sections"] if s["name"] == "info" for f in s["fields"]]
        self.assertIn("mate_ccd", info("sliding_bar", "sliding"))
        self.assertNotIn("mate_ccd", info("hardware", "sliding"))   # 하드웨어는 압출물이 아님

    def test_broken_templates_rejected(self):
        for change in (lambda d: d["sections"]["slot"]["fields"][0].pop("label"),
                       lambda d: d["sections"]["slot"]["fields"][0].update(dim_kind="기타"),
                       lambda d: d["sections"]["slot"]["checks"].append({"left": "H1", "op": "==", "right": "H2"}),
                       lambda d: d["methods"]["hardware/hinge"]["sections"].append("없는묶음")):
            data = copy.deepcopy(self.raw)
            change(data)
            with self.subTest(change=change), self.assertRaises(SelectorError) as c:
                JointTypeSelector(data, self.lib)
            self.assertEqual(c.exception.code, "bad_templates")


if __name__ == "__main__":
    unittest.main()
