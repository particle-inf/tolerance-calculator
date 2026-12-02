"""DesignAdvisor — 설계 권장안 (단위 기능, ② 계산 엔진 · 판정·권장).

불합격·주의일 때, 어떤 치수를 얼마나 바꾸면 되는지 후보를 만든다. 후보마다 '바꿀 치수, 변경량, 권장 공칭·공차'를
담고, 호출한 쪽이 넘겨 준 evaluate(changes)로 **실제 계산 경로를 다시 돌려** 적용 후 예상 판정을 붙인다.
(계산 엔진은 화면을 모르므로, 다시 계산하는 함수는 바깥에서 받는다.)

후보를 만드는 규칙
1. 틈새 쌍 (슬라이딩·경첩·편측 압입형 슬라이딩측)
   - 쌍마다 허용 범위 [하한, 상한]이 있다. 하한: 최소 요구 유격(경첩은 최소 삽입 틈새, 편측 압입형은 0),
     상한: 허용 최대 유격(좌우는 목 C₂, 위아래는 C₃가 대표, 경첩은 허용 흔들림). 편측 압입형 C₁·C₂는 상한 대신
     변동 폭 상한(가스켓 압축 허용 범위 − 2·t_glass − 2·t_gasket)을 쓴다.
   - 변동 폭 S = C_max,eff − C_min,eff가 범위 폭 안이면 → "공칭 조정": 결합 상대 치수 R을 옮겨 범위 가운데에 둔다.
       목표 C_min,eff = 하한 + (범위 폭 − S)/2, 바꿀 양 d = 목표 − 현재 C_min,eff, R_new = R − d
   - S가 범위 폭보다 크면 → "정밀 공차로 변경"(압출 치수) 후 공칭 조정. 그래도 넘으면 → "공차 직접 지정":
       치수 공차에 쓸 수 있는 폭 A = 범위 폭 − (S − 2·t_H − 2·t_R), H·R에 A/4씩 (0.01 mm 내림)
     A ≤ 0이면 표면처리·진직도만으로 범위를 넘으므로 치수로는 못 고친다고 알린다.
2. 겹침량 부족 → 머리 폭 R₁을 2·부족량만큼 키우고, 머리 폭 틈새 C₁이 줄지 않게 슬롯 내부 폭 H₁도 같은 양 키운다.
3. 압입측 (걸림량)
   - 훅 길이 L·두께 t를 바꿔 보는 탐색: 잔류 걸림량 확보·공차 범위·손 조립을 모두 만족하는 조합 중 변화가 가장
     작은 것(둘 다 바꾸는 안, L만, t만)을 고른다. 판정 조건은 UndercutCalculator·ForceEstimator와 같은 식.
   - 공차 범위 부족이면 걸림량을 정하는 치수(H_y·R_y)를 정밀 공차로 바꿔 T_y를 줄이는 안.
   - 도면 공칭 걸림량이 범위를 벗어나면 앱이 정한 공칭(표면처리 전 값)으로 바꾸는 안.
후보는 다시 계산한 예상 판정으로 정렬한다 (합격 → 주의 → 그 밖, 같은 등급이면 바꾸는 항목이 적은 순).
"""

from __future__ import annotations

import copy
import math
from typing import Callable, Optional

from calc_trace_recorder import CalcTraceRecorder, num
from force_estimator import ForceEstimator
from standards_library import EXTRUSION_GRADES, StandardsError, StandardsLibrary
from undercut_calculator import UndercutCalculator, UndercutError, UndercutInput
from undercut_nominal import UndercutNominal

UNIT = "DesignAdvisor"
EPS = 1e-9
GRADE_ORDER = {"pass": 0, "caution": 1, "fail": 2, "incomplete": 3}
MAX_PROPOSALS = 6


def _r3(x: float) -> float:
    return round(x + 0.0, 3)


def _floor2(x: float) -> float:
    return math.floor(x * 100 + 1e-9) / 100


class DesignAdvisor:
    def __init__(self, standards: StandardsLibrary):
        self.standards = standards

    # ------------------------------------------------------------ 진입점
    def advise(self, ctx: dict, evaluate: Callable[[list], dict], trace: CalcTraceRecorder) -> list:
        """ctx: rule, values(치수), tolerances(AssignedTolerance), clearance(결과 또는 None), press(dict 또는 None),
        rows(판정 조건 행). evaluate(changes) → {grade, grade_label, causes}."""
        status = {r["key"]: r.get("status") for r in ctx["rows"]}
        bad = {k for k, s in status.items() if s in ("fail", "caution")}
        if not bad:
            return []
        props = []
        if ctx.get("clearance") is not None:
            props += self._clearance_proposals(ctx, bad)
        if ctx.get("press") is not None:
            props += self._press_proposals(ctx, bad)

        seen, out = set(), []

        def add(p):
            sig = tuple(sorted((c["fid"], c["what"], str(c["to"])) for c in p["changes"]))
            if p["changes"] and sig in seen:
                return
            seen.add(sig)
            p["expected"] = evaluate(p["changes"]) if p["changes"] else None
            out.append(p)

        for p in props:
            add(p)
        # 틈새 쪽과 압입측 문제가 함께 남아 하나만 고쳐서는 합격이 안 되면, 두 쪽 안을 합친 안도 만든다
        if not any((p["expected"] or {}).get("grade") == "pass" for p in out):
            side = lambda p: "press" if p["key"].startswith(("hook_", "stack_", "drawing_")) else "clearance"
            cl = [p for p in out if p["changes"] and side(p) == "clearance"][:3]
            pr = [p for p in out if p["changes"] and side(p) == "press"][:3]
            for a in cl:
                for b in pr:
                    fa = {(c["fid"], c["what"]): c for c in a["changes"]}
                    if any(k in fa and fa[k]["to"] != c["to"] for c in b["changes"] for k in [(c["fid"], c["what"])]):
                        continue
                    add({"key": f"{a['key']}+{b['key']}", "title": f"{a['title']} + {b['title']}",
                         "why": "틈새 쪽과 압입측 조건을 함께 맞춥니다 (한쪽만 고치면 다른 쪽 원인이 남음)",
                         "rule": f"{a['rule']}; {b['rule']}",
                         "changes": self._dedupe(a["changes"] + b["changes"])})
        out.sort(key=lambda p: (GRADE_ORDER.get((p["expected"] or {}).get("grade"), 9), len(p["changes"]) or 99))
        out = out[:MAX_PROPOSALS]
        for i, p in enumerate(out, 1):
            exp = p["expected"]
            trace.record(UNIT, f"proposal{i}", f"권장안 {i}: {p['title']}", p["rule"],
                         "; ".join(f"{c['label']} {c['from_text']} → {c['to_text']}" for c in p["changes"]) or "변경 없음",
                         exp["grade_label"] if exp else "—", note=p["why"])
        return out

    # ------------------------------------------------------------ 변경 항목
    @staticmethod
    def _change(t, what: str, to, label: Optional[str] = None) -> dict:
        """t: AssignedTolerance. what: nominal | grade | tol."""
        name = label or f"{t.label} {t.symbol}"
        if what == "nominal":
            return {"fid": t.fid, "label": name, "what": what, "from": t.nominal, "to": _r3(to),
                    "from_text": f"{num(t.nominal, 3)} mm", "to_text": f"{num(_r3(to), 3)} mm",
                    "delta": _r3(to - t.nominal)}
        if what == "grade":
            return {"fid": t.fid, "label": name, "what": what, "from": t.grade, "to": to,
                    "from_text": EXTRUSION_GRADES.get(t.grade, "공차 직접 지정" if t.origin == "override" else "도면 공차"),
                    "to_text": EXTRUSION_GRADES[to], "delta": None}
        return {"fid": t.fid, "label": name, "what": "tol", "from": [t.plus, t.minus], "to": to,
                "from_text": f"+{num(t.plus, 3)} / −{num(t.minus, 3)}", "to_text": f"±{num(to, 3)}", "delta": None}

    # ------------------------------------------------------------ 1·2. 틈새 쌍과 겹침량
    def _pair_limits(self, ctx: dict) -> dict:
        """쌍마다 (하한, 상한, 변동 폭 상한)."""
        rule, clr = ctx["rule"], ctx["clearance"]
        crit = clr.criteria
        limits = {}
        if rule == "hardware/hinge":
            lo = crit["c_insert"]["value"]
            limits = {"C1": (lo, None, None), "C2": (lo, crit["c_allow"]["value"], None)}
        elif rule == "sliding_bar/one_side_press":
            s = ctx["press"]["sliding"]
            cap = s["compression_allow"] - 2 * s["t_glass"] - 2 * s["t_gasket"]
            limits = {"C1": (0.0, None, cap), "C2": (0.0, None, cap), "C3": (0.0, None, None)}
        else:
            lo, hi = crit["c_req"]["value"], crit["c_allow"]["value"]
            limits = {"C1": (lo, None, None), "C2": (lo, hi, None), "C3": (lo, hi, None)}
        return {k: v for k, v in limits.items() if k in clr.pairs}

    @staticmethod
    def _target_min(c_min: float, spread: float, lo: float, hi, cap) -> Optional[float]:
        """옮긴 뒤 C_min,eff 목표. 상한이 있으면 범위 가운데, 없으면 하한을 지키는 가장 작은 이동."""
        if hi is not None:
            return lo + (hi - lo - spread) / 2
        if c_min < lo - EPS:
            return lo + (0.05 if cap is None else min(0.05, max(cap - spread, 0) / 2))
        return None

    def _clearance_proposals(self, ctx: dict, bad: set) -> list:
        clr, tols = ctx["clearance"], ctx["tolerances"]
        pair_bad = bad & {"clearance_min_ok", "clearance_max_ok", "insert_clearance_ok", "slide_assembly_ok",
                          "glass_fit_ok"}
        props = []
        if pair_bad:
            limits = self._pair_limits(ctx)
            plans = {}   # 쌍 → {spread, c_min, H, R}
            need_tight = []
            for k, (lo, hi, cap) in limits.items():
                p = clr.pairs[k]
                width = (hi - lo) if hi is not None else cap
                plans[k] = (p, lo, hi, cap, width)
                if width is not None and p.C_max_eff - p.C_min_eff > width + EPS:
                    need_tight.append(k)

            def shifts(new_halves: dict, minimal: bool = False) -> list:
                """new_halves: 쌍 → (h_H', h_R') (바꾸지 않으면 없음). 결합 상대 치수 R 공칭 이동.
                minimal: 범위 가운데 대신 기준을 지키는 가장 작은 이동 (여유 0.02 mm)."""
                out = []
                for k, (p, lo, hi, cap, width) in plans.items():
                    hH, hR = new_halves.get(k, (p.H.half, p.R.half))
                    spread = (p.C_max_eff - p.C_min_eff) - 2 * (p.H.half + p.R.half) + 2 * (hH + hR)
                    c_min = p.C_min_eff + (p.H.half - hH) + (p.R.half - hR)
                    if width is not None and spread > width + EPS:
                        return []   # 이 공차로는 범위 안에 못 넣는다
                    if minimal:
                        m = min(0.02, (width - spread) / 2) if width is not None else 0.02
                        target = (lo + m if c_min < lo - EPS else
                                  hi - m - spread if hi is not None and c_min + spread > hi + EPS else None)
                    else:
                        target = self._target_min(c_min, spread, lo, hi, cap)
                    if target is not None and abs(target - c_min) > 0.0005:
                        out.append(self._change(p.R, "nominal", p.R.nominal - (target - c_min)))
                return out

            why_list = ", ".join(self._cond_label(ctx, k) for k in sorted(pair_bad))
            if not need_tight:
                ch = shifts({})
                if ch:
                    props.append({"key": "shift", "title": "공칭 치수 조정 (범위 가운데)",
                                  "why": f"{why_list}: 변동 폭은 허용 범위 안이라 결합 상대 공칭만 옮기면 됩니다. "
                                         "양쪽 여유가 같아지도록 범위 가운데에 둡니다",
                                  "rule": "목표 C_min,eff = 하한 + (범위 폭 − 변동 폭)/2, R_new = R − (목표 − C_min,eff)",
                                  "changes": ch})
                ch_min = shifts({}, minimal=True)
                if ch_min and ch_min != ch:
                    props.append({"key": "shift_min", "title": "공칭 최소 조정",
                                  "why": f"{why_list}: 기준을 지키는 데 필요한 만큼만 옮깁니다 (여유 0.02 mm). "
                                         "도면 변경이 가장 작습니다",
                                  "rule": "부족·초과한 만큼 + 0.02 mm만 R 공칭 이동",
                                  "changes": ch_min})
            else:
                # 정밀 공차 (압출 치수만)
                halves, grade_changes, ok = {}, [], True
                for k in need_tight:
                    p = plans[k][0]
                    hs = []
                    for t in (p.H, p.R):
                        if t.kind and t.origin == "extrusion":
                            try:
                                h = float(self.standards.extrusion_tolerance(t.nominal, t.kind, "precision")
                                          .value["tol_mm"])
                            except StandardsError:
                                ok = False
                                h = t.half
                            if t.grade != "precision":
                                grade_changes.append(self._change(t, "grade", "precision"))
                            hs.append(h)
                        else:
                            hs.append(t.half)
                    halves[k] = tuple(hs)
                ch = shifts(halves) if ok else []
                if ok and grade_changes and all(self._fits(plans[k], halves[k]) for k in need_tight):
                        props.append({"key": "precision", "title": "정밀 공차로 변경 + 공칭 조정",
                                      "why": f"{why_list}: {', '.join(need_tight)}의 변동 폭이 허용 범위보다 커서 "
                                             "공칭만 옮겨서는 안 됩니다",
                                      "rule": "압출 공차표 정밀 등급으로 조회 후 범위 가운데로 공칭 이동",
                                      "changes": self._dedupe(grade_changes + ch)})
                # 공차 직접 지정
                tol_changes, halves2, impossible = [], {}, []
                for k in need_tight:
                    p, lo, hi, cap, width = plans[k]
                    others = (p.C_max_eff - p.C_min_eff) - 2 * (p.H.half + p.R.half)
                    avail = width - others
                    if avail <= EPS:
                        impossible.append(k)
                        continue
                    t_each = _floor2(avail / 4)
                    if t_each <= 0:
                        impossible.append(k)
                        continue
                    halves2[k] = (t_each, t_each)
                    tol_changes += [self._change(p.H, "tol", t_each), self._change(p.R, "tol", t_each)]
                if tol_changes and not impossible:
                    ch = shifts(halves2)
                    if ch or all(self._fits(plans[k], halves2[k]) for k in need_tight):
                        props.append({"key": "tolerance", "title": "공차 직접 지정 + 공칭 조정",
                                      "why": f"{why_list}: 치수 공차를 도면에 직접 지정해 변동 폭을 줄입니다 "
                                             "(압출업체 협의 필요)",
                                      "rule": "치수 공차 폭 A = 범위 폭 − (변동 폭 − 2·t_H − 2·t_R), H·R에 A/4씩",
                                      "changes": self._dedupe(tol_changes + ch)})
                if impossible:
                    props.append({"key": "finish_limit", "title": "치수로는 고칠 수 없음 (표면처리·기준 검토)",
                                  "why": f"{', '.join(impossible)}: 표면처리 두께 범위와 진직도·비틀림만으로 허용 범위를 "
                                         "넘습니다. 표면처리 두께 상한을 낮추거나(도장업체 협의) 허용 기준을 다시 검토하세요",
                                  "rule": "표면처리 몫 + δ ≥ 범위 폭", "changes": []})

        if "overlap_ok" in bad:
            ov = clr.overlap
            o_req = clr.criteria["o_req"]["value"]
            delta = math.ceil((2 * (o_req - ov["min_eff"]) + 0.02) * 100 - 1e-9) / 100
            ms = {"sliding_bar/sliding": "slider", "hardware/sliding": "hardware", "hardware/hinge": "hinge",
                  "sliding_bar/one_side_press": "slider"}[ctx["rule"]]
            R1, H1 = tols[f"{ms}.R1"], tols["slot.H1"]
            pair_props = [p for p in props if p["changes"]]
            props.append({"key": "overlap", "title": "머리 폭 키우기",
                          "why": f"겹침량 {num(ov['min_eff'], 3)} mm < 기준 {num(o_req, 3)} mm: 머리 폭을 키우고, "
                                 "머리 폭 틈새가 줄지 않게 슬롯 내부 폭도 같은 양 키웁니다",
                          "rule": "겹침량 = (R₁ − H₂)/2 → R₁ += 2·부족량, H₁ += 같은 양",
                          "changes": [self._change(R1, "nominal", R1.nominal + delta),
                                      self._change(H1, "nominal", H1.nominal + delta)]})
            # 틈새도 함께 고쳐야 하면 하나로 합친 안: 머리 폭 틈새 C₁은 R₁을 줄이는 대신 H₁을 키워 맞춘다
            for base in pair_props:
                ch = {(c["fid"], c["what"]): dict(c) for c in base["changes"]}
                r1_shift = 0.0
                if (R1.fid, "nominal") in ch:
                    r1_shift = ch.pop((R1.fid, "nominal"))["delta"]       # R₁ − d → H₁ + d 로 바꿈
                h1_to = H1.nominal - r1_shift + delta
                ch[(R1.fid, "nominal")] = self._change(R1, "nominal", R1.nominal + delta)
                ch[(H1.fid, "nominal")] = self._change(H1, "nominal", h1_to)
                props.append({"key": f"overlap+{base['key']}", "title": f"머리 폭 키우기 + {base['title']}",
                              "why": "겹침량과 틈새를 함께 맞춥니다. 머리 폭 틈새는 슬롯 내부 폭 H₁으로 맞춰 겹침량이 "
                                     "줄지 않게 합니다",
                              "rule": base["rule"] + "; R₁ += 2·부족량, H₁ += 같은 양 + 머리 폭 틈새 이동량",
                              "changes": list(ch.values())})
        return props

    @staticmethod
    def _fits(plan, halves) -> bool:
        p, lo, hi, cap, width = plan
        spread = (p.C_max_eff - p.C_min_eff) - 2 * (p.H.half + p.R.half) + 2 * sum(halves)
        return width is None or spread <= width + EPS

    @staticmethod
    def _dedupe(changes: list) -> list:
        out = {}
        for c in changes:
            out[(c["fid"], c["what"])] = c
        return list(out.values())

    @staticmethod
    def _cond_label(ctx: dict, key: str) -> str:
        return next((r["label"] for r in ctx["rows"] if r["key"] == key), key)

    # ------------------------------------------------------------ 3. 압입측
    def _press_proposals(self, ctx: dict, bad: set) -> list:
        press, tols, values = ctx["press"], ctx["tolerances"], ctx["values"]
        press_bad = bad & {"retention_possible", "range_ok", "hand_ok", "undercut_min_ok", "undercut_max_ok"}
        if not press_bad:
            return []
        props = []
        why_list = ", ".join(self._cond_label(ctx, k) for k in sorted(press_bad))
        L0, t0 = values["hook.L"]["nominal"], values["hook.t"]["nominal"]
        best = self._search_hook(ctx)
        tL, tt = tols["hook.L"], tols["hook.t"]
        labels = {"both": "훅 길이·두께 바꾸기", "L": "훅 길이만 바꾸기", "t": "훅 두께만 바꾸기"}
        for key in ("both", "L", "t"):
            cand = best.get(key)
            if not cand:
                continue
            L, t = cand
            ch = []
            if abs(L - L0) > EPS:
                ch.append(self._change(tL, "nominal", L))
            if abs(t - t0) > EPS:
                ch.append(self._change(tt, "nominal", t))
            if ch:
                props.append({"key": f"hook_{key}", "title": labels[key],
                              "why": f"{why_list}: 같은 공차 누적 T_y로 잔류 걸림량·공차 범위·손 조립을 모두 만족하는 "
                                     "훅 치수 중 변화가 가장 작은 조합",
                              "rule": "L·t 격자 탐색 (L 0.5 mm, t 0.1 mm 간격), 변화량 |ΔL|/L + |Δt|/t 최소",
                              "changes": ch})
        if "range_ok" in press_bad:
            gch = [self._change(tols[f], "grade", "precision") for f in ("catch.Hy", "hook.Rt")
                   if f in tols and tols[f].kind and tols[f].origin == "extrusion" and tols[f].grade != "precision"]
            if gch:
                props.append({"key": "stack_precision", "title": "걸림량 치수를 정밀 공차로 (T_y 줄이기)",
                              "why": "공차 범위 부족: 걸림량을 정하는 두 치수의 공차를 줄여 T_y를 줄입니다",
                              "rule": "T_y = t(H_y) + t(R_y) + …, 정밀 등급으로 조회", "changes": gch})
        y_draw = (values.get("hook.y") or {}).get("nominal")
        if y_draw is not None and press_bad & {"undercut_min_ok", "undercut_max_ok"}:
            auto = press["nominal"]["applied"] - press["stack"]["coat_center"]
            props.append({"key": "drawing_y", "title": "도면 공칭 걸림량을 자동 계산값으로",
                          "why": "실제 걸림량이 허용 범위를 벗어납니다. 앱이 정한 공칭(표면처리 전)으로 바꿉니다",
                          "rule": "도면 값 = 공칭 걸림량 − 표면처리 중앙값",
                          "changes": [{"fid": "hook.y", "label": "도면 공칭 걸림량 y", "what": "nominal",
                                       "from": y_draw, "to": _r3(auto), "from_text": f"{num(y_draw, 3)} mm",
                                       "to_text": f"{num(_r3(auto), 3)} mm", "delta": _r3(auto - y_draw)}]})
        return props

    def _search_hook(self, ctx: dict) -> dict:
        """잔류 걸림량 확보·공차 범위·손 조립을 만족하는 (L, t) 중 변화가 가장 작은 것."""
        press, values = ctx["press"], ctx["values"]
        L0, t0 = values["hook.L"]["nominal"], values["hook.t"]["nominal"]
        b = values["hook.b"]["nominal"]
        st = press["stack"]
        hand = self.standards.get("undercut.hand_assembly_limit").get("N_per_mm")
        calc, fe = UndercutCalculator(self.standards), ForceEstimator()

        def ok(L, t) -> bool:
            tr = CalcTraceRecorder()
            try:
                r = calc.calculate(UndercutInput(press["alloy"], L, t, b, st["T_y"], st["T_y_rss"],
                                                 press["values"]["alpha_deg"], press["values"]["beta_deg"]), tr)
            except UndercutError:
                return False
            if not (r.retention_possible and r.range_ok):
                return False
            ins = fe.insertion(r, r.y_max, tr, "max", "y_max")
            return fe.hand_assembly(ins, hand, tr)

        Ls = [L0 + 0.5 * i for i in range(-8, 17) if L0 + 0.5 * i >= 2.0]
        ts = [round(t0 + 0.1 * i, 3) for i in range(-6, 7) if t0 + 0.1 * i >= 0.5 - EPS]
        cost = lambda L, t: abs(L - L0) / L0 + abs(t - t0) / t0
        best = {}
        for L in Ls:
            for t in ts:
                if (abs(L - L0) < EPS and abs(t - t0) < EPS) or not ok(L, t):
                    continue
                kind = "L" if abs(t - t0) < EPS else "t" if abs(L - L0) < EPS else "both"
                for k in (kind, "both") if kind != "both" else ("both",):
                    if k not in best or cost(L, t) < cost(*best[k]):
                        best[k] = (round(L, 3), round(t, 3))
        return best
