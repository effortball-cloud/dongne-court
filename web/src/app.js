// 동네코트 — hk-guide(app.js)의 지도·시트·내 장소 구조를 가져와 공공 체육시설용으로 고친 것.
(() => {
"use strict";
const CFG = window.DC_CONFIG || {};
const ICS = window.DCICS;
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const store = {
  get(k, d) { try { const v = localStorage.getItem("dongnecourt." + k); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem("dongnecourt." + k, JSON.stringify(v)); } catch (e) {} },
};
const cfg = v => (v && !/^__\w+__$/.test(v) ? v : "");
const safeUrl = u => (typeof u === "string" && /^https?:\/\//i.test(u) ? u : "");
const ico = (n, c = "") => `<svg class="i ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;   // index.html 의 아이콘 모음
const num = n => Number(n || 0).toLocaleString("ko-KR");                                      // 천 단위 쉼표
const NOMAP = !window.L;
const SEOUL_GU = ["강남구","강동구","강북구","강서구","관악구","광진구","구로구","금천구","노원구","도봉구","동대문구","동작구","마포구",
  "서대문구","서초구","성동구","성북구","송파구","양천구","영등포구","용산구","은평구","종로구","중구","중랑구"];
const SEOUL_VIEW = [[37.43, 126.80], [37.70, 127.18]];

// ── 시간 (모든 비교는 KST 'YYYY-MM-DDTHH:MM' 문자열) ──
const pad = n => String(n).padStart(2, "0");
const kstNow = () => new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 16);
const DOW = ["일","월","화","수","목","금","토"];
const dowOf = d => new Date(Date.UTC(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10))).getUTCDay();
const dayDiff = (a, b) => Math.round((Date.UTC(+b.slice(0, 4), +b.slice(5, 7) - 1, +b.slice(8, 10)) - Date.UTC(+a.slice(0, 4), +a.slice(5, 7) - 1, +a.slice(8, 10))) / 864e5);
function md(s) { return s ? `${+s.slice(5, 7)}/${+s.slice(8, 10)}(${DOW[dowOf(s)]})` : ""; }
function when(s) { return s ? `${md(s)} ${s.slice(11, 16)}` : ""; }
function relDay(s) {
  const n = dayDiff(kstNow(), s);
  return n === 0 ? "오늘" : n === 1 ? "내일" : n === 2 ? "모레" : n > 0 ? `D-${n}` : "";
}
const fmtStamp = s => s ? `${+s.slice(5, 7)}/${+s.slice(8, 10)} ${s.slice(11, 16)}` : "-";
const todayStr = () => kstNow().slice(0, 10);
const addDay = (d, n) => new Date(Date.UTC(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10)) + n * 864e5).toISOString().slice(0, 10);
// 이번 주말 = 다가오는 토·일 (토요일이면 오늘·내일, 일요일이면 오늘만)
function weekendDays() { const t = todayStr(), w = dowOf(t); if (w === 0) return [t]; const sat = addDay(t, 6 - w); return [sat, addDay(sat, 1)]; }

// ── 예약 상태 (pipeline/common.py reservation_state 와 같은 규칙, 지금 시각으로 다시 계산) ──
const ST = {soon: "접수예정", open: "접수중", full: "예약마감", closed: "접수종료", paused: "일시중지", info: "안내중"};
function stateOf(s) {
  const n = kstNow();
  if (s.rb && n < s.rb) return "soon";
  if (s.re && n > s.re) return "closed";
  if (s.stTxt === "접수중") return "open";
  if (s.stTxt === "예약마감" || s.stTxt === "마감") return "full";
  if (s.stTxt === "접수종료" || s.stTxt === "예약종료") return "closed";
  if (/중지/.test(s.stTxt || "")) return "paused";
  return "info";
}
const stPill = st => `<span class="st ${st}">${ST[st]}</span>`;

// ── 데이터 ──
let D = null, META = {}, SP = {}, F = [], byId = {};
const favs = new Set(store.get("fav", []));
const saveFav = () => store.set("fav", [...favs]);
const mainSport = f => (f.sp || []).find(s => s !== "etc") || "etc";
const spKey = k => (SP[k] ? k : "etc");
const sg = k => `<svg class="i" aria-hidden="true"><use href="#s-${spKey(k)}"/></svg>`;      // 종목 선 아이콘
const spIc = f => sg(mainSport(f));
const cOf = f => "c-" + spKey(mainSport(f));                                                  // 종목색
// 시설 카드 맨 위 '코트 도면' (위에서 본 바닥 선, 400×140 안에서 가운데 맞춤)
const COURT = {
  basketball: `<path d="M60 -5H340V145H60Z M200 -5V145 M60 45.5H118V94.5H60 M340 45.5H282V94.5H340 M118 52A18 18 0 0 1 118 88 M282 52A18 18 0 0 0 282 88
    M60 4H89.9A67.5 67.5 0 0 1 89.9 136H60 M340 4H310.1A67.5 67.5 0 0 0 310.1 136H340 M72 61V79 M328 61V79"/><circle cx="200" cy="70" r="18"/><circle cx="76" cy="70" r="2.4"/><circle cx="324" cy="70" r="2.4"/>`,
  tennis: `<path d="M57 4H343V136H57Z M57 20.4H343 M57 119.6H343 M123.2 20.4V119.6 M276.8 20.4V119.6 M123.2 70H276.8 M57 70H64 M343 70H336"/><path class="net" d="M200 -2V142"/>`,
  soccer: `<path d="M50 -5H350V145H50Z M200 -5V145 M50 13A45 45 0 0 1 95 58V82A45 45 0 0 1 50 127 M350 13A45 45 0 0 0 305 58V82A45 45 0 0 0 350 127
    M50 58.8H43V81.2H50 M350 58.8H357V81.2H350"/><circle cx="200" cy="70" r="22.5"/><circle cx="200" cy="70" r="1.8"/><circle cx="118" cy="70" r="1.6"/><circle cx="282" cy="70" r="1.6"/>`,
  baseball: `<path d="M200 132L40 -28 M200 132L360 -28 M200 132L262 70L200 8L138 70Z M115 54A95 95 0 0 1 285 54 M188 125h-9v13h9 M212 125h9v13h-9"/>
    <circle cx="200" cy="77" r="9"/><path d="M262 66l4 4-4 4-4-4z M200 4l4 4-4 4-4-4z M138 66l4 4-4 4-4-4z M196 128h8v5l-4 3-4-3z"/>`,
  badminton: `<path d="M59.5 6H340.5V134H59.5Z M59.5 15.7H340.5 M59.5 124.3H340.5 M158.4 6V134 M241.6 6V134 M75.5 6V134 M324.5 6V134 M59.5 70H158.4 M241.6 70H340.5"/><path class="net" d="M200 0V140"/>`,
  etc: `<path d="M40 10H360V130H40Z M200 10V130 M40 40H86V100H40 M360 40H314V100H360"/><circle cx="200" cy="70" r="22"/>`,
};
const plateHTML = f => {
  const k = spKey(mainSport(f));
  return `<div class="plate ${f.mine ? "mine" : cOf(f)}"><svg viewBox="0 0 400 140" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${COURT[k]}</svg>
</div>`;
};
const isFree = f => f.fee === "free" || f.fee === "mixed";
const isOut = f => f.io === "out" || f.io === "mixed";
const isIn = f => f.io === "in" || f.io === "mixed";
const openSvcs = f => (f.rs || []).filter(s => stateOf(s) === "open");
const soonSvcs = f => (f.rs || []).filter(s => stateOf(s) === "soon").sort((a, b) => a.rb < b.rb ? -1 : 1);
const IO_TXT = {in: "실내", out: "실외", mixed: "실내·실외"};
const FEE_TXT = {free: "무료", mixed: "일부 무료", paid: "유료"};
const guOf = f => f.gu || f.area || "서울 밖";
const oldInfo = c => c && c.checked && dayDiff(c.checked, kstNow().slice(0, 10)) > 183;

// ── 내 코트: 이 폰 브라우저에만 저장 (파일로 내보내기·불러오기) ──
const inSeoulish = ll => Array.isArray(ll) && ll.length === 2 && ll.every(v => typeof v === "number" && isFinite(v)) && ll[0] > 36.9 && ll[0] < 38.2 && ll[1] > 126.3 && ll[1] < 127.8;
function cleanMine(x) {
  if (!x || typeof x !== "object") return null;
  const n = String(x.n || "").trim().slice(0, 60); if (!n) return null;
  const id = /^m_[\w-]{4,40}$/.test(x.id || "") ? x.id : "m_" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  return {id, n, sp: x.sp && SP[x.sp] ? x.sp : "etc", ll: inSeoulish(x.ll) ? x.ll.map(Number) : null,
    t: String(x.t || "").slice(0, 500), free: x.free === true ? true : x.free === false ? false : null, light: !!x.light};
}
let mine = [];
const saveMine = () => store.set("mine", mine);
function mineToF(m) {
  let gu = null, wx = null;          // 가장 가까운 시설의 구·날씨 격자를 빌려 쓴다 (격자는 5km)
  if (m.ll) { let best = 1e9; F.forEach(f => { if (f.ll && f.gu && !f.mine) { const d = km(m.ll, f.ll); if (d < best) { best = d; gu = f.gu; wx = d < 4 ? f.wx : null; } } }); }
  return {id: m.id, n: m.n, sp: [m.sp], ll: m.ll, io: "out", fee: m.free ? "free" : null, night: m.light || null, gu, wx, mine: true, memo: m.t, src: ["mine"], rs: []};
}

function km(a, b) {
  const R = 6371, dLat = (b[0] - a[0]) * Math.PI / 180, dLng = (b[1] - a[1]) * Math.PI / 180;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[0] * Math.PI / 180) * Math.cos(b[0] * Math.PI / 180) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}
const distTxt = d => d < 1 ? Math.round(d * 1000) + "m" : d.toFixed(1) + "km";
const emptyHTML = (title, body, btn, icon) => `<div class="empty"><span class="eic">${icon ? ico(icon) : sg("etc")}</span><b>${title}</b>${body}${btn ? `<br>${btn}` : ""}</div>`;
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.classList.add("on"); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove("on"), 2200); }

// ── 날씨·미세먼지 ──
const SKY_IC = {"맑음": "sun", "구름많음": "part", "흐림": "cloud"};
const isRainy = x => !!(x.pty || (x.pop != null && x.pop >= 50));
// 강수 형태가 없으면 낮 최고기온으로 가른다. 1도 이하면 눈
const wetWord = x => x.pty ? (/눈/.test(x.pty) ? "눈" : "비") : x.tmx != null && x.tmx <= 1 ? "눈" : "비";
const wIc = x => `<svg class="i" aria-hidden="true"><use href="#w-${isRainy(x) ? (wetWord(x) === "눈" ? "snow" : "rain") : (SKY_IC[x.sky] || "part")}"/></svg>`;
// 날짜별 예보: 시설 격자의 단기예보(오늘~3일 뒤) + 그 뒤는 중기예보(서울·인천·경기 한 구역, 있으면)
function gridDays(key) {
  const W = D && D.weather; if (!W) return null;
  const g = W.grids && W.grids[key], mid = W.mid && W.mid.days;
  if (!g) return null;
  const out = {};
  if (mid) Object.entries(mid).forEach(([d, x]) => { out[d] = Object.assign({mid: true}, x); });
  return Object.assign(out, g.days);
}
function wxDays(key) {
  const all = gridDays(key); if (!all) return null;
  const now = kstNow(), today = now.slice(0, 10);
  const late = +now.slice(11, 13) >= 18;          // 저녁 6시가 지나면 오늘은 빼고 앞날만
  const days = Object.keys(all).filter(d => late ? d > today : d >= today).sort();
  const wk = days.filter(d => [6, 0].includes(dowOf(d)) && dayDiff(today, d) <= 7).slice(0, 2);
  if (wk.length) return {label: "이번 주말", list: wk.map(d => [d, all[d]])};
  return {label: "다가오는 날씨", list: days.slice(0, 2).map(d => [d, all[d]])};
}
// 하루 한 줄: 요일 · 그림 · 하늘/강수 · 최저/최고
function wxDayHTML([d, x]) {
  const rain = isRainy(x);
  const when = x.popH != null ? `, ${x.popH}시부터` : "";   // 강수확률이 가장 높아지는 첫 시각
  const w = (rain ? `<span class="rain">${wetWord(x)} ${x.pop}%</span>${when}` : `${esc(x.sky || "")}${x.pop != null ? `, 강수 ${x.pop}%` : ""}`)
    + (x.mid ? ` <span class="tiny">서울 전체 예보</span>` : "");   // 4일 뒤부터는 구역 하나짜리 중기예보
  const t = x.tmn != null && x.tmx != null ? `<span class="lo">${x.tmn}°</span> / ${x.tmx}°` : "";
  return `<div class="wxd"><span class="d">${DOW[dowOf(d)]}</span>${wIc(x)}<span class="w">${w}</span><span class="t">${t}</span></div>`;
}
const rainRisk = key => { const w = wxDays(key), d = w && w.list.find(([, x]) => (x.pop || 0) >= 60); return d ? wetWord(d[1]) : ""; };
// ── 언제 칠 수 있나: 오늘 저녁 / 이번 주말 ──
const wet = x => !!(x && (x.pty || (x.pop || 0) >= 60));
const roofed = f => isIn(f);                                     // 실내·실내외 겸용은 비와 상관없이
const dayOf = (f, d) => { const all = f.wx && gridDays(f.wx); return all ? all[d] || null : null; };
const dryOn = (f, d) => roofed(f) || !wet(dayOf(f, d));         // 예보가 아직 없으면 거르지 않는다
const lateOpen = f => { const m = /~\s*(\d{1,2})/.exec(f.hrs || ""); return !!m && (+m[1] >= 20 || +m[1] <= 3); };
const eveOK = f => !!(f.night || (roofed(f) && lateOpen(f)));
const tonightOK = f => eveOK(f) && dryOn(f, todayStr());
const dayOK = f => (!MF.day.eve || eveOK(f)) && dryOn(f, MF.day.d);          // 말로 고른 하루
const dayName = () => MF.day ? md(MF.day.d) + (MF.day.eve ? " 저녁" : "") : "";
const weekendOK = f => weekendDays().some(d => dryOn(f, d));
const hasForecast = d => !!(D && D.weather && ((D.weather.mid && D.weather.mid.days && D.weather.mid.days[d])
  || Object.values(D.weather.grids || {}).some(g => g.days && g.days[d])));
function whenNote() {
  if (MF.conds.has("weekend")) {
    const ds = weekendDays();
    return ds.some(hasForecast) ? `${ds.map(d => DOW[dowOf(d)]).join("·")} 중 비나 눈 예보 없는 날이 있는 곳` : "주말 예보 전이라 날씨는 빼고 골랐어요";
  }
  if (MF.conds.has("day")) return (MF.day.eve ? "조명·야간 이용 되는 곳" : "") + (hasForecast(MF.day.d) ? `${MF.day.eve ? " 중 " : ""}그날 비나 눈 예보 없는 곳` : `${MF.day.eve ? ", " : ""}예보 전이라 날씨는 빼고 골랐어요`);
  if (MF.conds.has("tonight")) return hasForecast(todayStr()) ? "조명·야간 이용 되고 오늘 비나 눈 예보 없는 곳" : "조명·야간 이용 되는 곳";
  return "";
}
function whenRow(f) {          // 이번 주말이나 하루를 고르면 목록 줄에 요일별 하늘을 붙인다
  const ds = MF.conds.has("weekend") ? weekendDays() : MF.conds.has("day") ? [MF.day.d] : [];
  if (roofed(f)) return "";
  const parts = ds.map(d => { const x = dayOf(f, d); return x ? `${DOW[dowOf(d)]} ${wet(x) ? wetWord(x) : esc(x.sky || "비 없음")}` : ""; }).filter(Boolean);
  return parts.join(", ");
}
function airTxt(gu) {
  const a = D && D.air && D.air.gu && D.air.gu[gu]; if (!a) return "";
  return `미세먼지 ${a.g10 || "-"}${a.pm10 != null ? ` ${a.pm10}㎍` : ""}, 초미세먼지 ${a.g25 || "-"}${a.pm25 != null ? ` ${a.pm25}㎍` : ""}`;
}
const wxBase = () => D.weather && D.weather.base ? `기상청 ${fmtStamp(D.weather.base)} 발표` : "";

// ── 카드 ──
function keyLines(f) {
  const out = [], op = openSvcs(f), soon = soonSvcs(f)[0];
  if (op.length) {
    const end = op.map(s => s.re).filter(Boolean).sort()[0];
    out.push(`${ico("cal")}<span><b>지금 접수중</b>${end ? ` ${esc(when(end))}까지` : ""}</span>`);
  } else if (soon) out.push(`${ico("cal")}<span><b>${esc(when(soon.rb))} 접수 시작</b> ${esc(relDay(soon.rb))}</span>`);
  if (f.hrs) out.push(`${ico("clock")}<span>이용 ${esc(f.hrs)}${f.closed ? `, ${esc(f.closed)} 쉼` : ""}</span>`);
  return out.length ? `<div class="keys">${out.map(x => `<p class="key">${x}</p>`).join("")}</div>` : "";
}
function tags(f) {
  const b = [];
  if (f.fee) b.push(esc(FEE_TXT[f.fee]));
  if (f.io) b.push(esc(IO_TXT[f.io] + (f.ioG ? "(추정)" : "")));
  if (f.night) b.push(f.cur && f.cur.light ? "조명 있음" : "야간 이용");
  if (f.cur) b.push(`<span class="cur">${ico("check")}확인한 코트</span>`);
  if (f.wx && isOut(f) && rainRisk(f.wx)) b.push(`<span class="rain">${rainRisk(f.wx)} 예보</span>`);
  if (f.ex) b.push(`<span class="ex">예시 데이터</span>`);
  return b.length ? `<p class="tags">${b.map(x => x.startsWith("<") ? x : `<span>${x}</span>`).join("")}</p>` : "";
}
function curatedBox(f) {
  const c = f.cur; if (!c) return "";
  const yn = v => v === true ? "있음" : v === false ? "없음" : "모름";
  const facts = [];
  if (c.hoops != null) facts.push(`골대 ${esc(c.hoops)}개`);
  if (c.light != null) facts.push(`조명 ${yn(c.light)}${c.light && c.lightTo ? `(${esc(c.lightTo)}까지)` : ""}`);
  if (c.floor) facts.push(esc(c.floor) + " 바닥");
  if (c.wc != null) facts.push(`화장실 ${yn(c.wc)}`);
  if (c.park != null) facts.push(`주차 ${yn(c.park)}`);
  return `<div class="sec"><h4>가서 확인한 것 <small>${esc(c.checked || "")}</small></h4>
    <div class="facts">${facts.map(x => `<span>${x}</span>`).join("")}</div>
    ${c.note ? `<p class="muted" style="margin:8px 0 0;font-size:14px">${esc(c.note)}</p>` : ""}
    ${oldInfo(c) ? `<p class="warnline">확인한 지 6개월이 넘었어요. 지금과 다를 수 있어요.</p>` : ""}</div>`;
}
function wxBox(f) {
  const w = f.wx && wxDays(f.wx), air = airTxt(f.gu);
  if (!w && !air) return "";
  return `<div class="sec"><h4>${w ? esc(w.label) : "공기"} <small>${wxBase()}</small></h4>
    ${w ? w.list.map(wxDayHTML).join("") : ""}
    ${w && isOut(f) && rainRisk(f.wx) ? `<p class="warnline">실외 시설이라 비가 오면 쓰기 어려워요.</p>` : ""}
    ${air ? `<div class="wxa">${air}, ${esc(f.gu)} ${fmtStamp(D.air.time).split(" ")[1] || ""} 측정</div>` : ""}</div>`;
}
function svcHTML(f, s) {
  const st = stateOf(s);
  const range = s.rb || s.re ? `접수 ${when(s.rb)} ~ ${when(s.re)}` : "";
  const meta = [s.pay, s.sel, s.unit && `${s.unit} 단위`, s.rolling, s.vmin && s.vmax && `이용 ${s.vmin}~${s.vmax}`].filter(Boolean).map(esc).join(", ");
  const calBtn = st === "soon" ? `<button class="btn sm" data-ics="${esc(s.id)}" data-fid="${esc(f.id)}">${ico("calplus")}캘린더에 넣기</button>`
    : st === "open" && s.re && dayDiff(kstNow(), s.re) <= 45 ? `<button class="btn sm" data-ics="${esc(s.id)}" data-fid="${esc(f.id)}" data-end="1">${ico("calplus")}마감 알림 넣기</button>` : "";
  const url = safeUrl(s.url);
  return `<div class="svc"><div class="sn">${stPill(st)}<span>${esc(s.n)}</span></div>
    <div class="sm">${esc(range)}${st === "soon" ? ` <b>${esc(relDay(s.rb))}</b>` : ""}</div>
    ${meta ? `<div class="sm">${meta}</div>` : ""}
    ${s.fee ? `<div class="sm">이용료(원문): ${esc(s.fee)}</div>` : ""}
    <div class="btns">${url ? `<a class="btn sm p" href="${esc(url)}" target="_blank" rel="noopener">예약 사이트${ico("ext", "s")}</a>` : ""}${calBtn}</div></div>`;
}
function cardHTML(f, opts = {}) {
  const loc = [f.mine ? "내 코트" : null, (SP[mainSport(f)] || {}).n, guOf(f), f.subs && f.subs.length ? f.subs.slice(0, 3).join(", ") + (f.subs.length > 3 ? " 외" : "") : f.typ].filter(Boolean).map(x => `<span>${esc(x)}</span>`).join("")
    + (myPos && f.ll ? `<span class="dist">${distTxt(km(myPos, f.ll))}</span>` : "");
  const kv = [];
  if (f.ad) kv.push(["주소", esc(f.ad)]);
  if (f.llSrc) kv.push(["위치", `<span class="tiny">${f.llSrc === "장소검색" ? "이름으로 검색해 찾은 위치" : "주소로 찾은 위치"}라 조금 다를 수 있어요</span>`]);
  if (f.hrs) kv.push(["이용시간", esc(f.hrs)]);
  if (f.closed) kv.push(["휴관일", esc(f.closed)]);
  if (f.feeTxt) kv.push(["이용료", esc(f.feeTxt)]);
  if (f.courts) kv.push(["코트 수", esc(f.courts)]);
  if (f.org) kv.push(["운영 기관", esc(f.org)]);
  if (f.tel) kv.push(["전화", `<a href="tel:${esc(f.tel.replace(/[^\d-]/g, ""))}">${esc(f.tel)}</a>`]);
  if (safeUrl(f.home)) kv.push(["홈페이지", `<a href="${esc(f.home)}" target="_blank" rel="noopener">열기 ↗</a>`]);
  if (f.memo) kv.push(["메모", esc(f.memo)]);
  const rs = (f.rs || []).slice().sort((a, b) => {
    const o = {soon: 0, open: 1, info: 2, full: 3, paused: 4, closed: 5};
    return (o[stateOf(a)] - o[stateOf(b)]) || ((a.rb || "") < (b.rb || "") ? -1 : 1);
  });
  const shown = rs.slice(0, 4), rest = rs.slice(4);
  const res = rs.length ? `<div class="sec"><h4>예약 ${num(rs.length)}건 <small>예약·결제는 각 예약 사이트에서 해요</small></h4>
      ${shown.map(s => svcHTML(f, s)).join("")}
      ${rest.length ? `<details class="more"><summary>예약 ${num(rest.length)}건 더 보기</summary>${rest.map(s => svcHTML(f, s)).join("")}</details>` : ""}</div>`
    : (f.mine ? "" : `<p class="muted" style="margin:16px 0 0;font-size:14px">예약 없이 쓰는 곳이거나, 서울 공공서비스예약에 없는 시설이에요.</p>`);
  const ll = f.ll;
  const kakao = ll ? `https://map.kakao.com/link/to/${encodeURIComponent(f.n)},${ll[0]},${ll[1]}` : `https://map.kakao.com/?q=${encodeURIComponent(f.n)}`;
  const naver = `https://map.naver.com/p/search/${encodeURIComponent((f.gu || "") + " " + f.n)}`;
  const fav = favs.has(f.id);
  // 자주 누르는 것(길찾기·지도·공유·찜)은 이름 바로 아래 한 줄로
  const acts = [`<a class="act" href="${kakao}" target="_blank" rel="noopener">${ico("route")}길찾기</a>`,
    `<a class="act" href="${naver}" target="_blank" rel="noopener">${ico("map")}네이버 지도</a>`];
  if (opts.mapBtn && ll) acts.push(`<button class="act" data-onmap="${esc(f.id)}">${ico("pin")}지도에서</button>`);
  if (!f.mine) acts.push(`<button class="act" data-share="${esc(f.id)}">${ico("share")}공유</button>`,
    `<button class="act heart ${fav ? "on" : ""}" data-fav="${esc(f.id)}" aria-label="찜하기" aria-pressed="${fav}">${ico("heart")}찜</button>`);
  return `<div class="card">
    ${plateHTML(f)}
    <h2 class="nm">${esc(f.n)}</h2>
    ${loc ? `<p class="loc">${loc}</p>` : ""}
    ${keyLines(f)}
    ${tags(f)}
    ${opts.note ? `<p class="warnline">${opts.note}</p>` : ""}
    <div class="acts">${acts.join("")}</div>
    ${liveBox(f)}${curatedBox(f)}${res}${wxBox(f)}
    ${kv.length ? `<div class="sec"><h4>시설 정보</h4><dl class="kv">${kv.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl></div>` : ""}
    <div class="foot">${f.mine ? `<div class="btns" style="margin:8px 0"><button class="btn sm" data-mine-edit="${esc(f.id)}">${ico("edit")}고치기</button><button class="btn sm" data-mine-del="${esc(f.id)}">${ico("trash")}지우기</button></div>`
        : `<button class="linkbtn" data-report="${esc(f.id)}">${ico("flag")}정보가 틀렸어요</button>`}
      <p class="src">출처 ${srcTxt(f)}</p></div>
  </div>`;
}
function srcTxt(f) {
  const n = {seoul_yeyak: "서울시 공공서비스예약", kspo_faci: "국민체육진흥공단 전국체육시설", kspo_badminton: "국민체육진흥공단 배드민턴 시설",
    curated: "직접 확인", mine: "내가 추가(이 폰에만 저장)"};
  return (f.src || []).map(s => n[s] || s).join(", ") + (f.cur && !(f.src || []).includes("curated") ? ", 직접 확인" : "");
}
function nextTxt(f) {
  const soon = soonSvcs(f)[0];
  if (soon) return `${stPill("soon")}<span>${when(soon.rb)} <b>${relDay(soon.rb)}</b></span>`;
  const op = openSvcs(f);
  if (op.length) return `${stPill("open")}<span>예약 ${num(op.length)}건</span>`;
  if ((f.rs || []).length) return `<span class="muted">예약 ${num(f.rs.length)}건, 지금은 접수 없음</span>`;
  return "";
}
function rowHTML(f, origin) {
  const meta = [guOf(f), f.io && IO_TXT[f.io], f.fee && FEE_TXT[f.fee], f.ex && "예시"].filter(Boolean).map(x => `<span>${esc(x)}</span>`);
  if (f.cur) meta.push(`<span class="cur">${ico("check")}확인한 코트</span>`);
  const wr = whenRow(f);
  if (wr) meta.push(`<span>${wr}</span>`);
  else if (f.wx && isOut(f) && rainRisk(f.wx)) meta.push(`<span class="rain">${rainRisk(f.wx)} 예보</span>`);
  const nx = nextTxt(f);
  return `<div class="row" data-open="${esc(f.id)}" role="button" tabindex="0">
    <div class="ric ${f.mine ? "mine" : cOf(f) + (isFree(f) ? " free" : "")}" aria-hidden="true">${spIc(f)}</div>
    <div class="rmain"><div class="rnm">${esc(f.n)}</div><div class="rmeta">${meta.join("")}</div>${nx ? `<div class="rnext">${nx}</div>` : ""}</div>
    ${origin && f.ll ? `<div class="rdist">${distTxt(km(origin, f.ll))}</div>` : ""}</div>`;
}

// ── 탭 ──
const TABS = ["map", "cal", "mine", "info"];
function go(tab, fromPop) {
  if (!TABS.includes(tab)) tab = "map";
  if (picking && tab !== "map") endPick();
  $$("section.page").forEach(s => s.classList.toggle("on", s.id === "p-" + tab));
  document.body.classList.toggle("map-on", tab === "map");
  $$("nav.tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === tab));
  closeSheet(true);
  if (location.hash !== "#" + tab) { if (fromPop || !location.hash) history.replaceState(null, "", "#" + tab); else history.pushState(null, "", "#" + tab); }
  if (tab === "map") setTimeout(() => { if (map) { map.invalidateSize(); if (!mapViewSet) { mapViewSet = true; fitSeoul(); } } }, 30);
  if (tab === "cal") renderCal();
  if (tab === "mine") renderMine();
  window.scrollTo(0, 0);
}

// ── 지도 탭: 구(1개) + 종목(여러 개, OR) + 조건(여러 개, AND) ──
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;      // 없는 브라우저에서는 마이크 대신 돋보기
let rec = null;
let map, cluster, markers = {}, meMarker = null, mapViewSet = false, listMode = false, myPos = null;
const MF = {gu: store.get("gu", "all"), sp: null, conds: new Set(), q: "", day: null};     // day: {d, eve} 말로 고른 하루
const COND = {
  tonight: {n: "오늘 저녁", g: "when", f: tonightOK},
  weekend: {n: "이번 주말", g: "when", f: weekendOK},
  day: {get n() { return dayName(); }, g: "when", f: dayOK},          // 말로 찾기에서만 켜진다. 끄면 칩도 사라진다
  free: {n: "무료", f: isFree},
  out: {n: "실외", f: isOut, off: "in"},
  in: {n: "실내", f: isIn, off: "out"},
  night: {n: "야간·조명", f: f => !!f.night},
  open: {n: "지금 접수중", f: f => openSvcs(f).length > 0},
  fav: {n: "찜한 곳", f: f => favs.has(f.id)},
};
const searchText = f => [f.n, f.gu, f.area, f.ad, ...(f.subs || []), ...(f.sp || []).map(s => (SP[s] || {}).n), ...(f.rs || []).map(s => s.n)].join(" ").toLowerCase();
function matchMap(f, needLL) {
  if (needLL && !f.ll) return false;
  if (MF.gu !== "all") { if (MF.gu === "out") { if (f.gu) return false; } else if (f.gu !== MF.gu) return false; }
  if (!(f.sp || []).some(s => MF.sp.has(s))) return false;
  for (const k of MF.conds) if (!COND[k].f(f)) return false;
  if (MF.q && !searchText(f).includes(MF.q.toLowerCase())) return false;
  return true;
}
// 핀: 종목색 + 종목 선 아이콘. 네모 = 예약하는 곳, 동그라미 = 무료로 여는 곳, 검은 점 = 지금 접수중
function pinIcon(f, sel) {
  const cls = ["pin", f.mine ? "mine" : cOf(f), isFree(f) && !f.mine ? "free" : "", favs.has(f.id) ? "fav" : "", sel ? "sel" : ""].join(" ");
  return L.divIcon({className: "", iconSize: [44, 44], iconAnchor: [22, 22],
    html: `<div class="hit"><div class="${cls}">${spIc(f)}${openSvcs(f).length ? '<span class="dot"></span>' : ""}${f.cur ? `<span class="ok">${ico("check")}</span>` : ""}</div></div>`});
}
function tileLayer() {
  const vk = cfg(CFG.VWORLD_KEY);
  if (vk) return L.tileLayer(`https://api.vworld.kr/req/wmts/1.0.0/${encodeURIComponent(vk)}/Base/{z}/{y}/{x}.png`,
    {maxZoom: 19, minZoom: 7, attribution: '&copy; <a href="https://www.vworld.kr/" target="_blank" rel="noopener">VWorld</a>'});
  return L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    {maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>'});
}
// 서랍 맨 위 한 문장: "서울에서 오늘 저녁 농구할 수 있는 곳 47곳"
const DO = {basketball: "농구할", baseball: "야구할", tennis: "테니스 칠", badminton: "배드민턴 칠"};
function summary(n) {
  const keys = Object.keys(SP), on = keys.filter(k => MF.sp.has(k)), all = on.length === keys.length;
  const place = MF.gu === "all" ? "서울에서" : MF.gu === "out" ? "서울 밖에서" : `${MF.gu}에서`;
  const time = MF.conds.has("tonight") ? "오늘 저녁 " : MF.conds.has("weekend") ? "이번 주말 " : MF.conds.has("day") ? dayName() + " " : "";
  const act = all ? "운동할" : on.length === 1 ? DO[on[0]] || `${SP[on[0]].n} 할` : `${on.map(k => SP[k].n).join("·")} 할`;
  const can = `${place} ${time}${act} 수 있는 곳`;
  const cap = !MF.q ? can : time || !all ? `${can} 중 ‘${MF.q}’` : `${place} ‘${MF.q}’로 찾은 곳`;
  const extra = [...MF.conds].filter(k => !COND[k].g).map(k => COND[k].n);
  return `<b>${num(n)}<small>곳</small></b><span class="cap">${esc(cap)}</span>${extra.length ? `<span class="ex">${esc(extra.join(", "))}만 골랐어요</span>` : ""}`;
}
function renderMarkers(said) {          // said: 말로 찾은 직후, 못 거른 말이 있으면 한 줄
  if (!NOMAP) F.forEach(f => {
    const m = markers[f.id], show = matchMap(f, true);
    if (show && !m) { const mk = L.marker(f.ll, {icon: pinIcon(f, selId === f.id), keyboard: true, title: f.n, sp: mainSport(f)}).on("click", () => openSheet(f.id)); markers[f.id] = mk; cluster.addLayer(mk); }
    else if (!show && m) { cluster.removeLayer(m); delete markers[f.id]; }
  });
  const all = F.filter(f => matchMap(f, false));
  $("#mapcount").innerHTML = summary(all.length)
    + (said ? `<span class="said">${esc(said)}</span>` : "")
    + (whenNote() ? `<span class="wn">${esc(whenNote())}</span>` : "")
    + (all.length ? "" : `<button class="linkbtn" data-reset="map">조건 지우기</button>`);
  if (listMode) { renderMapList(all); placeList(); }
  renderWxBar();
}
function renderMapList(all) {
  all = all || F.filter(f => matchMap(f, false));
  const c = map && map.getCenter(), origin = myPos || (c ? [c.lat, c.lng] : null);
  if (origin) all.sort((a, b) => (a.ll ? km(origin, a.ll) : 999) - (b.ll ? km(origin, b.ll) : 999));
  const noLL = all.filter(f => !f.ll).length;
  $("#mapList").innerHTML = (all.length ? `<div class="lhead">${myPos ? "내 위치에서 가까운 순" : "지도 가운데에서 가까운 순"}이에요.${noLL ? ` 위치를 모르는 ${num(noLL)}곳은 맨 아래에 있어요.` : ""}</div>` : "")
    + (all.map(f => rowHTML(f, origin)).join("")
      || emptyHTML(MF.q ? `‘${esc(MF.q)}’에 맞는 곳이 없어요` : "조건에 맞는 곳이 없어요", MF.q ? "띄어쓰기를 빼거나 동네 이름으로 찾아보세요." : "구, 종목, 조건을 넓혀 보세요.", `<button class="btn" data-reset="map">조건 지우기</button>`));
}
// 서랍 아래 날씨 한 줄: 이번 주말(또는 다가오는 이틀) + 미세먼지
function renderWxBar() {
  const el = $("#wxbar"); if (!el || !D) return;
  let key = META.city_wx, where = "";
  if (MF.gu !== "all" && MF.gu !== "out") {
    const f = F.find(x => x.gu === MF.gu && x.wx && D.weather.grids[x.wx]);
    if (f) { key = f.wx; where = MF.gu + " "; }
  }
  const w = key && wxDays(key);
  const a = D.air && D.air.gu && D.air.gu[MF.gu !== "all" && MF.gu !== "out" ? MF.gu : "중구"];
  if (!w && !a) { el.hidden = true; return; }
  el.hidden = listMode;
  const day = ([d, x]) => `<span class="wdy">${wIc(x)}<b>${DOW[dowOf(d)]}</b>${isRainy(x) ? `<span class="rain">${wetWord(x)} ${x.pop}%</span>` : esc(x.sky || "")}${x.tmn != null && x.tmx != null ? ` ${x.tmn}°/${x.tmx}°` : ""}</span>`;
  el.innerHTML = (w ? `<span class="wl">${esc(where + w.label)}</span>${w.list.map(day).join("")}` : "")
    + (a && a.g10 ? `<span class="wdy">미세먼지 <b>${esc(a.g10)}</b></span>` : "");
}
let selId = null, sheetOpen = false;
function openSheet(id, opts) {
  const f = byId[id]; if (!f) return;
  if (selId && markers[selId] && byId[selId]) markers[selId].setIcon(pinIcon(byId[selId]));
  selId = id;
  if (markers[id]) markers[id].setIcon(pinIcon(f, true));
  showSheet(cardHTML(f, Object.assign({mapBtn: !$("#p-map").classList.contains("on") || listMode}, opts || {})));
}
function showSheet(html) {
  $("#sheet-body").innerHTML = html;
  if (!sheetOpen) history.pushState({sheet: true}, "", location.href);
  sheetOpen = true;
  $("#sheet").classList.add("on"); $("#backdrop").classList.add("on"); document.body.classList.add("sheet-on");
  $("#sheet").scrollTop = 0;
}
function closeSheet(silent) {
  const was = sheetOpen; sheetOpen = false;
  if (was && !silent && history.state && history.state.sheet) history.back();
  $("#sheet").classList.remove("on"); $("#backdrop").classList.remove("on"); document.body.classList.remove("sheet-on");
  if (selId && markers[selId] && byId[selId]) markers[selId].setIcon(pinIcon(byId[selId]));
  selId = null;
}
function showOnMap(id) {
  const f = byId[id]; if (!f) return;
  if (!f.ll) { openSheet(id, {note: "위치 정보가 없는 시설이라 지도에 핀이 없어요. 카카오맵·네이버 지도로 찾아보세요."}); return; }
  mapViewSet = true; go("map"); setListMode(false, "quiet");
  if (NOMAP) { openSheet(id); return; }
  if (!matchMap(f, true)) { MF.gu = "all"; $("#guSel").value = "all"; (f.sp || []).forEach(s => MF.sp.add(s)); MF.conds.clear(); MF.q = ""; $("#mapQ").value = ""; syncSearchBtn(); syncChips(); renderMarkers(); }
  setTimeout(() => { map.invalidateSize(); map.setView(f.ll, 16, {animate: false}); openSheet(id); }, 60);
}
function syncChips() {
  const allOn = Object.keys(SP).every(k => MF.sp.has(k));
  $$("#spChips .chip").forEach(ch => ch.classList.toggle("on", ch.dataset.all ? allOn : (!allOn && MF.sp.has(ch.dataset.k))));
  $$("#condChips .chip").forEach(ch => { const on = MF.conds.has(ch.dataset.k); ch.classList.toggle("on", on); ch.setAttribute("aria-pressed", on);
    if (ch.dataset.k === "day") { ch.hidden = !on; ch.innerHTML = ico("cal") + esc(dayName()); } });
}
function resetMap() {
  MF.sp = new Set(Object.keys(SP)); MF.conds.clear(); MF.q = ""; $("#mapQ").value = ""; syncSearchBtn();
  MF.gu = "all"; $("#guSel").value = "all"; store.set("gu", "all");
  syncChips(); renderMarkers(); fitSeoul();
}
// 목록: 서랍이 위(검색·칩 바로 아래)까지 펼쳐진다
// how: 비움 = 버튼·끌기(닫을 때 뒤로가기로 기록 정리) / "pop" = 뒤로가기로 온 것 / "quiet" = 다른 이동이 바로 이어질 때(기록만 고쳐 둠)
function setListMode(on, how) {
  const st = history.state || {};
  if (on && !listMode && how !== "pop" && !st.list) history.pushState({list: true}, "", location.href);
  if (!on && listMode && st.list) { if (!how) history.back(); else if (how === "quiet") history.replaceState(null, "", location.href); }
  listMode = on;
  $("#mapList").hidden = !on;
  $(".map-wrap").classList.toggle("listing", on);
  $("#listBtn").innerHTML = on ? `${ico("map")}<span class="t">지도</span>` : `${ico("list")}<span class="t">목록</span>`;
  $("#listBtn").setAttribute("aria-label", on ? "지도 보기" : "목록 보기");
  if (on) { closeSheet(); renderMapList(); }
  placeList();
  renderWxBar();
}
function syncSearchBtn() {
  const has = !!MF.q;
  $("#searchBtn").innerHTML = ico(has ? "x" : SR ? "mic" : "search");
  $("#searchBtn").setAttribute("aria-label", has ? "검색어 지우기" : SR ? "말로 찾기" : "찾기");
}
function placeList() {
  const dr = $("#drawer"), wrap = $(".map-wrap");
  if (!listMode) { dr.style.top = ""; return; }
  dr.style.top = Math.round($(".map-top").getBoundingClientRect().bottom - wrap.getBoundingClientRect().top + 6) + "px";
}
window.addEventListener("resize", () => listMode && placeList());
function viewPad(extra) {
  const wrap = $(".map-wrap").getBoundingClientRect(), top = $(".map-top").getBoundingClientRect().bottom - wrap.top;
  const desk = innerWidth >= 1000, dh = listMode || desk ? 0 : $("#drawer").offsetHeight;
  return Object.assign({paddingTopLeft: [desk ? 432 : 8, Math.max(0, top) + 8], paddingBottomRight: [8, dh + 8]}, extra || {});
}
const fitSeoul = () => { if (map) map.fitBounds(SEOUL_VIEW, viewPad()); };
function fitGu() {
  if (!map) return;
  if (MF.gu === "all") { fitSeoul(); return; }
  fitTo(F.filter(f => MF.gu === "out" ? !f.gu : f.gu === MF.gu));
}
function fitTo(list) {
  const lls = list.filter(f => f.ll).map(f => f.ll);
  if (map && lls.length) map.fitBounds(L.latLngBounds(lls).pad(0.15), viewPad({maxZoom: 15}));
}
function guOptions(sel, withOut) {
  const used = new Set(F.map(f => f.gu).filter(Boolean));
  const outN = F.filter(f => !f.gu).length;
  return `<option value="all">서울 전체</option>` + SEOUL_GU.map(g => `<option value="${g}" ${sel === g ? "selected" : ""}>${g}${used.has(g) ? "" : " (0)"}</option>`).join("")
    + (withOut && outN ? `<option value="out" ${sel === "out" ? "selected" : ""}>서울 밖 시설</option>` : "");
}
function makeMap() {
  if (NOMAP || map) return;
  {
    map = L.map("map", {zoomControl: false, attributionControl: true, maxZoom: 19, zoomSnap: 0.5}).setView([37.5665, 126.978], 11);
    tileLayer().addTo(map);
    cluster = L.markerClusterGroup({maxClusterRadius: z => z >= 17 ? 16 : z >= 15 ? 30 : 44, showCoverageOnHover: false, spiderfyOnMaxZoom: true, spiderfyDistanceMultiplier: 1.6,
      iconCreateFunction: c => {
        const cnt = {}, tot = c.getChildCount(); let acc = 0;
        c.getAllChildMarkers().forEach(m => { const k = spKey(m.options.sp); cnt[k] = (cnt[k] || 0) + 1; });
        const ring = Object.keys(SP).map(spKey).filter((k, i, a) => cnt[k] && a.indexOf(k) === i)
          .map(k => `var(--sp-${k}) ${(acc / tot * 360).toFixed(1)}deg ${((acc += cnt[k]) / tot * 360).toFixed(1)}deg`).join(",");
        return L.divIcon({className: "", html: `<div class="hit"><div class="cl" style="background:conic-gradient(${ring})"><b>${tot}</b></div></div>`, iconSize: [44, 44], iconAnchor: [22, 22]});
      }});
    map.addLayer(cluster);
    L.control.zoom({position: "bottomright"}).addTo(map);
    map.on("click", () => closeSheet());
    map.fitBounds(SEOUL_VIEW, innerWidth >= 1000 ? {paddingTopLeft: [432, 16], paddingBottomRight: [16, 16]} : {paddingTopLeft: [8, 150], paddingBottomRight: [8, 210]});
  }
}
function initMap() {
  if (NOMAP) $("#map").innerHTML = '<div class="empty" style="padding:200px 20px 0"><b>지도 그림을 불러오지 못했어요</b>인터넷이 되는 곳에서 새로고침하면 다시 떠요.<br>목록 버튼으로는 지금도 시설을 볼 수 있어요.</div>';
  makeMap();
  // 서랍 높이만큼 지도 아래 컨트롤(출처 표시)·내 위치 버튼을 올린다
  const wrap = $(".map-wrap"), dr = $("#drawer");
  const setDH = () => { if (!listMode) wrap.style.setProperty("--dh", dr.offsetHeight + "px"); };
  if (window.ResizeObserver) new ResizeObserver(setDH).observe(dr); else window.addEventListener("resize", setDH);
  setDH();
  MF.sp = new Set(Object.keys(SP));
  if (MF.gu !== "all" && MF.gu !== "out" && !SEOUL_GU.includes(MF.gu)) MF.gu = "all";
  $("#guSel").innerHTML = guOptions(MF.gu, true);
  $("#spChips").innerHTML = `<button class="chip" data-all="1">전체</button>` +
    Object.entries(SP).map(([k, s]) => `<button class="chip c-${spKey(k)}" data-k="${esc(k)}"><span class="sw" aria-hidden="true"></span>${esc(s.n)}</button>`).join("");
  const CIC = {tonight: "moon", weekend: "cal"};
  const conds = Object.entries(COND);
  $("#condChips").innerHTML = conds.map(([k, c], i) => (i && !c.g && conds[i - 1][1].g ? '<span class="sep" aria-hidden="true"></span>' : "")
    + `<button class="chip cond${c.g ? " when" : ""}" data-k="${k}" aria-pressed="false">${CIC[k] ? ico(CIC[k]) : ""}${c.n}</button>`).join("");
  $("#spChips").addEventListener("click", e => {
    const ch = e.target.closest(".chip"); if (!ch) return;
    if (ch.dataset.all) Object.keys(SP).forEach(k => MF.sp.add(k));
    else {
      const k = ch.dataset.k, allOn = Object.keys(SP).every(x => MF.sp.has(x));
      if (allOn) { MF.sp.clear(); MF.sp.add(k); }
      else { MF.sp.has(k) ? MF.sp.delete(k) : MF.sp.add(k); if (!MF.sp.size) Object.keys(SP).forEach(x => MF.sp.add(x)); }
    }
    syncChips(); renderMarkers();
  });
  $("#condChips").addEventListener("click", e => {
    const ch = e.target.closest(".chip"); if (!ch) return;
    const k = ch.dataset.k;
    if (MF.conds.has(k)) MF.conds.delete(k);
    else {
      MF.conds.add(k);
      if (COND[k].off) MF.conds.delete(COND[k].off);
      if (COND[k].g) Object.keys(COND).forEach(x => { if (x !== k && COND[x].g === COND[k].g) MF.conds.delete(x); });   // 오늘 저녁·이번 주말은 하나만
    }
    syncChips(); renderMarkers();
  });
  $("#guSel").addEventListener("change", e => { MF.gu = e.target.value; store.set("gu", MF.gu); renderMarkers(); fitGu(); });
  $("#mapQ").addEventListener("input", e => { MF.q = e.target.value.trim(); renderMarkers(); syncSearchBtn(); });
  $("#mapQ").addEventListener("keydown", e => { if (e.key === "Enter") e.target.blur(); });
  $("#locBtn").addEventListener("click", locate);
  $("#nearBtn").addEventListener("click", nearMe);
  $("#listBtn").addEventListener("click", () => setListMode(!listMode));
  $("#searchBtn").addEventListener("click", () => {
    if (rec) rec.stop();
    else if (MF.q) { MF.q = ""; $("#mapQ").value = ""; renderMarkers(); syncSearchBtn(); }
    else if (SR) listen();
    else $("#mapQ").focus();
  });
  syncSearchBtn();
  syncChips(); renderMarkers();
  if (MF.gu !== "all") { mapViewSet = true; setTimeout(fitGu, 80); }
}
// ── 말로 찾기: 소리 → 글자는 브라우저 받아쓰기, 글자 → 조건은 voice.js ──
const SAY_EX = "토요일 저녁 성동구 농구장";
const SAY_ERR = {"not-allowed": "마이크를 쓸 수 있게 허용해 주세요", "audio-capture": "마이크를 찾지 못했어요", "no-speech": "소리가 안 들렸어요. 다시 눌러 말해 주세요",
  network: "지금은 받아쓰기에 연결할 수 없어요", "service-not-allowed": "이 브라우저는 받아쓰기를 막아 두었어요. 크롬이나 사파리에서 열어 주세요"};
function listen() {
  const q = $("#mapQ"), btn = $("#searchBtn"), hint = q.placeholder;
  let said = "", err = "";
  const done = () => {
    rec = null; btn.classList.remove("rec"); q.readOnly = false; q.placeholder = hint; q.value = MF.q; syncSearchBtn();
    if (said) applySaid(said); else if (err !== "aborted") toast(SAY_ERR[err] || SAY_ERR["no-speech"]);
  };
  rec = new SR(); rec.lang = "ko-KR"; rec.interimResults = true;
  rec.onresult = e => { said = [...e.results].map(r => r[0].transcript.trim()).join(" ").trim(); q.value = said; };
  rec.onerror = e => { err = e.error; };
  rec.onend = done;
  btn.classList.add("rec"); btn.setAttribute("aria-label", "그만 듣기"); q.readOnly = true; q.placeholder = `예: ${SAY_EX}`;
  try { rec.start(); } catch (e) { done(); }
}
function applySaid(text) {
  const place = f => [f.n, f.gu, f.area, f.ad, ...(f.subs || [])].join(" ").toLowerCase();
  const r = window.DCVOICE.parse(text, {today: todayStr(), gus: SEOUL_GU, hit: w => F.some(f => place(f).includes(w.toLowerCase()))});
  if (!r.any) return toast(`조건을 못 찾았어요. ‘${SAY_EX}’처럼 말해 보세요`);
  MF.sp = new Set(r.sp.length ? r.sp : Object.keys(SP)); MF.conds = new Set(r.conds); MF.day = r.day; MF.q = $("#mapQ").value = r.q;
  if (r.gu) { MF.gu = $("#guSel").value = r.gu; store.set("gu", r.gu); }
  syncSearchBtn(); syncChips();
  ["#spChips", "#condChips"].forEach(b => { const c = $(b + " .chip.on"); if (c) c.scrollIntoView({block: "nearest", inline: "center"}); });   // 고른 칩이 옆으로 숨어 있지 않게
  renderMarkers(r.dropped.length ? `‘${r.dropped.join("’, ‘")}’ 빼고 찾았어요` : "");
  if (r.near) nearMe(); else if (r.gu || r.q) { const found = F.filter(f => matchMap(f, true)); found.length ? fitTo(found) : fitGu(); }
}
// 첫 화면 주 행동: 목록을 열고 내 위치에서 가까운 순으로 (위치를 못 받으면 지도 가운데 기준 그대로)
function nearMe() {
  if (!$("#p-map").classList.contains("on")) go("map");
  if (!listMode) setListMode(true);
  locate();
}
function locate() {
  if (!navigator.geolocation) return toast("이 브라우저는 위치를 알려 주지 않아요");
  toast("내 위치 찾는 중…");
  navigator.geolocation.getCurrentPosition(pos => {
    myPos = [pos.coords.latitude, pos.coords.longitude];
    if (map) {
      if (meMarker) map.removeLayer(meMarker);
      meMarker = L.marker(myPos, {icon: L.divIcon({className: "", html: '<div class="me"></div>', iconSize: [16, 16], iconAnchor: [8, 8]}), zIndexOffset: 2000}).addTo(map);
      if ($("#p-map").classList.contains("on") && !listMode) map.setView(myPos, 15);
    }
    $("#locBtn").classList.add("on");
    if (listMode) renderMapList();
  }, () => toast("위치를 받지 못했어요. 브라우저에서 위치 권한을 허용해 주세요"), {enableHighAccuracy: true, timeout: 10000});
}

// ── 접수 달력 탭 ──
const CF = {mode: "soon", sp: null, gu: "all"};
function calItems() {
  const out = [];
  F.forEach(f => {
    if (f.mine) return;
    if (CF.gu !== "all" && (CF.gu === "out" ? !!f.gu : f.gu !== CF.gu)) return;
    (f.rs || []).forEach(s => {
      if (!CF.sp.has(s.sp)) return;
      const st = stateOf(s);
      if (st === CF.mode) out.push({f, s, st});
    });
  });
  if (CF.mode === "soon") out.sort((a, b) => (a.s.rb < b.s.rb ? -1 : a.s.rb > b.s.rb ? 1 : 0));
  else out.sort((a, b) => ((a.s.re || "9") < (b.s.re || "9") ? -1 : 1));
  return out;
}
// 같은 시설·같은 시각에 열리는(닫히는) 코트들은 한 줄로
function calGroups(items) {
  const by = new Map();
  items.forEach(x => {
    const k = x.f.id + "|" + (CF.mode === "soon" ? x.s.rb : x.s.re);
    by.has(k) ? by.get(k).all.push(x.s) : by.set(k, {...x, all: [x.s]});
  });
  return [...by.values()];
}
// 예약 이름에서 시설 이름은 빼고, 괄호는 통째로 다음 줄로 넘어가게
const svcName = (s, f) => esc(s.n.replace(f.n, "").replace(/^[\s\-·]+/, "") || s.n).replace(/\(/g, "<wbr>(");
function weekLabel(d) {
  const today = kstNow().slice(0, 10), n = dayDiff(today, d);
  const toSun = (7 - dowOf(today)) % 7;          // 이번 주 = 오늘~일요일
  return n <= toSun ? "이번 주" : n <= toSun + 7 ? "다음 주" : "그 뒤";
}
function renderCal() {
  if (!D) return;
  const items = calItems(), groups = calGroups(items);
  $$("#calSeg button").forEach(b => b.classList.toggle("on", b.dataset.m === CF.mode));
  const allOn = Object.keys(SP).every(k => CF.sp.has(k));
  $$("#calChips .chip").forEach(ch => ch.classList.toggle("on", ch.dataset.all ? allOn : (!allOn && CF.sp.has(ch.dataset.k))));
  $("#calCount").innerHTML = `<b>${num(new Set(groups.map(g => g.f.id)).size)}곳</b> 예약 ${num(items.length)}건, ${CF.mode === "soon" ? "접수 시작이 빠른 순이에요" : "마감이 가까운 순이에요"}`;
  // 접수 예정: 이번 주 / 다음 주 / 그 뒤 → 왼쪽 날짜 칸 + 오른쪽 그날 접수. 줄을 누르면 시설 카드
  let html = "", lastWk = "", lastDay = "", open = false;
  groups.slice(0, 150).forEach(({f, s, st, all}) => {
    if (CF.mode === "soon") {
      const day = s.rb.slice(0, 10), wk = weekLabel(day);
      if (day !== lastDay) {
        if (open) html += `</div></div>`;
        if (wk !== lastWk) { html += `<h3 class="wk">${wk}</h3>`; lastWk = wk; }
        const rel = relDay(day);
        html += `<div class="dgrp"><div class="dcol"><b>${+day.slice(8, 10)}</b><span>${+day.slice(5, 7)}월 ${DOW[dowOf(day)]}</span>${rel ? `<em class="${/^D-/.test(rel) ? "later" : ""}">${rel}</em>` : ""}</div><div class="drows">`;
        open = true; lastDay = day;
      }
    }
    const url = safeUrl(s.url);
    const top = CF.mode === "soon" ? `<div class="t"><b>${esc(s.rb.slice(11, 16))}</b> 접수 시작</div>`
      : `<div class="t"><b>마감 ${esc(when(s.re))}</b>${s.re ? `, ${Math.max(0, dayDiff(kstNow(), s.re))}일 남음` : ""}</div>`;
    const canCal = st === "soon" || (s.re && dayDiff(kstNow(), s.re) <= 45);
    const one = all.length === 1;
    const sub = [guOf(f), s.pay, s.sel].filter(Boolean).map(x => `<span>${esc(x)}</span>`).join("");
    html += `<div class="crow" data-open="${esc(f.id)}" role="button" tabindex="0">${top}
      <div class="f c-${spKey(s.sp)}"><span class="sw" aria-hidden="true"></span>${esc(f.n)}</div>
      <div class="s">${one ? `<span>${svcName(s, f)}</span>` : ""}${sub}</div>
      ${one ? "" : `<details class="svcs"><summary>예약 ${num(all.length)}건 펼치기</summary><ul>${all.map(x => {
        const u = safeUrl(x.url); return `<li>${u ? `<a href="${esc(u)}" target="_blank" rel="noopener">${svcName(x, f)}</a>` : svcName(x, f)}</li>`; }).join("")}</ul></details>`}
      <div class="btns">${one && url ? `<a class="btn sm" href="${esc(url)}" target="_blank" rel="noopener">예약 사이트${ico("ext", "s")}</a>` : ""}
        ${canCal ? `<button class="btn sm" data-ics="${esc(s.id)}" data-fid="${esc(f.id)}" ${st === "open" ? 'data-end="1"' : ""}>${ico("calplus")}${st === "open" ? "마감 알림" : "캘린더에 넣기"}</button>` : ""}</div></div>`;
  });
  if (open) html += `</div></div>`;
  if (groups.length > 150) html += `<p class="tiny">앞의 150곳만 보여요. 종목이나 지역으로 좁혀 보세요.</p>`;
  $("#calList").innerHTML = html || emptyHTML(CF.mode === "soon" ? "앞으로 접수가 시작되는 예약이 없어요" : "지금 접수중인 예약이 없어요", "종목이나 지역을 바꿔 보세요.", "", "cal");
  const soonN = CF.mode === "soon" ? Math.min(items.length, 50) : 0;
  $("#calAllBox").innerHTML = soonN > 1 ? `<button class="btn p" data-ics-all="1">${ico("calplus")}이 목록 ${num(soonN)}건을 한꺼번에 캘린더에 넣기</button>` : "";
  const fd = feedFor();
  $("#calSubBox").innerHTML = `${fd ? `<button class="btn" data-sub="1">${ico("bell")}캘린더 구독</button>` : ""}<button class="btn" data-share-cal="1">${ico("share")}이 달력 공유</button>`;
}
// ── 구독 캘린더: 파이프라인이 만든 data/ics/*.ics 를 캘린더 앱이 주기적으로 다시 읽는다 (서버 없음) ──
function feedFor() {
  const fd = META.feeds; if (!fd || !fd.gu) return null;
  const gu = CF.gu !== "all" && fd.gu[CF.gu] ? CF.gu : null;
  const sps = Object.keys(SP).filter(k => CF.sp.has(k)), one = sps.length === 1 ? sps[0] : null;
  const url = new URL(`data/${fd.dir || "ics/"}${gu ? fd.gu[gu] : "seoul"}${one ? "-" + one : ""}.ics`, location.href).href;
  return {url, webcal: url.replace(/^https?:/, "webcal:"), label: `${gu || "서울 전체"} ${one ? SP[one].n : "전체 종목"}`,
    partial: sps.length > 1 && sps.length < Object.keys(SP).length, out: CF.gu === "out"};
}
function subHTML() {
  const fd = feedFor(); if (!fd) return "";
  const google = "https://calendar.google.com/calendar/render?cid=" + encodeURIComponent(fd.webcal);
  return `<div class="card sub">
    <h2 class="nm">접수일 캘린더 구독</h2>
    <p class="lead"><b>${esc(fd.label)}</b> 접수 시작일이 내 캘린더에 저절로 들어와요. 새 접수가 올라오면 따라 들어와요.</p>
    ${fd.partial ? `<p class="warnline">종목을 여러 개 골라서 전체 종목으로 구독돼요. 종목 하나만 고르면 그 종목만 받아요.</p>` : ""}
    ${fd.out ? `<p class="warnline">서울 밖 시설은 서울 전체 캘린더에 들어 있어요.</p>` : ""}
    <div class="btns col"><a class="btn p" href="${esc(fd.webcal)}">${ico("cal")}아이폰·맥 캘린더에 추가</a>
      <a class="btn" href="${esc(google)}" target="_blank" rel="noopener">구글 캘린더에 추가${ico("ext", "s")}</a>
      <button class="btn" data-copy="${esc(fd.url)}">${ico("copy")}구독 주소 복사</button></div>
    <ol class="steps"><li>아이폰: 첫 버튼을 누르고 <b>구독</b>을 누르세요.</li>
      <li>안드로이드: 구글 캘린더 버튼이 안 열리면 주소를 복사해 컴퓨터의 구글 캘린더 <b>다른 캘린더 → URL로 추가</b>에 붙여 넣으세요. 폰에도 같이 들어와요.</li></ol>
    <p class="tiny">캘린더 앱이 몇 시간마다 다시 읽어서 새 일정이 늦게 보일 수 있어요. 그만 받으려면 캘린더 앱에서 이 캘린더를 지우면 돼요.</p></div>`;
}
// ── 자리·접수 알림(웹 푸시)과 지금 상태: live/ Worker ──
const LIVE = cfg(CFG.LIVE_URL);
let liveState = null, wants = store.get("wants", {}), quiet = store.get("quiet", true);
const canPush = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
const standalone = () => navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;
const isYeyak = f => !!(LIVE && f && !f.mine && (f.rs || []).length);
const minAgo = t => { const m = Math.max(0, Math.round((Date.now() - t) / 60e3)); return m < 1 ? "방금" : m < 60 ? `${m}분 전` : `${Math.floor(m / 60)}시간 전`; };
async function loadLive() {
  if (!LIVE) return;
  try {
    const r = await fetch(LIVE + "/api/state"); if (!r.ok) return;
    const s = await r.json(); if (!s.checked || Date.now() - s.checked > 3 * 3600e3) return;     // 멈춰 있으면 하루 두 번 자료만 쓴다
    liveState = s;
    if (sheetOpen && selId && byId[selId]) { const b = $("#liveBox"); if (b) b.outerHTML = liveBox(byId[selId]); }
    if ($("#p-mine").classList.contains("on")) renderMine();
  } catch (e) { /* 오프라인 */ }
}
function liveBox(f) {
  if (!isYeyak(f)) return "";
  const w = wants[f.id] || "", s = liveState && liveState.f[f.id];
  const now = s ? `<p class="lv"><b>${s[0] ? `지금 접수중 ${num(s[0])}건` : "지금은 접수중인 예약이 없어요"}</b>${s[1] ? `<span>마감 ${num(s[1])}건</span>` : ""}<small>${minAgo(liveState.checked)} 확인</small></p>
    ${s[2] >= 3 ? `<p class="lvh">${ico("refresh", "s")}최근 ${liveDays()} 동안 찼다가 다시 열린 적이 ${num(s[2])}번 있어요</p>` : ""}` : "";
  const tg = (k, icon, t, d) => `<button class="tg" type="button" role="switch" aria-checked="${w.includes(k)}" data-want="${k}" data-fid="${esc(f.id)}">
      ${ico(icon)}<span><b>${t}</b><small>${d}</small></span><i aria-hidden="true"></i></button>`;
  return `<div class="live" id="liveBox">${now}
    ${tg("o", "bell", "자리가 나면 알려 주기", "예약이 찼다가 다시 열릴 때")}
    ${tg("s", "clock", "접수가 시작되면 알려 주기", "시작 10분 전")}</div>`;
}
const liveDays = () => { const d = Math.floor((Date.now() - (liveState.since || Date.now())) / 864e5); return d >= 30 ? "한 달" : `${Math.max(1, d)}일`; };
function alertBox() {
  if (!LIVE) return "";
  const list = Object.keys(wants).map(id => byId[id]).filter(Boolean);
  if (!list.length) return `<h3>알림</h3><div class="group">${emptyHTML("자리가 나면 알려 드려요", "예약이 꽉 찬 시설의 카드를 열고 알림을 켜세요.", hotHTML(), "bell")}</div>`;
  return `<h3>알림<span class="n">${num(list.length)}곳</span></h3>
    <div class="group alist">${list.map(f => `<div class="arow"><button type="button" class="an" data-open="${esc(f.id)}"><b>${esc(f.n)}</b><small>${[wants[f.id].includes("o") && "자리", wants[f.id].includes("s") && "접수 시작"].filter(Boolean).join(" · ")}</small></button>
      <button type="button" class="btn sm" data-want-off="${esc(f.id)}">끄기</button></div>`).join("")}
      <button class="tg" type="button" role="switch" aria-checked="${quiet}" data-quiet="1">${ico("moon")}<span><b>밤에는 조용히</b><small>밤 11시부터 아침 7시까지는 모아서 아침에 알려요</small></span><i aria-hidden="true"></i></button></div>
    <div class="btns"><button class="btn" data-want-test="1">${ico("bell")}알림 시험해 보기</button></div>`;
}
// 다시 자주 열린 곳 세 곳: 처음 온 사람이 알림을 켤 만한 곳
function hotHTML() {
  if (!liveState) return "";
  const top = Object.entries(liveState.f).filter(([id, s]) => s[2] >= 3 && byId[id]).sort((a, b) => b[1][2] - a[1][2]).slice(0, 3);
  return top.length ? `<div class="hot"><p>자리가 자주 나는 곳</p>${top.map(([id, s]) => `<button type="button" class="btn sm" data-open="${esc(id)}">${esc(byId[id].n)} ${num(s[2])}번</button>`).join("")}</div>` : "";
}
const b64 = s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0));
async function pushSub(make) {
  const reg = await navigator.serviceWorker.ready, old = await reg.pushManager.getSubscription();
  if (old || !make) return old;
  const {key} = await (await fetch(LIVE + "/api/health")).json();
  return reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: b64(key)});
}
async function syncWants(sub) {
  const r = await fetch(LIVE + "/api/sub", {method: "POST", headers: {"content-type": "application/json"}, body: JSON.stringify({endpoint: sub.endpoint, wants, quiet})});
  if (!r.ok) throw new Error(r.status);
  if (!Object.keys(wants).length) await sub.unsubscribe();
}
async function setWants(next, msg) {
  const before = wants; wants = next;
  const redraw = () => { const b = $("#liveBox"); if (b && selId && byId[selId]) b.outerHTML = liveBox(byId[selId]); renderMine(); };
  redraw();
  try {
    if (Object.keys(next).length && Notification.permission !== "granted" && await Notification.requestPermission() !== "granted") throw new Error("denied");
    const sub = await pushSub(Object.keys(next).length > 0);
    if (sub) await syncWants(sub);
    store.set("wants", wants); toast(msg);
  } catch (e) {
    wants = before; redraw();
    toast(e.message === "denied" ? "알림이 막혀 있어요. 브라우저 설정에서 이 사이트의 알림을 허용해 주세요" : "알림을 켜지 못했어요. 인터넷 연결을 확인해 주세요");
  }
}
function alertClick(e) {
  const t = e.target.closest("[data-want],[data-want-off],[data-quiet],[data-want-test]"); if (!t) return false;
  e.stopPropagation();
  if (t.dataset.wantTest) {
    pushSub().then(s => s ? fetch(LIVE + "/api/test", {method: "POST", headers: {"content-type": "application/json"}, body: JSON.stringify({endpoint: s.endpoint})}) : Promise.reject())
      .then(r => toast(r.ok ? "알림을 보냈어요. 몇 초 안에 떠요" : r.status === 429 ? "1분에 한 번만 시험할 수 있어요" : "알림을 보내지 못했어요")).catch(() => toast("알림을 보내지 못했어요"));
    return true;
  }
  if (!canPush()) {
    if (isIOS && !standalone() && window.A2SHEET) { toast("아이폰은 홈 화면에 추가한 앱에서 알림을 받을 수 있어요"); window.A2SHEET(); }
    else toast("이 브라우저는 알림을 받을 수 없어요. 크롬이나 삼성 인터넷에서 열어 주세요");
    return true;
  }
  if (t.dataset.quiet) { quiet = !quiet; store.set("quiet", quiet); setWants(wants, quiet ? "밤에는 모아서 아침에 알려요" : "밤에도 바로 알려요"); return true; }
  const id = t.dataset.fid || t.dataset.wantOff, k = t.dataset.want, cur = wants[id] || "", next = {...wants};
  const v = t.dataset.wantOff ? "" : cur.includes(k) ? cur.replace(k, "") : cur + k;
  if (v) next[id] = v; else delete next[id];
  if (Object.keys(next).length > 40) { toast("알림은 40곳까지 켤 수 있어요"); return true; }
  setWants(next, v.length > cur.length ? "알림을 켰어요" : "알림을 껐어요");
  return true;
}
// ── 공유 링크: ?f=시설 → 그 시설 카드, ?gu=&sp= #cal → 그 조건의 접수 달력 ──
const shareBase = () => location.origin + location.pathname;
const facilityLink = f => `${shareBase()}?f=${encodeURIComponent(f.id)}`;
function calLink() {
  const p = new URLSearchParams();
  if (CF.gu !== "all") p.set("gu", CF.gu);
  const sps = Object.keys(SP).filter(k => CF.sp.has(k));
  if (sps.length < Object.keys(SP).length) p.set("sp", sps.join(","));
  const q = p.toString();
  return `${shareBase()}${q ? "?" + q : ""}#cal`;
}
async function copyText(t, msg) {
  try { await navigator.clipboard.writeText(t); toast(msg); return true; } catch (e) { /* http·권한 없음 → 아래 방법 */ }
  const ta = document.createElement("textarea");
  ta.value = t; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;top:0;left:0;opacity:0";
  document.body.appendChild(ta); ta.select();
  let ok = false; try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
  ta.remove();
  toast(ok ? msg : "복사하지 못했어요. 주소창의 주소를 직접 복사해 주세요");
  return ok;
}
async function shareLink(url, title) {
  if (navigator.share && navigator.maxTouchPoints > 0) {
    try { await navigator.share({title, url}); return; } catch (e) { if (e && e.name === "AbortError") return; }
  }
  copyText(url, "링크를 복사했어요. 단톡방에 붙여 넣으세요");
}
function applyLink() {          // 공유 링크로 들어왔을 때. 처리한 뒤 주소창에서 ?… 는 지운다
  const p = new URLSearchParams(location.search);
  if (![...p.keys()].length) return null;
  const gu = p.get("gu"), sp = (p.get("sp") || "").split(",").filter(k => SP[k]);
  if (gu && (SEOUL_GU.includes(gu) || gu === "out")) { CF.gu = gu; $("#calGu").value = gu; }
  if (sp.length) CF.sp = new Set(sp);
  history.replaceState(null, "", location.pathname + location.hash);
  const fid = p.get("f");
  return fid && byId[fid] ? fid : null;
}
function initCal() {
  CF.sp = new Set(Object.keys(SP));
  $("#calChips").innerHTML = `<button class="chip" data-all="1">전체</button>` +
    Object.entries(SP).map(([k, s]) => `<button class="chip c-${spKey(k)}" data-k="${esc(k)}"><span class="sw" aria-hidden="true"></span>${esc(s.n)}</button>`).join("");
  $("#calGu").innerHTML = guOptions("all", true);
  $("#calSeg").addEventListener("click", e => { const b = e.target.closest("button"); if (b) { CF.mode = b.dataset.m; renderCal(); } });
  $("#calChips").addEventListener("click", e => {
    const ch = e.target.closest(".chip"); if (!ch) return;
    if (ch.dataset.all) Object.keys(SP).forEach(k => CF.sp.add(k));
    else { const k = ch.dataset.k, allOn = Object.keys(SP).every(x => CF.sp.has(x));
      if (allOn) { CF.sp.clear(); CF.sp.add(k); } else { CF.sp.has(k) ? CF.sp.delete(k) : CF.sp.add(k); if (!CF.sp.size) Object.keys(SP).forEach(x => CF.sp.add(x)); } }
    renderCal();
  });
  $("#calGu").addEventListener("change", e => { CF.gu = e.target.value; renderCal(); });
}

// ── 캘린더(.ics) 내려받기 ──
const UA = navigator.userAgent || "";
const isIOS = /iPhone|iPad|iPod/.test(UA) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
function svcEvent(f, s, end) {
  const where = [f.n, f.ad].filter(Boolean).join(" · ");
  if (end) return {uid: s.id + "-end", start: ICS.addMin(s.re, -60), minutes: 60, title: `[접수 마감] ${f.n} ${s.n}`.slice(0, 120),
    desc: `${f.n} · ${s.n}\n접수 마감 ${when(s.re)}\n예약: ${s.url || "서울 공공서비스예약"}\n동네코트에서 저장한 알림이에요. 시각은 바뀔 수 있으니 예약 사이트에서 확인하세요.`,
    url: s.url, location: where, alarms: [1440]};
  return {uid: s.id + "-rcpt", start: s.rb, minutes: 30, title: `[접수 시작] ${f.n} ${s.n}`.slice(0, 120),
    desc: `${f.n} · ${s.n}\n접수 ${when(s.rb)} ~ ${when(s.re)}${s.sel ? "\n선정 방법: " + s.sel : ""}\n예약: ${s.url || "서울 공공서비스예약"}\n동네코트에서 저장한 알림이에요. 접수 시각은 바뀔 수 있으니 예약 사이트에서 확인하세요.`,
    url: s.url, location: where, alarms: [1440, 30]};
}
function saveICS(text, name) {
  if (isIOS) { location.href = "data:text/calendar;charset=utf-8," + encodeURIComponent(text); return; }   // 아이폰: 캘린더 추가 화면이 뜬다
  const blob = new Blob([text], {type: "text/calendar;charset=utf-8"});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
  toast("캘린더 파일을 받았어요. 파일을 열면 캘린더에 들어가요");
}
function icsFor(fid, sid, end) {
  const f = byId[fid], s = f && (f.rs || []).find(x => x.id === sid); if (!s) return;
  if (end ? !s.re : !s.rb) return toast("시각 정보가 없어요");
  saveICS(ICS.makeICS([svcEvent(f, s, end)]), `dongne-court-${sid}${end ? "-end" : ""}.ics`);
}
function icsAll() {
  const items = calItems().filter(x => x.st === "soon").slice(0, 50);
  if (!items.length) return;
  saveICS(ICS.makeICS(items.map(({f, s}) => svcEvent(f, s, false))), `dongne-court-${kstNow().slice(0, 10)}.ics`);
}

// ── 제보: 무엇이 틀렸는지 고르고 한 줄 → 구글 폼(미리 채운 주소)으로. 서버·로그인 없음, 확인한 뒤에만 반영 ──
const REPORT_KINDS = [["loc", "위치가 달라요"], ["gone", "없어졌거나 공사 중이에요"], ["court", "골대·조명·바닥이 달라요"],
  ["fee", "이용료·이용시간이 달라요"], ["rsv", "접수일·예약 정보가 달라요"], ["etc", "기타"]];
function reportURL(f, kind, memo) {
  const base = cfg(CFG.REPORT_URL); if (!base) return "";
  const e = encodeURIComponent;
  return safeUrl(base.replace(/\{name\}/g, e(f ? f.n : "")).replace(/\{id\}/g, e(f ? f.id : "")).replace(/\{gu\}/g, e(f ? f.gu || "" : ""))
    .replace(/\{kind\}/g, e(kind)).replace(/\{memo\}/g, e(memo)));
}
function reportHTML(f) {
  const can = !!cfg(CFG.REPORT_URL);
  return `<div class="mform card form" id="rpForm" data-fid="${f ? esc(f.id) : ""}">
    <h2 class="nm">${f ? "정보가 틀렸어요" : "새 코트 알리기"}</h2>
    ${f ? `<p class="loc">${esc(f.n)}, ${esc(guOf(f))}</p>
      <fieldset class="kinds"><legend>무엇이 다른가요</legend>${REPORT_KINDS.map(([k, n], i) =>
        `<label class="chk"><input type="radio" name="rpK" value="${k}" ${i === 0 ? "checked" : ""}>${n}</label>`).join("")}</fieldset>` : ""}
    <label for="rpM">${f ? "자세히 (선택)" : "코트 이름과 위치"}</label>
    <textarea class="search" id="rpM" rows="3" maxlength="300" placeholder="${f ? "예: 조명이 밤 9시에 꺼져요" : "예: ○○공원 안 농구장, 골대 2개, 조명 있음"}"></textarea>
    <div class="btns"><button class="btn p" data-rp="send" ${can ? "" : "disabled"}>${ico("flag")}${can ? "제보 보내기" : "제보 창구 준비 중"}</button></div>
    <p class="tiny" style="margin:10px 0 0">${can ? "제보 폼이 새 창으로 열려요. 사진도 거기서 올릴 수 있어요. 확인한 뒤에 반영해요."
      : "공개 전이라 아직 제보를 받을 곳이 없어요."}</p></div>`;
}
function sendReport() {
  const box = $("#rpForm"); if (!box) return;
  const f = byId[box.dataset.fid] || null;
  const k = ($("input[name=rpK]:checked") || {}).value;
  const kind = f ? ((REPORT_KINDS.find(x => x[0] === k) || [])[1] || "기타") : "새 코트";
  const u = reportURL(f, kind, $("#rpM").value.trim().slice(0, 300));
  if (!u) return;
  window.open(u, "_blank", "noopener");
  closeSheet(); toast("제보 폼을 열었어요. 거기서 보내기를 누르면 끝나요");
}

// ── 내 장소 탭 ──
let picking = null, formDraft = null;
function startPick(draft, back) {
  if (NOMAP) { openMineForm(draft || {}); return; }
  go("map"); setListMode(false, "quiet");
  picking = {draft: draft || {}, back: !!back};
  $(".map-wrap").classList.add("picking");
  setTimeout(() => { map.invalidateSize(); if (draft && draft.ll) map.setView(draft.ll, 17); else if (map.getZoom() < 16) map.setZoom(16); }, 60);
}
function endPick() { picking = null; $(".map-wrap").classList.remove("picking"); }
function mineFormHTML(d) {
  const sps = Object.entries(SP).map(([k, s]) => `<option value="${esc(k)}" ${(d.sp || "basketball") === k ? "selected" : ""}>${esc(s.n)}</option>`).join("");
  return `<div class="mform card form">
    <h2 class="nm">${d.id ? "내 코트 고치기" : "내 코트 추가"}</h2>
    <p class="loc">이 폰에만 저장돼요. 모두에게 알리려면 정보 탭의 제보를 써 주세요.</p>
    <label for="mfN">이름 (필수)</label><input class="search" id="mfN" maxlength="60" value="${esc(d.n || "")}" placeholder="예: 우리 동네 공원 농구코트" autocomplete="off" required>
    <label for="mfS">종목</label><select id="mfS">${sps}</select>
    <label for="mfF">이용료</label><select id="mfF"><option value="">모름</option><option value="y" ${d.free === true ? "selected" : ""}>무료</option><option value="n" ${d.free === false ? "selected" : ""}>유료</option></select>
    <label class="chk" for="mfL"><input type="checkbox" id="mfL" ${d.light ? "checked" : ""}>조명 있음</label>
    <label for="mfT">메모</label><textarea class="search" id="mfT" rows="3" maxlength="500" placeholder="골대 수, 바닥, 사람 많은 시간">${esc(d.t || "")}</textarea>
    <label>위치</label><div class="tiny">${d.ll ? `지도에서 고른 곳 (${d.ll[0].toFixed(5)}, ${d.ll[1].toFixed(5)})` : "아직 위치가 없어요. 위치 없이 저장하면 목록에만 보여요."}</div>
    ${NOMAP ? "" : `<div class="btns"><button class="btn" data-mine="repick">${ico("pin")}지도에서 ${d.ll ? "다시 " : ""}고르기</button></div>`}
    <div class="btns"><button class="btn p" data-mine="save">저장</button><button class="btn" data-mine="cancel">취소</button></div></div>`;
}
function openMineForm(d) { formDraft = Object.assign({}, d); showSheet(mineFormHTML(formDraft)); }
function readMineForm() {
  return Object.assign({}, formDraft, {n: $("#mfN").value.trim(), sp: $("#mfS").value, free: {y: true, n: false}[$("#mfF").value] ?? null,
    light: $("#mfL").checked, t: $("#mfT").value.trim()});
}
function rebuildMineF() {
  F = F.filter(f => !f.mine);
  Object.keys(byId).forEach(k => { if (byId[k].mine) { delete byId[k]; if (markers[k] && cluster) { cluster.removeLayer(markers[k]); delete markers[k]; } } });
  mine.forEach(m => { const f = mineToF(m); F.push(f); byId[f.id] = f; });
}
function saveMineForm() {
  const d = readMineForm();
  if (!d.n) { toast("이름을 적어 주세요"); $("#mfN").focus(); return; }
  const it = cleanMine(d); if (!it) return;
  const i = mine.findIndex(m => m.id === it.id);
  if (i >= 0) mine[i] = it; else mine.push(it);
  saveMine(); rebuildMineF(); closeSheet(true); renderMarkers(); renderMine();
  if (it.ll) showOnMap(it.id); else openSheet(it.id);
  toast("저장했어요 · 이 폰에만 저장돼요");
}
function deleteMine(id) {
  const m = mine.find(x => x.id === id); if (!m) return;
  if (!confirm(`'${m.n}'을(를) 내 코트에서 지울까요?`)) return;
  mine = mine.filter(x => x.id !== id); saveMine(); rebuildMineF();
  closeSheet(); renderMarkers(); renderMine(); toast("지웠어요");
}
function renderMine() {
  const el = $("#mineBox"); if (!el || !D) return;
  const favList = F.filter(f => favs.has(f.id) && !f.mine);
  const mineList = F.filter(f => f.mine);
  const favSoonN = favSoon().length;
  el.innerHTML = `${alertBox()}<h3>찜한 곳<span class="n">${num(favList.length)}곳</span></h3>
    ${favList.length ? `<div class="btns favacts"><button class="btn" data-fav-map="1">${ico("map")}지도에서 모아 보기</button>
      ${favSoonN ? `<button class="btn" data-ics-fav="1">${ico("calplus")}접수일 ${num(favSoonN)}건 캘린더에</button>` : ""}</div>
      <div class="group">${favList.map(f => rowHTML(f, myPos)).join("")}</div>`
      : `<div class="group">${emptyHTML("아직 찜한 곳이 없어요", "시설 카드에서 찜을 누르면 여기에 모여요.", "", "heart")}</div>`}
    <h3>내 코트<span class="n">${num(mineList.length)}곳</span></h3>
    <p class="muted" style="margin:0 0 10px;font-size:14.5px">지도에 없는 코트를 직접 넣어 둘 수 있어요. 지도에는 점선 핀으로 보여요.</p>
    ${mineList.length ? `<div class="group">${mineList.map(f => rowHTML(f, myPos)).join("")}</div>` : ""}
    <div class="btns"><button class="btn p" data-mine="add">${ico("plus")}지도에서 코트 추가</button></div>
    <div class="btns"><button class="btn" data-mine="export" ${mine.length || favs.size ? "" : "disabled"}>${ico("down")}파일로 내보내기</button><button class="btn" data-mine="import">${ico("up")}파일 불러오기</button></div>
    <p class="endnote">폰을 바꿀 때는 파일로 내보낸 뒤 새 폰에서 불러오세요. 찜 목록도 같이 옮겨져요.</p>
    <input type="file" id="mineFile" accept=".json,application/json" hidden>`;
}
// 찜한 곳 묶음: 앞으로 접수가 시작되는 예약(최대 50건)
function favSoon() {
  return F.filter(f => favs.has(f.id) && !f.mine).flatMap(f => soonSvcs(f).map(s => ({f, s}))).sort((a, b) => (a.s.rb < b.s.rb ? -1 : 1)).slice(0, 50);
}
function icsFav() {
  const items = favSoon(); if (!items.length) return;
  saveICS(ICS.makeICS(items.map(({f, s}) => svcEvent(f, s, false)), {calName: "동네코트 찜한 곳 접수"}), `dongne-court-fav-${todayStr()}.ics`);
}
function favOnMap() {
  MF.sp = new Set(Object.keys(SP)); MF.conds = new Set(["fav"]); MF.q = ""; $("#mapQ").value = ""; syncSearchBtn();
  MF.gu = "all"; $("#guSel").value = "all";
  mapViewSet = true; go("map"); setListMode(false, "quiet"); syncChips(); renderMarkers();
  const lls = F.filter(f => favs.has(f.id) && f.ll).map(f => f.ll);
  if (map && lls.length) setTimeout(() => { map.invalidateSize(); map.fitBounds(L.latLngBounds(lls).pad(0.2), viewPad({maxZoom: 15})); }, 60);
}
async function exportMine() {
  const day = kstNow().slice(0, 10);
  const json = JSON.stringify({app: "dongne-court", v: 1, exported: day, courts: mine, favs: [...favs]}, null, 1);
  const name = `dongne-court-my-places-${day}.json`;
  const file = new File([json], name, {type: "application/json"});
  if (navigator.maxTouchPoints > 0 && navigator.canShare && navigator.canShare({files: [file]})) {
    try { await navigator.share({files: [file], title: "동네코트 내 장소"}); return; } catch (e) { if (e && e.name === "AbortError") return; }
  }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(file); a.download = name;
  document.body.appendChild(a); a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  toast("파일로 저장했어요");
}
function importMine(file) {
  const fr = new FileReader();
  fr.onload = () => {
    let data; try { data = JSON.parse(fr.result); } catch (e) { toast("파일을 읽지 못했어요"); return; }
    const arr = Array.isArray(data) ? data : data && data.courts;
    if (!Array.isArray(arr)) { toast("동네코트 내 장소 파일이 아니에요"); return; }
    let n = 0;
    arr.slice(0, 300).forEach(x => { const it = cleanMine(x); if (!it) return; const i = mine.findIndex(m => m.id === it.id); if (i >= 0) mine[i] = it; else mine.push(it); n++; });
    (Array.isArray(data.favs) ? data.favs : []).slice(0, 1000).forEach(id => { if (typeof id === "string" && byId[id]) favs.add(id); });
    saveMine(); saveFav(); rebuildMineF(); renderMarkers(); renderMine();
    toast(n ? `${num(n)}곳 불러왔어요` : "찜 목록을 불러왔어요");
  };
  fr.readAsText(file);
}
function mineClick(e) {
  const pk = e.target.closest("[data-pick]");
  if (pk && picking) {
    const a = pk.dataset.pick, pick = picking;
    if (a === "me") { locate(); return true; }
    endPick();
    if (a === "ok") { const c = map.getCenter(); openMineForm(Object.assign({}, pick.draft, {ll: [+c.lat.toFixed(6), +c.lng.toFixed(6)]})); }
    else if (pick.back) openMineForm(pick.draft);
    return true;
  }
  const ed = e.target.closest("[data-mine-edit]");
  if (ed) { const m = mine.find(x => x.id === ed.dataset.mineEdit); if (m) openMineForm(m); return true; }
  const dl = e.target.closest("[data-mine-del]");
  if (dl) { deleteMine(dl.dataset.mineDel); return true; }
  const m = e.target.closest("[data-mine]");
  if (!m) return false;
  const a = m.dataset.mine;
  if (a === "save") saveMineForm();
  else if (a === "cancel") closeSheet();
  else if (a === "repick") { const d = readMineForm(); closeSheet(true); startPick(d, true); }
  else if (a === "add") startPick({});
  else if (a === "export") exportMine();
  else if (a === "import") $("#mineFile").click();
  return true;
}

// ── 정보 탭 ──
function renderInfo() {
  const m = META, st = m.src_time || {}, modes = m.modes || {};
  const modeTxt = k => modes[k] === "online" || !modes[k] ? "" : ` <span class="b ex">${modes[k] === "offline-sample" ? "sample 5건씩" : modes[k] === "none" ? "아직 연결 안 됨" : "예시"}</span>`;
  const staleTxt = k => (m.stale || {})[k] ? ` <span class="warnline">· 원천 서비스 점검 중일 수 있어요</span>` : "";
  const rows = (m.sources || []).map(s => `<div class="srcrow"><b>${esc(s.n)}</b>${modeTxt(s.k)}<br>
    <span class="tiny">${esc(s.by)}, ${esc(s.lic)}</span><br>
    <span class="tiny">${fmtStamp(st[s.k])} 기준${staleTxt(s.k)}</span> <a class="tiny" href="${esc(safeUrl(s.url))}" target="_blank" rel="noopener">원본 보기${ico("ext", "s")}</a></div>`).join("");
  const c = m.counts || {};
  const rep = cfg(CFG.REPORT_URL);
  const lg = (cls, k, t) => `<span><i class="pin ${cls}">${sg(k)}</i>${t}</span>`;
  $("#infoList").innerHTML = `
    <p class="intro">예약과 결제는 하지 않고, 원래 예약 사이트(서울 공공서비스예약, 구 시설관리공단)로 보내 드려요.</p>
    <p class="numline">시설 <b>${num(c.facilities)}곳</b>과 예약 <b>${num(c.services)}건</b>을 담고 있어요. ${fmtStamp(m.built)}에 새로 받았어요.</p>
    <details class="acc" open><summary>지도 보는 법</summary><div>
      <div class="legend">${Object.keys(SP).map(k => lg("c-" + spKey(k), k, esc(SP[k].n))).join("")}</div>
      <ul><li>네모 핀은 예약하는 곳, 동그라미 핀은 무료로 여는 곳이에요</li><li>핀 위 검은 점은 지금 접수중인 예약이 있다는 뜻이에요</li>
        <li>체크 표시는 직접 가서 골대, 조명, 바닥을 확인한 곳이에요</li></ul></div></details>
    <details class="acc"><summary>데이터 출처와 기준 시각</summary><div>${rows}
      <div class="srcrow"><b>지도</b><br><span class="tiny">${cfg(CFG.VWORLD_KEY) ? "브이월드(국토교통부)" : "© OpenStreetMap 기여자"}, 지도 라이브러리 Leaflet</span></div>
      <div class="srcrow"><b>확인한 코트</b><br><span class="tiny">확인한 지 6개월이 넘으면 오래된 정보라고 표시해요.</span></div>
    </div></details>
    <details class="acc"><summary>제보하기</summary><div>
      <p>정보가 틀렸거나 지도에 없는 코트를 알고 계시면 알려 주세요. 확인한 뒤에 반영해요.</p>
      <ul><li>사진은 사람 얼굴과 차량 번호가 안 보이게 찍어 주세요</li><li>보내 주신 사진은 동의한 범위에서만 써요</li></ul>
      <div class="btns"><button class="btn p" data-report="">${ico("plus")}새 코트 알리기</button></div>
      <p class="tiny" style="margin:8px 0 0">틀린 정보는 시설 카드 아래 <b>정보가 틀렸어요</b>로 알려 주세요.${rep ? "" : " 제보 창구는 공개 때 열려요."}</p></div></details>
    <details class="acc"><summary>말로 찾기</summary><div><ul>
      <li>검색창의 마이크를 누르고 ‘토요일 저녁 성동구 농구장’처럼 말하면 조건을 대신 골라 드려요</li>
      <li>아침이나 낮처럼 저녁이 아닌 시간은 아직 거르지 못해요</li>
      <li>받아쓰기는 쓰는 브라우저(구글, 애플 등)가 해요. 동네코트는 목소리를 받거나 저장하지 않아요</li></ul></div></details>
    <details class="acc"><summary>자리·접수 알림</summary><div><ul>
      <li>서울 공공서비스예약 상태를 몇 분마다 확인해, 예약이 찼던 곳이 다시 열리면 알려 드려요</li>
      <li>취소로 난 자리가 대부분이지만, 운영 기관이 새로 연 경우도 있어요. 알림을 받고 들어가도 먼저 예약한 사람이 있을 수 있어요</li>
      <li>서버에는 알림 주소와 고른 시설만 남아요. 이름이나 전화번호는 받지 않고, 알림을 끄면 바로 지워요</li></ul></div></details>
    <details class="acc"><summary>공공시설 이용 예절</summary><div><ul>
      <li>예약한 시간은 지키고, 못 가면 미리 취소해 주세요. 다음 사람이 쓸 수 있어요</li>
      <li>무료 코트는 기다리는 사람이 있으면 돌아가며 써요</li>
      <li>밤에는 주변 집을 생각해 소리를 줄여 주세요</li>
      <li>쓰레기와 음료병은 가져가요</li>
      <li>시설마다 규칙(신분 확인, 구민 우선 등)이 달라요. 예약 사이트 안내를 먼저 보세요</li></ul></div></details>
    <details class="acc"><summary>홈 화면에 추가 · 오프라인</summary><div><ul>
      <li>아이폰: Safari <b>공유</b> → <b>홈 화면에 추가</b> / 안드로이드: 크롬 <b>⋮</b> → <b>홈 화면에 추가</b></li>
      <li>한 번 열어 두면 신호가 없어도 목록, 시설 카드, 접수 달력이 열려요(지도 바탕 그림만 인터넷이 필요해요)</li>
      <li>찜과 내 코트는 이 폰 브라우저에만 저장돼요</li></ul>
      <p class="tiny" id="swState"></p></div></details>
    <p class="endnote">예약 상태와 이용료는 바뀔 수 있으니 예약 전에 원래 사이트에서 꼭 확인하세요. 만든 사람 hwarang</p>`;
  const sw = $("#swState");
  if (sw) sw.textContent = navigator.serviceWorker && navigator.serviceWorker.controller ? "오프라인 준비 완료" : "오프라인 준비 중이에요. 다음에 열면 끝나요.";
}
function renderNotice() {
  const el = $("#notice");
  const staleKeys = Object.entries(META.stale || {}).filter(([, v]) => v).map(([k]) => k);
  const names = {reservations: "예약", facilities: "시설", weather: "날씨", air: "미세먼지"};
  let html = "", warn = false;
  if (META.offline) html = "키 없이 만든 예시 화면이에요. 날씨와 일부 시설은 가짜예요";
  else if (staleKeys.length) { warn = true; html = `${staleKeys.map(k => names[k] || k).join("·")} 원천 서비스가 점검 중이에요. ${fmtStamp(META.built)} 기준 정보예요`; }
  else if (dayDiff(META.built.slice(0, 10), kstNow().slice(0, 10)) >= 2) { warn = true; html = `${fmtStamp(META.built)} 기준 정보예요. 갱신이 늦어지고 있어요`; }
  el.hidden = !html; el.innerHTML = esc(html); el.classList.toggle("warn", warn);
  document.body.classList.toggle("has-notice", !!html);
  document.body.style.setProperty("--notice-h", html ? el.offsetHeight + "px" : "0px");
}

// ── 전역 클릭 ──
document.addEventListener("click", e => {
  const a = e.target.closest("a[href]");
  if (a && !a.matches("[data-open],[data-report]")) return;          // 줄 안의 바깥 링크는 링크로만 (줄 열기와 같이 안 일어나게)
  if (mineClick(e)) return;
  const fav = e.target.closest("[data-fav]");
  if (fav) {
    e.stopPropagation();
    const id = fav.dataset.fav;
    favs.has(id) ? favs.delete(id) : favs.add(id); saveFav();
    $$(`[data-fav="${CSS.escape(id)}"]`).forEach(b => b.classList.toggle("on", favs.has(id)));
    $$(`[data-fav="${CSS.escape(id)}"]`).forEach(b => b.setAttribute("aria-pressed", favs.has(id)));
    toast(favs.has(id) ? "찜했어요. 내 장소에서 볼 수 있어요" : "찜을 풀었어요");
    if (markers[id]) markers[id].setIcon(pinIcon(byId[id], selId === id));
    if (MF.conds.has("fav")) renderMarkers();
    return;
  }
  if (e.target.closest(".svcs")) return;                            // 달력의 '펼치기'는 카드를 열지 않는다
  if (alertClick(e)) return;
  const ic = e.target.closest("[data-ics]");
  if (ic) { icsFor(ic.dataset.fid, ic.dataset.ics, !!ic.dataset.end); return; }
  if (e.target.closest("[data-ics-all]")) { icsAll(); return; }
  const rp = e.target.closest("[data-report]");
  if (rp) { showSheet(reportHTML(byId[rp.dataset.report] || null)); return; }
  if (e.target.closest("[data-rp=send]")) { sendReport(); return; }
  const sh = e.target.closest("[data-share]");
  if (sh) { const f = byId[sh.dataset.share]; if (f) shareLink(facilityLink(f), `${f.n} · 동네코트`); return; }
  if (e.target.closest("[data-share-cal]")) { shareLink(calLink(), "접수 달력 · 동네코트"); return; }
  if (e.target.closest("[data-sub]")) { showSheet(subHTML()); return; }
  const cp = e.target.closest("[data-copy]");
  if (cp) { copyText(cp.dataset.copy, "구독 주소를 복사했어요"); return; }
  if (e.target.closest("[data-fav-map]")) { favOnMap(); return; }
  if (e.target.closest("[data-ics-fav]")) { icsFav(); return; }
  const rs = e.target.closest("[data-reset]");
  if (rs) { resetMap(); return; }
  if (e.target.closest("[data-retry]")) { location.reload(); return; }
  const om = e.target.closest("[data-onmap]");
  if (om) { showOnMap(om.dataset.onmap); return; }
  const op = e.target.closest("[data-open]");
  if (op) { openSheet(op.dataset.open); return; }
  const t = e.target.closest("nav.tabs button");
  if (t) go(t.dataset.tab);
});
document.addEventListener("keydown", e => {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches("[data-open]")) { e.preventDefault(); openSheet(e.target.dataset.open); }
  if (e.key === "Escape" && sheetOpen) closeSheet();
  else if (e.key === "Escape" && listMode && !e.target.matches("input,textarea,select")) setListMode(false);
});
document.addEventListener("change", e => {
  if (e.target.id === "mineFile" && e.target.files && e.target.files[0]) { importMine(e.target.files[0]); e.target.value = ""; }
});
$("#sheetX").addEventListener("click", () => closeSheet());
(() => {   // 서랍 머리(몇 곳·버튼 줄)를 위로 끌면 목록, 목록에서 아래로 끌면 지도
  const dr = $("#drawer"); let y0 = null, dy = 0;
  const grab = e => e.target.closest(".dgrab, .dhead") && !e.target.closest("button, a, input, select");
  dr.addEventListener("touchstart", e => { y0 = grab(e) ? e.touches[0].clientY : null; dy = 0; }, {passive: true});
  dr.addEventListener("touchmove", e => {
    if (y0 === null) return; dy = e.touches[0].clientY - y0;
    const d = listMode ? Math.max(0, dy) : Math.min(0, dy) * .35;
    dr.style.transform = d ? `translateY(${Math.round(d)}px)` : "";
  }, {passive: true});
  dr.addEventListener("touchend", () => {
    if (y0 === null) return; y0 = null; dr.style.transform = "";
    if (!listMode && dy < -36) setListMode(true);
    else if (listMode && dy > 60) setListMode(false);
  });
  $(".dgrab").addEventListener("click", () => setListMode(!listMode));
})();
$("#backdrop").addEventListener("click", () => closeSheet());
(() => {   // 카드 위쪽에서 아래로 쓸어내리면 닫기
  const sh = $("#sheet"); let y0 = null;
  sh.addEventListener("touchstart", e => { y0 = sh.scrollTop <= 0 && !e.target.closest("input,textarea,select") ? e.touches[0].clientY : null; }, {passive: true});
  sh.addEventListener("touchmove", e => { if (y0 === null) return; const dy = e.touches[0].clientY - y0; if (dy > 0) sh.style.transform = `translateY(${dy}px)`; }, {passive: true});
  sh.addEventListener("touchend", e => { if (y0 === null) return; const dy = e.changedTouches[0].clientY - y0; y0 = null; sh.style.transform = ""; if (dy > 90) closeSheet(); });
})();
window.addEventListener("popstate", () => {
  if (sheetOpen) { closeSheet(true); return; }
  const tab = (location.hash || "#map").slice(1), cur = TABS.find(x => $("#p-" + x).classList.contains("on"));
  const wantList = !!(history.state && history.state.list);
  if (tab !== cur) go(tab, true);
  if (D && listMode !== wantList && (location.hash || "#map") === "#map") setListMode(wantList, "pop");
});

// ── 시작: 데이터 읽기 (서비스워커가 저장해 둔 것 → 오프라인에서도 열림) ──
function start(data) {
  D = data; META = data.meta || {}; SP = data.sports || {};
  F = (data.facilities || []).slice();
  F.forEach(f => { byId[f.id] = f; });
  mine = store.get("mine", []).map(cleanMine).filter(Boolean);
  mine.forEach(m => { const f = mineToF(m); F.push(f); byId[f.id] = f; });
  renderNotice();
  initMap(); initCal(); renderInfo(); renderMine();
  $("#loadState").remove();
  loadLive();
  const linked = applyLink();
  go((location.hash || "#map").slice(1));
  if (linked) showOnMap(linked);
  if (history.state && history.state.sheet) history.replaceState(null, "", location.href);      // 새로고침 전에 열려 있던 카드 기록은 정리
  if (history.state && history.state.list && (location.hash || "#map") === "#map") setListMode(true, "pop");   // 목록을 보다 새로고침하면 목록 그대로
  window.__dc = {F, byId, stateOf, kstNow, map: () => map, cluster: () => cluster};   // 점검용
}
try { makeMap(); } catch (e) { /* 지도는 데이터와 같이 다시 시도 */ }
fetch(CFG.DATA_URL || "data/all.json", {cache: "no-cache"})
  .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
  .then(start)
  .catch(() => {
    const st = $("#loadState"); if (!st) return;
    st.setAttribute("role", "alert");
    st.innerHTML = `<b>시설 정보를 불러오지 못했어요</b><span>인터넷 연결을 확인한 뒤 다시 불러와 주세요.<br>한 번 열어 두면 다음부터는 신호가 없어도 열려요.</span>
      <button class="btn p" type="button" data-retry="1">${ico("refresh")}다시 불러오기</button>`;
  });
})();
