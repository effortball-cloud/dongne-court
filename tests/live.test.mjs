// 알림 Worker 시험: node --test tests/live.test.mjs   (진짜 푸시·API 없이 흐름 전체)
import test from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { change, cleanWants, isNight, kst, message, publicKey, pushHostOK, vapid } from "../live/core.mjs";
import { makeLive } from "../live/store.mjs";

const jwk = await (async () => { const k = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]); return { jwk: await crypto.subtle.exportKey("jwk", k.privateKey), pub: k.publicKey }; })();
const EP = "https://fcm.googleapis.com/fcm/send/abc", EP2 = "https://web.push.apple.com/xyz";

test("상태가 바뀐 뜻", () => {
  assert.equal(change("예약마감", "접수중"), "open");
  assert.equal(change("예약일시중지", "접수중"), null);
  assert.equal(change("안내중", "접수중"), "begin");
  assert.equal(change("접수중", "예약마감"), null);
});
test("푸시 주소는 알려진 서버만", () => {
  assert.ok(pushHostOK(EP) && pushHostOK(EP2) && pushHostOK("https://wns2-pn1p.notify.windows.com/w/?token=1"));
  for (const u of ["http://fcm.googleapis.com/x", "https://evil.com/fcm.googleapis.com", "https://127.0.0.1/", "https://fcm.googleapis.com.evil.com/x", ""]) assert.ok(!pushHostOK(u), u);
});
test("고른 시설 정리·밤 시간·글", () => {
  assert.deepEqual(cleanWants({ s_1a2b: "os", "x y": "o", s_zz9: "q" }), { s_1a2b: "os" });
  assert.ok(isNight(kst("2026-12-24T23:00")) && isNight(kst("2026-12-25T06:59")) && !isNight(kst("2026-12-25T07:00")));
  assert.equal(message("open", "장충테니스장", [{ name: "1월 평일 3번 코트" }, { name: "b" }]).body, "1월 평일 3번 코트 외 1건");
  assert.equal(message("start", "장충테니스장", [{ name: "a", rb: kst("2026-12-25T09:00") }]).title, "장충테니스장 접수가 09:00에 시작돼요");
});
test("VAPID 서명이 맞다", async () => {
  const j = await vapid(EP, jwk.jwk, "https://x/"); const [h, p, s] = j.split(".");
  const raw = Uint8Array.from(Buffer.from(s, "base64url"));
  assert.ok(await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, jwk.pub, raw, new TextEncoder().encode(`${h}.${p}`)));
  assert.equal(JSON.parse(Buffer.from(p, "base64url")).aud, "https://fcm.googleapis.com");
  assert.equal(Buffer.from(publicKey(jwk.jwk), "base64url").length, 65);
});

// ── 흐름 ──
const rows = [];
const svc = (id, st, o = {}) => ({ SVCID: id, SVCSTATNM: st, PLACENM: "장충테니스장", SVCNM: `${id}번 코트`, RCPTBGNDT: "2026-12-01 09:00:00.0", RCPTENDDT: "2027-01-31 18:00:00.0", ...o });
function world({ past = [] } = {}) {
  const db = new DatabaseSync(":memory:"), sent = []; let gone = false;
  const sql = { exec: (q, ...a) => { if (/;\s*\S/.test(q)) { db.exec(q); return { toArray: () => [] }; } const s = db.prepare(q); const r = /^\s*(SELECT)/i.test(q) ? s.all(...a) : (s.run(...a), []); return { toArray: () => r }; } };
  let init; const ctx = { storage: { sql, getAlarm: async () => 1, setAlarm: async () => {} }, blockConcurrencyWhile: (f) => (init = f()) };
  globalThis.fetch = async (u, o) => {
    u = String(u);
    if (u.includes("svcmap")) return Response.json({ svc: { A: "s_jc", B: "s_jc", N: "s_jc" }, names: { s_jc: "장충테니스장" } });
    if (u.includes("ListPublicReservationSport")) return Response.json({ ListPublicReservationSport: { list_total_count: rows.length, row: rows.map((r) => ({ ...r })) } });
    sent.push({ u, auth: o.headers.authorization }); return new Response(null, { status: gone ? 410 : 201 });
  };
  const L = makeLive(class { constructor(c, e) { this.ctx = c; this.env = e; } }, past);
  const live = new L(ctx, { SEOUL_API_KEY: "k", VAPID_JWK: JSON.stringify(jwk.jwk), VAPID_SUBJECT: "https://x/", SVCMAP_URL: "https://x/svcmap.json" });
  const at = async (s) => { const real = Date.now; Date.now = () => kst(s); try { await live.alarm(); } finally { Date.now = real; } };
  const post = async (p, b) => (await live.fetch(new Request("https://x" + p, { method: "POST", body: JSON.stringify(b) }))).json();
  return { live, sent, at, post, ready: () => init, goneOn: () => (gone = true) };
}
const D = "2026-12-24T";

test("자리가 나면 한 번만 알리고, 앱이 글을 받아 간다", async () => {
  const w = world(); await w.ready();
  rows.splice(0, 9, svc("A", "예약마감"), svc("B", "예약마감")); await w.at(D + "10:00");
  await w.post("/api/sub", { endpoint: EP, wants: { s_jc: "o" } });
  rows[0].SVCSTATNM = "접수중"; rows[1].SVCSTATNM = "접수중"; await w.at(D + "10:04");
  assert.equal(w.sent.length, 1);                                  // 같은 시설 두 건 → 한 번
  assert.match(w.sent[0].auth, /^vapid t=.+, k=.+/);
  const { msgs } = await w.post("/api/inbox", { endpoint: EP });
  assert.deepEqual([msgs.length, msgs[0].title, msgs[0].body, msgs[0].fid], [1, "장충테니스장에 자리가 났어요", "A번 코트 외 1건", "s_jc"]);
  assert.equal((await w.post("/api/inbox", { endpoint: EP })).msgs.length, 0);
  rows[0].SVCSTATNM = "예약마감"; await w.at(D + "10:08"); rows[0].SVCSTATNM = "접수중"; await w.at(D + "10:12");
  assert.equal(w.sent.length, 1);                                  // 30분 안에는 다시 안 보냄
  const s = w.live.state(); assert.deepEqual(s.f.s_jc, [2, 0, 3]);
});
test("지난 기록은 한 번만 넣고, 다시 열린 횟수에 더한다", async () => {
  const w = world({ past: [[kst("2026-12-10T10:00"), "A", "s_jc"], [kst("2026-12-20T10:00"), "B", "s_jc"]] }); await w.ready();
  rows.splice(0, 9, svc("A", "접수중")); await w.at(D + "10:00"); await w.at(D + "10:04");
  assert.equal(w.live.state().f.s_jc[2], 2);
  assert.equal(w.live.state().since, kst("2026-12-10T10:00"));
});
test("밤에 난 자리는 아침 7시에, 그새 찼으면 안 보낸다", async () => {
  for (const [still, n] of [[true, 1], [false, 0]]) {
    const w = world(); await w.ready();
    rows.splice(0, 9, svc("A", "예약마감")); await w.at(D + "22:30");
    await w.post("/api/sub", { endpoint: EP, wants: { s_jc: "o" }, quiet: true });
    rows[0].SVCSTATNM = "접수중"; await w.at("2026-12-25T02:00"); assert.equal(w.sent.length, 0);
    if (!still) { rows[0].SVCSTATNM = "예약마감"; await w.at("2026-12-25T05:00"); }
    await w.at("2026-12-25T07:01"); assert.equal(w.sent.length, n);
  }
});
test("접수 시작 10분 전에 알리고, 한밤 접수는 저녁 10시에 미리 알린다", async () => {
  const w = world(); await w.ready();
  rows.splice(0, 9, svc("N", "안내중", { RCPTBGNDT: "2026-12-24 14:00:00.0" }), svc("A", "안내중", { RCPTBGNDT: "2026-12-25 00:00:00.0" })); await w.at(D + "12:00");
  await w.post("/api/sub", { endpoint: EP, wants: { s_jc: "s" }, quiet: true });
  await w.at(D + "13:45"); assert.equal(w.sent.length, 0);
  await w.at(D + "13:51"); await w.at(D + "13:52"); assert.equal(w.sent.length, 1);
  await w.at(D + "22:00"); await w.at(D + "22:01"); assert.equal(w.sent.length, 2);
  await w.at(D + "23:51"); assert.equal(w.sent.length, 2);         // 조용한 시간에는 안 깨움
  const { msgs } = await w.post("/api/inbox", { endpoint: EP });
  assert.ok(msgs.some((m) => m.title === "장충테니스장 접수가 오늘 밤 00:00에 시작돼요"));
});
test("알림을 끄거나 앱을 지우면 서버에서 지운다", async () => {
  const w = world(); await w.ready(); rows.splice(0, 9, svc("A", "예약마감")); await w.at(D + "10:00");
  await w.post("/api/sub", { endpoint: EP, wants: { s_jc: "o" } }); await w.post("/api/sub", { endpoint: EP, wants: {} });
  assert.equal(w.live.all("SELECT COUNT(*) n FROM sub")[0].n + w.live.all("SELECT COUNT(*) n FROM want")[0].n, 0);
  await w.post("/api/sub", { endpoint: EP2, wants: { s_jc: "o" } }); w.goneOn(); rows[0].SVCSTATNM = "접수중"; await w.at(D + "10:05");
  assert.equal(w.live.all("SELECT COUNT(*) n FROM sub")[0].n, 0);
});
