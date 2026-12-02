"""FormErrorCorrector — 진직도·비틀림 보정 (단위 기능, ② 계산 엔진 · 공차·보정).

하는 일
- 결합 길이 ℓ(압출 방향)에 따른 진직도 δ_straight(ℓ)와 비틀림 δ_twist(ℓ)를 기준 데이터의 구간 표에서 읽는다.
- 슬라이딩 결합에만 적용한다 (슬라이딩 바·하드웨어의 슬라이딩 결합). 경첩·압입형에는 적용하지 않는다.
- 최소 틈새를 줄이는 쪽으로만 쓴다 (보수적 가정):
      C_min,eff = C_min − 2·(k_A·t_A,max + k_B·t_B,max) − δ_straight(ℓ) − δ_twist(ℓ)
  최대 틈새는 줄이지 않는다 (휘어 있어도 덜컹거림이 줄어든다고 기대하지 않는다).
- 값과 출처를 CalcTraceRecorder에 기록한다. 값은 코드에 두지 않고 StandardsLibrary에서 읽는다.
- 결합 길이는 선택 입력이다. 슬라이딩 결합인데 비어 있으면 보정하지 않고 missing_length로 알린다 (결과 화면에 경고).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from calc_trace_recorder import CalcTraceRecorder, num
from standards_library import StandardsError, StandardsLibrary

UNIT = "FormErrorCorrector"
SLIDING_METHODS = ("sliding",)


class FormErrorError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class FormError:
    applied: bool
    length_mm: float
    straight: float
    twist: float
    sources: list = field(default_factory=list)
    provisional: bool = False
    reason: str = ""
    missing_length: bool = False   # 슬라이딩 결합인데 결합 길이가 없어 보정하지 못함

    @property
    def total(self) -> float:
        return self.straight + self.twist if self.applied else 0.0

    def to_dict(self) -> dict:
        return {"applied": self.applied, "length_mm": self.length_mm, "straight": self.straight,
                "twist": self.twist, "total": self.total, "sources": self.sources,
                "provisional": self.provisional, "reason": self.reason, "missing_length": self.missing_length}


NONE = FormError(False, 0.0, 0.0, 0.0, reason="적용하지 않음")


class FormErrorCorrector:
    def __init__(self, standards: StandardsLibrary):
        self.standards = standards

    def correct(self, method: str, length_mm, trace: CalcTraceRecorder) -> FormError:
        """결합 방식과 결합 길이(mm)로 최소 틈새 감소량을 구한다. 슬라이딩 결합이 아니면 적용하지 않는다."""
        if method not in SLIDING_METHODS:
            reason = "슬라이딩 결합이 아니므로 진직도·비틀림 보정을 적용하지 않습니다"
            trace.record(UNIT, "form_error", "진직도·비틀림 보정", "슬라이딩 결합에만 적용", method, 0.0, "mm",
                         note=reason)
            return FormError(False, float(length_mm or 0), 0.0, 0.0, reason=reason)
        if length_mm is None:
            reason = ("결합 길이 ℓ를 넣지 않아 진직도·비틀림 보정을 하지 않았습니다. "
                      "최소 틈새가 실제보다 크게(덜 보수적으로) 나올 수 있습니다")
            trace.record(UNIT, "form_error", "진직도·비틀림 보정", "결합 길이 ℓ 구간 조회", "ℓ 미입력", 0.0, "mm",
                         note=reason)
            return FormError(False, 0.0, 0.0, 0.0, reason=reason, missing_length=True)
        try:
            lk = self.standards.form_error(float(length_mm))
        except StandardsError as e:
            raise FormErrorError(e.code, e.message) from None
        s, t = float(lk.value["straight_mm"]), float(lk.value["twist_mm"])
        srcs, prov = lk.sources, lk.provisional
        trace.record(UNIT, "delta_straight", "진직도 δ_straight(ℓ)", "결합 길이 구간 조회", f"ℓ = {num(length_mm)} mm",
                     s, "mm", srcs, prov)
        trace.record(UNIT, "delta_twist", "비틀림 δ_twist(ℓ)", "결합 길이 구간 조회", f"ℓ = {num(length_mm)} mm",
                     t, "mm", srcs, prov)
        trace.record(UNIT, "form_error", "진직도·비틀림 보정 합계", "δ_straight(ℓ) + δ_twist(ℓ)",
                     f"{num(s)} + {num(t)}", s + t, "mm", srcs, prov,
                     note="최소 틈새에서만 뺀다 (보수적 가정)")
        return FormError(True, float(length_mm), s, t, srcs, prov)
