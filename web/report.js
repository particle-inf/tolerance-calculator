// 결합부 계산 보고서 (9단계, ReportGenerator). 서버가 정리한 보고서를 인쇄용으로 그린다.
// 첫 쪽은 검토용 요약(판정·조건별 여유·확인 사항·검토란). 보고서 종류(요약본·표준본·전체본)에 따라 보이는 범위가 다르다.
// PDF는 브라우저 인쇄(PDF로 저장)로 만든다. 계산과 판정은 서버가 하고 이 화면은 표시만 한다.
"use strict";

const R_PID = query("pid");
const R_JID = query("jid");
const R_MODE = query("mode");     // 결합부 계산 화면에서 고른 판정 방식 (없으면 저장된 설정)
const R_GRADE_CSS = { pass: "pass", caution: "caution", fail: "fail", incomplete: "incomplete" };
const R_TYPES = ["summary", "standard", "full"];
let report = null;

const n3 = (v) => (v === null || v === undefined ? "—" : Number(v).toFixed(3));
const td = (text, cls) => el("td", cls ? { class: cls } : {}, text);
const th = (text) => el("th", { scope: "row" }, text);
const fmtValue = (e) => (typeof e.value === "boolean" ? (e.value ? "예" : "아니오")
  : typeof e.value === "number" ? `${e.uom === "mm" ? e.value.toFixed(3) : e.value}${e.uom ? " " + e.uom : ""}` : String(e.value));
const srcRef = (no, prov) => (no ? `[${no}]${prov ? "※" : ""}` : "—");

function currentType() {
  return document.querySelector('input[name="rtype"]:checked').value;
}

function setType(type) {
  document.body.classList.remove(...R_TYPES.map((t) => `rt-${t}`));
  document.body.classList.add(`rt-${type}`);
  if (report) renderTypeDependent(report, type);
}

// ------------------------------------------------------------ 첫 쪽: 검토용 요약
function renderSummary(d) {
  const row = (k, v) => [el("dt", {}, k), el("dd", {}, v)];
  const created = d.generated_at.replace("T", " ").slice(0, 16);
  $("r-meta").replaceChildren(
    ...row("프로젝트", `${d.project.name} · v${d.project.current_version}${d.project.dirty ? " 이후 임시 저장 (커밋 전)" : ""}`),
    ...row("결합부", `${d.joint.name} · ${d.joint.label}`),
    ...row("작성 시각", `${created} · 계산 기록 ${d.audit ? d.audit.id : "없음"}`),
    ...row("판정 방식", d.summary.mode_label + (d.summary.mode_selected ? " (이번 계산에서 선택, 저장된 설정과 다름)" : "")));
  $("r-summary").replaceChildren(
    el("span", { class: `grade ${R_GRADE_CSS[d.summary.grade]}` }, d.summary.grade_label),
    el("span", {}, d.summary.causes.length ? ` 원인: ${d.summary.causes.join(", ")}` : " 모든 조건을 최악조건으로 충족"));

  const t = d.tight_rule;
  $("r-tight-rule").textContent = `여유 = 값과 기준의 차이. 기준값의 ${Math.round(t.ratio * 100)}% 미만`
    + `${t.min_mm ? ` (길이는 최소 ${t.min_mm} mm)` : ""}이면 '빠듯함 ⚠'으로 표시합니다${t.provisional ? " (임시 기준)" : ""}. 판정에는 쓰지 않습니다.`;
  $("r-margins").replaceChildren(...d.conditions.map((c) => {
    const m = c.margin;
    const status = c.status === "ok" ? (m && m.tight ? "충족 · 빠듯함" : "충족") : `${c.status_label} → ${c.cause}`;
    const cls = c.status !== "ok" ? "bad" : m && m.tight ? "tight" : "";
    return el("tr", { class: cls },
      td(c.label),
      td(status),
      td(m ? `${n3(m.value)} ${m.unit}` : "—", "num right"),
      td(m ? `${m.op} ${n3(m.limit)}` : c.rule, "num right"),
      td(m ? `${m.margin >= 0 ? "+" : ""}${n3(m.margin)}${m.tight ? " ⚠" : ""}${m.note ? " (설계 의도)" : ""}` : "—", "num right"));
  }));
  $("r-checklist").replaceChildren(...(d.checklist.length ? d.checklist : ["특별히 확인할 사항이 없습니다."])
    .map((c) => el("li", {}, el("span", { class: "check-box", "aria-hidden": "true" }, "☐ "), c)));
  $("rv-author").value = getAuthor();
  $("rv-date").textContent = created.slice(0, 10);
  $("r-disclaimer").textContent = d.disclaimer;
}

// ------------------------------------------------------------ 표준본
function renderDetail(d) {
  $("r-parts").textContent = [
    ...d.inputs.parts.map((p) => `${p.role}: ${p.name} · ${p.material}`),
    ...d.inputs.finishes.map((f) => `표면처리 ${f.role}: ${f.text}${f.provisional ? " ※" : ""}`)].join("   |   ");
  $("r-over-note").textContent = d.inputs.overridden.length
    ? `★ 공차를 직접 덮어쓴 치수: ${d.inputs.overridden.join(", ")}. 출처 [번호]는 4절 목록, ※는 임시값.`
    : "출처 [번호]는 4절 목록, ※는 임시값.";
  $("r-dims").replaceChildren(...d.inputs.dimensions.map((t) => el("tr", { class: t.overridden ? "overridden" : "" },
    td(`${t.overridden ? "★ " : ""}${t.symbol} ${t.label} (${t.part === "slot" ? "A" : "B"})`),
    td(n3(t.nominal), "num right"),
    td([t.kind_label, t.grade_label].filter(Boolean).join(" · ") || t.origin_label),
    td(t.plus === t.minus ? `±${n3(t.plus)}` : `+${n3(t.plus)} / −${n3(t.minus)}`, "num right"),
    td(`${n3(t.min)} ~ ${n3(t.max)}`, "num right"),
    td(srcRef(t.src_no, t.src_provisional)))));
  $("r-other").textContent = d.inputs.other.length
    ? "그 밖의 입력: " + d.inputs.other.map((o) => `${o.label}${o.symbol ? " " + o.symbol : ""} ${o.value}${o.unit ? " " + o.unit : ""}`).join(" · ")
    : "";

  $("r-keys").replaceChildren(...d.key_numbers.map((k) => el("tr", {}, th(k.label), td(`${n3(k.value)} ${k.unit}`, "num"))));
  $("r-pairs-wrap").hidden = !d.pairs.length;
  $("r-pairs").replaceChildren(...d.pairs.map((p) => el("tr", {}, td(p.label),
    ...[p.C_nom, p.C_min, p.C_max, p.C_min_eff, p.C_max_eff, p.rss_min, p.rss_max].map((v) => td(n3(v), "num right")))));
  $("r-notes").replaceChildren(...d.notes.map((n) => el("li", {}, n)));

  // 기여도: 묶음마다 한 줄 (판정에 걸린 묶음을 맨 위에). 항목별 mm·RSS 몫은 전체본과 결합부 계산 화면에서
  const c = d.contribution;
  const groups = c ? [...c.groups].sort((a, b) => (b.key === c.focus) - (a.key === c.focus)) : [];
  $("r-contrib").replaceChildren(el("table", { class: "report-table" },
    el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "묶음 (최악조건 변동 폭)"),
      el("th", { scope: "col" }, "항목별 몫 (큰 순)"))),
    el("tbody", {}, ...groups.map((g) => el("tr", { class: g.key === c.focus ? "tight" : "" },
      td(`${g.label} ${n3(g.total)} mm${g.key === c.focus ? " ← 판정에 걸린 묶음" : ""}`),
      td(g.items.map((i) => `${i.label} ${i.worst_pct.toFixed(0)}%`).join(" · ")))))));
  $("r-advice").replaceChildren(d.advice.length
    ? el("div", {}, el("h3", {}, "설계 권장안"), ...d.advice.map((a, i) => el("div", { class: "report-block" },
      el("p", {}, el("strong", {}, `${i + 1}. ${a.title}`),
        a.expected ? ` — 적용 후 예상: ${a.expected.grade_label}${a.expected.causes.length ? ` (${a.expected.causes.join(", ")})` : ""}` : "",
        a.changes.length ? ` · ${a.changes.map((x) => `${x.label} ${x.from_text} → ${x.to_text}`).join("; ")}` : ""))))
    : el("p", { class: "help" }, "모든 조건을 충족해 권장안이 없습니다."));

  $("r-std-head").textContent = `${d.standards.title} · 갱신일 ${d.standards.updated} · 임시값 ${d.standards.provisional_count}개 포함`;
  $("r-std-files").replaceChildren(...d.standards.files.map((f) => el("tr", {}, th(f.label), td(`${f.file} · 지문 ${f.sha256_12}`, "mono"))));
}

// 종류에 따라 내용이 달라지는 부분: 출처 목록(id만 / 전문), 계산식(판정 경로만 / 전체)
function renderTypeDependent(d, type) {
  const full = type === "full";
  $("r-sources").replaceChildren(full
    ? el("ol", {}, ...d.standards.sources.map((s) => el("li", { class: s.provisional ? "prov" : "" }, s.source)))
    : el("p", {}, d.standards.sources.map((s) => `[${s.no}] ${s.key}${s.provisional ? " ※" : ""}`).join(", "),
      el("span", { class: "help" }, " — ※ 임시값. 근거 문장 전체는 전체본에 있습니다.")));
  $("r-appendix").classList.toggle("page-break", full);
  const rows = full ? d.formulas : d.formulas.filter((e) => e.essential);
  $("r-trace-note").textContent = full
    ? `계산 과정 전체 ${d.formulas.length}줄입니다.`
    : `판정에 직접 쓰인 식 ${rows.length}줄만 실었습니다 (전체 ${d.formulas.length}줄). 전체 계산식은 '전체본'으로 보거나, `
      + `계산 기록 ${d.audit ? d.audit.id : ""}에서 같은 입력으로 다시 계산해 확인할 수 있습니다.`;
  $("r-trace").replaceChildren(...rows.map((e) => el("tr", {},
    td(`${e.label}${e.provisional ? " ※" : ""}`), td(e.formula, "mono"), td(e.substituted, "mono"), td(fmtValue(e), "num right"))));
}

function renderReport(d) {
  report = d;
  document.title = `${d.joint.name} 계산 보고서 · 공차 계산기`;
  $("back-link").href = `/clearance.html?pid=${encodeURIComponent(R_PID)}&jid=${encodeURIComponent(R_JID)}`
    + (R_MODE ? `&mode=${encodeURIComponent(R_MODE)}` : "");
  renderSummary(d);
  renderDetail(d);
  renderTypeDependent(d, currentType());
  $("report").hidden = false;
}

async function startReport() {
  const t = query("type");
  if (R_TYPES.includes(t)) document.querySelector(`input[name="rtype"][value="${t}"]`).checked = true;
  setType(currentType());
  if (!R_PID || !R_JID) {
    showError($("page-err"), { message: "프로젝트와 결합부를 지정해야 합니다. 결합부 계산 화면에서 '보고서'로 들어오세요." });
    return;
  }
  try {
    const mode = R_MODE ? `?mode=${encodeURIComponent(R_MODE)}` : "";
    renderReport(await api("GET", `/api/projects/${encodeURIComponent(R_PID)}/joints/${encodeURIComponent(R_JID)}/report${mode}`));
  } catch (e) { showError($("page-err"), e); }
}

for (const r of document.querySelectorAll('input[name="rtype"]')) r.addEventListener("change", () => setType(currentType()));
$("print-btn").addEventListener("click", () => window.print());
startReport();
