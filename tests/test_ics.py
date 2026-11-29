""".ics(캘린더 파일) 테스트 — 화면이 실제로 쓰는 web/src/ics.js 를 Node로 돌려 결과를 검사한다.
시간대 Asia/Seoul, 줄 접기(75바이트), CRLF, 이스케이프, 알림, 여러 일정.
실행: python -m unittest discover -s tests -v   (Node 18 이상 필요)
"""
import json
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ICS_JS = str(Path(__file__).resolve().parent.parent / "web" / "src" / "ics.js")
NODE = shutil.which("node")
KST = timezone(timedelta(hours=9))
SCRIPT = ("const m=require(process.argv[1]);const a=JSON.parse(process.argv[2]);"
          "try{process.stdout.write(m.makeICS(a.events,{now:new Date(a.now)}))}catch(e){process.stdout.write('ERR:'+e.message);process.exit(3)}")


def make(events, now="2026-11-22T09:00:00Z"):
    r = subprocess.run([NODE, "-e", SCRIPT, ICS_JS, json.dumps({"events": events, "now": now})], capture_output=True)
    return r.returncode, r.stdout.decode("utf-8")


def unfold(text):
    return text.replace("\r\n ", "")


def props(text):
    """펼친 줄 → [(이름;매개변수, 값)]"""
    out = []
    for ln in unfold(text).split("\r\n"):
        if ln:
            k, _, v = ln.partition(":")
            out.append((k, v))
    return out


EV = {"uid": "S261020095302613204-rcpt", "start": "2026-11-23T11:00", "minutes": 30,
      "title": "[접수 시작] 목동운동장 목동다목적경기장 평일(주간)",
      "desc": "목동운동장 · 목동다목적경기장 평일(주간)\n접수 11/23(월) 11:00 ~ 11/25(수) 18:00\n예약: https://yeyak.seoul.go.kr/web/reservation/selectReservView.do?rsv_svc_id=S261020095302613204",
      "url": "https://yeyak.seoul.go.kr/web/reservation/selectReservView.do?rsv_svc_id=S261020095302613204",
      "location": "목동운동장, 서울특별시 양천구; 안양천로 939", "alarms": [1440, 30]}


@unittest.skipUnless(NODE, "node 없음")
class Ics(unittest.TestCase):
    def setUp(self):
        rc, self.txt = make([EV])
        self.assertEqual(rc, 0, self.txt)

    def test_envelope_and_crlf(self):
        self.assertTrue(self.txt.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"))
        self.assertTrue(self.txt.endswith("END:VCALENDAR\r\n"))
        self.assertNotIn("\n", self.txt.replace("\r\n", ""))          # 홀로 있는 \n 없음
        self.assertEqual(self.txt.count("BEGIN:VEVENT"), 1)

    def test_line_length_75_octets(self):
        for ln in self.txt.split("\r\n"):
            self.assertLessEqual(len(ln.encode("utf-8")), 75, ln)

    def test_timezone_seoul(self):
        p = dict(props(self.txt))
        self.assertEqual(p["DTSTART;TZID=Asia/Seoul"], "20261123T110000")
        self.assertEqual(p["DTEND;TZID=Asia/Seoul"], "20261123T113000")
        self.assertIn(("TZID", "Asia/Seoul"), props(self.txt))
        self.assertIn(("TZOFFSETTO", "+0900"), props(self.txt))
        self.assertEqual(p["DTSTAMP"], "20261122T090000Z")
        # 11:00 KST == 02:00 UTC (캘린더 앱이 계산할 값)
        start = datetime.strptime(p["DTSTART;TZID=Asia/Seoul"], "%Y%m%dT%H%M%S").replace(tzinfo=KST)
        self.assertEqual(start.astimezone(timezone.utc).strftime("%H:%M"), "02:00")

    def test_escape_and_fold_roundtrip(self):
        p = {}
        for k, v in props(self.txt):          # 같은 이름은 첫 번째(VEVENT 본문) 값을 쓴다 — VALARM에도 DESCRIPTION이 있음
            p.setdefault(k, v)
        self.assertEqual(p["LOCATION"], "목동운동장\\, 서울특별시 양천구\\; 안양천로 939")
        self.assertIn("\\n접수 11/23(월) 11:00", p["DESCRIPTION"])
        self.assertTrue(p["DESCRIPTION"].endswith("rsv_svc_id=S261020095302613204"))      # 접힌 줄이 그대로 이어짐
        self.assertEqual(p["URL"], EV["url"])
        self.assertEqual(p["UID"], "S261020095302613204-rcpt@dongne-court")

    def test_alarms(self):
        trig = [v for k, v in props(self.txt) if k == "TRIGGER"]
        self.assertEqual(trig, ["-P1D", "-PT30M"])

    def test_many_events_and_midnight(self):
        evs = [dict(EV, uid="a"), dict(EV, uid="b", start="2026-12-31T23:50", alarms=[60])]
        rc, txt = make(evs)
        self.assertEqual(rc, 0)
        self.assertEqual(txt.count("BEGIN:VEVENT"), 2)
        ends = [v for k, v in props(txt) if k == "DTEND;TZID=Asia/Seoul"]
        self.assertEqual(ends, ["20261123T113000", "20270101T002000"])
        self.assertIn("-PT1H", txt)

    def test_rejects_bad_start(self):
        rc, txt = make([dict(EV, start="11월 23일")])
        self.assertEqual(rc, 3)
        self.assertIn("ERR", txt)

    def test_ignores_non_http_url(self):
        rc, txt = make([dict(EV, url="javascript:alert(1)")])
        self.assertNotIn("URL:javascript", unfold(txt))


if __name__ == "__main__":
    unittest.main()
