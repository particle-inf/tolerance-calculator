"""ClearanceCalculator — H·R 쌍별 틈새와 겹침량 (단위 기능, ② 계산 엔진 · 틈새·걸림량).

하는 일 (슬라이딩 결합: T슬롯과 슬라이딩 바·하드웨어)
- 같은 자리에서 맞물리는 H·R 쌍마다 틈새를 최악조건으로 구한다.
      C₁ = H₁ − R₁ (머리 폭), C₂ = H₂ − R₂ (개구부와 목), C₃ = H₃ − R₃ (높이)
      C_max = H_max − R_min,  C_min = H_min − R_max
- 표면처리 보정(CoatingCorrector)을 더해 C_min,eff, C_max,eff를 구한다.
- 통계적 틈새(RSS): 공정이 공차 가운데에 있고 정규분포를 따른다는 가정에서
      C_RSS = C_center,eff ± √(Σ t_i²)   (t_i: 각 치수 공차와 표면처리 두께 범위의 절반폭)
- 좌우 흔들림은 머리(C₁)와 목(C₂) 중 먼저 닿는 쪽에서 멈추므로 min(C₁, C₂), 위아래 흔들림은 C₃로 본다.
- 겹침량 = (R₁ − H₂) / 2 (슬라이더 머리가 슬롯 턱 밑으로 들어간 한쪽 양). 표면처리만큼 늘어난다.
  참고값으로 슬라이더가 한쪽으로 최대한 치우쳤을 때의 겹침량(최소 겹침량 − 최대 좌우 흔들림/2)도 기록한다.
- 판정 조건(최소 틈새·최대 틈새·겹침량)의 충족 여부를 최악조건과 RSS로 돌려준다. 등급은 JudgmentEngine이 낸다.
- 기준값(최소 요구 유격, 허용 최대 유격, 최소 겹침량)은 StandardsLibrary에서 읽는다.

진직도·비틀림 보정(FormErrorCorrector)은 아직 넣지 않았다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from calc_trace_recorder import CalcTraceRecorder, num
from coating_corrector import CoatingCorrector, CoatingEffect
from standards_library import StandardsLibrary
from surface_finish_setter import FinishRange
from tolerance_assigner import AssignedTolerance

UNIT = "ClearanceCalculator"
EPS = 1e-9
MATE_SECTIONS = {"sliding_bar/sliding": "slider", "hardware/sliding": "hardware"}
# (쌍 key, 이름, 슬롯 치수, 상대 치수, 슬롯 쪽 면)
PAIRS = (("C1", "머리 폭 틈새 C₁", "H1", "R1", "inner"),
         ("C2", "목 틈새 C₂ (개구부)", "H2", "R2", "outer"),
         ("C3", "높이 틈새 C₃", "H3", "R3", "inner"))


class ClearanceError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class PairResult:
    key: str
    label: str
    H: AssignedTolerance
    R: AssignedTolerance
    surface: str
    C_nom: float
    C_max: float
    C_min: float
    coat: CoatingEffect
    C_max_eff: float
    C_min_eff: float
    C_center_eff: float
    rss_half: float

    @property
    def rss_min(self) -> float:
        return self.C_center_eff - self.rss_half

    @property
    def rss_max(self) -> float:
        return self.C_center_eff + self.rss_half

    def to_dict(self) -> dict:
        return {"key": self.key, "label": self.label, "H": self.H.fid, "R": self.R.fid, "surface": self.surface,
                "C_nom": self.C_nom, "C_max": self.C_max, "C_min": self.C_min, "coat": self.coat.to_dict(),
                "C_max_eff": self.C_max_eff, "C_min_eff": self.C_min_eff, "C_center_eff": self.C_center_eff,
                "rss_half": self.rss_half, "rss_min": self.rss_min, "rss_max": self.rss_max}


@dataclass
class ClearanceResult:
    rule: str
    pairs: dict
    lateral: dict
    vertical: dict
    overlap: dict
    criteria: dict
    conditions: dict          # 판정 조건 key → {worst, rss, detail}
    notes: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"rule": self.rule, "pairs": [p.to_dict() for p in self.pairs.values()], "lateral": self.lateral,
                "vertical": self.vertical, "overlap": self.overlap, "criteria": self.criteria,
                "conditions": self.conditions, "notes": self.notes}


def _rss(*terms) -> float:
    return math.sqrt(sum(t * t for t in terms))


class ClearanceCalculator:
    def __init__(self, standards: StandardsLibrary):
        self.standards = standards
        self.coating = CoatingCorrector()

    def criteria(self, target: str, trace: CalcTraceRecorder) -> dict:
        out = {}
        for key, vid, label in (("c_req", f"clearance.min.{target}", "최소 요구 유격"),
                                ("c_allow", f"clearance.max.{target}", "허용 최대 유격"),
                                ("o_req", f"overlap.min.{target}", "최소 겹침량 기준")):
            sv = self.standards.get(vid)
            v = float(sv.get("mm"))
            trace.record(UNIT, key, label, "기준 데이터 조회", vid, v, "mm", [f"{sv.id}: {sv.source}"], sv.provisional)
            out[key] = {"value": v, "source": f"{sv.id}: {sv.source}", "provisional": sv.provisional}
        return out

    def calculate(self, rule: str, tolerances: dict, slot: FinishRange, mate: FinishRange,
                  trace: CalcTraceRecorder) -> ClearanceResult:
        if rule not in MATE_SECTIONS:
            raise ClearanceError("not_sliding", f"틈새 계산은 슬라이딩 결합만 지원합니다: {rule}")
        target = rule.split("/")[0]
        ms = MATE_SECTIONS[rule]

        def tol(fid):
            if fid not in tolerances:
                raise ClearanceError("missing_dimension", f"틈새 계산에 필요한 치수가 없습니다: {fid}")
            return tolerances[fid]

        crit = self.criteria(target, trace)
        pairs = {}
        for key, label, hk, rk, surface in PAIRS:
            pairs[key] = self._pair(key, label, tol(f"slot.{hk}"), tol(f"{ms}.{rk}"), surface, slot, mate, trace)
        c1, c2, c3 = pairs["C1"], pairs["C2"], pairs["C3"]

        # 좌우·위아래 흔들림
        lat_max = trace.record(UNIT, "lateral_max_eff", "최대 좌우 흔들림 (보정 후)", "min(C₁,max,eff, C₂,max,eff)",
                               f"min({num(c1.C_max_eff)}, {num(c2.C_max_eff)})", min(c1.C_max_eff, c2.C_max_eff), "mm",
                               note="머리와 목 중 먼저 닿는 쪽에서 멈춘다")
        lat_rss_max = trace.record(UNIT, "lateral_rss_max", "최대 좌우 흔들림 (RSS)", "min(C₁,RSS,max, C₂,RSS,max)",
                                   f"min({num(c1.rss_max)}, {num(c2.rss_max)})", min(c1.rss_max, c2.rss_max), "mm")
        lateral = {"max_eff": lat_max, "min_eff": min(c1.C_min_eff, c2.C_min_eff), "rss_max": lat_rss_max,
                   "rss_min": min(c1.rss_min, c2.rss_min), "nom": min(c1.C_nom, c2.C_nom),
                   "governing": "C1" if c1.C_max_eff <= c2.C_max_eff else "C2"}
        vertical = {"max_eff": c3.C_max_eff, "min_eff": c3.C_min_eff, "rss_max": c3.rss_max,
                    "rss_min": c3.rss_min, "nom": c3.C_nom}

        overlap = self._overlap(tol(f"{ms}.R1"), tol("slot.H2"), slot, mate, lat_max, trace)

        # 판정 조건
        c_req, c_allow, o_req = crit["c_req"]["value"], crit["c_allow"]["value"], crit["o_req"]["value"]
        min_eff = min(p.C_min_eff for p in pairs.values())
        min_rss = min(p.rss_min for p in pairs.values())
        conds = {}
        conds["clearance_min_ok"] = self._cond(
            trace, "clearance_min_ok", "최소 틈새", "min(C_i,min,eff) ≥ 최소 요구 유격",
            f"{num(min_eff)} ≥ {num(c_req)}", min_eff >= c_req - EPS,
            f"{num(min_rss)} ≥ {num(c_req)}", min_rss >= c_req - EPS, crit["c_req"])
        worst_max_ok = lat_max <= c_allow + EPS and c3.C_max_eff <= c_allow + EPS
        rss_max_ok = lat_rss_max <= c_allow + EPS and c3.rss_max <= c_allow + EPS
        conds["clearance_max_ok"] = self._cond(
            trace, "clearance_max_ok", "최대 틈새", "좌우 min(C₁,C₂)max,eff ≤ 허용 최대 유격, 위아래 C₃,max,eff ≤ 허용 최대 유격",
            f"좌우 {num(lat_max)}, 위아래 {num(c3.C_max_eff)} ≤ {num(c_allow)}", worst_max_ok,
            f"좌우 {num(lat_rss_max)}, 위아래 {num(c3.rss_max)} ≤ {num(c_allow)}", rss_max_ok, crit["c_allow"])
        conds["overlap_ok"] = self._cond(
            trace, "overlap_ok", "겹침량", "최소 겹침량 (보정 후) ≥ 기준",
            f"{num(overlap['min_eff'])} ≥ {num(o_req)}", overlap["min_eff"] >= o_req - EPS,
            f"{num(overlap['rss_min'])} ≥ {num(o_req)}", overlap["rss_min"] >= o_req - EPS, crit["o_req"])

        notes = ["진직도·비틀림 보정(결합 길이에 따른 δ)은 아직 반영하지 않았습니다. 다음 단계에서 추가합니다.",
                 "RSS는 공정이 공차 가운데에 있고 정규분포를 따른다는 가정의 참고값입니다. 판정 기본값은 최악조건입니다."]
        if overlap["offset_min_eff"] < o_req - EPS <= overlap["min_eff"]:
            notes.append(f"슬라이더가 한쪽으로 치우치면 겹침량이 {num(overlap['offset_min_eff'], 3)} mm까지 줄어 "
                         f"기준({num(o_req)} mm)보다 작아집니다 (참고).")
        return ClearanceResult(rule, pairs, lateral, vertical, overlap, crit, conds, notes)

    # ------------------------------------------------------------ 쌍 하나
    def _pair(self, key, label, H: AssignedTolerance, R: AssignedTolerance, surface: str,
              slot: FinishRange, mate: FinishRange, trace: CalcTraceRecorder) -> PairResult:
        h, r = H.symbol, R.symbol
        srcs = [H.source, R.source]
        prov = H.provisional or R.provisional
        c_nom = trace.record(UNIT, f"{key}.nom", f"{label} 공칭", f"{h} − {r}", f"{num(H.nominal)} − {num(R.nominal)}",
                             H.nominal - R.nominal, "mm")
        c_max = trace.record(UNIT, f"{key}.max", f"{label} 최대", f"{h},max − {r},min",
                             f"{num(H.max)} − {num(R.min)}", H.max - R.min, "mm", srcs, prov)
        c_min = trace.record(UNIT, f"{key}.min", f"{label} 최소", f"{h},min − {r},max",
                             f"{num(H.min)} − {num(R.max)}", H.min - R.max, "mm", srcs, prov)
        coat = self.coating.effect(key, label, slot, surface, mate, trace)
        c_max_eff = trace.record(UNIT, f"{key}.max_eff", f"{label} 최대 (보정 후)",
                                 "C_max − 2·(k_A·t_A,min + k_B·t_B,min)", f"{num(c_max)} − {num(coat.reduce_min)}",
                                 c_max - coat.reduce_min, "mm")
        c_min_eff = trace.record(UNIT, f"{key}.min_eff", f"{label} 최소 (보정 후)",
                                 "C_min − 2·(k_A·t_A,max + k_B·t_B,max)", f"{num(c_min)} − {num(coat.reduce_max)}",
                                 c_min - coat.reduce_max, "mm")
        center = H.center - R.center - coat.reduce_center
        half = _rss(H.half, R.half, *coat.terms)
        trace.record(UNIT, f"{key}.rss", f"{label} RSS",
                     "C_center,eff ± √(t_H² + t_R² + t_coat,A² + t_coat,B²)",
                     f"{num(center)} ± √({num(H.half)}² + {num(R.half)}² + {num(coat.terms[0])}² + {num(coat.terms[1])}²)",
                     f"{num(center - half, 3)} ~ {num(center + half, 3)}", "mm",
                     note="공정이 공차 가운데에 있고 정규분포를 따른다는 가정")
        return PairResult(key, label, H, R, surface, c_nom, c_max, c_min, coat, c_max_eff, c_min_eff, center, half)

    # ------------------------------------------------------------ 겹침량
    def _overlap(self, R1: AssignedTolerance, H2: AssignedTolerance, slot: FinishRange, mate: FinishRange,
                 lat_max: float, trace: CalcTraceRecorder) -> dict:
        srcs = [R1.source, H2.source]
        prov = R1.provisional or H2.provisional
        nom = trace.record(UNIT, "overlap.nom", "겹침량 공칭", "(R₁ − H₂) / 2",
                           f"({num(R1.nominal)} − {num(H2.nominal)}) / 2", (R1.nominal - H2.nominal) / 2, "mm")
        o_min = trace.record(UNIT, "overlap.min", "최소 겹침량", "(R₁,min − H₂,max) / 2",
                             f"({num(R1.min)} − {num(H2.max)}) / 2", (R1.min - H2.max) / 2, "mm", srcs, prov)
        coat = self.coating.effect("overlap", "겹침량", slot, "outer", mate, trace, faces=1)
        o_min_eff = trace.record(UNIT, "overlap.min_eff", "최소 겹침량 (보정 후)",
                                 "최소 겹침량 + (k_A·t_A,min + k_B·t_B,min)", f"{num(o_min)} + {num(coat.reduce_min)}",
                                 o_min + coat.reduce_min, "mm", note="가장 얇은 피막을 써서 보수적으로 본다")
        o_max_eff = (R1.max - H2.min) / 2 + coat.reduce_max
        center = (R1.center - H2.center) / 2 + coat.reduce_center
        half = _rss(R1.half / 2, H2.half / 2, *coat.terms)
        trace.record(UNIT, "overlap.rss", "겹침량 RSS", "O_center,eff ± √((t_R₁/2)² + (t_H₂/2)² + t_coat²)",
                     f"{num(center)} ± √({num(R1.half / 2)}² + {num(H2.half / 2)}² + {num(coat.terms[0])}² + {num(coat.terms[1])}²)",
                     f"{num(center - half, 3)} ~ {num(center + half, 3)}", "mm")
        offset = trace.record(UNIT, "overlap.offset_min_eff", "한쪽으로 치우쳤을 때 최소 겹침량 (참고)",
                              "최소 겹침량 (보정 후) − 최대 좌우 흔들림 / 2", f"{num(o_min_eff)} − {num(lat_max)} / 2",
                              o_min_eff - lat_max / 2, "mm", note="판정에는 쓰지 않는 참고값")
        return {"nom": nom, "min": o_min, "min_eff": o_min_eff, "max_eff": o_max_eff, "center_eff": center,
                "rss_half": half, "rss_min": center - half, "rss_max": center + half, "offset_min_eff": offset,
                "coat": coat.to_dict()}

    @staticmethod
    def _cond(trace, key, label, rule, worst_text, worst_ok, rss_text, rss_ok, crit) -> dict:
        trace.record(UNIT, key, f"{label} 조건 (최악조건)", rule, worst_text, bool(worst_ok), "",
                     [crit["source"]], crit["provisional"])
        trace.record(UNIT, f"{key}_rss", f"{label} 조건 (RSS)", rule, rss_text, bool(rss_ok), "",
                     [crit["source"]], crit["provisional"])
        return {"worst": bool(worst_ok), "rss": bool(rss_ok), "detail": f"최악조건 {worst_text} / RSS {rss_text}"}
