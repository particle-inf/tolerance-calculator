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

    def test_report_uses_mode_chosen_on_screen(self):
        """화면에서 고른 판정 방식(?mode=)으로 보고서를 만들면 화면과 같은 등급이 나온다. 없으면 저장된 설정."""
        base, jid = self.joint("sliding")
        for mode in ("worst_case_only", "worst_case_rss"):
            with self.subTest(mode=mode):
                calc = self.ok("POST", f"{base}/joints/{jid}/clearance", {"mode": mode})
                rep = self.ok("GET", f"{base}/joints/{jid}/report?mode={mode}")
                self.assertEqual(rep["summary"]["mode"]["code"], mode)
                self.assertEqual((rep["summary"]["grade"], rep["summary"]["causes"]),
                                 (calc["judgment"]["grade"], calc["causes"]))
        saved = self.ok("GET", f"{base}/joints/{jid}/report")
        self.assertFalse(saved["summary"]["mode_selected"])
        chosen = self.ok("GET", f"{base}/joints/{jid}/report?mode=worst_case_only")
        self.assertEqual(chosen["summary"]["mode_selected"], saved["summary"]["mode"]["code"] != "worst_case_only")
        res = self.app.handle("GET", f"{base}/joints/{jid}/report?mode=nonsense", b"", {"Host": "127.0.0.1:8000"})
        self.assertEqual(res.status, 400)
        self.assertEqual(res.json()["error"]["code"], "bad_mode")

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

    def test_margins_tight_flags_and_checklist(self):
        """경첩 삽입 틈새를 기준보다 0.01 mm만 크게 만들면 '빠듯함'으로 표시되고 확인할 사항에 오른다."""
        p = self.ok("POST", "/api/projects", {"name": "여유", "description": "", "author": "kim"})
        base = f"/api/projects/{p['id']}"
        fr = self.ok("POST", f"{base}/parts", {"name": "프레임", "kind": "slot_extrusion", "alloy_code": "A6063-T5"})["part_id"]
        run = self.ok("POST", f"{base}/parts", {"name": "경첩", "kind": "hardware", "material": "STS304"})["part_id"]
        lib = StandardsLibrary.load()
        c_ins = lib.get("clearance.min_insert.hinge").get("mm")
        h2 = 10.0
        t_h2 = lib.extrusion_tolerance(h2, "open").value["tol_mm"]
        r2 = h2 - t_h2 - 0.05 - c_ins - 0.01                       # 삽입 틈새 여유 0.01 mm
        dims = {"slot.H1": {"nominal": 20}, "slot.H2": {"nominal": h2}, "slot.H3": {"nominal": 8},
                "slot.H_lip": {"nominal": 2}, "hinge.R1": {"nominal": 15, "tol_plus": 0.05, "tol_minus": 0.05},
                "hinge.R2": {"nominal": round(r2, 4), "tol_plus": 0.05, "tol_minus": 0.05}}
        jid = self.ok("POST", f"{base}/joints", {"name": "경첩", "slot_part_id": fr, "mate_part_id": run,
                                                 "target": "hardware", "method": "hinge", "dimensions": dims})["joint_id"]
        rep = self.ok("GET", f"{base}/joints/{jid}/report")
        m = {c["key"]: c["margin"] for c in rep["conditions"]}
        ins = m["insert_clearance_ok"]
        self.assertAlmostEqual(ins["margin"], 0.01, places=6)
        self.assertEqual((ins["op"], ins["tight"]), ("≥", True))
        self.assertFalse(m["overlap_ok"]["tight"])
        tm = lib.get("report.tight_margin")
        self.assertEqual(rep["tight_rule"]["ratio"], tm.get("ratio"))
        self.assertTrue(any("여유가 빠듯한 조건" in x and "최소 삽입 틈새" in x for x in rep["checklist"]))

    def test_essential_formulas_and_numbered_sources(self):
        base, jid = self.joint("one_side_press")
        rep = self.ok("GET", f"{base}/joints/{jid}/report")
        ess = [f for f in rep["formulas"] if f["essential"]]
        self.assertLess(len(ess), len(rep["formulas"]) / 2)       # 판정 경로 식만 (전체의 절반 미만)
        keys = {f["key"] for f in ess}
        cond_keys = {c["key"] for c in rep["conditions"]}
        self.assertFalse(cond_keys & keys)                        # 조건 비교는 첫 쪽 여유 표에 있으므로 뺀다
        self.assertTrue({"T_y", "y_max", "y_min", "delta_C", "C1.min_eff"} <= keys)
        self.assertNotIn("C1.rss", keys)
        nos = [s["no"] for s in rep["standards"]["sources"]]
        self.assertEqual(nos, list(range(1, len(nos) + 1)))
        by_key = {s["key"]: s["no"] for s in rep["standards"]["sources"]}
        for r in rep["inputs"]["dimensions"]:
            with self.subTest(dim=r["fid"]):
                self.assertEqual(r["src_no"], by_key[r["source"].split(":")[0].strip()])
        # B 방식 자동 적용의 최소 걸림량 경계는 설계 의도라 '빠듯함'으로 표시하지 않는다
        m = {c["key"]: c["margin"] for c in rep["conditions"]}
        self.assertEqual(m["undercut_min_ok"]["margin"], 0.0)
        self.assertFalse(m["undercut_min_ok"]["tight"])
        self.assertTrue(m["undercut_min_ok"]["note"])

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
