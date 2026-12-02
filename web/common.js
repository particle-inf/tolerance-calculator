// 모든 화면이 함께 쓰는 도우미. 화면 스크립트보다 먼저 불러온다.
"use strict";

const $ = (id) => document.getElementById(id);

// 요소 만들기. on으로 시작하는 속성은 이벤트로 연결한다. 글자는 textContent로만 넣는다.
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") node.className = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else if (v === true) node.setAttribute(k, "");
    else node.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c === undefined || c === null || c === false) continue;
    node.append(c instanceof Node ? c : String(c));
  }
  return node;
}

// API 호출. 실패하면 code·message를 담은 Error를 던진다.
async function api(method, url, body) {
  const opt = { method, headers: {} };
  const who = getAuthor();
  if (who) opt.headers["X-Author"] = encodeURIComponent(who);   // 계산 이력·권한 확인용 작성자 이름
  if (body !== undefined) {
    opt.headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(body);
  }
  const res = await fetch(url, opt);
  if (res.headers.get("X-App-Stale") === "1") showStaleBanner();
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = null; }
  if (!res.ok) {
    const err = (data && data.error) || { code: `HTTP_${res.status}`, message: "요청이 실패했습니다" };
    const e = new Error(err.message);
    e.code = err.code;
    throw e;
  }
  return data;
}

// 서버가 시작된 뒤 프로그램 파일이 바뀌었을 때: 화면(새 버전)과 서버(옛 버전)가 맞지 않아 오류가 날 수 있다
function showStaleBanner() {
  if (document.getElementById("stale-banner")) return;
  const box = el("div", { id: "stale-banner", class: "stale-banner", role: "alert" },
    el("strong", {}, "서버를 다시 시작하세요. "),
    "서버를 시작한 뒤 프로그램이 바뀌어, 화면과 서버의 버전이 맞지 않습니다. 이대로 쓰면 계산 결과가 일부 빠지거나 오류가 날 수 있습니다. "
    + "서버 창에서 Ctrl+C로 멈춘 뒤 ",
    el("code", {}, '$env:PYTHONPATH="src"; python -m web_app'),
    "로 다시 시작하고 이 화면을 새로 고치세요.");
  document.body.prepend(box);
}

function errorBox(e) {
  return el("p", { class: "error", role: "alert" }, e.code ? `${e.code} · ${e.message}` : e.message);
}

function showError(box, e) {
  box.hidden = false;
  box.replaceChildren(errorBox(e));
}

function clearBox(box) {
  box.replaceChildren();
  box.hidden = true;
}

// 서버 시각(UTC, ISO)을 이 PC 시간대의 "YYYY-MM-DD HH:mm"으로
function fmtTime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso || "";
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

function badge(text, kind) {
  return el("span", { class: `badge ${kind}` }, text);
}

// 부품·결합부를 저장하면 커밋 전까지 '임시 저장' 상태다. 커밋·취소는 프로젝트 목록에서 한다.
function statusBadge(dirty) {
  return dirty ? badge("임시 저장 (커밋 전)", "dirty") : badge("커밋됨", "ok");
}

function query(name) {
  return new URLSearchParams(location.search).get(name);
}

// ---------------------------------------------------------------- 작성자
// 커밋·복원·생성 기록에 남는 이름. 권한 관리(AccessControl) 전까지는 이 PC 브라우저에 저장한다.
const AUTHOR_KEY = "tc.author";

function getAuthor() {
  return (localStorage.getItem(AUTHOR_KEY) || "").trim();
}

function requireAuthor() {
  const a = getAuthor();
  if (!a) {
    const box = $("author");
    if (box) box.focus();
    const e = new Error("화면 오른쪽 위에 작성자 이름을 먼저 입력하세요");
    e.code = "AUTHOR_REQUIRED";
    throw e;
  }
  return a;
}

function initAuthor() {
  const box = $("author");
  if (!box) return;
  box.value = getAuthor();
  box.addEventListener("change", () => { localStorage.setItem(AUTHOR_KEY, box.value.trim()); showRole(); });
  showRole();
}

// 작성자 칸 옆에 역할 표시 (권한 확인이 꺼져 있으면 표시하지 않음)
async function showRole() {
  const box = $("author");
  if (!box) return;
  let badgeEl = document.getElementById("role-badge");
  try {
    const me = await api("GET", "/api/whoami");
    if (!me.enabled) { if (badgeEl) badgeEl.remove(); return; }
    if (!badgeEl) {
      badgeEl = el("span", { id: "role-badge", class: "badge neutral" });
      box.parentElement.append(badgeEl);
    }
    badgeEl.textContent = me.role_label;
    badgeEl.title = `할 수 있는 작업: ${Object.values(me.action_labels).join(" / ")}. ${me.note}`;
  } catch { /* 역할 표시는 보조 정보라 실패해도 화면은 쓸 수 있다 */ }
}

// ---------------------------------------------------------------- 변경 요약 문구
const FIELD_LABELS = {
  name: "이름", kind: "종류", alloy_code: "합금 번호", material: "재질", note: "메모",
  slot_part_id: "기준 부품", mate_part_id: "결합 상대", target: "결합 대상", method: "결합 방식", dimensions: "치수",
  finish: "표면처리",
};

function diffSentences(diff) {
  const out = [];
  for (const [key, label] of [["parts", "부품"], ["joints", "결합부"]]) {
    const d = diff[key];
    if (d.added.length) out.push(`${label} ${d.added.length}개 추가: ${d.added.join(", ")}`);
    if (d.removed.length) out.push(`${label} ${d.removed.length}개 삭제: ${d.removed.join(", ")}`);
    if (d.changed.length) {
      const items = d.changed.map((c) => `${c.name}(${c.fields.map((f) => FIELD_LABELS[f] || f).join("·")})`);
      out.push(`${label} ${d.changed.length}개 변경: ${items.join(", ")}`);
    }
  }
  return out;
}

document.addEventListener("DOMContentLoaded", initAuthor);

// 화면 위 창: 버튼으로 열고, 닫기 버튼·Esc·바깥(어두운 영역) 클릭으로 닫는다. 닫으면 연 버튼으로 포커스를 돌려준다.
function wireDialog(dialogId, openId, closeId) {
  const dlg = $(dialogId);
  $(openId).addEventListener("click", () => dlg.showModal());
  $(closeId).addEventListener("click", () => dlg.close());
  dlg.addEventListener("click", (ev) => { if (ev.target === dlg) dlg.close(); });
  dlg.addEventListener("close", () => $(openId).focus());
}
