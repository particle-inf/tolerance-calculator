"""DimensionInput — 결합 방식별 치수 입력 검사 (단위 기능, ① 입력 화면).

하는 일
- JointTypeSelector가 정한 입력 항목대로 치수 값을 검사하고 정리(normalize)한다.
  · 길이는 0보다 큰 숫자, 각도는 0°보다 크고 90°보다 작은 숫자
  · 압출 치수는 치수 종류(벽두께 / 개방 / 폐쇄)를 반드시 지정
  · 하드웨어 치수는 도면 공차(+/−)를 넣거나 일반공차 적용을 골라야 함 (압출 공차는 쓰지 않음)
  · 선택지 항목(유리 두께)은 정해진 값 중 하나
  · 템플릿의 형상 확인 규칙(예: H₁ > H₂)
- 기본값이 있는 항목은 비어 있으면 기본값을 채운다.
- 틈새·겹침량 같은 결합 판정은 하지 않는다 (ClearanceCalculator·JudgmentEngine의 몫).

치수 값 형식 (항목 key마다 하나)
    {"nominal": 숫자, "kind": "wall|open|closed"}                 압출 치수 (공차는 ToleranceAssigner가 공차표에서 부여)
    {"nominal": 숫자, "kind": ..., "tol_plus": 숫자, "tol_minus": 숫자}  압출 치수, 공차를 사용자가 덮어씀
    {"nominal": 숫자, "kind": ..., "grade": "standard|precision"}   압출 치수, 공차 등급을 치수마다 지정
                                                                    (없으면 설정의 기본 압출 공차 등급)
    {"nominal": 숫자, "tol_plus": 숫자, "tol_minus": 숫자}        하드웨어 치수, 도면 공차 (둘 다 0 이상, 위·아래 편차 크기)
    {"nominal": 숫자, "general_tolerance": true}                    하드웨어 치수, 일반공차 적용
    {"value": 값}                                                   각도·선택·참거짓 등
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from joint_type_selector import DIM_KINDS, JointTypeSelector
from standards_library import EXTRUSION_GRADES

OPS = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b, "<=": lambda a, b: a <= b}


@dataclass
class DimensionResult:
    rule: str
    ok: bool
    errors: list = field(default_factory=list)     # [{section, key, code, message}]
    warnings: list = field(default_factory=list)
    values: dict = field(default_factory=dict)     # 정리된 치수 값
    complete: bool = False                         # 필수 항목이 모두 들어왔는지

    def to_dict(self) -> dict:
        return {"rule": self.rule, "ok": self.ok, "complete": self.complete, "errors": self.errors,
                "warnings": self.warnings, "values": self.values}


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)) and math.isfinite(v):
        return float(v)
    if isinstance(v, str) and v.strip():
        try:
            x = float(v.strip())
        except ValueError:
            return None
        return x if math.isfinite(x) else None
    return None


class DimensionInput:
    def __init__(self, selector: JointTypeSelector):
        self.selector = selector

    @staticmethod
    def _tolerance(raw: dict, nominal: float, name: str, sname: str, key: str, err):
        """위·아래 편차 크기 (+tol_plus / −tol_minus). 둘 다 0 이상이고 아래 편차는 공칭보다 작아야 한다."""
        plus, minus = _num(raw.get("tol_plus")), _num(raw.get("tol_minus"))
        if plus is None or minus is None:
            err(sname, key, "bad_tolerance", f"{name}의 공차는 + 편차와 − 편차를 모두 숫자로 넣습니다")
            return None
        if plus < 0 or minus < 0:
            err(sname, key, "bad_tolerance", f"{name}의 공차는 0 이상인 편차 크기로 넣습니다 (+{plus} / −{minus})")
            return None
        if minus >= nominal:
            err(sname, key, "bad_tolerance", f"{name}의 아래 편차가 공칭 치수보다 큽니다")
            return None
        return plus, minus

    def validate(self, target: str, method: str, dimensions: dict) -> DimensionResult:
        tpl = self.selector.template(target, method)
        dims = dimensions if isinstance(dimensions, dict) else {}
        res = DimensionResult(tpl["rule"], True)
        known = set()

        def err(sec, key, code, message):
            res.errors.append({"section": sec, "key": key, "code": code, "message": message})

        for sec in tpl["sections"]:
            sname = sec["name"]
            numbers = {}
            for f in sec["fields"]:
                key = f["key"]
                fid = f"{sname}.{key}"
                known.add(fid)
                raw = dims.get(fid, {})
                raw = raw if isinstance(raw, dict) else {"value": raw}
                name = f"{f['label']}({f.get('symbol') or key})"

                if f["type"] == "bool":
                    v = raw.get("value", f.get("default", False))
                    if not isinstance(v, bool):
                        err(sname, key, "not_bool", f"{name}는 예/아니오로 고릅니다")
                        continue
                    res.values[fid] = {"value": v}
                    continue

                if f["type"] == "choice":
                    v = raw.get("value", f.get("default"))
                    choices = [c["value"] for c in f.get("choices", [])]
                    if v is None or v == "":
                        err(sname, key, "missing", f"{name}를 고르세요")
                        continue
                    vn = _num(v)
                    if vn not in choices:
                        err(sname, key, "bad_choice", f"{name}는 {', '.join(str(c) for c in choices)} 중 하나입니다")
                        continue
                    res.values[fid] = {"value": vn}
                    continue

                value_key = "value" if f["type"] == "angle" else "nominal"
                given = raw.get(value_key, raw.get("value"))
                if given is None or given == "":
                    if f.get("optional"):          # 선택 입력: 비우면 저장하지 않는다 (계산 쪽에서 자동 값을 씀)
                        continue
                    if f.get("default") is not None:
                        given = f["default"]
                    else:
                        err(sname, key, "missing", f"{name}를 넣으세요")
                        continue
                v = _num(given)
                if v is None:
                    err(sname, key, "not_number", f"{name}는 숫자여야 합니다: {given}")
                    continue
                if f["type"] == "angle":
                    if not 0 < v < 90:
                        err(sname, key, "out_of_range", f"{name}는 0°보다 크고 90°보다 작아야 합니다: {v}")
                        continue
                    res.values[fid] = {"value": v}
                    numbers[key] = v
                    continue
                if v <= 0:
                    err(sname, key, "not_positive", f"{name}는 0보다 커야 합니다: {v}")
                    continue
                entry = {"nominal": v}
                if f.get("dim_kind"):
                    kind = raw.get("kind") or f["dim_kind"]
                    if kind not in DIM_KINDS:
                        err(sname, key, "bad_kind", f"{name}의 치수 종류는 벽두께·개방 치수·폐쇄 치수 중 하나입니다")
                        continue
                    entry["kind"] = kind
                    grade = raw.get("grade")
                    if grade not in (None, ""):
                        if grade not in EXTRUSION_GRADES:
                            err(sname, key, "bad_grade", f"{name}의 공차 등급은 보통 공차·정밀 공차 중 하나입니다")
                            continue
                        entry["grade"] = grade
                    if raw.get("tol_plus") not in (None, "") or raw.get("tol_minus") not in (None, ""):
                        tol = self._tolerance(raw, v, name, sname, key, err)   # 공차 덮어쓰기
                        if tol is None:
                            continue
                        entry.update(tol_plus=tol[0], tol_minus=tol[1])
                if f.get("tolerance") == "drawing":
                    if raw.get("general_tolerance"):
                        entry["general_tolerance"] = True
                    else:
                        if _num(raw.get("tol_plus")) is None and _num(raw.get("tol_minus")) is None:
                            err(sname, key, "tolerance_required",
                                f"{name}의 도면 공차(+/−)를 넣거나 일반공차 적용을 고르세요")
                            continue
                        tol = self._tolerance(raw, v, name, sname, key, err)
                        if tol is None:
                            continue
                        entry.update(tol_plus=tol[0], tol_minus=tol[1])
                res.values[fid] = entry
                numbers[key] = v

            for c in sec.get("checks", []):
                a, b = numbers.get(c["left"]), numbers.get(c["right"])
                if a is not None and b is not None and not OPS[c["op"]](a, b):
                    err(sname, c["left"], "shape", c["message"])

        unknown = sorted(set(dims) - known)
        if unknown:
            res.warnings.append({"code": "ignored", "message": f"이 결합 방식에 없는 항목은 저장하지 않습니다: {', '.join(unknown)}"})
        res.ok = not res.errors
        res.complete = res.ok
        return res
