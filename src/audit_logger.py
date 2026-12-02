"""AuditLogger — 계산 이력 저장 (단위 기능, ④ 기준 데이터·관리).

하는 일
- 결합부 계산을 할 때마다 '무엇으로 계산했는지'를 남겨 과거 결과를 다시 만들 수 있게 한다.
  · 입력: 결합 대상·방식, 저장된 치수, 부품(이름·합금·재질·표면처리), 계산에 쓴 사용자 설정(판정 방식, 공칭 걸림량
    방식, 기본 압출 공차 등급, 기본 일반공차 등급)
  · 적용 기준의 판: 기준 데이터 파일 지문(SHA-256 앞 12자리)과 갱신일
  · 사용자(작성자 이름), 시각, 프로젝트 버전·임시 저장 여부, 계기(화면 계산 / 보고서)
  · 결과: 판정 등급·원인, 대표 수치
- 같은 결합부를 같은 입력·같은 기준으로 다시 계산하면 새 기록을 만들지 않고 이전 기록 번호를 돌려준다
  (화면이 다시 그려질 때마다 기록이 쌓이지 않게).
- 저장: 프로젝트마다 JSON Lines 파일 하나(<폴더>/<프로젝트 id>.jsonl). 폴더가 없으면 메모리에만 둔다(테스트).
  기록은 덧붙이기만 하고 고치거나 지우지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class AuditError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


def input_hash(inputs: dict, standards_files: list) -> str:
    """입력과 적용 기준 파일 지문으로 만든 지문. 같으면 같은 계산이다."""
    raw = json.dumps({"inputs": inputs, "standards": standards_files}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


class AuditLogger:
    def __init__(self, folder: Optional[Path] = None):
        self.folder = Path(folder) if folder is not None else None
        self._memory: dict = {}          # 프로젝트 id → 기록 목록 (폴더가 없을 때)
        self._lock = threading.Lock()

    # ------------------------------------------------------------ 저장
    def _path(self, pid: str) -> Path:
        if not _ID.match(pid):
            raise AuditError("bad_id", f"프로젝트 id 형식이 아닙니다: {pid}")
        return self.folder / f"{pid}.jsonl"

    def _load(self, pid: str) -> list:
        if self.folder is None:
            return list(self._memory.get(pid, []))
        p = self._path(pid)
        if not p.is_file():
            return []
        out = []
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue      # 깨진 줄은 건너뛴다 (덧붙이기 중 끊긴 경우)
        return out

    def record(self, pid: str, entry: dict) -> dict:
        """entry: joint{id,name,rule}, inputs, standards{files,updated}, user, project{...}, trigger, result.
        같은 결합부의 마지막 기록과 지문이 같으면 그 기록을 돌려준다 (new=False)."""
        h = input_hash(entry["inputs"], entry["standards"]["files"])
        with self._lock:
            records = self._load(pid)
            last = next((r for r in reversed(records) if r["joint"]["id"] == entry["joint"]["id"]), None)
            if last is not None and last["hash"] == h:
                return {"id": last["id"], "new": False}
            now = datetime.now().astimezone()
            rid = f"{now.strftime('%Y%m%d-%H%M%S')}-{len(records) + 1:04d}"
            rec = {"id": rid, "at": now.isoformat(timespec="seconds"), "hash": h, **entry}
            if self.folder is None:
                self._memory.setdefault(pid, []).append(rec)
            else:
                self.folder.mkdir(parents=True, exist_ok=True)
                with self._path(pid).open("a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            return {"id": rid, "new": True}

    # ------------------------------------------------------------ 조회
    def list(self, pid: str, jid: Optional[str] = None, limit: int = 200) -> list:
        """최근 기록부터. 목록에는 입력 전체 대신 요약만 준다."""
        recs = [r for r in self._load(pid) if jid is None or r["joint"]["id"] == jid]
        out = []
        for r in reversed(recs[-limit:] if limit else recs):
            out.append({"id": r["id"], "at": r["at"], "user": r.get("user", ""), "trigger": r.get("trigger", ""),
                        "joint": r["joint"], "project": r.get("project", {}),
                        "grade": r["result"]["grade"], "grade_label": r["result"]["grade_label"],
                        "causes": r["result"]["causes"], "standards_updated": r["standards"].get("updated", "")})
        return out

    def get(self, pid: str, rid: str) -> dict:
        for r in self._load(pid):
            if r["id"] == rid:
                return r
        raise AuditError("RECORD_NOT_FOUND", f"계산 기록이 없습니다: {rid}")
