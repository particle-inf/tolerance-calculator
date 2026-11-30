"""UndercutNominal — 공칭 걸림량 결정 (단위 기능, ② 계산 엔진).

공칭 걸림량을 정하는 두 방식을 모두 계산하고, 사용자가 고른 방식을 적용한다.

    A. 범위 가운데: y_nom = (y_min + y_max) / 2     최소·최대 양쪽에 같은 여유
    B. 최소 확보:   y_nom = y_min + T_y             최악조건에서도 y_min을 지키는 가장 작은 값
    공통 조건:      y_max − y_min ≥ 2 · T_y           (UndercutCalculator가 확인)

잔류 걸림량은 K_sb·y_e에서 더 늘지 않으므로, B를 고르면 이탈 방지 성능은 같고 영구 변형과 균열 위험만 줄어든다.
적용한 공칭값의 최악조건 범위는 y_nom ± T_y 이다.
"""

from __future__ import annotations

from dataclasses import dataclass

from calc_trace_recorder import CalcTraceRecorder, num
from undercut_calculator import UndercutResult

UNIT = "UndercutNominal"
METHODS = {"A": "A. 범위 가운데", "B": "B. 최소 확보 (y_min + T_y)"}
EPS = 1e-12


class NominalError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class NominalResult:
    method: str          # 적용한 방식 A | B
    nominal_A: float
    nominal_B: float
    applied: float       # 적용한 공칭 걸림량
    other: float         # 다른 방식의 공칭 걸림량
    y_low: float         # applied − T_y (최악조건 최소)
    y_high: float        # applied + T_y (최악조건 최대)
    within: bool         # y_min ≤ y_low 이고 y_high ≤ y_max


class UndercutNominal:
    def decide(self, r: UndercutResult, method: str, trace: CalcTraceRecorder, source: str = "") -> NominalResult:
        if method not in METHODS:
            raise NominalError("bad_method", f"공칭 걸림량 방식은 A 또는 B입니다: {method}")
        T_y = r.inp.T_y_mm
        rec = trace.record
        a = rec(UNIT, "y_nom_A", "공칭 걸림량 A (범위 가운데)", "y_nom = (y_min + y_max) / 2",
                f"({num(r.y_min)} + {num(r.y_max)}) / 2", (r.y_min + r.y_max) / 2, "mm")
        b = rec(UNIT, "y_nom_B", "공칭 걸림량 B (최소 확보)", "y_nom = y_min + T_y",
                f"{num(r.y_min)} + {num(T_y)}", r.y_min + T_y, "mm")
        applied, other = (a, b) if method == "A" else (b, a)
        rec(UNIT, "method", "적용한 공칭 걸림량 방식", "설정 nominal_undercut_method", METHODS[method], method,
            sources=(source,) if source else ())
        low = rec(UNIT, "y_low", "최악조건 최소 걸림량", "y_nom − T_y", f"{num(applied)} − {num(T_y)}",
                  applied - T_y, "mm")
        high = rec(UNIT, "y_high", "최악조건 최대 걸림량", "y_nom + T_y", f"{num(applied)} + {num(T_y)}",
                   applied + T_y, "mm")
        within = rec(UNIT, "nominal_within", "공칭 걸림량의 최악조건 범위가 [y_min, y_max] 안",
                     "y_min ≤ y_nom − T_y  그리고  y_nom + T_y ≤ y_max",
                     f"{num(r.y_min)} ≤ {num(low)}  그리고  {num(high)} ≤ {num(r.y_max)}",
                     low + EPS >= r.y_min and high <= r.y_max + EPS)
        return NominalResult(method, a, b, applied, other, low, high, within)
