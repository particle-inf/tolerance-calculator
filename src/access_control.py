"""AccessControl — 권한별 접근 제어 (단위 기능, ④ 기준 데이터·관리).

하는 일
- 역할(열람자·설계자·기준 관리자)마다 할 수 있는 작업(조회·계산·프로젝트 수정·설정 변경)을 data/access_roles.json에서 읽는다.
- 사람별 역할은 로컬 파일 var/users.json에 둔다 (git 제외). 형식:
      {"users": {"김설계": "designer", "박관리": "standards_admin"}, "default_role": "viewer"}
  default_role: 목록에 없거나 이름을 넣지 않은 사람의 역할 (없으면 viewer).
- 사람별 역할 파일이 없으면 권한 확인을 하지 않는다 (모든 작업 허용). 혼자 쓰는 PC에서 지금처럼 쓸 수 있게 한다.
- 사용자 구분은 화면의 '작성자' 이름으로 한다. 비밀번호 인증이 아니므로 사내 PC에서 실수로 기준·설정을 바꾸는
  것을 막는 용도이고, 보안 경계로 쓰지 않는다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, Union

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ROLES_PATH = ROOT / "data" / "access_roles.json"


class AccessError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


class AccessControl:
    def __init__(self, roles: dict, users: Optional[dict] = None, users_origin: str = ""):
        self.roles = roles
        for code, r in roles["roles"].items():
            unknown = set(r["actions"]) - set(roles["actions"])
            if unknown:
                raise AccessError("bad_roles", f"역할 {code}에 없는 작업이 있습니다: {', '.join(sorted(unknown))}")
        self.users = users
        self.users_origin = users_origin
        if users is not None:
            bad = {n: r for n, r in users.get("users", {}).items() if r not in roles["roles"]}
            if bad:
                raise AccessError("bad_users", f"없는 역할을 가진 사람이 있습니다: {bad}")
            if users.get("default_role", "viewer") not in roles["roles"]:
                raise AccessError("bad_users", f"default_role이 없는 역할입니다: {users.get('default_role')}")

    @classmethod
    def load(cls, roles_path: Optional[Union[str, Path]] = None,
             users_path: Optional[Union[str, Path]] = None) -> "AccessControl":
        roles = json.loads(Path(roles_path or DEFAULT_ROLES_PATH).read_text(encoding="utf-8"))
        users = None
        if users_path is not None and Path(users_path).is_file():
            try:
                users = json.loads(Path(users_path).read_text(encoding="utf-8"))
            except json.JSONDecodeError as e:
                raise AccessError("bad_users", f"{users_path}: JSON 형식 오류 ({e.msg}, {e.lineno}행)") from None
        return cls(roles, users, str(users_path or ""))

    @property
    def enabled(self) -> bool:
        return self.users is not None

    def role_of(self, user: str) -> str:
        if not self.enabled:
            return max(self.roles["roles"], key=lambda r: len(self.roles["roles"][r]["actions"]))   # 모든 권한
        return self.users.get("users", {}).get(user.strip(), self.users.get("default_role", "viewer"))

    def describe(self, user: str) -> dict:
        role = self.role_of(user)
        r = self.roles["roles"][role]
        return {"enabled": self.enabled, "user": user, "role": role, "role_label": r["label"],
                "actions": r["actions"], "action_labels": {a: self.roles["actions"][a] for a in r["actions"]},
                "note": ("작성자 이름으로 역할을 정합니다 (비밀번호 인증 아님)." if self.enabled
                         else "사람별 역할 파일(var/users.json)이 없어 권한 확인을 하지 않습니다.")}

    def check(self, user: str, action: str) -> None:
        if action not in self.roles["actions"]:
            raise AccessError("unknown_action", f"없는 작업입니다: {action}")
        if not self.enabled:
            return
        role = self.role_of(user)
        r = self.roles["roles"][role]
        if action not in r["actions"]:
            who = user.strip() or "이름 없음"
            raise AccessError("FORBIDDEN", f"{who}({r['label']})은(는) '{self.roles['actions'][action].split(' (')[0]}' "
                                           "권한이 없습니다. 작성자 이름을 확인하거나 기준 관리자에게 역할을 요청하세요")
