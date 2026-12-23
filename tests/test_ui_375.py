"""폰 폭 375px 화면 테스트 (Playwright + Chromium).
- 가로 스크롤·위쪽 버튼 겹침·글자 잘림 없음
- 종목 칩 → 목록 → 시설 카드까지 끊김 없음
- 접수 달력 → .ics 내려받기 (시간대 Asia/Seoul)
- 비행기 모드(오프라인)에서 다시 열어도 목록·카드·접수 달력이 열림
실행: python -m unittest tests.test_ui_375 -v   (먼저 python pipeline/build.py --offline)
스크린샷: tests/out/*.png
"""
import functools
import http.server
import shutil
import subprocess
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "web" / "dist"
SHOTS = ROOT / "tests" / "out"

try:
    from playwright.sync_api import sync_playwright
except ImportError:          # pragma: no cover
    sync_playwright = None


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@unittest.skipUnless(sync_playwright and shutil.which("node"), "playwright 또는 node 없음")
class Ui375(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (ROOT / "data" / "out" / "all.json").exists():
            subprocess.run([sys.executable, str(ROOT / "pipeline" / "build.py"), "--offline"], check=True, cwd=str(ROOT))
        subprocess.run(["node", str(ROOT / "web" / "build.mjs")], check=True, cwd=str(ROOT), capture_output=True)
        SHOTS.mkdir(parents=True, exist_ok=True)
        cls.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(DIST)))
        cls.url = f"http://127.0.0.1:{cls.httpd.server_address[1]}/"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.httpd.shutdown()

    def setUp(self):
        self.ctx = self.browser.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=2,
                                            is_mobile=True, has_touch=True, locale="ko-KR",
                                            timezone_id="Asia/Seoul", accept_downloads=True)
        self.page = self.ctx.new_page()
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.goto(self.url)
        self.page.wait_for_selector("#mapcount b", timeout=20000)

    def tearDown(self):
        self.ctx.close()

    def shot(self, name):
        self.page.screenshot(path=str(SHOTS / f"{name}.png"))

    def test_layout_no_overflow_or_clipping(self):
        p = self.page
        self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"), 375)
        # 지도 위 버튼(검색칸·구·내 위치·서랍의 내 주변·목록)이 화면 안에 있고 서로 안 겹친다
        boxes = p.evaluate("""['.sbox','#guSel','#locBtn','#nearBtn','#listBtn'].map(s => {
            const r = document.querySelector(s).getBoundingClientRect(); return [s, r.left, r.right, r.top, r.bottom]; })""")
        for s, l, r, t, b in boxes:
            self.assertGreaterEqual(l, 0, s)
            self.assertLessEqual(r, 375, s)
        for i, (s1, l1, r1, t1, b1) in enumerate(boxes):
            for s2, l2, r2, t2, b2 in boxes[i + 1:]:
                overlap = min(r1, r2) - max(l1, l2) > 0.5 and min(b1, b2) - max(t1, t2) > 0.5
                self.assertFalse(overlap, f"{s1} 와 {s2} 겹침")
        clipped = p.evaluate("""[...document.querySelectorAll('nav.tabs button span, .pbtn, .chip, .notice')]
            .filter(e => e.offsetParent && e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflow !== 'visible')
            .map(e => e.textContent.trim())""")
        self.assertEqual(clipped, [])
        self.assertEqual(self.errors, [])
        self.shot("01_map_375")

    def test_touch_targets_44(self):
        """누르는 것은 모두 44px 이상 (칩은 겉모습 38px + 위아래 3px 누르는 영역 — 그 자리를 눌러도 칩이 잡히는지 확인)."""
        # 지도 핀은 지도 내용이라 빼고(같은 시설을 목록 줄로도 누를 수 있음), 다른 것에 가려 지금 못 누르는 것도 뺀다
        audit = """(() => {
          const sel = 'button, a.btn, select, input:not([type=file]):not([type=checkbox]), .row, [role=button]:not(.leaflet-marker-icon), .leaflet-bar a';
          const out = [];
          for (const e of document.querySelectorAll(sel)) {
            const r = e.getBoundingClientRect(); if (!r.width || !r.height) continue;
            const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
            if (cy < 0 || cy > innerHeight || cx < 0 || cx > innerWidth) continue;
            const hit = document.elementFromPoint(cx, cy); if (!hit || !(hit === e || e.contains(hit))) continue;
            let h = r.height;
            if (e.classList.contains('chip')) {
              const up = document.elementFromPoint(cx, r.top - 2.5), dn = document.elementFromPoint(cx, r.bottom + 2.5);
              if (up === e && dn === e) h += 6;
            }
            if (h < 43.5 || r.width < 43.5) out.push((e.id || e.className || e.tagName) + ' ' + Math.round(r.width) + 'x' + Math.round(h));
          }
          return out; })()"""
        p = self.page
        self.assertEqual(p.evaluate(audit), [], "지도 첫 화면")
        p.click("#listBtn")
        p.wait_for_timeout(200)
        self.assertEqual(p.evaluate(audit), [], "목록")
        p.locator("#mapList .row").first.click()
        p.wait_for_selector("#sheet.on .card", timeout=5000)
        p.wait_for_timeout(300)
        self.assertEqual(p.evaluate(audit), [], "시설 카드")
        p.click("#sheetX")
        p.click("nav.tabs button[data-tab=cal]")
        p.wait_for_selector("#calList .crow", timeout=5000)
        self.assertEqual(p.evaluate(audit), [], "접수 달력")

    def test_filter_to_card(self):
        p = self.page
        p.click("#spChips .chip[data-k=basketball]")
        self.assertIn("농구", p.inner_text("#mapcount"))
        p.click("#listBtn")
        rows = p.locator("#mapList .row")
        self.assertGreater(rows.count(), 0)
        self.shot("02_list_basketball")
        rows.first.click()
        p.wait_for_selector("#sheet.on .card .nm", timeout=5000)
        p.wait_for_timeout(300)
        self.assertTrue(p.inner_text("#sheet .card .nm").strip())
        # 카드 안 버튼이 화면 밖으로 안 나감
        overflow = p.evaluate("""[...document.querySelectorAll('#sheet .btn')].filter(b => b.getBoundingClientRect().right > 376).length""")
        self.assertEqual(overflow, 0)
        self.shot("03_card")
        self.assertEqual(self.errors, [])

    def test_calendar_and_ics(self):
        p = self.page
        p.click("nav.tabs button[data-tab=cal]")
        p.wait_for_selector("#calList .crow", timeout=5000)
        self.assertGreater(p.locator("#calList .crow").count(), 0)
        self.shot("04_calendar")
        with p.expect_download() as dl:
            p.locator("#calList [data-ics]").first.click()
        txt = Path(dl.value.path()).read_text(encoding="utf-8")
        self.assertIn("BEGIN:VCALENDAR", txt)
        self.assertIn("DTSTART;TZID=Asia/Seoul:", txt)
        self.assertIn("TZID:Asia/Seoul", txt)
        # 시설 카드에서도 캘린더 버튼이 보임
        p.locator("#calList [data-open] .f").first.click()          # 줄 가운데는 묶은 예약을 펼치는 단추라 이름을 누른다
        p.wait_for_selector("#sheet.on [data-ics]", timeout=5000)
        self.assertEqual(self.errors, [])

    def test_offline_reopen(self):
        p = self.page
        p.evaluate("navigator.serviceWorker.ready.then(() => true)")
        p.reload()
        p.wait_for_function("navigator.serviceWorker.controller !== null", timeout=15000)
        p.wait_for_timeout(800)          # 설치 때 저장하는 것들이 끝나도록
        self.ctx.set_offline(True)
        p.reload()
        p.wait_for_selector("#mapcount b", timeout=15000)
        self.assertIn("곳", p.inner_text("#mapcount"))
        p.click("#listBtn")
        p.locator("#mapList .row").first.click()
        p.wait_for_selector("#sheet.on .card .nm", timeout=5000)
        p.wait_for_timeout(300)
        self.shot("05_offline_card")
        p.click("#sheetX")
        p.click("nav.tabs button[data-tab=cal]")
        p.wait_for_selector("#calList .crow", timeout=5000)
        self.assertTrue(p.evaluate("!!window.L"), "오프라인에서도 지도 라이브러리가 저장본으로 열려야 함")
        self.shot("06_offline_calendar")
        self.ctx.set_offline(False)


if __name__ == "__main__":
    unittest.main()
