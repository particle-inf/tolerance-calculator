"""SettingsManager — 사용자 설정 (단위 기능, ④ 기준 데이터·관리 계층).

하는 일
- 판정 방식, 공칭 걸림량 결정 방식 같은 사용자 설정을 보관한다.
- 기본값은 기준 데이터(StandardsLibrary)에서 읽고, 사용자가 바꾼 값만 파일에 저장한다.
- 값마다 출처(사용자 설정 / 기본값과 그 근거)를 함께 돌려준다.

설계 원칙
- 계산 모듈은 설정을 이 모듈을 통해서만 읽는다. 표준 라이브러리만 쓴다.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional, Union

from standards_library import EXTRUSION_GRADES, GENERAL_CLASSES, StandardsLibrary

# 설정 정의. 새 설정은 여기에 한 줄 추가한다.
#   default_id/default_key: 기본값을 기준 데이터의 어느 값에서 읽는지 (임시값이면 출처에 그대로 표시)
#   default: 기준 데이터에 없는 설정의 고정 기본값
DEFINITIONS = {
    "nominal_undercut_method": {
        "label": "공칭 걸림량 결정 방식",
        "choices": {"A": "A. 범위 가운데 ((y_min + y_max) / 2)", "B": "B. 최소 확보 (y_min + T_y)"},
        "default_id": "settings.nominal_undercut_method",
        "default_key": "method",
    },
    "extrusion_tolerance_grade": {
        "label": "기본 압출 공차 등급",
        "choices": dict(EXTRUSION_GRADES),
        "default_id": "settings.extrusion_tolerance_grade",
        "default_key": "grade",
    },
    "general_tolerance_class": {
        "label": "하드웨어 기본 일반공차 등급 (KS B ISO 2768-1)",
        "choices": dict(GENERAL_CLASSES),
        "default_id": "settings.general_tolerance_class",
        "default_key": "class",
    },
    "judgment_mode": {
        "label": "판정 방식",
        "choices": {"worst_case_rss": "최악조건 + RSS 3등급 (합격·주의·불합격)",
                    "worst_case_only": "최악조건 단독 (합격·불합격)"},
        "default": "worst_case_rss",
    },
}


class SettingsError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


class SettingsManager:
    def __init__(self, standards: StandardsLibrary, path: Optional[Union[str, Path]] = None):
        self.standards = standards
        self.path = Path(path) if path is not None else None
        self._overrides: dict = {}
        self.load_error: Optional[str] = None
        if self.path is not None and self.path.is_file():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("설정 파일은 JSON 객체여야 합니다")
                for k, v in data.items():
                    if k in DEFINITIONS and v in DEFINITIONS[k]["choices"]:
                        self._overrides[k] = v
            except (ValueError, OSError) as e:
                self.load_error = f"설정 파일을 읽지 못해 기본값을 씁니다: {e}"

    # ------------------------------------------------------------ 조회
    def _definition(self, key: str) -> dict:
        if key not in DEFINITIONS:
            raise SettingsError("unknown_setting", f"없는 설정입니다: {key}")
        return DEFINITIONS[key]

    def default(self, key: str) -> tuple:
        """(기본값, 출처 문구, 임시값 여부)"""
        d = self._definition(key)
        if "default_id" in d:
            sv = self.standards.get(d["default_id"])
            return sv.get(d["default_key"]), f"기본값 · {sv.id}: {sv.source}", sv.provisional
        return d["default"], "기본값 (앱 고정값)", False

    def get(self, key: str):
        if key in self._overrides:
            return self._overrides[key]
        return self.default(key)[0]

    def source(self, key: str) -> str:
        if key in self._overrides:
            return "사용자 설정"
        return self.default(key)[1]

    def describe(self) -> list:
        out = []
        for key, d in DEFINITIONS.items():
            value = self.get(key)
            default_value, default_source, provisional = self.default(key)
            out.append({
                "key": key, "label": d["label"], "value": value, "value_label": d["choices"][value],
                "choices": [{"code": c, "label": lbl} for c, lbl in d["choices"].items()],
                "is_default": key not in self._overrides, "source": self.source(key),
                "default": default_value, "default_provisional": provisional and key not in self._overrides,
            })
        return out

    # ------------------------------------------------------------ 변경
    def set(self, key: str, value) -> None:
        d = self._definition(key)
        if value not in d["choices"]:
            raise SettingsError("bad_setting_value",
                                f"{d['label']}에 쓸 수 없는 값입니다: {value} (가능: {', '.join(d['choices'])})")
        self._overrides[key] = value
        self._save()

    def reset(self, key: str) -> None:
        self._definition(key)
        self._overrides.pop(key, None)
        self._save()

    def _save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._overrides, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
