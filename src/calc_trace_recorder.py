"""CalcTraceRecorder — 계산 기록 (단위 기능, ③ 결과·출력 계층).

하는 일
- 계산 엔진의 단위 기능이 값을 하나 구할 때마다 식, 대입값, 결과, 단위, 값의 출처를 기록한다.
- 화면의 계산식 패널(식 → 대입값 → 결과)과 보고서가 이 기록을 그대로 쓴다.

설계 원칙
- 계산은 하지 않는다. 받은 값을 그대로 보관한다.
- 표준 라이브러리만 쓴다.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Iterable


def num(x, digits: int = 4) -> str:
    """대입값 표시용 숫자. 정수는 그대로, 소수는 digits자리까지 쓰고 끝의 0은 지운다."""
    if isinstance(x, bool):
        return "예" if x else "아니오"
    if isinstance(x, int) or (isinstance(x, float) and math.isfinite(x) and x == int(x) and abs(x) < 1e15):
        return f"{int(x):,}" if abs(x) >= 10000 else str(int(x))
    if isinstance(x, float) and not math.isfinite(x):
        return "∞" if x > 0 else "-∞"
    text = f"{x:.{digits}f}".rstrip("0").rstrip(".")
    return text if text not in ("-0", "") else "0"


@dataclass(frozen=True)
class TraceEntry:
    unit: str            # 기록한 단위 기능 (예: UndercutCalculator)
    key: str             # 값의 고정 이름 (예: y_e)
    label: str           # 사람이 읽는 이름 (예: 탄성 한계 처짐)
    formula: str         # 식
    substituted: str     # 대입값을 넣은 식
    value: object        # 결과 (숫자·참거짓·문자열)
    uom: str = ""        # 단위 (mm, N/mm, MPa, %)
    sources: tuple = ()  # 쓴 기준값의 출처 문구
    provisional: bool = False  # 임시값이 하나라도 들어갔는지
    note: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["sources"] = list(self.sources)
        return d


@dataclass
class CalcTraceRecorder:
    entries: list = field(default_factory=list)

    def record(self, unit: str, key: str, label: str, formula: str, substituted: str, value,
               uom: str = "", sources: Iterable[str] = (), provisional: bool = False, note: str = ""):
        """기록하고 value를 그대로 돌려준다 (계산식 안에서 바로 쓸 수 있게)."""
        self.entries.append(TraceEntry(unit, key, label, formula, substituted, value, uom,
                                       tuple(sources), bool(provisional), note))
        return value

    def find(self, key: str) -> TraceEntry:
        """같은 key가 여러 번이면 마지막 기록."""
        for e in reversed(self.entries):
            if e.key == key:
                return e
        raise KeyError(f"계산 기록에 없는 값입니다: {key}")

    def keys(self) -> list:
        return [e.key for e in self.entries]

    def to_list(self) -> list:
        return [e.to_dict() for e in self.entries]

    @property
    def provisional(self) -> bool:
        return any(e.provisional for e in self.entries)
