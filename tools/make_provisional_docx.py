"""data/provisional_values.json으로 사람이 보는 임시값 표(docx)를 만든다.

결과 파일은 git에서 제외된 로컬 문서 폴더에 쓴다. 폴더가 없으면 만든다.

표준 라이브러리만 쓴다. 임시값을 바꾸면 JSON을 고친 뒤 이 스크립트를 다시 실행한다.
    python tools/make_provisional_docx.py
"""
import json
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "provisional_values.json"
OUT = ROOT / "docs" / "provisional-values.docx"
FONT = "Malgun Gothic"

HEADER = ["No", "구분", "항목", "값", "현재 근거", "확정 방법 (교체 출처)", "id"]
WIDTHS = [500, 1100, 2400, 2600, 3000, 2400, 2500]  # DXA, 합 14500

CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    "</Types>"
)
RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/>'
    "</Relationships>"
)


def run(text, size=18, bold=False, color=None):
    props = f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:eastAsia="{FONT}"/>'
    if bold:
        props += "<w:b/>"
    if color:
        props += f'<w:color w:val="{color}"/>'
    props += f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
    return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def para(text, size=20, bold=False, color=None, after=100, center=False):
    jc = '<w:jc w:val="center"/>' if center else ""
    return (f'<w:p><w:pPr><w:spacing w:after="{after}"/>{jc}</w:pPr>'
            f"{run(text, size, bold, color)}</w:p>")


def cell(text, width, bold=False, fill=None, center=False):
    shade = f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else ""
    return (f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{shade}</w:tcPr>'
            f"{para(text, size=18, bold=bold, after=0, center=center)}</w:tc>")


def row(cells, header=False):
    trpr = "<w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>" if header else "<w:trPr><w:cantSplit/></w:trPr>"
    return f"<w:tr>{trpr}{''.join(cells)}</w:tr>"


def build(data):
    border = '<w:{0} w:val="single" w:sz="4" w:space="0" w:color="A6A6A6"/>'
    borders = "".join(border.format(s) for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in WIDTHS)
    rows = [row([cell(h, w, bold=True, fill="D9E2F3", center=True) for h, w in zip(HEADER, WIDTHS)], header=True)]
    for i, v in enumerate(data["values"], 1):
        value = v["display"] if v["provisional"] else f'{v["display"]} · 확정'
        texts = [str(i), v["category"], v["item"], value, v["basis"], v["confirm_by"], v["id"]]
        rows.append(row([cell(t, w, bold=(k == 3), center=(k == 0)) for k, (t, w) in enumerate(zip(texts, WIDTHS))]))
    table = (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(WIDTHS)}" w:type="dxa"/><w:tblBorders>{borders}</w:tblBorders>'
             f'<w:tblLayout w:type="fixed"/><w:tblCellMar><w:left w:w="80" w:type="dxa"/>'
             f'<w:right w:w="80" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>{grid}</w:tblGrid>'
             f"{''.join(rows)}</w:tbl>")

    a = data["expected_results"]["assumptions"]
    exp_header = ["훅 L × t (mm)", "y_e", "최대 잔류 걸림량", "y_max", "y_min", "y_nom (B)", "y_nom (A)", "W_ins (N/mm)", "예상 판정"]
    exp_widths = [1500, 1100, 1700, 1100, 1100, 1200, 1200, 1400, 4200]
    exp_rows = [row([cell(h, w, bold=True, fill="D9E2F3", center=True) for h, w in zip(exp_header, exp_widths)], header=True)]
    for c in data["expected_results"]["cases"]:
        verdict = c["judgment"] + (": " + ", ".join(c["causes"]) if c["causes"] else "")
        texts = [f'{c["L_mm"]} × {c["t_mm"]}', f'{c["y_e_mm"]:.3f}', f'{c["y_eff_max_mm"]:.3f}',
                 f'{c["y_max_mm"]:.2f}', f'{c["y_min_mm"]:.2f}', f'{c["y_nom_B_mm"]:.2f}',
                 f'{c["y_nom_A_mm"]:.2f}', f'{c["W_ins_N_per_mm"]:.2f}', verdict]
        exp_rows.append(row([cell(t, w, center=(k < 8)) for k, (t, w) in enumerate(zip(texts, exp_widths))]))
    exp_grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in exp_widths)
    exp_table = (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(exp_widths)}" w:type="dxa"/><w:tblBorders>{borders}</w:tblBorders>'
                 f'<w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>{exp_grid}</w:tblGrid>{"".join(exp_rows)}</w:tbl>')

    body = "".join([
        para(data["title"], size=32, bold=True, after=120),
        para(f'갱신일 {data["updated"]} · 원본 데이터: data/provisional_values.json (이 문서는 그 파일에서 자동 생성)', color="595959"),
        para(data["note"]),
        para(f'기준값 {len(data["values"])}개 중 임시값 {sum(v["provisional"] for v in data["values"])}개 '
             f'(확정된 값은 값 칸에 "확정"으로 표시)', bold=True),
        table,
        para("", after=120),
        para("예상 테스트 결과 (검산용 기대값, 단위 mm, b = 1 mm당)", size=24, bold=True, after=80),
        para(f'가정: 분체 도장, T_y {a["T_y_mm"]} mm, K_sb {a["K_sb"]}. 임시값을 바꾸면 다시 계산한다.', color="595959"),
        exp_table,
    ])
    sect = ('<w:sectPr><w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>'
            '<w:pgMar w:top="1000" w:right="1100" w:bottom="1000" w:left="1100" w:header="500" w:footer="500" w:gutter="0"/>'
            "</w:sectPr>")
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{body}{sect}</w:body></w:document>")


def main():
    data = json.loads(SRC.read_text(encoding="utf-8"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr("word/document.xml", build(data))
    prov = sum(v["provisional"] for v in data["values"])
    print(f"{OUT.relative_to(ROOT)}: 기준값 {len(data['values'])}개 (임시값 {prov}개), "
          f"기대값 {len(data['expected_results']['cases'])}건")


if __name__ == "__main__":
    sys.exit(main())
