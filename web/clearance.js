// 결합부 계산 화면 (틈새: 슬라이딩·경첩·편측 압입형 슬라이딩측, 걸림량: 편측·양측 압입형). 계산과 판정은 서버의 단위 기능이 하고,
// 이 화면은 입력(표면처리·공차 덮어쓰기·판정 방식)과 결과 표시만 한다.
"use strict";

const PID = query("pid");
const JID = query("jid");
const ROLES = { slot: "A", mate: "B" };
const GRADE_CSS = { pass: "pass", caution: "caution", fail: "fail", incomplete: "incomplete" };
const COND_CSS = { ok: "add", caution: "warn", fail: "del", not_calculated: "none" };
const SOURCE_ORIGINS = { selected: "이번 계산에서 선택", user: "사용자 설정", default: "기본값" };

let finishOptions = null;     // {types, grades, k}
let modeSetting = null;       // 판정 방식 설정 {value, choices}
let last = null;              // 마지막 계산 결과
let trialFinish = {};         // 저장 전 시험 표면처리 {slot?: 설정, mate?: 설정}
let trialTol = {};            // 저장 전 시험 공차 {항목 id: {tol_plus, tol_minus} | {grade} | null(공차표 값으로)}
let calcTimer = null;

function mm(v) {
  return v === null || v === undefined ? "—" : Number(v).toFixed(3);
}

// 보고서 링크: 화면에서 고른 판정 방식이 저장된 설정과 다르면 보고서에도 넘긴다 (화면과 보고서의 등급이 같도록)
function updateReportLink(mode) {
  $("report-link").href = `/report.html?pid=${encodeURIComponent(PID)}&jid=${encodeURIComponent(JID)}`
    + (mode ? `&mode=${encodeURIComponent(mode)}` : "");
}

// ------------------------------------------------------------ 계산
async function recalc() {
  const body = {};
  if (Object.keys(trialTol).length) body.overrides = trialTol;
  if (Object.keys(trialFinish).length) body.finish = trialFinish;
  const mode = document.querySelector('input[name="mode"]:checked')?.value;
  if (mode && mode !== modeSetting.value) body.mode = mode;
  updateReportLink(body.mode);
  try {
    const r = await api("POST", `/api/projects/${encodeURIComponent(PID)}/joints/${encodeURIComponent(JID)}/clearance`, body);
    clearBox($("in-err"));
    clearBox($("tol-err"));
    last = r;
    renderAll(r);
  } catch (e) {
    const box = ["bad_override", "unknown_override"].includes(e.code) ? $("tol-err") : $("in-err");
    showError(box, e);
  }
  $("save-finish").disabled = $("reset-finish").disabled = !Object.keys(trialFinish).length;
  $("save-tol").disabled = $("reset-tol").disabled = !Object.keys(trialTol).length;
}

function scheduleCalc() {
  clearTimeout(calcTimer);
  calcTimer = setTimeout(recalc, 250);
}

// ------------------------------------------------------------ 표면처리 입력
function finishForm(role, part) {
  const tag = ROLES[role];
  const isSlot = role === "slot";
  const box = $(`finish-${role}`);
  const id = (k) => `${role}-${k}`;
  box.replaceChildren(
    el("legend", {}, `표면처리 ${tag} · ${isSlot ? "슬롯 압출물" : "결합 상대"} (${part.name})`),
    el("div", { class: "form-grid", style: "grid-template-columns:1fr 1fr; gap:10px" },
      el("div", { class: "field" }, el("label", { for: id("type") }, "방식"),
        el("select", { id: id("type") }, ...finishOptions.types.map((t) => el("option", { value: t.code }, t.label)))),
      el("div", { class: "field" }, el("label", { for: id("grade") }, "두께 등급"), el("select", { id: id("grade") })),
      el("div", { class: "field custom" }, el("label", { for: id("min") }, "최소 두께 (µm)"), el("input", { id: id("min"), inputmode: "decimal" })),
      el("div", { class: "field custom" }, el("label", { for: id("max") }, "최대 두께 (µm)"), el("input", { id: id("max"), inputmode: "decimal" })),
      isSlot ? el("div", { class: "field coated" }, el("label", { for: id("imin") }, "채널 안쪽 최소 (µm)"),
        el("input", { id: id("imin"), inputmode: "decimal", placeholder: "비우면 바깥면과 같음" })) : null,
      isSlot ? el("div", { class: "field coated" }, el("label", { for: id("imax") }, "채널 안쪽 최대 (µm)"),
        el("input", { id: id("imax"), inputmode: "decimal", placeholder: "비우면 바깥면과 같음" })) : null),
    el("p", { class: "help", id: id("info") }));
  $(id("type")).addEventListener("change", () => { fillGrades(role, null); finishChanged(role); });
  box.addEventListener("input", (ev) => { if (ev.target.id !== id("type")) finishChanged(role); });
  box.addEventListener("change", (ev) => { if (ev.target.id === id("grade")) finishChanged(role); });
}

function fillGrades(role, chosenGrade) {
  const type = $(`${role}-type`).value;
  const grades = finishOptions.grades.filter((g) => g.type === type);
  const sel = $(`${role}-grade`);
  sel.replaceChildren(...grades.map((g) => el("option", { value: g.id }, `${g.grade} (${g.display})`)),
    el("option", { value: "" }, "직접 입력"));
  sel.value = chosenGrade !== null && chosenGrade !== undefined ? chosenGrade : (grades[0]?.id || "");
  showFinishFields(role);
}

function showFinishFields(role) {
  const none = $(`${role}-type`).value === "none";
  const custom = !none && $(`${role}-grade`).value === "";
  for (const f of $(`finish-${role}`).querySelectorAll(".field")) {
    if (f.classList.contains("custom")) f.hidden = !custom;
    if (f.classList.contains("coated")) f.hidden = none;
  }
  $(`${role}-grade`).closest(".field").hidden = none;
}

function setFinishForm(role, spec) {
  spec = spec || {};
  $(`${role}-type`).value = spec.type || "none";
  fillGrades(role, spec.type ? (spec.grade || "") : null);
  $(`${role}-min`).value = spec.min_um ?? "";
  $(`${role}-max`).value = spec.max_um ?? "";
  if ($(`${role}-imin`)) {
    $(`${role}-imin`).value = spec.inner_min_um ?? "";
    $(`${role}-imax`).value = spec.inner_max_um ?? "";
  }
}

function readFinish(role) {
  const type = $(`${role}-type`).value;
  if (type === "none") return { type: "none" };
  const spec = { type };
  const grade = $(`${role}-grade`).value;
  if (grade) spec.grade = grade;
  else { spec.min_um = $(`${role}-min`).value.trim(); spec.max_um = $(`${role}-max`).value.trim(); }
  const imin = $(`${role}-imin`)?.value.trim(), imax = $(`${role}-imax`)?.value.trim();
  if (imin || imax) { spec.inner_min_um = imin; spec.inner_max_um = imax; }
  return spec;
}

function finishChanged(role) {
  showFinishFields(role);
  trialFinish[role] = readFinish(role);
  scheduleCalc();
}

function renderFinishInfo(r) {
  for (const role of Object.keys(ROLES)) {
    const f = r.finishes[role];
    const tag = ROLES[role];
    const parts = f.type === "none" ? ["표면처리 없음 (두께 0)"]
      : [`바깥면 ${f.outer.min_um} ~ ${f.outer.max_um} µm`,
        f.inner_separate ? `채널 안쪽 ${f.inner.min_um} ~ ${f.inner.max_um} µm` : null,
        `k_${tag} = ${f.k}`].filter(Boolean);
    const box = $(`${role}-info`);
    box.title = f.sources.join("\n");
    box.replaceChildren(parts.join(" · "), f.provisional ? " " : "", f.provisional ? badge("임시값", "prov") : "",
      r.finishes.trial[role] ? " " : "", r.finishes.trial[role] ? badge("저장 전", "dirty") : "",
      ...f.warnings.map((w) => el("span", { class: "field-err" }, ` ${w}`)));
  }
}

async function saveFinish() {
  try {
    for (const role of Object.keys(trialFinish)) {
      await api("PATCH", `/api/projects/${encodeURIComponent(PID)}/parts/${encodeURIComponent(last.parts[role].id)}`,
        { finish: trialFinish[role] });
    }
    trialFinish = {};
    await recalc();
    flash("표면처리를 부품에 임시 저장했습니다. 커밋은 프로젝트 목록에서 합니다.");
  } catch (e) { showError($("in-err"), e); }
}

function resetFinish() {
  trialFinish = {};
  for (const role of Object.keys(ROLES)) setFinishForm(role, last.parts[role].finish);
  recalc();
}

// ------------------------------------------------------------ 공차 표
const ORIGIN_TEXT = {
  extrusion: ["공차표", "ok"], drawing: ["도면 공차", "ok"], general: ["일반공차", "ok"],
};

const isGradeTrial = (v) => v !== null && v !== undefined && "grade" in v;

function tolStatus(t) {
  const v = trialTol[t.fid];
  if (t.fid in trialTol) {
    if (v === null) return ["공차표로 되돌림 · 저장 전", "dirty"];
    return isGradeTrial(v) ? ["등급 변경 · 저장 전", "dirty"] : ["덮어씀 · 저장 전", "dirty"];
  }
  if (t.origin === "override") return ["덮어씀 · 저장됨", "current"];
  if (t.origin === "extrusion" && t.grade_origin === "dimension") return ["공차표 · 등급 저장됨", "current"];
  return ORIGIN_TEXT[t.origin] || [t.origin, "ok"];
}

// 등급 선택 칸의 값: "" = 기본 등급을 따름
function gradeValue(t) {
  const v = trialTol[t.fid];
  if (isGradeTrial(v)) return v.grade || "";
  return t.stored_grade || "";
}

function setGrade(fid, grade) {
  trialTol[fid] = { grade };
  recalc();
}

function gradeOptions(r) {
  const g = r.tolerance_grade;
  return [el("option", { value: "" }, `기본 (${g.label})`),
    ...g.choices.map((c) => el("option", { value: c.code }, c.label))];
}

function buildTolRows(r) {
  $("tol-rows").replaceChildren(...r.tolerances.map((t) => {
    const plus = el("input", { inputmode: "decimal", "aria-label": `${t.label} + 편차`, value: t.plus, class: "tol-in" });
    const minus = el("input", { inputmode: "decimal", "aria-label": `${t.label} − 편차`, value: t.minus, class: "tol-in" });
    const onEdit = () => { trialTol[t.fid] = { tol_plus: plus.value.trim(), tol_minus: minus.value.trim() }; scheduleCalc(); };
    plus.addEventListener("input", onEdit);
    minus.addEventListener("input", onEdit);
    const back = el("button", { type: "button", class: "small", "data-back": t.fid }, "공차표로");
    if (!t.kind) back.textContent = "저장된 값으로";   // 하드웨어 치수: 압출 공차표가 없다
    back.addEventListener("click", () => {
      const cur = last.tolerances.find((x) => x.fid === t.fid);
      if (cur.stored_override) trialTol[t.fid] = null;   // 저장된 덮어쓰기를 없애는 시험
      else delete trialTol[t.fid];
      recalc();
    });
    let gradeCell = el("span", { class: "muted" },
      t.stored_general ? `일반공차 ${r.general_class.label}` : "도면 공차 (등급 없음)");
    if (t.kind) {          // 압출 치수만 공차 등급이 있다
      const sel = el("select", { class: "grade-in", "aria-label": `${t.label} 공차 등급`, "data-grade": t.fid },
        ...gradeOptions(r));
      sel.addEventListener("change", () => setGrade(t.fid, sel.value));
      gradeCell = sel;
    }
    return el("tr", { "data-fid": t.fid },
      el("th", { scope: "row" }, el("span", { class: "sym" }, t.symbol), ` ${t.label}`,
        el("div", { class: "sub" }, t.part === "slot" ? "슬롯 (A)" : "결합 상대 (B)", t.kind_label ? ` · ${t.kind_label}` : "")),
      el("td", { class: "num right" }, mm(t.nominal)),
      el("td", {}, el("div", { class: "grade-row" }, gradeCell),
        el("div", { class: "dim-inputs" }, el("span", { class: "tol" }, "+", plus, "/ −", minus), back)),
      el("td", { class: "num right range" }),
      el("td", { class: "muted src" }));
  }));
}

function updateTolRows(r) {
  for (const t of r.tolerances) {
    const row = $("tol-rows").querySelector(`tr[data-fid="${t.fid}"]`);
    if (!row) continue;
    const [text, kind] = tolStatus(t);
    const overridden = t.origin === "override" || t.fid in trialTol;
    row.classList.toggle("overridden", overridden);
    const sel = row.querySelector("[data-grade]");
    if (sel) {
      sel.options[0].textContent = `기본 (${r.tolerance_grade.label})`;
      if (document.activeElement !== sel) sel.value = gradeValue(t);
      // 공차를 직접 덮어쓰면 등급은 쓰이지 않는다 (덮어쓴 값이 우선)
      sel.title = t.origin === "override" ? "공차를 직접 덮어써서 등급은 쓰이지 않습니다. 등급을 고르면 덮어쓴 공차가 없어집니다" : "";
    }
    row.querySelector("[data-back]").hidden = t.kind
      ? !(t.origin === "override" || t.fid in trialTol) || trialTol[t.fid] === null
      : !(t.fid in trialTol);
    if (!row.contains(document.activeElement)) {          // 입력 중인 칸은 건드리지 않는다
      const [p, m] = row.querySelectorAll("input");
      p.value = t.plus; m.value = t.minus;
    }
    row.querySelector(".range").textContent = `${mm(t.min)} ~ ${mm(t.max)}`;
    const src = row.querySelector(".src");
    src.title = t.source;
    const sub = t.grade_label || (t.origin === "general" ? r.general_class.label : "");
    src.replaceChildren(badge(text, kind), sub ? " " : "", sub ? el("span", { class: "nowrap" }, sub) : "",
      t.provisional ? " " : "", t.provisional ? badge("임시값", "prov") : "",
      el("span", { class: "sr-only" }, t.source));   // 출처 전체는 마우스를 올리면(title) 보인다
  }
}

async function saveTol() {
  try {
    const dims = JSON.parse(JSON.stringify(last.dimensions));
    for (const [fid, v] of Object.entries(trialTol)) {
      if (v === null) { delete dims[fid].tol_plus; delete dims[fid].tol_minus; }
      else if (isGradeTrial(v)) {               // 등급을 고르면 덮어쓴 공차는 없앤다
        delete dims[fid].tol_plus; delete dims[fid].tol_minus;
        if (v.grade) dims[fid].grade = v.grade; else delete dims[fid].grade;
      } else {
        dims[fid].tol_plus = v.tol_plus; dims[fid].tol_minus = v.tol_minus;
        delete dims[fid].general_tolerance;    // 하드웨어 치수: 일반공차 대신 도면 공차로 저장
      }
    }
    await api("PATCH", `/api/projects/${encodeURIComponent(PID)}/joints/${encodeURIComponent(JID)}`, { dimensions: dims });
    trialTol = {};
    await recalc();
    flash("공차를 결합부에 임시 저장했습니다. 커밋은 프로젝트 목록에서 합니다.");
  } catch (e) { showError($("tol-err"), e); }
}

function resetTol() {
  trialTol = {};
  for (const inp of $("tol-rows").querySelectorAll("input")) inp.blur();
  recalc();
}

// ------------------------------------------------------------ 결과
function renderJudgmentBox(r) {
  const j = r.judgment;
  $("grade").replaceChildren(el("span", { class: `grade ${GRADE_CSS[j.grade]}` }, j.grade_label));
  const modeLabel = Object.fromEntries(modeSetting.choices.map((c) => [c.code, c.label]))[j.mode] || j.mode;
  $("judgment-rule").textContent = `${j.rule_label} 기준 · ${modeLabel}`;
  $("judgment-causes").textContent =
    j.grade === "pass" ? "모든 조건을 최악조건으로 충족합니다."
      : j.grade === "caution" ? `최악조건으로는 미충족이지만 RSS로는 충족: ${j.causes.join(", ")}`
        : j.grade === "incomplete" ? `계산하지 않은 조건이 있어 판정을 보류합니다: ${j.missing.join(", ")}`
          : `원인: ${j.causes.join(", ")}`;
  $("conditions").replaceChildren(...j.conditions.map((c) =>
    el("li", { class: COND_CSS[c.status] },
      el("span", { class: "tag" }, c.status_label),
      el("span", {}, el("strong", {}, c.label), ` · ${c.rule}`, el("br"),
        el("span", { class: "help" }, c.detail),
        c.status === "ok" ? null : el("span", { class: "help" }, ` → ${c.cause}`)))));
  const ms = r.mode;
  const box = $("mode-source");
  box.title = ms.source;
  box.replaceChildren(`적용: ${modeLabel} · ${SOURCE_ORIGINS[ms.origin] || ms.origin}`);
}

function card(label, value, sub, ok) {
  return el("div", { class: `tile ${ok ? "" : "bad"}` },
    el("div", { class: "tile-label" }, label),
    el("div", { class: "tile-value" }, value),
    el("div", { class: "tile-sub" }, sub));
}

function renderResults(r) {
  $("res").hidden = !r.clearance;          // 양측 압입형: 슬라이딩측 틈새가 없다
  if (!r.clearance) {
    $("notes").replaceChildren();
    $("press-notes").prepend(...r.notes.map((n) => el("li", {}, n)));
    return;
  }
  if (r.press) { renderOneSideSliding(r); return; }
  const c = r.clearance, cr = c.criteria;
  const minPair = c.pairs.reduce((a, b) => (b.C_min_eff < a.C_min_eff ? b : a));
  const okText = (ok) => (ok ? "충족" : "미충족");
  const lat = c.lateral, ver = c.vertical, ov = c.overlap;
  const minCrit = cr.c_insert || cr.c_req;             // 경첩: 최소 삽입 틈새, 슬라이딩: 최소 요구 유격
  const latOk = lat.max_eff <= cr.c_allow.value + 1e-9;
  const minOk = minPair.C_min_eff >= minCrit.value - 1e-9, ovOk = ov.min_eff >= cr.o_req.value - 1e-9;
  const formText = c.form && c.form.applied ? ` · 진직도·비틀림 −${mm(c.form.total)} 포함` : "";
  $("tiles").replaceChildren(
    card(cr.c_insert ? "최소 삽입 틈새 (보정 후)" : "최소 틈새 (보정 후)", `${mm(minPair.C_min_eff)} mm`,
      `${minPair.label} · ${minCrit.label} ${mm(minCrit.value)} 이상 · ${okText(minOk)}${minPair.C_min_eff < 0 ? " (간섭)" : ""}${formText}`, minOk),
    card(cr.c_insert ? "최대 흔들림 (보정 후)" : "최대 좌우 흔들림 (보정 후)", `${mm(lat.max_eff)} mm`,
      `${lat.governing === "C1" ? "머리 C₁" : "목 C₂"}에서 멈춤 · ${cr.c_allow.label} ${mm(cr.c_allow.value)} 이하 · ${okText(latOk)}`, latOk),
    ver ? card("최대 위아래 흔들림 (보정 후)", `${mm(ver.max_eff)} mm`,
      `C₃ · ${cr.c_allow.label} ${mm(cr.c_allow.value)} 이하 · ${okText(ver.max_eff <= cr.c_allow.value + 1e-9)}`,
      ver.max_eff <= cr.c_allow.value + 1e-9) : "",
    card("최소 겹침량 (보정 후, 한쪽)", `${mm(ov.min_eff)} mm`,
      `기준 ${mm(cr.o_req.value)} 이상 · ${okText(ovOk)} · 한쪽으로 치우치면 ${mm(ov.offset_min_eff)} (참고)`, ovOk));

  const neg = (v) => el("td", { class: `num right${v < 0 ? " neg" : ""}` }, mm(v), v < 0 ? " 간섭" : "");
  $("pair-rows").replaceChildren(...c.pairs.map((p) => el("tr", {},
    el("th", { scope: "row" }, p.label, el("div", { class: "sub" },
      `슬롯 ${p.surface === "inner" ? "채널 안쪽" : "바깥면"} 두께 적용 · 보정 −${mm(p.coat.reduce_min)} ~ −${mm(p.coat.reduce_max)}`
      + (p.form_delta ? ` · 진직도·비틀림 −${mm(p.form_delta)} (최소만)` : ""))),
    el("td", { class: "num right" }, mm(p.C_nom)),
    neg(p.C_min), el("td", { class: "num right" }, mm(p.C_max)),
    neg(p.C_min_eff), el("td", { class: "num right" }, mm(p.C_max_eff)),
    neg(p.rss_min), el("td", { class: "num right" }, mm(p.rss_max)))),
  el("tr", {},
    el("th", { scope: "row" }, "겹침량 (R₁ − H₂) / 2", el("div", { class: "sub" }, "한쪽 · 표면처리만큼 늘어남")),
    el("td", { class: "num right" }, mm(ov.nom)),
    neg(ov.min), el("td", { class: "num right" }, "—"),
    neg(ov.min_eff), el("td", { class: "num right" }, mm(ov.max_eff)),
    neg(ov.rss_min), el("td", { class: "num right" }, mm(ov.rss_max))));

  const warnings = Object.values(r.finishes).flatMap((f) => (Array.isArray(f.warnings) ? f.warnings : []));
  $("notes").replaceChildren(...[...r.notes, ...warnings].map((n) => el("li", {}, n)));
}

// ------------------------------------------------------------ 편측 압입형
const okText = (ok) => (ok ? "충족" : "미충족");
const condOk = (r, key) => r.judgment.conditions.find((c) => c.key === key)?.worst === true;

function pairRows(r) {
  const c = r.clearance;
  const neg = (v) => el("td", { class: `num right${v < 0 ? " neg" : ""}` }, mm(v), v < 0 ? " 간섭" : "");
  $("pair-rows").replaceChildren(...c.pairs.map((p) => el("tr", {},
    el("th", { scope: "row" }, p.label, el("div", { class: "sub" },
      `슬롯 ${p.surface === "inner" ? "채널 안쪽" : "바깥면"} 두께 적용 · 보정 −${mm(p.coat.reduce_min)} ~ −${mm(p.coat.reduce_max)}`)),
    el("td", { class: "num right" }, mm(p.C_nom)),
    neg(p.C_min), el("td", { class: "num right" }, mm(p.C_max)),
    neg(p.C_min_eff), el("td", { class: "num right" }, mm(p.C_max_eff)),
    neg(p.rss_min), el("td", { class: "num right" }, mm(p.rss_max)))));
}

function renderOneSideSliding(r) {
  const s = r.press.sliding, ov = r.clearance.overlap;
  $("res-h").textContent = "슬라이딩측 · 틈새";
  const asm = condOk(r, "slide_assembly_ok"), fit = condOk(r, "glass_fit_ok");
  $("tiles").replaceChildren(
    card("최소 틈새 (보정 후)", `${mm(s.min_eff)} mm`, `조립 가능 0 이상 · ${okText(asm)}${s.min_eff < 0 ? " (간섭)" : ""}`, asm),
    card("틈새 변동 폭 ΔC", `${mm(s.delta_C)} mm`,
      `좌우 ${mm(s.lat_min_eff)}~${mm(s.lat_max_eff)} + 유리 2×${mm(s.t_glass)} + 가스켓 2×${mm(s.t_gasket)} · `
      + `압축 허용 범위 ${mm(s.compression_allow)} 이하 · ${okText(fit)} · RSS ${mm(s.delta_C_rss)}`, fit),
    card("최소 겹침량 (참고)", `${mm(ov.min_eff)} mm`, "편측 압입형 판정에는 쓰지 않음 (압입측 훅이 결합을 붙잡음)", true));
  pairRows(r);
  const warnings = Object.values(r.finishes).flatMap((f) => (Array.isArray(f.warnings) ? f.warnings : []));
  $("notes").replaceChildren(...[...r.notes, ...warnings, "가스켓이 슬라이딩측 틈새를 흡수하므로 최대 틈새 절대값이 아니라 변동 폭 ΔC로 판정합니다."]
    .map((n) => el("li", {}, n)));
}

function renderSides(r) {
  const p = r.press;
  $("sides").hidden = !p || !p.sliding;    // 양측 요약은 편측 압입형만
  $("press").hidden = !p;
  if (!p || !p.sliding) { $("res-h").textContent = "틈새와 겹침량"; return; }
  const s = p.sliding, u = p.undercut, v = p.values, st = p.stack;
  const row = (k, val) => [el("dt", {}, k), el("dd", {}, val)];
  $("side-slide").replaceChildren(
    ...row("조립", `최소 틈새 ${mm(s.min_eff)} mm ≥ 0 · ${okText(condOk(r, "slide_assembly_ok"))}`),
    ...row("유리 밀착", `ΔC ${mm(s.delta_C)} ≤ ${mm(s.compression_allow)} mm · ${okText(condOk(r, "glass_fit_ok"))}`),
    ...row("걸림 방향 유격", `최대 좌우 ${mm(s.lat_max_eff)} mm → T_y에 ±${mm(st.components[3].worst)}`));
  $("side-press").replaceChildren(
    ...row("실제 걸림량", `${mm(u.y_act_min)} ~ ${mm(u.y_act_max)} mm (허용 ${mm(v.y_min)} ~ ${mm(v.y_max)})`),
    ...row("공칭", `${u.source === "auto" ? "자동 적용" : "도면 값"} · 도면 ${mm(u.y_drawing)} mm (표면처리 후 ${mm(u.y_center)})`),
    ...row("공차 누적", `T_y ±${mm(st.T_y)} mm (RSS ±${mm(st.T_y_rss)})`),
    ...row("손 조립", `y_max에서 ${mm(p.insertion.W_ins_per_mm)} N/mm ≤ ${mm(v.hand_limit)} · ${okText(condOk(r, "hand_ok"))}`));
}

function renderPress(r) {
  const p = r.press;
  if (!p) return;
  const u = p.undercut, v = p.values, st = p.stack, d = p.deformation;
  $("press-h").textContent = p.sliding ? "압입측 · 훅 걸림량" : "훅 걸림량 (양측 압입형, 두 훅 같은 형상)";
  $("press-lead").textContent = `${p.alloy} · 훅 걸림량은 재질(규격 최소값)과 훅 길이·두께로 자동 계산합니다. `
    + `공칭 걸림량 방식: ${p.method.code === "B" ? "B. 최소 확보 (y_min + T_y)" : "A. 범위 가운데"}`;
  const minOk = condOk(r, "undercut_min_ok"), maxOk = condOk(r, "undercut_max_ok");
  $("press-tiles").replaceChildren(
    card("걸림량 허용 범위", `${mm(v.y_min)} ~ ${mm(v.y_max)} mm`,
      `y_min = max(y_ret ${mm(v.y_ret)}, 최소 ${mm(v.y_min_std)}) · y_max는 허용 소성 변형률 ${(v.eps_p_allow * 100).toFixed(1)}%`,
      condOk(r, "range_ok")),
    card("실제 걸림량 (표면처리 포함)", `${mm(u.y_act_min)} ~ ${mm(u.y_act_max)} mm`,
      `중심 ${mm(u.y_center)} ± T_y ${mm(st.T_y)} · 최소 ${okText(minOk)} · 최대 ${okText(maxOk)}`, minOk && maxOk),
    card(u.source === "auto" ? "도면에 넣을 공칭 걸림량" : "도면 공칭 걸림량", `${mm(u.y_drawing)} mm`,
      u.source === "auto" ? `자동 적용 공칭 ${mm(u.y_center)} − 표면처리 중앙값 ${mm(st.coat_center)}` : `표면처리 중앙값 +${mm(st.coat_center)}`, true),
    card("잔류 걸림량 (실제 최소에서)", `${mm(d.act_min.y_eff)} mm`,
      `요구 ${mm(v.y_req)} 이상 · 최대 확보 가능 K_sb·y_e ${mm(v.y_eff_max)} · ${okText(condOk(r, "retention_possible"))}`,
      condOk(r, "retention_possible")),
    card("영구 변형량 (실제 최대에서)", `${mm(d.act_max.y_p)} mm`, "알루미늄 압입형은 영구 변형이 정상 (불합격 사유 아님)", true),
    card("삽입력 W_ins (y_max)", `${mm(p.insertion.W_ins_per_mm)} N/mm`,
      `손 조립 한계 ${mm(v.hand_limit)} 이하 · ${okText(condOk(r, "hand_ok"))} · 실제 최대에서 ${mm(p.insertion_act.W_ins_per_mm)}`,
      condOk(r, "hand_ok")));
  $("stack-rows").replaceChildren(
    ...st.components.map((c) => el("tr", {}, el("td", {}, c.label), el("td", { class: "num right" }, mm(c.worst)),
      el("td", { class: "num right" }, mm(c.rss_term)), el("td", { class: "muted src", title: c.source }, c.source.split(":")[0]))),
    el("tr", {}, el("th", { scope: "row" }, "합계"), el("td", { class: "num right" }, el("strong", {}, mm(st.T_y))),
      el("td", { class: "num right" }, `√Σ² = ${mm(st.T_y_rss)}`), el("td", {})));
  $("press-notes").replaceChildren(...[
    "y_max는 곡률이 훅 전체에 고르게 분포한다고 본 1차 근사입니다. 소성이 생기면 변형이 뿌리에 몰려 실제 뿌리 변형률이 더 클 수 있으므로 사내 압입 시험으로 먼저 확인하세요.",
    "한 번 조립하면 훅이 원래 모양으로 돌아오지 않습니다. 분해 후 재조립하면 걸림량과 이탈력이 줄어듭니다.",
    p.sliding ? "유리를 꼭 맞게 잡는지는 영구 변형량만큼 바뀐 훅 위치로 확인해야 합니다 (가스켓 압축량 확인은 유리 홈 치수 입력과 함께 다음 단계에서)." : "",
  ].filter(Boolean).map((n) => el("li", {}, n)));
}

// ------------------------------------------------------------ 기여도·권장안 (8단계)
const KEY_LABELS = {
  C_min_eff: "최소 틈새 (보정 후)", lateral_max_eff: "최대 좌우 흔들림", vertical_max_eff: "최대 위아래 흔들림",
  overlap_min_eff: "최소 겹침량", delta_C: "틈새 변동 폭 ΔC", T_y: "걸림량 공차 누적 T_y",
  y_act_min: "실제 최소 걸림량", y_act_max: "실제 최대 걸림량", y_max: "최대 걸림량 y_max", W_ins_per_mm: "삽입력 (N/mm)",
};

function renderContribution(r) {
  const c = r.contribution;
  const groups = [...c.groups].sort((a, b) => (b.key === c.focus) - (a.key === c.focus));
  $("contrib").replaceChildren(...groups.map((g) => el("div", { class: `contrib-group${g.key === c.focus ? " focus" : ""}` },
    el("h4", {}, g.label, el("span", { class: "help" }, ` · ${g.total_label} ${mm(g.total)} mm`),
      g.key === c.focus ? [" ", badge("판정에 걸린 묶음", "dirty")] : null),
    ...g.items.map((i) => el("div", { class: "contrib-row", title: `${i.label}: ${mm(i.worst)} mm` },
      el("span", {}, i.label),
      el("div", { class: "contrib-bar", role: "img", "aria-label": `${i.label} ${i.worst_pct.toFixed(0)}%` },
        el("span", { style: `width:${Math.max(i.worst_pct, 0.5).toFixed(1)}%` })),
      el("span", { class: "contrib-val" }, `${i.worst_pct.toFixed(0)}% · ${mm(i.worst)} mm`
        + (i.rss_pct === null ? " · RSS 미포함" : ` · RSS ${i.rss_pct.toFixed(0)}%`)))))));
}

function applyChangesToDims(dims, changes) {
  for (const c of changes) {
    const d = (dims[c.fid] = dims[c.fid] || {});
    if (c.what === "nominal") d.nominal = c.to;
    else if (c.what === "grade") { delete d.tol_plus; delete d.tol_minus; d.grade = c.to; }
    else if (c.what === "tol") { d.tol_plus = c.to; d.tol_minus = c.to; delete d.general_tolerance; }
  }
  return dims;
}

async function applyProposal(p) {
  try {
    const dims = applyChangesToDims(JSON.parse(JSON.stringify(last.dimensions)), p.changes);
    await api("PATCH", `/api/projects/${encodeURIComponent(PID)}/joints/${encodeURIComponent(JID)}`, { dimensions: dims });
    for (const c of p.changes) delete trialTol[c.fid];
    await recalc();
    flash(`권장안 '${p.title}'을(를) 결합부에 임시 저장했습니다. 커밋은 프로젝트 목록에서 합니다.`);
  } catch (e) { showError($("advice-err"), e); }
}

function renderAdvice(r) {
  clearBox($("advice-err"));
  if (r.judgment.grade === "pass") {
    $("advice").replaceChildren(el("p", { class: "notice" }, "모든 조건을 최악조건으로 충족합니다. 권장안이 필요 없습니다."));
    return;
  }
  if (!r.advice.length) {
    $("advice").replaceChildren(el("p", { class: "help" }, "자동으로 만들 수 있는 권장안이 없습니다. 기여도가 큰 항목부터 검토하세요."));
    return;
  }
  const cur = r.current;
  $("advice").replaceChildren(...r.advice.map((p, idx) => {
    const exp = p.expected;
    const rows = p.changes.map((c) => el("tr", {},
      el("td", {}, c.label), el("td", { class: "num right" }, c.from_text), el("td", { class: "num right" }, el("strong", {}, c.to_text)),
      el("td", { class: `num right delta ${c.delta > 0 ? "up" : c.delta < 0 ? "down" : ""}` },
        c.delta === null || c.delta === undefined ? "—" : `${c.delta > 0 ? "+" : ""}${mm(c.delta)}`)));
    const keys = exp && exp.summary ? Object.keys(KEY_LABELS).filter((k) => k in exp.summary && k in cur) : [];
    const compare = keys.length ? el("div", { class: "table-wrap" }, el("table", {},
      el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "대표 수치 (mm)"), el("th", { scope: "col", class: "right" }, "지금"),
        el("th", { scope: "col", class: "right" }, "적용 후 예상"))),
      el("tbody", {}, ...keys.map((k) => el("tr", {}, el("td", {}, KEY_LABELS[k]),
        el("td", { class: "num right" }, mm(cur[k])), el("td", { class: "num right" }, mm(exp.summary[k]))))))) : null;
    const btn = p.changes.length
      ? el("button", { type: "button", class: idx === 0 ? "primary small" : "small", onclick: () => applyProposal(p) },
        "이 안 적용 (임시 저장)")
      : null;
    return el("article", { class: "proposal" },
      el("div", { class: "title-row" },
        el("h4", {}, `${idx + 1}. ${p.title}`),
        exp ? el("span", {}, "적용 후 예상 ", el("span", { class: `grade ${GRADE_CSS[exp.grade] || "incomplete"}` }, exp.grade_label),
          exp.causes.length ? el("span", { class: "help" }, ` (${exp.causes.join(", ")})`) : null) : null),
      el("p", { class: "help" }, p.why),
      p.changes.length ? el("div", { class: "table-wrap" }, el("table", {},
        el("thead", {}, el("tr", {}, ...["바꿀 치수", "지금", "권장", "변경량"].map((h, i) =>
          el("th", { scope: "col", class: i ? "right" : "" }, h)))),
        el("tbody", {}, ...rows))) : null,
      compare,
      el("p", { class: "help mono", title: "권장안을 만든 규칙" }, p.rule),
      btn);
  }));
}

function renderTrace(r) {
  $("trace-count").textContent = `${r.joint.name} · ${r.joint.label} · 계산 ${r.trace.length}줄 · 판정 ${r.judgment.grade_label}`;
  const show = (v, uom) => (typeof v === "boolean" ? (v ? "예" : "아니오")
    : typeof v === "number" ? `${uom === "mm" ? v.toFixed(3) : v}${uom ? " " + uom : ""}` : String(v));
  $("trace-rows").replaceChildren(...r.trace.map((e) =>
    el("tr", {},
      el("td", {}, el("strong", {}, e.label), el("div", { class: "sub mono" }, `${e.unit} · ${e.key}`),
        e.note ? el("div", { class: "sub" }, e.note) : null),
      el("td", { class: "mono" }, e.formula),
      el("td", { class: "mono" }, e.substituted),
      el("td", { class: "num right" }, show(e.value, e.uom)),
      el("td", { class: "muted" }, e.provisional ? badge("임시값", "prov") : null,
        ...e.sources.map((s) => el("div", { class: "sub" }, s))))));
}

function renderGradeBar(r) {
  const g = r.tolerance_grade;
  const box = $("grade-default");
  box.title = g.source;
  box.replaceChildren(`기본 공차 등급: ${g.label} · ${SOURCE_ORIGINS[g.origin] || g.origin}`,
    g.provisional ? " " : "", g.provisional ? badge("임시값", "prov") : "",
    el("span", { class: "sr-only" }, ` (${g.source})`));
}

function renderGeneralClass(r) {
  const box = $("general-class");
  const used = r.tolerances.some((t) => t.origin === "general");
  box.hidden = !used;
  if (!used) return;
  const g = r.general_class;
  box.title = g.source;
  box.replaceChildren(`하드웨어 일반공차: ${g.label} · ${SOURCE_ORIGINS[g.origin] || g.origin}`,
    g.provisional ? " " : "", g.provisional ? badge("임시값", "prov") : "",
    el("span", { class: "sr-only" }, ` (${g.source})`));
}

// 부품 이름 · 합금 번호(하드웨어는 재질). 둘 다 없으면 이름만
function partText(p) {
  const what = p.alloy_code || p.material;
  return what ? `${p.name} · ${what}` : p.name;
}

function setAllGrades(grade) {
  for (const t of last.tolerances) if (t.kind) trialTol[t.fid] = { grade };
  recalc();
}

function renderAll(r) {
  $("prov-note").hidden = !r.provisional;
  renderGradeBar(r);
  renderGeneralClass(r);
  renderSides(r);
  renderPress(r);
  renderContribution(r);
  renderAdvice(r);
  renderJudgmentBox(r);
  renderResults(r);
  renderFinishInfo(r);
  updateTolRows(r);
  renderTrace(r);
}

function flash(text) {
  const box = $("page-err");
  box.hidden = false;
  box.replaceChildren(el("p", { class: "notice", role: "status" }, text));
  setTimeout(() => { if (box.firstChild?.textContent === text) clearBox(box); }, 5000);
}

// ------------------------------------------------------------ 시작
async function start() {
  if (!PID || !JID) {
    showError($("page-err"), { message: "프로젝트와 결합부를 지정해야 합니다. 프로젝트 상세 화면에서 '틈새 계산'으로 들어오세요." });
    return;
  }
  try {
    const [opts, settings] = await Promise.all([api("GET", "/api/finish-options"), api("GET", "/api/settings")]);
    finishOptions = opts;
    modeSetting = settings.settings.find((s) => s.key === "judgment_mode");
    $("mode-choices").replaceChildren(...modeSetting.choices.map((x) =>
      el("label", { class: "choice" },
        el("input", { type: "radio", name: "mode", value: x.code, checked: x.code === modeSetting.value }),
        el("span", {}, el("strong", {}, x.label), x.code === modeSetting.value ? el("small", {}, "저장된 기본값") : null))));
    // 보고서에서 돌아올 때 그 보고서의 판정 방식을 그대로 고른다
    const back = query("mode");
    const chosen = modeSetting.choices.some((c) => c.code === back) && back !== modeSetting.value ? back : "";
    if (chosen) document.querySelector(`input[name="mode"][value="${chosen}"]`).checked = true;
    const r = await api("POST", `/api/projects/${encodeURIComponent(PID)}/joints/${encodeURIComponent(JID)}/clearance`,
      chosen ? { mode: chosen } : {});
    last = r;
    const what = r.joint.method === "two_side_press" ? "걸림량 계산" : "틈새 계산";
    document.title = `${r.joint.name} ${what} · 공차 계산기`;
    $("title").textContent = `${what} · ${r.joint.name}`;
    $("crumb-project").textContent = r.project.name;
    $("crumb-project").href = `/project.html?id=${encodeURIComponent(PID)}`;
    $("crumb-joint").textContent = `${r.joint.name} ${what}`;
    updateReportLink(chosen);
    $("history-link").href = `/history.html?pid=${encodeURIComponent(PID)}&jid=${encodeURIComponent(JID)}`;
    $("joint-summary").replaceChildren(
      el("dt", {}, "결합 방식"), el("dd", {}, r.joint.label),
      el("dt", {}, "슬롯 (A)"), el("dd", {}, partText(r.parts.slot)),
      el("dt", {}, "결합 상대 (B)"), el("dd", {}, partText(r.parts.mate)),
      el("dt", {}, "치수"), el("dd", {}, el("a", { href: `/joint.html?pid=${encodeURIComponent(PID)}&jid=${encodeURIComponent(JID)}` }, "결합부 정의 마법사에서 수정")));
    for (const role of Object.keys(ROLES)) {
      finishForm(role, r.parts[role]);
      setFinishForm(role, r.parts[role].finish);
    }
    buildTolRows(r);
    $("body").hidden = false;
    renderAll(r);
  } catch (e) {
    showError($("page-err"), e);
    if (e.code === "DIMENSIONS_MISSING" || e.code === "DIMENSIONS_INVALID") {
      $("page-err").append(el("p", {}, el("a", { class: "btn small", href: `/joint.html?pid=${encodeURIComponent(PID)}&jid=${encodeURIComponent(JID)}` }, "결합부 정의 마법사로")));
    }
  }
}

wireDialog("fig-dialog", "fig-open", "fig-close");      // 단면 치수 이미지
wireDialog("trace-dialog", "trace-open", "trace-close"); // 계산식 보기
$("mode-choices").addEventListener("change", recalc);
$("save-finish").addEventListener("click", saveFinish);
$("reset-finish").addEventListener("click", resetFinish);
$("save-tol").addEventListener("click", saveTol);
$("reset-tol").addEventListener("click", resetTol);
for (const b of document.querySelectorAll("[data-all-grade]")) {
  b.addEventListener("click", () => setAllGrades(b.dataset.allGrade));
}
start();
