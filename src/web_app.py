"""WebApp — 웹 화면과 JSON API를 제공하는 HTTP 서버 (단위 기능, ③ 결과·출력 계층).

하는 일
- web/ 폴더의 화면 파일(HTML·JS·CSS)을 제공한다.
- JSON API로 단위 기능을 호출하고 결과를 돌려준다. 계산·판정 로직은 넣지 않는다.

0단계 API (기준 데이터)
- GET /api/standards                      기준값 전체 목록, 출처, 임시값 여부, 화면용 선택지
- GET /api/material?alloy=A6063-T5&t=1.2  재질 물성. t에 쉼표로 여러 두께를 주면 단면 혼재 규칙 적용
- GET /api/tolerance?d=12.5&kind=open     압출 공차 (kind: wall | open | closed)
- GET /api/glass?t=8                      유리 두께 공차

설계 원칙
- 요청 처리(WebApp.handle)는 서버 없이 호출할 수 있는 순수 함수로 두어 단위 테스트한다.
- 표준 라이브러리만 쓴다. 기본 주소는 127.0.0.1이라 이 PC에서만 접속된다(도면·치수 외부 전송 금지).

실행:  PYTHONPATH=src python -m web_app [--host 127.0.0.1] [--port 8000]
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qs, urlsplit

from standards_library import DIMENSION_KINDS, StandardsError, StandardsLibrary

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000

DIMENSION_KIND_LABELS = {"wall": "벽두께", "open": "개방 치수", "closed": "폐쇄 치수"}

# 확장자별 응답 형식. 목록에 없는 파일은 내려주지 않는다.
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


@dataclass
class Response:
    status: int
    content_type: str
    body: bytes
    headers: dict = field(default_factory=dict)

    def json(self):
        """테스트용: JSON 본문을 객체로."""
        return json.loads(self.body.decode("utf-8"))


class ApiError(Exception):
    """요청 오류. code는 화면과 테스트에서 쓰는 고정 식별자다."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _json_response(status: int, data) -> Response:
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return Response(status, "application/json; charset=utf-8", body, {"Cache-Control": "no-store"})


def _error(status: int, code: str, message: str) -> Response:
    return _json_response(status, {"error": {"code": code, "message": message}})


def _param(query: dict, name: str) -> str:
    values = query.get(name)
    if not values or not values[0].strip():
        raise ApiError(400, "missing_param", f"'{name}' 값을 넣어야 합니다")
    return values[0].strip()


def _number(text: str, name: str) -> float:
    try:
        x = float(text)
    except ValueError:
        raise ApiError(400, "bad_param", f"'{name}'은 숫자여야 합니다: {text}") from None
    if not math.isfinite(x):
        raise ApiError(400, "bad_param", f"'{name}'은 유한한 숫자여야 합니다: {text}")
    return x


def _lookup_json(lookup) -> dict:
    return {
        "value": lookup.value,
        "provisional": lookup.provisional,
        "used": [v.id for v in lookup.used],
        "sources": lookup.sources,
    }


class WebApp:
    """요청 하나를 받아 Response를 돌려준다. 서버(HTTPServer)와 분리되어 있다."""

    def __init__(self, standards: Optional[StandardsLibrary] = None, web_dir: Path = WEB_DIR):
        self.standards = standards if standards is not None else StandardsLibrary.load()
        self.web_dir = Path(web_dir).resolve()
        self.routes: dict[str, Callable[[dict], dict]] = {
            "/api/standards": self.api_standards,
            "/api/material": self.api_material,
            "/api/tolerance": self.api_tolerance,
            "/api/glass": self.api_glass,
        }

    # ------------------------------------------------------------ 진입점
    def handle(self, method: str, target: str) -> Response:
        if method not in ("GET", "HEAD"):
            return _error(405, "method_not_allowed", f"지원하지 않는 요청 방식입니다: {method}")
        parts = urlsplit(target)
        path = parts.path
        if path.startswith("/api/"):
            route = self.routes.get(path)
            if route is None:
                return _error(404, "not_found", f"없는 API입니다: {path}")
            query = parse_qs(parts.query, keep_blank_values=True)
            try:
                return _json_response(200, route(query))
            except ApiError as e:
                return _error(e.status, e.code, e.message)
            except StandardsError as e:
                return _error(400, e.code, e.message)
        return self._static(path)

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

    # ------------------------------------------------------------ 0단계 API
    def api_standards(self, query: dict) -> dict:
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
            },
        }

    def api_material(self, query: dict) -> dict:
        alloy = _param(query, "alloy")
        ts = [_number(x.strip(), "t") for x in _param(query, "t").split(",") if x.strip()]
        if len(ts) == 1:
            lookup = self.standards.material(alloy, ts[0])
        else:
            lookup = self.standards.material_for_section(alloy, ts)
        out = {"alloy": alloy, "thicknesses_mm": ts, **_lookup_json(lookup)}
        if len(lookup.used) > 1:
            out["rule"] = "단면에 두께 구간이 섞여 항목마다 가장 낮은 값을 적용했습니다"
        return out

    def api_tolerance(self, query: dict) -> dict:
        d = _number(_param(query, "d"), "d")
        kind = _param(query, "kind")
        lookup = self.standards.extrusion_tolerance(d, kind)
        return {"dimension_mm": d, "kind": kind, "kind_label": DIMENSION_KIND_LABELS.get(kind, kind),
                **_lookup_json(lookup)}

    def api_glass(self, query: dict) -> dict:
        t = _number(_param(query, "t"), "t")
        return {"thickness_mm": t, **_lookup_json(self.standards.glass_tolerance(t))}


# ---------------------------------------------------------------- HTTP 서버
def make_handler(app: WebApp):
    class Handler(BaseHTTPRequestHandler):
        server_version = "ToleranceCalculator/0"

        def _send(self, include_body: bool):
            res = app.handle(self.command, self.path)
            self.send_response(res.status)
            self.send_header("Content-Type", res.content_type)
            self.send_header("Content-Length", str(len(res.body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in res.headers.items():
                self.send_header(k, v)
            self.end_headers()
            if include_body:
                self.wfile.write(res.body)

        def do_GET(self):
            self._send(True)

        def do_HEAD(self):
            self._send(False)

        def do_POST(self):
            self._send(True)

        def log_message(self, fmt, *args):
            pass  # 요청마다 콘솔에 찍지 않는다

    return Handler


def make_server(app: WebApp, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(app))


def main(argv=None):
    p = argparse.ArgumentParser(description="공차 계산기 웹 앱")
    p.add_argument("--host", default=DEFAULT_HOST, help="기본 127.0.0.1 (이 PC에서만 접속)")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--data", default=None, help="기준 데이터 JSON 경로 (기본: data/provisional_values.json)")
    args = p.parse_args(argv)
    app = WebApp(StandardsLibrary.load(args.data))
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print(f"주의: {args.host}로 열면 다른 PC에서도 접속할 수 있습니다. 도면·치수 보안에 유의하세요.")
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
