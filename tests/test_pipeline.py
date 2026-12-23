"""파이프라인 테스트 — 기상청 격자, 예약 상태, 종목 판단, 이용료 발췌, 좌표 정리, 키 없이 전체 빌드.
실행: python -m unittest discover -s tests -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
from collect_facilities import seoul_ll  # noqa: E402
from collect_reservations import clean_text, fee_note  # noqa: E402
from geocode import clean_addr  # noqa: E402
import build  # noqa: E402
import collect_weather  # noqa: E402
from collect_weather import summarize  # noqa: E402
from common import KST, kma_grid, reservation_state, redact, sport_of_reservation, to_ll  # noqa: E402

T = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=KST)  # noqa: E731


class Grid(unittest.TestCase):
    def test_seoul_city_hall(self):
        self.assertEqual(kma_grid(37.5665, 126.9780), (60, 127))      # 기상청 가이드의 서울(중구) 격자

    def test_neighbours_share_grid(self):
        self.assertEqual(kma_grid(37.5569, 127.0218), kma_grid(37.5572, 127.0224))


class Weather(unittest.TestCase):
    def items(self, day, pops, pty=None):
        out = []
        for h, p in pops.items():
            out.append({"fcstDate": day, "fcstTime": f"{h:02d}00", "category": "POP", "fcstValue": str(p)})
            out.append({"fcstDate": day, "fcstTime": f"{h:02d}00", "category": "TMP", "fcstValue": str(h % 10)})
            if pty:
                out.append({"fcstDate": day, "fcstTime": f"{h:02d}00", "category": "PTY", "fcstValue": pty})
        return out

    def test_peak_hour_earliest_and_rain(self):
        it = self.items("20261123", {h: (60 if h >= 15 else 0) for h in range(24)}, pty="1")
        d = summarize(it)["2026-11-23"]
        self.assertEqual((d["pop"], d["popH"], d["pty"]), (60, 15, "비"))
        self.assertEqual((d["tmn"], d["tmx"]), (0, 9))

    def test_partial_last_day_dropped(self):
        it = self.items("20261127", {0: 0, 1: 0, 2: 0})          # 예보 끝날: 새벽 몇 시간만
        self.assertEqual(summarize(it), {})


class State(unittest.TestCase):
    rb, re_ = T("2026-11-23 11:00"), T("2026-11-25 18:00")

    def test_before_open(self):
        self.assertEqual(reservation_state("안내중", self.rb, self.re_, T("2026-11-22 23:00")), "soon")

    def test_open(self):
        self.assertEqual(reservation_state("접수중", self.rb, self.re_, T("2026-11-24 09:00")), "open")

    def test_full_in_window(self):
        self.assertEqual(reservation_state("예약마감", self.rb, self.re_, T("2026-11-24 09:00")), "full")

    def test_after_close(self):
        self.assertEqual(reservation_state("접수중", self.rb, self.re_, T("2026-11-26 09:00")), "closed")

    def test_paused(self):
        self.assertEqual(reservation_state("예약일시중지", self.rb, self.re_, T("2026-11-24 09:00")), "paused")

    def test_unknown_text(self):
        self.assertEqual(reservation_state("안내중", self.rb, self.re_, T("2026-11-24 09:00")), "info")


class Sport(unittest.TestCase):
    def test_classes(self):
        self.assertEqual(sport_of_reservation("농구장", ""), "basketball")
        self.assertEqual(sport_of_reservation("풋살장", ""), "soccer")
        self.assertEqual(sport_of_reservation("체육관", "서울교육문화센터 실내체육관(농구장)"), "basketball")
        self.assertEqual(sport_of_reservation("족구장", "족구장"), "etc")
        self.assertEqual(sport_of_reservation("배구장", "배구장1"), "etc")       # '배구'는 야구가 아니다


class Parse(unittest.TestCase):
    def test_fee_note_skips_body_text(self):
        dtl = ("1. 시설이용료 납부는 각 관리기관에서 규정에 준 합니다.\r\n3. 상세내역\r\n■ 이용료(시간당 이용가능)\r\n"
               "- 평일 : 1시간 4,000원\r\n- 주말, 공휴일 : 1시간 5,200원\r\n- 예약 횟수제한 1회\r\n\r\n■ 유의사항\r\n- 양도 금지")
        self.assertEqual(fee_note(dtl), "평일 : 1시간 4,000원 / 주말, 공휴일 : 1시간 5,200원")

    def test_fee_note_none(self):
        self.assertIsNone(fee_note("시설이용료 납부는 각 관리기관 규정에 따릅니다."))

    def test_to_ll(self):
        self.assertEqual(to_ll("37.55", "127.02"), (37.55, 127.02))
        self.assertEqual(to_ll("127.02", "37.55"), (37.55, 127.02))         # 뒤바뀐 좌표
        self.assertIsNone(to_ll("", "37.5"))
        self.assertIsNone(to_ll("0", "0"))

    def test_clean_text_entities(self):
        self.assertEqual(clean_text("12월 토middot;일middot;공휴일(야간)"), "12월 토·일·공휴일(야간)")
        self.assertEqual(clean_text("A&amp;B  C"), "A&B C")
        self.assertEqual(clean_text("수영장 lt;안내gt;"), "수영장 <안내>")

    def test_placeholder_coords_dropped(self):
        self.assertIsNone(seoul_ll("36.497877", "127.265434"))      # 실데이터의 세종 대체 좌표
        self.assertEqual(seoul_ll("37.5569", "127.0218"), (37.5569, 127.0218))

    def test_clean_addr(self):
        self.assertEqual(clean_addr("서울특별시 구로구 서울특별시 구로구 구로동 642-71"), [("parcel", "서울특별시 구로구 구로동 642-71")])
        self.assertEqual(clean_addr("서울특별시 마포구 동교로1길 45 (망원동) 망원나들목 공영주차장B동 옆")[0],
                         ("road", "서울특별시 마포구 동교로1길 45"))
        self.assertEqual(clean_addr("장안동 356", "동대문구"), [("parcel", "서울특별시 동대문구 장안동 356")])
        self.assertEqual(clean_addr("서울시 종로구 종로 69(종로2가)")[0], ("road", "서울특별시 종로구 종로 69"))

    def test_redact_keys(self):
        self.assertNotIn("SECRET", redact("http://openapi.seoul.go.kr:8088/SECRET/json/X/1/5/"))
        self.assertNotIn("SECRET", redact("https://apis.data.go.kr/x?serviceKey=SECRET&a=1"))


class Fresh(unittest.TestCase):
    """'원천 점검 중' 띠와 날씨 물러서기 (2026-12-24: 주 1회 시설 목록에 36시간 기준을 써서 매주 거짓 띠가 떴다)"""
    now = datetime(2026, 12, 24, 5, 0)

    def test_weekly_facilities_not_stale_midweek(self):
        self.assertFalse(build.is_stale("facilities", True, datetime(2026, 12, 21, 7, 42), self.now))
        self.assertTrue(build.is_stale("facilities", True, datetime(2026, 12, 14, 7, 42), self.now))

    def test_daily_sources(self):
        self.assertFalse(build.is_stale("reservations", False, datetime(2026, 12, 23, 18, 0), self.now))   # 한 번 실패는 봐준다
        self.assertTrue(build.is_stale("weather", True, datetime(2026, 12, 22, 5, 0), self.now))
        self.assertTrue(build.is_stale("air", False, None, self.now))

    def test_weather_steps_back(self):
        got = [b.strftime("%d %H") for b in collect_weather.base_candidates(datetime(2026, 12, 24, 2, 20))]
        self.assertEqual(got, ["24 02", "23 23", "23 20"])


class OfflineBuild(unittest.TestCase):
    """키 없이 python pipeline/build.py --offline 이 끝까지 돌고 화면용 JSON이 맞는 모양인지"""

    @classmethod
    def setUpClass(cls):
        # 실데이터(data/)를 덮어쓰지 않게 임시 폴더에 빌드
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        env = {k: v for k, v in os.environ.items() if k not in ("SEOUL_API_KEY", "DATA_GO_KR_KEY")}
        env["DC_DATA_DIR"] = str(cls.out)
        env["DC_NOW"] = "2026-11-22T18:00"        # 예시 자료(raw_samples)를 받은 날. 오늘로 두면 접수일이 지나 구독 일정이 0건이 된다
        cls.r = subprocess.run([sys.executable, str(ROOT / "pipeline" / "build.py"), "--offline"],
                               capture_output=True, env=env, cwd=str(ROOT))
        cls.d = json.loads((cls.out / "out" / "all.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_exit_ok(self):
        self.assertEqual(self.r.returncode, 0, self.r.stdout.decode("utf-8", "replace")[-800:])

    def test_shape(self):
        d = self.d
        self.assertTrue(d["meta"]["offline"])
        self.assertGreater(len(d["facilities"]), 20)
        self.assertEqual(set(d["sports"]), {"basketball", "baseball", "soccer", "tennis", "badminton", "etc"})
        with_ll = [f for f in d["facilities"] if f.get("ll")]
        self.assertGreater(len(with_ll), 20)
        self.assertTrue(any(f.get("rs") for f in d["facilities"]))
        self.assertTrue(any(f.get("cur") for f in d["facilities"]))
        self.assertTrue(all(f.get("wx") in d["weather"]["grids"] for f in with_ll))

    def test_no_secrets_in_output(self):
        txt = (self.out / "out" / "all.json").read_text(encoding="utf-8")
        self.assertNotIn("serviceKey", txt)
        self.assertNotIn(":8088/", txt)

    def test_review_csv(self):
        self.assertTrue((self.out / "match_review.csv").exists())

    def test_feeds_and_mid_weather(self):
        """MVP: 구독 캘린더 파일과 중기예보(오프라인 예시)가 빌드 결과에 들어간다"""
        fd = self.d["meta"]["feeds"]
        self.assertEqual(fd["dir"], "ics/")
        self.assertEqual(len(fd["gu"]), 25)
        self.assertTrue((self.out / "out" / "ics" / "seoul.ics").exists())
        self.assertTrue((self.out / "out" / "ics" / (fd["gu"]["강남구"] + "-tennis.ics")).exists())
        self.assertGreater(fd["events"], 0)
        mid = self.d["weather"].get("mid") or {}
        self.assertEqual(mid.get("mode"), "offline-example")
        self.assertTrue(mid.get("days"))


if __name__ == "__main__":
    unittest.main()
