// 결합부 계산 보고서 (9단계, ReportGenerator). 서버가 정리한 보고서를 인쇄용으로 그린다.
// PDF는 브라우저 인쇄(PDF로 저장)로 만든다. 계산과 판정은 서버가 하고 이 화면은 표시만 한다.
"use strict";

const R_PID = query("pid");
const R_JID = query("jid");
const R_GRADE_CSS = { pass: "pass", caution: "caution", fail: "fail", incomplete: "incomplete" };

const n3 = (v) => (v === null || v === undefined ? "—" : Number(v).toFixed(3));
const td = (text, cls) => el("td", cls ? { class: cls } : {}, text);
const th = (text) => el("th", { scope: "row" }, text);
const fmtValue = (e) => (typeof e.value === "boolean" ? (e.value ? "예" : "아니오")
  : typeof e.value === "number" ? `${e.uom === "mm" ? e.value.toFixed(3) : e.value}${e.uom ? " " + e.uom : ""}` : String(e.value));

function renderReport(d) {
  document.title = `${d.joint.name} 계산 보고서 · 공차 계산기`;
  $("back-link").href = `/clearance.html?pid=${encodeURIComponent(R_PID)}&jid=${encodeURIComponent(R_JID)}`;
  const row = (k, v) => [el("dt", {}, k), el("dd", {}, v)];
  const created = d.generated_at.replace("T", " ").slice(0, 16);
  $("r-meta").replaceChildren(
    ...row("프로젝트", `${d.project.name} · v${d.project.current_version}${d.project.dirty ? " 이후 임시 저장 (커밋 전)" : ""}`),
    ...row("결합부", `${d.joint.name} · ${d.joint.label}`),
    ...row("작성 시각", created),
    ...row("계산 기록 번호", d.audit ? d.audit.id : "— (기록 없음)"),
    ...row("판정 방식", d.summary.mode_label));

  $("r-summary").replaceChildren(
    el("p", {}, "판정 ", el("span", { class: `grade ${R_GRADE_CSS[d.summary.grade]}` }, d.summary.grade_label),
      d.summary.causes.length ? el("span", {}, ` · 원인: ${d.summary.causes.join(", ")}`) : el("span", {}, " · 모든 조건 충족")));
  $("r-cautions").replaceChildren(...d.cautions.map((c) => el("li", {}, c)));

  // 입력값
  $("r-parts").replaceChildren(
    ...d.inputs.parts.map((p) => el("tr", {}, th(p.role), td(`${p.name} · ${p.material}`))),
    ...d.inputs.finishes.map((f) => el("tr", {}, th(`표면처리 ${f.role}`), td(f.text + (f.provisional ? " (임시값)" : "")))));
  $("r-over-note").textContent = d.inputs.overridden.length
    ? `★ 표시는 사용자가 공차를 직접 덮어쓴 치수입니다: ${d.inputs.overridden.join(", ")}`
    : "사용자가 공차를 직접 덮어쓴 치수는 없습니다.";
  $("r-dims").replaceChildren(...d.inputs.dimensions.map((t) => el("tr", { class: t.overridden ? "overridden" : "" },
    td(`${t.overridden ? "★ " : ""}${t.symbol} ${t.label} (${t.part === "slot" ? "A" : "B"})`),
    td(n3(t.nominal), "num right"),
    td([t.kind_label, t.grade_label].filter(Boolean).join(" · ") || "—"),
    td(t.plus === t.minus ? `±${n3(t.plus)}` : `+${n3(t.plus)} / −${n3(t.minus)}`, "num right"),
    td(`${n3(t.min)} ~ ${n3(t.max)}`, "num right"),
    td(`${t.origin_label}${t.provisional ? " · 임시값" : ""} · ${t.source.split(":")[0]}`, "src"))));
  $("r-other").replaceChildren(...(d.inputs.other.length ? d.inputs.other.map((o) =>
    el("tr", {}, th(`${o.symbol ? o.symbol + " " : ""}${o.label}`), td(`${o.value}${o.unit ? " " + o.unit : ""}`)))
    : [el("tr", {}, td("—"))]));

  // 결과
  $("r-conds").replaceChildren(...d.conditions.map((c) => el("tr", {},
    td(c.label), td(c.rule), td(c.status_label + (c.status !== "ok" ? ` → ${c.cause}` : "")), td(c.detail || "—"))));
  $("r-keys").replaceChildren(...d.key_numbers.map((k) => el("tr", {}, th(k.label), td(`${n3(k.value)} ${k.unit}`, "num"))));
  $("r-pairs-wrap").hidden = !d.pairs.length;
  $("r-pairs").replaceChildren(...d.pairs.map((p) => el("tr", {}, td(p.label),
    ...[p.C_nom, p.C_min, p.C_max, p.C_min_eff, p.C_max_eff, p.rss_min, p.rss_max].map((v) => td(n3(v), "num right")))));
  $("r-notes").replaceChildren(...d.notes.map((n) => el("li", {}, n)));

  // 기여도·권장안
  const groups = d.contribution ? d.contribution.groups : [];
  $("r-contrib").replaceChildren(...groups.map((g) => el("div", { class: "report-block" },
    el("h3", {}, `${g.label} · ${g.total_label} ${n3(g.total)} mm${g.key === d.contribution.focus ? " (판정에 걸린 묶음)" : ""}`),
    el("table", { class: "report-table" }, el("tbody", {}, ...g.items.map((i) => el("tr", {}, td(i.label),
      td(`${i.worst_pct.toFixed(0)}%`, "num right"), td(`${n3(i.worst)} mm`, "num right"),
      td(i.rss_pct === null ? "RSS 미포함" : `RSS ${i.rss_pct.toFixed(0)}%`, "num right"))))))));
  $("r-advice").replaceChildren(d.advice.length
    ? el("div", {}, el("h3", {}, "설계 권장안"), ...d.advice.map((a, i) => el("div", { class: "report-block" },
      el("p", {}, el("strong", {}, `${i + 1}. ${a.title}`),
        a.expected ? ` — 적용 후 예상: ${a.expected.grade_label}${a.expected.causes.length ? ` (${a.expected.causes.join(", ")})` : ""}` : ""),
      el("p", { class: "help" }, a.why),
      a.changes.length ? el("table", { class: "report-table" }, el("tbody", {}, ...a.changes.map((c) =>
        el("tr", {}, td(c.label), td(c.from_text, "num right"), td(`→ ${c.to_text}`, "num right"))))) : null)))
    : el("p", { class: "help" }, "모든 조건을 충족해 권장안이 없습니다."));

  // 기준
  $("r-std-head").textContent = `${d.standards.title} · 갱신일 ${d.standards.updated} · 임시값 ${d.standards.provisional_count}개 포함`;
  $("r-std-files").replaceChildren(...d.standards.files.map((f) => el("tr", {}, td(f.file), td(f.label), td(f.sha256_12, "mono"))));
  $("r-sources").replaceChildren(...d.standards.sources.map((s) => el("li", { class: s.provisional ? "prov" : "" }, s.source)));

  // 검토
  $("rv-author").value = getAuthor();
  $("rv-date").textContent = created.slice(0, 10);
  $("r-disclaimer").textContent = d.disclaimer;

  // 계산식
  $("r-trace").replaceChildren(...d.formulas.map((e) => el("tr", {},
    td(`${e.label}${e.provisional ? " (임시값)" : ""}`), td(e.formula, "mono"), td(e.substituted, "mono"), td(fmtValue(e), "num right"))));
  $("report").hidden = false;
}

async function startReport() {
  if (!R_PID || !R_JID) {
    showError($("page-err"), { message: "프로젝트와 결합부를 지정해야 합니다. 결합부 계산 화면에서 '보고서'로 들어오세요." });
    return;
  }
  try {
    renderReport(await api("GET", `/api/projects/${encodeURIComponent(R_PID)}/joints/${encodeURIComponent(R_JID)}/report`));
  } catch (e) { showError($("page-err"), e); }
}

$("print-btn").addEventListener("click", () => window.print());
startReport();
