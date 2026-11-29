"""접수 시작 '구독 캘린더'(.ics) 파일 만들기.

정적 파일로 두면 캘린더 앱(아이폰·구글·맥)이 몇 시간마다 다시 읽어 새 접수일이 저절로 들어온다 → 서버 없이 알림.
매일 빌드할 때 다시 만든다. 빈 캘린더도 파일은 만든다(구독 주소가 바뀌지 않게).

결과: data/out/ics/
  seoul.ics · seoul-<종목>.ics            서울 전체
  guNN.ics  · guNN-<종목>.ics             구별 (NN = meta.gu_files 의 번호, 01 종로구 … 25 강동구)
형식은 web/src/ics.js 와 같다(시간대 Asia/Seoul, 75바이트 접기, RFC 5545 이스케이프).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

PAST_DAYS = 14          # 이미 접수가 시작된 것도 2주는 남겨 둔다(캘린더에서 사라지면 헷갈림)
MAX_EVENTS = 400        # 서울 전체 파일이 너무 커지지 않게


def esc(s) -> str:
    return str("" if s is None else s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")


def fold(line: str) -> str:
    if len(line.encode("utf-8")) <= 75:
        return line
    out, cur, n = [], "", 0
    for ch in line:
        b = len(ch.encode("utf-8"))
        if n + b > 75:
            out.append(cur)
            cur, n = " ", 1
        cur += ch
        n += b
    out.append(cur)
    return "\r\n".join(out)


def local(s: str) -> str:
    """'2026-11-23T11:00'(KST) → '20261123T110000'"""
    return s[0:4] + s[5:7] + s[8:10] + "T" + s[11:13] + s[14:16] + "00"


def add_min(s: str, minutes: int) -> str:
    t = datetime.strptime(s[:16], "%Y-%m-%dT%H:%M") + timedelta(minutes=minutes)
    return t.strftime("%Y-%m-%dT%H:%M")


def md(s: str) -> str:
    dow = "월화수목금토일"[datetime.strptime(s[:10], "%Y-%m-%d").weekday()]
    return f"{int(s[5:7])}/{int(s[8:10])}({dow}) {s[11:16]}"


def event_lines(f: dict, s: dict, stamp: str) -> list:
    where = " · ".join(x for x in (f.get("n"), f.get("ad")) if x)
    desc = f"{f.get('n')} · {s.get('n')}\n접수 {md(s['rb'])} ~ {md(s['re']) if s.get('re') else ''}"
    if s.get("sel"):
        desc += "\n선정 방법: " + s["sel"]
    desc += f"\n예약: {s.get('url') or '서울 공공서비스예약'}\n동네코트 구독 캘린더예요. 접수 시각은 바뀔 수 있으니 예약 사이트에서 확인하세요."
    title = f"[접수 시작] {f.get('n')} {s.get('n')}"[:120]
    L = ["BEGIN:VEVENT", f"UID:{esc(s['id'])}-rcpt@dongne-court", f"DTSTAMP:{stamp}",
         f"DTSTART;TZID=Asia/Seoul:{local(s['rb'])}", f"DTEND;TZID=Asia/Seoul:{local(add_min(s['rb'], 30))}",
         "SUMMARY:" + esc(title), "DESCRIPTION:" + esc(desc)]
    if where:
        L.append("LOCATION:" + esc(where))
    if str(s.get("url") or "").startswith(("http://", "https://")):
        L.append("URL:" + s["url"])
    L += ["TRANSP:TRANSPARENT", "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + esc(title), "TRIGGER:-PT30M", "END:VALARM", "END:VEVENT"]
    return L


def make_calendar(name: str, events: list, stamp: str) -> str:
    L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//dongne-court//KO", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
         "X-WR-CALNAME:" + esc(name), "X-WR-TIMEZONE:Asia/Seoul", "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H",
         "BEGIN:VTIMEZONE", "TZID:Asia/Seoul", "BEGIN:STANDARD", "DTSTART:19700101T000000",
         "TZOFFSETFROM:+0900", "TZOFFSETTO:+0900", "TZNAME:KST", "END:STANDARD", "END:VTIMEZONE"]
    for ev in events:
        L += ev
    L.append("END:VCALENDAR")
    return "\r\n".join(fold(x) for x in L) + "\r\n"


def write_feeds(facilities: list, sports: dict, gu_list: list, now: datetime, out_dir: Path) -> dict:
    """facilities: 화면용 시설 목록(all.json 의 facilities). now: KST naive datetime. 반환: meta['feeds']"""
    cut = (now - timedelta(days=PAST_DAYS)).strftime("%Y-%m-%dT%H:%M")
    stamp = now.replace(tzinfo=timezone(timedelta(hours=9))).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    items = []          # (rb, gu, sp, lines)
    for f in facilities:
        for s in f.get("rs") or []:
            if s.get("rb") and s.get("id") and s["rb"] >= cut:
                items.append((s["rb"], f.get("gu"), s.get("sp") or "etc", event_lines(f, s, stamp)))
    items.sort(key=lambda x: x[0])
    gu_code = {g: f"gu{i + 1:02d}" for i, g in enumerate(gu_list)}
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.ics"):
        old.unlink()
    counts = {}

    def put(fname, title, pick):
        evs = [x[3] for x in items if pick(x)][:MAX_EVENTS]
        tmp = out_dir / (fname + ".tmp")
        tmp.write_text(make_calendar(title, evs, stamp), encoding="utf-8", newline="")
        tmp.replace(out_dir / fname)
        counts[fname[:-4]] = len(evs)

    put("seoul.ics", "동네코트 서울 접수 시작", lambda x: True)
    for k, v in sports.items():
        put(f"seoul-{k}.ics", f"동네코트 서울 {v['n']} 접수 시작", lambda x, k=k: x[2] == k)
    for g, code in gu_code.items():
        put(f"{code}.ics", f"동네코트 {g} 접수 시작", lambda x, g=g: x[1] == g)
        for k, v in sports.items():
            put(f"{code}-{k}.ics", f"동네코트 {g} {v['n']} 접수 시작", lambda x, g=g, k=k: x[1] == g and x[2] == k)
    return {"dir": "ics/", "gu": gu_code, "events": len(items), "files": len(counts),
            "nonempty": sum(1 for v in counts.values() if v)}
