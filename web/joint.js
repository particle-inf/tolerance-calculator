// 결합부 정의 마법사 (4단계): 결합 대상 → 결합 방식 → 이름·부품 → 치수 → 확인·저장.
// 입력 항목은 서버의 JointTypeSelector가 정하고, 치수 검사는 DimensionInput이 한다. 이 화면은 입력과 표시만 한다.
"use strict";

const WIZ_PID = query("pid");
const WIZ_JID = query("jid");
const WIZ_BASE = `/api/projects/${encodeURIComponent(WIZ_PID || "")}`;
const STEPS = ["결합 대상", "결합 방식", "이름·부품", "치수", "확인·저장"];

const wiz = {
  step: 1, project: null, types: null, original: null,
  target: "", method: "", template: null, dims: {}, check: null, skipDims: false,
};
let checkTimer = null;

// ---------------------------------------------------------------- 단계 이동
function canLeave(step) {
  if (step === 1) return !!wiz.target;
  if (step === 2) return !!wiz.method;
  if (step === 3) return $("joint-name").value.trim() && $("joint-slot").value && $("joint-mate").value;
  if (step === 4) return wiz.skipDims || (wiz.check && wiz.check.ok);
  return true;
}

function go(step) {
  wiz.step = step;
  for (let i = 1; i <= STEPS.length; i++) $(`step-${i}`).hidden = i !== step;
  $("prev").hidden = step === 1;
  $("next").hidden = step === STEPS.length;
  $("save").hidden = step !== STEPS.length;
  $("skip-dims").hidden = step !== 4;
  if (step === 2) renderMethods();
  if (step === 3) renderParts();
  if (step === 4) loadTemplate();
  if (step === 5) renderSummary();
  renderStepper();
  updateNext();
  $(`step-${step}`).querySelector("h2").focus?.();
}

function updateNext() {
  $("next").disabled = !canLeave(wiz.step);
}

function renderStepper() {
  $("stepper").replaceChildren(...STEPS.map((label, i) => {
    const n = i + 1;
    const reachable = n < wiz.step || (n === wiz.step + 1 && canLeave(wiz.step));
    return el("li", { class: n === wiz.step ? "current" : n < wiz.step ? "done" : "" },
      n === wiz.step
        ? el("span", { "aria-current": "step" }, `${n}. ${label}`)
        : el("button", { type: "button", class: "link", disabled: !reachable && n > wiz.step, onclick: () => go(n) }, `${n}. ${label}`));
  }));
}

// ---------------------------------------------------------------- 1·2. 대상·방식
function radioCards(box, name, items, current, onPick) {
  $(box).replaceChildren(...items.map((it) =>
    el("label", { class: "choice" },
      el("input", { type: "radio", name, value: it.code, checked: it.code === current,
        onchange: () => onPick(it.code) }),
      el("span", {}, el("strong", {}, it.label), it.hint ? el("small", {}, it.hint) : null))));
}

function renderTargets() {
  radioCards("target-choices", "target", wiz.types.targets, wiz.target, (code) => {
    if (code !== wiz.target) { wiz.target = code; wiz.method = ""; }
    updateNext(); renderStepper();
  });
}

function renderMethods() {
  const label = wiz.types.targets.find((t) => t.code === wiz.target).label;
  const items = wiz.types.methods[wiz.target];
  $("method-help").textContent = `${label}에서 고를 수 있는 ${items.length}가지입니다.`;
  radioCards("method-choices", "method", items, wiz.method, (code) => {
    wiz.method = code; updateNext(); renderStepper();
  });
}

// ---------------------------------------------------------------- 3. 이름·부품
function partOption(p) {
  return el("option", { value: p.id }, `${p.name} · ${p.alloy_code || p.material}`);
}

async function renderParts() {
  const parts = wiz.project.parts;
  const slots = parts.filter((p) => p.kind === "slot_extrusion");
  const mates = parts.filter((p) => p.kind === wiz.target);
  const targetLabel = wiz.types.targets.find((t) => t.code === wiz.target).label;
  $("mate-label").textContent = `결합 상대 (${targetLabel})`;
  const keepSlot = $("joint-slot").value || wiz.original?.slot_part_id;
  const keepMate = $("joint-mate").value || wiz.original?.mate_part_id;
  $("joint-slot").replaceChildren(...slots.map(partOption));
  $("joint-mate").replaceChildren(...mates.map(partOption));
  if (slots.some((p) => p.id === keepSlot)) $("joint-slot").value = keepSlot;
  if (mates.some((p) => p.id === keepMate)) $("joint-mate").value = keepMate;
  const missing = [!slots.length && "슬롯 압출물", !mates.length && targetLabel].filter(Boolean);
  $("parts-missing").hidden = !missing.length;
  $("parts-missing").replaceChildren(missing.length ? `${missing.join(", ")} 부품이 없습니다. ` : "",
    missing.length ? el("a", { href: `/project.html?id=${encodeURIComponent(WIZ_PID)}` }, "프로젝트 상세에서 부품을 먼저 등록하세요.") : "");
  updateNext();
  renderMaterials();
}

async function renderMaterials() {
  const pick = (id) => wiz.project.parts.find((p) => p.id === id);
  const cards = [];
  for (const [role, id] of [["기준 부품", $("joint-slot").value], ["결합 상대", $("joint-mate").value]]) {
    const p = pick(id);
    if (!p) continue;
    if (!p.alloy_code) {
      cards.push(el("div", { class: "card pad" }, el("h3", {}, `${role}: ${p.name}`),
        el("p", { class: "help" }, `하드웨어 재질 ${p.material} · 압출 공차 대신 도면 공차를 씁니다.`)));
      continue;
    }
    try {
      const m = await api("GET", `/api/material-lookup?code=${encodeURIComponent(p.alloy_code)}`);
      cards.push(el("div", { class: "card pad" }, el("h3", {}, `${role}: ${p.name} · ${m.alloy} `, m.provisional ? badge("임시값", "prov") : null),
        el("div", { class: "table-wrap" }, el("table", {},
          el("thead", {}, el("tr", {}, ...["두께 구간 (mm)", "E (MPa)", "σ_y (MPa)", "σ_u (MPa)", "A (%)"].map((h) => el("th", { scope: "col" }, h)))),
          el("tbody", {}, ...m.bands.map((b) => el("tr", {},
            el("td", {}, `${b.thickness_over_mm} 초과 ~ ${b.thickness_upto_mm} 이하`),
            el("td", { class: "num" }, b.value.E_MPa.toLocaleString("ko-KR")), el("td", { class: "num" }, b.value.sigma_y_MPa),
            el("td", { class: "num" }, b.value.sigma_u_MPa), el("td", { class: "num" }, b.value.elongation_pct))))))));
    } catch (e) {
      cards.push(el("div", { class: "card pad" }, el("h3", {}, `${role}: ${p.name}`), errorBox(e)));
    }
  }
  $("materials").replaceChildren(...cards);
}

// ---------------------------------------------------------------- 4. 치수
async function loadTemplate() {
  try {
    const tpl = await api("GET", `/api/joint-template?target=${wiz.target}&method=${wiz.method}`);
    if (!wiz.template || wiz.template.rule !== tpl.rule) {
      const sameAsSaved = wiz.original && `${wiz.original.target}/${wiz.original.method}` === tpl.rule;
      wiz.dims = sameAsSaved ? structuredClone(wiz.original.dimensions || {}) : {};
    }
    wiz.template = tpl;
    renderDims();
    checkDims();
  } catch (e) { showError($("page-err"), e); }
}

function partName(sec) {
  const pick = (id) => wiz.project.parts.find((p) => p.id === id)?.name;
  return sec.part === "slot" ? pick($("joint-slot").value) : sec.part === "mate" ? pick($("joint-mate").value) : "";
}

function setDim(fid, patch) {
  wiz.dims[fid] = { ...(wiz.dims[fid] || {}), ...patch };
  wiz.skipDims = false;
  clearTimeout(checkTimer);
  checkTimer = setTimeout(checkDims, 250);
}

// 압출 치수의 공차 등급. 등급을 고르면 직접 덮어쓴 공차(tol_plus/tol_minus)는 없앤다 (틈새 화면과 같은 규칙).
function setGrade(fid, grade) {
  const d = { ...(wiz.dims[fid] || {}) };
  delete d.tol_plus; delete d.tol_minus;
  if (grade) d.grade = grade; else delete d.grade;
  wiz.dims[fid] = d;
  setDim(fid, {});
}

function setAllGrades(grade) {
  for (const sec of wiz.template.sections) {
    for (const f of sec.fields) if (f.dim_kind) setGrade(`${sec.name}.${f.key}`, grade);
  }
  renderDims();
}

function gradeLabel(code) {
  return wiz.types.extrusion_grades.find((g) => g.code === code)?.label || code;
}

function renderGradeDefault() {
  const g = wiz.types.default_grade;
  const box = $("wiz-grade-default");
  box.title = g.source;
  box.replaceChildren(`기본 공차 등급: ${g.label}`, g.provisional ? " " : "", g.provisional ? badge("임시값", "prov") : "");
  $("wiz-grade-bar").hidden = !wiz.template.sections.some((s) => s.fields.some((f) => f.dim_kind));
}

function fieldRow(sec, f) {
  const fid = `${sec.name}.${f.key}`;
  const cur = wiz.dims[fid] || {};
  const id = `d-${sec.name}-${f.key}`;
  const label = el("label", { for: id }, `${f.label}`, f.symbol ? el("span", { class: "sym" }, ` ${f.symbol}`) : null,
    f.unit ? el("span", { class: "help" }, ` (${f.unit})`) : null,
    f.not_in_calc ? " " : null, f.not_in_calc ? badge("현재 계산에 쓰지 않음", "neutral") : null,
    f.optional ? el("span", { class: "help" }, " · 선택") : null);
  const extras = [];
  let input;
  if (f.type === "bool") {
    input = el("input", { id, type: "checkbox", checked: cur.value ?? f.default ?? false,
      onchange: (ev) => setDim(fid, { value: ev.target.checked }) });
  } else if (f.type === "choice") {
    input = el("select", { id, onchange: (ev) => setDim(fid, { value: Number(ev.target.value) }) },
      el("option", { value: "" }, "선택"),
      ...f.choices.map((c) => el("option", { value: c.value, selected: cur.value === c.value }, c.label)));
  } else {
    const key = f.type === "angle" ? "value" : "nominal";
    input = el("input", { id, inputmode: "decimal", value: cur[key] ?? "",
      placeholder: f.default !== undefined ? `기본 ${f.default}` : f.placeholder || (f.optional ? "비워도 됨" : ""),
      oninput: (ev) => { setDim(fid, { [key]: ev.target.value.trim() }); toggleEmptyNotice(fid, ev.target.value); } });
    if (f.dim_kind) {
      extras.push(el("select", { "aria-label": `${f.label} 치수 종류`, onchange: (ev) => setDim(fid, { kind: ev.target.value }) },
        ...wiz.types.dim_kinds.map((k) => el("option", { value: k.code, selected: (cur.kind || f.dim_kind) === k.code }, k.label))));
      extras.push(el("select", { "aria-label": `${f.label} 공차 등급`, "data-grade": fid,
        onchange: (ev) => { setGrade(fid, ev.target.value); renderDims(); } },
        el("option", { value: "", selected: !cur.grade }, `기본 (${wiz.types.default_grade.label})`),
        ...wiz.types.extrusion_grades.map((g) => el("option", { value: g.code, selected: cur.grade === g.code }, g.label))));
      if (cur.tol_plus !== undefined && cur.tol_plus !== "") {
        extras.push(el("span", { class: "help" },
          `공차 덮어씀 +${cur.tol_plus} / −${cur.tol_minus} (등급보다 우선. 등급을 고르면 없어집니다)`));
      }
    }
    if (f.tolerance === "drawing") {
      const general = !!cur.general_tolerance;
      extras.push(el("span", { class: "tol" },
        el("input", { "aria-label": `${f.label} 위 편차 (+)`, inputmode: "decimal", placeholder: "+ 편차", value: cur.tol_plus ?? "",
          disabled: general, oninput: (ev) => setDim(fid, { tol_plus: ev.target.value.trim() }) }),
        el("input", { "aria-label": `${f.label} 아래 편차 (−)`, inputmode: "decimal", placeholder: "− 편차", value: cur.tol_minus ?? "",
          disabled: general, oninput: (ev) => setDim(fid, { tol_minus: ev.target.value.trim() }) }),
        el("label", { class: "inline" }, el("input", { type: "checkbox", checked: general,
          onchange: (ev) => { setDim(fid, { general_tolerance: ev.target.checked }); renderDims(); } }), "일반공차")));
    }
  }
  const help = [f.help, f.default_source ? `기본값 출처: ${f.default_source}` : null].filter(Boolean).join(" · ");
  // 비었을 때 안내 (예: 결합 길이를 비우면 진직도·비틀림 보정 없이 계산). 해당 결합 방식에서만 보인다
  const notice = f.empty_notice && f.empty_notice.methods.includes(wiz.method)
    ? el("p", { class: "field-notice", "data-empty-notice": fid, role: "note",
      hidden: !(cur.nominal === undefined || cur.nominal === "") }, f.empty_notice.text)
    : null;
  return el("div", { class: "dim-row", "data-fid": fid },
    label, el("div", { class: "dim-inputs" }, input, ...extras),
    notice,
    help ? el("p", { class: "help" }, help, f.default_provisional ? " " : null, f.default_provisional ? badge("임시값", "prov") : null) : null,
    el("p", { class: "field-err", id: `${id}-err`, hidden: true }));
}

function toggleEmptyNotice(fid, value) {
  const n = document.querySelector(`[data-empty-notice="${fid}"]`);
  if (n) n.hidden = String(value).trim() !== "";
}

function renderDims() {
  const tpl = wiz.template;
  $("dims-note").textContent = `${tpl.label}${tpl.note ? " · " + tpl.note : ""}`;
  renderGradeDefault();
  // 치수 그림 버튼: 이 결합 방식에 해당 입력 묶음이 있을 때만 보인다
  const has = (name) => tpl.sections.some((s) => s.name === name);
  $("slot-fig-open").hidden = !has("slot");
  $("slider-fig-open").hidden = !has("slider");
  $("dims-sections").replaceChildren(...tpl.sections.map((sec) =>
    el("fieldset", { class: "dim-section" },
      el("legend", {}, sec.label, partName(sec) ? el("span", { class: "help" }, ` · ${partName(sec)}`) : null),
      ...sec.fields.map((f) => fieldRow(sec, f)))));
  showFieldErrors();
}

async function checkDims() {
  try {
    wiz.check = await api("POST", "/api/dimensions/validate",
      { target: wiz.target, method: wiz.method, dimensions: wiz.dims });
  } catch (e) { wiz.check = null; showError($("page-err"), e); }
  showFieldErrors();
  updateNext();
  renderStepper();
}

function showFieldErrors() {
  for (const p of document.querySelectorAll(".field-err")) { p.hidden = true; p.textContent = ""; }
  for (const row of document.querySelectorAll(".dim-row")) row.classList.remove("has-err");
  const c = wiz.check;
  if (!c) { $("dims-summary").replaceChildren(); return; }
  for (const e of c.errors) {
    const row = document.querySelector(`.dim-row[data-fid="${e.section}.${e.key}"]`);
    if (!row) continue;
    row.classList.add("has-err");
    const p = row.querySelector(".field-err");
    p.hidden = false;
    p.textContent = p.textContent ? `${p.textContent} / ${e.message}` : e.message;
  }
  const missing = c.errors.filter((e) => e.code === "missing").length;
  const other = c.errors.length - missing;
  $("dims-summary").replaceChildren(c.ok
    ? el("p", { class: "notice" }, "치수 입력이 올바릅니다. 다음 단계로 넘어가세요.")
    : el("p", { class: "help" }, `남은 항목 ${missing}개${other ? ` · 확인할 항목 ${other}개` : ""}`),
    ...c.warnings.map((w) => el("p", { class: "help" }, w.message)));
}

// ---------------------------------------------------------------- 5. 확인·저장
function renderSummary() {
  const part = (id) => wiz.project.parts.find((p) => p.id === id);
  const t = wiz.types.targets.find((x) => x.code === wiz.target).label;
  const m = wiz.types.methods[wiz.target].find((x) => x.code === wiz.method).label;
  const row = (k, v) => [el("dt", {}, k), el("dd", {}, v)];
  $("summary").replaceChildren(
    ...row("결합부 이름", $("joint-name").value.trim()),
    ...row("결합 대상 · 방식", `${t} · ${m}`),
    ...row("기준 부품", part($("joint-slot").value)?.name || ""),
    ...row("결합 상대", part($("joint-mate").value)?.name || ""),
    ...row("치수", wiz.skipDims ? "나중에 입력 (치수 없이 저장)" : "입력됨"));
  const values = wiz.skipDims ? {} : (wiz.check?.values || {});
  const fields = Object.fromEntries((wiz.template?.sections || []).flatMap((s) => s.fields.map((f) => [`${s.name}.${f.key}`, f])));
  const kinds = Object.fromEntries(wiz.types.dim_kinds.map((k) => [k.code, k.label]));
  $("summary-dims").replaceChildren(...Object.entries(values).map(([fid, v]) => {
    const f = fields[fid] || { label: fid };
    const shown = v.nominal ?? (typeof v.value === "boolean" ? (v.value ? "예" : "아니오") : v.value);
    const tol = v.tol_plus !== undefined ? `+${v.tol_plus} / −${v.tol_minus}` : "";
    let extra = v.general_tolerance ? "일반공차" : tol;
    if (v.kind) {
      const grade = v.grade ? gradeLabel(v.grade) : `기본 (${wiz.types.default_grade.label})`;
      extra = `${kinds[v.kind]} · ${tol ? `공차 덮어씀 ${tol}` : grade}`;
    }
    return el("tr", {}, el("td", {}, `${f.label} ${f.symbol || ""}`), el("td", { class: "num right" }, shown), el("td", {}, extra));
  }));
}

async function save() {
  const body = {
    name: $("joint-name").value, slot_part_id: $("joint-slot").value, mate_part_id: $("joint-mate").value,
    target: wiz.target, method: wiz.method, note: $("joint-note").value,
    dimensions: wiz.skipDims ? {} : wiz.dims,
  };
  try {
    const r = WIZ_JID ? await api("PATCH", `${WIZ_BASE}/joints/${encodeURIComponent(WIZ_JID)}`, body)
      : await api("POST", `${WIZ_BASE}/joints`, body);
    location.href = `/project.html?id=${encodeURIComponent(WIZ_PID)}&saved=${encodeURIComponent(body.name.trim())}`;
  } catch (e) {
    showError($("save-err"), e);
  }
}

// ---------------------------------------------------------------- 시작
async function init() {
  if (!WIZ_PID) { showError($("page-err"), { code: "PROJECT_NOT_FOUND", message: "주소에 프로젝트 id가 없습니다." }); return; }
  try {
    const [types, project] = await Promise.all([api("GET", "/api/joint-types"), api("GET", WIZ_BASE)]);
    wiz.types = types;
    wiz.project = project;
    $("crumb-project").textContent = project.name;
    $("crumb-project").href = `/project.html?id=${encodeURIComponent(project.id)}`;
    $("cancel").href = $("crumb-project").href;
    if (WIZ_JID) {
      const j = project.joints.find((x) => x.id === WIZ_JID);
      if (!j) throw Object.assign(new Error("결합부가 없습니다"), { code: "JOINT_NOT_FOUND" });
      wiz.original = j;
      wiz.target = j.target; wiz.method = j.method;
      $("joint-name").value = j.name; $("joint-note").value = j.note || "";
      $("title").textContent = `결합부 수정: ${j.name}`;
      $("crumb-joint").textContent = j.name;
    }
    renderTargets();
    go(1);
  } catch (e) { showError($("page-err"), e); }
}

$("prev").addEventListener("click", () => go(wiz.step - 1));
$("next").addEventListener("click", () => { if (canLeave(wiz.step)) go(wiz.step + 1); });
$("skip-dims").addEventListener("click", () => { wiz.skipDims = true; go(5); });
$("save").addEventListener("click", save);
wireDialog("slot-fig-dialog", "slot-fig-open", "slot-fig-close");       // 슬롯 치수 이미지
wireDialog("slider-fig-dialog", "slider-fig-open", "slider-fig-close"); // 슬라이더 치수 이미지
for (const b of document.querySelectorAll("[data-wiz-grade]")) {
  b.addEventListener("click", () => setAllGrades(b.dataset.wizGrade));
}
for (const id of ["joint-name", "joint-slot", "joint-mate"]) {
  $(id).addEventListener("input", () => { updateNext(); renderStepper(); });
  $(id).addEventListener("change", () => { updateNext(); renderStepper(); if (id !== "joint-name") renderMaterials(); });
}
init();
