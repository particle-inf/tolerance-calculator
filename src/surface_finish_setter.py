"""SurfaceFinishSetter — 부품별 표면처리 방식과 두께 범위 (단위 기능, ① 입력 화면).

하는 일
- 부품마다 표면처리 방식(없음·아노다이징·불소·분체)과 두께를 정한다.
  · 표준 등급(기준 데이터 coating.grade.*)에서 고르거나, 최소·최대 두께(µm)를 직접 넣는다.
  · 슬롯 압출물은 채널 안쪽 두께를 따로 넣을 수 있다 (안쪽 모서리·채널에서는 두께가 다르게 나오므로).
- 방식별 바깥 성장 비율 k를 기준 데이터에서 읽는다 (아노다이징 coating.anodize_k, 불소·분체 coating.k.*).
- 저장할 설정 값을 검사·정리하고(normalize), 계산에 쓸 두께 범위를 출처와 함께 돌려준다(resolve).

설정 값 형식 (부품에 저장)
    {}                                              표면처리 없음
    {"type": "powder", "grade": "coating.grade.powder.QC12"}   표준 등급
    {"type": "powder", "min_um": 60, "max_um": 120}             직접 입력
    위 둘에 "inner_min_um", "inner_max_um"을 더하면 슬롯 채널 안쪽 두께 (슬롯 압출물만)

하드웨어의 도금·코팅은 보통 도면 치수에 포함되므로 기본값은 표면처리 없음(0)이다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from calc_trace_recorder import CalcTraceRecorder, num
from standards_library import StandardsLibrary

UNIT = "SurfaceFinishSetter"
FINISH_TYPES = {"none": "표면처리 없음", "anodize": "아노다이징", "fluoro": "불소 도장", "powder": "분체 도장"}
K_IDS = {"anodize": "coating.anodize_k", "fluoro": "coating.k.fluoro", "powder": "coating.k.powder"}
GRADE_PREFIX = "coating.grade."


class FinishError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Layer:
    """한 면의 피막·도막 두께 범위 (µm)."""
    min_um: float
    max_um: float

    @property
    def mid_um(self) -> float:
        return (self.min_um + self.max_um) / 2


@dataclass(frozen=True)
class FinishRange:
    part: str                  # slot (A) | mate (B)
    type: str
    type_label: str
    grade: Optional[str]       # 기준값 id 또는 None(직접 입력)
    grade_label: str
    k: float                   # 바깥 성장 비율
    outer: Layer
    inner: Layer               # 슬롯 채널 안쪽 (따로 넣지 않으면 바깥면과 같다)
    inner_separate: bool
    sources: tuple = ()
    provisional: bool = False
    warnings: tuple = ()

    def layer(self, surface: str) -> Layer:
        return self.inner if surface == "inner" else self.outer

    def to_dict(self) -> dict:
        return {"part": self.part, "type": self.type, "type_label": self.type_label, "grade": self.grade,
                "grade_label": self.grade_label, "k": self.k,
                "outer": {"min_um": self.outer.min_um, "max_um": self.outer.max_um},
                "inner": {"min_um": self.inner.min_um, "max_um": self.inner.max_um},
                "inner_separate": self.inner_separate, "sources": list(self.sources),
                "provisional": self.provisional, "warnings": list(self.warnings)}


def _um(v, name: str) -> float:
    if isinstance(v, bool) or v is None or v == "":
        raise FinishError("bad_thickness", f"{name}를 µm 단위 숫자로 넣으세요")
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise FinishError("bad_thickness", f"{name}는 숫자여야 합니다: {v}") from None
    if not math.isfinite(x) or x < 0:
        raise FinishError("bad_thickness", f"{name}는 0 이상이어야 합니다: {v}")
    return x


class SurfaceFinishSetter:
    def __init__(self, standards: StandardsLibrary):
        self.standards = standards

    # ------------------------------------------------------------ 선택지
    def grade_max_um(self, sv) -> float:
        if "max_um" in sv.value:
            return float(sv.get("max_um"))
        return float(self.standards.get(sv.get("max_from")).get("um"))

    def options(self) -> dict:
        """화면 선택지: 방식, 방식별 표준 등급(두께 범위·출처), 방식별 k."""
        grades = []
        for gid in self.standards.ids(GRADE_PREFIX):
            sv = self.standards.get(gid)
            grades.append({"id": gid, "type": sv.get("type"), "grade": sv.get("grade"), "display": sv.display,
                           "min_um": float(sv.get("min_um")), "max_um": self.grade_max_um(sv),
                           "source": sv.source, "provisional": sv.provisional})
        ks = {}
        for t, kid in K_IDS.items():
            sv = self.standards.get(kid)
            ks[t] = {"k": float(sv.get("ratio")), "source": f"{kid}: {sv.source}", "provisional": sv.provisional}
        return {"types": [{"code": c, "label": l} for c, l in FINISH_TYPES.items()], "grades": grades, "k": ks}

    # ------------------------------------------------------------ 검사·정리
    def normalize(self, spec, allow_inner: bool) -> dict:
        """저장할 표면처리 설정을 검사하고 정리한다. 없음은 {}."""
        if spec is None:
            return {}
        if not isinstance(spec, dict):
            raise FinishError("bad_finish", "표면처리는 {type, grade 또는 min_um·max_um} 형식입니다")
        ftype = spec.get("type") or "none"
        if ftype not in FINISH_TYPES:
            raise FinishError("bad_type", f"표면처리 방식은 {', '.join(FINISH_TYPES)} 중 하나입니다: {ftype}")
        if ftype == "none":
            return {}
        out = {"type": ftype}
        grade = spec.get("grade")
        if grade:
            if not isinstance(grade, str) or not grade.startswith(GRADE_PREFIX) or grade not in self.standards.ids(GRADE_PREFIX):
                raise FinishError("unknown_grade", f"등록되지 않은 표면처리 등급입니다: {grade}")
            if self.standards.get(grade).get("type") != ftype:
                raise FinishError("grade_type_mismatch",
                                  f"{self.standards.get(grade).get('grade')}은(는) {FINISH_TYPES[ftype]} 등급이 아닙니다")
            out["grade"] = grade
        else:
            lo, hi = _um(spec.get("min_um"), "최소 두께"), _um(spec.get("max_um"), "최대 두께")
            if lo > hi:
                raise FinishError("bad_range", f"최소 두께({num(lo)} µm)가 최대 두께({num(hi)} µm)보다 큽니다")
            out.update(min_um=lo, max_um=hi)
        has_inner = spec.get("inner_min_um") not in (None, "") or spec.get("inner_max_um") not in (None, "")
        if has_inner:
            if not allow_inner:
                raise FinishError("inner_not_allowed", "채널 안쪽 두께는 슬롯 압출물에만 넣습니다")
            lo, hi = _um(spec.get("inner_min_um"), "안쪽 최소 두께"), _um(spec.get("inner_max_um"), "안쪽 최대 두께")
            if lo > hi:
                raise FinishError("bad_range", f"안쪽 최소 두께({num(lo)} µm)가 안쪽 최대 두께({num(hi)} µm)보다 큽니다")
            out.update(inner_min_um=lo, inner_max_um=hi)
        return out

    # ------------------------------------------------------------ 계산용 범위
    def resolve(self, spec, part: str, part_name: str, trace: CalcTraceRecorder) -> FinishRange:
        """정리된 설정에서 두께 범위와 k를 구하고 기록한다. part: slot(A) | mate(B)."""
        s = self.normalize(spec, allow_inner=(part == "slot"))
        tag = "A" if part == "slot" else "B"
        if not s:
            fr = FinishRange(part, "none", FINISH_TYPES["none"], None, "", 0.0, Layer(0, 0), Layer(0, 0), False)
            trace.record(UNIT, f"finish.{part}", f"표면처리 {tag} ({part_name})", "설정 없음",
                         "표면처리 없음", "t = 0 µm", "µm", ["부품 설정"])
            return fr

        ftype = s["type"]
        sources, prov, warnings = [], False, []
        if "grade" in s:
            sv = self.standards.get(s["grade"])
            outer = Layer(float(sv.get("min_um")), self.grade_max_um(sv))
            grade_label = sv.get("grade")
            sources.append(f"{sv.id}: {sv.source}")
            prov |= sv.provisional
            if "max_from" in sv.value:
                mv = self.standards.get(sv.get("max_from"))
                sources.append(f"{mv.id}: {mv.source}")
                prov |= mv.provisional
        else:
            outer = Layer(s["min_um"], s["max_um"])
            grade_label = "직접 입력"
            sources.append("부품 설정 (직접 입력)")
        inner_sep = "inner_min_um" in s
        inner = Layer(s["inner_min_um"], s["inner_max_um"]) if inner_sep else outer
        ksv = self.standards.get(K_IDS[ftype])
        k = float(ksv.get("ratio"))
        sources.append(f"{ksv.id}: {ksv.source}")
        prov |= ksv.provisional
        if ftype == "anodize" and k == 0:
            warnings.append("아노다이징 바깥 성장 비율 k가 0이라 피막이 틈새를 줄이지 않는 것으로 계산합니다")

        text = f"{grade_label}: 바깥면 {num(outer.min_um)} ~ {num(outer.max_um)} µm"
        if inner_sep:
            text += f", 채널 안쪽 {num(inner.min_um)} ~ {num(inner.max_um)} µm"
        trace.record(UNIT, f"finish.{part}", f"표면처리 {tag} ({part_name})",
                     f"{FINISH_TYPES[ftype]} 두께 범위와 바깥 성장 비율 k_{tag}", text, f"k_{tag} = {num(k)}",
                     "", sources, prov, "; ".join(warnings))
        return FinishRange(part, ftype, FINISH_TYPES[ftype], s.get("grade"), grade_label, k, outer, inner,
                           inner_sep, tuple(sources), prov, tuple(warnings))
