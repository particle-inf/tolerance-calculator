"""합성 사례 검증 (MVP 관문). 여러 단위 기능을 함께 거치는 검증 테스트이며 단위 기능 자체의 테스트가 아니다.

- data/synthetic_cases.json의 사례를 실제 웹 API 경로(프로젝트 → 부품 → 결합부 저장 → 결합부 계산)로 계산해
  기대 판정·원인과 대조한다. 합격 기준: 불량 사례 미검출 0건, 양호 사례 모두 합격.
- 사례마다 보고서가 같은 판정으로 만들어지고, 계산 이력이 남아 같은 결과로 다시 계산되는지 확인한다.
- 불량 사례의 권장안을 실제로 적용하면 권장안에 적힌 예상 판정이 나오는지 확인한다.
- 공차를 모두 직접 지정한 사례로 틈새·겹침량·RSS를 수계산 값과 0.001 mm보다 작은 오차로 대조한다.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from standards_library import StandardsLibrary  # noqa: E402
from synthetic_cases import SyntheticRunner, summary  # noqa: E402
from web_app import WebApp, _apply_changes  # noqa: E402

LIB = StandardsLibrary.load()


class TestSyntheticCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runner = SyntheticRunner(LIB)
        cls.results = cls.runner.run_all()
        cls.by_id = {x["id"]: x for x in cls.results}

    @classmethod
    def tearDownClass(cls):
        cls.runner.close()

    def test_every_case_matches_expectation(self):
        for x in self.results:
            with self.subTest(case=x["id"]):
                self.assertIn(x["grade"], x["expect"]["grades"], x["causes"])
                self.assertTrue(set(x["expect"]["causes"]) <= set(x["causes"]), x["causes"])

    def test_pass_criteria(self):
        s = summary(self.results)
        self.assertEqual(s["missed"], [])                 # 불량 사례 미검출 0건
        self.assertEqual(s["good_not_pass"], [])          # 양호 사례는 모두 합격
        self.assertTrue(s["passed"])

    def test_cases_cover_every_method_and_cause(self):
        """결합 방식 다섯 가지 모두 양호·불량 사례가 있고, 판정 규칙의 원인 문구가 모두 불량 사례로 검출된다."""
        rules = json.loads((ROOT / "data" / "judgment_rules.json").read_text(encoding="utf-8"))["methods"]
        for method, rule in rules.items():
            with self.subTest(method=method):
                mine = [x for x in self.results if x["method"] == method]
                self.assertTrue(any(not x["defect"] for x in mine), "양호 사례 없음")
                found = {c for x in mine if x["defect"] for c in x["expect"]["causes"]}
                self.assertEqual({c["cause"] for c in rule["conditions"]} - found, set())

    def test_three_grades_and_worst_case_only_mode(self):
        """경계를 0.001 mm 넘으면 최악조건은 실패하고 RSS는 통과해 '주의', 최악조건 단독 모드에서는 '불합격'."""
        self.assertEqual(self.by_id["S-MIN"]["grade"], "caution")
        self.assertEqual(self.by_id["S-MIN-WC"]["grade"], "fail")
        self.assertEqual(self.by_id["S-MIN-WC"]["response"]["mode"]["code"], "worst_case_only")
        self.assertEqual(self.by_id["S-MAX-BIG"]["grade"], "fail")

    def test_boundary_cases_sit_on_the_limit(self):
        """경계 사례는 계산값이 기준값과 같다 (같으면 합격)."""
        r = self.by_id["S-MIN-EDGE"]["response"]
        c_req = r["clearance"]["criteria"]["c_req"]["value"]
        self.assertAlmostEqual(min(p["C_min_eff"] for p in r["clearance"]["pairs"]), c_req, places=9)
        r = self.by_id["S-MAX-EDGE"]["response"]
        self.assertAlmostEqual(r["clearance"]["lateral"]["max_eff"], r["clearance"]["criteria"]["c_allow"]["value"], places=9)
        r = self.by_id["G-INS-EDGE"]["response"]
        self.assertAlmostEqual(min(p["C_min_eff"] for p in r["clearance"]["pairs"]),
                               r["clearance"]["criteria"]["c_insert"]["value"], places=9)
        r = self.by_id["O-GLASS-EDGE"]["response"]["press"]["sliding"]
        self.assertAlmostEqual(r["delta_C"], r["compression_allow"], places=9)
        r = self.by_id["O-YMAX-EDGE"]["response"]["press"]
        self.assertAlmostEqual(r["undercut"]["y_act_max"], r["values"]["y_max"], places=9)
        for cid in ("S-MIN-EDGE", "S-MAX-EDGE", "G-INS-EDGE", "O-GLASS-EDGE", "O-YMAX-EDGE", "O-ASSY-EDGE", "S-OVL-EDGE"):
            self.assertEqual(self.by_id[cid]["grade"], "pass", cid)

    def test_two_side_cases_match_expected_results(self):
        """검산 기대값(훅 4개 사례)과 걸림량 수치가 같다."""
        exp = {(c["L_mm"], c["t_mm"]): c for c in LIB.expected_results()["cases"]}
        for cid in ("T-10x1.2", "T-10x1.0", "T-8x1.5", "T-12x1.2"):
            x = self.by_id[cid]
            c = exp[tuple(self.runner.spec["cases"][[k["id"] for k in self.runner.spec["cases"]].index(cid)]["hook_case"])]
            p = x["response"]["press"]
            with self.subTest(case=cid):
                self.assertAlmostEqual(p["stack"]["T_y"], LIB.expected_results()["assumptions"]["T_y_mm"], places=9)
                self.assertAlmostEqual(p["values"]["y_max"], c["y_max_mm"], places=2)
                self.assertAlmostEqual(p["nominal"]["B"], c["y_nom_B_mm"], places=2)
                self.assertAlmostEqual(p["insertion"]["W_ins_per_mm"], c["W_ins_N_per_mm"], places=2)

    def test_report_and_audit_replay_for_every_case(self):
        api = self.runner.api
        for x in self.results:
            with self.subTest(case=x["id"]):
                mode = x["response"]["mode"]
                q = f"?mode={mode['code']}" if mode["origin"] == "selected" else ""   # 화면에서 고른 판정 방식
                rep = api("GET", f"{x['base']}/joints/{x['jid']}/report{q}")
                self.assertEqual(rep["summary"]["grade"], x["grade"])
                self.assertEqual(rep["summary"]["causes"], x["causes"])
                self.assertEqual(rep["summary"]["mode"]["code"], mode["code"])
                self.assertEqual(rep["summary"]["mode_selected"], bool(q))
                recs = api("GET", f"{x['base']}/audit?jid={x['jid']}")["records"]
                self.assertTrue(recs)
                again = api("POST", f"{x['base']}/audit/{recs[0]['id']}/replay")
                self.assertTrue(again["same_result"], again)

    def test_first_advice_gives_its_expected_grade(self):
        """불량 사례의 첫 권장안을 저장된 치수에 적용해 다시 계산하면 권장안의 예상 판정이 나온다."""
        api = self.runner.api
        no_advice = []
        for x in self.results:
            if not x["defect"]:
                continue
            advice = x["response"]["advice"]
            if not advice:
                no_advice.append(x["id"])
                continue
            a = advice[0]
            with self.subTest(case=x["id"], proposal=a["title"]):
                values, _ = _apply_changes(x["dims"], {}, a["changes"])
                api("PATCH", f"{x['base']}/joints/{x['jid']}", {"dimensions": values})
                body = {"mode": x["response"]["mode"]["code"]}
                after = api("POST", f"{x['base']}/joints/{x['jid']}/clearance", body)
                self.assertEqual(after["judgment"]["grade"], a["expected"]["grade"])
                self.assertEqual(after["causes"], a["expected"]["causes"])
                api("PATCH", f"{x['base']}/joints/{x['jid']}", {"dimensions": x["dims"]})   # 되돌림
        # 걸림량 자체가 모자란 훅(잔류 걸림량 부족)도 훅 치수 탐색 권장안이 있어야 한다
        self.assertEqual(no_advice, [])


class TestHandCalculation(unittest.TestCase):
    """수계산 대조. 공차를 모두 직접 지정하고 표면처리·결합 길이 없이 계산해 기준 데이터 값에 기대지 않는다."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = WebApp(LIB, projects_dir=Path(self.tmp.name) / "projects")

    def tearDown(self):
        self.tmp.cleanup()

    def api(self, method, target, body=None):
        raw = b"" if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        res = self.app.handle(method, target, raw, {"Content-Type": "application/json", "Host": "127.0.0.1:8000"})
        self.assertLess(res.status, 300, res.body.decode("utf-8"))
        return res.json()

    def joint(self, target, method, dims):
        p = self.api("POST", "/api/projects", {"name": "수계산", "description": "", "author": "kim"})
        base = f"/api/projects/{p['id']}"
        fr = self.api("POST", f"{base}/parts", {"name": "프레임", "kind": "slot_extrusion", "alloy_code": "A6063-T5"})["part_id"]
        mate = ({"name": "바", "kind": "sliding_bar", "alloy_code": "A6063-T5"} if target == "sliding_bar"
                else {"name": "경첩", "kind": "hardware", "material": "STS304"})
        m = self.api("POST", f"{base}/parts", mate)["part_id"]
        jid = self.api("POST", f"{base}/joints", {"name": "수계산", "slot_part_id": fr, "mate_part_id": m,
                                                  "target": target, "method": method, "dimensions": dims})["joint_id"]
        return self.api("POST", f"{base}/joints/{jid}/clearance", {})

    def test_sliding_by_hand(self):
        """H₁ 20 ±0.10, H₂ 10 +0.08/−0.04, H₃ 8 ±0.05, R₁ 18.5 ±0.05, R₂ 9.6 +0.02/−0.06, R₃ 7.5 ±0.05.
        C₁ = 20.10 − 18.45 = 1.65 / 19.90 − 18.55 = 1.35
        C₂ = 10.08 − 9.54 = 0.54 / 9.96 − 9.62 = 0.34   (비대칭 공차)
        C₃ = 8.05 − 7.45 = 0.60 / 7.95 − 7.55 = 0.40
        겹침량 최소 = (R₁ 최소 − H₂ 최대)/2 = (18.45 − 10.08)/2 = 4.185
        좌우 흔들림 최대 = min(1.65, 0.54) = 0.54
        C₂ RSS: 가운데 (0.54 + 0.34)/2 = 0.44, 절반폭 √(0.06² + 0.04²) = √0.0052 = 0.072111 → 0.367889 ~ 0.512111"""
        t = lambda n, p, m: {"nominal": n, "tol_plus": p, "tol_minus": m}
        r = self.joint("sliding_bar", "sliding", {
            "slot.H1": t(20, 0.10, 0.10), "slot.H2": t(10, 0.08, 0.04), "slot.H3": t(8, 0.05, 0.05),
            "slot.H_lip": t(2, 0.05, 0.05), "slider.R1": t(18.5, 0.05, 0.05), "slider.R2": t(9.6, 0.02, 0.06),
            "slider.R3": t(7.5, 0.05, 0.05)})
        c = r["clearance"]
        pairs = {p["key"]: p for p in c["pairs"]}
        for key, mx, mn in (("C1", 1.65, 1.35), ("C2", 0.54, 0.34), ("C3", 0.60, 0.40)):
            with self.subTest(pair=key):
                self.assertAlmostEqual(pairs[key]["C_max_eff"], mx, places=6)
                self.assertAlmostEqual(pairs[key]["C_min_eff"], mn, places=6)
        self.assertAlmostEqual(c["overlap"]["min_eff"], 4.185, places=6)
        self.assertAlmostEqual(c["lateral"]["max_eff"], 0.54, places=6)
        self.assertAlmostEqual(pairs["C2"]["rss_min"], 0.44 - 0.0052 ** 0.5, places=6)
        self.assertAlmostEqual(pairs["C2"]["rss_max"], 0.44 + 0.0052 ** 0.5, places=6)
        self.assertAlmostEqual(0.0052 ** 0.5, 0.072111, places=6)
        self.assertTrue(c["form"]["missing_length"])         # 결합 길이 없음 → 진직도 보정 없음
        crit = {k: v["value"] for k, v in c["criteria"].items()}
        want = "pass" if (0.34 >= crit["c_req"] and 0.60 <= crit["c_allow"] and 4.185 >= crit["o_req"]) else "fail"
        self.assertEqual(r["judgment"]["grade"], want)

    def test_hinge_by_hand(self):
        """H₁ 20 ±0.1, H₂ 10 ±0.1, R₁ 18 ±0.05, R₂ 9.5 ±0.05 (경첩 도면 공차).
        삽입 틈새 = min(19.9 − 18.05, 9.9 − 9.55) = min(1.85, 0.35) = 0.35
        흔들림 = min(20.1 − 17.95, 10.1 − 9.45) = min(2.15, 0.65) = 0.65
        겹침량 최소 = (17.95 − 10.1)/2 = 3.925"""
        t = lambda n, p: {"nominal": n, "tol_plus": p, "tol_minus": p}
        r = self.joint("hardware", "hinge", {
            "slot.H1": t(20, 0.1), "slot.H2": t(10, 0.1), "slot.H3": t(8, 0.1), "slot.H_lip": t(2, 0.05),
            "hinge.R1": t(18, 0.05), "hinge.R2": t(9.5, 0.05)})
        c = r["clearance"]
        self.assertAlmostEqual(min(p["C_min_eff"] for p in c["pairs"]), 0.35, places=6)
        self.assertAlmostEqual(c["lateral"]["max_eff"], 0.65, places=6)
        self.assertAlmostEqual(c["overlap"]["min_eff"], 3.925, places=6)
        crit = {k: v["value"] for k, v in c["criteria"].items()}
        want = "pass" if (0.35 >= crit["c_insert"] and 0.65 <= crit["c_allow"] and 3.925 >= crit["o_req"]) else "fail"
        self.assertEqual(r["judgment"]["grade"], want)


if __name__ == "__main__":
    unittest.main()
