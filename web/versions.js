// 버전 이력 화면 (1단계, F1): 목록, 내용 보기, 비교, 복원.
"use strict";

const PID = query("id");
const BASE = `/api/projects/${encodeURIComponent(PID || "")}`;
let info = null;          // {project, versions}
let restoreTarget = null; // 복원할 버전 번호

function showPageError(e) { showError($("page-err"), e); }

function diffItems(diff) {
  const items = [];
  for (const [key, label] of [["parts", "부품"], ["joints", "결합부"]]) {
    const d = diff[key];
    d.added.forEach((n) => items.push(["add", "추가", `${label}: ${n}`]));
    d.removed.forEach((n) => items.push(["del", "삭제", `${label}: ${n}`]));
    d.changed.forEach((c) => items.push(["chg", "변경",
      `${label}: ${c.name} (${c.fields.map((f) => FIELD_LABELS[f] || f).join("·")})`]));
  }
  return items;
}

function render() {
  const { project, versions } = info;
  $("crumb-project").textContent = project.name;
  $("crumb-project").href = `/project.html?id=${encodeURIComponent(project.id)}`;
  document.title = `버전 이력 · ${project.name}`;
  $("list-title").textContent = `버전 ${versions.length}개`;
  $("dirty-note").hidden = !project.dirty;

  $("vlist").replaceChildren(...versions.map((v) => {
    const isCurrent = v.number === project.current_version;
    return el("li", { class: isCurrent ? "is-current" : null },
      el("div", { class: "title-row", style: "gap:8px" },
        el("strong", {}, `v${v.number}`),
        isCurrent ? badge("현재", "current") : null,
        el("span", {}, v.note || "(메모 없음)")),
      el("div", { class: "meta" }, `${v.author} · ${fmtTime(v.created_at)} · 부품 ${v.parts} · 결합부 ${v.joints}`),
      el("div", { class: "actions", style: "gap:6px" },
        el("button", { type: "button", class: "small", onclick: () => viewVersion(v.number) }, "내용 보기"),
        isCurrent && !project.dirty ? null :
          el("button", { type: "button", class: "small outline", onclick: () => askRestore(v.number) }, "이 버전으로 복원")));
  }));

  const opts = (sel) => versions.map((v) => el("option", { value: v.number, selected: v.number === sel }, `v${v.number}`));
  const cur = project.current_version;
  $("from-v").replaceChildren(...opts(Math.max(1, cur - 1)));
  $("to-v").replaceChildren(...opts(cur));
}

async function load() {
  info = await api("GET", `${BASE}/versions`);
  render();
}

async function viewVersion(n) {
  try {
    const v = await api("GET", `${BASE}/versions/${n}`);
    $("view-title").textContent = `v${v.number} 내용`;
    $("view-meta").textContent = `${v.author} · ${fmtTime(v.created_at)} · ${v.note || "(메모 없음)"}`;
    $("view-parts").replaceChildren(...(v.parts.length ? v.parts.map((p) =>
      el("tr", {}, el("td", {}, p.name), el("td", {}, p.kind_label), el("td", { class: "mono" }, p.alloy_code || p.material || "")))
      : [el("tr", {}, el("td", { colspan: 3, class: "muted" }, "부품 없음"))]));
    $("view-joints").replaceChildren(...(v.joints.length ? v.joints.map((j) =>
      el("tr", {}, el("td", {}, j.name), el("td", {}, `${j.slot_part_name} → ${j.mate_part_name}`),
        el("td", {}, `${j.target_label} · ${j.method_label}`)))
      : [el("tr", {}, el("td", { colspan: 3, class: "muted" }, "결합부 없음"))]));
    $("view-card").hidden = false;
    $("view-card").scrollIntoView({ block: "nearest" });
  } catch (e) { showPageError(e); }
}

async function compare(ev) {
  ev?.preventDefault();
  const box = $("diff-result");
  try {
    const d = await api("GET", `${BASE}/diff?from=${$("from-v").value}&to=${$("to-v").value}`);
    const items = diffItems(d);
    box.replaceChildren(
      el("p", { class: "help" }, `v${d.from} → v${d.to}`),
      el("ul", { class: "diff-list" }, ...(items.length
        ? items.map(([cls, tag, text]) => el("li", { class: cls }, el("span", { class: "tag" }, tag), el("span", {}, text)))
        : [el("li", { class: "none" }, "바뀐 내용 없음")])));
  } catch (e) { box.replaceChildren(errorBox(e)); }
}

async function askRestore(n) {
  const { project } = info;
  restoreTarget = n;
  const next = project.current_version + 1;
  $("restore-title").textContent = `v${n}(으)로 복원할까요?`;
  $("restore-text").textContent =
    `현재 내용이 v${n}과 같아지고, 그 결과가 v${next} "v${n} 복원"으로 새로 저장됩니다. ` +
    `v1~v${project.current_version} 이력은 그대로 남습니다.` +
    (project.dirty ? " 임시 저장한(커밋 전) 변경은 사라집니다." : "");
  $("restore-ok").textContent = `복원 (v${next} 생성)`;
  clearBox($("restore-err"));
  try {
    const d = await api("GET", `${BASE}/diff?from=${project.current_version}&to=${n}`);
    const items = diffItems(d).map(([, tag, text]) => el("li", {}, `${text} ${tag}`));
    $("restore-list").replaceChildren(...(items.length ? items : [el("li", {}, `v${project.current_version}과 내용이 같습니다`)]));
  } catch (e) { $("restore-list").replaceChildren(); showError($("restore-err"), e); }
  $("restore-card").hidden = false;
  $("restore-ok").focus();
}

async function doRestore() {
  try {
    const author = requireAuthor();
    await api("POST", `${BASE}/restore`, { number: restoreTarget, author });
    $("restore-card").hidden = true;
    await load();
  } catch (e) { showError($("restore-err"), e); }
}

async function init() {
  if (!PID) { showPageError({ code: "PROJECT_NOT_FOUND", message: "주소에 프로젝트 id가 없습니다." }); return; }
  try { await load(); compare(); } catch (e) { showPageError(e); }
}

$("diff-form").addEventListener("submit", compare);
$("restore-cancel").addEventListener("click", () => { $("restore-card").hidden = true; });
$("restore-ok").addEventListener("click", doRestore);
$("view-close").addEventListener("click", () => { $("view-card").hidden = true; });
init();
