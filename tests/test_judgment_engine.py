"""JudgmentEngine 단위 테스트.

- 규칙 표는 저장소의 data/judgment_rules.json을 읽는다.
- 등급 규칙은 조건 결과(참·거짓) 조합으로 검사한다 (임시값과 무관).
- 검산 사례의 판정은 임시값 파일의 expected_results와 대조한다.
"""

import copy
import json
import unittest

from calc_trace_recorder import CalcTraceRecorder
from force_estimator import ForceEstimator
from judgment_engine import DEFAULT_RULES_PATH, ConditionResult, JudgmentEngine, JudgmentError
from project_manager import ALLOWED_METHODS, JOINT_METHODS, JOINT_TARGETS
from standards_library import StandardsLibrary
from undercut_calculator import UndercutCalculator, UndercutInput

PRESS = "sliding_bar/two_side_press"


def ok(worst=True, rss=None):
    return ConditionResult(worst, rss)


class TestRulesFile(unittest.TestCase):
    def setUp(self):
        self.engine = JudgmentEngine.load()

    def test_every_joint_method_has_rules(self):
        expected = {f"{t}/{m}" for t, methods in ALLOWED_METHODS.items() for m in methods}
        self.assertEqual(set(self.engine.rule_keys()), expected)

    def test_labels_use_project_terms(self):
        for key in self.engine.rule_keys():
            rule = self.engine.rule(key)
            with self.subTest(rule=key):
                self.assertEqual(rule["label"], f"{JOINT_TARGETS[rule['target']]} · {JOINT_METHODS[rule['method']]}")
                text = json.dumps(rule, ensure_ascii=False)
                self.assertNotIn("스냅", text)
                self.assertNotIn("완전 압입형", text)
                self.assertNotIn("영구 변형", " ".join(c["cause"] for c in rule["conditions"]))

    def test_broken_rules_rejected(self):
        data = json.loads(DEFAULT_RULES_PATH.read_text(encoding="utf-8"))
        bad = copy.deepcopy(data)
        del bad["methods"][PRESS]["conditions"][0]["cause"]
        with self.assertRaises(JudgmentError) as c:
            JudgmentEngine(bad)
        self.assertEqual(c.exception.code, "bad_rules")
        bad = copy.deepcopy(data)
        bad["methods"][PRESS]["conditions"].append(copy.deepcopy(bad["methods"][PRESS]["conditions"][0]))
        with self.assertRaises(JudgmentError):
            JudgmentEngine(bad)
        bad = copy.deepcopy(data)
        del bad["grades"]["caution"]
        with self.assertRaises(JudgmentError):
            JudgmentEngine(bad)

    def test_new_method_needs_no_code_change(self):
        data = json.loads(DEFAULT_RULES_PATH.read_text(encoding="utf-8"))
        data["methods"]["sliding_bar/new_method"] = {
            "target": "sliding_bar", "method": "new_method", "label": "시험용 결합",
            "conditions": [{"key": "x_ok", "label": "시험 조건", "rule": "x ≥ 0", "cause": "시험 원인",
                            "tolerance_dependent": False}]}
        j = JudgmentEngine(data).judge("sliding_bar/new_method", {"x_ok": ok(False)}, "worst_case_rss")
        self.assertEqual((j.grade, j.causes), ("fail", ("시험 원인",)))


class TestGrades(unittest.TestCase):
    def setUp(self):
        self.engine = JudgmentEngine.load()

    def judge(self, mode="worst_case_rss", **results):
        return self.engine.judge(PRESS, results, mode)

    def test_all_pass(self):
        j = self.judge(retention_possible=ok(), range_ok=ok(), hand_ok=ok())
        self.assertEqual((j.grade, j.grade_label, j.causes), ("pass", "합격", ()))

    def test_worst_fail_rss_pass_is_caution(self):
        j = self.judge(retention_possible=ok(), range_ok=ok(False, True), hand_ok=ok())
        self.assertEqual((j.grade, j.grade_label), ("caution", "주의"))
        self.assertEqual(j.causes, ("공차 범위 부족",))
        self.assertEqual(j.rss_causes, ())
        row = next(c for c in j.conditions if c["key"] == "range_ok")
        self.assertEqual(row["status"], "caution")

    def test_rss_fail_is_fail(self):
        j = self.judge(retention_possible=ok(), range_ok=ok(False, False), hand_ok=ok())
        self.assertEqual((j.grade, j.rss_causes), ("fail", ("공차 범위 부족",)))

    def test_fail_beats_caution(self):
        j = self.judge(retention_possible=ok(False), range_ok=ok(False, True), hand_ok=ok())
        self.assertEqual(j.grade, "fail")
        self.assertEqual(j.causes, ("잔류 걸림량 부족", "공차 범위 부족"))

    def test_worst_case_only_has_two_grades(self):
        j = self.judge("worst_case_only", retention_possible=ok(), range_ok=ok(False, True), hand_ok=ok())
        self.assertEqual((j.grade, j.grade_label), ("fail", "불합격"))
        self.assertEqual(j.rss_causes, ())   # RSS로는 통과했으므로 RSS 원인은 아님

    def test_rss_ignored_for_tolerance_independent_condition(self):
        # 손 조립은 공차와 무관: rss=True를 줘도 최악조건 결과(실패)를 따른다
        j = self.judge(retention_possible=ok(), range_ok=ok(), hand_ok=ok(False, True))
        self.assertEqual(j.grade, "fail")

    def test_missing_condition_is_incomplete_not_pass(self):
        j = self.judge(retention_possible=ok(), hand_ok=ok())
        self.assertEqual((j.grade, j.grade_label, j.missing), ("incomplete", "판정 보류", ("공차 범위",)))
        j = self.judge(retention_possible=ok(False), hand_ok=ok())
        self.assertEqual(j.grade, "fail")  # 실패가 있으면 보류보다 불합격

    def test_errors(self):
        for kwargs, code in (({"rule_key": "x/y"}, "unknown_rule"), ({"mode": "기타"}, "bad_mode"),
                             ({"results": {"없는조건": {"worst": True}}}, "unknown_condition")):
            args = {"rule_key": PRESS, "results": {}, "mode": "worst_case_rss", **kwargs}
            with self.subTest(code=code), self.assertRaises(JudgmentError) as c:
                self.engine.judge(**args)
            self.assertEqual(c.exception.code, code)

    def test_trace_records_judgment(self):
        tr = CalcTraceRecorder()
        self.engine.judge(PRESS, {"retention_possible": ok(), "range_ok": ok(False, True), "hand_ok": ok()},
                          "worst_case_rss", tr, "기본값")
        e = tr.find("judgment")
        self.assertEqual((e.unit, e.value), ("JudgmentEngine", "주의"))
        self.assertIn("공차 범위 부족", e.note)


class TestExpectedCases(unittest.TestCase):
    """검산 사례 4건: 조건 계산 → 판정이 기대 판정·원인과 같아야 한다."""

    def test_expected_judgments(self):
        lib = StandardsLibrary.load()
        exp = lib.expected_results()
        a = exp["assumptions"]
        alloy = lib.get(a["material"]).get("alloy_temper")
        hand = lib.get("undercut.hand_assembly_limit")
        engine = JudgmentEngine.load()
        for c in exp["cases"]:
            with self.subTest(L=c["L_mm"], t=c["t_mm"]):
                tr = CalcTraceRecorder()
                r = UndercutCalculator(lib).calculate(UndercutInput(alloy, c["L_mm"], c["t_mm"], a["b_mm"], a["T_y_mm"]), tr)
                fe = ForceEstimator()
                hand_ok = fe.hand_assembly(fe.insertion(r, r.y_max, tr, "m", "y_max"), hand.get("N_per_mm"), tr)
                j = engine.judge(PRESS, {"retention_possible": ok(r.retention_possible),
                                         "range_ok": ok(r.range_ok, r.range_ok_rss), "hand_ok": ok(hand_ok)},
                                 "worst_case_rss", tr)
                self.assertEqual(j.grade_label, c["judgment"])
                self.assertEqual(sorted(j.causes), sorted(c["causes"]))


class TestOptionalConditions(unittest.TestCase):
    """선택 조건(optional): 계산한 화면에서만 판정하고, 계산하지 않으면 판정 보류로 만들지 않는다."""

    def setUp(self):
        self.je = JudgmentEngine({
            "grades": {"pass": "합격", "caution": "주의", "fail": "불합격", "incomplete": "판정 보류"},
            "grade_rules": {"worst_case_rss": "3등급", "worst_case_only": "단독"},
            "methods": {"x/y": {"target": "x", "method": "y", "label": "시험", "conditions": [
                {"key": "a", "label": "A", "rule": "a", "cause": "원인 A", "tolerance_dependent": True},
                {"key": "b", "label": "B", "rule": "b", "cause": "원인 B", "tolerance_dependent": True,
                 "optional": True}]}}})

    def test_missing_optional_is_skipped(self):
        j = self.je.judge("x/y", {"a": {"worst": True}}, "worst_case_rss")
        self.assertEqual(j.grade, "pass")
        self.assertEqual([c["key"] for c in j.conditions], ["a"])
        self.assertEqual(j.missing, ())

    def test_given_optional_is_judged(self):
        j = self.je.judge("x/y", {"a": {"worst": True}, "b": {"worst": False, "rss": False}}, "worst_case_rss")
        self.assertEqual((j.grade, j.causes), ("fail", ("원인 B",)))

    def test_two_side_rules_mark_actual_range_optional(self):
        rules = {c["key"]: c for c in JudgmentEngine.load().rule("sliding_bar/two_side_press")["conditions"]}
        self.assertTrue(rules["undercut_min_ok"].get("optional") and rules["undercut_max_ok"].get("optional"))
        self.assertFalse(rules["range_ok"].get("optional", False))


if __name__ == "__main__":
    unittest.main()
