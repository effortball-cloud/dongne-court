// 말로 찾기: 받아쓴 문장 → 지도 조건 — 브라우저와 Node(테스트) 둘 다에서 쓴다. 규칙만 쓰고 밖으로 아무것도 보내지 않는다.
// ctx = {today: "YYYY-MM-DD", gus: ["강남구", …], hit: 글자 => 이름·주소에 그 글자가 든 시설이 있는지}
(function (root) {
  "use strict";
  const SPORTS = {basketball: "농구", baseball: "야구", soccer: "풋살|풋쌀|푸살|축구", tennis: "테니스", badminton: "배드민턴|배드민튼|민턴"};
  const DOW = "일월화수목금토";
  // 조건이 아닌 말 (두 글자부터. 한 글자는 어차피 버린다)
  const FILLER = /^(찾아|찾을|찾고|찾는|알려|보여|골라|추천|어디|어느|있는|있어|있나|있을|없는|없을|싶|할만|할까|하는|하고|하기|하게|하러|칠만|칠까|치는|치고|치러|뛸만|되는|되나|될만|가능|가는|가고|가까|곳이|곳은|곳을|곳만|곳에|코트|구장|경기장|시설|장소|시간|이번|다음|지금|바로|동네|혹시|빨리|주세요|부탁|빌릴|대여|예약|접수|자리|친구|같이|운동할|운동하|괜찮|좋은|전체|중에|에서|으로|이나|이랑|하나|정도|사용|이용)/;
  const JOSA = /(에서|으로|이나|에|은|는|이|가|을|를|로|도|나|의|쪽|역)$/;

  const add = (d, n) => new Date(Date.parse(d + "T00:00:00Z") + n * 864e5).toISOString().slice(0, 10);
  const dow = d => new Date(d + "T00:00:00Z").getUTCDay();
  const real = (y, m, d) => { const t = new Date(Date.UTC(y, m - 1, d)); return t.getUTCMonth() === m - 1 && t.getUTCDate() === d ? t.toISOString().slice(0, 10) : ""; };

  function parse(text, ctx) {
    let s = " " + String(text || "").replace(/[.,?!~·"'‘’“”]/g, " ").replace(/\s+/g, " ") + " ";
    const conds = new Set(), dropped = [];
    // 맞는 말을 모두 찾아 문장에서 지운다
    const take = re => { const out = []; s = s.replace(new RegExp(re.source, "g"), (...m) => { out.push(m); return " "; }); return out; };

    take(/\S+\s*(?:말고|빼고|제외하고|아니고)/);                      // "실내 말고 실외"

    const sp = Object.keys(SPORTS).filter(k => take(new RegExp(`(?:${SPORTS[k]})(?:장|코트)?`)).length);

    // ── 날짜 ──
    const t = ctx.today, nextMon = add(t, 7 - (dow(t) + 6) % 7);
    const days = [];                                               // [날짜, 들은 말]
    take(/(?:다음|담)\s*주?\s*주말/).forEach(m => days.push([add(nextMon, 5), m[0]]));
    let weekend = take(/(?:이번\s*주?\s*)?주말/).length > 0;
    take(/((?:다음|담)\s*주\s*)?(?:이번\s*주\s*)?([월화수목금토일])요일/).forEach(m => {
      const w = DOW.indexOf(m[2]);
      days.push([m[1] ? add(nextMon, (w + 6) % 7) : add(t, (w - dow(t) + 7) % 7), m[0]]);
    });
    take(/(\d{1,2})월\s*(\d{1,2})일/).forEach(m => {
      const y = +t.slice(0, 4), d = real(y, +m[1], +m[2]);
      const v = d && d < t ? real(y + 1, +m[1], +m[2]) : d;           // 지난 날짜면 내년
      if (v) days.push([v, m[0]]); else dropped.push(m[0]);
    });
    if (take(/(?:내일\s*)?모레/).length) days.push([add(t, 2), "모레"]);
    if (take(/내일/).length) days.push([add(t, 1), "내일"]);
    if (take(/오늘/).length) days.push([t, "오늘"]);
    if (days.length === 2 && !weekend && days.map(x => dow(x[0])).sort().join() === "0,6" && !/다음|담/.test(days[0][1] + days[1][1])) { weekend = true; days.length = 0; }   // "토요일이나 일요일"
    (weekend ? days : days.slice(1)).forEach(x => dropped.push(x[1]));  // 날짜는 하나만 고른다

    // ── 시간: 저녁(18시부터)만 거를 수 있다 ──
    let eve = false;
    take(/(새벽|아침|오전|점심|낮|오후|저녁|밤)?\s*(?:에\s*)?(\d{1,2})시(?:\s*반|\s*\d{1,2}분)?(?:\s*(?:이후|부터|쯤|정도|넘어서))?/).forEach(m => {
      const h = +m[2], am = /새벽|아침|오전/.test(m[1] || "");
      if (/저녁|밤/.test(m[1] || "") || (am || h >= 12 ? h : h + 12) >= 18) eve = true; else dropped.push(m[0]);
    });
    if (take(/저녁|밤|퇴근\s*(?:후|하고|길)?/).length) eve = true;
    take(/새벽|아침|오전|점심|대낮|낮|오후|평일/).forEach(m => dropped.push(m[0]));
    if (take(/야간|조명|불\s*켜\S*/).length) conds.add("night");

    let day = null;
    if (weekend) { conds.add("weekend"); if (eve) conds.add("night"); }
    else if (days.length && !(days[0][0] === t && eve)) { day = {d: days[0][0], eve}; conds.add("day"); }
    else if (eve) conds.add("tonight");

    // ── 나머지 조건 ──
    take(/예약\s*(?:안|없)\S*(?:\s*(?:하고|해도)\S*)?/).forEach(m => dropped.push(m[0]));
    if (take(/무료|공짜|돈\s*안\s*\S+/).length) conds.add("free");
    const inn = take(/실내|비\s*(?:가\s*)?(?:와도|오더라도|안\s*맞\S*)/).length, out = take(/실외|야외|바깥/).length;
    if (inn && !out) conds.add("in");
    if (out && !inn) conds.add("out");
    if (take(/접수\s*중\S*|예약\s*(?:이\s*)?(?:가능|되는|할|받는|열린)\S*|(?:빈\s*)?자리\s*(?:가\s*)?(?:있|남|비|빈|난)\S*|빈\s*자리/).length) conds.add("open");
    if (take(/찜\S*(?:\s*곳)?/).length) conds.add("fav");

    // ── 장소 ──
    let near = take(/(?:내|여기|우리\s*집|집)\s*(?:주변|근처|근방|앞)|가까운/).length > 0;
    const bare = take(/근처|주변|근방/).length > 0;
    const seoul = take(/서울시?(?=\s|에|전체)/).length > 0;
    const gus = [];
    ctx.gus.forEach(g => {
      const b = g.slice(0, -1), re = b.length > 1 ? `\\s${b}(?:구(?!민)|(?=\\s|역|에|쪽|이나|이랑))` : `\\s${g}(?!민)`;
      const at = s.search(new RegExp(re));
      if (at >= 0) { gus.push([at, g]); s = s.replace(new RegExp(re, "g"), m => " ".repeat(m.length)); }
    });
    gus.sort((a, b) => a[0] - b[0]).slice(1).forEach(x => dropped.push(x[1]));   // 구도 하나만

    // 남은 말은 실제 시설 이름·주소에 있을 때만 검색어로 쓴다
    const known = w => { for (;;) { if (w.length < 2) return ""; if (ctx.hit(w)) return w; const c = w.replace(JOSA, ""); if (c === w) return ""; w = c; } };
    const words = []; let lost = false;                            // lost: 모르는 말(대개 우리 자료에 없는 동네)
    s.split(" ").filter(w => w.length > 1).forEach(w => {
      if (FILLER.test(w)) return;
      const k = known(w);
      if (k) words.push(k); else { dropped.push(w); lost = true; }
    });
    let q = [words.join(" "), words.join("")].find(x => x && ctx.hit(x)) || "";
    if (!q && words.length) { q = words.slice().sort((a, b) => b.length - a.length)[0]; words.filter(w => w !== q).forEach(w => dropped.push(w)); }

    if (bare && !gus.length && !q) near = true;
    const gu = gus.length ? gus[0][1] : seoul || q || near || lost ? "all" : "";      // ""이면 지금 고른 구 그대로
    return {sp, conds: [...conds], day, gu, q, near, dropped: [...new Set(dropped.map(x => x.trim()))],
      any: !!(sp.length || conds.size || gus.length || seoul || q || near)};
  }

  root.DCVOICE = { parse };
  if (typeof module !== "undefined" && module.exports) module.exports = root.DCVOICE;
})(typeof window !== "undefined" ? window : globalThis);
