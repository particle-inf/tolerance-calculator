"""StandardsLibrary — 기준 데이터 공급 (단위 기능, ④ 기준 데이터·관리 계층).

하는 일
- 기준 데이터 파일(기본: data/provisional_values.json)을 읽고 형식을 검사한다.
- id로 기준값을 돌려준다. 값마다 출처(확정값의 근거 또는 "임시값")를 함께 돌려준다.
- 재질 물성 조회: 합금·질별과 두께로 두께 구간을 고르고, 단면에 두께 구간이
  섞이면 가장 낮은 값을 단면 전체에 적용한다.
- 압출 공차 조회: 공차 등급(보통 / 정밀), 치수, 치수 종류(벽두께 / 그 밖의 치수)로 공차 구간을 고른다.
- 하드웨어 일반공차(KS B ISO 2768-1) 조회: 등급(f·m·c·v)과 치수로 ± 공차.
- 진직도·비틀림 조회: 결합 길이 구간으로 최소 틈새 감소량(δ_straight, δ_twist).
- 유리 두께 공차, 검산용 기대값(expected_results) 조회.

설계 원칙
- 기준값·물성·공차표는 이 모듈을 통해서만 읽는다. 값은 코드에 두지 않는다.
- 계산 엔진은 이 모듈이 돌려준 값과 출처를 CalcTraceRecorder에 넘긴다.
- 표준 라이브러리만 쓴다. 승인·버전 관리는 P2 범위다.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional, Union

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "provisional_values.json"

REQUIRED_FIELDS = ("id", "category", "item", "value", "display", "basis", "confirm_by", "provisional")

# 재질 물성 중 "가장 낮은 값"을 고를 항목
MATERIAL_KEYS = ("E_MPa", "sigma_y_MPa", "sigma_u_MPa", "elongation_pct")

# 치수 종류 (벽두께 / 개방 치수 / 폐쇄 치수). 벽두께만 벽두께 공차 구간을 쓴다.
DIMENSION_KINDS = ("wall", "open", "closed")

# 압출 공차 등급. 기준 데이터의 압출 공차 구간마다 value.grade로 어느 등급인지 적는다.
EXTRUSION_GRADES = {"standard": "보통 공차", "precision": "정밀 공차"}

# 하드웨어 일반공차 등급 (KS B ISO 2768-1). 기준 데이터의 일반공차 값마다 value.class로 적는다.
GENERAL_CLASSES = {"f": "f (정밀)", "m": "m (중간)", "c": "c (거침)", "v": "v (매우 거침)"}

# 구간 경계 비교 허용 오차 (mm). 표시 정밀도 0.001 mm보다 작게 둔다.
EPS = 1e-9


class StandardsError(Exception):
    """기준 데이터 오류. code는 테스트와 화면에서 쓰는 고정 식별자다."""

    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class StandardValue:
    """기준값 하나와 그 출처."""

    id: str
    category: str
    item: str
    value: dict
    display: str
    basis: str
    confirm_by: str
    provisional: bool

    @property
    def source(self) -> str:
        """화면·보고서·계산 기록에 붙일 출처 문구. 모든 기준값에는 출처를 붙인다."""
        if self.provisional:
            return f"임시값 ({self.basis}; 확정 예정: {self.confirm_by})"
        return self.basis

    def get(self, key: str) -> float:
        """value 안의 항목 하나. 없으면 StandardsError."""
        if key not in self.value:
            raise StandardsError("no_key", f"{self.id}에 '{key}' 항목이 없습니다")
        return self.value[key]


@dataclass(frozen=True)
class Lookup:
    """조회 결과: 계산에 쓸 값 + 그 값을 낸 기준값들(출처 추적용)."""

    value: dict
    used: tuple  # tuple[StandardValue, ...]

    @property
    def provisional(self) -> bool:
        return any(v.provisional for v in self.used)

    @property
    def sources(self) -> list:
        return [f"{v.id}: {v.source}" for v in self.used]


class StandardsLibrary:
    """기준 데이터 저장소. 읽기 전용이다."""

    def __init__(self, data: dict, origin: str = "<dict>"):
        self.origin = origin
        self._data = copy.deepcopy(data)
        self._values = self._validate(self._data)

    # ---------------------------------------------------------------- 불러오기
    @classmethod
    def load(cls, path: Optional[Union[str, Path]] = None) -> "StandardsLibrary":
        p = Path(path) if path is not None else DEFAULT_PATH
        try:
            text = p.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise StandardsError("file_not_found", f"기준 데이터 파일이 없습니다: {p}") from None
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise StandardsError("bad_json", f"{p}: JSON 형식 오류 ({e.msg}, {e.lineno}행)") from None
        return cls(data, origin=str(p))

    @staticmethod
    def _validate(data: dict) -> dict:
        if not isinstance(data, dict) or not isinstance(data.get("values"), list):
            raise StandardsError("bad_schema", "최상위에 'values' 목록이 있어야 합니다")
        values = {}
        for i, raw in enumerate(data["values"]):
            missing = [f for f in REQUIRED_FIELDS if f not in raw]
            if missing:
                raise StandardsError("missing_field", f"values[{i}]에 {', '.join(missing)} 항목이 없습니다")
            if not isinstance(raw["value"], dict):
                raise StandardsError("bad_value", f"{raw['id']}: value는 객체여야 합니다")
            if not isinstance(raw["provisional"], bool):
                raise StandardsError("bad_value", f"{raw['id']}: provisional은 true/false여야 합니다")
            if raw["id"] in values:
                raise StandardsError("duplicate_id", f"id가 중복됩니다: {raw['id']}")
            if raw["category"] == "압출 공차" and raw["value"].get("grade") not in EXTRUSION_GRADES:
                raise StandardsError("bad_value", f"{raw['id']}: 압출 공차의 grade는 "
                                                  f"{', '.join(EXTRUSION_GRADES)} 중 하나여야 합니다")
            if raw["category"] == "일반공차" and (raw["value"].get("class") not in GENERAL_CLASSES
                                                 or not isinstance(raw["value"].get("bands"), list)):
                raise StandardsError("bad_value", f"{raw['id']}: 일반공차는 class({', '.join(GENERAL_CLASSES)})와 "
                                                  "bands 목록이 있어야 합니다")
            values[raw["id"]] = StandardValue(
                id=raw["id"], category=raw["category"], item=raw["item"], value=dict(raw["value"]),
                display=raw["display"], basis=raw["basis"], confirm_by=raw["confirm_by"],
                provisional=raw["provisional"],
            )
        return values

    # ---------------------------------------------------------------- 기본 조회
    def get(self, value_id: str) -> StandardValue:
        try:
            return self._values[value_id]
        except KeyError:
            raise StandardsError("unknown_id", f"기준값 id가 없습니다: {value_id}") from None

    def meta(self) -> dict:
        """파일 머리 정보 (제목·갱신일). 보고서에 적용 기준의 판으로 남긴다."""
        return {"title": self._data.get("title", ""), "updated": self._data.get("updated", ""),
                "origin": self.origin}

    def ids(self, prefix: str = "") -> list:
        return [k for k in self._values if k.startswith(prefix)]

    def provisional_ids(self) -> list:
        """아직 확정되지 않은 값의 id 목록 (16.7 남은 결정 사항 추적용)."""
        return [k for k, v in self._values.items() if v.provisional]

    def expected_results(self) -> dict:
        """검산용 기대값 (임시값으로 계산한 예상 테스트 결과). 없으면 StandardsError."""
        if "expected_results" not in self._data:
            raise StandardsError("no_expected_results", "expected_results가 없습니다")
        return copy.deepcopy(self._data["expected_results"])

    # ---------------------------------------------------------------- 재질
    def material(self, alloy_temper: str, thickness_mm: float) -> Lookup:
        """두께 하나에 맞는 재질 물성."""
        band = self._material_band(alloy_temper, thickness_mm)
        return Lookup(value={k: band.get(k) for k in MATERIAL_KEYS}, used=(band,))

    def material_for_section(self, alloy_temper: str, thicknesses_mm: Iterable[float]) -> Lookup:
        """단면의 여러 두께에 걸친 재질 물성: 항목마다 가장 낮은 값을 쓴다 (16.3 혼재 규칙)."""
        ts = list(thicknesses_mm)
        if not ts:
            raise StandardsError("no_thickness", "두께를 하나 이상 넣어야 합니다")
        bands = []
        for t in ts:
            b = self._material_band(alloy_temper, t)
            if b not in bands:
                bands.append(b)
        value = {k: min(b.get(k) for b in bands) for k in MATERIAL_KEYS}
        return Lookup(value=value, used=tuple(bands))

    def _material_band(self, alloy_temper: str, thickness_mm: float) -> StandardValue:
        if thickness_mm <= 0:
            raise StandardsError("bad_thickness", f"두께는 0보다 커야 합니다: {thickness_mm}")
        candidates = [v for v in self._values.values()
                      if v.category == "재질" and v.value.get("alloy_temper") == alloy_temper]
        if not candidates:
            raise StandardsError("unknown_material", f"재질표에 없는 합금·질별입니다: {alloy_temper}")
        for v in candidates:
            if v.get("thickness_over_mm") + EPS < thickness_mm <= v.get("thickness_upto_mm") + EPS:
                return v
        raise StandardsError("out_of_range",
                             f"{alloy_temper} 두께 {thickness_mm} mm에 맞는 재질 구간이 없습니다")

    # ---------------------------------------------------------------- 압출 공차
    def extrusion_grades(self) -> list:
        """기준 데이터에 구간이 있는 압출 공차 등급 [{code, label}] (EXTRUSION_GRADES 순서)."""
        present = {v.value.get("grade") for v in self._values.values() if v.category == "압출 공차"}
        return [{"code": c, "label": lbl} for c, lbl in EXTRUSION_GRADES.items() if c in present]

    def extrusion_tolerance(self, dimension_mm: float, kind: str, grade: str = "standard") -> Lookup:
        """압출 치수 하나의 ± 공차 (mm). kind: 'wall' | 'open' | 'closed', grade: 'standard' | 'precision'.

        고른 등급의 구간에서만 찾는다. 벽두께는 벽두께 구간에 들면 그 값을, 넘으면 일반 치수 구간을 쓴다.
        구간은 (lower, upper]이며 upper를 포함한다.
        """
        if grade not in EXTRUSION_GRADES:
            raise StandardsError("bad_grade", f"공차 등급은 {', '.join(EXTRUSION_GRADES)} 중 하나입니다: {grade}")
        if kind not in DIMENSION_KINDS:
            raise StandardsError("bad_kind", f"치수 종류는 {', '.join(DIMENSION_KINDS)} 중 하나입니다: {kind}")
        if dimension_mm <= 0:
            raise StandardsError("bad_dimension", f"치수는 0보다 커야 합니다: {dimension_mm}")
        bands = [v for v in self._values.values() if v.category == "압출 공차" and v.value.get("grade") == grade]
        if not bands:
            raise StandardsError("no_grade", f"기준 데이터에 {EXTRUSION_GRADES[grade]} 구간이 없습니다")
        order = (["wall"] if kind == "wall" else []) + ["any"]
        for applies in order:
            for v in sorted((b for b in bands if b.value.get("applies_to") == applies),
                            key=lambda b: b.get("upper_mm")):
                if v.get("lower_mm") + EPS < dimension_mm <= v.get("upper_mm") + EPS:
                    return Lookup(value={"tol_mm": v.get("tol_mm"), "grade": grade}, used=(v,))
        raise StandardsError("out_of_range",
                             f"치수 {dimension_mm} mm에 맞는 압출 공차 구간이 없습니다 ({EXTRUSION_GRADES[grade]})")

    # ---------------------------------------------------------------- 하드웨어 일반공차
    def general_tolerance(self, dimension_mm: float, cls: str) -> Lookup:
        """도면 공차가 없는 하드웨어 치수의 ± 공차 (KS B ISO 2768-1 선 치수). 구간은 (lower, upper]."""
        if cls not in GENERAL_CLASSES:
            raise StandardsError("bad_class", f"일반공차 등급은 {', '.join(GENERAL_CLASSES)} 중 하나입니다: {cls}")
        if dimension_mm <= 0:
            raise StandardsError("bad_dimension", f"치수는 0보다 커야 합니다: {dimension_mm}")
        sv = next((v for v in self._values.values() if v.category == "일반공차" and v.value["class"] == cls), None)
        if sv is None:
            raise StandardsError("no_class", f"기준 데이터에 일반공차 {GENERAL_CLASSES[cls]} 값이 없습니다")
        for b in sorted(sv.value["bands"], key=lambda b: b["upper_mm"]):
            if b["lower_mm"] + EPS < dimension_mm <= b["upper_mm"] + EPS:
                return Lookup(value={"tol_mm": b["tol_mm"], "class": cls,
                                     "band": f"{b['lower_mm']:g} 초과 {b['upper_mm']:g} 이하"}, used=(sv,))
        raise StandardsError("out_of_range",
                             f"치수 {dimension_mm} mm에 맞는 일반공차 {GENERAL_CLASSES[cls]} 구간이 없습니다")

    # ---------------------------------------------------------------- 진직도·비틀림
    def form_error(self, length_mm: float) -> Lookup:
        """결합 길이에 따른 최소 틈새 감소량 (진직도 δ_straight, 비틀림 δ_twist, mm). 구간은 (lower, upper]."""
        if length_mm <= 0:
            raise StandardsError("bad_length", f"결합 길이는 0보다 커야 합니다: {length_mm}")
        bands = sorted((v for v in self._values.values() if v.category == "형상 오차"), key=lambda v: v.get("upper_mm"))
        for v in bands:
            if v.get("lower_mm") + EPS < length_mm <= v.get("upper_mm") + EPS:
                return Lookup(value={"straight_mm": v.get("straight_mm"), "twist_mm": v.get("twist_mm")}, used=(v,))
        raise StandardsError("out_of_range", f"결합 길이 {length_mm} mm에 맞는 진직도·비틀림 구간이 없습니다")

    # ---------------------------------------------------------------- 유리
    def glass_tolerance(self, thickness_mm: float) -> Lookup:
        for v in self._values.values():
            if v.id.startswith("glass.") and abs(v.value.get("thickness_mm", -1) - thickness_mm) < EPS:
                return Lookup(value={"tol_mm": v.get("tol_mm")}, used=(v,))
        raise StandardsError("unknown_glass", f"등록되지 않은 유리 두께입니다: {thickness_mm} mm")
