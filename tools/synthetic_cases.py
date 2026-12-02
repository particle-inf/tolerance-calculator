"""합성 사례 검증 (MVP 관문). data/synthetic_cases.json의 사례를 실제 웹 API 경로로 계산해 기대 판정과 대조한다.

사례마다 새 프로젝트를 만들고(부품 2개 → 결합부 저장 → 결합부 계산 API), 치수는 좋은 설계(bases)에서 출발해
steps(set·finish·fit·tune)로 경계값에 맞춘다. 계산은 화면과 같은 WebApp 경로를 쓰고, 이 도구는 계산하지 않는다.

  실행 (Windows PowerShell): $env:PYTHONPATH="src"; python tools/synthetic_cases.py
  실행 (macOS·Linux):        PYTHONPATH=src python3 tools/synthetic_cases.py
  결과 표를 출력하고, 기대와 다른 사례가 있으면 종료 코드 1.
"""

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from standards_library import StandardsLibrary  # noqa: E402
from web_app import WebApp  # noqa: E402

CASES_PATH = ROOT / "data" / "synthetic_cases.json"
GRADE_LABELS = {"pass": "합격", "caution": "주의", "fail": "불합격", "incomplete": "판정 보류"}
TOL = 1e-9          # 맞춤 허용 오차 (mm)
MAX_ITER = 12


class CaseError(Exception):
    pass


class SyntheticRunner:
    def __init__(self, lib: StandardsLibrary = None, cases_path: Path = CASES_PATH):
        self.lib = lib or StandardsLibrary.load()
        self.spec = json.loads(Path(cases_path).read_text(encoding="utf-8"))
        self.tmp = tempfile.TemporaryDirectory()
        self.app = WebApp(self.lib, projects_dir=Path(self.tmp.name) / "projects")
        self.expected = {(c["L_mm"], c["t_mm"]): c for c in self.lib.expected_results()["cases"]}
        self.calls = 0

    def close(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------ API
    def api(self, method, target, body=None):
        raw = b"" if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        res = self.app.handle(method, target, raw, {"Content-Type": "application/json", "Host": "127.0.0.1:8000",
                                                     "X-Author": "g2"})
        if res.status >= 300:
            raise CaseError(f"{method} {target} → {res.status} {res.body.decode('utf-8')}")
        return res.json()

    # ------------------------------------------------------------ 사례 실행
    def run(self, case: dict) -> dict:
        target, method = case["method"].split("/")
        base = self.spec["bases"][case["method"]]
        p = self.api("POST", "/api/projects", {"name": f"G2 {case['id']}", "description": case["intent"], "author": "g2"})
        self.base = f"/api/projects/{p['id']}"
        self.slot = self.api("POST", f"{self.base}/parts", {"name": "슬롯 압출물", "kind": "slot_extrusion",
                                                            "alloy_code": "A6063-T5"})["part_id"]
        mate = ({"name": "슬라이딩 바", "kind": "sliding_bar", "alloy_code": "A6063-T5"} if base["mate"] == "sliding_bar"
                else {"name": "하드웨어", "kind": "hardware", "material": "STS304"})
        self.mate = self.api("POST", f"{self.base}/parts", mate)["part_id"]
        self.dims = json.loads(json.dumps(base["dims"]))
        self.jid = self.api("POST", f"{self.base}/joints", {
            "name": case["id"], "slot_part_id": self.slot, "mate_part_id": self.mate, "target": target,
            "method": method, "dimensions": self.dims})["joint_id"]
        self.fit = None
        self.mode = case.get("mode")
        for step in case.get("steps", []):
            self._step(step)
        r = self.calc()
        return self._result(case, r)

    def calc(self, body=None):
        self.calls += 1
        return self.api("POST", f"{self.base}/joints/{self.jid}/clearance", body or ({"mode": self.mode} if self.mode else {}))

    def save(self):
        self.api("PATCH", f"{self.base}/joints/{self.jid}", {"dimensions": self.dims})

    def _step(self, step):
        (kind, arg), = step.items()
        if kind == "set":
            for fid, v in arg.items():
                self.dims[fid] = {**self.dims.get(fid, {}), **v}
            self.save()
        elif kind == "finish":
            for role, fin in arg.items():
                pid = self.slot if role == "slot" else self.mate
                self.api("PATCH", f"{self.base}/parts/{pid}", {"finish": fin})
        elif kind == "fit":
            self._fit(arg)
            if not arg.get("once"):
                self.fit = arg
        elif kind == "tune":
            self._tune(arg)
        else:
            raise CaseError(f"알 수 없는 단계: {kind}")

    # ------------------------------------------------------------ 맞추기
    def resolve(self, r, name):
        """target 이름 → 값 (기준값·계산값·검산 기대값)."""
        if isinstance(name, (int, float)):
            return float(name)
        if name.startswith("expected:"):
            return float(self.lib.expected_results()["assumptions"][name.split(":", 1)[1]])
        c, p = r.get("clearance"), r.get("press")
        if c and name in c["criteria"]:
            return c["criteria"][name]["value"]
        if p and name in p["values"]:
            return p["values"][name]
        if p and p.get("sliding") and name in p["sliding"]:
            return p["sliding"][name]
        raise CaseError(f"target을 찾지 못함: {name}")

    @staticmethod
    def metric(r, name):
        c, p = r.get("clearance"), r.get("press")
        pairs = {x["key"]: x for x in (c or {}).get("pairs", [])}
        if "." in name and name.split(".")[0] in pairs:
            k, f = name.split(".")
            return pairs[k][{"min_eff": "C_min_eff", "max_eff": "C_max_eff"}.get(f, f)]
        table = {
            "min_clearance": lambda: min(x["C_min_eff"] for x in pairs.values()),
            "lateral_max": lambda: c["lateral"]["max_eff"],
            "overlap_min": lambda: c["overlap"]["min_eff"],
            "delta_C": lambda: p["sliding"]["delta_C"],
            "y_act_min": lambda: p["undercut"]["y_act_min"],
            "y_act_max": lambda: p["undercut"]["y_act_max"],
            "T_y": lambda: p["stack"]["T_y"],
            "range_margin": lambda: p["values"]["range_margin"],
        }
        if name not in table:
            raise CaseError(f"알 수 없는 metric: {name}")
        return table[name]()

    def _fit(self, fit):
        """틈새 쌍마다 결합 상대 치수 R을 옮겨 보정 후 최소 틈새를 target + offset에 맞춘다 (R이 커지면 틈새가 줄어든다)."""
        for _ in range(MAX_ITER):
            r = self.calc()
            pairs = (r.get("clearance") or {}).get("pairs", [])
            if not pairs:
                raise CaseError("fit: 틈새 쌍이 없는 결합 방식")
            goal = self.resolve(r, fit["target"]) + fit.get("offset", 0.0)
            diffs = {x["R"]: x["C_min_eff"] - goal for x in pairs}
            if all(abs(d) < TOL for d in diffs.values()):
                return r
            for fid, d in diffs.items():
                self.dims[fid] = {**self.dims[fid], "nominal": self.dims[fid]["nominal"] + d}
            self.save()
        raise CaseError("fit이 수렴하지 않음")

    def _value(self, r, fid, field):
        if field == "tol":
            t = next(x for x in r["tolerances"] if x["fid"] == fid)
            return t["plus"]
        if fid in self.dims and "nominal" in self.dims[fid]:
            return self.dims[fid]["nominal"]
        if fid == "hook.y":
            return r["press"]["undercut"]["y_drawing"]
        raise CaseError(f"시작값이 없음: {fid}")

    def _tune(self, tune):
        """지정한 치수들을 같은 양 x만큼 움직여 metric = target + offset을 푼다 (할선법, 선형이면 한 번에 맞음)."""
        field = tune.get("field", "nominal")
        r0 = self.calc()
        start = {fid: self._value(r0, fid, field) for fid in tune["dims"]}

        def g(x):
            for fid, v in start.items():
                if field == "tol":
                    self.dims[fid] = {**self.dims[fid], "tol_plus": v + x, "tol_minus": v + x}
                else:
                    self.dims[fid] = {**self.dims.get(fid, {}), "nominal": v + x}
            self.save()
            r = self._fit(self.fit) if self.fit else self.calc()
            return self.metric(r, tune["metric"]) - (self.resolve(r, tune["target"]) + tune.get("offset", 0.0))

        x0, x1 = 0.0, 0.01
        g0, g1 = g(x0), g(x1)
        for _ in range(MAX_ITER):
            if abs(g1) < TOL:
                return
            if g1 == g0:
                raise CaseError(f"tune: {tune['metric']}가 {tune['dims']}에 따라 변하지 않음")
            x0, x1, g0 = x1, x1 - g1 * (x1 - x0) / (g1 - g0), g1
            g1 = g(x1)
        raise CaseError(f"tune이 수렴하지 않음: {tune}")

    # ------------------------------------------------------------ 판정 대조
    def expectation(self, case):
        e = case["expect"]
        if e.get("from_expected"):
            exp = self.expected[tuple(case["hook_case"])]
            grade = {v: k for k, v in GRADE_LABELS.items()}[exp["judgment"]]
            return {"grades": [grade], "causes": exp["causes"]}
        g = e["grade"]
        return {"grades": g if isinstance(g, list) else [g], "causes": e.get("causes", [])}

    def _result(self, case, r):
        exp = self.expectation(case)
        grade, causes = r["judgment"]["grade"], r["causes"]
        defect = exp["grades"] != ["pass"]
        detected = grade in ("caution", "fail") and set(exp["causes"]) <= set(causes)
        return {"id": case["id"], "method": case["method"], "intent": case["intent"], "defect": defect,
                "expect": exp, "grade": grade, "causes": causes,
                "match": grade in exp["grades"] and set(exp["causes"]) <= set(causes),
                "detected": detected if defect else None,
                "base": self.base, "jid": self.jid, "dims": json.loads(json.dumps(self.dims)), "response": r}

    def run_all(self):
        return [self.run(c) for c in self.spec["cases"]]


def summary(results):
    defects = [x for x in results if x["defect"]]
    goods = [x for x in results if not x["defect"]]
    missed = [x["id"] for x in defects if not x["detected"]]
    bad_goods = [x["id"] for x in goods if x["grade"] != "pass"]
    mismatched = [x["id"] for x in results if not x["match"]]
    return {"total": len(results), "defects": len(defects), "goods": len(goods), "missed": missed,
            "good_not_pass": bad_goods, "mismatched": mismatched,
            "passed": not missed and not bad_goods and not mismatched}


def main():
    runner = SyntheticRunner()
    try:
        results = runner.run_all()
    finally:
        runner.close()
    print("| 사례 | 결합 방식 | 의도 | 기대 | 결과 | 원인 | 일치 |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for x in results:
        exp = "·".join(GRADE_LABELS[g] for g in x["expect"]["grades"])
        print(f"| {x['id']} | {x['method']} | {x['intent']} | {exp} | {GRADE_LABELS[x['grade']]} | "
              f"{', '.join(x['causes']) or '—'} | {'예' if x['match'] else '**아니오**'} |")
    s = summary(results)
    print()
    print(f"사례 {s['total']}개 (불량 {s['defects']}, 양호 {s['goods']}), 계산 {runner.calls}회")
    print(f"불량 미검출: {len(s['missed'])}건 {s['missed'] or ''}")
    print(f"양호 사례 중 합격 아님: {len(s['good_not_pass'])}건 {s['good_not_pass'] or ''}")
    print(f"기대와 다른 사례: {len(s['mismatched'])}건 {s['mismatched'] or ''}")
    print("합격 기준 충족" if s["passed"] else "합격 기준 미충족")
    return 0 if s["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
