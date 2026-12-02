"""ToleranceAssigner — 치수마다 공차 부여 (단위 기능, ② 계산 엔진 · 공차·보정).

하는 일
- 결합부 치수(DimensionInput이 정리한 값)의 각 길이 치수에 공차를 붙인다.
  · 압출 치수: 압출 공차표(StandardsLibrary.extrusion_tolerance, 공차 등급·치수 크기·치수 종류로 조회)의 ± 공차
    공차 등급(보통 / 정밀)은 치수에 지정한 등급, 없으면 설정의 기본 압출 공차 등급을 쓴다
  · 사용자가 덮어쓴 공차(tol_plus / tol_minus)가 있으면 그 값을 쓰고 '덮어씀'으로 표시한다
  · 하드웨어 치수: 도면 공차. 하드웨어에는 압출 공차를 쓰지 않는다. 도면 공차가 없어 일반공차를 고른 치수는
    KS B ISO 2768-1 일반공차(설정의 기본 등급 f·m·c·v)를 쓴다
- 계산할 때만 쓰는 덮어쓰기(overrides, 저장 전 시험값)도 받을 수 있다. 저장된 값보다 우선한다.
- 모든 공차에 출처를 붙이고 CalcTraceRecorder에 기록한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from calc_trace_recorder import CalcTraceRecorder, num
from joint_type_selector import DIM_KIND_LABELS, JointTypeSelector
from standards_library import EXTRUSION_GRADES, GENERAL_CLASSES, StandardsLibrary, StandardsError

UNIT = "ToleranceAssigner"
PART_ROLES = ("slot", "mate")   # 공차를 붙이는 입력 묶음의 부품 역할 (slot: 슬롯 압출물 A, mate: 결합 상대 B)


class ToleranceError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class AssignedTolerance:
    fid: str               # 항목 id (묶음.key, 예: slot.H1)
    symbol: str
    label: str
    part: str              # slot | mate
    nominal: float
    plus: float            # 위 편차 크기 (mm)
    minus: float           # 아래 편차 크기 (mm)
    origin: str            # extrusion (압출 공차표) | override (사용자 덮어씀) | drawing (하드웨어 도면 공차)
                           # | general (하드웨어 일반공차)
    kind: Optional[str]    # 압출 치수 종류 (wall | open | closed)
    source: str
    provisional: bool
    grade: Optional[str] = None         # 압출 공차표에서 부여했을 때 쓴 공차 등급 (standard | precision)
    grade_origin: Optional[str] = None  # dimension (치수에 지정) | trial (이번 계산에서 고름) | default (기본 등급)

    @property
    def max(self) -> float:
        return self.nominal + self.plus

    @property
    def min(self) -> float:
        return self.nominal - self.minus

    @property
    def center(self) -> float:
        """공차 범위의 가운데 (비대칭 공차면 공칭과 다르다). RSS 계산의 중심값."""
        return (self.max + self.min) / 2

    @property
    def half(self) -> float:
        """공차 범위의 절반폭 (RSS의 t_i)."""
        return (self.plus + self.minus) / 2

    @property
    def overridden(self) -> bool:
        return self.origin == "override"

    def to_dict(self) -> dict:
        return {"fid": self.fid, "symbol": self.symbol, "label": self.label, "part": self.part,
                "nominal": self.nominal, "plus": self.plus, "minus": self.minus, "max": self.max, "min": self.min,
                "origin": self.origin, "overridden": self.overridden, "kind": self.kind,
                "kind_label": DIM_KIND_LABELS.get(self.kind, "") if self.kind else "",
                "source": self.source, "provisional": self.provisional,
                "grade": self.grade, "grade_label": EXTRUSION_GRADES.get(self.grade, "") if self.grade else "",
                "grade_origin": self.grade_origin}


ORIGIN_LABELS = {"extrusion": "압출 공차표", "override": "사용자 덮어씀", "drawing": "하드웨어 도면 공차",
                 "general": "하드웨어 일반공차 (KS B ISO 2768-1)"}
GRADE_ORIGIN_LABELS = {"dimension": "치수에 지정", "trial": "이번 계산에서 고름", "default": "기본 등급"}


class ToleranceAssigner:
    def __init__(self, standards: StandardsLibrary, selector: JointTypeSelector):
        self.standards = standards
        self.selector = selector

    def assign(self, target: str, method: str, values: dict, trace: CalcTraceRecorder,
               overrides: Optional[dict] = None, default_grade: str = "standard",
               default_grade_source: str = "", general_class: str = "m", general_class_source: str = "") -> dict:
        """{항목 id: AssignedTolerance}. values는 DimensionInput이 정리한 치수 값이다.

        overrides: 저장하지 않고 이번 계산에만 쓰는 시험값 {항목 id: 아래 중 하나}
                   {"tol_plus": 숫자, "tol_minus": 숫자} — 공차를 직접 덮어씀
                   {"grade": "standard" | "precision" | ""} — 압출 공차표를 그 등급으로 조회 ("": 기본 등급).
                                                              저장된 공차 덮어쓰기는 무시한다
                   None — 저장된 덮어쓰기를 무시하고 압출 공차표 값을 쓴다 (되돌리기 시험)
        default_grade: 치수에 등급이 없을 때 쓸 압출 공차 등급 (SettingsManager의 기본 압출 공차 등급)
        general_class: 일반공차를 고른 하드웨어 치수에 쓸 KS B ISO 2768-1 등급 (SettingsManager의 기본 일반공차 등급)
        """
        if general_class not in GENERAL_CLASSES:
            raise ToleranceError("bad_class", f"일반공차 등급이 올바르지 않습니다: {general_class}")
        if default_grade not in EXTRUSION_GRADES:
            raise ToleranceError("bad_grade", f"기본 압출 공차 등급이 올바르지 않습니다: {default_grade}")
        default = (default_grade, default_grade_source or "기본 압출 공차 등급",
                   general_class, general_class_source or "기본 일반공차 등급")
        overrides = overrides or {}
        tpl = self.selector.template(target, method)
        known = set()
        out = {}
        for sec in tpl["sections"]:
            if sec.get("part") not in PART_ROLES:
                continue
            for f in sec["fields"]:
                if f["type"] != "length" or not (f.get("dim_kind") or f.get("tolerance") == "drawing"):
                    continue
                fid = f"{sec['name']}.{f['key']}"
                known.add(fid)
                v = values.get(fid)
                if v is None:
                    raise ToleranceError("missing_dimension", f"{f['label']}({f['symbol']}) 치수가 없습니다")
                out[fid] = self._one(fid, f, sec["part"], v, overrides.get(fid), fid in overrides, default, trace)
        unknown = sorted(set(overrides) - known)
        if unknown:
            raise ToleranceError("unknown_override", f"공차를 덮어쓸 수 없는 항목입니다: {', '.join(unknown)}")
        return out

    def _one(self, fid: str, f: dict, part: str, v: dict, override: Optional[dict], use_table: bool,
             default: tuple, trace: CalcTraceRecorder) -> AssignedTolerance:
        nominal = float(v["nominal"])
        name = f"{f['label']} {f['symbol']}"
        kind = v.get("kind")
        grade = grade_origin = None
        trial_grade = None
        if isinstance(override, dict) and "grade" in override and "tol_plus" not in override and "tol_minus" not in override:
            trial_grade = override["grade"] or ""
            if trial_grade and trial_grade not in EXTRUSION_GRADES:
                raise ToleranceError("bad_override", f"{name}: 공차 등급은 보통 공차·정밀 공차 중 하나입니다")
            if f.get("tolerance") == "drawing":
                raise ToleranceError("bad_override", f"{name}: 하드웨어 치수에는 압출 공차 등급을 쓰지 않습니다")
            override, use_table = None, True
        if override is not None:
            plus, minus = self._check_override(fid, name, nominal, override)
            origin, source, prov = "override", "사용자 덮어씀 (이번 계산에만 적용, 저장 전)", False
        elif f.get("tolerance") == "drawing":
            if use_table:
                raise ToleranceError("bad_override", f"{name}: 하드웨어 치수에는 압출 공차표를 쓰지 않습니다")
            if v.get("general_tolerance"):
                try:
                    lk = self.standards.general_tolerance(nominal, default[2])
                except StandardsError as e:
                    raise ToleranceError("general_tolerance_out_of_range", f"{name}: {e.message}") from None
                plus = minus = float(lk.value["tol_mm"])
                origin, prov = "general", lk.provisional
                source = (f"{'; '.join(lk.sources)} · 등급 {GENERAL_CLASSES[default[2]]} ({lk.value['band']} mm)"
                          f" · {default[3]}")
            else:
                plus, minus = float(v["tol_plus"]), float(v["tol_minus"])
                origin, source, prov = "drawing", "하드웨어 도면 공차 (사용자 입력)", False
        elif "tol_plus" in v and not use_table:
            plus, minus = float(v["tol_plus"]), float(v["tol_minus"])
            origin, source, prov = "override", "사용자 덮어씀 (결합부에 저장된 값)", False
        else:
            if trial_grade:
                grade, grade_origin = trial_grade, "trial"
            elif trial_grade is None and v.get("grade"):
                grade, grade_origin = v["grade"], "dimension"
            else:
                grade, grade_origin = default[0], "default"
            lk = self.standards.extrusion_tolerance(nominal, kind, grade)
            plus = minus = float(lk.value["tol_mm"])
            origin, source, prov = "extrusion", "; ".join(lk.sources), lk.provisional
            if grade_origin == "default":
                source = f"{source} · 등급: {default[1]}"

        kind_text = f", {DIM_KIND_LABELS[kind]}" if kind else ""
        grade_text = f" ({EXTRUSION_GRADES[grade]}, {GRADE_ORIGIN_LABELS[grade_origin]})" if grade else ""
        trace.record(UNIT, f"tol.{fid}", f"{name} 공차", f"{ORIGIN_LABELS[origin]} 조회{grade_text}",
                     f"공칭 {num(nominal)} mm{kind_text}",
                     f"{num(nominal)} +{num(plus)} / −{num(minus)} (최대 {num(nominal + plus)}, 최소 {num(nominal - minus)})",
                     "mm", [source], prov)
        return AssignedTolerance(fid, f["symbol"], f["label"], part, nominal, plus, minus, origin, kind, source, prov,
                                 grade, grade_origin)

    @staticmethod
    def _check_override(fid: str, name: str, nominal: float, o: dict) -> tuple:
        if not isinstance(o, dict):
            raise ToleranceError("bad_override", f"{name}: 덮어쓸 공차는 {{tol_plus, tol_minus}} 형식입니다")
        try:
            plus, minus = float(o.get("tol_plus")), float(o.get("tol_minus"))
        except (TypeError, ValueError):
            raise ToleranceError("bad_override", f"{name}: 덮어쓸 공차는 + 편차와 − 편차를 모두 숫자로 넣습니다") from None
        if not (plus >= 0 and minus >= 0) or plus != plus or minus != minus:
            raise ToleranceError("bad_override", f"{name}: 공차는 0 이상인 편차 크기로 넣습니다")
        if minus >= nominal:
            raise ToleranceError("bad_override", f"{name}: 아래 편차가 공칭 치수보다 큽니다")
        return plus, minus
