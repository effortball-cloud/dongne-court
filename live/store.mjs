// 저장·확인·알림 로직(Durable Object). Base 를 밖에서 받아 node 에서도 시험할 수 있다.
import { change, cleanWants, dayOf, hourOf, isNight, kst, message, publicKey, pushHostOK, vapid } from "./core.mjs";

const API = "http://openapi.seoul.go.kr:8088";
const PAGE = 100, PAGES_PER_TICK = 2;           // 100건 0.7MB. 한 바퀴 약 4분
const COOLDOWN = 30 * 60e3, SEND_MAX = 30, MAX_SUBS = 5000;
const DAY = 864e5;

export const json = (o, status = 200, extra = {}) => new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...extra } });

/** past: 저장소에 쌓였던 기록 [시각, 예약 id, 시설 id][] (live/seed.py). 처음 한 번만 넣는다. */
export const makeLive = (Base, past = []) => class Live extends Base {
  constructor(ctx, env) {
    super(ctx, env);
    this.sql = ctx.storage.sql; this.jwt = new Map();
    ctx.blockConcurrencyWhile(async () => {
      this.sql.exec(`CREATE TABLE IF NOT EXISTS svc(id TEXT PRIMARY KEY, fid TEXT, place TEXT, name TEXT, st TEXT, rb INTEGER, re INTEGER, told INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS svc_rb ON svc(rb);
        CREATE TABLE IF NOT EXISTS ev(t INTEGER, id TEXT, fid TEXT, a TEXT, b TEXT); CREATE INDEX IF NOT EXISTS ev_t ON ev(t);
        CREATE TABLE IF NOT EXISTS sub(ep TEXT PRIMARY KEY, quiet INTEGER, t INTEGER);
        CREATE TABLE IF NOT EXISTS want(ep TEXT, fid TEXT, k TEXT, PRIMARY KEY(ep, fid)); CREATE INDEX IF NOT EXISTS want_f ON want(fid);
        CREATE TABLE IF NOT EXISTS msg(ep TEXT, t INTEGER, fid TEXT, kind TEXT, title TEXT, body TEXT, due INTEGER, sent INTEGER DEFAULT 0); CREATE INDEX IF NOT EXISTS msg_ep ON msg(ep);
        CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);`);
      if (!(await ctx.storage.getAlarm())) await ctx.storage.setAlarm(Date.now() + 1000);
    });
  }
  all(q, ...a) { return this.sql.exec(q, ...a).toArray(); }
  get(k, d = null) { const r = this.all("SELECT v FROM kv WHERE k=?", k)[0]; return r ? JSON.parse(r.v) : d; }
  set(k, v) { this.sql.exec("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", k, JSON.stringify(v)); }

  async fetch(req) {
    const u = new URL(req.url), path = u.pathname;
    if (!(await this.ctx.storage.getAlarm())) await this.ctx.storage.setAlarm(Date.now() + 1000);
    if (path === "/api/state") return json(this.state(), 200, { "cache-control": "public, max-age=60" });
    if (path === "/api/health") {
      const c = this.get("cycle", {}); const [n] = this.all("SELECT (SELECT COUNT(*) FROM svc) s,(SELECT COUNT(*) FROM sub) u,(SELECT COUNT(*) FROM ev) e");
      return json({ ok: Date.now() - (c.t || 0) < 20 * 60e3, checked: c.t || null, services: n.s, subs: n.u, events: n.e, err: this.get("err"), key: publicKey(JSON.parse(this.env.VAPID_JWK)) });
    }
    if (req.method !== "POST") return json({ error: "not found" }, 404);
    const b = await req.json().catch(() => ({})), ep = String(b.endpoint || "");
    if (!pushHostOK(ep)) return json({ error: "endpoint" }, 400);
    if (path === "/api/sub") return this.subscribe(ep, cleanWants(b.wants), b.quiet !== false);
    if (path === "/api/inbox") {
      const rows = this.all("SELECT title, body, fid, kind FROM msg WHERE ep=? AND sent=1 ORDER BY t DESC LIMIT 5", ep);
      this.sql.exec("DELETE FROM msg WHERE ep=? AND sent=1", ep);
      return json({ msgs: rows });
    }
    if (path === "/api/test") {
      if (!this.all("SELECT 1 FROM sub WHERE ep=?", ep)[0]) return json({ error: "no sub" }, 404);
      const last = this.all("SELECT MAX(t) t FROM msg WHERE ep=? AND kind='test'", ep)[0].t;
      if (last && Date.now() - last < 60e3) return json({ error: "wait" }, 429);
      this.queue(ep, "", "test", { title: "알림이 잘 도착했어요", body: "고른 코트에 자리가 나면 이렇게 알려 드려요." }, Date.now());
      await this.flush(Date.now(), ep);
      return json({ ok: true });
    }
    return json({ error: "not found" }, 404);
  }

  subscribe(ep, wants, quiet) {
    this.sql.exec("DELETE FROM want WHERE ep=?", ep);
    const fs = Object.entries(wants);
    if (!fs.length) { this.sql.exec("DELETE FROM sub WHERE ep=?", ep); this.sql.exec("DELETE FROM msg WHERE ep=?", ep); return json({ ok: true, wants: 0 }); }
    if (!this.all("SELECT 1 FROM sub WHERE ep=?", ep)[0] && this.all("SELECT COUNT(*) n FROM sub")[0].n >= MAX_SUBS) return json({ error: "full" }, 503);
    this.sql.exec("INSERT INTO sub VALUES(?,?,?) ON CONFLICT(ep) DO UPDATE SET quiet=excluded.quiet, t=excluded.t", ep, quiet ? 1 : 0, Date.now());
    for (const [f, k] of fs) this.sql.exec("INSERT INTO want VALUES(?,?,?)", ep, f, k);
    return json({ ok: true, wants: fs.length });
  }

  /** 시설별 지금 접수중·마감 수와 최근 30일에 다시 열린 횟수 */
  state() {
    const f = {}, row = (id) => (f[id] ||= [0, 0, 0]);
    for (const r of this.all("SELECT fid, SUM(st='접수중') o, SUM(st='예약마감') x FROM svc WHERE fid IS NOT NULL GROUP BY fid")) { const a = row(r.fid); a[0] = r.o; a[1] = r.x; }
    for (const r of this.all("SELECT fid, COUNT(*) n FROM ev WHERE t>? AND a='예약마감' AND b='접수중' AND fid IS NOT NULL GROUP BY fid", Date.now() - 30 * DAY)) row(r.fid)[2] = r.n;
    return { checked: (this.get("cycle") || {}).t || null, since: this.get("since"), f };
  }

  async alarm() {
    await this.ctx.storage.setAlarm(Date.now() + 60e3);        // 먼저 다음을 걸어 둬야 중간에 실패해도 이어진다
    const now = Date.now();
    try { await this.poll(now); this.set("err", null); } catch (e) { this.set("err", String(e && e.message || e).replaceAll(this.env.SEOUL_API_KEY || "\0", "***").slice(0, 160)); }
    this.starts(now); this.morning(now);
    await this.flush(now);
  }

  async poll(now) {
    let map = this.get("map");
    if (!map || now - map.t > 3 * 3600e3) {
      const r = await fetch(this.env.SVCMAP_URL, { cf: { cacheTtl: 300 } });
      if (r.ok) { const m = await r.json(); map = { t: now, svc: m.svc, names: m.names }; this.set("map", map); }
    }
    if (!this.get("since")) this.set("since", now);
    if (past.length && !this.get("seeded")) {
      const first = this.get("since");
      for (const [t, id, fid] of past) if (t < first) this.sql.exec("INSERT INTO ev VALUES(?,?,?,'예약마감','접수중')", t, id, fid);
      this.set("since", Math.min(first, past[0][0])); this.set("seeded", 1);
    }
    const cur = this.get("cursor", { p: 0, seen: 0, total: PAGE });
    for (let i = 0; i < PAGES_PER_TICK; i++) {
      const from = cur.p * PAGE + 1;
      const t = await (await fetch(`${API}/${this.env.SEOUL_API_KEY}/json/ListPublicReservationSport/${from}/${from + PAGE - 1}/`)).text();
      const box = t[0] === "{" ? JSON.parse(t).ListPublicReservationSport : null;
      if (!box) throw new Error("API " + ((/[A-Z]+-\d+/.exec(t) || [])[0] || t.slice(0, 60)));      // 오류는 XML로도 온다
      cur.total = box.list_total_count;
      this.apply(box.row || [], (map || {}).svc || {}, now);
      cur.p++;
      if (cur.p * PAGE >= cur.total) { cur.p = 0; this.set("cycle", { t: now }); break; }
    }
    this.set("cursor", cur);
  }

  apply(rows, svc, now) {
    const hits = { open: {}, begin: {} };
    for (const r of rows) {
      const old = this.all("SELECT st, fid, rb, name FROM svc WHERE id=?", r.SVCID)[0];
      const place = (r.PLACENM || "").trim(), rb = kst(r.RCPTBGNDT), re = kst(r.RCPTENDDT), name = (r.SVCNM || "").trim();
      const fid = svc[r.SVCID] || (old && old.fid) || (place && (this.all("SELECT fid FROM svc WHERE place=? AND fid IS NOT NULL LIMIT 1", place)[0] || {}).fid) || null;
      if (!old) { this.sql.exec("INSERT INTO svc VALUES(?,?,?,?,?,?,?,?)", r.SVCID, fid, place, name, r.SVCSTATNM, rb, re, rb && rb < now ? 1 : 0); continue; }
      if (old.st === r.SVCSTATNM && old.fid === fid && old.rb === rb && old.name === name) continue;
      this.sql.exec("UPDATE svc SET fid=?, place=?, name=?, st=?, rb=?, re=?, told=CASE WHEN rb IS NOT ? AND ?>? THEN 0 ELSE told END WHERE id=?", fid, place, name, r.SVCSTATNM, rb, re, rb, rb || 0, now, r.SVCID);
      if (old.st !== r.SVCSTATNM) {
        this.sql.exec("INSERT INTO ev VALUES(?,?,?,?,?)", now, r.SVCID, fid, old.st, r.SVCSTATNM);
        if (change(old.st, r.SVCSTATNM) === "open" && fid) (hits.open[fid] ||= []).push({ name, rb });
      }
    }
    for (const [fid, s] of Object.entries(hits.open)) this.tell(fid, "open", s, now);
  }

  name(fid) { return ((this.get("map") || {}).names || {})[fid] || (this.all("SELECT place FROM svc WHERE fid=? LIMIT 1", fid)[0] || {}).place || "고른 코트"; }

  /** 이 시설을 고른 사람에게 알림을 줄 세운다. 밤에는 아침 7시로 미룬다. */
  tell(fid, kind, svcs, now, evening = false) {
    const m = message(kind, this.name(fid), svcs, evening);
    for (const s of this.all("SELECT w.ep, s.quiet FROM want w JOIN sub s ON s.ep=w.ep WHERE w.fid=? AND instr(w.k, ?)>0", fid, kind === "open" ? "o" : "s")) {
      if (evening && !s.quiet) continue;
      const recent = this.all("SELECT 1 FROM msg WHERE ep=? AND fid=? AND kind=? AND t>?", s.ep, fid, kind, now - COOLDOWN)[0] || this.all("SELECT 1 FROM kv WHERE k=? AND CAST(v AS INTEGER)>?", `c:${kind}:${fid}:${s.ep}`, now - COOLDOWN)[0];
      if (recent && !evening) continue;
      const hold = s.quiet && isNight(now);
      if (hold && kind === "start") continue;                    // 밤에 시작하는 접수는 저녁에 미리 알렸다
      this.queue(s.ep, fid, kind, m, hold ? this.nextMorning(now) : now);
      this.set(`c:${kind}:${fid}:${s.ep}`, now);
    }
  }
  nextMorning(now) { let t = kst(`${dayOf(now)}T07:00`); return t > now ? t : t + DAY; }
  queue(ep, fid, kind, m, due) { this.sql.exec("INSERT INTO msg VALUES(?,?,?,?,?,?,?,0)", ep, Date.now(), fid, kind, m.title, m.body, due); }

  /** 접수 시작 10분 전, 그리고 밤에 시작하는 것은 저녁 10시에 미리 */
  starts(now) {
    const go = (rows, evening) => {
      const by = {};
      for (const r of rows) if (r.fid) (by[r.fid + "|" + r.rb] ||= []).push(r);
      for (const [k, v] of Object.entries(by)) this.tell(k.split("|")[0], "start", v, now, evening);
    };
    const rows = this.all("SELECT id, fid, name, rb FROM svc WHERE told=0 AND rb>? AND rb<=? AND st IN ('안내중','접수중')", now, now + 10 * 60e3);
    if (rows.length) { go(rows, false); for (const r of rows) this.sql.exec("UPDATE svc SET told=1 WHERE id=?", r.id); }
    const d = dayOf(now);
    if (hourOf(now) === 22 && this.get("evening") !== d) {
      this.set("evening", d);
      const a = kst(`${d}T23:10`);               // 23:10 전에 시작하는 것은 10분 전 알림이 밤이 되기 전에 간다
      go(this.all("SELECT id, fid, name, rb FROM svc WHERE told=0 AND rb>=? AND rb<=? AND st IN ('안내중','접수중')", a, a + 8 * 3600e3), true);
    }
  }
  /** 아침 7시에 보낼 '자리 났어요' 가운데 그새 다시 찬 것은 버린다. 오래된 기록 정리 */
  morning(now) {
    if (hourOf(now) !== 7 || this.get("morning") === dayOf(now)) return;
    this.set("morning", dayOf(now));
    for (const m of this.all("SELECT rowid r, fid FROM msg WHERE sent=0 AND kind='open'"))
      if (!this.all("SELECT 1 FROM svc WHERE fid=? AND st='접수중' LIMIT 1", m.fid)[0]) this.sql.exec("DELETE FROM msg WHERE rowid=?", m.r);
    this.sql.exec("DELETE FROM ev WHERE t<?", now - 120 * DAY);
    this.sql.exec("DELETE FROM msg WHERE t<?", now - 3 * DAY);
    this.sql.exec("DELETE FROM kv WHERE k LIKE 'c:%' AND CAST(v AS INTEGER)<?", now - DAY);
    this.sql.exec("DELETE FROM svc WHERE re<?", now - 60 * DAY);
  }

  /** 줄 선 알림 보내기. 내용 없는 푸시로 깨우면 앱(서비스워커)이 /api/inbox 에서 글을 받아 간다. */
  async flush(now, only = null) {
    const eps = only ? [{ ep: only }] : this.all("SELECT DISTINCT ep FROM msg WHERE sent=0 AND due<=? LIMIT ?", now, SEND_MAX);
    const jwk = JSON.parse(this.env.VAPID_JWK), pub = publicKey(jwk);
    await Promise.all(eps.map(async ({ ep }) => {
      this.sql.exec("UPDATE msg SET sent=1 WHERE ep=? AND sent=0 AND due<=?", ep, now);
      const aud = new URL(ep).origin; let j = this.jwt.get(aud);
      if (!j || now - j.t > 8 * 3600e3) { j = { t: now, v: await vapid(ep, jwk, this.env.VAPID_SUBJECT) }; this.jwt.set(aud, j); }
      try {
        const r = await fetch(ep, { method: "POST", headers: { authorization: `vapid t=${j.v}, k=${pub}`, ttl: "3600", urgency: "high", "content-length": "0" } });
        if (r.status === 404 || r.status === 410) for (const t of ["sub", "want", "msg"]) this.sql.exec(`DELETE FROM ${t} WHERE ep=?`, ep);   // 앱을 지운 사람
        else if (!r.ok) this.set("pusherr", { t: now, s: r.status, h: aud });
      } catch (e) { this.set("pusherr", { t: now, s: String(e).slice(0, 80), h: aud }); }
    }));
  }
};
