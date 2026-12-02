"""ReportGenerator — 결합부 계산 보고서 (단위 기능, ③ 결과·출력).

하는 일
- 결합부 계산 결과(WebApp의 결합부 계산과 같은 결과)를 보고서 항목으로 정리한다. 계산은 다시 하지 않는다.
  · 입력값: 부품·재질, 표면처리, 치수(공칭·치수 종류·공차 등급·공차·최소~최대·출처, 사용자가 덮어쓴 값 표시)
  · 적용 기준과 판: 기준 데이터 파일의 제목·갱신일과 파일 지문(SHA-256 앞 12자리), 계산에 쓴 기준값 출처 목록
  · 계산식: 식 → 대입값 → 결과 (CalcTraceRecorder 기록 전체)
  · 계산 결과와 판정: 판정 등급·원인, 조건별 최악조건·RSS, 대표 수치, 기여도, 권장안
  · 주의 사항: 임시값 사용, 커밋 전 상태, 재조립 주의·y_max 균열 측 위험(압입형), RSS 가정, 결합 길이 미입력
  · 책임 한계 안내, 검토자·검토일 칸
- PDF는 화면(report.html)이 브라우저 인쇄(PDF로 저장)로 만든다. 표준 라이브러리만으로 한글 글꼴을 넣은
  PDF를 직접 만들면 보는 프로그램마다 글꼴이 달라지므로, 화면과 같은 글꼴로 찍히는 인쇄 방식을 쓴다.
"""

from __future__ import annotations

from datetime import datetime

DISCLAIMER = ("이 보고서의 계산은 설계 보조용이며 시작품 검증을 대체하지 않습니다. 공식 기반 1차 근사(유한요소해석 아님)이고, "
              "'임시값'으로 표시된 기준값은 규격 원문·사내 시험·업체 사양으로 확정되지 않은 값입니다. "
              "최종 판단은 검토자가 시험 압출·조립 결과와 함께 합니다.")
MODE_LABELS = {"worst_case_rss": "최악조건 + RSS 3등급 (합격·주의·불합격)", "worst_case_only": "최악조건 단독 (합격·불합격)"}
ORIGIN_LABELS = {"extrusion": "압출 공차표", "override": "사용자 덮어씀", "drawing": "도면 공차",
                 "general": "일반공차 (KS B ISO 2768-1)"}
KEY_LABELS = {
    "C_min_eff": ("최소 틈새 (보정 후)", "mm"), "lateral_max_eff": ("최대 좌우 흔들림", "mm"),
    "vertical_max_eff": ("최대 위아래 흔들림", "mm"), "overlap_min_eff": ("최소 겹침량 (한쪽)", "mm"),
    "delta_C": ("슬라이딩측 틈새 변동 폭 ΔC", "mm"), "T_y": ("걸림량 공차 누적 T_y", "mm"),
    "y_min": ("최소 걸림량 y_min", "mm"), "y_max": ("최대 걸림량 y_max", "mm"),
    "y_act_min": ("실제 최소 걸림량", "mm"), "y_act_max": ("실제 최대 걸림량", "mm"),
    "W_ins_per_mm": ("삽입력 (y_max)", "N/mm"),
}


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class ReportGenerator:
    def build(self, calc: dict, standards_meta: dict, project_state: dict, labels: dict = None) -> dict:
        """calc: 결합부 계산 결과, standards_meta: 적용 기준의 판, project_state: {current_version, dirty},
        labels: 항목 id → {label, symbol, unit} (치수 외 입력값 이름)."""
        labels = labels or {}
        tol_rows = [self._tol_row(t) for t in calc["tolerances"]]
        tol_ids = {t["fid"] for t in calc["tolerances"]}
        other = []
        for fid, v in calc["dimensions"].items():
            if fid in tol_ids:
                continue
            lab = labels.get(fid, {"label": fid, "symbol": "", "unit": ""})
            val = v.get("nominal", v.get("value"))
            text = ("예" if val else "아니오") if isinstance(val, bool) else f"{val}"
            other.append({"fid": fid, "label": lab["label"], "symbol": lab.get("symbol", ""),
                          "value": text, "unit": lab.get("unit", "") or ("mm" if "nominal" in v else "")})
        j = calc["judgment"]
        return {
            "title": "결합부 공차 계산 보고서",
            "generated_at": _now(),
            "project": {**calc["project"], **project_state},
            "joint": calc["joint"],
            "audit": calc.get("audit"),          # 계산 기록 번호 (다시 계산해 재현할 때 씀)
            "summary": {"grade": j["grade"], "grade_label": j["grade_label"], "causes": calc["causes"],
                        "mode": calc["mode"], "mode_label": MODE_LABELS.get(calc["mode"]["code"], calc["mode"]["code"])},
            "inputs": {
                "parts": [{"role": "슬롯 (A)" if role == "slot" else "결합 상대 (B)", "name": p["name"],
                           "material": p.get("alloy_code") or p.get("material") or "—"}
                          for role, p in calc["parts"].items()],
                "finishes": [self._finish_row(role, f) for role, f in (("슬롯 (A)", calc["finishes"]["slot"]),
                                                                       ("결합 상대 (B)", calc["finishes"]["mate"]))],
                "dimensions": tol_rows,
                "overridden": [r["label"] for r in tol_rows if r["overridden"]],
                "other": other,
            },
            "standards": {**standards_meta, "sources": self._sources(calc["trace"])},
            "conditions": [{"label": r["label"], "rule": r["rule"], "status": r["status"],
                            "status_label": r["status_label"], "detail": r.get("detail", ""), "cause": r["cause"]}
                           for r in j["conditions"]],
            "key_numbers": [{"key": k, "label": KEY_LABELS[k][0], "value": calc["current"][k], "unit": KEY_LABELS[k][1]}
                            for k in KEY_LABELS if k in calc.get("current", {})],
            "pairs": (calc["clearance"] or {}).get("pairs", []),
            "press": calc.get("press"),
            "contribution": calc.get("contribution"),
            "advice": calc.get("advice", []),
            "formulas": [{"unit": e["unit"], "label": e["label"], "formula": e["formula"],
                          "substituted": e["substituted"], "value": e["value"], "uom": e["uom"],
                          "provisional": e["provisional"], "note": e.get("note", "")} for e in calc["trace"]],
            "cautions": self._cautions(calc, project_state),
            "notes": calc.get("notes", []),
            "disclaimer": DISCLAIMER,
        }

    @staticmethod
    def _tol_row(t: dict) -> dict:
        return {"fid": t["fid"], "label": t["label"], "symbol": t["symbol"], "part": t["part"], "nominal": t["nominal"],
                "kind_label": t.get("kind_label", ""), "grade_label": t.get("grade_label", ""),
                "plus": t["plus"], "minus": t["minus"], "min": t["min"], "max": t["max"],
                "origin_label": ORIGIN_LABELS.get(t["origin"], t["origin"]),
                "overridden": t["origin"] == "override", "source": t["source"], "provisional": t["provisional"]}

    @staticmethod
    def _finish_row(role: str, f: dict) -> dict:
        if f["type"] == "none":
            text = "표면처리 없음"
        else:
            text = f"{f['type_label']} {f.get('grade_label') or ''} · 바깥면 {f['outer']['min_um']}~{f['outer']['max_um']} µm"
            if f.get("inner_separate"):
                text += f" · 채널 안쪽 {f['inner']['min_um']}~{f['inner']['max_um']} µm"
            text += f" · k = {f['k']}"
        return {"role": role, "text": text.replace("  ", " "), "provisional": f.get("provisional", False)}

    @staticmethod
    def _sources(trace: list) -> list:
        """계산에 쓴 기준값 출처 (중복 없이, 처음 쓰인 순서)."""
        seen, out = set(), []
        for e in trace:
            for s in e.get("sources", []):
                key = s.split(":")[0].strip()
                if s and key not in seen:
                    seen.add(key)
                    out.append({"source": s, "provisional": "임시값" in s})
        return out

    @staticmethod
    def _cautions(calc: dict, state: dict) -> list:
        out = []
        if calc.get("provisional"):
            out.append("확정되지 않은 임시값이 계산에 들어 있습니다. 기준값 출처 목록의 '임시값' 항목을 확정한 뒤 다시 계산하세요.")
        if state.get("dirty"):
            out.append(f"이 결합부는 커밋 전(임시 저장) 상태입니다. 마지막 버전은 v{state.get('current_version')}이며, "
                       "보고서는 저장된 최신 상태로 계산했습니다.")
        if calc.get("press") is not None:
            out.append("재조립 주의: 압입형 훅은 조립할 때 영구 변형되어 원래 모양으로 돌아오지 않습니다. 분해 후 다시 조립하면 "
                       "걸림량과 이탈력이 줄어듭니다.")
            out.append("y_max는 곡률이 훅 전체에 고르게 분포한다고 본 1차 근사입니다. 실제로는 변형이 뿌리에 몰려 뿌리 변형률이 "
                       "더 클 수 있으므로 사내 압입 시험으로 먼저 확인하세요.")
        form = (calc.get("clearance") or {}).get("form") or {}
        if form.get("missing_length"):
            out.append("결합 길이를 넣지 않아 진직도·비틀림 보정 없이 계산했습니다 (최소 틈새가 덜 보수적일 수 있음).")
        out.append("RSS 값은 공정이 공차 가운데에 있고 정규분포를 따른다는 가정의 참고값입니다. 판정 기본값은 최악조건입니다.")
        return out
