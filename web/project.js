// 프로젝트 상세 화면 (1단계, F1): 부품·결합부 등록·수정·복사·삭제와 커밋.
"use strict";

const PID = query("id");
const BASE = `/api/projects/${encodeURIComponent(PID || "")}`;
let meta = null;        // 부품 종류·결합 대상·방식
let project = null;     // 현재 프로젝트
let editingPart = null; // 수정 중인 부품 id (없으면 추가)
let editingJoint = null;
let newIds = new Set(); // 이번에 추가해 강조할 행

// ---------------------------------------------------------------- 그리기
function render() {
  const p = project;
  document.title = `${p.name} · 공차 계산기`;
  $("pname").textContent = p.name;
  $("crumb-name").textContent = p.name;
  $("ver-badge").replaceChildren(badge(`현재 v${p.current_version}`, "neutral"));
  $("state-badge").replaceChildren(statusBadge(p.dirty));
  $("versions-link").href = `/versions.html?id=${encodeURIComponent(p.id)}`;
  $("pdesc").hidden = !p.description;
  $("pdesc").textContent = p.description || "";

  // 커밋 안내
  $("commit-bar").hidden = !p.dirty;
  if (p.dirty) {
    const next = p.current_version + 1;
    $("commit-title").textContent = `v${p.current_version} 이후 바뀐 내용이 있습니다`;
    const lines = diffSentences(p.pending);
    $("commit-summary").textContent = `${lines.length ? lines.join(" · ") + ". " : ""}커밋하면 v${next}로 저장됩니다.`;
    $("commit-btn").textContent = `커밋 (v${next})`;
  }

  // 부품
  $("parts-count").textContent = p.parts.length;
  $("parts-empty").hidden = p.parts.length > 0;
  $("parts-rows").replaceChildren(...p.parts.map((part) => {
    const inUse = part.used_by.length > 0;
    const reasonId = `inuse-${part.id}`;
    return el("tr", { class: newIds.has(part.id) ? "new" : null },
      el("td", { style: "font-weight:600" }, part.name, part.note ? el("div", { class: "sub" }, part.note) : null),
      el("td", {}, part.kind_label),
      el("td", { class: "mono" }, part.alloy_code || part.material || ""),
      el("td", { class: "muted" }, inUse ? `${part.used_by.length}개` : "없음"),
      el("td", {}, el("div", { style: "display:flex; flex-direction:column; align-items:flex-end; gap:4px" },
        el("div", { class: "row-actions" },
          el("button", { type: "button", class: "small", onclick: () => openPartForm(part) }, "수정"),
          el("button", { type: "button", class: "small", onclick: () => copyItem("parts", part) }, "복사"),
          el("button", {
            type: "button", class: "small danger", disabled: inUse,
            "aria-describedby": inUse ? reasonId : null, onclick: () => deleteItem("parts", part),
          }, "삭제")),
        inUse ? el("span", { id: reasonId, class: "help", style: "font-size:12px" },
          `결합부에서 쓰는 중이라 삭제할 수 없음: ${part.used_by.join(", ")}`) : null)),
    );
  }));

  // 결합부
  $("joints-count").textContent = p.joints.length;
  $("joints-empty").hidden = p.joints.length > 0;
  $("joints-rows").replaceChildren(...p.joints.map((j) =>
    el("tr", { class: newIds.has(j.id) ? "new" : null },
      el("td", { style: "font-weight:600" }, j.name,
        newIds.has(j.id) ? el("span", { class: "badge current", style: "margin-left:6px; font-size:11px" }, "새로 추가") : null,
        j.note ? el("div", { class: "sub" }, j.note) : null),
      el("td", {}, j.slot_part_name),
      el("td", {}, j.mate_part_name),
      el("td", {}, j.target_label),
      el("td", {}, j.method_label),
      el("td", {}, el("div", { class: "row-actions" },
        el("button", { type: "button", class: "small", onclick: () => openJointForm(j) }, "수정"),
        el("button", { type: "button", class: "small", onclick: () => copyItem("joints", j) }, "복사"),
        el("button", { type: "button", class: "small danger", onclick: () => deleteItem("joints", j) }, "삭제"))),
    )));
}

function showPageError(e) {
  showError($("page-err"), e);
  $("page-err").scrollIntoView({ block: "nearest" });
}

function setProject(p, addedId) {
  project = p;
  if (addedId) newIds.add(addedId);
  clearBox($("page-err"));
  render();
}

// ---------------------------------------------------------------- 공통 동작
async function copyItem(kind, item) {
  try {
    const r = await api("POST", `${BASE}/${kind}/${item.id}/copy`, {});
    setProject(r.project, r.part_id || r.joint_id);
  } catch (e) { showPageError(e); }
}

async function deleteItem(kind, item) {
  const label = kind === "parts" ? "부품" : "결합부";
  if (!confirm(`${label} ‘${item.name}’을(를) 삭제할까요? 커밋하기 전에는 버전 이력에 남지 않습니다.`)) return;
  try {
    const r = await api("DELETE", `${BASE}/${kind}/${item.id}`);
    setProject(r.project);
  } catch (e) { showPageError(e); }
}

async function commit() {
  try {
    const author = requireAuthor();
    const r = await api("POST", `${BASE}/commit`, { author, note: $("commit-note").value });
    $("commit-note").value = "";
    newIds = new Set();
    clearBox($("commit-err"));
    setProject(r.project);
  } catch (e) { showError($("commit-err"), e); }
}

async function copyProject() {
  try {
    const author = requireAuthor();
    const name = prompt("새 프로젝트 이름", `${project.name} (복사)`);
    if (name === null) return;
    const r = await api("POST", `${BASE}/copy`, { name, author });
    location.href = `/project.html?id=${encodeURIComponent(r.id)}`;
  } catch (e) { showPageError(e); }
}

// ---------------------------------------------------------------- 부품 입력
function kindIsExtrusion(code) {
  return meta.part_kinds.find((k) => k.code === code)?.extrusion;
}

function syncKindFields() {
  const ext = kindIsExtrusion($("part-kind").value);
  $("alloy-field").hidden = !ext;
  $("material-field").hidden = ext;
}

function openPartForm(part) {
  editingPart = part ? part.id : null;
  $("part-form-title").textContent = part ? `부품 수정: ${part.name}` : "부품 추가";
  $("part-submit").textContent = part ? "저장" : "부품 추가";
  $("part-name").value = part ? part.name : "";
  $("part-kind").value = part ? part.kind : meta.part_kinds[0].code;
  $("part-alloy").value = part?.alloy_code || "";
  $("part-material").value = part?.material || "";
  $("part-note").value = part?.note || "";
  syncKindFields();
  clearBox($("part-err"));
  $("part-card").hidden = false;
  $("part-name").focus();
}

async function submitPart(ev) {
  ev.preventDefault();
  const ext = kindIsExtrusion($("part-kind").value);
  const body = {
    name: $("part-name").value,
    kind: $("part-kind").value,
    alloy_code: ext ? $("part-alloy").value : null,
    material: ext ? null : $("part-material").value,
    note: $("part-note").value,
  };
  try {
    const r = editingPart
      ? await api("PATCH", `${BASE}/parts/${editingPart}`, body)
      : await api("POST", `${BASE}/parts`, body);
    $("part-card").hidden = true;
    setProject(r.project, r.part_id);
  } catch (e) { showError($("part-err"), e); }
}

// ---------------------------------------------------------------- 결합부 입력
function selectedTarget() {
  return document.querySelector('input[name="target"]:checked')?.value;
}

function fillJointChoices(keep = {}) {
  const target = selectedTarget();
  const slots = project.parts.filter((p) => p.kind === "slot_extrusion");
  const mates = project.parts.filter((p) => p.kind === target);
  const option = (p) => el("option", { value: p.id }, `${p.name} · ${p.alloy_code || p.material}`);
  $("joint-slot").replaceChildren(
    ...(slots.length ? slots.map(option) : [el("option", { value: "" }, "슬롯 압출물 부품이 없습니다")]));
  $("joint-mate").replaceChildren(
    ...(mates.length ? mates.map(option) : [el("option", { value: "" }, `${meta.joint_targets.find((t) => t.code === target).label} 부품이 없습니다`)]));
  if (keep.slot && slots.some((p) => p.id === keep.slot)) $("joint-slot").value = keep.slot;
  if (keep.mate && mates.some((p) => p.id === keep.mate)) $("joint-mate").value = keep.mate;

  const allowed = meta.allowed_methods[target];
  const label = meta.joint_targets.find((t) => t.code === target).label;
  $("method-hint").textContent = `· ${label}에서 고를 수 있는 ${allowed.length}가지`;
  const current = keep.method && allowed.includes(keep.method) ? keep.method : allowed[0];
  $("method-choices").replaceChildren(...allowed.map((code) => {
    const m = meta.joint_methods.find((x) => x.code === code);
    return el("label", { class: "choice" },
      el("input", { type: "radio", name: "method", value: code, checked: code === current }),
      el("span", {}, el("strong", {}, m.label), el("small", {}, m.hint)));
  }));
}

function openJointForm(j) {
  editingJoint = j ? j.id : null;
  $("joint-form-title").textContent = j ? `결합부 수정: ${j.name}` : "결합부 추가";
  $("joint-submit").textContent = j ? "저장" : "결합부 추가";
  $("joint-name").value = j ? j.name : "";
  $("joint-note").value = j?.note || "";
  const target = j ? j.target : meta.joint_targets[0].code;
  $("target-choices").replaceChildren(...meta.joint_targets.map((t) =>
    el("label", { class: "choice" },
      el("input", { type: "radio", name: "target", value: t.code, checked: t.code === target,
        onchange: () => fillJointChoices({ slot: $("joint-slot").value }) }),
      el("span", {}, el("strong", {}, t.label)))));
  fillJointChoices(j ? { slot: j.slot_part_id, mate: j.mate_part_id, method: j.method } : {});
  clearBox($("joint-err"));
  $("joint-card").hidden = false;
  $("joint-name").focus();
}

async function submitJoint(ev) {
  ev.preventDefault();
  const body = {
    name: $("joint-name").value,
    slot_part_id: $("joint-slot").value,
    mate_part_id: $("joint-mate").value,
    target: selectedTarget(),
    method: document.querySelector('input[name="method"]:checked')?.value || "",
    note: $("joint-note").value,
  };
  try {
    const r = editingJoint
      ? await api("PATCH", `${BASE}/joints/${editingJoint}`, body)
      : await api("POST", `${BASE}/joints`, body);
    $("joint-card").hidden = true;
    setProject(r.project, r.joint_id);
  } catch (e) { showError($("joint-err"), e); }
}

// ---------------------------------------------------------------- 시작
async function init() {
  if (!PID) {
    showPageError({ code: "PROJECT_NOT_FOUND", message: "주소에 프로젝트 id가 없습니다. 프로젝트 목록에서 여세요." });
    return;
  }
  try {
    const [m, p, std] = await Promise.all([api("GET", "/api/meta"), api("GET", BASE), api("GET", "/api/standards")]);
    meta = m;
    $("part-kind").replaceChildren(...meta.part_kinds.map((k) => el("option", { value: k.code }, k.label)));
    $("alloy-list").replaceChildren(...std.options.materials.map((a) => el("option", { value: a })));
    $("alloy-known").textContent = std.options.materials.join(", ");
    setProject(p);
  } catch (e) {
    $("pname").textContent = "프로젝트를 열 수 없습니다";
    showPageError(e);
  }
}

$("commit-btn").addEventListener("click", commit);
$("copy-btn").addEventListener("click", copyProject);
$("add-part-btn").addEventListener("click", () => openPartForm(null));
$("part-cancel").addEventListener("click", () => { $("part-card").hidden = true; });
$("part-form").addEventListener("submit", submitPart);
$("part-kind").addEventListener("change", syncKindFields);
$("add-joint-btn").addEventListener("click", () => openJointForm(null));
$("joint-cancel").addEventListener("click", () => { $("joint-card").hidden = true; });
$("joint-form").addEventListener("submit", submitJoint);
init();
