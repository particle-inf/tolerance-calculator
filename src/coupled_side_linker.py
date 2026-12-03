"""CoupledSideLinker — 편측 압입형 결합의 양측 연동 (단위 기능, ② 계산 엔진 · 틈새·걸림량).

편측 압입형은 한쪽(슬라이딩측)은 T슬롯 슬라이딩으로 결합을 유지하고, 다른 쪽(압입측)은 훅을 손으로 눌러
끼운다. 유리를 고정하므로 두 쪽을 함께 본다.

하는 일
1. 슬라이딩측 (ClearanceCalculator가 구한 C₁·C₂·C₃ 결과를 받는다)
   - 조립 가능: min(C_i,min,eff) ≥ 0
   - 유리 밀착 (가스켓 흡수): 슬라이딩측 틈새는 가스켓이 흡수하므로 최대 틈새 절대값이 아니라 변동 폭으로 본다.
         ΔC = (C_lat,max,eff − C_lat,min,eff) + 2·t_glass + 2·t_gasket ≤ 가스켓 압축 허용 범위 (최대 − 최소 압축량)
     C_lat은 좌우 틈새 min(C₁, C₂) (유리를 누르는 방향을 좌우로 본다). RSS는 ΔC_RSS = 2·√(h_lat² + t_glass² + t_gasket²).
2. 압입측 걸림량 공차 누적 T_y (± 절반폭)
         T_y = t(H_y) + t(R_y) + (k_A·Δt_A + k_B·Δt_B)/2 + r·C_lat,max,eff/2
     H_y·R_y: 걸림량을 정하는 슬롯 쪽·프로파일 쪽 치수의 공차, Δt: 걸림 면의 표면처리 두께 범위 (슬롯은 채널 안쪽 면),
     r: 양측 연동 반영 비율 (슬라이딩측 유격이 바를 옮겨 걸림량을 바꾸는 몫. 가운데에서 ±C/2).
     양측 압입형은 슬라이딩측이 없으므로 이 항이 없다 (두 훅이 같은 형상이라고 보고 한쪽 훅으로 계산).
     RSS: T_y,RSS = √(t(H_y)² + t(R_y)² + (k_A·Δt_A/2)² + (k_B·Δt_B/2)² + (r·C/2)²)
3. 실제 걸림량 범위
     표면처리는 걸림량을 늘리므로 중심 = 도면 공칭 걸림량 + 표면처리 중앙값. 실제 범위 = 중심 ± T_y.
     도면 공칭 걸림량이 없으면 UndercutNominal이 정한 공칭(자동 적용)을 실제 중심으로 보고,
     도면에 넣을 값 = 자동 공칭 − 표면처리 중앙값을 함께 알려 준다.
     판정: 실제 최소 ≥ y_min (잔류 걸림량), 실제 최대 ≤ y_max (훅 뿌리 균열). RSS는 T_y,RSS로 같은 비교.

기준값(유리 두께 공차, 가스켓 단면 공차·압축 허용 범위, 양측 연동 반영 비율)은 StandardsLibrary에서 읽는다.
모든 식·대입값·결과는 CalcTraceRecorder에 남긴다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from calc_trace_recorder import CalcTraceRecorder, num
from coating_corrector import CoatingCorrector
from standards_library import StandardsError, StandardsLibrary
from surface_finish_setter import FinishRange
from tolerance_assigner import AssignedTolerance

UNIT = "CoupledSideLinker"
EPS = 1e-9


class CouplingError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


@dataclass
class UndercutStack:
    """압입측 걸림량 공차 누적."""
    T_y: float
    T_y_rss: float
    coat_center: float          # 표면처리가 늘리는 걸림량의 중앙값 (mm)
    components: list = field(default_factory=list)   # [{label, worst, rss_term, source}]

    def to_dict(self) -> dict:
        return {"T_y": self.T_y, "T_y_rss": self.T_y_rss, "coat_center": self.coat_center,
                "components": self.components}


class CoupledSideLinker:
    def __init__(self, standards: StandardsLibrary):
        self.standards = standards
        self.coating = CoatingCorrector()

    def _value(self, vid: str, key: str):
        sv = self.standards.get(vid)
        return sv.get(key), f"{sv.id}: {sv.source}", sv.provisional

    # ------------------------------------------------------------ 1. 슬라이딩측
    def sliding_side(self, clearance, glass_t_mm: float, trace: CalcTraceRecorder) -> dict:
        """조립 가능과 유리 밀착 조건. clearance: ClearanceCalculator 결과 (C₁·C₂·C₃)."""
        try:
            g = self.standards.glass_tolerance(glass_t_mm)
        except StandardsError as e:
            raise CouplingError(e.code, e.message) from None
        t_glass = float(g.value["tol_mm"])
        t_gasket, gk_src, gk_prov = self._value("gasket.section_tol", "tol_mm")
        rng = self.standards.get("gasket.compression_range")
        allow = float(rng.get("max_mm")) - float(rng.get("min_mm"))
        rng_src = f"{rng.id}: {rng.source}"
        rec = trace.record
        rec(UNIT, "t_glass", "유리 두께 공차 절반폭 t_glass", f"유리 {num(glass_t_mm)} mm 조회", g.used[0].id,
            t_glass, "mm", g.sources, g.provisional)
        rec(UNIT, "t_gasket", "가스켓 단면 공차 절반폭 t_gasket", "기준 데이터 조회", "gasket.section_tol",
            t_gasket, "mm", [gk_src], gk_prov)
        rec(UNIT, "compression_allow", "가스켓 압축 허용 범위", "최대 압축량 − 최소 압축량",
            f"{num(rng.get('max_mm'))} − {num(rng.get('min_mm'))}", allow, "mm", [rng_src], rng.provisional)

        pairs = clearance.pairs
        min_eff = min(p.C_min_eff for p in pairs.values())
        min_rss = min(p.rss_min for p in pairs.values())
        lat = clearance.lateral
        h_lat = (lat["rss_max"] - lat["rss_min"]) / 2
        dC = rec(UNIT, "delta_C", "슬라이딩측 틈새 변동 폭 ΔC",
                 "(C_lat,max,eff − C_lat,min,eff) + 2·t_glass + 2·t_gasket",
                 f"({num(lat['max_eff'])} − {num(lat['min_eff'])}) + 2 × {num(t_glass)} + 2 × {num(t_gasket)}",
                 (lat["max_eff"] - lat["min_eff"]) + 2 * t_glass + 2 * t_gasket, "mm",
                 [*g.sources, gk_src], g.provisional or gk_prov,
                 note="C_lat = 좌우 틈새 min(C₁, C₂). 가스켓이 흡수하므로 최대 틈새가 아니라 변동 폭으로 판정")
        dC_rss = rec(UNIT, "delta_C_rss", "슬라이딩측 틈새 변동 폭 (RSS)", "2·√(h_lat² + t_glass² + t_gasket²)",
                     f"2 × √({num(h_lat)}² + {num(t_glass)}² + {num(t_gasket)}²)",
                     2 * math.sqrt(h_lat ** 2 + t_glass ** 2 + t_gasket ** 2), "mm",
                     note="h_lat: 좌우 틈새 RSS 범위의 절반")
        crit = {"source": rng_src, "provisional": rng.provisional}
        conds = {
            "slide_assembly_ok": self._cond(trace, "slide_assembly_ok", "슬라이딩측 조립", "min(C_i,min,eff) ≥ 0",
                                            f"{num(min_eff)} ≥ 0", min_eff >= -EPS,
                                            f"{num(min_rss)} ≥ 0", min_rss >= -EPS, crit),
            "glass_fit_ok": self._cond(trace, "glass_fit_ok", "슬라이딩측 유리 밀착", "ΔC ≤ 가스켓 압축 허용 범위",
                                       f"{num(dC)} ≤ {num(allow)}", dC <= allow + EPS,
                                       f"{num(dC_rss)} ≤ {num(allow)}", dC_rss <= allow + EPS, crit),
        }
        values = {"min_eff": min_eff, "min_rss": min_rss, "lat_max_eff": lat["max_eff"], "lat_min_eff": lat["min_eff"],
                  "t_glass": t_glass, "t_gasket": t_gasket, "delta_C": dC, "delta_C_rss": dC_rss,
                  "compression_allow": allow, "compression_min": rng.get("min_mm"), "compression_max": rng.get("max_mm")}
        return {"values": values, "conditions": conds}

    # ------------------------------------------------------------ 2. 걸림량 공차 누적
    def undercut_stack(self, Hy: AssignedTolerance, Ry: AssignedTolerance, slot: FinishRange, mate: FinishRange,
                       clearance, trace: CalcTraceRecorder) -> UndercutStack:
        """clearance: 편측 압입형의 슬라이딩측 틈새 결과. 양측 압입형(슬라이딩측 없음)은 None."""
        coat = self.coating.effect("undercut", "걸림량", slot, "inner", mate, trace, faces=1)
        coat_half = (coat.reduce_max - coat.reduce_min) / 2
        rec = trace.record
        comps = [
            {"label": f"슬롯 쪽 치수 {Hy.symbol} 공차", "worst": Hy.half, "rss_term": Hy.half, "source": Hy.source},
            {"label": f"프로파일 쪽 치수 {Ry.symbol} 공차", "worst": Ry.half, "rss_term": Ry.half, "source": Ry.source},
            {"label": "표면처리 두께 범위 (걸림 면, 절반)", "worst": coat_half,
             "rss_term": math.sqrt(sum(t * t for t in coat.terms)), "source": "표면처리 설정"},
        ]
        srcs, prov = [Hy.source, Ry.source], Hy.provisional or Ry.provisional
        formula = "t(H_y) + t(R_y) + (k_A·Δt_A + k_B·Δt_B)/2"
        if clearance is not None:
            ratio, r_src, r_prov = self._value("coupling.ratio", "ratio")
            ratio = float(ratio)
            c_lat = clearance.lateral["max_eff"]
            couple = rec(UNIT, "couple", "슬라이딩측 유격의 걸림 방향 몫", "r · C_lat,max,eff / 2",
                         f"{num(ratio)} × {num(c_lat)} / 2", ratio * max(c_lat, 0.0) / 2, "mm", [r_src], r_prov,
                         note="프로파일이 유격 안에서 가운데로부터 ±C/2 움직이며 걸림량을 바꾼다")
            comps.append({"label": "슬라이딩측 유격 (양측 연동)", "worst": couple, "rss_term": couple, "source": r_src})
            srcs.append(r_src)
            prov = prov or r_prov
            formula += " + r·C_lat,max,eff/2"
        T_y = rec(UNIT, "T_y", "걸림량 공차 누적 T_y (최악조건)", formula,
                  " + ".join(num(c["worst"]) for c in comps), sum(c["worst"] for c in comps), "mm", srcs, prov)
        T_y_rss = rec(UNIT, "T_y_rss", "걸림량 공차 누적 T_y,RSS", "√(Σ 항²)",
                      "√(" + " + ".join(f"{num(c['rss_term'])}²" for c in comps) + ")",
                      math.sqrt(sum(c["rss_term"] ** 2 for c in comps)), "mm",
                      note="공정이 공차 가운데에 있고 정규분포를 따른다는 가정")
        return UndercutStack(T_y, min(T_y_rss, T_y), coat.reduce_center, comps)

    # ------------------------------------------------------------ 3. 실제 걸림량 범위
    def undercut_range(self, stack: UndercutStack, y_drawing: Optional[float], y_auto: float, y_min: float,
                       y_max: float, trace: CalcTraceRecorder) -> dict:
        rec = trace.record
        if y_drawing is None:
            center = rec(UNIT, "y_center", "실제 걸림량 중심 (자동 적용)", "공칭 걸림량 (UndercutNominal)",
                         num(y_auto), y_auto, "mm", note="도면 공칭 걸림량을 넣지 않아 앱이 정한 공칭을 씀")
            drawing = rec(UNIT, "y_drawing", "도면에 넣을 공칭 걸림량 (표면처리 전)", "y_center − 표면처리 중앙값",
                          f"{num(y_auto)} − {num(stack.coat_center)}", y_auto - stack.coat_center, "mm")
            source = "auto"
        else:
            drawing = y_drawing
            center = rec(UNIT, "y_center", "실제 걸림량 중심", "도면 공칭 걸림량 + 표면처리 중앙값",
                         f"{num(y_drawing)} + {num(stack.coat_center)}", y_drawing + stack.coat_center, "mm")
            source = "drawing"
        lo = rec(UNIT, "y_act_min", "실제 최소 걸림량", "y_center − T_y", f"{num(center)} − {num(stack.T_y)}",
                 center - stack.T_y, "mm")
        hi = rec(UNIT, "y_act_max", "실제 최대 걸림량", "y_center + T_y", f"{num(center)} + {num(stack.T_y)}",
                 center + stack.T_y, "mm")
        lo_r, hi_r = center - stack.T_y_rss, center + stack.T_y_rss
        crit = {"source": "UndercutCalculator (y_min·y_max)", "provisional": False}
        conds = {
            "undercut_min_ok": self._cond(trace, "undercut_min_ok", "압입측 최소 걸림량", "실제 최소 걸림량 ≥ y_min",
                                          f"{num(lo)} ≥ {num(y_min)}", lo >= y_min - EPS,
                                          f"{num(lo_r)} ≥ {num(y_min)}", lo_r >= y_min - EPS, crit),
            "undercut_max_ok": self._cond(trace, "undercut_max_ok", "압입측 최대 걸림량", "실제 최대 걸림량 ≤ y_max",
                                          f"{num(hi)} ≤ {num(y_max)}", hi <= y_max + EPS,
                                          f"{num(hi_r)} ≤ {num(y_max)}", hi_r <= y_max + EPS, crit),
        }
        return {"source": source, "y_drawing": drawing, "y_center": center, "y_act_min": lo, "y_act_max": hi,
                "y_rss_min": lo_r, "y_rss_max": hi_r, "conditions": conds}

    @staticmethod
    def _cond(trace, key, label, rule, worst_text, worst_ok, rss_text, rss_ok, crit) -> dict:
        trace.record(UNIT, key, f"{label} 조건 (최악조건)", rule, worst_text, bool(worst_ok), "",
                     [crit["source"]], crit["provisional"])
        trace.record(UNIT, f"{key}_rss", f"{label} 조건 (RSS)", rule, rss_text, bool(rss_ok), "",
                     [crit["source"]], crit["provisional"])
        return {"worst": bool(worst_ok), "rss": bool(rss_ok), "detail": f"최악조건 {worst_text} / RSS {rss_text}"}
