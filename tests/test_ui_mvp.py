"""MVP 새 기능 화면 테스트 (Playwright + Chromium).
- 오늘 저녁 / 이번 주말: 날씨·조명·실내외 조건대로 거르는지 (날씨는 테스트가 정한 값으로 바꿔 넣어 날짜와 상관없이 확인)
- 중기예보(서울 전체 예보)가 카드 날씨에 붙는지
- 접수일 구독 캘린더: 고른 구·종목의 .ics 주소, 그 파일이 실제로 열리고 그 조건의 일정만 있는지
- 공유 링크: 시설 카드 ?f= / 접수 달력 ?gu=&sp=#cal 로 다시 열기
- 제보: 무엇이 틀렸는지 고르기 → 미리 채운 폼 주소, 폼 주소가 없으면 보내기 잠김
- 찜한 곳 묶음: 지도에서 모아 보기, 접수일 한꺼번에 캘린더
- 새 화면도 가로 넘침 없음(375·768·1280, 밝은/어두운), 44px 터치
실행: python -m unittest tests.test_ui_mvp -v
"""
import copy
import functools
import http.server
import json
import re
import shutil
import subprocess
import sys
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "web" / "dist"
KST = timezone(timedelta(hours=9))

try:
    from playwright.sync_api import sync_playwright
except ImportError:          # pragma: no cover
    sync_playwright = None

TOUCH_AUDIT = """(() => {
  const sel = 'button, a.btn, select, input:not([type=file]):not([type=checkbox]):not([type=radio]), label.chk, .row, [role=button]:not(.leaflet-marker-icon)';
  const out = [];
  for (const e of document.querySelectorAll(sel)) {
    const r = e.getBoundingClientRect(); if (!r.width || !r.height) continue;
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    if (cy < 0 || cy > innerHeight || cx < 0 || cx > innerWidth) continue;
    const hit = document.elementFromPoint(cx, cy); if (!hit || !(hit === e || e.contains(hit))) continue;
    let h = r.height;
    if (e.classList.contains('chip')) { const up = document.elementFromPoint(cx, r.top - 2.5), dn = document.elementFromPoint(cx, r.bottom + 2.5); if (up === e && dn === e) h += 6; }
    if (h < 43.5 || r.width < 43.5) out.push((e.id || e.className || e.tagName) + ' ' + Math.round(r.width) + 'x' + Math.round(h));
  }
  return out; })()"""


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def kst_today():
    return datetime.now(KST).date()


def weekend_days():
    t = kst_today()
    js = (t.weekday() + 1) % 7          # 0 = 일요일 (자바스크립트 getUTCDay 와 같게)
    if js == 0:
        return [t.isoformat()]
    sat = t + timedelta(days=6 - js)
    return [sat.isoformat(), (sat + timedelta(days=1)).isoformat()]


is_in = lambda f: f.get("io") in ("in", "mixed")
late_open = lambda f: bool(re.search(r"~\s*(\d{1,2})", f.get("hrs") or "")) and (
    lambda h: h >= 20 or h <= 3)(int(re.search(r"~\s*(\d{1,2})", f["hrs"]).group(1)))


@unittest.skipUnless(sync_playwright and shutil.which("node"), "playwright 또는 node 없음")
class UiMvp(unittest.TestCase):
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

    # ── 도움 ──
    def open(self, data=None, w=375, h=812, scheme="light", touch=True, init=None, url=None):
        ctx = self.browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, is_mobile=touch and w < 700,
                                       has_touch=touch, locale="ko-KR", timezone_id="Asia/Seoul", color_scheme=scheme,
                                       service_workers="block", accept_downloads=True)
        self.addCleanup(ctx.close)
        p = ctx.new_page()
        errs = []
        p.on("pageerror", lambda e: errs.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(errs, [], "페이지 오류"))
        p.route(re.compile(r"https://tile\.openstreetmap\.org/.*"), lambda r: r.fulfill(status=204, body=""))
        if data is not None:
            body = json.dumps(data, ensure_ascii=False)
            p.route("**/data/all.json", lambda r: r.fulfill(status=200, body=body, content_type="application/json"))
        if init:
            p.add_init_script(init)
        p.goto(url or self.url)
        p.wait_for_selector("#mapcount b", state="attached", timeout=20000)
        return p

    def with_weather(self, days, mid=None):
        d = copy.deepcopy(self.data)
        for g in d["weather"]["grids"].values():
            for k in list(g["days"]):
                if k in days or (mid and k in mid):
                    del g["days"][k]
            g["days"].update(copy.deepcopy(days))
        if mid is not None:
            d["weather"]["mid"] = {"base": "2026-11-23T06:00", "reg": "11B00000", "mode": "online", "days": mid}
        else:
            d["weather"].pop("mid", None)
        return d

    def count(self, p):
        return int(re.match(r"([\d,]+)곳", p.inner_text("#mapcount b")).group(1).replace(",", ""))

    # ── 오늘 저녁 / 이번 주말 ──
    def test_when_filters(self):
        F = self.data["facilities"]
        grids = self.data["weather"]["grids"]
        has_grid = lambda f: f.get("wx") in grids
        RAIN = {"pop": 80, "pty": "비", "sky": "흐림", "tmn": 3, "tmx": 7}
        DRY = {"pop": 10, "pty": None, "sky": "맑음", "tmn": 1, "tmx": 9}
        wk = weekend_days()

        # 주말 이틀 모두 비 → 실내(·겸용)와 날씨 모르는 곳만
        p = self.open(self.with_weather({d: RAIN for d in wk}))
        p.click("#condChips .chip[data-k=weekend]")
        want = sum(1 for f in F if is_in(f) or not has_grid(f))
        self.assertEqual(self.count(p), want)
        self.assertIn("비나 눈 예보 없는", p.inner_text("#mapcount .wn"))
        # 오늘 저녁을 누르면 이번 주말은 꺼진다(하나만)
        p.click("#condChips .chip[data-k=tonight]")
        self.assertEqual(p.evaluate("[...document.querySelectorAll('#condChips .chip.on')].map(c => c.dataset.k)"), ["tonight"])

        # 오늘 맑음 → 조명·야간 이용 또는 늦게 닫는 실내
        p = self.open(self.with_weather({kst_today().isoformat(): DRY}))
        p.click("#condChips .chip[data-k=tonight]")
        lit = lambda f: bool(f.get("night")) or (is_in(f) and late_open(f))
        self.assertEqual(self.count(p), sum(1 for f in F if lit(f)))
        # 오늘 비 → 그중 실외는 빠진다
        p = self.open(self.with_weather({kst_today().isoformat(): RAIN}))
        p.click("#condChips .chip[data-k=tonight]")
        self.assertEqual(self.count(p), sum(1 for f in F if lit(f) and (is_in(f) or not has_grid(f))))

        # 주말 예보가 중기예보로만 있고 맑음 → 전부 통과, 목록 줄에 요일별 하늘, 카드에 '서울 전체 예보'
        p = self.open(self.with_weather({}, mid={d: {"pop": 10, "sky": "맑음"} for d in wk}))
        p.click("#condChips .chip[data-k=weekend]")
        self.assertEqual(self.count(p), sum(1 for f in F if f.get("sp")))
        p.click("#listBtn")
        out = next(i for i, f in enumerate(F) if f.get("io") == "out" and has_grid(f))
        row = p.locator(f"#mapList .row[data-open='{F[out]['id']}']")
        row.scroll_into_view_if_needed()
        self.assertIn("맑음", row.inner_text())
        row.click()
        p.wait_for_selector("#sheet.on .card")
        self.assertIn("서울 전체 예보", p.inner_text("#sheet .card"))

    # ── 말로 찾기 (받아쓰기는 가짜로 넣는다. 문장별 뜻풀이는 voice.test.mjs) ──
    FAKE_SR = """window.webkitSpeechRecognition = window.SpeechRecognition = class {
      start() { window.__rec = this; }
      stop() { this.onend(); }
      hear(...parts) { this.onresult({results: parts.map(t => [{transcript: t}])}); }
      fail(error) { this.onerror({error}); this.onend(); } }"""

    def say(self, p, *parts):
        p.click("#searchBtn")
        self.assertIn("rec", p.get_attribute("#searchBtn", "class"))
        p.evaluate("a => { __rec.hear(...a); __rec.stop(); }", list(parts))

    def test_say(self):
        F = self.data["facilities"]
        has_grid = lambda f: f.get("wx") in self.data["weather"]["grids"]
        lit = lambda f: bool(f.get("night")) or (is_in(f) and late_open(f))
        on = lambda p, box: p.evaluate(f"[...document.querySelectorAll('#{box} .chip.on')].map(c => c.dataset.k)")
        tmr = (kst_today() + timedelta(days=1)).isoformat()
        RAIN = {"pop": 80, "pty": "비", "sky": "흐림", "tmn": 3, "tmx": 7}
        p = self.open(self.with_weather({tmr: RAIN}), init=self.FAKE_SR)
        self.assertTrue(p.is_hidden("#condChips .chip[data-k=day]"))

        self.say(p, "내일 저녁", "성동구 농구장")
        ball = [f for f in F if "basketball" in f["sp"] and f.get("gu") == "성동구" and lit(f)]
        self.assertEqual(self.count(p), sum(1 for f in ball if is_in(f) or not has_grid(f)))
        self.assertEqual((on(p, "spChips"), on(p, "condChips"), p.input_value("#guSel")), (["basketball"], ["day"], "성동구"))
        self.assertIn("성동구에서", p.inner_text("#mapcount .cap"))
        self.assertEqual(p.locator("#mapcount .said").count(), 0)
        # 하루 칩을 끄면 칩도 사라진다
        p.click("#condChips .chip[data-k=day]")
        self.assertTrue(p.is_hidden("#condChips .chip[data-k=day]"))

        # 못 거른 말은 알려 주고, 장소는 검색어로
        self.say(p, "내일 아침 장충 테니스장")
        self.assertIn("‘아침’ 빼고", p.inner_text("#mapcount .said"))
        self.assertEqual((p.input_value("#mapQ"), p.input_value("#guSel")), ("장충", "all"))
        self.assertGreater(self.count(p), 0)
        self.assertIn("중 ‘장충’", p.inner_text("#mapcount .cap"))

        # 조건이 하나도 없으면 고른 것을 건드리지 않는다. 마이크를 막았을 때도
        p.click("#searchBtn")                       # 검색어 지우기
        before = p.inner_text("#mapcount")
        self.say(p, "안녕하세요")
        self.assertIn("조건을 못 찾았어요", p.inner_text("#toast"))
        p.click("#searchBtn"); p.evaluate("__rec.fail('not-allowed')")
        self.assertIn("허용", p.inner_text("#toast"))
        self.assertEqual(p.inner_text("#mapcount"), before)
        self.assertFalse(p.evaluate("document.querySelector('#mapQ').readOnly"))
        self.assertEqual(p.evaluate(TOUCH_AUDIT), [])

        # 받아쓰기가 없는 브라우저는 예전처럼 돋보기
        p = self.open(init="delete window.webkitSpeechRecognition; delete window.SpeechRecognition")
        self.assertEqual(p.get_attribute("#searchBtn", "aria-label"), "찾기")

    # ── 구독 캘린더 ──
    def test_subscribe_feed(self):
        p = self.open()
        p.click("nav.tabs button[data-tab=cal]")
        p.click("#calChips .chip[data-k=tennis]")
        p.select_option("#calGu", "강남구")
        p.click("#calSubBox [data-sub]")
        p.wait_for_selector("#sheet.on .sub")
        code = self.data["meta"]["feeds"]["gu"]["강남구"]
        hrefs = p.evaluate("[...document.querySelectorAll('#sheet-body a')].map(a => a.getAttribute('href'))")
        self.assertTrue(hrefs[0].startswith("webcal://") and hrefs[0].endswith(f"/data/ics/{code}-tennis.ics"), hrefs[0])
        self.assertIn("calendar.google.com/calendar/render?cid=webcal", hrefs[1])
        http_url = p.get_attribute("#sheet-body [data-copy]", "data-copy")
        txt = p.evaluate(f"fetch({json.dumps(http_url)}).then(r => r.text())")
        self.assertTrue(txt.startswith("BEGIN:VCALENDAR"))
        built = self.data["meta"]["built"]
        cut = (datetime.fromisoformat(built) - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M")
        want = sum(1 for f in self.data["facilities"] if f.get("gu") == "강남구" for s in f.get("rs") or []
                   if s.get("sp") == "tennis" and s.get("rb") and s["rb"] >= cut)
        self.assertEqual(txt.count("BEGIN:VEVENT"), min(want, 400))
        # 종목을 여러 개 고르면 '전체 종목' 안내
        p.click("#sheetX")
        p.click("#calChips .chip[data-k=baseball]")
        p.click("#calSubBox [data-sub]")
        self.assertIn("전체 종목으로 구독", p.inner_text("#sheet-body"))
        self.assertTrue(p.get_attribute("#sheet-body [data-copy]", "data-copy").endswith(f"/data/ics/{code}.ics"))

    # ── 공유 링크 ──
    def test_share_links(self):
        p = self.open(w=1280, h=860, touch=False)
        p.context.grant_permissions(["clipboard-read", "clipboard-write"])
        p.click("#listBtn")
        p.locator("#mapList .row").first.click()
        p.wait_for_selector("#sheet.on .card")
        name = p.inner_text("#sheet .card .nm").split("\n")[0]
        p.click("#sheet [data-share]")
        p.wait_for_timeout(200)
        link = p.evaluate("navigator.clipboard.readText()")
        self.assertIn("?f=", link)
        q = self.open(url=link, w=1280, h=860, touch=False)
        q.wait_for_selector("#sheet.on .card .nm", timeout=5000)
        self.assertEqual(q.inner_text("#sheet .card .nm").split("\n")[0], name)
        self.assertNotIn("?f=", q.url, "처리한 뒤 주소창의 ?f= 는 지운다")

        p.click("#sheetX")
        p.click("nav.tabs button[data-tab=cal]")
        p.click("#calChips .chip[data-k=badminton]")
        p.select_option("#calGu", "송파구")
        p.click("#calSubBox [data-share-cal]")
        p.wait_for_timeout(200)
        link = p.evaluate("navigator.clipboard.readText()")
        qs = parse_qs(urlparse(link).query)
        self.assertEqual((qs["gu"][0], qs["sp"][0]), ("송파구", "badminton"))
        self.assertTrue(link.endswith("#cal"))
        r = self.open(url=link, w=1280, h=860, touch=False)
        r.wait_for_selector("#p-cal.on")
        self.assertEqual(r.eval_on_selector("#calGu", "e => e.value"), "송파구")
        self.assertEqual(r.evaluate("[...document.querySelectorAll('#calChips .chip.on')].map(c => c.dataset.k)"), ["badminton"])

    # ── 제보 ──
    def test_report_flow(self):
        p = self.open()
        p.click("#listBtn")
        p.locator("#mapList .row").first.click()
        p.wait_for_selector("#sheet.on .card")
        fid = p.get_attribute("#sheet [data-report]", "data-report")
        p.click("#sheet [data-report]")
        p.wait_for_selector("#rpForm")
        self.assertEqual(p.locator("#rpForm input[name=rpK]").count(), 6)
        self.assertTrue(p.is_disabled("#rpForm [data-rp=send]"), "폼 주소가 없으면 보내기 잠김")
        self.assertEqual(p.evaluate(TOUCH_AUDIT), [], "제보 시트 44px")
        # 폼 주소가 있을 때: 미리 채운 주소로 새 창
        p.evaluate("""window.DC_CONFIG.REPORT_URL = 'https://docs.google.com/forms/d/e/x/viewform?usp=pp_url&entry.1={name}&entry.2={kind}&entry.3={memo}&entry.4={id}&entry.5={gu}';
                      window.__opened = []; window.open = u => { window.__opened.push(u); return null; }; 0;""")   # 끝이 함수면 evaluate 가 그 함수를 불러 버린다
        p.click("#sheetX")
        p.locator(f"#mapList .row[data-open='{fid}']").click()
        p.click("#sheet [data-report]")
        p.check("#rpForm input[value=court]")
        p.fill("#rpM", "조명이 9시에 꺼져요 & 골대 1개")
        p.click("#rpForm [data-rp=send]")
        opened = p.evaluate("window.__opened")
        self.assertEqual(len(opened), 1, opened)
        qs = parse_qs(urlparse(opened[0]).query)
        f = next(x for x in self.data["facilities"] if x["id"] == fid)
        self.assertEqual(qs["entry.1"][0], f["n"])
        self.assertEqual(qs["entry.2"][0], "골대·조명·바닥이 달라요")
        self.assertEqual(qs["entry.3"][0], "조명이 9시에 꺼져요 & 골대 1개")
        self.assertEqual(qs["entry.4"][0], fid)
        self.assertFalse(p.locator("#sheet.on").count(), "보낸 뒤 시트는 닫힘")
        # 정보 탭: 새 코트 알리기(고르는 칸 없이 이름·위치)
        p.click("nav.tabs button[data-tab=info]")
        p.click("#infoList summary:has-text('제보하기')")
        p.click("#infoList [data-report]")
        p.wait_for_selector("#rpForm")
        self.assertEqual(p.locator("#rpForm input[name=rpK]").count(), 0)
        p.fill("#rpM", "새 코트")
        p.click("#rpForm [data-rp=send]")
        self.assertIn("entry.2=" + "%EC%83%88%20%EC%BD%94%ED%8A%B8", p.evaluate("window.__opened")[-1])
        # 위험한 주소는 열지 않는다
        p.evaluate("window.DC_CONFIG.REPORT_URL = 'javascript:alert(1)//{name}'")
        p.click("#infoList [data-report]")
        p.click("#rpForm [data-rp=send]")
        self.assertEqual(len(p.evaluate("window.__opened")), 2)

    # ── 찜한 곳 묶음 ──
    def test_favorite_bundle(self):
        now = datetime.now(KST).strftime("%Y-%m-%dT%H:%M")
        soon = [f for f in self.data["facilities"] if f.get("ll") and any((s.get("rb") or "") > now for s in f.get("rs") or [])][:2]
        plain = next(f for f in self.data["facilities"] if f.get("ll") and not f.get("rs"))
        ids = [f["id"] for f in soon] + [plain["id"]]
        n_svc = sum(1 for f in soon for s in f["rs"] if (s.get("rb") or "") > now)
        p = self.open(init=f"localStorage.setItem('dongnecourt.fav', {json.dumps(json.dumps(ids))})")
        p.click("nav.tabs button[data-tab=mine]")
        self.assertIn(f"접수일 {n_svc}건", p.inner_text("#mineBox [data-ics-fav]"))
        self.assertEqual(p.evaluate(TOUCH_AUDIT), [], "내 장소 44px")
        with p.expect_download() as dl:
            p.click("#mineBox [data-ics-fav]")
        txt = Path(dl.value.path()).read_text(encoding="utf-8")
        self.assertEqual(txt.count("BEGIN:VEVENT"), min(n_svc, 50))
        self.assertIn("X-WR-CALNAME:동네코트 찜한 곳 접수", txt.replace("\r\n ", ""))
        p.click("#mineBox [data-fav-map]")
        p.wait_for_selector("#p-map.on")
        self.assertEqual(self.count(p), 3)
        self.assertEqual(p.evaluate("[...document.querySelectorAll('#condChips .chip.on')].map(c => c.dataset.k)"), ["fav"])

    # ── 새 화면 가로 넘침 (375·768·1280 × 밝은·어두운) ──
    def test_no_overflow_new_screens(self):
        for w, h in ((375, 812), (768, 1024), (1280, 860)):
            for scheme in ("light", "dark"):
                with self.subTest(w=w, scheme=scheme):
                    p = self.open(w=w, h=h, scheme=scheme, touch=w < 800)
                    p.click("#condChips .chip[data-k=weekend]")
                    self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"), w)
                    p.click("#listBtn")
                    p.locator("#mapList .row").first.click()
                    p.wait_for_selector("#sheet.on .card")
                    p.click("#sheet [data-report]")
                    p.wait_for_selector("#rpForm")
                    self.assertLessEqual(p.evaluate("document.querySelector('#sheet').scrollWidth - document.querySelector('#sheet').clientWidth"), 0)
                    p.click("#sheetX")
                    p.click("nav.tabs button[data-tab=cal]")
                    self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"), w)
                    p.click("#calSubBox [data-sub]")
                    p.wait_for_selector("#sheet.on .sub")
                    self.assertLessEqual(p.evaluate("document.querySelector('#sheet').scrollWidth - document.querySelector('#sheet').clientWidth"), 0)
                    if w == 375:
                        self.assertEqual(p.evaluate(TOUCH_AUDIT), [], "구독 시트 44px")
                    p.context.close()


if __name__ == "__main__":
    unittest.main()
