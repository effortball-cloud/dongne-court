"""데스크톱 폭(1280px) 화면 테스트 (Playwright + Chromium).
- 시설 카드 패널을 연 상태에서도 지도 확대·축소 버튼이 보이고, 44px 이상이고, 패널과 안 겹치고, 실제로 눌린다
- 패널을 닫으면 버튼이 원래 자리(지도 오른쪽 아래)로 돌아간다
밝은·어두운 모드 둘 다 본다. 실행: python -m unittest tests.test_ui_desktop -v
"""
import functools
import http.server
import re
import shutil
import subprocess
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "web" / "dist"

try:
    from playwright.sync_api import sync_playwright
except ImportError:          # pragma: no cover
    sync_playwright = None

ZOOM_BOX = """(() => {
  const out = {};
  for (const s of ['.leaflet-control-zoom-in', '.leaflet-control-zoom-out']) {
    const e = document.querySelector(s), r = e.getBoundingClientRect();
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    out[s] = {l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height, hit: !!hit && (hit === e || e.contains(hit))};
  }
  const sh = document.querySelector('#sheet').getBoundingClientRect(), m = document.querySelector('#map').getBoundingClientRect();
  out.sheet = {l: sh.left, on: document.querySelector('#sheet').classList.contains('on')};
  out.map = {r: m.right};
  return out; })()"""
TILE_Z = """Math.max(0, ...[...document.querySelectorAll('img.leaflet-tile')]
  .map(i => +((i.getAttribute('src') || '').match(/\\/(\\d+)\\/\\d+\\/\\d+\\.png/) || [0, 0])[1]))"""


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@unittest.skipUnless(sync_playwright and shutil.which("node"), "playwright 또는 node 없음")
class UiDesktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (ROOT / "data" / "out" / "all.json").exists():
            subprocess.run([sys.executable, str(ROOT / "pipeline" / "build.py"), "--offline"], check=True, cwd=str(ROOT))
        subprocess.run(["node", str(ROOT / "web" / "build.mjs")], check=True, cwd=str(ROOT), capture_output=True)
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

    def test_zoom_reachable_with_card_panel(self):
        for scheme in ("light", "dark"):
            with self.subTest(mode=scheme):
                ctx = self.browser.new_context(viewport={"width": 1280, "height": 860}, locale="ko-KR", timezone_id="Asia/Seoul",
                                               color_scheme=scheme, service_workers="block")
                try:
                    p = ctx.new_page()
                    errors = []
                    p.on("pageerror", lambda e: errors.append(str(e)))
                    # 지도 그림 요청은 바깥으로 안 보냄(주소의 확대 단계만 본다)
                    p.route(re.compile(r"https://tile\.openstreetmap\.org/.*"), lambda r: r.fulfill(status=204, body=""))
                    p.goto(self.url)
                    p.wait_for_selector("#mapcount b", timeout=20000)
                    closed = p.evaluate(ZOOM_BOX)["map"]["r"] - p.evaluate(ZOOM_BOX)[".leaflet-control-zoom-in"]["r"]

                    p.click("#listBtn")
                    p.locator("#mapList .row").first.click()
                    p.wait_for_selector("#sheet.on .card", timeout=5000)
                    p.wait_for_timeout(450)          # 패널·버튼이 미끄러져 들어오는 시간
                    box = p.evaluate(ZOOM_BOX)
                    self.assertTrue(box["sheet"]["on"])
                    for s in (".leaflet-control-zoom-in", ".leaflet-control-zoom-out"):
                        b = box[s]
                        self.assertGreaterEqual(b["w"], 43.5, s)
                        self.assertGreaterEqual(b["h"], 43.5, s)
                        self.assertLessEqual(b["r"], box["sheet"]["l"], f"{s} 가 카드 패널 밑에 깔림")
                        self.assertTrue(0 <= b["l"] and b["b"] <= 860, f"{s} 가 화면 밖")
                        self.assertTrue(b["hit"], f"{s} 위를 다른 것이 덮고 있음")

                    z0 = p.evaluate(TILE_Z)
                    p.click(".leaflet-control-zoom-in")
                    p.wait_for_timeout(600)
                    self.assertGreater(p.evaluate(TILE_Z), z0, "확대 버튼을 눌러도 지도가 안 커짐")
                    self.assertEqual(p.locator("#sheet.on").count(), 1, "확대 버튼을 누르니 카드가 닫힘")

                    p.click("#sheetX")
                    p.wait_for_timeout(450)
                    after = p.evaluate(ZOOM_BOX)
                    self.assertAlmostEqual(after["map"]["r"] - after[".leaflet-control-zoom-in"]["r"], closed, delta=1,
                                           msg="패널을 닫으면 버튼이 원래 자리로 돌아와야 함")
                    self.assertEqual(errors, [])
                finally:
                    ctx.close()


if __name__ == "__main__":
    unittest.main()
