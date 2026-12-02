"""UndercutCalculator — 압입형 결합의 걸림량 계산 (단위 기능, ② 계산 엔진).

훅을 단면이 일정한 외팔보로 보고, 알루미늄 훅은 압입 중 영구 변형되는 것을 전제로 한다.
영구 변형 자체는 불합격 사유가 아니다. 최대 걸림량은 허용 소성 변형률(뿌리 균열)에서,
최소 걸림량은 영구 변형 뒤 남는 잔류 걸림량이 요구 이탈력을 내는 조건에서 구한다.

    y_e    = σ_y · L² / (1.5 · E · t)                 탄성 한계 처짐 (계산의 기준점)
    y_r    = min(y, K_sb · y_e),  y_p = y − y_r,  y_eff = y_r
    y_max  = ε_p,allow · L² / (1.5 · t)               최대 걸림량 (주의: 탄성 식이라 균열 측으로 위험할 수 있음)
    y_ret  = 4 · L³ · F_req · (1 − μ·tanβ) / (b · t³ · E · (μ + tanβ)),  F_req = W_req · b
    y_req  = max(y_ret, y_min,std),  y_min = y_req
    잔류 걸림량 확보 가능: K_sb · y_e ≥ y_req
    공차 범위 조건:        y_max − y_min ≥ 2 · T_y        (RSS: 2 · T_y,RSS, 입력이 없으면 T_y와 같게 봄)

- W_req는 결합 길이 1 mm당 요구 이탈력(N/mm)이다. 폭 b의 훅이 내야 할 힘은 W_req·b이므로
  y_ret는 b와 무관하다.
- 재질 물성은 훅 두께 t로 재질표 구간을 골라 쓴다.
- 기준값은 StandardsLibrary에서만 읽고, 모든 값을 CalcTraceRecorder에 기록한다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from calc_trace_recorder import CalcTraceRecorder, num
from standards_library import StandardsLibrary

UNIT = "UndercutCalculator"
EPS = 1e-12


class UndercutError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class UndercutInput:
    alloy: str          # 합금·질별 (예: A6063-T5)
    L_mm: float         # 훅 길이
    t_mm: float         # 훅 두께
    b_mm: float = 1.0   # 훅 폭 (압출 방향 결합 길이). 기본 단위 길이 1 mm
    T_y_mm: float = 0.0  # 걸림량에 영향을 주는 치수 공차 누적 (표면처리 포함, 최악조건)
    T_y_rss_mm: float = None  # 같은 공차의 RSS 누적. 없으면 최악조건 값과 같게 본다
    alpha_deg: float = None   # 삽입면 각도. 없으면 기준 데이터의 템플릿 기본값 (결합부 치수에 넣은 값이 있으면 그 값)
    beta_deg: float = None    # 이탈면 각도. 위와 같음

    def validate(self) -> None:
        for name, v in (("훅 길이 L", self.L_mm), ("훅 두께 t", self.t_mm), ("훅 폭 b", self.b_mm)):
            if not (isinstance(v, (int, float)) and math.isfinite(v) and v > 0):
                raise UndercutError("bad_input", f"{name}는 0보다 큰 숫자여야 합니다: {v}")
        if not (isinstance(self.T_y_mm, (int, float)) and math.isfinite(self.T_y_mm) and self.T_y_mm >= 0):
            raise UndercutError("bad_input", f"공차 누적 T_y는 0 이상이어야 합니다: {self.T_y_mm}")
        if self.T_y_rss_mm is not None:
            r = self.T_y_rss_mm
            if not (isinstance(r, (int, float)) and math.isfinite(r) and r >= 0):
                raise UndercutError("bad_input", f"RSS 공차 누적 T_y,RSS는 0 이상이어야 합니다: {r}")
            if r > self.T_y_mm + 1e-12:
                raise UndercutError("bad_input",
                                    f"RSS 공차 누적({r})은 최악조건 공차 누적 T_y({self.T_y_mm})보다 클 수 없습니다")
        if not self.alloy or not str(self.alloy).strip():
            raise UndercutError("bad_input", "합금·질별을 넣어야 합니다")


@dataclass(frozen=True)
class UndercutResult:
    inp: UndercutInput
    material: dict          # E_MPa, sigma_y_MPa, sigma_u_MPa, elongation_pct
    material_sources: tuple
    E: float
    sigma_y: float
    sigma_u: float
    mu: float
    alpha_deg: float
    beta_deg: float
    y_e: float
    K_sb: float
    K_sb_ref: float
    y_eff_max: float        # 잔류 걸림량의 상한 K_sb·y_e
    y_eff_max_ref: float    # 참고 K_sb로 구한 상한
    eps_p_allow: float
    y_max: float
    W_req: float            # N/mm
    y_ret: float
    y_min_std: float
    y_req: float
    y_min: float
    retention_possible: bool
    range_ok: bool
    range_margin: float     # (y_max − y_min) − 2·T_y
    T_y_rss: float          # RSS 공차 누적 (입력이 없으면 T_y)
    range_ok_rss: bool      # y_max − y_min ≥ 2·T_y,RSS
    provisional: bool


class UndercutCalculator:
    def __init__(self, standards: StandardsLibrary):
        self.standards = standards

    def _param(self, value_id: str, key: str):
        sv = self.standards.get(value_id)
        return sv.get(key), f"{sv.id}: {sv.source}", sv.provisional

    def calculate(self, inp: UndercutInput, trace: CalcTraceRecorder) -> UndercutResult:
        inp.validate()
        L, t, b, T_y = inp.L_mm, inp.t_mm, inp.b_mm, inp.T_y_mm
        rec = trace.record

        mat = self.standards.material(inp.alloy, t)
        E, sy, su = mat.value["E_MPa"], mat.value["sigma_y_MPa"], mat.value["sigma_u_MPa"]
        msrc, mprov = tuple(mat.sources), mat.provisional
        rec(UNIT, "material", "재질 물성 (훅 두께 기준)", f"{inp.alloy}, t = {num(t)} mm 구간",
            f"E = {num(E)}, σ_y = {num(sy)}, σ_u = {num(su)}, A = {num(mat.value['elongation_pct'])} %",
            f"{inp.alloy} · {mat.used[0].id}", "", msrc, mprov)

        eps, eps_src, eps_prov = self._param("undercut.eps_p_allow", "ratio")
        k, k_src, k_prov = self._param("undercut.K_sb", "judgment")
        k_ref, _, _ = self._param("undercut.K_sb", "reference")
        W_req, w_src, w_prov = self._param("undercut.W_req", "N_per_mm")
        y_std, ystd_src, ystd_prov = self._param("undercut.y_min_std", "mm")
        f = self.standards.get("undercut.friction_angles")
        mu, alpha, beta = f.get("mu"), f.get("alpha_deg"), f.get("beta_deg")
        f_src, f_prov = f"{f.id}: {f.source}", f.provisional
        if inp.alpha_deg is not None or inp.beta_deg is not None:   # 결합부에 넣은 각도가 있으면 그 값 (μ는 기준 데이터)
            alpha = inp.alpha_deg if inp.alpha_deg is not None else alpha
            beta = inp.beta_deg if inp.beta_deg is not None else beta
            f_src = f"{f_src} · 각도 α {num(alpha)}°, β {num(beta)}°는 결합부 입력값"

        y_e = rec(UNIT, "y_e", "탄성 한계 처짐", "y_e = σ_y · L² / (1.5 · E · t)",
                  f"{num(sy)} × {num(L)}² / (1.5 × {num(E)} × {num(t)})",
                  sy * L ** 2 / (1.5 * E * t), "mm", msrc, mprov,
                  "이보다 크게 휘면 영구 변형이 생긴다. 판정 기준이 아니라 계산의 기준점")
        y_eff_max = rec(UNIT, "y_eff_max", "최대 잔류 걸림량 (판정용 K_sb)", "K_sb · y_e",
                        f"{num(k)} × {num(y_e)}", k * y_e, "mm", (k_src, *msrc), k_prov or mprov,
                        "영구 변형 뒤 남는 걸림량은 이 값을 넘지 못한다")
        y_eff_max_ref = rec(UNIT, "y_eff_max_ref", "최대 잔류 걸림량 (참고 K_sb)", "K_sb,ref · y_e",
                            f"{num(k_ref)} × {num(y_e)}", k_ref * y_e, "mm", (k_src, *msrc), k_prov or mprov,
                            "직사각형 단면 완전 소성 시 회복량 상한. 비교용")
        y_max = rec(UNIT, "y_max", "최대 걸림량 (훅 뿌리 균열 한계)", "y_max = ε_p,allow · L² / (1.5 · t)",
                    f"{num(eps)} × {num(L)}² / (1.5 × {num(t)})", eps * L ** 2 / (1.5 * t), "mm",
                    (eps_src,), eps_prov,
                    "주의: 곡률이 고르게 분포한다고 보는 탄성 식이다. 소성 변형이 뿌리에 몰리면 실제 뿌리 변형률이 더 커져 "
                    "균열 측으로 위험할 수 있으므로 압입 시험으로 확인한다")

        tb = math.tan(math.radians(beta))
        F_req = W_req * b
        rec(UNIT, "F_req", "요구 이탈력 (폭 b 전체)", "F_req = W_req · b", f"{num(W_req)} × {num(b)}",
            F_req, "N", (w_src,), w_prov)
        if 1 - mu * tb <= EPS:
            y_ret = rec(UNIT, "y_ret", "이탈력에서 구한 걸림량", "1 − μ·tanβ ≤ 0 (자기 잠김)",
                        f"1 − {num(mu)} × tan{num(beta)}° = {num(1 - mu * tb)}", 0.0, "mm", (f_src,), f_prov,
                        "이탈면이 자기 잠김 각도라 마찰만으로 빠지지 않는다. y_ret = 0")
        else:
            y_ret = rec(UNIT, "y_ret", "이탈력에서 구한 걸림량",
                        "y_ret = 4 · L³ · F_req · (1 − μ·tanβ) / (b · t³ · E · (μ + tanβ))",
                        f"4 × {num(L)}³ × {num(F_req)} × (1 − {num(mu)}·tan{num(beta)}°) / "
                        f"({num(b)} × {num(t)}³ × {num(E)} × ({num(mu)} + tan{num(beta)}°))",
                        4 * L ** 3 * F_req * (1 - mu * tb) / (b * t ** 3 * E * (mu + tb)), "mm",
                        (w_src, f_src, *msrc), w_prov or f_prov or mprov)
        y_req = rec(UNIT, "y_req", "요구 잔류 걸림량", "y_req = max(y_ret, y_min,std)",
                    f"max({num(y_ret)}, {num(y_std)})", max(y_ret, y_std), "mm", (ystd_src,), ystd_prov)
        y_min = rec(UNIT, "y_min", "최소 걸림량", "y_min = y_req", num(y_req), y_req, "mm", (ystd_src,), ystd_prov)
        retention = rec(UNIT, "retention_possible", "잔류 걸림량 확보 가능", "K_sb · y_e ≥ y_req",
                        f"{num(y_eff_max)} ≥ {num(y_req)}", y_eff_max + EPS >= y_req, "", (), False,
                        "아니면 걸림량을 키워도 이탈을 막지 못한다. 훅을 두껍게·짧게 하거나 항복강도가 높은 질별로")
        margin = (y_max - y_min) - 2 * T_y
        range_ok = rec(UNIT, "range_ok", "공차 범위 조건", "y_max − y_min ≥ 2 · T_y",
                       f"{num(y_max)} − {num(y_min)} = {num(y_max - y_min)} ≥ 2 × {num(T_y)} = {num(2 * T_y)}",
                       margin >= -EPS, "", (), False)

        T_rss = T_y if inp.T_y_rss_mm is None else inp.T_y_rss_mm
        range_ok_rss = rec(UNIT, "range_ok_rss", "공차 범위 조건 (RSS)", "y_max − y_min ≥ 2 · T_y,RSS",
                           f"{num(y_max)} − {num(y_min)} = {num(y_max - y_min)} ≥ 2 × {num(T_rss)} = {num(2 * T_rss)}",
                           (y_max - y_min) - 2 * T_rss >= -EPS, "", (), False,
                           "RSS 공차 누적을 넣지 않아 최악조건 값과 같게 봤다" if inp.T_y_rss_mm is None else
                           "공정이 공차 중앙에 있고 정규분포를 따른다는 가정")

        provisional = trace.provisional
        return UndercutResult(inp, dict(mat.value), msrc, E, sy, su, mu, alpha, beta, y_e, k, k_ref,
                              y_eff_max, y_eff_max_ref, eps, y_max, W_req, y_ret, y_std, y_req, y_min,
                              retention, range_ok, margin, T_rss, range_ok_rss, provisional)

    def deformation(self, r: UndercutResult, y: float, trace: CalcTraceRecorder, tag: str, label: str) -> dict:
        """걸림량 y만큼 휘었다가 돌아온 뒤의 잔류 걸림량·영구 변형량과 뿌리 변형률(탄성 식)."""
        L, t = r.inp.L_mm, r.inp.t_mm
        rec = trace.record
        y_r = rec(UNIT, f"y_eff_{tag}", f"잔류 걸림량 ({label})", "y_eff = y_r = min(y, K_sb · y_e)",
                  f"min({num(y)}, {num(r.y_eff_max)})", min(y, r.y_eff_max), "mm")
        y_p = rec(UNIT, f"y_p_{tag}", f"영구 변형량 ({label})", "y_p = y − y_r", f"{num(y)} − {num(y_r)}",
                  max(0.0, y - y_r), "mm", note="알루미늄 압입형 결합에서는 정상이다. 재조립하면 걸림량과 이탈력이 줄어든다")
        strain = rec(UNIT, f"strain_{tag}", f"뿌리 변형률 ({label}, 탄성 식)", "ε = 1.5 · t · y / L²",
                     f"1.5 × {num(t)} × {num(y)} / {num(L)}²", 1.5 * t * y / L ** 2 * 100, "%",
                     note="허용 소성 변형률과 비교한다. 실제로는 뿌리에 변형이 몰려 더 클 수 있다")
        return {"y": y, "y_eff": y_r, "y_p": y_p, "root_strain_pct": strain}
