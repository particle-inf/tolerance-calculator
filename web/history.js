// 계산 기록 화면 (9단계, AuditLogger). 기록 목록과 '다시 계산'(재현) 비교를 보여 준다.
"use strict";

const H_PID = query("pid");
const H_JID = query("jid");
const H_BASE = `/api/projects/${encodeURIComponent(H_PID || "")}`;
const H_GRADE_CSS = { pass: "pass", caution: "caution", fail: "fail", incomplete: "incomplete" };
const TRIGGER_LABELS = { calc: "화면 계산", report: "보고서" };
const H_KEYS = {
  C_min_eff: "최소 틈새 (보정 후)", lateral_max_eff: "최대 좌우 흔들림", vertical_max_eff: "최대 위아래 흔들림",
  overlap_min_eff: "최소 겹침량", delta_C: "틈새 변동 폭 ΔC", T_y: "걸림량 공차 누적 T_y", y_min: "y_min", y_max: "y_max",
  y_act_min: "실제 최소 걸림량", y_act_max: "실제 최대 걸림량", W_ins_per_mm: "삽입력 (N/mm)",
};
const n3h = (v) => (v === null || v === undefined ? "—" : Number(v).toFixed(3));
const gradeChip = (grade, label) => el("span", { class: `grade small-grade ${H_GRADE_CSS[grade] || "incomplete"}` }, label);

async function replay(rec) {
  const box = $("replay");
  try {
    const r = await api("POST", `${H_BASE}/audit/${encodeURIComponent(rec.id)}/replay`);
    box.hidden = false;
    const verdict = r.same_result
      ? el("p", { class: "notice" }, "기록 당시와 같은 결과입니다 (판정·원인·대표 수치 모두 같음).")
      : el("p", { class: "error", role: "alert" }, "기록 당시와 결과가 다릅니다. 아래 차이와 기준 변경 여부를 확인하세요.");
    const std = r.standards_changed.length
      ? el("p", { class: "help" }, `기록 뒤 바뀐 기준 파일: ${r.standards_changed.join(", ")} (기준값이 바뀌면 결과가 달라질 수 있습니다)`)
      : el("p", { class: "help" }, "기록 뒤 기준 파일(기준값·판정 규칙·결합 형상 템플릿)은 바뀌지 않았습니다.");
    const keys = Object.keys(H_KEYS).filter((k) => k in r.now.key || k in r.recorded.key);
    box.querySelector("#replay-body").replaceChildren(
      el("p", {}, `기록 ${r.record.id} · ${r.record.at.replace("T", " ").slice(0, 19)} · ${r.record.user || "작성자 없음"}`),
      verdict, std,
      el("div", { class: "table-wrap" }, el("table", {},
        el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "항목"), el("th", { scope: "col" }, "기록 당시"),
          el("th", { scope: "col" }, "지금 다시 계산"))),
        el("tbody", {},
          el("tr", {}, el("th", { scope: "row" }, "판정"),
            el("td", {}, gradeChip(r.recorded.grade, r.recorded.grade_label), " ", r.recorded.causes.join(", ")),
            el("td", {}, gradeChip(r.now.grade, r.now.grade_label), " ", r.now.causes.join(", "))),
          ...keys.map((k) => {
            const changed = r.diffs.some((d) => d.key === k);
            return el("tr", { class: changed ? "overridden" : "" }, el("th", { scope: "row" }, H_KEYS[k]),
              el("td", { class: "num" }, n3h(r.recorded.key[k])), el("td", { class: "num" }, n3h(r.now.key[k]), changed ? " (다름)" : ""));
          })))),
      el("p", { class: "help" }, `다시 계산에 쓴 기록된 설정: 판정 방식 ${r.settings.judgment_mode}, 공칭 걸림량 방식 ${r.settings.nominal_undercut_method}, `
        + `기본 압출 공차 등급 ${r.settings.extrusion_tolerance_grade}, 기본 일반공차 등급 ${r.settings.general_tolerance_class}`));
    box.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) { showError($("page-err"), e); }
}

async function startHistory() {
  if (!H_PID) { showError($("page-err"), { message: "주소에 프로젝트 id가 없습니다." }); return; }
  try {
    const project = await api("GET", H_BASE);
    $("crumb-project").textContent = project.name;
    $("crumb-project").href = `/project.html?id=${encodeURIComponent(project.id)}`;
    const joint = H_JID ? project.joints.find((j) => j.id === H_JID) : null;
    if (joint) {
      $("title").textContent = `계산 기록 · ${joint.name}`;
      $("crumb-joint").textContent = `${joint.name} 계산 기록`;
      $("back-link").href = `/clearance.html?pid=${encodeURIComponent(H_PID)}&jid=${encodeURIComponent(H_JID)}`;
    }
    const data = await api("GET", `${H_BASE}/audit${H_JID ? `?jid=${encodeURIComponent(H_JID)}` : ""}`);
    $("count").textContent = data.records.length;
    $("rows").replaceChildren(...(data.records.length ? data.records.map((r) => el("tr", {},
      el("td", { class: "mono" }, r.id),
      el("td", {}, r.at.replace("T", " ").slice(0, 19)),
      el("td", {}, r.user || "—"),
      el("td", {}, TRIGGER_LABELS[r.trigger] || r.trigger),
      el("td", {}, `v${r.project.current_version}${r.project.dirty ? " + 임시 저장" : ""}`),
      el("td", {}, gradeChip(r.grade, r.grade_label), r.causes.length ? el("div", { class: "sub" }, r.causes.join(", ")) : null),
      el("td", {}, r.standards_updated),
      el("td", {}, el("button", { type: "button", class: "small", onclick: () => replay(r) }, "다시 계산"))))
      : [el("tr", {}, el("td", { colspan: 8, class: "muted" }, "아직 기록이 없습니다. 결합부를 저장된 상태로 계산하면 남습니다."))]));
  } catch (e) { showError($("page-err"), e); }
}

startHistory();
