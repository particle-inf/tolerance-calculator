# JSON 가져오기 시험용 파일

웹 앱 프로젝트 목록 화면의 **JSON 가져오기** 버튼으로 하나씩 가져와 결과를 확인합니다.
파일은 `python tools/make_import_samples.py`로 다시 만들 수 있고, 기대 결과는 `expected.json`에 있습니다.
같은 내용을 자동 테스트(`TestImportSampleFiles`)도 확인합니다.

## 시험 순서

1. 웹 앱 실행: `$env:PYTHONPATH="src"; python -m web_app` → http://127.0.0.1:8000
2. 정상 파일 01 → 02 → 03을 가져옵니다.
3. 01을 가져온 상태에서 10, 11을 가져옵니다(중복 확인).
4. 나머지 오류 파일을 가져옵니다. 오류 파일은 아무것도 등록되지 않아야 합니다.
5. 끝나면 01·02·03을 삭제하면 처음 상태로 돌아갑니다.

## 파일별 기대 결과

| 파일 | 기대 결과 | 내용 |
| --- | --- | --- |
| `01_ok_basic.json` | 가져오기 성공, v3 | 버전 3개(v1 생성, v2 부품 3·결합부 2 등록, v3 런너 결합부 삭제). 버전 이력·비교·복원 시험에 씀 |
| `02_ok_uncommitted.json` | 가져오기 성공, 상태 "임시 저장 (커밋 전)" | 마지막 커밋 뒤 결합부 하나가 임시 저장된 상태. 목록에 "커밋 (v3)"·"변경 취소" 버튼, 상세 화면에 노란 임시 저장 안내가 보임 |
| `03_ok_hardware.json` | 가져오기 성공, v2 | 하드웨어 결합부(슬라이딩·경첩)만 있는 프로젝트 |
| `10_dup_id_of_01.json` | `DUPLICATE_PROJECT_ID` | 01과 id가 같고 이름만 다름 (01을 먼저 가져온 뒤) |
| `11_dup_name_of_01.json` | `DUPLICATE_PROJECT_NAME` | 01과 이름이 같고 id만 다름 (01을 먼저 가져온 뒤) |
| `12_invalid_id.json` | `INVALID_ID` | id에 경로 문자(`../`)가 들어 있음 |
| `13_old_version_rule.json` | `INVALID_VERSION_DATA` | v2 스냅숏의 하드웨어 부품에 합금 번호가 있음 (`ALLOY_NOT_ALLOWED`) |
| `14_version_gap.json` | `INVALID_VERSION_DATA` | 버전 이력이 v1, v3뿐 (v2 없음) |
| `15_bad_part_kind.json` | `INVALID_PROJECT_DATA` | 현재 부품 종류가 "로봇" (`INVALID_PART_KIND`) |
| `16_joint_mismatch.json` | `INVALID_PROJECT_DATA` | 결합 대상은 하드웨어인데 결합 상대는 슬라이딩 바 (`MATE_KIND_MISMATCH`) |
| `17_missing_name.json` | `bad_project_file` | 필수 항목 `name`이 없음 |
| `18_no_versions.json` | `INVALID_VERSION_DATA` | 버전 이력이 비어 있음 |
| `19_not_json.json` | `bad_project_file` · JSON 파일이 아닙니다 | JSON이 아닌 글자. 브라우저에서 바로 거절하고 서버로 보내지 않음 |
