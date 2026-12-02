// 기준 데이터 화면 (0단계). 계산은 하지 않고 API 결과를 보여준다. common.js 다음에 불러온다.
"use strict";

// mm 값은 소수점 3자리로 표시한다.
const mm = (x) => Number(x).toFixed(3);

function provBadge(provisional) {
  return provisional ? badge("임시값", "prov") : badge("확정", "ok");
}

function sourcesList(sources) {
  return el("ul", { class: "sources" }, ...sources.map((s) => el("li", {}, s)));
}

function showResultError(box, e) {
  box.replaceChildren(errorBox(e));
}

// ---------------------------------------------------------------- 목록
let allValues = [];
const ALL = "";   // 구분 선택: 전체

// 구분 콤보 박스: 파일에 나오는 순서대로, 구분마다 개수(임시값 개수)를 붙인다.
function fillCategories() {
  const cats = [...new Set(allValues.map((v) => v.category))];
  const count = (c) => {
    const vs = allValues.filter((v) => c === ALL || v.category === c);
    return `${vs.length}개, 임시값 ${vs.filter((v) => v.provisional).length}개`;
  };
  $("std-category").replaceChildren(
    ...cats.map((c) => el("option", { value: c }, `${c} (${count(c)})`)),
    el("option", { value: ALL }, `전체 (${count(ALL)})`));
}

function renderRows() {
  const onlyProv = $("only-prov").checked;
  const cat = $("std-category").value;
  const shown = allValues.filter((v) => (cat === ALL || v.category === cat) && (!onlyProv || v.provisional));
  $("std-count").textContent = shown.length
    ? `${cat === ALL ? "전체" : cat} · ${shown.length}개 표시`
    : `${cat === ALL ? "전체" : cat}에 ${onlyProv ? "임시값이 " : "값이 "}없습니다.`;
  const rows = shown
    .map((v) =>
      el("tr", {},
        el("td", {}, v.item, cat === ALL ? el("div", { class: "sub" }, v.category) : null, el("div", { class: "sub mono" }, v.id)),
        el("td", { class: "num" }, v.display),
        el("td", {}, provBadge(v.provisional)),
        el("td", { class: "muted" }, v.basis),
        el("td", { class: "muted" }, v.confirm_by),
      ));
  $("std-rows").replaceChildren(...rows);
}

// ---------------------------------------------------------------- 조회
async function lookupMaterial(ev) {
  ev?.preventDefault();
  const box = $("mat-result");
  const q = new URLSearchParams({ alloy: $("mat-alloy").value, t: $("mat-t").value });
  try {
    const r = await api("GET", `/api/material?${q}`);
    const v = r.value;
    box.replaceChildren(
      el("p", {}, `${r.alloy}, 두께 ${r.thicknesses_mm.map(mm).join(", ")} mm `, provBadge(r.provisional)),
      el("dl", {},
        el("dt", {}, "탄성계수 E"), el("dd", {}, `${v.E_MPa.toLocaleString("ko-KR")} MPa`),
        el("dt", {}, "항복강도 σ_y"), el("dd", {}, `${v.sigma_y_MPa} MPa`),
        el("dt", {}, "인장강도 σ_u"), el("dd", {}, `${v.sigma_u_MPa} MPa`),
        el("dt", {}, "연신율 A"), el("dd", {}, `${v.elongation_pct} %`),
      ),
      r.rule ? el("p", { class: "help" }, r.rule) : "",   // replaceChildren은 null을 "null" 글자로 넣으므로 빈 문자열
      sourcesList(r.sources),
    );
  } catch (e) { showResultError(box, e); }
}

async function lookupTolerance(ev) {
  ev?.preventDefault();
  const box = $("tol-result");
  const q = new URLSearchParams({ d: $("tol-d").value, kind: $("tol-kind").value, grade: $("tol-grade").value });
  try {
    const r = await api("GET", `/api/tolerance?${q}`);
    box.replaceChildren(
      el("p", {}, `${r.kind_label} ${mm(r.dimension_mm)} mm · ${r.grade_label} `, provBadge(r.provisional)),
      el("p", { class: "big" }, `±${mm(r.value.tol_mm)} mm`),
      el("p", { class: "help" }, `적용 구간: ${r.used.join(", ")}`),
      sourcesList(r.sources),
    );
  } catch (e) { showResultError(box, e); }
}

async function lookupGlass(ev) {
  ev?.preventDefault();
  const box = $("glass-result");
  try {
    const r = await api("GET", `/api/glass?t=${encodeURIComponent($("glass-t").value)}`);
    box.replaceChildren(
      el("p", {}, `유리 ${r.thickness_mm} mm `, provBadge(r.provisional)),
      el("p", { class: "big" }, `±${mm(r.value.tol_mm)} mm`),
      sourcesList(r.sources),
    );
  } catch (e) { showResultError(box, e); }
}

// ---------------------------------------------------------------- 시작
async function init() {
  try {
    const data = await api("GET", "/api/standards");
    allValues = data.values;
    fillCategories();
    $("summary").textContent =
      `기준값 ${data.summary.total}개 중 ${data.summary.provisional}개가 임시값입니다.`;
    $("mat-alloy").replaceChildren(...data.options.materials.map((m) => el("option", { value: m }, m)));
    $("tol-kind").replaceChildren(...data.options.dimension_kinds.map((k) => el("option", { value: k.code }, k.label)));
    $("tol-grade").replaceChildren(...data.options.extrusion_grades.map((g) => el("option", { value: g.code }, g.label)));
    $("glass-t").replaceChildren(...data.options.glass_thicknesses_mm.map((t) => el("option", { value: t }, `${t} mm`)));
    renderRows();
    lookupMaterial();
    lookupTolerance();
    lookupGlass();
  } catch (e) {
    $("summary").replaceChildren(errorBox(e));
  }
}

$("only-prov").addEventListener("change", renderRows);
$("std-category").addEventListener("change", renderRows);
$("mat-form").addEventListener("submit", lookupMaterial);
$("tol-form").addEventListener("submit", lookupTolerance);
$("glass-form").addEventListener("submit", lookupGlass);
// 값을 바꾸면 바로 다시 조회한다 (화면 원칙: 즉시 재계산)
$("mat-alloy").addEventListener("change", lookupMaterial);
$("tol-kind").addEventListener("change", lookupTolerance);
$("tol-grade").addEventListener("change", lookupTolerance);
$("glass-t").addEventListener("change", lookupGlass);
init();
