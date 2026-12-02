// 프로젝트 상세 화면 (1단계, F1): 부품 등록·수정·복사·삭제, 결합부 목록(추가·수정은 결합부 정의 마법사).
// 여기서 저장한 내용은 '임시 저장'이다. 커밋·취소는 프로젝트 목록 화면에서 한꺼번에 한다.
"use strict";

// 틈새 계산 화면을 지원하는 결합 방식 (서버의 CLEARANCE_RULES와 같게 유지)
const CLEARANCE_RULES = ["sliding_bar/sliding", "hardware/sliding", "hardware/hinge", "sliding_bar/one_side_press",
  "sliding_bar/two_side_press"];

const PID = query("id");
const BASE = `/api/projects/${encodeURIComponent(PID || "")}`;
let meta = null;        // 부품 종류·결합 대상·방식
let project = null;     // 현재 프로젝트
let editingPart = null; // 수정 중인 부품 id (없으면 추가)
let newIds = new Set(); // 이번에 추가해 강조할 행

// 결합부 추가·수정은 결합부 정의 마법사 화면에서 한다
function wizardUrl(jointId) {
  return `/joint.html?pid=${encodeURIComponent(PID)}` + (jointId ? `&jid=${encodeURIComponent(jointId)}` : "");
}

function dimensionsBadge(status) {
  return status === "ok" ? badge("입력됨", "ok")
    : status === "invalid" ? badge("확인 필요", "dirty") : badge("미입력", "neutral");
}

// ---------------------------------------------------------------- 그리기
function render() {
  const p = project;
  document.title = `${p.name} · 공차 계산기`;
  $("pname").textContent = p.name;
  $("crumb-name").textContent = p.name;
  $("ver-badge").replaceChildren(badge(`현재 v${p.current_version}`, "neutral"));
  $("state-badge").replaceChildren(statusBadge(p.dirty));
  $("versions-link").href = `/versions.html?id=${encodeURIComponent(p.id)}`;
  $("add-joint-btn").href = wizardUrl(null);
  $("pdesc").hidden = !p.description;
  $("pdesc").textContent = p.description || "";

  // 임시 저장 안내 (커밋·취소는 프로젝트 목록에서)
  $("draft-bar").hidden = !p.dirty;
  if (p.dirty) {
    $("draft-title").textContent = `v${p.current_version} 이후 임시 저장한 변경이 있습니다`;
    const lines = diffSentences(p.pending);
    $("draft-summary").textContent =
      `${lines.length ? lines.join(" · ") + ". " : ""}프로젝트 목록에서 커밋하면 v${p.current_version + 1}로 남고, 취소하면 v${p.current_version} 상태로 돌아갑니다.`;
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
      el("td", {}, dimensionsBadge(j.dimensions_status)),
      el("td", {}, el("div", { class: "row-actions" },
        el("a", { class: "btn small", href: wizardUrl(j.id) }, "수정"),
        CLEARANCE_RULES.includes(`${j.target}/${j.method}`) && j.dimensions_status === "ok"
          ? el("a", { class: "btn small", href: `/clearance.html?pid=${encodeURIComponent(PID)}&jid=${encodeURIComponent(j.id)}` },
            j.method === "two_side_press" ? "걸림량 계산" : "틈새 계산")
          : null,
        el("button", { type: "button", class: "small", onclick: () => copyItem("joints", j) }, "복사"),
        el("button", { type: "button", class: "small danger", onclick: () => deleteItem("joints", j) }, "삭제"))),
    )));
}

function showPageError(e) {
  showError($("page-err"), e);
  $("page-err").scrollIntoView({ block: "nearest" });
}

function setProject(p, addedId, savedMessage) {
  project = p;
  if (addedId) newIds.add(addedId);
  clearBox($("page-err"));
  $("saved-note").hidden = !savedMessage;
  $("saved-note").textContent = savedMessage || "";
  render();
}

const SAVED = (what) => `${what} 임시 저장했습니다. 커밋은 프로젝트 목록에서 합니다.`;

// ---------------------------------------------------------------- 공통 동작
async function copyItem(kind, item) {
  try {
    const r = await api("POST", `${BASE}/${kind}/${item.id}/copy`, {});
    setProject(r.project, r.part_id || r.joint_id, SAVED(`‘${item.name}’ 복사본을`));
  } catch (e) { showPageError(e); }
}

async function deleteItem(kind, item) {
  const label = kind === "parts" ? "부품" : "결합부";
  if (!confirm(`${label} ‘${item.name}’을(를) 삭제할까요? 임시 저장되며, 프로젝트 목록에서 취소하면 되돌릴 수 있습니다.`)) return;
  try {
    const r = await api("DELETE", `${BASE}/${kind}/${item.id}`);
    setProject(r.project, null, SAVED(`${label} ‘${item.name}’ 삭제를`));
  } catch (e) { showPageError(e); }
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
    setProject(r.project, r.part_id, SAVED(`부품 ‘${body.name.trim()}’을(를)`) + (r.notice ? ` ${r.notice}` : ""));
  } catch (e) { showError($("part-err"), e); }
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
    const saved = query("saved");
    setProject(p, null, saved ? SAVED(`결합부 ‘${saved}’을(를)`) : null);
  } catch (e) {
    $("pname").textContent = "프로젝트를 열 수 없습니다";
    showPageError(e);
  }
}

$("copy-btn").addEventListener("click", copyProject);
$("add-part-btn").addEventListener("click", () => openPartForm(null));
$("part-cancel").addEventListener("click", () => { $("part-card").hidden = true; });
$("part-form").addEventListener("submit", submitPart);
$("part-kind").addEventListener("change", syncKindFields);
init();
