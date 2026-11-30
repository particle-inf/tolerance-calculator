"""F1 ProjectManager 시연: 단계마다 입력값 → 처리 → 출력값을 출력한다.
실행: python3 demo_f1.py
"""

import json

from project_manager import ProjectError
from test_project_manager import make_manager


def show(step, inputs, output):
    print(f"\n=== {step} ===")
    print("입력:", json.dumps(inputs, ensure_ascii=False))
    if isinstance(output, (dict, list)):
        print("출력:", json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print("출력:", output)


def try_show(step, inputs, func):
    try:
        show(step, inputs, func())
    except ProjectError as e:
        show(step, inputs, f"오류 {e.code} — {e.message}")


pm = make_manager()

p = pm.create_project("창호 A형", "기능 테스트용", author="kim")
show("1. 프로젝트 생성", {"name": "창호 A형", "author": "kim"},
     {"id": p.id, "current_version": p.current_version, "versions": pm.list_versions(p.id)})

frame = pm.add_part(p.id, "프레임", "slot_extrusion", alloy_code="A6063-T5")
bar = pm.add_part(p.id, "유리 비드", "sliding_bar", alloy_code="A6063-T5")
runner = pm.add_part(p.id, "런너", "hardware", material="STS304")
show("2. 부품 등록 3개",
     [{"name": "프레임", "kind": "slot_extrusion", "alloy_code": "A6063-T5"},
      {"name": "유리 비드", "kind": "sliding_bar", "alloy_code": "A6063-T5"},
      {"name": "런너", "kind": "hardware", "material": "STS304"}],
     [{"id": x.id, "name": x.name, "kind": x.kind} for x in (frame, bar, runner)])

try_show("3. 잘못된 부품: 압출물에 합금 번호 없음",
         {"name": "커버", "kind": "sliding_bar"},
         lambda: pm.add_part(p.id, "커버", "sliding_bar"))

show("4. 결합 대상별 선택 가능한 결합 방식",
     {"target": ["sliding_bar", "hardware"]},
     {"sliding_bar": pm.available_methods("sliding_bar"),
      "hardware": pm.available_methods("hardware")})

j1 = pm.add_joint(p.id, "비드 결합부", frame.id, bar.id, "sliding_bar", "one_side_press")
j2 = pm.add_joint(p.id, "런너 결합부", frame.id, runner.id, "hardware", "sliding")
show("5. 결합부 등록 2개",
     [{"name": "비드 결합부", "slot": "프레임", "mate": "유리 비드", "target": "sliding_bar", "method": "one_side_press"},
      {"name": "런너 결합부", "slot": "프레임", "mate": "런너", "target": "hardware", "method": "sliding"}],
     [{"id": j.id, "name": j.name, "method": j.method} for j in (j1, j2)])

try_show("6. 잘못된 결합부: 슬라이딩 바에 경첩 결합",
         {"target": "sliding_bar", "method": "hinge"},
         lambda: pm.add_joint(p.id, "잘못된 결합", frame.id, bar.id, "sliding_bar", "hinge"))

try_show("7. 잘못된 결합부: 결합 대상은 슬라이딩 바인데 상대가 하드웨어",
         {"target": "sliding_bar", "mate": "런너(hardware)"},
         lambda: pm.add_joint(p.id, "잘못된 결합", frame.id, runner.id, "sliding_bar", "sliding"))

v2 = pm.commit(p.id, author="kim", note="부품 3, 결합부 2 등록")
show("8. 커밋", {"author": "kim", "note": "부품 3, 결합부 2 등록"},
     {"version": v2.number, "versions": pm.list_versions(p.id)})

c = pm.copy_joint(p.id, j1.id)
pm.update_joint(p.id, c.id, method="two_side_press")
show("9. 결합부 복사 후 방식 변경", {"copy_of": "비드 결합부", "method": "two_side_press"},
     {"id": c.id, "name": c.name, "method": pm.get_project(p.id).joints[c.id].method})

try_show("10. 결합부에서 쓰는 부품 삭제 시도", {"part": "유리 비드"},
         lambda: pm.delete_part(p.id, bar.id))

pm.delete_joint(p.id, j2.id)
v3 = pm.commit(p.id, author="lee", note="양측 압입형 추가, 런너 결합부 삭제")
show("11. 버전 비교 v2 → v3", {"from": 2, "to": 3}, pm.diff_versions(p.id, 2, 3))

v4 = pm.restore_version(p.id, 2, author="kim")
show("12. v2 복원", {"version": 2, "author": "kim"},
     {"new_version": v4.number, "note": v4.note,
      "joints_now": sorted(j.name for j in pm.get_project(p.id).joints.values())})

cp = pm.copy_project(p.id, "창호 A형 개량", author="lee")
show("13. 프로젝트 복사", {"source": "창호 A형", "new_name": "창호 A형 개량"},
     {"projects": pm.list_projects(), "copy_versions": pm.list_versions(cp.id)})

text = pm.export_json(p.id)
other = make_manager()
q = other.import_json(text)
show("14. JSON 저장 후 다른 관리자에서 불러오기", {"bytes": len(text.encode())},
     {"name": q.name, "parts": len(q.parts), "joints": len(q.joints),
      "current_version": q.current_version, "same_as_original": other.export_json(q.id) == text})
