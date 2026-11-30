// 기준 데이터 화면 (0단계). 계산은 하지 않고 API 결과를 보여준다.
"use strict";

const $ = (id) => document.getElementById(id);

// mm 값은 소수점 3자리로 표시한다.
const mm = (x) => Number(x).toFixed(3);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else node.setAttribute(k, v);
  }
  for (const c of children) {
    if (c == null) continue;
    node.append(c instanceof Node ? c : String(c));
  }
  return node;
}

function statusBadge(provisional) {
  return provisional
    ? el("span", { class: "badge prov" }, "임시값")
    : el("span", { class: "badge ok" }, "확정");
}

async function getJson(url) {
  const res = await fetch(url);
  const data = await res.json();
  if (!res.ok) {
    const err = data.error || { code: "error", message: "요청이 실패했습니다" };
    throw new Error(`${err.message} (${err.code})`);
  }
  return data;
}

function showError(box, e) {
  box.replaceChildren(el("p", { class: "error", role: "alert" }, e.message));
}

function sourcesList(sources) {
  return el("ul", { class: "sources" }, ...sources.map((s) => el("li", {}, s)));
}

// ---------------------------------------------------------------- 목록
let allValues = [];

function renderRows() {
  const onlyProv = $("only-prov").checked;
  const rows = allValues
    .filter((v) => !onlyProv || v.provisional)
    .map((v) =>
      el("tr", {},
        el("td", {}, v.category),
        el("td", {}, v.item, el("br"), el("code", { class: "muted" }, v.id)),
        el("td", { class: "num" }, v.display),
        el("td", {}, statusBadge(v.provisional)),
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
    const r = await getJson(`/api/material?${q}`);
    const v = r.value;
    box.replaceChildren(
      el("p", {}, `${r.alloy}, 두께 ${r.thicknesses_mm.map(mm).join(", ")} mm `, statusBadge(r.provisional)),
      el("dl", {},
        el("dt", {}, "탄성계수 E"), el("dd", {}, `${v.E_MPa.toLocaleString("ko-KR")} MPa`),
        el("dt", {}, "항복강도 σ_y"), el("dd", {}, `${v.sigma_y_MPa} MPa`),
        el("dt", {}, "인장강도 σ_u"), el("dd", {}, `${v.sigma_u_MPa} MPa`),
        el("dt", {}, "연신율 A"), el("dd", {}, `${v.elongation_pct} %`),
      ),
      r.rule ? el("p", { class: "help" }, r.rule) : null,
      sourcesList(r.sources),
    );
  } catch (e) { showError(box, e); }
}

async function lookupTolerance(ev) {
  ev?.preventDefault();
  const box = $("tol-result");
  const q = new URLSearchParams({ d: $("tol-d").value, kind: $("tol-kind").value });
  try {
    const r = await getJson(`/api/tolerance?${q}`);
    box.replaceChildren(
      el("p", {}, `${r.kind_label} ${mm(r.dimension_mm)} mm `, statusBadge(r.provisional)),
      el("p", { class: "big" }, `±${mm(r.value.tol_mm)} mm`),
      el("p", { class: "help" }, `적용 구간: ${r.used.join(", ")}`),
      sourcesList(r.sources),
    );
  } catch (e) { showError(box, e); }
}

async function lookupGlass(ev) {
  ev?.preventDefault();
  const box = $("glass-result");
  try {
    const r = await getJson(`/api/glass?t=${encodeURIComponent($("glass-t").value)}`);
    box.replaceChildren(
      el("p", {}, `유리 ${r.thickness_mm} mm `, statusBadge(r.provisional)),
      el("p", { class: "big" }, `±${mm(r.value.tol_mm)} mm`),
      sourcesList(r.sources),
    );
  } catch (e) { showError(box, e); }
}

// ---------------------------------------------------------------- 시작
async function init() {
  try {
    const data = await getJson("/api/standards");
    allValues = data.values;
    $("summary").textContent =
      `기준값 ${data.summary.total}개 중 ${data.summary.provisional}개가 임시값입니다.`;
    $("mat-alloy").replaceChildren(...data.options.materials.map((m) => el("option", { value: m }, m)));
    $("tol-kind").replaceChildren(...data.options.dimension_kinds.map((k) => el("option", { value: k.code }, k.label)));
    $("glass-t").replaceChildren(...data.options.glass_thicknesses_mm.map((t) => el("option", { value: t }, `${t} mm`)));
    renderRows();
    lookupMaterial();
    lookupTolerance();
    lookupGlass();
  } catch (e) {
    $("summary").replaceChildren(el("span", { class: "error", role: "alert" }, `기준 데이터를 불러오지 못했습니다: ${e.message}`));
  }
}

$("only-prov").addEventListener("change", renderRows);
$("mat-form").addEventListener("submit", lookupMaterial);
$("tol-form").addEventListener("submit", lookupTolerance);
$("glass-form").addEventListener("submit", lookupGlass);
// 값을 바꾸면 바로 다시 조회한다 (화면 원칙: 즉시 재계산)
$("mat-alloy").addEventListener("change", lookupMaterial);
$("tol-kind").addEventListener("change", lookupTolerance);
$("glass-t").addEventListener("change", lookupGlass);
init();
