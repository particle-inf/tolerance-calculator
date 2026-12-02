"""SettingsManager 단위 테스트. 기본값은 저장소의 임시값 파일에서 꺼내 비교한다."""

import json
import tempfile
import unittest
from pathlib import Path

from settings_manager import DEFINITIONS, SettingsError, SettingsManager
from standards_library import StandardsLibrary


class SettingsCase(unittest.TestCase):
    def setUp(self):
        self.lib = StandardsLibrary.load()
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "var" / "settings.json"

    def tearDown(self):
        self.tmp.cleanup()


class TestDefaults(SettingsCase):
    def test_nominal_method_default_comes_from_standards(self):
        sm = SettingsManager(self.lib)
        sv = self.lib.get("settings.nominal_undercut_method")
        self.assertEqual(sm.get("nominal_undercut_method"), sv.get("method"))
        self.assertIn(sv.id, sm.source("nominal_undercut_method"))
        if sv.provisional:
            self.assertIn("임시값", sm.source("nominal_undercut_method"))

    def test_extrusion_grade_default_comes_from_standards(self):
        sm = SettingsManager(self.lib)
        sv = self.lib.get("settings.extrusion_tolerance_grade")
        self.assertEqual(sm.get("extrusion_tolerance_grade"), sv.get("grade"))
        self.assertIn(sv.id, sm.source("extrusion_tolerance_grade"))
        self.assertEqual(set(DEFINITIONS["extrusion_tolerance_grade"]["choices"]),
                         {g["code"] for g in self.lib.extrusion_grades()})

    def test_general_class_default_comes_from_standards(self):
        sm = SettingsManager(self.lib)
        sv = self.lib.get("settings.general_tolerance_class")
        self.assertEqual(sm.get("general_tolerance_class"), sv.get("class"))
        self.assertEqual(set(DEFINITIONS["general_tolerance_class"]["choices"]), {"f", "m", "c", "v"})

    def test_fixed_default(self):
        sm = SettingsManager(self.lib)
        self.assertEqual(sm.get("judgment_mode"), DEFINITIONS["judgment_mode"]["default"])
        self.assertIn("앱 고정값", sm.source("judgment_mode"))

    def test_describe_lists_every_setting(self):
        items = SettingsManager(self.lib).describe()
        self.assertEqual([i["key"] for i in items], list(DEFINITIONS))
        for i in items:
            self.assertTrue(i["is_default"])
            self.assertIn(i["value"], [c["code"] for c in i["choices"]])

    def test_unknown_setting(self):
        with self.assertRaises(SettingsError) as c:
            SettingsManager(self.lib).get("없는설정")
        self.assertEqual(c.exception.code, "unknown_setting")


class TestChanges(SettingsCase):
    def test_set_saves_and_reloads(self):
        sm = SettingsManager(self.lib, self.path)
        sm.set("nominal_undercut_method", "A")
        self.assertEqual(sm.get("nominal_undercut_method"), "A")
        self.assertEqual(sm.source("nominal_undercut_method"), "사용자 설정")
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {"nominal_undercut_method": "A"})
        self.assertEqual(SettingsManager(self.lib, self.path).get("nominal_undercut_method"), "A")

    def test_reset_returns_to_default(self):
        sm = SettingsManager(self.lib, self.path)
        sm.set("judgment_mode", "worst_case_only")
        sm.reset("judgment_mode")
        self.assertEqual(sm.get("judgment_mode"), DEFINITIONS["judgment_mode"]["default"])
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {})

    def test_bad_value_rejected(self):
        sm = SettingsManager(self.lib, self.path)
        with self.assertRaises(SettingsError) as c:
            sm.set("nominal_undercut_method", "C")
        self.assertEqual(c.exception.code, "bad_setting_value")
        self.assertFalse(self.path.exists())

    def test_broken_or_unknown_file_entries_fall_back_to_defaults(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{", encoding="utf-8")
        sm = SettingsManager(self.lib, self.path)
        self.assertIsNotNone(sm.load_error)
        self.path.write_text(json.dumps({"nominal_undercut_method": "Z", "모르는": "A", "judgment_mode": "worst_case_only"}),
                             encoding="utf-8")
        sm = SettingsManager(self.lib, self.path)
        self.assertEqual(sm.get("nominal_undercut_method"),
                         self.lib.get("settings.nominal_undercut_method").get("method"))
        self.assertEqual(sm.get("judgment_mode"), "worst_case_only")

    def test_in_memory_when_no_path(self):
        sm = SettingsManager(self.lib)
        sm.set("nominal_undercut_method", "A")
        self.assertEqual(sm.get("nominal_undercut_method"), "A")


if __name__ == "__main__":
    unittest.main()
