"""시설 매칭 테스트 — 좌표 100m + 이름 유사도, 검토 목록, 사람이 적은 Y/N 반영.
실행: python -m unittest discover -s tests -v
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from common import haversine_m  # noqa: E402
from match import (dedupe_masters, group_reservations, load_overrides, match, name_sim,  # noqa: E402
                   review_row, write_review)

BASE = (37.556947, 127.021820)      # 응봉공원 예약 좌표 (raw_samples)


def off(ll, north_m=0.0, east_m=0.0):
    """ll 에서 북쪽·동쪽으로 몇 m 옮긴 좌표"""
    import math
    return [ll[0] + north_m / 111320.0, ll[1] + east_m / (111320.0 * math.cos(math.radians(ll[0])))]


def row(i, place, ll, area="성동구", name=None, cls="테니스장"):
    return {"id": f"S{i:03d}", "place": place, "area": area, "ll": list(ll) if ll else None,
            "name": name or place, "cls": cls, "sp": "tennis"}


def master(i, name, ll, addr="", sp="tennis", src="kspo_faci", gu="성동구"):
    return {"id": f"k_{i:03d}", "name": name, "ll": list(ll) if ll else None, "addr": addr, "sp": sp, "src": src, "gu": gu}


class NameSim(unittest.TestCase):
    def test_same_core_name(self):
        self.assertEqual(name_sim("응봉공원", "응봉근린공원 테니스장"), 1.0)
        self.assertEqual(name_sim("뚝섬한강공원", "뚝섬한강공원 농구장"), 1.0)

    def test_containment(self):
        self.assertGreaterEqual(name_sim("보라매공원 관리사무소.", "보라매 인조잔디구장"), 0.6)

    def test_different(self):
        self.assertLess(name_sim("응봉공원", "금호 배수지 운동장"), 0.3)
        self.assertLess(name_sim("광나루한강공원", "잠실종합운동장"), 0.6)

    def test_empty(self):
        self.assertEqual(name_sim("", "응봉공원"), 0.0)


class Grouping(unittest.TestCase):
    def test_same_parent_near_is_one(self):
        rows = [row(1, "뚝섬한강공원>농구장 1", (37.5277, 127.07697)),
                row(2, "뚝섬한강공원>농구장 2", (37.5276, 127.07713)),
                row(3, "뚝섬한강공원>배드민턴장 1", (37.52782, 127.07734))]
        g = group_reservations(rows)
        self.assertEqual(len(g), 1)
        self.assertEqual(g[0]["name"], "뚝섬한강공원")
        self.assertEqual(g[0]["subs"], ["농구장 1", "농구장 2", "배드민턴장 1"])

    def test_same_parent_far_is_two(self):
        rows = [row(1, "한강공원>A", BASE), row(2, "한강공원>B", off(BASE, 1500))]
        g = group_reservations(rows)
        self.assertEqual(len(g), 2)
        self.assertNotEqual(g[0]["id"], g[1]["id"])

    def test_no_coord_joins_first(self):
        rows = [row(1, "응봉공원", BASE), row(2, "응봉공원", None)]
        g = group_reservations(rows)
        self.assertEqual(len(g), 1)
        self.assertEqual(len(g[0]["rows"]), 2)

    def test_stable_id(self):
        rows = [row(1, "응봉공원", BASE)]
        self.assertEqual(group_reservations(rows)[0]["id"], group_reservations(list(rows))[0]["id"])


class Matching(unittest.TestCase):
    def setUp(self):
        self.facs = group_reservations([row(1, "응봉공원", BASE)])

    def test_auto_within_100m_similar(self):
        m = master(1, "응봉근린공원 테니스장", off(BASE, 30, 20))
        self.assertLess(haversine_m(BASE, m["ll"]), 100)
        links, review, st = match([m], self.facs)
        self.assertEqual(links, {"k_001": self.facs[0]["key"]})
        self.assertEqual(review, [])
        self.assertEqual(st["auto"], 1)

    def test_near_but_different_name_stays_alone(self):
        m = master(2, "금호 배수지 운동장", off(BASE, 40, 40))
        links, review, st = match([m], self.facs)
        self.assertEqual(links, {})
        self.assertEqual(st["alone"], 1)

    def test_near_half_similar_goes_to_review(self):
        m = master(3, "대현산 배수지공원", off(BASE, 50))      # 같은 곳의 다른 이름일 수 있음 → 사람이 확인
        self.assertTrue(0.3 <= name_sim(m["name"], "응봉공원") < 0.6)
        links, review, st = match([m], self.facs)
        self.assertEqual(links, {})
        self.assertEqual(len(review), 1)
        self.assertEqual(review[0]["판단"], "이름 다름")
        self.assertEqual(st["review"], 1)

    def test_far_but_same_name_goes_to_review(self):
        m = master(4, "응봉공원 테니스장", off(BASE, 0, 250))   # 200m 넘으면 이름이 같아도 사람이 확인
        links, review, st = match([m], self.facs)
        self.assertEqual(links, {})
        self.assertEqual(review[0]["판단"], "100m 밖")
        self.assertEqual(st["review"], 1)

    def test_too_far_ignored(self):
        m = master(5, "응봉공원 테니스장", off(BASE, 500))
        links, review, st = match([m], self.facs)
        self.assertEqual((links, review), ({}, []))

    def test_two_similar_candidates_go_to_review(self):
        facs = group_reservations([row(1, "중앙공원>테니스장", BASE, area="A구"),
                                   row(2, "중앙공원>테니스장", off(BASE, 0, 60), area="B구")])
        self.assertEqual(len(facs), 2)
        m = master(6, "중앙공원 테니스장", off(BASE, 0, 30))
        links, review, st = match([m], facs)
        self.assertEqual(links, {})
        self.assertEqual({r["판단"] for r in review}, {"후보 여럿"})
        self.assertEqual(len(review), 2)

    def test_no_coords(self):
        links, review, st = match([master(7, "응봉공원", None)], self.facs)
        self.assertEqual(links, {})
        self.assertEqual(st["alone"], 1)


class RealDataRules(unittest.TestCase):
    """2026-11-23 실데이터로 보고 넣은 규칙"""

    def test_different_sport_not_merged(self):
        # 장충리틀야구장 ↔ 장충테니스장: 핵심 이름은 같지만 종목이 달라 다른 시설
        facs = group_reservations([row(1, "장충테니스장", BASE)])
        m = master(1, "장충리틀야구장", off(BASE, 40), sp="baseball")
        links, review, st = match([m], facs)
        self.assertEqual(links, {})

    def test_same_name_within_200m_auto(self):
        # 가좌테니스장 105m, 서울숲 테니스장 139m 같이 이름이 같으면 데이터 사이 좌표 차이로 본다
        facs = group_reservations([row(1, "가좌테니스장", BASE)])
        m = master(1, "가좌테니스장", off(BASE, 150))
        links, review, st = match([m], facs)
        self.assertIn("k_001", links)

    def test_closer_candidate_wins(self):
        # 망원동테니스장: 11m 앞 '망원나들목 테니스장'(0.75)이 200m 떨어진 '망원한강테니스장'(0.8)보다 먼저
        facs = group_reservations([row(1, "망원나들목 테니스장", off(BASE, 10), area="마포구"),
                                   row(2, "망원한강테니스장", off(BASE, 0, 200), area="마포구")])
        m = master(1, "망원동테니스장", BASE)
        links, review, st = match([m], facs)
        near = next(f for f in facs if f["name"] == "망원나들목 테니스장")
        self.assertEqual(links.get("k_001"), near["key"])

    def test_dedupe_masters(self):
        a = master(1, "강남구민체육관", BASE, sp="etc")
        b = master(2, "강남구민체육관", off(BASE, 20), sp="badminton", src="kspo_badminton")
        b["hours"] = "월~금 06:00~22:00"
        c = master(3, "온조대왕문화체육관", None, gu="강동구")
        d = master(4, "온조대왕문화체육관", None, gu="강동구")
        e = master(5, "온조대왕문화체육관", None, gu="송파구")        # 구가 다르면 따로
        kept, n = dedupe_masters([a, b, c, d, e])
        self.assertEqual(n, 2)
        self.assertEqual([k["id"] for k in kept], ["k_001", "k_003", "k_005"])
        self.assertEqual(kept[0]["hours"], "월~금 06:00~22:00")       # 빈 칸만 채움
        self.assertEqual(kept[0]["src2"], ["kspo_badminton"])


class Overrides(unittest.TestCase):
    def test_review_csv_roundtrip(self):
        facs = group_reservations([row(1, "응봉공원", BASE)])
        far = master(1, "응봉공원 테니스장", off(BASE, 0, 250))       # 검토 목록에 오르는 것
        auto = master(2, "응봉근린공원 테니스장", off(BASE, 20))       # 자동으로 묶이는 것
        links, review, _ = match([far, auto], facs)
        self.assertNotIn("k_001", links)
        self.assertIn("k_002", links)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "match_review.csv"
            rows = review + [review_row(auto, (1.0, 20.0, facs[0]), "자동", "")]
            for r in rows:
                r["확인"] = "Y" if r["master_id"] == "k_001" else "N"     # 사람이 적은 판단
            write_review(p, rows)
            ov = load_overrides(p)
            self.assertEqual(ov[("k_001", facs[0]["key"])], True)
            self.assertEqual(ov[("k_002", facs[0]["key"])], False)
            links2, review2, st2 = match([far, auto], facs, ov)
            self.assertIn("k_001", links2)                 # Y → 묶임
            self.assertNotIn("k_002", links2)              # N → 자동이어도 안 묶임
            self.assertEqual(st2["confirmed"], 1)
            self.assertEqual(st2["rejected"], 1)
            # 다시 써도 사람이 적은 값이 남는다
            write_review(p, review2)
            self.assertEqual(load_overrides(p), ov)

    def test_csv_opens_in_excel(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.csv"
            write_review(p, [])
            self.assertTrue(p.read_bytes().startswith(b"\xef\xbb\xbf"))     # BOM → 엑셀 한글 OK


if __name__ == "__main__":
    unittest.main()
