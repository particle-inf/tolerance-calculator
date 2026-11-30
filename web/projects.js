// 프로젝트 목록 화면 (1단계, F1).
"use strict";

let projects = [];

function notify(message, isError = false) {
  const box = $("notice");
  box.hidden = false;
  box.replaceChildren(isError ? errorBox(message) : el("p", { class: "notice" }, message));
}

async function load() {
  const data = await api("GET", "/api/projects");
  projects = data.projects;
  if (data.load_errors && data.load_errors.length) {
    notify(`읽지 못한 저장 파일 ${data.load_errors.length}개: ` +
      data.load_errors.map((e) => `${e.file} (${e.code})`).join(", "));
  }
  render();
}

function render() {
  const q = $("search").value.trim();
  const shown = projects.filter((p) => !q || p.name.includes(q));
  $("count").textContent = `프로젝트 ${shown.length}개`;
  $("empty").hidden = projects.length > 0;
  $("rows").replaceChildren(...shown.map((p) =>
    el("tr", {},
      el("td", {},
        el("a", { href: `/project.html?id=${encodeURIComponent(p.id)}`, style: "font-weight:600; text-decoration:none" }, p.name),
        p.description ? el("div", { class: "sub" }, p.description) : null),
      el("td", { class: "num" }, p.parts),
      el("td", { class: "num" }, p.joints),
      el("td", {}, el("a", { href: `/versions.html?id=${encodeURIComponent(p.id)}`, style: "text-decoration:none" }, `v${p.current_version}`)),
      el("td", {}, statusBadge(p.uncommitted_changes),
        p.pending ? el("div", { class: "sub", style: "max-width:260px" }, pendingText(p.pending)) : null),
      el("td", { class: "muted" }, fmtTime(p.updated_at)),
      el("td", {}, el("div", { class: "row-actions" },
        p.uncommitted_changes ? el("button", { type: "button", class: "small primary", onclick: () => commitProject(p) },
          `커밋 (v${p.current_version + 1})`) : null,
        p.uncommitted_changes ? el("button", { type: "button", class: "small", onclick: () => discardProject(p) }, "변경 취소") : null,
        el("button", { type: "button", class: "small", onclick: () => copyProject(p) }, "복사"),
        el("button", { type: "button", class: "small", onclick: () => renameProject(p) }, "이름 변경"),
        el("a", { class: "btn small", href: `/api/projects/${encodeURIComponent(p.id)}/export`, download: `${p.name}.json` }, "JSON 저장"),
        el("button", { type: "button", class: "small danger", onclick: () => deleteProject(p) }, "삭제"),
      )),
    )));
}

function pendingText(pending) {
  const lines = diffSentences(pending);
  return lines.length ? lines.join(" · ") : "저장한 변경이 마지막 버전과 같습니다";
}

// ---------------------------------------------------------------- 커밋·취소 (임시 저장한 변경을 한꺼번에)
async function commitProject(p) {
  try {
    const author = requireAuthor();
    const note = prompt(
      `‘${p.name}’의 임시 저장 변경을 v${p.current_version + 1}로 커밋합니다.\n` +
      `${pendingText(p.pending)}\n\n커밋 메모 (선택):`, "");
    if (note === null) return;
    const r = await api("POST", `/api/projects/${p.id}/commit`, { author, note });
    notify(`‘${p.name}’을(를) v${r.version}(으)로 커밋했습니다.`);
    await load();
  } catch (e) { notify(e, true); }
}

async function discardProject(p) {
  if (!confirm(`‘${p.name}’의 임시 저장 변경을 모두 버리고 v${p.current_version} 상태로 되돌릴까요?\n` +
    `${pendingText(p.pending)}\n\n버린 변경은 되살릴 수 없습니다.`)) return;
  try {
    await api("POST", `/api/projects/${p.id}/discard`, {});
    notify(`‘${p.name}’의 임시 저장 변경을 취소하고 v${p.current_version}(으)로 되돌렸습니다.`);
    await load();
  } catch (e) { notify(e, true); }
}

async function copyProject(p) {
  try {
    const author = requireAuthor();
    const name = prompt("새 프로젝트 이름", `${p.name} (복사)`);
    if (name === null) return;
    const r = await api("POST", `/api/projects/${p.id}/copy`, { name, author });
    notify(`‘${p.name}’ v${p.current_version}을(를) ‘${r.name}’(으)로 복사했습니다.`);
    await load();
  } catch (e) { notify(e, true); }
}

async function renameProject(p) {
  const name = prompt("프로젝트 이름", p.name);
  if (name === null) return;
  try {
    await api("PATCH", `/api/projects/${p.id}`, { name });
    await load();
  } catch (e) { notify(e, true); }
}

async function deleteProject(p) {
  if (!confirm(`‘${p.name}’을(를) 삭제할까요? 버전 이력까지 모두 지워지며 되돌릴 수 없습니다.\n필요하면 먼저 ‘JSON 저장’으로 백업하세요.`)) return;
  try {
    await api("DELETE", `/api/projects/${p.id}`);
    notify(`‘${p.name}’을(를) 삭제했습니다.`);
    await load();
  } catch (e) { notify(e, true); }
}

// ---------------------------------------------------------------- 새 프로젝트
function openNew(show) {
  $("new-card").hidden = !show;
  clearBox($("new-err"));
  $("pname").removeAttribute("aria-invalid");
  if (show) $("pname").focus();
}

async function createProject(ev) {
  ev.preventDefault();
  try {
    const author = requireAuthor();
    const r = await api("POST", "/api/projects", { name: $("pname").value, description: $("pdesc").value, author });
    location.href = `/project.html?id=${encodeURIComponent(r.id)}`;
  } catch (e) {
    $("pname").setAttribute("aria-invalid", "true");
    showError($("new-err"), e);
  }
}

// ---------------------------------------------------------------- 가져오기
async function importFile() {
  const file = $("import-file").files[0];
  if (!file) return;
  try {
    let obj;
    try { obj = JSON.parse(await file.text()); } catch {
      const e = new Error("JSON 파일이 아닙니다"); e.code = "bad_project_file"; throw e;
    }
    const r = await api("POST", "/api/projects/import", { project: obj });
    notify(`‘${r.name}’(v${r.current_version})을(를) 가져왔습니다.`);
    await load();
  } catch (e) { notify(e, true); }
  $("import-file").value = "";
}

$("new-btn").addEventListener("click", () => openNew(true));
$("new-cancel").addEventListener("click", () => openNew(false));
$("new-form").addEventListener("submit", createProject);
$("search").addEventListener("input", render);
$("import-file").addEventListener("change", importFile);
load().catch((e) => notify(e, true));
