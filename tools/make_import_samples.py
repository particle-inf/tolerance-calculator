"""JSON 가져오기 기능을 손으로 시험할 프로젝트 파일들을 만든다.

정상 파일은 ProjectManager로 실제 프로젝트를 만들어 내보내고, 오류 파일은 정상 파일을 한 곳씩만 고친다.
결과는 tests/fixtures/import/ 에 쓰고, 각 파일의 기대 결과는 expected.json에 적는다.

    python tools/make_import_samples.py
"""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from project_manager import ProjectManager  # noqa: E402

OUT = ROOT / "tests" / "fixtures" / "import"


def manager(prefix: str) -> ProjectManager:
    """id와 시각을 고정해 매번 같은 파일이 나오게 한다."""
    n = {"id": 0, "t": 0}

    def next_id():
        n["id"] += 1
        return f"{prefix}{n['id']:02d}"

    def clock():
        n["t"] += 1
        return f"2026-11-30T09:{n['t']:02d}:00+00:00"

    return ProjectManager(id_factory=next_id, clock=clock)


def basic_project(prefix: str, name: str) -> dict:
    """창호 샘플: v1 생성 → v2 부품 3·결합부 2 등록 → v3 런너 결합부 삭제."""
    pm = manager(prefix)
    p = pm.create_project(name, "JSON 가져오기 시험용", author="tester")
    frame = pm.add_part(p.id, "프레임", "slot_extrusion", alloy_code="A6063-T5")
    bead = pm.add_part(p.id, "유리 비드", "sliding_bar", alloy_code="A6063-T5")
    runner = pm.add_part(p.id, "런너", "hardware", material="STS304")
    pm.add_joint(p.id, "비드 결합부", frame.id, bead.id, "sliding_bar", "one_side_press")
    j2 = pm.add_joint(p.id, "런너 결합부", frame.id, runner.id, "hardware", "sliding")
    pm.commit(p.id, author="tester", note="부품 3, 결합부 2 등록")
    pm.delete_joint(p.id, j2.id)
    pm.commit(p.id, author="tester", note="런너 결합부 삭제")
    return json.loads(pm.export_json(p.id))


def uncommitted_project() -> dict:
    pm = manager("import02_")
    p = pm.create_project("가져오기 시험 02 임시 저장 변경", "마지막 커밋 뒤 결합부를 하나 더 추가한 상태", author="tester")
    frame = pm.add_part(p.id, "프레임", "slot_extrusion", alloy_code="A6063-T5")
    bead = pm.add_part(p.id, "유리 비드", "sliding_bar", alloy_code="A6063-T5")
    pm.add_joint(p.id, "비드 결합부", frame.id, bead.id, "sliding_bar", "one_side_press")
    pm.commit(p.id, author="tester", note="첫 등록")
    pm.add_joint(p.id, "비드 결합부 양측", frame.id, bead.id, "sliding_bar", "two_side_press")  # 임시 저장 (커밋 안 함)
    return json.loads(pm.export_json(p.id))


def hardware_project() -> dict:
    pm = manager("import03_")
    p = pm.create_project("가져오기 시험 03 하드웨어", "런너 슬라이딩과 경첩 결합", author="tester")
    frame = pm.add_part(p.id, "문틀", "slot_extrusion", alloy_code="A6063-T5")
    runner = pm.add_part(p.id, "런너", "hardware", material="STS304")
    hinge = pm.add_part(p.id, "경첩", "hardware", material="AL6061")
    pm.add_joint(p.id, "런너 결합부", frame.id, runner.id, "hardware", "sliding")
    pm.add_joint(p.id, "경첩 결합부", frame.id, hinge.id, "hardware", "hinge")
    pm.commit(p.id, author="tester", note="하드웨어 결합부 2개")
    return json.loads(pm.export_json(p.id))


def part_id(data: dict, name: str, version: int = None) -> str:
    parts = data["parts"] if version is None else data["versions"][version - 1]["snapshot"]["parts"]
    return next(pid for pid, p in parts.items() if p["name"] == name)


def renamed(data: dict, new_id: str, new_name: str) -> dict:
    d = copy.deepcopy(data)
    d["id"] = new_id
    d["name"] = new_name
    return d


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    base = basic_project("import01_", "가져오기 시험 01 정상")
    cases = {}

    def add(file, data, expect, note, after=None, raw=None):
        cases[file] = {"expect": expect, "note": note, "after": after or []}
        text = raw if raw is not None else json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        (OUT / file).write_text(text, encoding="utf-8", newline="\n")

    # ---- 정상
    add("01_ok_basic.json", base, "ok", "버전 3개(v1 생성, v2 등록, v3 결합부 삭제). 버전 이력·비교·복원 시험에 씀")
    add("02_ok_uncommitted.json", uncommitted_project(), "ok", "임시 저장(커밋 전) 변경이 있는 상태로 들어옴. 목록에 커밋·변경 취소 버튼이 보임")
    add("03_ok_hardware.json", hardware_project(), "ok", "하드웨어 결합부(슬라이딩·경첩)만 있는 프로젝트")

    # ---- 중복 (01을 먼저 가져온 뒤)
    add("10_dup_id_of_01.json", renamed(base, base["id"], "가져오기 시험 10 같은 id"),
        "DUPLICATE_PROJECT_ID", "01과 id가 같고 이름만 다름", after=["01_ok_basic.json"])
    add("11_dup_name_of_01.json", renamed(base, "import11", base["name"]),
        "DUPLICATE_PROJECT_NAME", "01과 이름이 같고 id만 다름", after=["01_ok_basic.json"])

    # ---- 형식·규칙 오류 (각각 한 곳만 고침)
    d = renamed(base, "../evil", "가져오기 시험 12 위험한 id")
    add("12_invalid_id.json", d, "INVALID_ID", "id에 경로 문자(../)가 들어 있음")

    d = renamed(base, "import13", "가져오기 시험 13 옛 버전 규칙 위반")
    d["versions"][1]["snapshot"]["parts"][part_id(d, "런너", 2)]["alloy_code"] = "A6063-T5"
    add("13_old_version_rule.json", d, "INVALID_VERSION_DATA", "v2 스냅숏의 하드웨어 부품에 합금 번호가 있음 (ALLOY_NOT_ALLOWED)")

    d = renamed(base, "import14", "가져오기 시험 14 버전 번호 건너뜀")
    del d["versions"][1]
    add("14_version_gap.json", d, "INVALID_VERSION_DATA", "버전 이력이 v1, v3뿐 (v2 없음)")

    d = renamed(base, "import15", "가져오기 시험 15 부품 종류 오류")
    d["parts"][part_id(d, "유리 비드")]["kind"] = "로봇"
    add("15_bad_part_kind.json", d, "INVALID_PROJECT_DATA", "현재 부품 종류가 '로봇' (INVALID_PART_KIND)")

    d = renamed(base, "import16", "가져오기 시험 16 결합 상대 불일치")
    joint = next(iter(d["joints"].values()))
    joint["target"] = "hardware"
    joint["method"] = "sliding"
    add("16_joint_mismatch.json", d, "INVALID_PROJECT_DATA",
        "결합 대상은 하드웨어인데 결합 상대는 슬라이딩 바 (MATE_KIND_MISMATCH)")

    d = renamed(base, "import17", "가져오기 시험 17 이름 없음")
    del d["name"]
    add("17_missing_name.json", d, "bad_project_file", "필수 항목 name이 없음")

    d = renamed(base, "import18", "가져오기 시험 18 버전 없음")
    d["versions"] = []
    add("18_no_versions.json", d, "INVALID_VERSION_DATA", "버전 이력이 비어 있음")

    add("19_not_json.json", None, "not_json", "JSON이 아닌 글자 (브라우저에서 바로 거절, 서버로 보내지 않음)",
        raw="이 파일은 JSON이 아닙니다 {\n")

    (OUT / "expected.json").write_text(json.dumps(cases, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8", newline="\n")
    print(f"{OUT.relative_to(ROOT)}: 시험 파일 {len(cases)}개")


if __name__ == "__main__":
    main()
