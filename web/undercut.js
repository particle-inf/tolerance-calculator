// 걸림량 계산·판정 화면 (2·3단계). 계산과 판정은 서버의 단위 기능이 하고, 이 화면은 입력과 결과 표시만 한다.
"use strict";

let expected = null;  // 검산 기대값 {assumptions, cases}
let timer = null;

// 화면에서 고르는 두 설정: 공칭 걸림량 방식(method), 판정 방식(mode). 저장된 기본값과 같으면 서버로 보내지 않는다.
const CHOICES = {
  method: { setting: "nominal_undercut_method", box: "method-choices", source: "method-source", saved: null, labels: {} },
  mode: { setting: "judgment_mode", box: "mode-choices", source: "mode-source", saved: null, labels: {} },
};
const ORIGIN_LABELS = { selected: "이번 계산에서 선택", user: "사용자 설정", default: "기본값" };
const GRADE_CLASS = { pass: "pass", caution: "caution", fail: "fail", incomplete: "incomplete" };
const STATUS_CLASS = { ok: "add", caution: "warn", fail: "del", not_calculated: "none" };

// 단위별 표시 자리수: mm는 소수점 3자리
function fmt(v, uom) {
  if (v === null || v === undefined) return "∞ (자기 잠김)";
  if (typeof v === "boolean") return v ? "예" : "아니오";
  if (typeof v !== "number") return String(v);
  const digits = { mm: 3, "N/mm": 2, N: 2, "%": 2 }[uom] ?? 4;
  return `${v.toFixed(digits)}${uom ? " " + uom : ""}`;
}

function tile(label, value, sub, cls) {
  return el("div", { class: `tile ${cls || ""}` },
    el("div", { class: "tile-label" }, label),
    el("div", { class: "tile-value" }, value),
    sub ? el("div", { class: "tile-sub" }, sub) : null);
}

function chosen(name) {
  return document.querySelector(`input[name="${name}"]:checked`)?.value || "";
}

function buildQuery() {
  const p = {
    alloy: $("alloy").value, L: $("L").value.trim(), t: $("t").value.trim(),
    b: $("b").value.trim(), Ty: $("Ty").value.trim(), Ty_rss: $("Ty_rss").value.trim(),
  };
  if (!p.Ty_rss) delete p.Ty_rss;
  for (const name of Object.keys(CHOICES)) {
    const v = chosen(name);
    if (v && v !== CHOICES[name].saved) p[name] = v;
  }
  return new URLSearchParams(p);
}

async function calculate() {
  try {
    const r = await api("GET", `/api/undercut?${buildQuery()}`);
    clearBox($("in-err"));
    render(r);
  } catch (e) {
    showError($("in-err"), e);
  }
}

function schedule() {
  clearTimeout(timer);
  timer = setTimeout(calculate, 250);
}

// 적용한 설정과 출처를 짧게 보여 주고, 근거 전체는 마우스를 올리면(title) 보이게 한다.
// 화면 읽기 프로그램에는 전체 문장을 읽어 준다.
function renderSource(name, info) {
  const c = CHOICES[name];
  const applied = c.labels[info.code] || info.code;
  const full = `${info.source} · 저장된 기본값: ${c.labels[info.default] || info.default}`;
  const box = $(c.source);
  box.title = full;
  box.replaceChildren(
    el("span", { "aria-hidden": "true" }, `적용: ${applied} · ${ORIGIN_LABELS[info.origin] || info.origin}`,
      info.provisional ? " " : null, info.provisional ? badge("임시값", "prov") : null),
    el("span", { class: "sr-only" }, `적용: ${applied}. ${full}`));
}

function renderJudgment(r) {
  const j = r.judgment;
  $("grade").replaceChildren(el("span", { class: `grade ${GRADE_CLASS[j.grade]}` }, j.grade_label));
  $("judgment-rule").textContent = `${j.rule_label} 기준 · ${CHOICES.mode.labels[j.mode] || j.mode}`;
  const rssNote = r.input.T_y_rss_given ? "" : " (T_y,RSS를 넣지 않아 최악조건 값과 같게 봤습니다)";
  $("judgment-causes").textContent =
    j.grade === "pass" ? "모든 조건을 최악조건으로 충족합니다."
      : j.grade === "caution" ? `최악조건으로는 미충족이지만 RSS로는 충족: ${j.causes.join(", ")}`
        : j.grade === "incomplete" ? `계산하지 않은 조건이 있어 판정을 보류합니다: ${j.missing.join(", ")}`
          : `원인: ${j.causes.join(", ")}${j.rss_causes.length ? "" : rssNote}`;
  $("conditions").replaceChildren(...j.conditions.map((c) =>
    el("li", { class: STATUS_CLASS[c.status] },
      el("span", { class: "tag" }, c.status_label),
      el("span", {}, el("strong", {}, c.label), ` · ${c.rule}`, el("br"),
        el("span", { class: "help" }, c.detail),
        c.status === "ok" ? null : el("span", { class: "help" }, ` → ${c.cause}`)))));
}

function render(r) {
  const v = r.values, n = r.nominal;
  $("prov-note").hidden = !r.provisional;
  renderSource("method", r.method);
  renderSource("mode", r.mode);
  renderJudgment(r);

  // 기대값 비교
  const ex = r.expected;
  $("expected-card").hidden = !ex;
  if (ex) {
    const rows = [
      ["탄성 한계 처짐 y_e", v.y_e, ex.y_e_mm, 3],
      ["최대 잔류 걸림량 K_sb·y_e", v.y_eff_max, ex.y_eff_max_mm, 3],
      ["최대 걸림량 y_max", v.y_max, ex.y_max_mm, 2],
      ["최소 걸림량 y_min", v.y_min, ex.y_min_mm, 2],
      ["공칭 걸림량 B", n.B, ex.y_nom_B_mm, 2],
      ["공칭 걸림량 A", n.A, ex.y_nom_A_mm, 2],
      ["삽입력 W_ins (N/mm)", r.insertion.W_ins_per_mm, ex.W_ins_N_per_mm, 2],
    ].map(([label, got, want, d]) => {
      const same = got !== null && Number(got.toFixed(d)) === want;
      return el("tr", {}, el("td", {}, label), el("td", { class: "num right" }, got === null ? "∞" : got.toFixed(d)),
        el("td", { class: "num right" }, want.toFixed(d)), el("td", {}, badge(same ? "일치" : "불일치", same ? "ok" : "dirty")));
    });
    const textRow = (label, got, want) => {
      const same = got === want;
      return el("tr", {}, el("td", {}, label), el("td", { class: "right" }, got || "없음"),
        el("td", { class: "right" }, want || "없음"), el("td", {}, badge(same ? "일치" : "불일치", same ? "ok" : "dirty")));
    };
    rows.push(textRow("판정", r.judgment.grade_label, ex.judgment));
    rows.push(textRow("원인", [...r.causes].sort().join(", "), [...ex.causes].sort().join(", ")));
    $("expected-rows").replaceChildren(...rows);
  }

  // 주요 결과 (조건을 못 맞춘 값은 빨간 카드)
  const status = Object.fromEntries(r.judgment.conditions.map((c) => [c.key, c.status]));
  const bad = (key) => (status[key] === "fail" ? "bad" : status[key] === "caution" ? "warn" : "");
  const ins = r.insertion, pull = r.pullout, dApplied = r.deformation[n.method];
  $("tiles").replaceChildren(
    tile("최대 잔류 걸림량 K_sb·y_e", fmt(v.y_eff_max, "mm"), `요구 잔류 걸림량 y_req ${fmt(v.y_req, "mm")}`,
      bad("retention_possible")),
    tile("최대 걸림량 y_max", fmt(v.y_max, "mm"), `허용 소성 변형률 ${(v.eps_p_allow * 100).toFixed(1)} %`),
    tile("최소 걸림량 y_min", fmt(v.y_min, "mm"), `y_ret ${fmt(v.y_ret, "mm")} · y_min,std ${fmt(v.y_min_std, "mm")}`),
    tile(`공칭 걸림량 (적용 ${n.method})`, fmt(n.applied, "mm"),
      `최악조건 ${fmt(n.y_low, "mm")} ~ ${fmt(n.y_high, "mm")} · 다른 방식 ${fmt(n.other, "mm")}`, bad("range_ok")),
    tile("영구 변형량 (적용 공칭)", fmt(dApplied.y_p, "mm"), `잔류 걸림량 ${fmt(dApplied.y_eff, "mm")}`),
    tile("삽입력 W_ins (y_max)", fmt(ins.W_ins_per_mm, "N/mm"),
      `손 조립 한계 ${fmt(v.hand_limit, "N/mm")} · b 전체 ${fmt(ins.W_ins_N, "N")}`, bad("hand_ok")),
    tile("이탈력 (최악조건 최소)", fmt(pull.W_out_per_mm, "N/mm"), `요구 이탈력 ${fmt(v.W_req, "N/mm")}`),
  );
  $("ymax-warn").textContent =
    "y_max 주의: 탄성 식으로 구한 값입니다. 영구 변형이 훅 뿌리에 몰리면 실제 변형률이 더 커져 균열 측으로 위험할 수 있으므로 사내 압입 시험으로 확인하세요.";

  $("method-rows").replaceChildren(...["A", "B"].map((m) => {
    const d = r.deformation[m];
    return el("tr", { class: m === n.method ? "new" : null },
      el("td", {}, CHOICES.method.labels[m] || m, m === n.method ? badge("적용", "current") : null),
      el("td", { class: "num right" }, fmt(d.y, "mm")),
      el("td", { class: "num right" }, fmt(d.y_eff, "mm")),
      el("td", { class: "num right" }, fmt(d.y_p, "mm")),
      el("td", { class: "num right" }, fmt(d.root_strain_pct, "%")));
  }));

  // 계산 기록 (계산식 창 안의 표. 창이 열려 있어도 최신 계산으로 바뀐다)
  $("trace-count").textContent = `${r.input.alloy}, L ${r.input.L_mm} mm, t ${r.input.t_mm} mm · 계산 ${r.trace.length}줄 · 판정 ${r.judgment.grade_label}`;
  $("trace-rows").replaceChildren(...r.trace.map((e) =>
    el("tr", {},
      el("td", {}, el("strong", {}, e.label), el("div", { class: "sub mono" }, `${e.unit} · ${e.key}`),
        e.note ? el("div", { class: "sub" }, e.note) : null),
      el("td", { class: "mono" }, e.formula),
      el("td", { class: "mono" }, e.substituted),
      el("td", { class: "num right" }, fmt(e.value, e.uom)),
      el("td", { class: "muted" }, e.provisional ? badge("임시값", "prov") : null,
        ...e.sources.map((s) => el("div", { class: "sub" }, s))))));
}

function renderChoices(settings) {
  for (const [name, c] of Object.entries(CHOICES)) {
    const s = settings.find((x) => x.key === c.setting);
    c.saved = s.value;
    c.labels = Object.fromEntries(s.choices.map((x) => [x.code, x.label]));
    const current = chosen(name) || s.value;
    $(c.box).replaceChildren(...s.choices.map((x) =>
      el("label", { class: "choice" },
        el("input", { type: "radio", name, value: x.code, checked: x.code === current }),
        el("span", {}, el("strong", {}, x.label), x.code === s.value ? el("small", {}, "저장된 기본값") : null))));
  }
}

async function saveDefault() {
  try {
    const body = {};
    for (const [name, c] of Object.entries(CHOICES)) body[c.setting] = chosen(name);
    const r = await api("PATCH", "/api/settings", body);
    renderChoices(r.settings);
    calculate();
  } catch (e) { showError($("in-err"), e); }
}

async function init() {
  try {
    const [std, exp, settings] = await Promise.all(
      [api("GET", "/api/standards"), api("GET", "/api/expected-results"), api("GET", "/api/settings")]);
    expected = exp;
    $("alloy").replaceChildren(...std.options.materials.map((m) => el("option", { value: m }, m)));
    renderChoices(settings.settings);
    $("b").value = exp.assumptions.b_mm;
    $("Ty").value = exp.assumptions.T_y_mm;
    $("presets").replaceChildren(...exp.cases.map((c) =>
      el("button", { type: "button", class: "small", onclick: () => {
        $("L").value = c.L_mm; $("t").value = c.t_mm;
        $("b").value = exp.assumptions.b_mm; $("Ty").value = exp.assumptions.T_y_mm; $("Ty_rss").value = "";
        calculate();
      } }, `${c.L_mm} × ${c.t_mm}`)));
    calculate();
  } catch (e) { showError($("in-err"), e); }
}

// 화면 위 창: 버튼으로 열고, 닫기 버튼·Esc·바깥(어두운 영역) 클릭으로 닫는다. 닫으면 연 버튼으로 포커스를 돌려준다.
function wireDialog(dialogId, openId, closeId) {
  const dlg = $(dialogId);
  $(openId).addEventListener("click", () => dlg.showModal());
  $(closeId).addEventListener("click", () => dlg.close());
  dlg.addEventListener("click", (ev) => { if (ev.target === dlg) dlg.close(); });
  dlg.addEventListener("close", () => $(openId).focus());
}
wireDialog("fig-dialog", "fig-open", "fig-close");      // 훅 치수 이미지
wireDialog("trace-dialog", "trace-open", "trace-close"); // 계산식 보기

$("in-form").addEventListener("input", schedule);
$("in-form").addEventListener("change", schedule);
$("in-form").addEventListener("submit", (ev) => { ev.preventDefault(); calculate(); });
$("save-default").addEventListener("click", saveDefault);
init();
