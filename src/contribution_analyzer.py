"""ContributionAnalyzer — 치수별 기여도 (단위 기능, ② 계산 엔진 · 판정·권장).

하는 일
- 틈새 쌍(C₁·C₂·C₃)마다 최악조건 변동 폭 C_max,eff − C_min,eff를 이루는 항목의 몫을 구한다.
      변동 폭 = 2·t_H + 2·t_R + (표면처리 A 두께 범위 몫) + (표면처리 B 몫) + δ(진직도·비틀림)
  최악조건 기여도(%) = 항목 / 변동 폭. RSS 기여도(%) = t_i² / Σ t_i² (δ는 통계 합산하지 않으므로 RSS에서 뺀다).
- 압입형 걸림량 공차 누적 T_y의 항목(걸림 턱·훅 끝 치수 공차, 표면처리, 슬라이딩측 유격)도 같은 방식으로 나눈다.
- 불합격·주의 원인이 된 조건과 이어지는 묶음을 focus로 표시한다 (화면이 먼저 보여 줄 묶음).
- 식·대입값·결과를 CalcTraceRecorder에 남긴다. 계산값만 쓰므로 기준값을 따로 읽지 않는다.
"""

from __future__ import annotations

from calc_trace_recorder import CalcTraceRecorder, num

UNIT = "ContributionAnalyzer"

# 판정 조건 → 기여도 묶음 (이 조건이 실패하면 이 묶음을 먼저 본다)
CONDITION_GROUPS = {
    "clearance_min_ok": "pairs", "clearance_max_ok": "pairs", "insert_clearance_ok": "pairs",
    "slide_assembly_ok": "pairs", "glass_fit_ok": "pairs",
    "range_ok": "stack", "undercut_min_ok": "stack", "undercut_max_ok": "stack",
}


def _shares(items: list) -> list:
    tw = sum(i["worst"] for i in items)
    tr = sum(i["rss_term"] ** 2 for i in items if i["rss_term"] is not None)
    for i in items:
        i["worst_pct"] = 100 * i["worst"] / tw if tw > 0 else 0.0
        i["rss_pct"] = (100 * i["rss_term"] ** 2 / tr if tr > 0 else 0.0) if i["rss_term"] is not None else None
    return sorted(items, key=lambda i: -i["worst"])


class ContributionAnalyzer:
    def pair(self, p, trace: CalcTraceRecorder) -> dict:
        """틈새 쌍 하나의 최악조건 변동 폭 구성."""
        ta, tb = p.coat.terms
        items = [
            {"label": f"{p.H.symbol} {p.H.label} 공차", "fid": p.H.fid, "kind": "dimension",
             "worst": 2 * p.H.half, "rss_term": p.H.half},
            {"label": f"{p.R.symbol} {p.R.label} 공차", "fid": p.R.fid, "kind": "dimension",
             "worst": 2 * p.R.half, "rss_term": p.R.half},
            {"label": "표면처리 A (슬롯) 두께 범위", "fid": None, "kind": "finish", "worst": 2 * ta, "rss_term": ta},
            {"label": "표면처리 B (결합 상대) 두께 범위", "fid": None, "kind": "finish", "worst": 2 * tb, "rss_term": tb},
        ]
        if p.form_delta:
            items.append({"label": "진직도·비틀림 (최소 틈새만)", "fid": None, "kind": "form",
                          "worst": p.form_delta, "rss_term": None})
        items = [i for i in items if i["worst"] > 1e-12]
        spread = p.C_max_eff - p.C_min_eff
        trace.record(UNIT, f"{p.key}.spread", f"{p.label} 최악조건 변동 폭 구성",
                     "2·t_H + 2·t_R + 표면처리 A + 표면처리 B + δ",
                     " + ".join(num(i["worst"]) for i in items), spread, "mm",
                     note="항목별 몫 = 항목 / 변동 폭, RSS 몫 = t_i² / Σt_i²")
        return {"key": p.key, "label": p.label, "total": spread, "total_label": "최악조건 변동 폭",
                "items": _shares(items)}

    def stack(self, stack: dict, trace: CalcTraceRecorder) -> dict:
        """압입형 걸림량 공차 누적 T_y 구성 (CoupledSideLinker의 stack.to_dict())."""
        items = [{"label": c["label"], "fid": None, "kind": "stack", "worst": c["worst"], "rss_term": c["rss_term"]}
                 for c in stack["components"] if c["worst"] > 1e-12]
        trace.record(UNIT, "T_y.parts", "걸림량 공차 누적 T_y 구성", "Σ 항목", " + ".join(num(i["worst"]) for i in items),
                     stack["T_y"], "mm")
        return {"key": "T_y", "label": "압입측 걸림량 공차 누적 T_y", "total": stack["T_y"], "total_label": "T_y (±)",
                "items": _shares(items)}

    def analyze(self, clearance, press, judgment_rows: list, trace: CalcTraceRecorder) -> dict:
        """clearance: ClearanceResult 또는 None, press: 압입측 결과 dict 또는 None, judgment_rows: 판정 조건 행."""
        groups = []
        if clearance is not None:
            groups += [self.pair(p, trace) for p in clearance.pairs.values()]
        if press is not None:
            groups.append(self.stack(press["stack"], trace))
        failed = [r["key"] for r in judgment_rows if r.get("status") in ("fail", "caution")]
        want = {CONDITION_GROUPS.get(k) for k in failed} - {None}
        focus = None
        if "stack" in want and press is not None:
            focus = "T_y"
        elif "pairs" in want and clearance is not None:
            if set(failed) & {"clearance_min_ok", "insert_clearance_ok", "slide_assembly_ok"}:
                # 최소 틈새 부족: 최소 틈새가 가장 작은 쌍
                focus = min(clearance.pairs.values(), key=lambda p: p.C_min_eff).key
            else:
                # 최대 틈새·변동 폭 문제: 변동 폭이 가장 큰 쌍
                focus = max((g for g in groups if g["key"] != "T_y"), key=lambda g: g["total"])["key"]
        return {"groups": groups, "focus": focus, "failed": failed}
