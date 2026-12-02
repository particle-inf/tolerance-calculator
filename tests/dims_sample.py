"""테스트용 치수 묶음 만들기. 값은 입력 규칙을 확인하기 위한 형상 예시이며 기준값(임시값)이 아니다."""

SAMPLE = {"H1": 20.0, "H2": 10.0, "H3": 8.0, "H_lip": 2.0, "R1": 18.0, "R2": 8.0, "R3": 5.0,
          "L": 10.0, "t": 1.0, "Rt": 6.0, "Hy": 12.0, "gasket_section": 3.0, "slot_ccd": 61.0, "mate_ccd": 40.0, "engagement": 1000.0}


def sample_dimensions(template: dict) -> dict:
    """템플릿의 모든 항목을 채운 올바른 치수 묶음 (기본값이 있는 항목은 비워 둔다)."""
    dims = {}
    for sec in template["sections"]:
        for f in sec["fields"]:
            fid = f"{sec['name']}.{f['key']}"
            if f["type"] == "choice":
                dims[fid] = {"value": f["choices"][0]["value"]}
            elif f["type"] == "bool" or f.get("default") is not None or (f.get("optional") and f["key"] not in SAMPLE):
                continue
            elif f.get("tolerance") == "drawing":
                dims[fid] = {"nominal": SAMPLE[f["key"]], "general_tolerance": True}
            else:
                dims[fid] = {"nominal": SAMPLE[f["key"]]}
    return dims
