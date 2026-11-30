"""CoatingCorrector — 표면처리 두께로 틈새·겹침량 보정 (단위 기능, ② 계산 엔진 · 공차·보정).

하는 일
- 맞물리는 H·R 쌍 하나에서 피막·도막이 틈새를 얼마나 줄이는지 구한다. 슬롯은 A, 결합 상대는 B.
      C_min,eff = C_min − 2·(k_A·t_A,max + k_B·t_B,max)
      C_max,eff = C_max − 2·(k_A·t_A,min + k_B·t_B,min)
  양쪽 면에 쌓이므로 2배다. 두께는 µm, 결과는 mm.
- 겹침량 (R₁ − H₂)/2 는 같은 피막만큼 늘어난다 (한쪽이므로 2배가 아님):
      겹침 증가 = k_A·t_A + k_B·t_B
  최소 겹침량에는 가장 얇은 두께(최소)를 쓴다 (보수적).
- RSS 계산용으로 두께 범위의 가운데 값과 절반폭(부품별 항)을 함께 돌려준다.

슬롯 쪽 면: 채널 안쪽(inner)과 바깥면(outer, 개구부 턱 끝) 중 쌍마다 지정한다.
"""

from __future__ import annotations

from dataclasses import dataclass

from calc_trace_recorder import CalcTraceRecorder, num
from surface_finish_setter import FinishRange

UNIT = "CoatingCorrector"
SURFACE_LABELS = {"inner": "채널 안쪽", "outer": "바깥면"}


@dataclass(frozen=True)
class CoatingEffect:
    key: str
    faces: int          # 2: 틈새(양쪽 면), 1: 겹침량(한쪽)
    reduce_max: float   # 두께 최대일 때 줄어드는 양 (mm) — 최소 틈새에 씀
    reduce_min: float   # 두께 최소일 때 줄어드는 양 (mm) — 최대 틈새에 씀
    terms: tuple        # RSS 항: 부품별 두께 범위 절반폭이 만드는 변동 (mm)

    @property
    def reduce_center(self) -> float:
        return (self.reduce_max + self.reduce_min) / 2

    def to_dict(self) -> dict:
        return {"key": self.key, "faces": self.faces, "reduce_max": self.reduce_max, "reduce_min": self.reduce_min,
                "reduce_center": self.reduce_center}


class CoatingCorrector:
    def effect(self, key: str, label: str, slot: FinishRange, slot_surface: str, mate: FinishRange,
               trace: CalcTraceRecorder, faces: int = 2) -> CoatingEffect:
        """faces=2: 틈새 감소량, faces=1: 겹침량 증가량."""
        a, b = slot.layer(slot_surface), mate.outer
        kA, kB = slot.k, mate.k
        red_max = faces * (kA * a.max_um + kB * b.max_um) / 1000
        red_min = faces * (kA * a.min_um + kB * b.min_um) / 1000
        terms = (faces * kA * (a.max_um - a.min_um) / 2 / 1000, faces * kB * (b.max_um - b.min_um) / 2 / 1000)
        f = f"{faces}·" if faces == 2 else ""
        sources = [*slot.sources, *mate.sources]
        prov = slot.provisional or mate.provisional
        where = f"슬롯 {SURFACE_LABELS[slot_surface]}"
        what = "틈새 감소" if faces == 2 else "겹침량 증가"
        trace.record(UNIT, f"coat.{key}.max", f"{label} {what} (두께 최대, {where})",
                     f"{f}(k_A·t_A,max + k_B·t_B,max) / 1000",
                     f"{f}({num(kA)} × {num(a.max_um)} + {num(kB)} × {num(b.max_um)}) / 1000",
                     red_max, "mm", sources, prov)
        trace.record(UNIT, f"coat.{key}.min", f"{label} {what} (두께 최소, {where})",
                     f"{f}(k_A·t_A,min + k_B·t_B,min) / 1000",
                     f"{f}({num(kA)} × {num(a.min_um)} + {num(kB)} × {num(b.min_um)}) / 1000",
                     red_min, "mm", sources, prov)
        return CoatingEffect(key, faces, red_max, red_min, terms)
