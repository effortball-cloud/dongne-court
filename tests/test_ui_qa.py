"""11-24 검수에서 찾은 것을 다시 깨지지 않게 지키는 테스트 (Playwright, 375px).
- 목록을 연 뒤 뒤로가기 → 앱을 떠나지 않고 목록만 닫힌다
- 서랍을 위로 끌면 목록, 아래로 끌면 지도
- 같은 자리에 여러 시설이 있어도(최대 12곳) 가장 크게 확대하면 펼쳐져 하나씩 눌린다
- 목록을 보다 새로고침하면 목록 그대로
- 날씨·미세먼지가 통째로 없어도 오류 없이 열린다
- 검색 결과가 없으면 할 일(조건 지우기)이 있는 빈 화면
- 내 위치 버튼·지도 출처 글자가 서랍에 가리지 않는다
- 오프라인 캐시 목록이 지금 쓰는 글꼴과 같다(옛 노토 글꼴을 저장하지 않음)
- 데이터가 오기 전에도 지도가 먼저 뜨고 '불러오는 중'은 아래 서랍 자리에
실행: python -m unittest tests.test_ui_qa -v
"""
import functools
import http.server
import json
import re
import shutil
import subprocess
import sys
import threading
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "web" / "dist"

try:
    from playwright.sync_api import sync_playwright
except ImportError:          # pragma: no cover
    sync_playwright = None

DRAG = """(dy) => { const el = document.querySelector('.dhead'), r = el.getBoundingClientRect();
  const mk = y => new Touch({identifier: 1, target: el, clientX: r.left + 20, clientY: y});
  const t = (type, y) => el.dispatchEvent(new TouchEvent(type, {bubbles: true, cancelable: true,
    touches: type === 'touchend' ? [] : [mk(y)], changedTouches: [mk(y)]}));
  t('touchstart', r.top + 10); t('touchmove', r.top + 10 + dy / 2); t('touchmove', r.top + 10 + dy); t('touchend', r.top + 10 + dy); }"""
LIST_OPEN = "!document.querySelector('#mapList').hidden"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@unittest.skipUnless(sync_playwright and shutil.which("node"), "playwright 또는 node 없음")
class UiQA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (ROOT / "data" / "out" / "all.json").exists():
            subprocess.run([sys.executable, str(ROOT / "pipeline" / "build.py"), "--offline"], check=True, cwd=str(ROOT))
        subprocess.run(["node", str(ROOT / "web" / "build.mjs")], check=True, cwd=str(ROOT), capture_output=True)
        cls.data = json.loads((DIST / "data" / "all.json").read_text(encoding="utf-8"))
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

    def open(self, route=None, scheme="light", wait=True):
        self.ctx = self.browser.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=1, is_mobile=True, has_touch=True,
                                            locale="ko-KR", timezone_id="Asia/Seoul", color_scheme=scheme, service_workers="block")
        p = self.ctx.new_page()
        self.errors = []
        p.on("pageerror", lambda e: self.errors.append(str(e)))
        if route:
            p.route("**/data/all.json", route)
        p.goto(self.url)
        if wait:
            p.wait_for_selector("#mapcount b", timeout=20000)
            p.wait_for_timeout(300)
        return p

    def tearDown(self):
        if getattr(self, "ctx", None):
            self.ctx.close()

    def test_back_closes_list_not_app(self):
        p = self.open()
        p.click("#listBtn")
        self.assertTrue(p.evaluate(LIST_OPEN))
        p.go_back()
        p.wait_for_timeout(300)
        self.assertTrue(p.url.startswith(self.url), "뒤로가기로 앱을 떠나면 안 된다")
        self.assertFalse(p.evaluate(LIST_OPEN), "뒤로가기는 목록을 닫는다")
        self.assertEqual(p.evaluate("location.hash"), "#map")
        # 목록 → 카드 → 뒤로(카드만 닫힘) → 뒤로(목록 닫힘)
        p.click("#listBtn")
        p.locator("#mapList .row").first.click()
        p.wait_for_selector("#sheet.on .card")
        p.go_back(); p.wait_for_timeout(300)
        self.assertFalse(p.evaluate("document.querySelector('#sheet').classList.contains('on')"))
        self.assertTrue(p.evaluate(LIST_OPEN))
        p.go_back(); p.wait_for_timeout(300)
        self.assertFalse(p.evaluate(LIST_OPEN))
        self.assertTrue(p.url.startswith(self.url))
        self.assertEqual(self.errors, [])

    def test_drag_drawer(self):
        p = self.open()
        p.evaluate(DRAG, -150); p.wait_for_timeout(250)
        self.assertTrue(p.evaluate(LIST_OPEN), "위로 끌면 목록")
        p.evaluate(DRAG, 160); p.wait_for_timeout(250)
        self.assertFalse(p.evaluate(LIST_OPEN), "아래로 끌면 지도")
        p.evaluate(DRAG, -12); p.wait_for_timeout(250)
        self.assertFalse(p.evaluate(LIST_OPEN), "조금 움직인 건 무시")
        p.click(".dgrab")
        self.assertTrue(p.evaluate(LIST_OPEN), "손잡이를 누르면 목록")
        self.assertEqual(self.errors, [])

    def test_same_spot_pins_reachable(self):
        cc = Counter(tuple(f["ll"]) for f in self.data["facilities"] if f.get("ll"))
        (lat, lng), n = max(cc.items(), key=lambda kv: kv[1])
        self.assertGreater(n, 1)
        p = self.open()
        p.evaluate(f"window.__dc.map().setView([{lat}, {lng}], 19, {{animate: false}})")
        p.wait_for_timeout(500)
        # 그 자리에는 묶음 원 하나가 남아 있어야 하고(겹친 핀이 아니라), 누르면 펼쳐진다
        cl = p.evaluate(f"""(() => {{ const pt = window.__dc.map().latLngToContainerPoint([{lat}, {lng}]), m = document.querySelector('#map').getBoundingClientRect();
            const el = document.elementFromPoint(m.left + pt.x, m.top + pt.y); const c = el && el.closest('.cl'); return c ? +c.textContent : 0; }})()""")
        self.assertEqual(cl, n, "같은 자리 시설은 묶음 원 하나로")
        p.evaluate(f"""(() => {{ const pt = window.__dc.map().latLngToContainerPoint([{lat}, {lng}]), m = document.querySelector('#map').getBoundingClientRect();
            document.elementFromPoint(m.left + pt.x, m.top + pt.y).click(); }})()""")
        p.wait_for_timeout(700)
        pins = p.evaluate("[...document.querySelectorAll('.leaflet-marker-icon .pin')].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.top > 0 && r.bottom < innerHeight; }).length")
        self.assertGreaterEqual(pins, n, "펼치면 핀이 하나씩 보인다")
        p.locator(".leaflet-marker-icon .pin").first.click(force=True)
        p.wait_for_selector("#sheet.on .card .nm", timeout=5000)
        self.assertEqual(self.errors, [])

    def test_reload_keeps_list(self):
        p = self.open()
        p.click("#listBtn")
        p.reload()
        p.wait_for_selector("#mapcount b", timeout=20000)
        p.wait_for_timeout(300)
        self.assertTrue(p.evaluate(LIST_OPEN))
        self.assertEqual(self.errors, [])

    def test_no_weather_no_errors(self):
        d = dict(self.data, weather=None, air=None)
        p = self.open(lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(d)))
        self.assertTrue(p.evaluate("document.querySelector('#wxbar').hidden"))
        for k in ("tonight", "weekend"):
            p.click(f"#condChips .chip[data-k={k}]")
            self.assertRegex(p.inner_text("#mapcount b"), r"\d+곳")
        p.click("#listBtn")
        p.locator("#mapList .row").first.click()
        p.wait_for_selector("#sheet.on .card .nm")
        self.assertEqual(self.errors, [])

    def test_empty_search_has_next_step(self):
        p = self.open()
        p.fill("#mapQ", "없는이름쿼리")
        self.assertEqual(p.inner_text("#mapcount b"), "0곳")
        p.click("#listBtn")
        self.assertTrue(p.is_visible("#mapList .empty .eic"))
        p.click("#mapList .empty [data-reset]")
        p.wait_for_timeout(200)
        self.assertNotEqual(p.inner_text("#mapcount b"), "0곳")
        self.assertEqual(p.input_value("#mapQ"), "")

    def test_map_controls_clear_of_drawer(self):
        p = self.open()
        r = p.evaluate("""(() => { const b = s => document.querySelector(s).getBoundingClientRect();
          return {dr: b('#drawer').top, loc: b('#locBtn'), at: b('.leaflet-control-attribution')}; })()""")
        self.assertLessEqual(r["loc"]["bottom"], r["dr"] + 0.5, "내 위치 버튼이 서랍에 가림")
        self.assertLessEqual(r["at"]["bottom"], r["dr"] + 0.5, "지도 출처가 서랍에 가림")
        self.assertTrue(r["loc"]["bottom"] <= r["at"]["top"] or r["loc"]["right"] <= r["at"]["left"], "내 위치 버튼과 출처 글자가 겹침")

    def test_card_shows_status_line(self):
        p = self.open()
        fid = p.evaluate("""(() => { const f = window.__dc.F.find(f => (f.rs || []).some(s => window.__dc.stateOf(s) === 'open')); return f && f.id; })()""")
        self.assertTrue(fid)
        p.evaluate(f"document.querySelector('#listBtn').click()")
        p.evaluate(f"""(() => {{ const el = document.createElement('div'); el.dataset.open = {json.dumps(fid)}; document.body.appendChild(el); el.click(); el.remove(); }})()""")
        p.wait_for_selector("#sheet.on .card .keys")
        self.assertIn("지금 접수중", p.inner_text("#sheet .card .keys"))

    def test_offline_cache_uses_current_font(self):
        sw = (ROOT / "web" / "sw_offline_template.js").read_text(encoding="utf-8")
        html = (ROOT / "web" / "src" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("Noto", sw)
        for href in re.findall(r'<link rel="stylesheet" href="(https://[^"]+)"', html):
            self.assertIn(href, sw, f"오프라인 캐시에 없는 스타일: {href}")

    def test_map_shows_before_data(self):
        p = self.open(route=lambda r: None, wait=False)          # 데이터 응답을 안 줘서 '불러오는 중'에 멈춤
        p.wait_for_selector("#loadState", timeout=5000)
        p.wait_for_timeout(400)
        self.assertTrue(p.evaluate("!!document.querySelector('#map.leaflet-container')"), "데이터 전에 지도부터")
        top = p.evaluate("document.querySelector('#loadState').getBoundingClientRect().top")
        self.assertGreater(top, 812 / 2, "불러오는 중 표시는 화면 아래쪽 서랍 자리에")
        self.assertEqual(self.errors, [])
        try:
            p.unroute_all(behavior="ignoreErrors")        # 멈춰 둔 응답 정리
        except Exception:
            pass


if __name__ == "__main__":
    unittest.main()
