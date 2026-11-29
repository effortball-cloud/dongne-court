"""MVP 파이프라인: 접수 시작 구독 캘린더(.ics 파일)와 중기예보 구조.
실행: python -m unittest tests.test_feeds -v
"""
import re
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import collect_weather  # noqa: E402
import ics_feed  # noqa: E402
from common import KST, SEOUL_GU, SPORTS  # noqa: E402

NOW = datetime(2026, 11, 23, 9, 0, tzinfo=KST)


def svc(i, rb, sp="tennis"):
    return {"id": f"S{i}", "n": f"코트 {i}번, 주말; 오전", "sp": sp, "rb": rb, "re": "2026-12-31T23:59",
            "url": f"https://yeyak.seoul.go.kr/x?id={i}", "sel": "선착순"}


FAC = [
    {"id": "a", "n": "강남 테니스장", "gu": "강남구", "ad": "서울 강남구 어딘가 1", "rs": [svc(1, "2026-11-25T09:00"), svc(2, "2026-11-01T09:00")]},
    {"id": "b", "n": "마포 농구장", "gu": "마포구", "rs": [svc(3, "2026-11-30T10:00", "basketball")]},
    {"id": "c", "n": "서울 밖 구장", "rs": [svc(4, "2026-11-26T14:00", "soccer")]},
    {"id": "d", "n": "시각 없는 곳", "gu": "강남구", "rs": [{"id": "S5", "n": "x", "sp": "tennis"}]},
]


def events(txt):
    return re.findall(r"BEGIN:VEVENT.*?END:VEVENT", txt, re.S)


class Feeds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name) / "ics"
        (cls.dir).mkdir()
        (cls.dir / "old-stale.ics").write_text("x", encoding="utf-8")
        cls.meta = ics_feed.write_feeds(FAC, SPORTS, SEOUL_GU, NOW, cls.dir)
        cls.read = lambda self, n: (self.dir / n).read_bytes().decode("utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_combination_exists(self):
        n = 1 + len(SPORTS) + len(SEOUL_GU) * (1 + len(SPORTS))
        self.assertEqual(len(list(self.dir.glob("*.ics"))), n)
        self.assertEqual(self.meta["files"], n)
        self.assertFalse((self.dir / "old-stale.ics").exists(), "예전 파일은 지운다")
        self.assertEqual(self.meta["gu"]["종로구"], "gu01")
        self.assertEqual(set(self.meta["gu"]), set(SEOUL_GU))

    def test_filter_by_gu_and_sport(self):
        gangnam = self.meta["gu"]["강남구"]
        self.assertEqual(len(events(self.read(f"{gangnam}-tennis.ics"))), 1)       # 2주보다 오래된 S2, 시각 없는 S5는 뺀다
        self.assertEqual(len(events(self.read(f"{gangnam}-basketball.ics"))), 0)
        self.assertEqual(len(events(self.read("seoul.ics"))), 3)                     # 서울 밖 시설도 서울 전체에는 들어간다
        self.assertEqual(len(events(self.read("seoul-soccer.ics"))), 1)
        self.assertEqual(self.meta["events"], 3)

    def test_ics_format(self):
        txt = self.read(f"{self.meta['gu']['강남구']}-tennis.ics")
        self.assertTrue(txt.startswith("BEGIN:VCALENDAR\r\n") and txt.endswith("END:VCALENDAR\r\n"))
        self.assertNotIn("\n", txt.replace("\r\n", ""), "줄끝은 CRLF만")
        for line in txt.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75, line)
        unfolded = txt.replace("\r\n ", "")
        self.assertIn("DTSTART;TZID=Asia/Seoul:20261125T090000", unfolded)
        self.assertIn("DTEND;TZID=Asia/Seoul:20261125T093000", unfolded)
        self.assertIn("TZID:Asia/Seoul", unfolded)
        self.assertIn("X-WR-CALNAME:동네코트 강남구 테니스 접수 시작", unfolded)
        self.assertIn("코트 1번\\, 주말\\; 오전", unfolded)                           # RFC 5545 이스케이프
        self.assertIn("UID:S1-rcpt@dongne-court", unfolded)
        self.assertIn("DTSTAMP:20261123T000000Z", unfolded)
        self.assertIn("TRIGGER:-PT30M", unfolded)

    def test_empty_calendar_is_valid(self):
        txt = self.read(f"{self.meta['gu']['도봉구']}.ics")
        self.assertIn("BEGIN:VCALENDAR", txt)
        self.assertIn("END:VCALENDAR", txt)
        self.assertEqual(events(txt), [])


class MidForecast(unittest.TestCase):
    def test_base_times(self):
        self.assertEqual(collect_weather.mid_base(datetime(2026, 11, 23, 9, 0, tzinfo=KST)).hour, 6)
        self.assertEqual(collect_weather.mid_base(datetime(2026, 11, 23, 19, 0, tzinfo=KST)).hour, 18)
        b = collect_weather.mid_base(datetime(2026, 11, 23, 5, 0, tzinfo=KST))
        self.assertEqual((b.day, b.hour), (22, 18))

    def test_parse_days(self):
        base = datetime(2026, 11, 23, 6, 0, tzinfo=KST)
        item = {"regId": "11B00000", "rnSt4Am": 20, "rnSt4Pm": 70, "wf4Am": "맑음", "wf4Pm": "흐리고 비",
                "rnSt5Am": "10", "rnSt5Pm": "30", "wf5Am": "구름많음", "wf5Pm": "구름많음",
                "rnSt8": 40, "wf8": "흐리고 비/눈", "rnSt9": -1, "wf9": ""}
        days = collect_weather.mid_days(item, base)
        self.assertEqual(sorted(days), ["2026-11-27", "2026-11-28", "2026-12-01"])
        self.assertEqual(days["2026-11-27"]["pop"], 70)
        self.assertEqual(days["2026-11-27"]["pty"], "비")
        self.assertEqual(days["2026-11-27"]["sky"], "흐림")
        self.assertEqual(days["2026-11-28"], {"pop": 30, "popAm": 10, "popPm": 30, "sky": "구름많음", "wf": "구름많음"})
        self.assertEqual(days["2026-12-01"]["pty"], "비/눈")

    def test_example_has_days(self):
        m = collect_weather.example_mid(NOW)
        self.assertEqual(m["reg"], "11B00000")
        self.assertGreaterEqual(len(m["days"]), 4)


if __name__ == "__main__":
    unittest.main()
