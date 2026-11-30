"""JointTypeSelector — 결합 대상·방식 선택과 방식별 입력 항목 결정 (단위 기능, ① 입력 화면).

하는 일
- 결합 대상(슬라이딩 바 / 하드웨어)을 고르면 그 대상의 하위 결합 방식만 돌려준다.
- 결합 방식을 고르면 그 방식에 필요한 입력 항목(결합 형상 템플릿, data/joint_templates.json)을 돌려준다.
  기본값이 기준 데이터에 있는 항목(삽입면·이탈면 각도, 유리 두께 선택지)은 StandardsLibrary에서 채운다.

설계 원칙
- 결합 대상·방식 이름과 허용 조합은 ProjectManager의 정의를 그대로 쓴다(용어 통일).
- 새 결합 방식·입력 항목은 템플릿 파일에 추가한다. 표준 라이브러리만 쓴다.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Optional, Union

from project_manager import ALLOWED_METHODS, JOINT_METHODS, JOINT_TARGETS
from standards_library import StandardsLibrary

DEFAULT_TEMPLATES_PATH = Path(__file__).resolve().parent.parent / "data" / "joint_templates.json"
FIELD_TYPES = ("length", "angle", "choice", "bool")
DIM_KINDS = ("wall", "open", "closed")
DIM_KIND_LABELS = {"wall": "벽두께", "open": "개방 치수", "closed": "폐쇄 치수"}
METHOD_HINTS = {
    "sliding": "길이 방향으로 미끄러지며 결합",
    "one_side_press": "한쪽은 슬라이딩, 다른 쪽은 손으로 눌러 압입 · 유리 고정",
    "two_side_press": "양쪽 모두 손으로 눌러 압입",
    "hinge": "슬롯에 경첩 삽입부가 결합",
}


class SelectorError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


class JointTypeSelector:
    def __init__(self, templates: dict, standards: StandardsLibrary):
        self.templates = self._validate(templates)
        self.standards = standards

    @classmethod
    def load(cls, standards: StandardsLibrary, path: Optional[Union[str, Path]] = None) -> "JointTypeSelector":
        p = Path(path) if path is not None else DEFAULT_TEMPLATES_PATH
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise SelectorError("templates_not_found", f"입력 항목 템플릿 파일이 없습니다: {p}") from None
        except json.JSONDecodeError as e:
            raise SelectorError("bad_templates", f"템플릿 JSON 오류 ({e.msg}, {e.lineno}행)") from None
        return cls(data, standards)

    @staticmethod
    def _validate(data: dict) -> dict:
        if not isinstance(data, dict) or not isinstance(data.get("sections"), dict) or not isinstance(data.get("methods"), dict):
            raise SelectorError("bad_templates", "템플릿에 sections와 methods가 있어야 합니다")
        for name, sec in data["sections"].items():
            keys = set()
            for f in sec.get("fields", []):
                if not f.get("key") or not f.get("label") or f.get("type") not in FIELD_TYPES:
                    raise SelectorError("bad_templates", f"{name}: 항목에 key·label·type({'/'.join(FIELD_TYPES)})이 있어야 합니다")
                if f.get("dim_kind") is not None and f["dim_kind"] not in DIM_KINDS:
                    raise SelectorError("bad_templates", f"{name}.{f['key']}: 치수 종류 기본값이 맞지 않습니다")
                if f["key"] in keys:
                    raise SelectorError("bad_templates", f"{name}: 항목 key가 중복됩니다 ({f['key']})")
                keys.add(f["key"])
            for c in sec.get("checks", []):
                if c.get("left") not in keys or c.get("right") not in keys or c.get("op") not in (">", ">=", "<", "<="):
                    raise SelectorError("bad_templates", f"{name}: 형상 확인 규칙이 맞지 않습니다 ({c})")
        for key, m in data["methods"].items():
            for s in m.get("sections", []):
                if s not in data["sections"]:
                    raise SelectorError("bad_templates", f"{key}: 없는 입력 묶음입니다 ({s})")
        return data

    # ------------------------------------------------------------ 선택
    def targets(self) -> list:
        return [{"code": k, "label": v} for k, v in JOINT_TARGETS.items()]

    def methods(self, target: str) -> list:
        if target not in ALLOWED_METHODS:
            raise SelectorError("INVALID_TARGET", f"알 수 없는 결합 대상입니다: {target}")
        return [{"code": m, "label": JOINT_METHODS[m], "hint": METHOD_HINTS.get(m, ""),
                 "has_template": f"{target}/{m}" in self.templates["methods"]} for m in ALLOWED_METHODS[target]]

    def rule_key(self, target: str, method: str) -> str:
        if method not in [m["code"] for m in self.methods(target)]:
            raise SelectorError("INVALID_METHOD_FOR_TARGET",
                                f"{JOINT_TARGETS.get(target, target)}에는 {JOINT_METHODS.get(method, method)}을(를) 쓸 수 없습니다")
        return f"{target}/{method}"

    def template(self, target: str, method: str) -> dict:
        """그 결합 방식에 필요한 입력 묶음과 항목. 기본값·선택지는 기준 데이터에서 채운다."""
        key = self.rule_key(target, method)
        m = self.templates["methods"].get(key)
        if m is None:
            raise SelectorError("no_template", f"입력 항목 템플릿이 없는 결합 방식입니다: {key}")
        sections = []
        for name in m["sections"]:
            sec = copy.deepcopy(self.templates["sections"][name])
            fields = []
            for f in sec["fields"]:
                if f.get("only_for_target") and f["only_for_target"] != target:
                    continue
                f.setdefault("unit", {"length": "mm", "angle": "°"}.get(f["type"], ""))
                if "default_from" in f:
                    value_id, sub = f["default_from"].split(":")
                    sv = self.standards.get(value_id)
                    f["default"] = sv.get(sub)
                    f["default_source"] = f"{sv.id}: {sv.source}"
                    f["default_provisional"] = sv.provisional
                if f.get("choices_from") == "glass":
                    f["choices"] = []
                    for i in self.standards.ids("glass."):
                        g = self.standards.get(i)
                        f["choices"].append({"value": g.get("thickness_mm"), "label": f"{g.get('thickness_mm')} mm",
                                             "provisional": g.provisional})
                if f.get("dim_kind"):
                    f["dim_kind_label"] = DIM_KIND_LABELS[f["dim_kind"]]
                fields.append(f)
            sec["fields"] = fields
            sec["name"] = name
            sections.append(sec)
        return {"rule": key, "target": target, "method": method,
                "label": f"{JOINT_TARGETS[target]} · {JOINT_METHODS[method]}", "note": m.get("note", ""),
                "sections": sections}

    def dim_kinds(self) -> list:
        return [{"code": k, "label": DIM_KIND_LABELS[k]} for k in DIM_KINDS]
