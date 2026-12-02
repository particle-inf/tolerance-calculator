"""JudgmentEngine — 결합 방식별 판정 (단위 기능, ② 계산 엔진).

하는 일
- 결합 방식별 판정 규칙 표(data/judgment_rules.json)를 읽는다. 새 결합 방식·조건은 표에 추가한다.
- 다른 단위 기능이 낸 조건 결과(최악조건·RSS 통과 여부)를 받아 등급과 원인을 낸다.

    판정 방식 worst_case_rss (기본, 3등급)
      모든 조건이 최악조건으로 통과                    → 합격
      최악조건은 실패한 조건이 있지만 모두 RSS로 통과   → 주의
      RSS로도 실패한 조건이 있음                        → 불합격
    판정 방식 worst_case_only (2등급)
      모든 조건이 최악조건으로 통과 → 합격, 아니면 불합격
    계산하지 않은 조건이 있고 실패한 조건은 없음        → 판정 보류 (합격으로 보지 않는다)

- 공차와 관계없는 조건(tolerance_dependent: false)은 RSS 결과를 최악조건 결과와 같게 본다.
- 압입형 결합에서 훅의 영구 변형은 정상이므로 원인으로 쓰지 않는다(규칙 표에도 없다).
- 계산은 하지 않는다. 판정 근거는 CalcTraceRecorder에 기록한다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

from calc_trace_recorder import CalcTraceRecorder

UNIT = "JudgmentEngine"
DEFAULT_RULES_PATH = Path(__file__).resolve().parent.parent / "data" / "judgment_rules.json"
MODES = ("worst_case_rss", "worst_case_only")
GRADE_ORDER = ("pass", "caution", "incomplete", "fail")  # 낮을수록 좋음 (여러 판정을 합칠 때 쓴다)
CONDITION_FIELDS = ("key", "label", "rule", "cause", "tolerance_dependent")


class JudgmentError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ConditionResult:
    """조건 하나의 계산 결과. rss가 None이면 최악조건 결과와 같다고 본다."""
    worst: bool
    rss: Optional[bool] = None
    detail: str = ""


@dataclass(frozen=True)
class Judgment:
    rule_key: str
    rule_label: str
    mode: str
    grade: str            # pass | caution | fail | incomplete
    grade_label: str
    conditions: tuple     # 조건별 dict
    causes: tuple         # 최악조건에서 실패한 조건의 원인
    rss_causes: tuple     # RSS로도 실패한 조건의 원인
    missing: tuple        # 계산하지 않은 조건

    def to_dict(self) -> dict:
        return {"rule": self.rule_key, "rule_label": self.rule_label, "mode": self.mode, "grade": self.grade,
                "grade_label": self.grade_label, "conditions": list(self.conditions), "causes": list(self.causes),
                "rss_causes": list(self.rss_causes), "missing": list(self.missing)}


class JudgmentEngine:
    def __init__(self, rules: dict):
        self.rules = self._validate(rules)

    @classmethod
    def load(cls, path: Optional[Union[str, Path]] = None) -> "JudgmentEngine":
        p = Path(path) if path is not None else DEFAULT_RULES_PATH
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise JudgmentError("rules_not_found", f"판정 규칙 파일이 없습니다: {p}") from None
        except json.JSONDecodeError as e:
            raise JudgmentError("bad_rules", f"판정 규칙 파일 JSON 오류 ({e.msg}, {e.lineno}행)") from None
        return cls(data)

    @staticmethod
    def _validate(data: dict) -> dict:
        if not isinstance(data, dict) or not isinstance(data.get("methods"), dict):
            raise JudgmentError("bad_rules", "판정 규칙 표에 methods가 있어야 합니다")
        grades = data.get("grades", {})
        for g in GRADE_ORDER:
            if not isinstance(grades.get(g), str):
                raise JudgmentError("bad_rules", f"등급 이름이 없습니다: {g}")
        for key, m in data["methods"].items():
            conds = m.get("conditions")
            if not m.get("label") or not isinstance(conds, list) or not conds:
                raise JudgmentError("bad_rules", f"{key}: label과 조건 목록이 있어야 합니다")
            seen = set()
            for c in conds:
                missing = [f for f in CONDITION_FIELDS if f not in c]
                if missing:
                    raise JudgmentError("bad_rules", f"{key}: 조건 항목이 빠졌습니다 ({', '.join(missing)})")
                if c["key"] in seen:
                    raise JudgmentError("bad_rules", f"{key}: 조건이 중복됩니다 ({c['key']})")
                seen.add(c["key"])
        return data

    # ------------------------------------------------------------ 조회
    def rule_keys(self) -> list:
        return list(self.rules["methods"])

    def rule(self, rule_key: str) -> dict:
        try:
            return self.rules["methods"][rule_key]
        except KeyError:
            raise JudgmentError("unknown_rule", f"판정 규칙이 없는 결합 방식입니다: {rule_key}") from None

    def grade_label(self, grade: str) -> str:
        return self.rules["grades"][grade]

    # ------------------------------------------------------------ 판정
    def judge(self, rule_key: str, results: dict, mode: str, trace: Optional[CalcTraceRecorder] = None,
              mode_source: str = "") -> Judgment:
        if mode not in MODES:
            raise JudgmentError("bad_mode", f"판정 방식은 {', '.join(MODES)} 중 하나입니다: {mode}")
        rule = self.rule(rule_key)
        known = {c["key"] for c in rule["conditions"]}
        unknown = sorted(set(results) - known)
        if unknown:
            raise JudgmentError("unknown_condition", f"{rule['label']}의 판정 조건이 아닙니다: {', '.join(unknown)}")

        rows, causes, rss_causes, missing = [], [], [], []
        any_caution = any_fail = False
        for c in rule["conditions"]:
            res = results.get(c["key"])
            if res is None and c.get("optional"):
                continue      # 선택 조건: 계산한 화면에서만 판정한다 (계산하지 않았다고 판정 보류로 만들지 않음)
            row = {"key": c["key"], "label": c["label"], "rule": c["rule"], "cause": c["cause"],
                   "tolerance_dependent": c["tolerance_dependent"]}
            if res is None:
                missing.append(c["label"])
                rows.append({**row, "worst": None, "rss": None, "status": "not_calculated",
                             "status_label": "계산 안 됨", "detail": ""})
                continue
            res = res if isinstance(res, ConditionResult) else ConditionResult(**res)
            rss = res.worst if (res.rss is None or not c["tolerance_dependent"]) else res.rss
            if res.worst:
                status, label = "ok", "충족"
            elif rss and mode == "worst_case_rss":
                status, label = "caution", "주의 (RSS로는 충족)"
                any_caution = True
                causes.append(c["cause"])
            else:
                status, label = "fail", "미충족"
                any_fail = True
                causes.append(c["cause"])
                if not rss:
                    rss_causes.append(c["cause"])
            rows.append({**row, "worst": res.worst, "rss": rss, "status": status, "status_label": label,
                         "detail": res.detail})

        grade = "fail" if any_fail else "incomplete" if missing else "caution" if any_caution else "pass"
        j = Judgment(rule_key, rule["label"], mode, grade, self.grade_label(grade), tuple(rows),
                     tuple(causes), tuple(rss_causes), tuple(missing))
        if trace is not None:
            summary = ", ".join(f"{r['label']} {r['status_label']}" for r in rows)
            trace.record(UNIT, "judgment", f"판정 ({rule['label']})", self.rules["grade_rules"][mode], summary,
                         j.grade_label, sources=(mode_source,) if mode_source else (),
                         note=("원인: " + ", ".join(causes)) if causes else "")
        return j
