// 알림 Worker의 계산 부분(네트워크·저장소 없음) — tests/live.test.mjs 가 돌린다.
const KST = 9 * 3600e3;
/** "2026-12-24 17:00:00.0" · "2026-12-24T17:00" (한국 시각) → ms */
export function kst(s) {
  const m = /^(\d{4})-(\d\d)-(\d\d)[ T](\d\d):(\d\d)/.exec(s || "");
  return m ? Date.UTC(+m[1], m[2] - 1, +m[3], +m[4], +m[5]) - KST : null;
}
const pad = (n) => String(n).padStart(2, "0");
export const hourOf = (ms) => new Date(ms + KST).getUTCHours();
export const hhmm = (ms) => { const d = new Date(ms + KST); return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`; };
export const dayOf = (ms) => new Date(ms + KST).toISOString().slice(0, 10);
/** 밤 11시 ~ 아침 7시 */
export const isNight = (ms) => { const h = hourOf(ms); return h >= 23 || h < 7; };

/** 상태가 바뀐 뜻. '예약마감'이었다가 다시 '접수중'이 된 것만 자리가 난 것으로 본다(일시중지 해제는 아님). */
export function change(from, to) {
  if (!from || from === to || to !== "접수중") return null;
  return from === "예약마감" ? "open" : from === "안내중" ? "begin" : null;
}

/** 푸시 주소는 알려진 푸시 서버만 받는다(아무 주소로나 요청을 보내게 하는 것을 막음). */
export function pushHostOK(url) {
  try {
    const u = new URL(url);
    if (u.protocol !== "https:" || url.length > 1000) return false;
    return /^(fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|web\.push\.apple\.com|[\w-]+\.push\.apple\.com|[\w.-]+\.notify\.windows\.com|[\w.-]+\.push\.services\.mozilla\.com)$/.test(u.hostname);
  } catch { return false; }
}

const short = (s, n = 34) => (s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s);
/** 알림 글. svcs = [{name, rb}] 같은 시설·같은 종류 */
export function message(kind, place, svcs, evening = false) {
  const first = short(svcs[0].name), more = svcs.length > 1 ? ` 외 ${svcs.length - 1}건` : "";
  if (kind === "open") return { title: `${place}에 자리가 났어요`, body: `${first}${more}` };
  const t = hhmm(svcs[0].rb);
  if (evening) return { title: `${place} 접수가 오늘 밤 ${t}에 시작돼요`, body: `${first}${more}` };
  return { title: `${place} 접수가 ${t}에 시작돼요`, body: `${first}${more}` };
}

/** 구독 요청 값 정리: 시설 id → "o"(자리)·"s"(접수 시작) 글자. 이상한 값은 버린다. */
export function cleanWants(w, max = 40) {
  const out = {};
  for (const [f, k] of Object.entries(w && typeof w === "object" ? w : {}).slice(0, max)) {
    const v = ["o", "s"].filter((c) => String(k).includes(c)).join("");
    if (/^[\w-]{3,40}$/.test(f) && v) out[f] = v;
  }
  return out;
}

const b64u = (b) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const enc = (o) => b64u(new TextEncoder().encode(JSON.stringify(o)));
/** VAPID 서명(내용 없는 푸시라 이것만 있으면 된다). jwk = 비밀 키 */
export async function vapid(endpoint, jwk, subject, now = Date.now()) {
  const key = await crypto.subtle.importKey("jwk", jwk, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const head = `${enc({ typ: "JWT", alg: "ES256" })}.${enc({ aud: new URL(endpoint).origin, exp: Math.floor(now / 1000) + 12 * 3600, sub: subject })}`;
  const sig = await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, new TextEncoder().encode(head));
  return `${head}.${b64u(sig)}`;
}
export function publicKey(jwk) {
  const d = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  const raw = new Uint8Array(65); raw[0] = 4; raw.set(d(jwk.x), 1); raw.set(d(jwk.y), 33);
  return b64u(raw);
}
