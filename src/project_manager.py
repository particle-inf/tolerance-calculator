"""ProjectManager — F1 프로젝트·결합부 관리 (단위 기능).

하는 일
- 프로젝트 생성·조회·이름 변경·삭제
- 프로젝트 안에 부품(슬롯 압출물, 슬라이딩 바, 하드웨어)과 결합부 등록·수정·삭제
- 프로젝트·부품·결합부 복사
- 버전 관리: 커밋(스냅숏), 버전 목록, 버전 조회, 버전 비교, 이전 버전 복원, 커밋 전 변경 요약,
  임시 저장한 변경 취소. 부품·결합부를 바꾸면 커밋 전까지 '임시 저장' 상태(dirty)로 남는다
- JSON 저장·불러오기, 폴더에 프로젝트별 파일로 저장·일괄 불러오기

설계 원칙
- 화면과 분리된 순수 로직이다. 표준 라이브러리만 쓴다.
- 결합 방식 이름은 정해진 용어를 따른다("스냅", "완전 압입형"은 쓰지 않는다).
- 이 모듈은 계산을 하지 않는다. 치수·공차·판정은 다른 단위 기능의 몫이다.
"""

from __future__ import annotations

import copy
import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional, Union

# 파일 이름으로 쓰는 프로젝트 id 형식 (경로 문자가 끼지 않게)
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# ---------------------------------------------------------------------------
# 용어와 허용 조합
# ---------------------------------------------------------------------------

PART_KINDS = {
    "slot_extrusion": "슬롯 압출물",
    "sliding_bar": "슬라이딩 바",
    "hardware": "하드웨어",
}

JOINT_TARGETS = {
    "sliding_bar": "슬라이딩 바",
    "hardware": "하드웨어",
}

JOINT_METHODS = {
    "sliding": "슬라이딩 결합",
    "one_side_press": "편측 압입형 결합",
    "two_side_press": "양측 압입형 결합",
    "hinge": "경첩 결합",
}

# 결합 대상별로 고를 수 있는 하위 결합 방식
ALLOWED_METHODS = {
    "sliding_bar": ("sliding", "one_side_press", "two_side_press"),
    "hardware": ("sliding", "hinge"),
}

# 압출물(알루미늄)인 부품 종류: 합금 번호가 필요하다
EXTRUSION_KINDS = ("slot_extrusion", "sliding_bar")


class ProjectError(Exception):
    """F1 검증 오류. code는 테스트와 화면에서 쓰는 고정 식별자다."""

    def __init__(self, code: str, message: str):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message


# ---------------------------------------------------------------------------
# 데이터 모델
# ---------------------------------------------------------------------------


@dataclass
class Part:
    id: str
    name: str
    kind: str                       # PART_KINDS 키
    alloy_code: Optional[str] = None  # 압출물만. 예: "A6063-T5"
    material: Optional[str] = None    # 하드웨어만. 예: "STS304"
    note: str = ""
    finish: dict = field(default_factory=dict)  # 표면처리 설정 (SurfaceFinishSetter가 검사·정리한 값, 없으면 {})


@dataclass
class Joint:
    id: str
    name: str
    slot_part_id: str               # 기준 부품: 항상 슬롯 압출물
    mate_part_id: str               # 결합 상대: 슬라이딩 바 또는 하드웨어
    target: str                     # JOINT_TARGETS 키
    method: str                     # JOINT_METHODS 키
    note: str = ""
    dimensions: dict = field(default_factory=dict)  # 결합 방식별 치수 (DimensionInput이 검사·정리한 값)


@dataclass
class Version:
    number: int
    created_at: str
    author: str
    note: str
    snapshot: dict                  # 커밋 시점의 parts·joints 전체


@dataclass
class Project:
    id: str
    name: str
    description: str
    created_at: str
    updated_at: str
    parts: dict = field(default_factory=dict)     # id → Part
    joints: dict = field(default_factory=dict)    # id → Joint
    versions: list = field(default_factory=list)  # Version 목록 (오래된 순)
    dirty: bool = False             # 마지막 커밋 이후 변경 여부

    @property
    def current_version(self) -> int:
        return self.versions[-1].number if self.versions else 0


# ---------------------------------------------------------------------------
# ProjectManager
# ---------------------------------------------------------------------------


def _default_id() -> str:
    return uuid.uuid4().hex[:12]


def _default_clock() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ProjectManager:
    """프로젝트·부품·결합부 관리와 버전 관리.

    id_factory, clock을 주입하면 테스트에서 결과를 고정할 수 있다.
    """

    def __init__(
        self,
        id_factory: Callable[[], str] = _default_id,
        clock: Callable[[], str] = _default_clock,
    ):
        self._projects: dict[str, Project] = {}
        self._new_id = id_factory
        self._now = clock

    # ----- 프로젝트 -------------------------------------------------------

    def create_project(self, name: str, description: str = "", author: str = "system") -> Project:
        name = self._require_text(name, "프로젝트 이름")
        if any(p.name == name for p in self._projects.values()):
            raise ProjectError("DUPLICATE_PROJECT_NAME", f"같은 이름의 프로젝트가 이미 있습니다: {name}")
        now = self._now()
        project = Project(id=self._new_id(), name=name, description=description,
                          created_at=now, updated_at=now)
        self._projects[project.id] = project
        # 빈 상태를 버전 1로 기록해 둔다
        self._commit(project, author=author, note="프로젝트 생성")
        return project

    def get_project(self, project_id: str) -> Project:
        try:
            return self._projects[project_id]
        except KeyError:
            raise ProjectError("PROJECT_NOT_FOUND", f"프로젝트가 없습니다: {project_id}") from None

    def list_projects(self) -> list[dict]:
        return [
            {
                "id": p.id,
                "name": p.name,
                "parts": len(p.parts),
                "joints": len(p.joints),
                "current_version": p.current_version,
                "uncommitted_changes": p.dirty,
                "updated_at": p.updated_at,
            }
            for p in sorted(self._projects.values(), key=lambda p: p.created_at)
        ]

    def rename_project(self, project_id: str, new_name: str) -> Project:
        project = self.get_project(project_id)
        new_name = self._require_text(new_name, "프로젝트 이름")
        if any(p.name == new_name and p.id != project_id for p in self._projects.values()):
            raise ProjectError("DUPLICATE_PROJECT_NAME", f"같은 이름의 프로젝트가 이미 있습니다: {new_name}")
        project.name = new_name
        # 이름은 버전 내용(부품·결합부)에 들어가지 않으므로 바로 반영하고 커밋 대상으로 만들지 않는다
        project.updated_at = self._now()
        return project

    def delete_project(self, project_id: str) -> None:
        self.get_project(project_id)
        del self._projects[project_id]

    def copy_project(self, project_id: str, new_name: str, author: str = "system") -> Project:
        """부품·결합부를 새 id로 복제한 새 프로젝트. 버전 이력은 새로 시작한다."""
        source = self.get_project(project_id)
        new_project = self.create_project(new_name, source.description, author=author)
        id_map: dict[str, str] = {}
        for part in source.parts.values():
            new_part = copy.deepcopy(part)
            new_part.id = self._new_id()
            id_map[part.id] = new_part.id
            new_project.parts[new_part.id] = new_part
        for joint in source.joints.values():
            new_joint = copy.deepcopy(joint)
            new_joint.id = self._new_id()
            new_joint.slot_part_id = id_map[joint.slot_part_id]
            new_joint.mate_part_id = id_map[joint.mate_part_id]
            new_project.joints[new_joint.id] = new_joint
        self._commit(new_project, author=author,
                     note=f"'{source.name}' v{source.current_version}에서 복사")
        return new_project

    # ----- 부품 -----------------------------------------------------------

    def add_part(self, project_id: str, name: str, kind: str,
                 alloy_code: Optional[str] = None, material: Optional[str] = None,
                 note: str = "", finish: Optional[dict] = None) -> Part:
        project = self.get_project(project_id)
        name = self._require_text(name, "부품 이름")
        self._check_unique_name(project.parts.values(), name, "DUPLICATE_PART_NAME", "부품")
        part = Part(id=self._new_id(), name=name, kind=kind,
                    alloy_code=alloy_code, material=material, note=note,
                    finish=copy.deepcopy(finish or {}))
        self._validate_part(part)
        project.parts[part.id] = part
        self._touch(project)
        return part

    def update_part(self, project_id: str, part_id: str, **changes) -> Part:
        project = self.get_project(project_id)
        part = self._get_part(project, part_id)
        candidate = copy.deepcopy(part)
        for key, value in changes.items():
            if key == "id" or not hasattr(candidate, key):
                raise ProjectError("INVALID_FIELD", f"바꿀 수 없는 항목입니다: {key}")
            setattr(candidate, key, value)
        if "name" in changes:
            candidate.name = self._require_text(candidate.name, "부품 이름")
            self._check_unique_name(project.parts.values(), candidate.name,
                                    "DUPLICATE_PART_NAME", "부품", exclude_id=part_id)
        self._validate_part(candidate)
        # 종류가 바뀌면 이 부품을 쓰는 결합부가 여전히 유효한지 확인
        if "kind" in changes:
            for joint in project.joints.values():
                if part_id in (joint.slot_part_id, joint.mate_part_id):
                    self._validate_joint(project, joint, override_part=candidate)
        project.parts[part_id] = candidate
        self._touch(project)
        return candidate

    def delete_part(self, project_id: str, part_id: str) -> None:
        project = self.get_project(project_id)
        self._get_part(project, part_id)
        users = [j.name for j in project.joints.values()
                 if part_id in (j.slot_part_id, j.mate_part_id)]
        if users:
            raise ProjectError("PART_IN_USE",
                               f"결합부에서 쓰는 부품은 삭제할 수 없습니다: {', '.join(users)}")
        del project.parts[part_id]
        self._touch(project)

    def copy_part(self, project_id: str, part_id: str, new_name: Optional[str] = None) -> Part:
        project = self.get_project(project_id)
        source = self._get_part(project, part_id)
        name = new_name or self._next_copy_name(project.parts.values(), source.name)
        return self.add_part(project_id, name, source.kind, source.alloy_code,
                             source.material, source.note, source.finish)

    # ----- 결합부 ---------------------------------------------------------

    def add_joint(self, project_id: str, name: str, slot_part_id: str, mate_part_id: str,
                  target: str, method: str, note: str = "", dimensions: Optional[dict] = None) -> Joint:
        project = self.get_project(project_id)
        name = self._require_text(name, "결합부 이름")
        self._check_unique_name(project.joints.values(), name, "DUPLICATE_JOINT_NAME", "결합부")
        joint = Joint(id=self._new_id(), name=name, slot_part_id=slot_part_id,
                      mate_part_id=mate_part_id, target=target, method=method, note=note,
                      dimensions=copy.deepcopy(dimensions or {}))
        self._validate_joint(project, joint)
        project.joints[joint.id] = joint
        self._touch(project)
        return joint

    def update_joint(self, project_id: str, joint_id: str, **changes) -> Joint:
        project = self.get_project(project_id)
        joint = self._get_joint(project, joint_id)
        candidate = copy.deepcopy(joint)
        for key, value in changes.items():
            if key == "id" or not hasattr(candidate, key):
                raise ProjectError("INVALID_FIELD", f"바꿀 수 없는 항목입니다: {key}")
            setattr(candidate, key, value)
        if "name" in changes:
            candidate.name = self._require_text(candidate.name, "결합부 이름")
            self._check_unique_name(project.joints.values(), candidate.name,
                                    "DUPLICATE_JOINT_NAME", "결합부", exclude_id=joint_id)
        self._validate_joint(project, candidate)
        project.joints[joint_id] = candidate
        self._touch(project)
        return candidate

    def delete_joint(self, project_id: str, joint_id: str) -> None:
        project = self.get_project(project_id)
        self._get_joint(project, joint_id)
        del project.joints[joint_id]
        self._touch(project)

    def copy_joint(self, project_id: str, joint_id: str, new_name: Optional[str] = None) -> Joint:
        project = self.get_project(project_id)
        source = self._get_joint(project, joint_id)
        name = new_name or self._next_copy_name(project.joints.values(), source.name)
        return self.add_joint(project_id, name, source.slot_part_id, source.mate_part_id,
                              source.target, source.method, source.note, source.dimensions)

    def available_methods(self, target: str) -> list[dict]:
        """결합 대상을 고르면 화면에 보여줄 하위 결합 방식 목록 (F2와 공유)."""
        if target not in ALLOWED_METHODS:
            raise ProjectError("INVALID_TARGET", f"알 수 없는 결합 대상입니다: {target}")
        return [{"code": m, "label": JOINT_METHODS[m]} for m in ALLOWED_METHODS[target]]

    # ----- 버전 관리 ------------------------------------------------------

    def commit(self, project_id: str, author: str, note: str = "") -> Version:
        project = self.get_project(project_id)
        if not project.dirty:
            raise ProjectError("NOTHING_TO_COMMIT", "마지막 버전 이후 바뀐 내용이 없습니다.")
        return self._commit(project, author=author, note=note)

    def list_versions(self, project_id: str) -> list[dict]:
        project = self.get_project(project_id)
        return [
            {
                "number": v.number,
                "created_at": v.created_at,
                "author": v.author,
                "note": v.note,
                "parts": len(v.snapshot["parts"]),
                "joints": len(v.snapshot["joints"]),
            }
            for v in project.versions
        ]

    def get_version(self, project_id: str, number: int) -> Version:
        project = self.get_project(project_id)
        for v in project.versions:
            if v.number == number:
                return v
        raise ProjectError("VERSION_NOT_FOUND", f"버전이 없습니다: v{number}")

    def diff_versions(self, project_id: str, from_number: int, to_number: int) -> dict:
        """두 버전 사이에 추가·삭제·변경된 부품과 결합부."""
        a = self.get_version(project_id, from_number).snapshot
        b = self.get_version(project_id, to_number).snapshot
        return {
            "parts": self._diff_items(a["parts"], b["parts"]),
            "joints": self._diff_items(a["joints"], b["joints"]),
        }

    def pending_changes(self, project_id: str) -> dict:
        """마지막 버전 이후 바뀐 부품·결합부 (커밋 전에 보여줄 요약)."""
        project = self.get_project(project_id)
        last = project.versions[-1].snapshot if project.versions else {"parts": {}, "joints": {}}
        current = {
            "parts": {pid: asdict(p) for pid, p in project.parts.items()},
            "joints": {jid: asdict(j) for jid, j in project.joints.items()},
        }
        return {
            "from_version": project.current_version,
            "dirty": project.dirty,
            "parts": self._diff_items(last["parts"], current["parts"]),
            "joints": self._diff_items(last["joints"], current["joints"]),
        }

    def discard_changes(self, project_id: str) -> Project:
        """임시 저장한(커밋 안 된) 변경을 버리고 마지막 버전 내용으로 되돌린다. 새 버전은 만들지 않는다."""
        project = self.get_project(project_id)
        if not project.dirty:
            raise ProjectError("NOTHING_TO_DISCARD", "마지막 버전 이후 바뀐 내용이 없습니다.")
        snapshot = project.versions[-1].snapshot
        project.parts = {pid: Part(**data) for pid, data in snapshot["parts"].items()}
        project.joints = {jid: Joint(**data) for jid, data in snapshot["joints"].items()}
        project.dirty = False
        project.updated_at = self._now()
        return project

    def restore_version(self, project_id: str, number: int, author: str) -> Version:
        """이전 버전 내용을 현재로 되돌리고, 그 결과를 새 버전으로 남긴다 (이력은 지우지 않음)."""
        project = self.get_project(project_id)
        snapshot = self.get_version(project_id, number).snapshot
        project.parts = {pid: Part(**data) for pid, data in snapshot["parts"].items()}
        project.joints = {jid: Joint(**data) for jid, data in snapshot["joints"].items()}
        project.dirty = True
        self._touch(project)
        return self._commit(project, author=author, note=f"v{number} 복원")

    # ----- 저장·불러오기 ---------------------------------------------------

    def export_json(self, project_id: str) -> str:
        project = self.get_project(project_id)
        return json.dumps(self._project_to_dict(project), ensure_ascii=False, indent=2)

    def import_json(self, text: str) -> Project:
        data = json.loads(text)
        if not isinstance(data, dict) or not SAFE_ID.match(str(data.get("id", ""))):
            raise ProjectError("INVALID_ID", "프로젝트 id가 없거나 형식이 맞지 않습니다 (영문·숫자·_·- 64자 이내).")
        if data.get("id") in self._projects:
            raise ProjectError("DUPLICATE_PROJECT_ID", f"같은 id의 프로젝트가 이미 있습니다: {data['id']}")
        if any(p.name == data.get("name") for p in self._projects.values()):
            raise ProjectError("DUPLICATE_PROJECT_NAME", f"같은 이름의 프로젝트가 이미 있습니다: {data.get('name')}")
        # 현재 상태와 모든 버전 스냅숏을 같은 규칙으로 검사한다.
        # 하나라도 틀리면 아무것도 등록하지 않는다 (나중에 복원할 때 실패하지 않도록).
        parts, joints = self._parse_state(data.get("parts"), data.get("joints"), "현재 상태", "INVALID_PROJECT_DATA")
        raw_versions = data.get("versions")
        if not isinstance(raw_versions, list) or not raw_versions:
            raise ProjectError("INVALID_VERSION_DATA", "버전 이력이 없습니다. 프로젝트에는 v1 이상이 있어야 합니다.")
        versions = []
        for i, raw in enumerate(raw_versions, 1):
            if not isinstance(raw, dict):
                raise ProjectError("INVALID_VERSION_DATA", f"버전 이력 {i}번째 항목의 형식이 맞지 않습니다.")
            try:
                v = Version(**raw)
            except TypeError as e:
                raise ProjectError("INVALID_VERSION_DATA", f"버전 이력 {i}번째 항목의 형식이 맞지 않습니다: {e}") from None
            if v.number != i:
                raise ProjectError("INVALID_VERSION_DATA",
                                   f"버전 번호는 v1부터 빠짐없이 이어져야 합니다: {i}번째 항목이 v{v.number}입니다.")
            snap = v.snapshot if isinstance(v.snapshot, dict) else {}
            self._parse_state(snap.get("parts"), snap.get("joints"), f"v{v.number} 스냅숏", "INVALID_VERSION_DATA")
            versions.append(v)
        project = Project(
            id=data["id"], name=data["name"], description=data.get("description", ""),
            created_at=data["created_at"], updated_at=data["updated_at"],
            parts=parts, joints=joints, versions=versions,
            dirty=bool(data.get("dirty", False)),
        )
        self._projects[project.id] = project
        return project

    def _parse_state(self, raw_parts, raw_joints, label: str, code: str) -> tuple[dict, dict]:
        """parts·joints 사전(파일 형식)을 객체로 바꾸며 검사한다. 문제가 있으면 code로 ProjectError."""
        if not isinstance(raw_parts, dict) or not isinstance(raw_joints, dict):
            raise ProjectError(code, f"{label}: 부품(parts)과 결합부(joints) 목록이 있어야 합니다.")
        holder = Project(id="check", name=label, description="", created_at="", updated_at="")
        try:
            for pid, raw in raw_parts.items():
                part = Part(**raw) if isinstance(raw, dict) else None
                if part is None or part.id != pid:
                    raise ProjectError(code, f"부품 항목의 형식 또는 id가 맞지 않습니다: {pid}")
                self._validate_part(part)
                holder.parts[pid] = part
            for jid, raw in raw_joints.items():
                joint = Joint(**raw) if isinstance(raw, dict) else None
                if joint is None or joint.id != jid:
                    raise ProjectError(code, f"결합부 항목의 형식 또는 id가 맞지 않습니다: {jid}")
                self._validate_joint(holder, joint)
                holder.joints[jid] = joint
        except TypeError as e:
            raise ProjectError(code, f"{label}: 항목 형식이 맞지 않습니다 ({e})") from None
        except ProjectError as e:
            if e.code == code:
                raise ProjectError(code, f"{label}: {e.message}") from None
            raise ProjectError(code, f"{label}: [{e.code}] {e.message}") from None
        return holder.parts, holder.joints

    # ----- 폴더 저장 (프로젝트마다 <id>.json 한 파일) ------------------------

    @staticmethod
    def _file_for(project_id: str, directory: Union[str, Path]) -> Path:
        if not SAFE_ID.match(project_id or ""):
            raise ProjectError("INVALID_ID", f"파일로 저장할 수 없는 프로젝트 id입니다: {project_id}")
        return Path(directory) / f"{project_id}.json"

    def save_project(self, project_id: str, directory: Union[str, Path]) -> Path:
        """프로젝트를 directory/<id>.json에 저장한다. 임시 파일에 쓴 뒤 바꿔 끼워 중간에 깨지지 않게 한다."""
        path = self._file_for(project_id, directory)
        text = self.export_json(project_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
        return path

    def delete_saved(self, project_id: str, directory: Union[str, Path]) -> None:
        path = self._file_for(project_id, directory)
        if path.exists():
            path.unlink()

    def load_directory(self, directory: Union[str, Path]) -> dict:
        """directory의 *.json을 모두 불러온다. 깨진 파일은 건너뛰고 errors에 남긴다."""
        loaded, errors = [], []
        d = Path(directory)
        if not d.is_dir():
            return {"loaded": loaded, "errors": errors}
        for path in sorted(d.glob("*.json")):
            try:
                project = self.import_json(path.read_text(encoding="utf-8"))
                loaded.append(project.id)
            except ProjectError as e:
                errors.append({"file": path.name, "code": e.code, "message": e.message})
            except (ValueError, KeyError, TypeError) as e:
                errors.append({"file": path.name, "code": "BAD_FILE", "message": f"읽을 수 없는 파일입니다: {e}"})
        return {"loaded": loaded, "errors": errors}

    # ----- 내부 도우미 -----------------------------------------------------

    def _commit(self, project: Project, author: str, note: str) -> Version:
        author = self._require_text(author, "작성자")
        version = Version(
            number=project.current_version + 1,
            created_at=self._now(),
            author=author,
            note=note,
            snapshot={
                "parts": {pid: asdict(p) for pid, p in project.parts.items()},
                "joints": {jid: asdict(j) for jid, j in project.joints.items()},
            },
        )
        project.versions.append(version)
        project.dirty = False
        return version

    def _touch(self, project: Project) -> None:
        project.updated_at = self._now()
        project.dirty = True

    @staticmethod
    def _require_text(value: Optional[str], label: str) -> str:
        if value is None or not str(value).strip():
            raise ProjectError("EMPTY_NAME", f"{label}을(를) 입력하세요.")
        return str(value).strip()

    @staticmethod
    def _check_unique_name(items, name, code, label, exclude_id=None) -> None:
        if any(i.name == name and i.id != exclude_id for i in items):
            raise ProjectError(code, f"같은 이름의 {label}이(가) 이미 있습니다: {name}")

    @staticmethod
    def _next_copy_name(items, base: str) -> str:
        names = {i.name for i in items}
        n = 1
        while True:
            candidate = f"{base} (복사)" if n == 1 else f"{base} (복사 {n})"
            if candidate not in names:
                return candidate
            n += 1

    @staticmethod
    def _get_part(project: Project, part_id: str) -> Part:
        try:
            return project.parts[part_id]
        except KeyError:
            raise ProjectError("PART_NOT_FOUND", f"부품이 없습니다: {part_id}") from None

    @staticmethod
    def _get_joint(project: Project, joint_id: str) -> Joint:
        try:
            return project.joints[joint_id]
        except KeyError:
            raise ProjectError("JOINT_NOT_FOUND", f"결합부가 없습니다: {joint_id}") from None

    @staticmethod
    def _validate_part(part: Part) -> None:
        if part.kind not in PART_KINDS:
            raise ProjectError("INVALID_PART_KIND", f"알 수 없는 부품 종류입니다: {part.kind}")
        if not isinstance(part.finish, dict):
            raise ProjectError("INVALID_FINISH", "표면처리 설정은 항목별 값의 묶음(JSON 객체)이어야 합니다.")
        if part.kind in EXTRUSION_KINDS:
            if not part.alloy_code or not str(part.alloy_code).strip():
                raise ProjectError("ALLOY_REQUIRED",
                                   f"압출물({PART_KINDS[part.kind]})은 합금 번호가 필요합니다. 예: A6063-T5")
            if part.material:
                raise ProjectError("MATERIAL_NOT_ALLOWED", "압출물에는 하드웨어 재질을 넣지 않습니다.")
        else:  # hardware
            if part.alloy_code:
                raise ProjectError("ALLOY_NOT_ALLOWED", "하드웨어에는 압출 합금 번호를 넣지 않습니다.")
            if not part.material or not str(part.material).strip():
                raise ProjectError("MATERIAL_REQUIRED", "하드웨어는 재질이 필요합니다. 예: STS304")

    def _validate_joint(self, project: Project, joint: Joint,
                        override_part: Optional[Part] = None) -> None:
        def part_of(pid: str) -> Part:
            if override_part is not None and override_part.id == pid:
                return override_part
            return self._get_part(project, pid)

        if joint.target not in JOINT_TARGETS:
            raise ProjectError("INVALID_TARGET", f"알 수 없는 결합 대상입니다: {joint.target}")
        if joint.method not in ALLOWED_METHODS[joint.target]:
            allowed = ", ".join(JOINT_METHODS[m] for m in ALLOWED_METHODS[joint.target])
            raise ProjectError(
                "INVALID_METHOD_FOR_TARGET",
                f"{JOINT_TARGETS[joint.target]}에는 {JOINT_METHODS.get(joint.method, joint.method)}을(를) "
                f"쓸 수 없습니다. 가능한 방식: {allowed}")
        if not isinstance(joint.dimensions, dict):
            raise ProjectError("INVALID_DIMENSIONS", "결합부 치수는 항목별 값의 묶음(JSON 객체)이어야 합니다.")
        if joint.slot_part_id == joint.mate_part_id:
            raise ProjectError("SAME_PART", "기준 부품과 결합 상대는 서로 다른 부품이어야 합니다.")
        slot = part_of(joint.slot_part_id)
        mate = part_of(joint.mate_part_id)
        if slot.kind != "slot_extrusion":
            raise ProjectError("SLOT_PART_KIND",
                               f"기준 부품은 슬롯 압출물이어야 합니다: {slot.name}({PART_KINDS[slot.kind]})")
        if mate.kind != joint.target:
            raise ProjectError(
                "MATE_KIND_MISMATCH",
                f"결합 대상이 {JOINT_TARGETS[joint.target]}이면 결합 상대도 "
                f"{PART_KINDS[joint.target]}여야 합니다: {mate.name}({PART_KINDS[mate.kind]})")

    @staticmethod
    def _diff_items(old: dict, new: dict) -> dict:
        added = [new[k]["name"] for k in new if k not in old]
        removed = [old[k]["name"] for k in old if k not in new]
        changed = []
        for k in new:
            if k in old and new[k] != old[k]:
                fields = sorted(f for f in new[k] if new[k][f] != old[k].get(f))
                changed.append({"name": new[k]["name"], "fields": fields})
        return {"added": added, "removed": removed, "changed": changed}

    @staticmethod
    def _project_to_dict(project: Project) -> dict:
        return {
            "id": project.id,
            "name": project.name,
            "description": project.description,
            "created_at": project.created_at,
            "updated_at": project.updated_at,
            "dirty": project.dirty,
            "parts": {pid: asdict(p) for pid, p in project.parts.items()},
            "joints": {jid: asdict(j) for jid, j in project.joints.items()},
            "versions": [asdict(v) for v in project.versions],
        }
