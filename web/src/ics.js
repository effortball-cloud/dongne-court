// .ics(캘린더 파일) 만들기 — 브라우저와 Node(테스트) 둘 다에서 쓴다. 시간대는 Asia/Seoul(KST, 서머타임 없음).
(function (root) {
  "use strict";
  const enc = typeof TextEncoder !== "undefined" ? new TextEncoder() : null;
  const bytes = s => (enc ? enc.encode(s).length : unescape(encodeURIComponent(s)).length);
  const pad = n => String(n).padStart(2, "0");

  // RFC 5545 글자 이스케이프: \ ; , 줄바꿈
  function esc(s) {
    return String(s == null ? "" : s).replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\r?\n/g, "\\n");
  }
  // 한 줄 75바이트(UTF-8) 넘으면 접어서 다음 줄을 공백으로 시작
  function fold(line) {
    if (bytes(line) <= 75) return line;
    const out = []; let cur = "", n = 0;
    for (const ch of line) {
      const b = bytes(ch);
      if (n + b > 75) { out.push(cur); cur = " "; n = 1; }
      cur += ch; n += b;
    }
    out.push(cur);
    return out.join("\r\n");
  }
  // "2026-11-23T11:00" (KST) → "20261123T110000"
  function local(s) {
    const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(String(s || ""));
    if (!m) throw new Error("시각 형식이 아님: " + s);
    return `${m[1]}${m[2]}${m[3]}T${m[4]}${m[5]}00`;
  }
  // KST 문자열에 분 더하기 (고정 오프셋이라 UTC로 계산해도 같다)
  function addMin(s, min) {
    const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(s);
    const t = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]) + min * 60000);
    return `${t.getUTCFullYear()}-${pad(t.getUTCMonth() + 1)}-${pad(t.getUTCDate())}T${pad(t.getUTCHours())}:${pad(t.getUTCMinutes())}`;
  }
  function utc(d) {
    return `${d.getUTCFullYear()}${pad(d.getUTCMonth() + 1)}${pad(d.getUTCDate())}T${pad(d.getUTCHours())}${pad(d.getUTCMinutes())}${pad(d.getUTCSeconds())}Z`;
  }

  // events: [{uid, start:"YYYY-MM-DDTHH:MM"(KST), minutes, title, desc, url, location, alarms:[분, …](양수 = 그만큼 전)}]
  function makeICS(events, opts) {
    opts = opts || {};
    const stamp = utc(opts.now || new Date());
    const L = [
      "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//dongne-court//KO", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
      "X-WR-CALNAME:" + esc(opts.calName || "동네코트 접수 알림"), "X-WR-TIMEZONE:Asia/Seoul",
      "BEGIN:VTIMEZONE", "TZID:Asia/Seoul", "BEGIN:STANDARD", "DTSTART:19700101T000000",
      "TZOFFSETFROM:+0900", "TZOFFSETTO:+0900", "TZNAME:KST", "END:STANDARD", "END:VTIMEZONE",
    ];
    for (const ev of events) {
      const end = addMin(ev.start, ev.minutes || 30);
      L.push("BEGIN:VEVENT",
        "UID:" + esc(ev.uid) + "@dongne-court",
        "DTSTAMP:" + stamp,
        "DTSTART;TZID=Asia/Seoul:" + local(ev.start),
        "DTEND;TZID=Asia/Seoul:" + local(end),
        "SUMMARY:" + esc(ev.title));
      if (ev.desc) L.push("DESCRIPTION:" + esc(ev.desc));
      if (ev.location) L.push("LOCATION:" + esc(ev.location));
      if (ev.url && /^https?:\/\//.test(ev.url)) L.push("URL:" + ev.url);
      L.push("TRANSP:TRANSPARENT");
      for (const a of ev.alarms || []) {
        const h = Math.floor(a / 60), m = a % 60;
        const dur = a >= 1440 && a % 1440 === 0 ? `-P${a / 1440}D` : `-PT${h ? h + "H" : ""}${m ? m + "M" : ""}`;
        L.push("BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + esc(ev.title), "TRIGGER:" + dur, "END:VALARM");
      }
      L.push("END:VEVENT");
    }
    L.push("END:VCALENDAR");
    return L.map(fold).join("\r\n") + "\r\n";
  }

  root.DCICS = { makeICS, fold, esc, addMin, local };
  if (typeof module !== "undefined" && module.exports) module.exports = root.DCICS;
})(typeof window !== "undefined" ? window : globalThis);
