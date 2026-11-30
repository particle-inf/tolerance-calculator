"""ForceEstimator — 삽입력과 이탈력 근사 (단위 기능, ② 계산 엔진).

삽입력: 탄성 구간에서는 처짐에 비례하지만, 영구 변형이 시작되면 훅 뿌리의 소성 모멘트가 상한이 된다.
손 조립 한계 검토에는 인장강도 σ_u로 구한 상한을 쓴다 (클수록 불리한 쪽).

    P     = min( b · t³ · E · y / (4 · L³),  σ_u · b · t² / (4 · L) )
    W_ins = P · (μ + tanα) / (1 − μ·tanα)        1 − μ·tanα ≤ 0 이면 자기 잠김(삽입 불가)

이탈력 근사: 조립 뒤 남은 잔류 걸림량 y_eff로 훅이 다시 휘어야 빠진다. 이탈 방지에는 작을수록 불리하므로
상한은 항복강도 σ_y로 구한 소성 모멘트를 쓴다 (보수적).

    P_out = min( b · t³ · E · y_eff / (4 · L³),  σ_y · b · t² / (4 · L) )
    W_out = P_out · (μ + tanβ) / (1 − μ·tanβ)    1 − μ·tanβ ≤ 0 이면 자기 잠김(마찰만으로 빠지지 않음)

힘은 폭 b 전체(N)와 결합 길이 1 mm당(N/mm)으로 함께 기록한다.
"""

from __future__ import annotations

import math

from calc_trace_recorder import CalcTraceRecorder, num
from undercut_calculator import UndercutResult

UNIT = "ForceEstimator"
EPS = 1e-12


class ForceEstimator:
    def insertion(self, r: UndercutResult, y: float, trace: CalcTraceRecorder, tag: str, label: str) -> dict:
        L, t, b = r.inp.L_mm, r.inp.t_mm, r.inp.b_mm
        E, su, mu = r.E, r.sigma_u, r.mu
        ta = math.tan(math.radians(r.alpha_deg))
        rec = trace.record
        p_el = rec(UNIT, f"P_el_{tag}", f"훅 반력, 탄성 ({label})", "b · t³ · E · y / (4 · L³)",
                   f"{num(b)} × {num(t)}³ × {num(E)} × {num(y)} / (4 × {num(L)}³)",
                   b * t ** 3 * E * y / (4 * L ** 3), "N", r.material_sources, r.provisional)
        p_cap = rec(UNIT, f"P_cap_{tag}", "훅 반력 상한, 소성 모멘트 (σ_u)", "σ_u · b · t² / (4 · L)",
                    f"{num(su)} × {num(b)} × {num(t)}² / (4 × {num(L)})", su * b * t ** 2 / (4 * L), "N",
                    r.material_sources, r.provisional)
        p = rec(UNIT, f"P_{tag}", f"훅 반력 ({label})", "P = min(탄성, 소성 상한)", f"min({num(p_el)}, {num(p_cap)})",
                min(p_el, p_cap), "N", note="영구 변형이 시작되면 상한에 머문다" if p_el > p_cap else "탄성 구간")
        if 1 - mu * ta <= EPS:
            rec(UNIT, f"W_ins_{tag}", f"삽입력 ({label})", "1 − μ·tanα ≤ 0 (자기 잠김)",
                f"1 − {num(mu)} × tan{num(r.alpha_deg)}° = {num(1 - mu * ta)}", math.inf, "N",
                note="삽입면 각도가 너무 커서 밀어 넣을 수 없다")
            return {"y": y, "P": p, "W_ins_N": math.inf, "W_ins_per_mm": math.inf, "self_locking": True,
                    "plastic_cap": p_el > p_cap}
        w = rec(UNIT, f"W_ins_{tag}", f"삽입력 ({label})", "W_ins = P · (μ + tanα) / (1 − μ·tanα)",
                f"{num(p)} × ({num(mu)} + tan{num(r.alpha_deg)}°) / (1 − {num(mu)}·tan{num(r.alpha_deg)}°)",
                p * (mu + ta) / (1 - mu * ta), "N")
        w_mm = rec(UNIT, f"W_ins_per_mm_{tag}", f"삽입력, 결합 길이 1 mm당 ({label})", "W_ins / b",
                   f"{num(w)} / {num(b)}", w / b, "N/mm")
        return {"y": y, "P": p, "W_ins_N": w, "W_ins_per_mm": w_mm, "self_locking": False, "plastic_cap": p_el > p_cap}

    def hand_assembly(self, insertion: dict, limit_per_mm: float, trace: CalcTraceRecorder,
                      source: str = "", provisional: bool = False) -> bool:
        """손 조립 가능: 최대 걸림량에서의 삽입력(1 mm당)이 손 조립 한계 이하인지."""
        w = insertion["W_ins_per_mm"]
        return trace.record(UNIT, "hand_ok", "손 조립 가능 (W_ins ≤ 손 조립 한계)", "W_ins ≤ 손 조립 한계 (1 mm당)",
                            f"{num(w)} ≤ {num(limit_per_mm)}", (not insertion["self_locking"]) and w <= limit_per_mm + EPS,
                            "", (source,) if source else (), provisional)

    def pullout(self, r: UndercutResult, y_eff: float, trace: CalcTraceRecorder, tag: str, label: str) -> dict:
        L, t, b = r.inp.L_mm, r.inp.t_mm, r.inp.b_mm
        E, sy, mu = r.E, r.sigma_y, r.mu
        tb = math.tan(math.radians(r.beta_deg))
        rec = trace.record
        p_el = b * t ** 3 * E * y_eff / (4 * L ** 3)
        p_cap = sy * b * t ** 2 / (4 * L)
        p = rec(UNIT, f"P_out_{tag}", f"이탈 시 훅 반력 ({label})",
                "P_out = min(b · t³ · E · y_eff / (4 · L³), σ_y · b · t² / (4 · L))",
                f"min({num(b)} × {num(t)}³ × {num(E)} × {num(y_eff)} / (4 × {num(L)}³), "
                f"{num(sy)} × {num(b)} × {num(t)}² / (4 × {num(L)}))",
                min(p_el, p_cap), "N", r.material_sources, r.provisional)
        if 1 - mu * tb <= EPS:
            rec(UNIT, f"W_out_{tag}", f"이탈력 ({label})", "1 − μ·tanβ ≤ 0 (자기 잠김)",
                f"1 − {num(mu)} × tan{num(r.beta_deg)}° = {num(1 - mu * tb)}", math.inf, "N",
                note="마찰만으로는 빠지지 않는다")
            return {"y_eff": y_eff, "W_out_N": math.inf, "W_out_per_mm": math.inf, "self_locking": True}
        w = rec(UNIT, f"W_out_{tag}", f"이탈력 ({label})", "W_out = P_out · (μ + tanβ) / (1 − μ·tanβ)",
                f"{num(p)} × ({num(mu)} + tan{num(r.beta_deg)}°) / (1 − {num(mu)}·tan{num(r.beta_deg)}°)",
                p * (mu + tb) / (1 - mu * tb), "N")
        w_mm = rec(UNIT, f"W_out_per_mm_{tag}", f"이탈력, 결합 길이 1 mm당 ({label})", "W_out / b",
                   f"{num(w)} / {num(b)}", w / b, "N/mm")
        return {"y_eff": y_eff, "W_out_N": w, "W_out_per_mm": w_mm, "self_locking": False}
