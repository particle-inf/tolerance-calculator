"""MaterialLookup — 합금 번호·질별로 재질 물성 조회 (단위 기능, ① 입력 화면).

하는 일
- 사용자가 넣은 합금 번호·질별 코드를 표준 형식으로 정리한다. 예: "a6063 t5", "6063-T5" → "A6063-T5"
- 재질표(StandardsLibrary)에서 두께 구간별 물성(E, σ_y, σ_u, 연신율)과 출처·임시값 여부를 돌려준다.
- 두께를 주면 그 두께에 맞는 구간의 물성을 고른다.

설계 원칙
- 물성 값은 StandardsLibrary에서만 읽는다(재질표에는 규격 최소값). 표준 라이브러리만 쓴다.
- 하드웨어 재질은 조회하지 않는다(하드웨어 강도 해석은 범위 밖, 재질 이름만 기록).
"""

from __future__ import annotations

import re
from typing import Optional

from standards_library import MATERIAL_KEYS, StandardsError, StandardsLibrary

CODE = re.compile(r"^\s*A?\s*(\d{4}[A-Z]?)\s*[-_ ]?\s*(T\d{1,2}|O|F|H\d{1,3})\s*$", re.I)


class MaterialError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


class MaterialLookup:
    def __init__(self, standards: StandardsLibrary):
        self.standards = standards

    def known(self) -> list:
        return sorted({self.standards.get(i).get("alloy_temper") for i in self.standards.ids()
                       if self.standards.get(i).category == "재질"})

    def normalize(self, code: str) -> str:
        m = CODE.match(code or "")
        if not m:
            raise MaterialError("bad_alloy_code",
                                f"합금 번호·질별 형식이 아닙니다: '{code}' (예: A6063-T5)")
        return f"A{m.group(1).upper()}-{m.group(2).upper()}"

    def lookup(self, code: str, thickness_mm: Optional[float] = None) -> dict:
        alloy = self.normalize(code)
        bands = sorted((self.standards.get(i) for i in self.standards.ids()
                        if self.standards.get(i).category == "재질"
                        and self.standards.get(i).get("alloy_temper") == alloy),
                       key=lambda v: v.get("thickness_upto_mm"))
        if not bands:
            raise MaterialError("unknown_material",
                                f"재질표에 없는 합금·질별입니다: {alloy} (등록된 재질: {', '.join(self.known()) or '없음'})")
        out = {
            "alloy": alloy,
            "input": code,
            "bands": [{"id": b.id, "thickness_over_mm": b.get("thickness_over_mm"),
                       "thickness_upto_mm": b.get("thickness_upto_mm"),
                       "value": {k: b.get(k) for k in MATERIAL_KEYS},
                       "provisional": b.provisional, "source": f"{b.id}: {b.source}"} for b in bands],
            "provisional": any(b.provisional for b in bands),
        }
        if thickness_mm is not None:
            try:
                look = self.standards.material(alloy, thickness_mm)
            except StandardsError as e:
                raise MaterialError(e.code, e.message) from None
            out["selected"] = {"thickness_mm": thickness_mm, "band": look.used[0].id, "value": look.value,
                               "provisional": look.provisional, "sources": look.sources}
        return out
