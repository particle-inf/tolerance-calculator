"""ReportGenerator 단위 테스트. 결합부 계산 결과(WebApp과 같은 계산)를 보고서 항목으로 정리하는지 확인한다."""

import tempfile
import unittest
from pathlib import Path

from dims_sample import sample_dimensions
from report_generator import DISCLAIMER, ReportGenerator
from standards_library import StandardsLibrary
from web_app import WebApp


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = WebApp(StandardsLibrary.load(), projects_dir=Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def ok(self, method, target, body=None):
        import json
        raw = b"" if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        res = self.app.handle(method, target, raw, {"Content-Type": "application/json", "Host": "127.0.0.1:8000"})
        self.assertLess(res.status, 300, res.body.decode("utf-8"))
        return res.json()

    def joint(self, method, change=None):
        p = self.ok("POST", "/api/projects", {"name": "보고서", "description": "", "author": "kim"})
        base = f"/api/projects/{p['id']}"
        fr = self.ok("POST", f"{base}/parts", {"name": "프레임", "kind": "slot_extrusion", "alloy_code": "A6063-T5"})["part_id"]
        bar = self.ok("POST", f"{base}/parts", {"name": "바", "kind": "sliding_bar", "alloy_code": "A6063-T5"})["part_id"]
        dims = sample_dimensions(self.app.selector.template("sliding_bar", method))
        dims.update(change or {})
        jid = self.ok("POST", f"{base}/joints", {"name": "결합부", "slot_part_id": fr, "mate_part_id": bar,
                                                 "target": "sliding_bar", "method": method, "dimensions": dims})["joint_id"]
        return base, jid

    def test_report_mirrors_calculation(self):
        base, jid = self.joint("sliding", {"slot.H1": {"nominal": 20, "tol_plus": 0.1, "tol_minus": 0.1}})
        calc = self.ok("POST", f"{base}/joints/{jid}/clearance", {})
        rep = self.ok("GET", f"{base}/joints/{jid}/report")
        self.assertEqual(rep["summary"]["grade"], calc["judgment"]["grade"])
        self.assertEqual(rep["summary"]["causes"], calc["causes"])
        self.assertEqual(len(rep["formulas"]), len(calc["trace"]))              # 계산식 전체
        self.assertEqual([c["label"] for c in rep["conditions"]], [c["label"] for c in calc["judgment"]["conditions"]])
        self.assertEqual(len(rep["inputs"]["dimensions"]), len(calc["tolerances"]))
        self.assertEqual(rep["inputs"]["overridden"], ["슬롯 내부 폭"])           # 사용자가 덮어쓴 값 표시
        self.assertTrue(any(o["label"] == "결합 길이 (압출 방향)" for o in rep["inputs"]["other"]))
        self.assertEqual(rep["disclaimer"], DISCLAIMER)
        self.assertIn("시작품 검증을 대체하지 않습니다", rep["disclaimer"])

    def test_standards_edition_and_sources(self):
        base, jid = self.joint("sliding")
        rep = self.ok("GET", f"{base}/joints/{jid}/report")
        st = rep["standards"]
        self.assertEqual(st["updated"], StandardsLibrary.load().meta()["updated"])
        self.assertEqual({f["file"] for f in st["files"]},
                         {"provisional_values.json", "judgment_rules.json", "joint_templates.json"})
        self.assertTrue(all(len(f["sha256_12"]) == 12 for f in st["files"]))
        self.assertTrue(st["sources"])
        keys = [s["source"].split(":")[0] for s in st["sources"]]
        self.assertEqual(len(keys), len(set(keys)))                            # 중복 없이
        self.assertTrue(any(s["provisional"] for s in st["sources"]))

    def test_press_report_has_reassembly_caution(self):
        base, jid = self.joint("two_side_press")
        rep = self.ok("GET", f"{base}/joints/{jid}/report")
        text = " ".join(rep["cautions"])
        self.assertIn("재조립 주의", text)
        self.assertIn("y_max", text)
        self.assertEqual(rep["pairs"], [])
        self.assertIn("T_y", [k["key"] for k in rep["key_numbers"]])

    def test_report_ignores_unsaved_trial_and_marks_dirty(self):
        base, jid = self.joint("sliding")
        rep = self.ok("GET", f"{base}/joints/{jid}/report")
        self.assertTrue(rep["project"]["dirty"])                              # 커밋 전
        self.assertTrue(any("커밋 전" in c for c in rep["cautions"]))

    def test_unit_build_without_press(self):
        calc = {"tolerances": [], "dimensions": {"info.slot_hollow": {"value": False}}, "judgment": {
                    "grade": "pass", "grade_label": "합격", "conditions": []},
                "project": {"id": "p", "name": "n", "dirty": False}, "joint": {"name": "j"}, "causes": [],
                "mode": {"code": "worst_case_only"}, "parts": {"slot": {"name": "a", "alloy_code": "A6063-T5"},
                                                               "mate": {"name": "b", "material": "STS304"}},
                "finishes": {"slot": {"type": "none"}, "mate": {"type": "none"}}, "trace": [], "clearance": None,
                "press": None, "provisional": False, "current": {}}
        rep = ReportGenerator().build(calc, {"title": "t", "updated": "u", "files": [], "provisional_count": 0},
                                      {"current_version": 1, "dirty": False},
                                      {"info.slot_hollow": {"label": "슬롯 압출물이 중공 형재"}})
        self.assertEqual(rep["inputs"]["other"][0]["value"], "아니오")
        self.assertEqual(rep["inputs"]["parts"][1]["material"], "STS304")
        self.assertEqual(rep["summary"]["mode_label"], "최악조건 단독 (합격·불합격)")
        self.assertFalse(any("재조립" in c for c in rep["cautions"]))


if __name__ == "__main__":
    unittest.main()
