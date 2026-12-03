"""WebApp — 웹 화면과 JSON API를 제공하는 HTTP 서버 (단위 기능, ③ 결과·출력 계층).

하는 일
- web/ 폴더의 화면 파일(HTML·JS·CSS)을 제공한다.
- JSON API로 단위 기능을 호출하고 결과를 돌려준다. 계산·판정 로직은 넣지 않는다.

API
- 기준 데이터 (StandardsLibrary)
  GET  /api/standards                     기준값 목록, 출처, 임시값 여부, 화면용 선택지
  GET  /api/material?alloy=&t=            재질 물성 (t에 쉼표로 여러 두께: 단면 혼재 규칙)
  GET  /api/tolerance?d=&kind=&grade=     압출 공차 (kind: wall | open | closed, grade: standard(기본) | precision)
  GET  /api/glass?t=                      유리 두께 공차
- 걸림량 계산 (UndercutCalculator → UndercutNominal → ForceEstimator, 2단계)
  GET  /api/undercut?alloy=&L=&t=&b=&Ty=&method=   결과, 조건 충족 여부, 계산 기록(식·대입값·결과·출처)
  GET  /api/expected-results              검산용 기대값 (임시값 파일)
  GET  /api/settings   PATCH /api/settings            사용자 설정 (SettingsManager). 값에 null이면 기본값으로
- 프로젝트 (ProjectManager, F1)
  GET  /api/meta                          부품 종류·결합 대상·결합 방식 이름과 허용 조합
  GET  /api/projects                      목록          POST /api/projects            새 프로젝트
  POST /api/projects/import               JSON 가져오기
  GET  /api/projects/<id>                 상세          PATCH /api/projects/<id>      이름 변경
  DELETE /api/projects/<id>               삭제          POST /api/projects/<id>/copy  복사
  GET  /api/projects/<id>/export          JSON 파일 내려받기
  POST /api/projects/<id>/parts           부품 추가     PATCH·DELETE .../parts/<pid>, POST .../parts/<pid>/copy
  POST /api/projects/<id>/joints          결합부 추가   PATCH·DELETE .../joints/<jid>, POST .../joints/<jid>/copy
  GET  /api/projects/<id>/versions        버전 목록     GET .../versions/<n>  버전 내용
  GET  /api/projects/<id>/diff?from=&to=  버전 비교
  POST /api/projects/<id>/commit          커밋          POST .../restore      이전 버전 복원
  POST /api/projects/<id>/discard         임시 저장한 변경 취소 (마지막 버전으로, 새 버전 없음)
- 결합부 정의 (JointTypeSelector, DimensionInput, MaterialLookup, 4단계)
  GET  /api/joint-types                   결합 대상·대상별 결합 방식·치수 종류
  GET  /api/joint-template?target=&method=  방식별 입력 항목 (기본값·선택지는 기준 데이터에서)
  POST /api/dimensions/validate           치수 검사 결과 (오류·경고·정리된 값)
  GET  /api/material-lookup?code=&t=      합금 번호 정리와 재질 물성
  GET  /api/finish-options                표면처리 방식·표준 등급(두께 범위)·바깥 성장 비율 k
  GET  /api/whoami                        작성자 이름의 역할·할 수 있는 작업 (권한 확인이 꺼져 있으면 enabled=false)
  GET  /api/version                       서버 시작 시각과 그 뒤 바뀐 프로그램 파일 (바뀌었으면 모든 응답에 X-App-Stale: 1)
  POST /api/projects/<id>/joints/<jid>/clearance  틈새·겹침량 계산과 판정 (본문: mode, overrides, finish — 이번 계산에만)
  GET  /api/projects/<id>/joints/<jid>/report     결합부 계산 보고서 (저장된 상태로 계산, 화면에서 인쇄·PDF 저장)
  GET  /api/projects/<id>/audit?jid=        계산 이력 목록 (최근부터, 결합부로 거르기)
  GET  /api/projects/<id>/audit/<rid>       계산 기록 하나 (입력·설정·기준 판·결과)
  POST /api/projects/<id>/audit/<rid>/replay 기록된 입력·설정으로 다시 계산해 기록된 결과와 비교
  결합부 추가·수정(POST·PATCH .../joints)에 dimensions를 넣으면 검사 후 정리된 값만 저장한다.
  부품·결합부 저장은 '임시 저장'이다. 커밋·취소는 프로젝트 목록 화면에서 한다.

설계 원칙
- 요청 처리(WebApp.handle)는 서버 없이 호출할 수 있는 함수로 두어 단위 테스트한다.
- 바꾸는 요청(POST·PATCH·DELETE)은 JSON 본문만 받고, 다른 사이트에서 온 요청(Origin 불일치)은 거절한다.
- 프로젝트는 바뀔 때마다 projects_dir/<id>.json에 저장한다(기본 var/projects, git 제외).
- 표준 라이브러리만 쓴다. 기본 주소는 127.0.0.1이라 이 PC에서만 접속된다(도면·치수 외부 전송 금지).
- 접속 허용 목록: 다른 컴퓨터는 --allow에 적은 IP 주소·대역만 들어올 수 있다. --allow가 없으면 --host 0.0.0.0으로
  열어도 이 PC(서버를 켠 컴퓨터)에서만 쓸 수 있고, 네트워크 전체에 열려면 --allow all을 일부러 적어야 한다.
  IP로 구분하므로 실수·우연한 접속을 막는 용도이며 비밀번호 인증은 아니다.

실행:  PYTHONPATH=src python -m web_app [--host 127.0.0.1] [--port 8000] [--projects-dir var/projects]
       다른 컴퓨터 허용: --host 0.0.0.0 --allow 192.168.0.100[,192.168.0.61 | 192.168.0.0/24 | all]
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import math
import re
import socket
import sys
import time
import traceback
from dataclasses import asdict, dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qs, urlsplit

from calc_trace_recorder import CalcTraceRecorder
from clearance_calculator import ClearanceCalculator, ClearanceError
from contribution_analyzer import ContributionAnalyzer
from coupled_side_linker import CoupledSideLinker, CouplingError
from design_advisor import DesignAdvisor
from report_generator import ReportGenerator
from audit_logger import AuditError, AuditLogger
from access_control import AccessControl, AccessError
from form_error_corrector import FormErrorCorrector, FormErrorError
from dimension_input import DimensionInput
from force_estimator import ForceEstimator
from joint_type_selector import JointTypeSelector, SelectorError
from judgment_engine import JudgmentEngine, JudgmentError
from material_lookup import MaterialError, MaterialLookup
from project_manager import (ALLOWED_METHODS, EXTRUSION_KINDS, JOINT_METHODS, JOINT_TARGETS, PART_KINDS,
                             ProjectError, ProjectManager)
from settings_manager import SettingsError, SettingsManager
from standards_library import DIMENSION_KINDS, EXTRUSION_GRADES, GENERAL_CLASSES, StandardsError, StandardsLibrary
from surface_finish_setter import FinishError, SurfaceFinishSetter
from tolerance_assigner import ToleranceAssigner, ToleranceError
from undercut_calculator import UndercutCalculator, UndercutError, UndercutInput
from undercut_nominal import NominalError, UndercutNominal

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
STALE_HEADER = "X-App-Stale"   # 서버가 시작된 뒤 프로그램 파일이 바뀌었으면 "1" (화면이 다시 시작 안내를 띄움)


def _action_of(method: str, path: str) -> str:
    """요청이 어떤 작업인지 (AccessControl이 역할별로 허용 여부를 정한다)."""
    if method in ("GET", "HEAD") or path == "/api/dimensions/validate":
        return "read"
    if path == "/api/settings":
        return "change_settings"
    if path.endswith("/clearance") or path.endswith("/replay"):
        return "calculate"
    return "edit_project"


def _user_of(headers: Optional[dict]) -> str:
    """머리글 X-Author (화면이 encodeURIComponent로 보냄)에서 작성자 이름."""
    from urllib.parse import unquote
    for k, v in (headers or {}).items():
        if str(k).lower() == "x-author":
            return unquote(str(v)).strip()[:80]
    return ""


def _now_iso() -> str:
    from datetime import datetime
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _default_code_paths() -> list:
    """서버가 시작할 때 읽어 두는 파일 (계산 코드와 기준·규칙 데이터). 화면 파일(web/)은 매번 새로 읽으므로 제외."""
    return sorted((ROOT / "src").glob("*.py")) + sorted((ROOT / "data").glob("*.json"))


def _code_signature(paths: list) -> dict:
    """파일별 수정 시각 (없어진 파일은 None)."""
    sig = {}
    for p in paths:
        try:
            sig[str(p)] = p.stat().st_mtime_ns
        except OSError:
            sig[str(p)] = None
    return sig
PROJECTS_DIR = ROOT / "var" / "projects"
SETTINGS_PATH = ROOT / "var" / "settings.json"
USERS_PATH = ROOT / "var" / "users.json"      # 사람별 역할 (로컬 전용). 없으면 권한 확인을 하지 않는다
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
MAX_BODY = 2 * 1024 * 1024  # 요청 본문 상한 (바이트)

DIMENSION_KIND_LABELS = {"wall": "벽두께", "open": "개방 치수", "closed": "폐쇄 치수"}

METHOD_HINTS = {
    "sliding": "길이 방향으로 미끄러지며 결합",
    "one_side_press": "한쪽은 슬라이딩, 다른 쪽은 손으로 눌러 압입 · 유리 고정",
    "two_side_press": "양쪽 모두 손으로 눌러 압입",
    "hinge": "슬롯에 경첩 삽입부가 결합",
}

# 확장자별 응답 형식. 목록에 없는 파일은 내려주지 않는다.
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}

MUTATING = ("POST", "PATCH", "DELETE")

# 걸림량 계산 화면이 판정에 쓰는 규칙 (압입측 조건만 있는 양측 압입형 결합)
UNDERCUT_RULE = "sliding_bar/two_side_press"
CLEARANCE_RULES = ("sliding_bar/sliding", "hardware/sliding", "hardware/hinge",
                   "sliding_bar/one_side_press", "sliding_bar/two_side_press")   # 결합부 계산을 지원하는 결합 방식
ONE_SIDE_RULE = "sliding_bar/one_side_press"       # 슬라이딩측 + 압입측을 함께 계산 (CoupledSideLinker)
TWO_SIDE_RULE = "sliding_bar/two_side_press"       # 압입측만 (슬라이딩측 틈새 없음)


@dataclass
class Response:
    status: int
    content_type: str
    body: bytes
    headers: dict = field(default_factory=dict)

    def json(self):
        """테스트용: JSON 본문을 객체로."""
        return json.loads(self.body.decode("utf-8"))


@dataclass
class Request:
    method: str
    path: str
    query: dict
    body: object          # JSON 본문 (없으면 {})
    params: dict          # 경로에서 꺼낸 값 (<id> 등)
    user: str = ""        # 작성자 이름 (머리글 X-Author, URL 인코딩). 계산 이력·권한에 쓴다


class ApiError(Exception):
    """요청 오류. code는 화면과 테스트에서 쓰는 고정 식별자다. details에는 항목별 오류 목록 등을 담는다."""

    def __init__(self, status: int, code: str, message: str, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def _json_response(status: int, data) -> Response:
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return Response(status, "application/json; charset=utf-8", body, {"Cache-Control": "no-store"})


def parse_allow(text: Optional[str]) -> list:
    """--allow 값: 쉼표로 나눈 IP 주소·대역(예: 192.168.0.100, 192.168.0.0/24) 또는 all.
    없거나 비면 [] (다른 컴퓨터는 모두 거절). 형식이 틀리면 ValueError."""
    if text is None or not str(text).strip():
        return []
    items = [t.strip() for t in str(text).split(",") if t.strip()]
    if any(t.lower() == "all" for t in items):
        if len(items) > 1:
            raise ValueError("'all'은 다른 주소와 함께 쓸 수 없습니다")
        return ["all"]
    nets = []
    for t in items:
        try:
            nets.append(ipaddress.ip_network(t, strict=False))
        except ValueError:
            raise ValueError(f"IP 주소 형식이 아닙니다: {t}") from None
    return nets


def own_addresses() -> set:
    """서버를 켠 이 컴퓨터의 IP 주소들 (이 PC에서 자기 네트워크 주소로 접속해도 허용하기 위해)."""
    out = set()
    try:
        name = socket.gethostname()
        for info in socket.getaddrinfo(name, None):
            out.add(info[4][0].split("%")[0])
    except OSError:
        pass
    return out


def _client_ip(text: str):
    """접속한 컴퓨터의 주소 문자열 → ip_address (IPv4가 IPv6 형식으로 온 경우 IPv4로). 형식이 틀리면 None."""
    try:
        ip = ipaddress.ip_address(str(text).split("%")[0])
    except ValueError:
        return None
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip


def _forbidden_client(client: str) -> Response:
    page = (f"<!doctype html><html lang='ko'><meta charset='utf-8'><title>접속이 허용되지 않음</title>"
            f"<body style='font-family:sans-serif;padding:32px;line-height:1.6'><h1>접속이 허용되지 않은 컴퓨터입니다</h1>"
            f"<p>이 컴퓨터({client})는 공차 계산기의 접속 허용 목록에 없습니다.</p>"
            f"<p>서버를 켠 사람에게 이 주소를 알려 주고, 서버를 <code>--allow {client}</code>를 붙여 다시 시작해 달라고 요청하세요.</p>"
            f"</body></html>")
    return Response(403, "text/html; charset=utf-8", page.encode("utf-8"))


def _error(status: int, code: str, message: str, details=None) -> Response:
    err = {"code": code, "message": message}
    if details is not None:
        err["details"] = details
    return _json_response(status, {"error": err})


def _project_error_status(code: str) -> int:
    if code.endswith("_NOT_FOUND"):
        return 404
    if code.startswith("DUPLICATE_"):
        return 409
    return 400


def _param(query: dict, name: str) -> str:
    values = query.get(name)
    if not values or not values[0].strip():
        raise ApiError(400, "missing_param", f"'{name}' 값을 넣어야 합니다")
    return values[0].strip()


def _number(text: str, name: str) -> float:
    try:
        x = float(text)
    except (TypeError, ValueError):
        raise ApiError(400, "bad_param", f"'{name}'은 숫자여야 합니다: {text}") from None
    if not math.isfinite(x):
        raise ApiError(400, "bad_param", f"'{name}'은 유한한 숫자여야 합니다: {text}")
    return x


def _integer(value, name: str) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        raise ApiError(400, "bad_param", f"'{name}'은 정수여야 합니다: {value}") from None


def _field(body: dict, name: str, required: bool = True, default=None):
    """본문에서 문자열 항목 하나. 빈 값 검사는 ProjectManager가 한다."""
    if name not in body or body[name] is None:
        if required:
            raise ApiError(400, "missing_field", f"'{name}' 항목을 넣어야 합니다")
        return default
    value = body[name]
    if not isinstance(value, str):
        raise ApiError(400, "bad_field", f"'{name}'은 문자열이어야 합니다")
    return value


def _finite(obj):
    """JSON에 쓸 수 없는 무한대·NaN을 None으로 바꾼다 (자기 잠김 등은 별도 표시로 알린다)."""
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, dict):
        return {k: _finite(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_finite(v) for v in obj]
    return obj


def _lookup_json(lookup) -> dict:
    return {
        "value": lookup.value,
        "provisional": lookup.provisional,
        "used": [v.id for v in lookup.used],
        "sources": lookup.sources,
    }


def _apply_changes(values: dict, overrides: dict, changes: list) -> tuple:
    """권장안 변경 항목을 치수 값과 시험 덮어쓰기에 적용한 사본. nominal: 공칭, grade: 공차 등급, tol: ± 공차."""
    v = {k: dict(x) for k, x in values.items()}
    o = dict(overrides)
    for c in changes:
        fid = c["fid"]
        entry = v.setdefault(fid, {})
        if c["what"] == "nominal":
            entry["nominal"] = c["to"]
        elif c["what"] == "grade":
            entry.pop("tol_plus", None)
            entry.pop("tol_minus", None)
            entry["grade"] = c["to"]
            o.pop(fid, None)
        elif c["what"] == "tol":
            entry["tol_plus"] = entry["tol_minus"] = c["to"]
            entry.pop("general_tolerance", None)
            o.pop(fid, None)
    return v, o


def _key_numbers(c: dict) -> dict:
    """적용 전후 비교에 쓰는 대표 수치."""
    out = {"grade": c["judgment"].grade}
    r, p = c["clearance"], c["press"]
    if r is not None:
        out["C_min_eff"] = min(x.C_min_eff for x in r.pairs.values())
        out["lateral_max_eff"] = r.lateral["max_eff"]
        if r.vertical:
            out["vertical_max_eff"] = r.vertical["max_eff"]
        out["overlap_min_eff"] = r.overlap["min_eff"]
    if p is not None:
        out["T_y"] = p["stack"]["T_y"]
        out["y_min"], out["y_max"] = p["values"]["y_min"], p["values"]["y_max"]
        out["y_act_min"], out["y_act_max"] = p["undercut"]["y_act_min"], p["undercut"]["y_act_max"]
        out["W_ins_per_mm"] = p["insertion"]["W_ins_per_mm"]
        if p.get("sliding"):
            out["delta_C"] = p["sliding"]["delta_C"]
    return out


class WebApp:
    """요청 하나를 받아 Response를 돌려준다. 서버(HTTPServer)와 분리되어 있다."""

    def __init__(self, standards: Optional[StandardsLibrary] = None, web_dir: Path = WEB_DIR,
                 projects: Optional[ProjectManager] = None, projects_dir: Optional[Path] = None,
                 error_log: Optional[Callable[[str], None]] = None, settings_path: Optional[Path] = None,
                 code_paths: Optional[list] = None, users_path: Optional[Path] = None,
                 allow: Optional[list] = None, own: Optional[set] = None):
        # 예상하지 못한 오류의 자세한 내용(traceback)을 남길 곳. 기본은 서버 창(stderr).
        self.error_log = error_log if error_log is not None else (lambda text: print(text, file=sys.stderr))
        # 서버 버전 확인: 시작할 때의 프로그램 파일 수정 시각을 기억해 두고, 바뀌면 응답에 표시한다
        self._code_paths = [Path(p) for p in (code_paths if code_paths is not None else _default_code_paths())]
        self._code_sig = _code_signature(self._code_paths)
        self._started_at = _now_iso()
        self._stale_checked, self._stale_cache = 0.0, []
        self.standards = standards if standards is not None else StandardsLibrary.load()
        self.settings = SettingsManager(self.standards, settings_path)
        self.judgment = JudgmentEngine.load()
        self.selector = JointTypeSelector.load(self.standards)
        self.dimension_input = DimensionInput(self.selector)
        self.material_lookup = MaterialLookup(self.standards)
        self.finish_setter = SurfaceFinishSetter(self.standards)
        self.tolerance_assigner = ToleranceAssigner(self.standards, self.selector)
        self.clearance = ClearanceCalculator(self.standards)
        self.form_error = FormErrorCorrector(self.standards)
        self.coupler = CoupledSideLinker(self.standards)
        self.web_dir = Path(web_dir).resolve()
        self.projects = projects if projects is not None else ProjectManager()
        self.projects_dir = Path(projects_dir) if projects_dir is not None else None
        # 권한: 역할 정의는 data/access_roles.json, 사람별 역할은 users_path (없으면 권한 확인을 하지 않음)
        self.access = AccessControl.load(users_path=users_path)
        # 접속 허용 목록 (parse_allow 결과). 비면 이 PC만, ["all"]이면 모두. 이 PC 자신은 언제나 허용
        self.allow = list(allow) if allow is not None else []
        self.own = set(own) if own is not None else own_addresses()
        self._refused = set()
        # 계산 이력: 프로젝트 폴더 옆 audit 폴더 (기본 var/audit, git 제외). 폴더가 없으면 메모리에만
        self.audit = AuditLogger(self.projects_dir.parent / "audit" if self.projects_dir is not None else None)
        self.load_report = {"loaded": [], "errors": []}
        if self.projects_dir is not None:
            self.load_report = self.projects.load_directory(self.projects_dir)

        P = r"(?P<pid>[A-Za-z0-9_-]+)"
        self.routes: list[tuple[str, re.Pattern, Callable[[Request], object]]] = []
        for method, pattern, fn in [
            ("GET", "/api/standards", self.api_standards),
            ("GET", "/api/material", self.api_material),
            ("GET", "/api/tolerance", self.api_tolerance),
            ("GET", "/api/glass", self.api_glass),
            ("GET", "/api/expected-results", self.api_expected_results),
            ("GET", "/api/settings", self.api_settings),
            ("PATCH", "/api/settings", self.api_update_settings),
            ("GET", "/api/undercut", self.api_undercut),
            ("GET", "/api/judgment-rules", self.api_judgment_rules),
            ("GET", "/api/meta", self.api_meta),
            ("GET", "/api/joint-types", self.api_joint_types),
            ("GET", "/api/joint-template", self.api_joint_template),
            ("POST", "/api/dimensions/validate", self.api_validate_dimensions),
            ("GET", "/api/material-lookup", self.api_material_lookup),
            ("GET", "/api/finish-options", self.api_finish_options),
            ("GET", "/api/version", self.api_server_version),
            ("GET", "/api/whoami", self.api_whoami),
            ("GET", "/api/projects", self.api_list_projects),
            ("POST", "/api/projects", self.api_create_project),
            ("POST", "/api/projects/import", self.api_import_project),
            ("GET", f"/api/projects/{P}", self.api_get_project),
            ("PATCH", f"/api/projects/{P}", self.api_rename_project),
            ("DELETE", f"/api/projects/{P}", self.api_delete_project),
            ("POST", f"/api/projects/{P}/copy", self.api_copy_project),
            ("GET", f"/api/projects/{P}/export", self.api_export_project),
            ("POST", f"/api/projects/{P}/parts", self.api_add_part),
            ("PATCH", f"/api/projects/{P}/parts/(?P<item>[A-Za-z0-9_-]+)", self.api_update_part),
            ("DELETE", f"/api/projects/{P}/parts/(?P<item>[A-Za-z0-9_-]+)", self.api_delete_part),
            ("POST", f"/api/projects/{P}/parts/(?P<item>[A-Za-z0-9_-]+)/copy", self.api_copy_part),
            ("POST", f"/api/projects/{P}/joints", self.api_add_joint),
            ("PATCH", f"/api/projects/{P}/joints/(?P<item>[A-Za-z0-9_-]+)", self.api_update_joint),
            ("DELETE", f"/api/projects/{P}/joints/(?P<item>[A-Za-z0-9_-]+)", self.api_delete_joint),
            ("POST", f"/api/projects/{P}/joints/(?P<item>[A-Za-z0-9_-]+)/copy", self.api_copy_joint),
            ("POST", f"/api/projects/{P}/joints/(?P<item>[A-Za-z0-9_-]+)/clearance", self.api_clearance),
            ("GET", f"/api/projects/{P}/joints/(?P<item>[A-Za-z0-9_-]+)/report", self.api_report),
            ("GET", f"/api/projects/{P}/audit", self.api_audit_list),
            ("GET", f"/api/projects/{P}/audit/(?P<rid>[A-Za-z0-9_-]+)", self.api_audit_get),
            ("POST", f"/api/projects/{P}/audit/(?P<rid>[A-Za-z0-9_-]+)/replay", self.api_audit_replay),
            ("GET", f"/api/projects/{P}/versions", self.api_versions),
            ("GET", f"/api/projects/{P}/versions/(?P<n>[0-9]+)", self.api_version),
            ("GET", f"/api/projects/{P}/diff", self.api_diff),
            ("POST", f"/api/projects/{P}/commit", self.api_commit),
            ("POST", f"/api/projects/{P}/discard", self.api_discard),
            ("POST", f"/api/projects/{P}/restore", self.api_restore),
        ]:
            self.routes.append((method, re.compile(f"^{pattern}$"), fn))

    # ------------------------------------------------------------ 진입점
    def client_allowed(self, client: Optional[str]) -> bool:
        """접속한 컴퓨터를 들여보낼지. 이 PC(루프백·자기 주소)는 언제나, 그 밖은 허용 목록에 있을 때만.
        client가 None이면(서버 없이 직접 부른 경우) 허용한다."""
        if client is None:
            return True
        ip = _client_ip(client)
        if ip is None:
            return False
        if ip.is_loopback or str(ip) in self.own:
            return True
        if self.allow == ["all"]:
            return True
        return any(ip.version == n.version and ip in n for n in self.allow)

    def handle(self, method: str, target: str, body: bytes = b"", headers: Optional[dict] = None,
               client: Optional[str] = None) -> Response:
        """요청 하나를 처리한다. 예상하지 못한 오류도 연결을 끊지 않고 500 JSON으로 돌려준다.
        서버가 시작된 뒤 프로그램 파일이 바뀌었으면 응답 머리글 X-App-Stale: 1을 붙인다.
        client: 접속한 컴퓨터의 IP 주소. 허용 목록에 없으면 403 안내 화면을 돌려준다."""
        if not self.client_allowed(client):
            if client not in self._refused:
                self._refused.add(client)
                self.error_log(f"접속 거절: {client} (허용하려면 서버를 --allow {client}로 다시 시작)")
            return _forbidden_client(str(client))
        try:
            res = self._handle(method, target, body, headers)
        except Exception as e:  # noqa: BLE001 — 마지막 안전망
            self.error_log(f"{method} {target} 처리 중 예상하지 못한 오류:\n{traceback.format_exc()}")
            res = _error(500, "internal_error",
                         f"서버에서 예상하지 못한 오류가 났습니다 ({type(e).__name__}). "
                         "입력을 확인하고 다시 시도하세요. 계속되면 서버 창의 오류 내용을 알려 주세요.")
        if self.changed_files():
            res.headers = {**res.headers, STALE_HEADER: "1"}
        return res

    def changed_files(self) -> list:
        """서버가 시작된 뒤 바뀐(또는 생기거나 없어진) 프로그램 파일 이름. 파일 확인은 1초에 한 번만 한다."""
        now = time.monotonic()
        if now - self._stale_checked >= 1.0:
            current = _code_signature(self._code_paths)
            self._stale_cache = sorted(Path(k).name for k, v in current.items() if self._code_sig.get(k) != v)
            self._stale_checked = now
        return self._stale_cache

    def api_whoami(self, req: Request) -> dict:
        """지금 작성자 이름의 역할과 할 수 있는 작업 (권한 확인이 꺼져 있으면 enabled = false)."""
        return self.access.describe(req.user)

    def api_server_version(self, req: Request) -> dict:
        """서버 버전 확인: 시작 시각과, 그 뒤 바뀐 프로그램 파일 (있으면 다시 시작해야 한다)."""
        changed = self.changed_files()
        return {"started_at": self._started_at, "stale": bool(changed), "changed_files": changed,
                "restart_hint": '서버 창에서 Ctrl+C로 멈춘 뒤 다시 시작: $env:PYTHONPATH="src"; python -m web_app'}

    def _handle(self, method: str, target: str, body: bytes, headers: Optional[dict]) -> Response:
        headers = {k.lower(): v for k, v in (headers or {}).items()}
        parts = urlsplit(target)
        path = parts.path
        if not path.startswith("/api/"):
            if method not in ("GET", "HEAD"):
                return _error(405, "method_not_allowed", f"지원하지 않는 요청 방식입니다: {method}")
            return self._static(path)

        matched_path = False
        for route_method, pattern, fn in self.routes:
            m = pattern.match(path)
            if not m:
                continue
            matched_path = True
            if route_method != method and not (method == "HEAD" and route_method == "GET"):
                continue
            try:
                req = Request(method, path, parse_qs(parts.query, keep_blank_values=True),
                              self._read_body(method, body, headers), m.groupdict(), _user_of(headers))
                self.access.check(req.user, _action_of(method, path))
                result = fn(req)
                if isinstance(result, Response):
                    return result
                return _json_response(201 if method == "POST" and fn in self._creating else 200, result)
            except ApiError as e:
                return _error(e.status, e.code, e.message, e.details)
            except AccessError as e:
                return _error(403 if e.code == "FORBIDDEN" else 400, e.code, e.message)
            except StandardsError as e:
                return _error(400, e.code, e.message)
            except ProjectError as e:
                return _error(_project_error_status(e.code), e.code, e.message)
            except (SettingsError, UndercutError, NominalError, JudgmentError, SelectorError, MaterialError,
                    FinishError, ToleranceError, ClearanceError, FormErrorError, CouplingError) as e:
                return _error(400, e.code, e.message)
        if matched_path:
            return _error(405, "method_not_allowed", f"이 주소에서 지원하지 않는 요청 방식입니다: {method}")
        return _error(404, "not_found", f"없는 API입니다: {path}")

    @property
    def _creating(self):
        return (self.api_create_project, self.api_import_project, self.api_copy_project,
                self.api_add_part, self.api_copy_part, self.api_add_joint, self.api_copy_joint,
                self.api_commit, self.api_restore)

    def _read_body(self, method: str, body: bytes, headers: dict):
        if method not in MUTATING:
            return {}
        origin = headers.get("origin")
        host = headers.get("host")
        if origin and host and origin not in (f"http://{host}", f"https://{host}"):
            raise ApiError(403, "forbidden_origin", "다른 사이트에서 보낸 요청은 받지 않습니다")
        if not body:
            return {}
        ctype = headers.get("content-type", "application/json")
        if not ctype.split(";")[0].strip().lower() == "application/json":
            raise ApiError(415, "unsupported_media_type", "요청 본문은 JSON(application/json)이어야 합니다")
        if len(body) > MAX_BODY:
            raise ApiError(413, "body_too_large", "요청 본문이 너무 큽니다")
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "bad_json", "요청 본문이 올바른 JSON이 아닙니다") from None
        if not isinstance(data, dict):
            raise ApiError(400, "bad_json", "요청 본문은 JSON 객체여야 합니다")
        return data

    # ------------------------------------------------------------ 화면 파일
    def _static(self, path: str) -> Response:
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        target = (self.web_dir / rel).resolve()
        if not target.is_relative_to(self.web_dir) or not target.is_file():
            return Response(404, "text/plain; charset=utf-8", "찾을 수 없는 페이지입니다".encode("utf-8"))
        ctype = STATIC_TYPES.get(target.suffix.lower())
        if ctype is None:
            return Response(404, "text/plain; charset=utf-8", "제공하지 않는 파일 형식입니다".encode("utf-8"))
        return Response(200, ctype, target.read_bytes(), {"Cache-Control": "no-cache"})

    # ------------------------------------------------------------ 기준 데이터 API
    def api_standards(self, req: Request) -> dict:
        lib = self.standards
        values = []
        for i in lib.ids():
            v = lib.get(i)
            values.append({
                "id": v.id, "category": v.category, "item": v.item, "display": v.display,
                "value": v.value, "provisional": v.provisional, "source": v.source,
                "basis": v.basis, "confirm_by": v.confirm_by,
            })
        materials = sorted({v["value"]["alloy_temper"] for v in values if v["category"] == "재질"})
        glass = sorted(lib.get(i).value["thickness_mm"] for i in lib.ids("glass."))
        return {
            "summary": {"total": len(values), "provisional": len(lib.provisional_ids())},
            "values": values,
            "options": {
                "materials": materials,
                "glass_thicknesses_mm": glass,
                "dimension_kinds": [{"code": k, "label": DIMENSION_KIND_LABELS[k]} for k in DIMENSION_KINDS],
                "extrusion_grades": lib.extrusion_grades(),
            },
        }

    def api_material(self, req: Request) -> dict:
        alloy = _param(req.query, "alloy")
        ts = [_number(x.strip(), "t") for x in _param(req.query, "t").split(",") if x.strip()]
        if len(ts) == 1:
            lookup = self.standards.material(alloy, ts[0])
        else:
            lookup = self.standards.material_for_section(alloy, ts)
        out = {"alloy": alloy, "thicknesses_mm": ts, **_lookup_json(lookup)}
        if len(lookup.used) > 1:
            out["rule"] = "단면에 두께 구간이 섞여 항목마다 가장 낮은 값을 적용했습니다"
        return out

    def api_tolerance(self, req: Request) -> dict:
        d = _number(_param(req.query, "d"), "d")
        kind = _param(req.query, "kind")
        grade = (req.query.get("grade") or ["standard"])[0].strip() or "standard"
        lookup = self.standards.extrusion_tolerance(d, kind, grade)
        return {"dimension_mm": d, "kind": kind, "kind_label": DIMENSION_KIND_LABELS.get(kind, kind),
                "grade": grade, "grade_label": EXTRUSION_GRADES[grade], **_lookup_json(lookup)}

    def api_glass(self, req: Request) -> dict:
        t = _number(_param(req.query, "t"), "t")
        return {"thickness_mm": t, **_lookup_json(self.standards.glass_tolerance(t))}

    # ------------------------------------------------------------ 설정·검산 기대값
    def api_expected_results(self, req: Request) -> dict:
        return self.standards.expected_results()

    def api_settings(self, req: Request) -> dict:
        return {"settings": self.settings.describe(), "load_error": self.settings.load_error}

    def api_update_settings(self, req: Request) -> dict:
        if not req.body:
            raise ApiError(400, "missing_field", "바꿀 설정을 넣어야 합니다")
        for key, value in req.body.items():
            if value is None:
                self.settings.reset(key)
            else:
                self.settings.set(key, value)
        return self.api_settings(req)

    def _setting_choice(self, key: str, chosen_values) -> dict:
        """이번 계산에서 고른 값이 있으면 그것을, 없으면 저장된 설정(사용자 설정 또는 기본값)을 쓴다.
        origin: selected(이번 계산) / user(사용자 설정) / default(기본값) — 화면에 짧게 보여 줄 출처 구분."""
        chosen = (chosen_values or [""])[0].strip()
        if chosen:
            return {"code": chosen, "source": "이번 계산에서 선택", "origin": "selected", "provisional": False,
                    "default": self.settings.get(key)}
        source = self.settings.source(key)
        user = source == "사용자 설정"
        return {"code": self.settings.get(key), "source": source, "origin": "user" if user else "default",
                "provisional": False if user else self.settings.default(key)[2], "default": self.settings.get(key)}

    def api_judgment_rules(self, req: Request) -> dict:
        return self.judgment.rules

    # ------------------------------------------------------------ 걸림량 계산 (2단계) + 판정 (3단계)
    def api_undercut(self, req: Request) -> dict:
        """UndercutCalculator → UndercutNominal → ForceEstimator 를 차례로 호출하고 결과와 계산 기록을 돌려준다."""
        q = req.query
        alloy = _param(q, "alloy")
        L = _number(_param(q, "L"), "L")
        t = _number(_param(q, "t"), "t")
        b = _number(q["b"][0], "b") if q.get("b") and q["b"][0].strip() else 1.0
        T_y = _number(_param(q, "Ty"), "Ty")
        T_y_rss = _number(q["Ty_rss"][0], "Ty_rss") if q.get("Ty_rss") and q["Ty_rss"][0].strip() else None
        method = self._setting_choice("nominal_undercut_method", q.get("method"))
        mode = self._setting_choice("judgment_mode", q.get("mode"))

        tr = CalcTraceRecorder()
        calc = UndercutCalculator(self.standards)
        r = calc.calculate(UndercutInput(alloy, L, t, b, T_y, T_y_rss), tr)
        n = UndercutNominal().decide(r, method["code"], tr, method["source"])
        deform = {m: calc.deformation(r, y, tr, f"nom_{m}", f"공칭 {m}")
                  for m, y in (("A", n.nominal_A), ("B", n.nominal_B))}
        high = calc.deformation(r, n.y_high, tr, "high", "적용 공칭의 최악조건 최대")
        low = calc.deformation(r, max(n.y_low, 0.0), tr, "low", "적용 공칭의 최악조건 최소")
        fe = ForceEstimator()
        ins = fe.insertion(r, r.y_max, tr, "max", "최대 걸림량 y_max")
        ins_high = fe.insertion(r, n.y_high, tr, "high", "적용 공칭의 최악조건 최대")
        hand = self.standards.get("undercut.hand_assembly_limit")
        hand_ok = fe.hand_assembly(ins, hand.get("N_per_mm"), tr, f"{hand.id}: {hand.source}", hand.provisional)
        pull = fe.pullout(r, low["y_eff"], tr, "low", "최악조건 최소 걸림량의 잔류")

        # 압입측 조건을 양측 압입형 결합 규칙으로 판정한다 (편측 압입형은 슬라이딩측과 함께 7단계에서)
        results = {
            "retention_possible": {"worst": r.retention_possible, "detail": tr.find("retention_possible").substituted},
            "range_ok": {"worst": r.range_ok, "rss": r.range_ok_rss,
                         "detail": f"최악조건 {tr.find('range_ok').substituted} / RSS {tr.find('range_ok_rss').substituted}"},
            "hand_ok": {"worst": hand_ok, "detail": tr.find("hand_ok").substituted},
        }
        judgment = self.judgment.judge(UNDERCUT_RULE, results, mode["code"], tr, mode["source"])
        exp = self.standards.expected_results()
        a = exp["assumptions"]
        ref_alloy = self.standards.get(a["material"]).get("alloy_temper")
        expected = next((c for c in exp["cases"]
                         if alloy == ref_alloy and math.isclose(c["L_mm"], L) and math.isclose(c["t_mm"], t)
                         and math.isclose(b, a["b_mm"]) and math.isclose(T_y, a["T_y_mm"])), None)
        return _finite({
            "input": {"alloy": alloy, "L_mm": L, "t_mm": t, "b_mm": b, "T_y_mm": T_y, "T_y_rss_mm": r.T_y_rss,
                      "T_y_rss_given": T_y_rss is not None},
            "material": r.material,
            "method": method,
            "mode": mode,
            "values": {
                "y_e": r.y_e, "K_sb": r.K_sb, "K_sb_ref": r.K_sb_ref, "y_eff_max": r.y_eff_max,
                "y_eff_max_ref": r.y_eff_max_ref, "eps_p_allow": r.eps_p_allow, "y_max": r.y_max,
                "W_req": r.W_req, "y_ret": r.y_ret, "y_min_std": r.y_min_std, "y_req": r.y_req, "y_min": r.y_min,
                "range_margin": r.range_margin, "hand_limit": hand.get("N_per_mm"),
            },
            "nominal": {"method": n.method, "A": n.nominal_A, "B": n.nominal_B, "applied": n.applied,
                        "other": n.other, "y_low": n.y_low, "y_high": n.y_high, "within": n.within},
            "deformation": {"A": deform["A"], "B": deform["B"], "high": high, "low": low},
            "insertion": ins, "insertion_high": ins_high, "pullout": pull,
            "judgment": judgment.to_dict(),
            "causes": list(judgment.causes),
            "provisional": tr.provisional,
            "expected": expected,
            "trace": tr.to_list(),
        })

    # ------------------------------------------------------------ 프로젝트 API (F1)
    def _save(self, project_id: str) -> None:
        if self.projects_dir is not None:
            self.projects.save_project(project_id, self.projects_dir)

    def _project_json(self, project_id: str) -> dict:
        pm = self.projects
        p = pm.get_project(project_id)
        users = {pid: [] for pid in p.parts}
        for j in p.joints.values():
            users.setdefault(j.slot_part_id, []).append(j.name)
            users.setdefault(j.mate_part_id, []).append(j.name)
        return {
            "id": p.id, "name": p.name, "description": p.description,
            "created_at": p.created_at, "updated_at": p.updated_at,
            "current_version": p.current_version, "dirty": p.dirty,
            "parts": [{**asdict(part), "kind_label": PART_KINDS[part.kind], "used_by": users.get(pid, [])}
                      for pid, part in p.parts.items()],
            "joints": [{**asdict(j), "target_label": JOINT_TARGETS[j.target],
                        "method_label": JOINT_METHODS[j.method],
                        "slot_part_name": p.parts[j.slot_part_id].name,
                        "mate_part_name": p.parts[j.mate_part_id].name,
                        "dimensions_status": self._dimensions_status(j)}
                       for j in p.joints.values()],
            "pending": pm.pending_changes(project_id),
        }

    def _dimensions_status(self, joint) -> str:
        if not joint.dimensions:
            return "missing"
        return "ok" if self.dimension_input.validate(joint.target, joint.method, joint.dimensions).ok else "invalid"

    # ------------------------------------------------------------ 결합부 정의 (4단계)
    def api_joint_types(self, req: Request) -> dict:
        return {"targets": self.selector.targets(),
                "methods": {t["code"]: self.selector.methods(t["code"]) for t in self.selector.targets()},
                "dim_kinds": self.selector.dim_kinds(),
                "extrusion_grades": self.standards.extrusion_grades(),
                "default_grade": self._grade_setting()}

    def _choice(self, key: str, fixed: Optional[dict] = None) -> dict:
        """설정 값. fixed에 있으면 그 값(계산 이력을 다시 계산할 때 기록된 설정)을 쓴다."""
        if fixed and key in fixed:
            return {"code": fixed[key], "source": "계산 기록에 남은 설정", "origin": "recorded", "provisional": False,
                    "default": self.settings.get(key)}
        return self._setting_choice(key, None)

    def _grade_setting(self) -> dict:
        """설정의 기본 압출 공차 등급 (코드·이름·출처·임시값 여부). 등급을 지정하지 않은 압출 치수에 쓴다."""
        g = self._setting_choice("extrusion_tolerance_grade", None)
        return {**g, "label": EXTRUSION_GRADES[g["code"]]}

    def api_joint_template(self, req: Request) -> dict:
        return self.selector.template(_param(req.query, "target"), _param(req.query, "method"))

    def api_validate_dimensions(self, req: Request) -> dict:
        target, method = _field(req.body, "target"), _field(req.body, "method")
        dims = req.body.get("dimensions", {})
        if not isinstance(dims, dict):
            raise ApiError(400, "bad_field", "'dimensions'는 JSON 객체여야 합니다")
        return self.dimension_input.validate(target, method, dims).to_dict()

    def api_material_lookup(self, req: Request) -> dict:
        code = _param(req.query, "code")
        t = (req.query.get("t") or [""])[0].strip()
        return self.material_lookup.lookup(code, _number(t, "t") if t else None)

    # ------------------------------------------------------------ 슬라이딩 틈새 (5단계)
    def api_finish_options(self, req: Request) -> dict:
        return self.finish_setter.options()

    def api_clearance(self, req: Request) -> dict:
        """결합부 하나의 틈새·겹침량 계산과 판정.

        ToleranceAssigner → SurfaceFinishSetter → FormErrorCorrector(슬라이딩만) → CoatingCorrector·ClearanceCalculator
        → JudgmentEngine 순서로 호출한다.
        본문(모두 선택): mode, overrides {항목 id: {tol_plus, tol_minus} | {grade} | null}, finish {slot: 설정, mate: 설정}.
        공차 등급이 없는 압출 치수는 설정의 기본 압출 공차 등급으로 공차표를 조회한다.
        overrides·finish는 저장하지 않고 이번 계산에만 쓴다 (저장은 결합부·부품 수정 API로).
        """
        return self._joint_calc(req.params["pid"], req.params["item"], req.body or {}, req.user)

    def api_report(self, req: Request) -> dict:
        """결합부 계산 보고서 (저장된 치수·표면처리로 계산. 시험 덮어쓰기는 쓰지 않는다).
        ?mode=: 결합부 계산 화면에서 고른 판정 방식 (없으면 저장된 설정). 화면과 보고서의 등급이 같아야 한다."""
        mode = _param(req.query, "mode") if req.query.get("mode") and req.query["mode"][0].strip() else None
        payload = self._joint_calc(req.params["pid"], req.params["item"], {"mode": mode} if mode else {},
                                   req.user, trigger="report")
        project = self.projects.get_project(req.params["pid"])
        joint = project.joints[req.params["item"]]
        tpl = self.selector.template(joint.target, joint.method)
        labels = {f"{s['name']}.{f['key']}": {"label": f["label"], "symbol": f.get("symbol", ""), "unit": f.get("unit", "")}
                  for s in tpl["sections"] for f in s["fields"]}
        tm = self.standards.get("report.tight_margin")
        tight = {"ratio": float(tm.get("ratio")), "min_mm": float(tm.get("min_mm")), "source": f"{tm.id}: {tm.source}",
                 "provisional": tm.provisional, "display": tm.display}
        return _finite(ReportGenerator().build(payload, self._standards_meta(),
                                               {"current_version": project.current_version, "dirty": project.dirty},
                                               labels, tight))

    def _standards_meta(self) -> dict:
        """보고서에 남길 적용 기준의 판(갱신일·파일 지문). 같은 지문이면 같은 기준으로 계산한 것이다."""
        import hashlib
        files = [("기준값·임시값", Path(self.standards.origin)), ("판정 규칙", ROOT / "data" / "judgment_rules.json"),
                 ("결합 형상 템플릿", ROOT / "data" / "joint_templates.json")]
        out = []
        for label, p in files:
            try:
                digest = hashlib.sha256(p.read_bytes()).hexdigest()[:12]
            except OSError:
                digest = "(읽지 못함)"
            out.append({"label": label, "file": p.name, "sha256_12": digest})
        return {"title": self.standards.meta().get("title", ""), "updated": self.standards.meta().get("updated", ""),
                "files": out, "provisional_count": len(self.standards.provisional_ids())}

    def _joint_calc(self, pid: str, jid: str, body: dict, user: str = "", trigger: str = "calc") -> dict:
        """결합부 하나의 계산 결과 (화면·보고서 공통). body: mode, overrides, finish (모두 선택).
        저장된 상태로 계산하면(시험 덮어쓰기·시험 표면처리 없음) 계산 이력에 남긴다 (같은 계산은 한 번만)."""
        project = self.projects.get_project(pid)
        joint = project.joints.get(jid)
        if joint is None:
            raise ApiError(404, "JOINT_NOT_FOUND", f"결합부가 없습니다: {jid}")
        rule = f"{joint.target}/{joint.method}"
        label = f"{JOINT_TARGETS[joint.target]} · {JOINT_METHODS[joint.method]}"
        if rule not in CLEARANCE_RULES:
            raise ApiError(400, "not_supported_yet",
                           f"{label}의 틈새 계산은 아직 없습니다. 지금은 슬라이딩 결합(프로파일·하드웨어), "
                           "하드웨어 경첩 결합, 편측 압입형 결합을 계산합니다")
        if not joint.dimensions:
            raise ApiError(409, "DIMENSIONS_MISSING", "치수를 먼저 입력하세요 (결합부 정의 마법사에서 입력)")
        dres = self.dimension_input.validate(joint.target, joint.method, joint.dimensions)
        if not dres.ok:
            raise ApiError(409, "DIMENSIONS_INVALID", "저장된 치수에 확인할 항목이 있습니다. 결합부 정의 마법사에서 고치세요",
                           dres.errors)
        overrides = body.get("overrides") or {}
        finish_req = body.get("finish") or {}
        if not isinstance(overrides, dict) or not isinstance(finish_req, dict):
            raise ApiError(400, "bad_field", "'overrides'와 'finish'는 JSON 객체여야 합니다")
        mode = self._setting_choice("judgment_mode", [body["mode"]] if body.get("mode") else None)
        slot = project.parts[joint.slot_part_id]
        mate = project.parts[joint.mate_part_id]

        c = self._calc(joint, slot, mate, dres.values, overrides, finish_req, mode)
        tr, tols, r, press, judgment = c["trace"], c["tols"], c["clearance"], c["press"], c["judgment"]
        grade, gclass, fa, fb = c["grade"], c["gclass"], c["fa"], c["fb"]

        # 8단계: 기여도 (항상), 권장안 (합격이 아닐 때)
        contribution = ContributionAnalyzer().analyze(r, press, list(judgment.conditions), tr)
        advice = []
        if judgment.grade != "pass":
            def evaluate(changes: list) -> dict:
                """권장안을 적용했다고 보고 같은 계산 경로로 다시 계산한 예상 판정 (저장하지 않음)."""
                values2, overrides2 = _apply_changes(dres.values, overrides, changes)
                try:
                    c2 = self._calc(joint, slot, mate, values2, overrides2, finish_req, mode)
                except (ApiError, StandardsError, ToleranceError, ClearanceError, UndercutError,
                        FormErrorError, CouplingError) as e:
                    return {"grade": "incomplete", "grade_label": "계산 불가", "causes": [getattr(e, "message", str(e))]}
                j2 = c2["judgment"]
                return {"grade": j2.grade, "grade_label": j2.grade_label, "causes": list(j2.causes),
                        "summary": _key_numbers(c2)}
            advice = DesignAdvisor(self.standards).advise(
                {"rule": rule, "values": dres.values, "tolerances": tols, "clearance": r, "press": press,
                 "rows": list(judgment.conditions)}, evaluate, tr)
        return _finite({
            "joint": {"id": joint.id, "name": joint.name, "rule": rule, "label": label,
                      "target": joint.target, "method": joint.method},
            "project": {"id": project.id, "name": project.name, "dirty": project.dirty},
            "parts": {role: {"id": part.id, "name": part.name, "alloy_code": part.alloy_code,
                             "material": part.material, "finish": part.finish}
                      for role, part in (("slot", slot), ("mate", mate))},
            "dimensions": dres.values,
            "tolerances": [{**t.to_dict(),
                            "stored_override": "tol_plus" in dres.values[t.fid] and "kind" in dres.values[t.fid],
                            "stored_general": bool(dres.values[t.fid].get("general_tolerance")),
                            "stored_grade": dres.values[t.fid].get("grade")} for t in tols.values()],
            "tolerance_grade": {**grade, "choices": self.standards.extrusion_grades()},
            "general_class": {**gclass, "label": GENERAL_CLASSES[gclass["code"]]},
            "finishes": {"slot": fa.to_dict(), "mate": fb.to_dict(),
                         "trial": {"slot": "slot" in finish_req, "mate": "mate" in finish_req}},
            "overrides": sorted(overrides),
            "clearance": r.to_dict() if r else None,
            "press": press,
            "mode": mode,
            "judgment": judgment.to_dict(),
            "causes": list(judgment.causes),
            "notes": r.notes if r else [
                "양측 압입형은 슬라이딩측이 없어 틈새를 계산하지 않고, 두 훅이 같은 형상이라고 보고 한쪽 훅으로 걸림량을 계산합니다.",
                "RSS는 공정이 공차 가운데에 있고 정규분포를 따른다는 가정의 참고값입니다. 판정 기본값은 최악조건입니다."],
            "contribution": contribution,
            "advice": advice,
            "current": _key_numbers(c),
            "audit": None if (overrides or finish_req) else self.audit.record(pid, {
                "joint": {"id": joint.id, "name": joint.name, "rule": rule},
                "inputs": {"target": joint.target, "method": joint.method, "dimensions": joint.dimensions,
                           "parts": {role: {"name": part.name, "alloy_code": part.alloy_code, "material": part.material,
                                            "finish": part.finish} for role, part in (("slot", slot), ("mate", mate))},
                           "settings": c["settings_used"]},
                "standards": {"updated": self.standards.meta().get("updated", ""),
                              "files": self._standards_meta()["files"]},
                "user": user, "trigger": trigger,
                "project": {"name": project.name, "current_version": project.current_version, "dirty": project.dirty},
                "result": {"grade": judgment.grade, "grade_label": judgment.grade_label,
                           "causes": list(judgment.causes), "key": _key_numbers(c)}}),
            "provisional": tr.provisional,
            "trace": tr.to_list(),
        })

    def _calc(self, joint, slot, mate, values: dict, overrides: dict, finish_req: dict, mode: dict,
              fixed: Optional[dict] = None) -> dict:
        """결합부 하나의 계산 경로 (공차 부여 → 진직도 → 표면처리 → 틈새·걸림량 → 판정). 저장하지 않는다.
        api_clearance와 권장안 확인(다시 계산)이 함께 쓴다."""
        rule = f"{joint.target}/{joint.method}"
        g = self._choice("extrusion_tolerance_grade", fixed)
        grade = {**g, "label": EXTRUSION_GRADES[g["code"]]}
        tr = CalcTraceRecorder()
        gclass = self._choice("general_tolerance_class", fixed)
        tols = self.tolerance_assigner.assign(joint.target, joint.method, values, tr, overrides,
                                              grade["code"], f"기본 압출 공차 등급 · {grade['source']}",
                                              gclass["code"], f"기본 일반공차 등급 · {gclass['source']}")
        engagement = (values.get("info.engagement") or {}).get("nominal")
        form = self.form_error.correct(joint.method, engagement, tr)
        fa = self.finish_setter.resolve(finish_req.get("slot", slot.finish), "slot", slot.name, tr)
        fb = self.finish_setter.resolve(finish_req.get("mate", mate.finish), "mate", mate.name, tr)
        press, r = None, None
        if rule == TWO_SIDE_RULE:
            press, conditions = self._press_side(mate, values, tols, fa, fb, None, tr, fixed)
        else:
            r = self.clearance.calculate(rule, tols, fa, fb, tr, form)
            conditions = r.conditions
            if rule == ONE_SIDE_RULE:
                press, conditions = self._press_side(mate, values, tols, fa, fb, r, tr, fixed)
        judgment = self.judgment.judge(rule, conditions, mode["code"], tr, mode["source"])
        settings_used = {"judgment_mode": mode["code"], "extrusion_tolerance_grade": grade["code"],
                         "general_tolerance_class": gclass["code"],
                         "nominal_undercut_method": self._choice("nominal_undercut_method", fixed)["code"]}
        return {"trace": tr, "tols": tols, "clearance": r, "press": press, "judgment": judgment,
                "grade": grade, "gclass": gclass, "fa": fa, "fb": fb, "settings_used": settings_used}

    def _press_side(self, mate, values: dict, tols: dict, fa, fb, clearance, tr: CalcTraceRecorder,
                    fixed: Optional[dict] = None) -> tuple:
        """압입형 결합의 압입측 계산 (걸림량 공차 누적 → 걸림량 계산 → 실제 걸림량 범위).
        편측 압입형(clearance 있음)은 슬라이딩측(조립·유리 밀착)도 함께 본다. 양측 압입형은 clearance = None.
        CoupledSideLinker → UndercutCalculator → UndercutNominal → ForceEstimator 순서로 호출한다."""
        if not mate.alloy_code:
            raise ApiError(409, "MATE_ALLOY_MISSING",
                           f"결합 상대 '{mate.name}'의 합금 번호가 없어 훅 걸림량을 계산할 수 없습니다 (부품 수정에서 입력)")
        side = (self.coupler.sliding_side(clearance, values["glass.glass_t"]["value"], tr) if clearance is not None
                else {"values": None, "conditions": {}})
        stack = self.coupler.undercut_stack(tols["catch.Hy"], tols["hook.Rt"], fa, fb, clearance, tr)
        calc = UndercutCalculator(self.standards)
        ur = calc.calculate(UndercutInput(mate.alloy_code, values["hook.L"]["nominal"], values["hook.t"]["nominal"],
                                          values["hook.b"]["nominal"], stack.T_y, stack.T_y_rss,
                                          values["hook.alpha"]["value"], values["hook.beta"]["value"]), tr)
        method = self._choice("nominal_undercut_method", fixed)
        n = UndercutNominal().decide(ur, method["code"], tr, method["source"])
        y_draw = (values.get("hook.y") or {}).get("nominal")
        rng = self.coupler.undercut_range(stack, y_draw, n.applied, ur.y_min, ur.y_max, tr)
        fe = ForceEstimator()
        ins = fe.insertion(ur, ur.y_max, tr, "max", "최대 걸림량 y_max")
        ins_act = fe.insertion(ur, rng["y_act_max"], tr, "act_max", "실제 최대 걸림량")
        hand = self.standards.get("undercut.hand_assembly_limit")
        hand_ok = fe.hand_assembly(ins, hand.get("N_per_mm"), tr, f"{hand.id}: {hand.source}", hand.provisional)
        high = calc.deformation(ur, rng["y_act_max"], tr, "act_max", "실제 최대 걸림량")
        low = calc.deformation(ur, max(rng["y_act_min"], 0.0), tr, "act_min", "실제 최소 걸림량")
        center = calc.deformation(ur, max(rng["y_center"], 0.0), tr, "center", "실제 걸림량 중심")
        pull = fe.pullout(ur, low["y_eff"], tr, "act_min", "실제 최소 걸림량의 잔류")
        conditions = {
            **side["conditions"],
            "retention_possible": {"worst": ur.retention_possible, "detail": tr.find("retention_possible").substituted},
            "range_ok": {"worst": ur.range_ok, "rss": ur.range_ok_rss,
                         "detail": f"최악조건 {tr.find('range_ok').substituted} / RSS {tr.find('range_ok_rss').substituted}"},
            **rng["conditions"],
            "hand_ok": {"worst": hand_ok, "detail": tr.find("hand_ok").substituted},
        }
        press = {
            "sliding": side["values"],
            "stack": stack.to_dict(),
            "material": ur.material, "alloy": mate.alloy_code, "method": method,
            "values": {"y_e": ur.y_e, "K_sb": ur.K_sb, "y_eff_max": ur.y_eff_max, "eps_p_allow": ur.eps_p_allow,
                       "y_max": ur.y_max, "y_ret": ur.y_ret, "y_min_std": ur.y_min_std, "y_req": ur.y_req,
                       "y_min": ur.y_min, "range_margin": ur.range_margin, "hand_limit": hand.get("N_per_mm"),
                       "alpha_deg": ur.alpha_deg, "beta_deg": ur.beta_deg},
            "nominal": {"method": n.method, "A": n.nominal_A, "B": n.nominal_B, "applied": n.applied},
            "undercut": {k: v for k, v in rng.items() if k != "conditions"},
            "deformation": {"center": center, "act_max": high, "act_min": low},
            "insertion": ins, "insertion_act": ins_act, "pullout": pull,
        }
        return press, conditions

    # ------------------------------------------------------------ 계산 이력 (9단계, AuditLogger)
    def api_audit_list(self, req: Request) -> dict:
        pid = req.params["pid"]
        self.projects.get_project(pid)
        jid = (req.query.get("jid") or [""])[0].strip() or None
        return {"records": self.audit.list(pid, jid)}

    def _audit_get(self, pid: str, rid: str) -> dict:
        try:
            return self.audit.get(pid, rid)
        except AuditError as e:
            raise ApiError(404, e.code, e.message) from None

    def api_audit_get(self, req: Request) -> dict:
        return self._audit_get(req.params["pid"], req.params["rid"])

    def api_audit_replay(self, req: Request) -> dict:
        """기록된 입력·설정으로 지금 다시 계산해, 기록된 결과와 비교한다 (저장하지 않음)."""
        from types import SimpleNamespace
        rec = self._audit_get(req.params["pid"], req.params["rid"])
        inp = rec["inputs"]
        joint = SimpleNamespace(id=rec["joint"]["id"], name=rec["joint"]["name"], target=inp["target"],
                                method=inp["method"])
        parts = {role: SimpleNamespace(**p) for role, p in inp["parts"].items()}
        dres = self.dimension_input.validate(inp["target"], inp["method"], inp["dimensions"])
        if not dres.ok:
            raise ApiError(409, "RECORD_INPUT_INVALID",
                           "기록된 치수가 지금의 입력 규칙(결합 형상 템플릿)으로는 맞지 않아 다시 계산할 수 없습니다", dres.errors)
        fixed = inp["settings"]
        mode = self._choice("judgment_mode", fixed)
        c = self._calc(joint, parts["slot"], parts["mate"], dres.values, {}, {}, mode, fixed)
        j = c["judgment"]
        now = {"grade": j.grade, "grade_label": j.grade_label, "causes": list(j.causes), "key": _key_numbers(c)}
        old = rec["result"]
        diffs = [{"key": k, "recorded": old["key"].get(k), "now": v} for k, v in now["key"].items()
                 if k != "grade" and isinstance(v, (int, float)) and
                 (not isinstance(old["key"].get(k), (int, float)) or abs(old["key"][k] - v) > 1e-9)]
        cur_files = {f["file"]: f["sha256_12"] for f in self._standards_meta()["files"]}
        changed = [f["file"] for f in rec["standards"]["files"] if cur_files.get(f["file"]) != f["sha256_12"]]
        return _finite({"record": {k: rec[k] for k in ("id", "at", "user", "trigger", "joint", "project")},
                        "recorded": old, "now": now, "same_result": old["grade"] == now["grade"] and
                        old["causes"] == now["causes"] and not diffs,
                        "diffs": diffs, "standards_changed": changed, "settings": fixed})

    def api_meta(self, req: Request) -> dict:
        return {
            "part_kinds": [{"code": k, "label": v, "extrusion": k in EXTRUSION_KINDS} for k, v in PART_KINDS.items()],
            "joint_targets": [{"code": k, "label": v} for k, v in JOINT_TARGETS.items()],
            "joint_methods": [{"code": k, "label": v, "hint": METHOD_HINTS.get(k, "")} for k, v in JOINT_METHODS.items()],
            "allowed_methods": {k: list(v) for k, v in ALLOWED_METHODS.items()},
        }

    def api_list_projects(self, req: Request) -> dict:
        items = []
        for row in self.projects.list_projects():
            row["description"] = self.projects.get_project(row["id"]).description
            # 임시 저장된 변경이 있으면 목록에서 바로 커밋·취소할 수 있게 요약을 함께 준다
            row["pending"] = self.projects.pending_changes(row["id"]) if row["uncommitted_changes"] else None
            items.append(row)
        return {"projects": items, "load_errors": self.load_report["errors"]}

    def api_create_project(self, req: Request) -> dict:
        p = self.projects.create_project(_field(req.body, "name"), _field(req.body, "description", False, ""),
                                         author=_field(req.body, "author"))
        self._save(p.id)
        return self._project_json(p.id)

    def api_import_project(self, req: Request) -> dict:
        data = req.body.get("project") if "project" in req.body else req.body
        try:
            p = self.projects.import_json(json.dumps(data, ensure_ascii=False))
        except (KeyError, TypeError, ValueError) as e:
            missing = f"'{e.args[0]}' 항목이 없습니다" if isinstance(e, KeyError) else str(e)
            raise ApiError(400, "bad_project_file", f"프로젝트 파일 형식이 맞지 않습니다: {missing}") from None
        self._save(p.id)
        return self._project_json(p.id)

    def api_get_project(self, req: Request) -> dict:
        return self._project_json(req.params["pid"])

    def api_rename_project(self, req: Request) -> dict:
        pid = req.params["pid"]
        self.projects.rename_project(pid, _field(req.body, "name"))
        self._save(pid)
        return self._project_json(pid)

    def api_delete_project(self, req: Request) -> dict:
        pid = req.params["pid"]
        self.projects.delete_project(pid)
        if self.projects_dir is not None:
            self.projects.delete_saved(pid, self.projects_dir)
        return {"deleted": pid}

    def api_copy_project(self, req: Request) -> dict:
        p = self.projects.copy_project(req.params["pid"], _field(req.body, "name"),
                                       author=_field(req.body, "author"))
        self._save(p.id)
        return self._project_json(p.id)

    def api_export_project(self, req: Request) -> Response:
        pid = req.params["pid"]
        text = self.projects.export_json(pid)
        return Response(200, "application/json; charset=utf-8", text.encode("utf-8"),
                        {"Content-Disposition": f'attachment; filename="project-{pid}.json"',
                         "Cache-Control": "no-store"})

    # 부품
    def _part_fields(self, body: dict) -> dict:
        out = {}
        for key in ("name", "kind", "alloy_code", "material", "note"):
            if key in body:
                v = body[key]
                if v is not None and not isinstance(v, str):
                    raise ApiError(400, "bad_field", f"'{key}'은 문자열이어야 합니다")
                out[key] = v.strip() if isinstance(v, str) and key in ("alloy_code", "material") else v
                if key in ("alloy_code", "material") and out[key] == "":
                    out[key] = None
        if "finish" in body:
            if body["finish"] is not None and not isinstance(body["finish"], dict):
                raise ApiError(400, "bad_field", "'finish'는 표면처리 설정(JSON 객체)이어야 합니다")
            out["finish"] = body["finish"]
        return out

    def _normalize_finish(self, f: dict, kind: Optional[str]) -> None:
        """표면처리 설정을 SurfaceFinishSetter로 검사·정리한다. 채널 안쪽 두께는 슬롯 압출물만 넣을 수 있다."""
        if "finish" in f:
            f["finish"] = self.finish_setter.normalize(f["finish"], allow_inner=(kind == "slot_extrusion"))

    def _normalize_alloy(self, f: dict) -> Optional[str]:
        """합금 번호를 표준 형식으로 정리한다(MaterialLookup). 형식이 틀리면 거절, 재질표에 없으면 알림만 돌려준다."""
        if not f.get("alloy_code"):
            return None
        f["alloy_code"] = self.material_lookup.normalize(f["alloy_code"])
        if f["alloy_code"] not in self.material_lookup.known():
            return (f"{f['alloy_code']}은(는) 재질표에 없어 물성을 찾을 수 없습니다 "
                    f"(등록된 재질: {', '.join(self.material_lookup.known())}). 계산 전에 재질표에 등록해야 합니다.")
        return None

    def api_add_part(self, req: Request) -> dict:
        pid = req.params["pid"]
        f = self._part_fields(req.body)
        notice = self._normalize_alloy(f)
        self._normalize_finish(f, f.get("kind"))
        part = self.projects.add_part(pid, f.get("name"), f.get("kind"), f.get("alloy_code"),
                                      f.get("material"), f.get("note") or "", f.get("finish"))
        self._save(pid)
        return {"part_id": part.id, "project": self._project_json(pid), "notice": notice}

    def api_update_part(self, req: Request) -> dict:
        pid = req.params["pid"]
        f = self._part_fields(req.body)
        if not f:
            raise ApiError(400, "missing_field", "바꿀 항목을 넣어야 합니다")
        notice = self._normalize_alloy(f)
        current = self.projects.get_project(pid).parts.get(req.params["item"])
        self._normalize_finish(f, f.get("kind", current.kind if current else None))
        self.projects.update_part(pid, req.params["item"], **f)
        self._save(pid)
        return {"project": self._project_json(pid), "notice": notice}

    def api_delete_part(self, req: Request) -> dict:
        pid = req.params["pid"]
        self.projects.delete_part(pid, req.params["item"])
        self._save(pid)
        return {"project": self._project_json(pid)}

    def api_copy_part(self, req: Request) -> dict:
        pid = req.params["pid"]
        part = self.projects.copy_part(pid, req.params["item"], _field(req.body, "name", False))
        self._save(pid)
        return {"part_id": part.id, "project": self._project_json(pid)}

    # 결합부
    def _joint_fields(self, body: dict) -> dict:
        out = {}
        for key in ("name", "slot_part_id", "mate_part_id", "target", "method", "note"):
            if key in body:
                if not isinstance(body[key], str):
                    raise ApiError(400, "bad_field", f"'{key}'은 문자열이어야 합니다")
                out[key] = body[key]
        if "dimensions" in body:
            if not isinstance(body["dimensions"], dict):
                raise ApiError(400, "bad_field", "'dimensions'는 항목별 값의 묶음(JSON 객체)이어야 합니다")
            out["dimensions"] = body["dimensions"]
        return out

    def _checked_dimensions(self, target: str, method: str, dims: dict) -> dict:
        """치수를 DimensionInput으로 검사해 정리한 값을 돌려준다. 빈 치수({})는 '아직 입력 안 함'으로 허용."""
        if not dims:
            return {}
        res = self.dimension_input.validate(target, method, dims)
        if not res.ok:
            raise ApiError(400, "DIMENSIONS_INVALID",
                           f"치수 입력을 확인하세요 ({len(res.errors)}건): " + " / ".join(e["message"] for e in res.errors[:3]),
                           res.errors)
        return res.values

    def api_add_joint(self, req: Request) -> dict:
        pid = req.params["pid"]
        f = self._joint_fields(req.body)
        for key in ("slot_part_id", "mate_part_id", "target", "method"):
            if key not in f:
                raise ApiError(400, "missing_field", f"'{key}' 항목을 넣어야 합니다")
        self.selector.rule_key(f["target"], f["method"])  # 대상·방식 조합 먼저 확인
        dims = self._checked_dimensions(f["target"], f["method"], f.get("dimensions", {}))
        joint = self.projects.add_joint(pid, f.get("name"), f["slot_part_id"], f["mate_part_id"],
                                        f["target"], f["method"], f.get("note", ""), dims)
        self._save(pid)
        return {"joint_id": joint.id, "project": self._project_json(pid)}

    def api_update_joint(self, req: Request) -> dict:
        pid = req.params["pid"]
        f = self._joint_fields(req.body)
        if not f:
            raise ApiError(400, "missing_field", "바꿀 항목을 넣어야 합니다")
        current = self.projects.get_project(pid).joints.get(req.params["item"])
        reset = False
        if current is not None:
            target, method = f.get("target", current.target), f.get("method", current.method)
            if "dimensions" in f:
                self.selector.rule_key(target, method)
                f["dimensions"] = self._checked_dimensions(target, method, f["dimensions"])
            elif (target, method) != (current.target, current.method) and current.dimensions:
                f["dimensions"] = {}   # 결합 방식이 바뀌면 입력 항목이 달라지므로 치수를 비운다
                reset = True
        self.projects.update_joint(pid, req.params["item"], **f)
        self._save(pid)
        return {"project": self._project_json(pid), "dimensions_reset": reset}

    def api_delete_joint(self, req: Request) -> dict:
        pid = req.params["pid"]
        self.projects.delete_joint(pid, req.params["item"])
        self._save(pid)
        return {"project": self._project_json(pid)}

    def api_copy_joint(self, req: Request) -> dict:
        pid = req.params["pid"]
        joint = self.projects.copy_joint(pid, req.params["item"], _field(req.body, "name", False))
        self._save(pid)
        return {"joint_id": joint.id, "project": self._project_json(pid)}

    # 버전
    def api_versions(self, req: Request) -> dict:
        pid = req.params["pid"]
        p = self.projects.get_project(pid)
        return {"project": {"id": p.id, "name": p.name, "current_version": p.current_version, "dirty": p.dirty},
                "versions": list(reversed(self.projects.list_versions(pid)))}

    def api_version(self, req: Request) -> dict:
        v = self.projects.get_version(req.params["pid"], _integer(req.params["n"], "n"))
        parts = v.snapshot["parts"]
        return {
            "number": v.number, "created_at": v.created_at, "author": v.author, "note": v.note,
            "parts": [{**p, "kind_label": PART_KINDS.get(p["kind"], p["kind"])} for p in parts.values()],
            "joints": [{**j, "target_label": JOINT_TARGETS.get(j["target"], j["target"]),
                        "method_label": JOINT_METHODS.get(j["method"], j["method"]),
                        "slot_part_name": parts.get(j["slot_part_id"], {}).get("name", "?"),
                        "mate_part_name": parts.get(j["mate_part_id"], {}).get("name", "?")}
                       for j in v.snapshot["joints"].values()],
        }

    def api_diff(self, req: Request) -> dict:
        a = _integer(_param(req.query, "from"), "from")
        b = _integer(_param(req.query, "to"), "to")
        return {"from": a, "to": b, **self.projects.diff_versions(req.params["pid"], a, b)}

    def api_commit(self, req: Request) -> dict:
        pid = req.params["pid"]
        v = self.projects.commit(pid, author=_field(req.body, "author"), note=_field(req.body, "note", False, ""))
        self._save(pid)
        return {"version": v.number, "project": self._project_json(pid)}

    def api_discard(self, req: Request) -> dict:
        pid = req.params["pid"]
        self.projects.discard_changes(pid)
        self._save(pid)
        return {"project": self._project_json(pid)}

    def api_restore(self, req: Request) -> dict:
        pid = req.params["pid"]
        if "number" not in req.body:
            raise ApiError(400, "missing_field", "'number' 항목을 넣어야 합니다")
        v = self.projects.restore_version(pid, _integer(req.body["number"], "number"),
                                          author=_field(req.body, "author"))
        self._save(pid)
        return {"version": v.number, "project": self._project_json(pid)}


# ---------------------------------------------------------------- HTTP 서버
def make_handler(app: WebApp):
    class Handler(BaseHTTPRequestHandler):
        server_version = "ToleranceCalculator/1"

        def _send(self, include_body: bool = True):
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length < 0:
                res = _error(400, "bad_request", "Content-Length 값이 올바르지 않습니다")
            elif length > MAX_BODY:
                res = _error(413, "body_too_large", "요청 본문이 너무 큽니다")
            else:
                body = self.rfile.read(length) if length else b""
                res = app.handle(self.command, self.path, body, dict(self.headers.items()),
                                 client=self.client_address[0])
            self.send_response(res.status)
            self.send_header("Content-Type", res.content_type)
            self.send_header("Content-Length", str(len(res.body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            for k, v in res.headers.items():
                self.send_header(k, v)
            self.end_headers()
            if include_body:
                self.wfile.write(res.body)

        def do_GET(self):
            self._send()

        def do_HEAD(self):
            self._send(False)

        def do_POST(self):
            self._send()

        def do_PATCH(self):
            self._send()

        def do_DELETE(self):
            self._send()

        def log_message(self, fmt, *args):
            pass  # 요청마다 콘솔에 찍지 않는다

    return Handler


def access_summary(host: str, allow: list, own: set, port: int = DEFAULT_PORT) -> list:
    """서버 시작 때 보여 줄 접속 범위 안내."""
    local_only = host in ("127.0.0.1", "localhost", "::1")
    lan = sorted(a for a in own if ":" not in a and not a.startswith("127."))
    if local_only:
        if allow:
            return ["주의: --allow를 적었지만 --host가 이 PC 전용이라 다른 컴퓨터는 연결할 수 없습니다. "
                    "--host 0.0.0.0을 함께 쓰세요."]
        return ["접속 범위: 이 PC에서만"]
    if not allow:
        return ["접속 범위: 이 PC에서만 (허용 목록 없음). 다른 컴퓨터를 허용하려면 --allow <IP 주소>를 붙여 다시 시작하세요."]
    where = ", ".join(f"http://{a}:{port}" for a in lan) or f"http://<이 PC의 IP 주소>:{port}"
    if allow == ["all"]:
        return ["주의: 같은 네트워크의 모든 컴퓨터가 접속할 수 있습니다 (--allow all). 로그인이 없으니 믿을 수 있는 네트워크에서만 쓰세요.",
                f"다른 컴퓨터에서 접속할 주소: {where}"]
    names = [str(n.network_address) if n.prefixlen == n.max_prefixlen else str(n) for n in allow]
    return [f"접속 범위: 이 PC와 {', '.join(names)}",
            f"다른 컴퓨터에서 접속할 주소: {where}"]


def make_server(app: WebApp, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(app))


def main(argv=None):
    p = argparse.ArgumentParser(description="공차 계산기 웹 앱")
    p.add_argument("--host", default=DEFAULT_HOST, help="기본 127.0.0.1 (이 PC에서만 접속)")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--data", default=None, help="기준 데이터 JSON 경로 (기본: data/provisional_values.json)")
    p.add_argument("--projects-dir", default=str(PROJECTS_DIR), help="프로젝트 저장 폴더 (기본: var/projects)")
    p.add_argument("--users", default=str(USERS_PATH),
                   help="사람별 역할 파일 (기본: var/users.json, 없으면 권한 확인을 하지 않음. 형식: data/users.example.json)")
    p.add_argument("--allow", default=None,
                   help="접속을 허용할 다른 컴퓨터의 IP 주소·대역 (쉼표로 구분, 예: 192.168.0.100,192.168.0.61 또는 "
                        "192.168.0.0/24, 모두 허용은 all). 없으면 이 PC에서만 접속. --host 0.0.0.0과 함께 쓴다")
    args = p.parse_args(argv)
    try:
        allow = parse_allow(args.allow)
    except ValueError as e:
        p.error(f"--allow: {e}")
    app = WebApp(StandardsLibrary.load(args.data), projects_dir=Path(args.projects_dir), settings_path=SETTINGS_PATH,
                 users_path=Path(args.users), allow=allow)
    if app.settings.load_error:
        print(app.settings.load_error)
    print(f"프로젝트 {len(app.load_report['loaded'])}개를 불러왔습니다: {args.projects_dir}")
    for e in app.load_report["errors"]:
        print(f"  읽지 못한 파일: {e['file']} ({e['code']}) {e['message']}")
    for line in access_summary(args.host, allow, app.own, args.port):
        print(line)
    server = make_server(app, args.host, args.port)
    print(f"공차 계산기 웹 앱: http://{args.host}:{server.server_address[1]}  (종료: Ctrl+C)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n종료합니다.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
