"""화면 점검용 스크린샷 (테스트 아님). web/dist 를 띄워 폭별·밝기별로 찍는다.
실행: python tests/ui_shots.py before|after [--dark]
결과: docs/ui/<label>/<폭>_<화면>.png
"""
import functools
import http.server
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "web" / "dist"
WIDTHS = [(375, 812, True), (768, 1024, True), (1280, 860, False)]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def states(url, out):
    """불러오는 중 · 오류 · 빈 목록 (375px)"""
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        ctx = br.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=2, is_mobile=True, has_touch=True,
                             locale="ko-KR", timezone_id="Asia/Seoul", service_workers="block")
        p = ctx.new_page()
        p.route("**/data/all.json", lambda r: None)          # 응답을 안 줘서 '불러오는 중'에 멈춤
        p.goto(url, wait_until="domcontentloaded")
        p.wait_for_selector("#loadState", timeout=5000)
        p.wait_for_timeout(500)
        p.screenshot(path=str(out / "375_8_loading.png"))
        p.close()
        p = ctx.new_page()
        p.route("**/data/all.json", lambda r: r.fulfill(status=503, body="x"))
        p.goto(url)
        p.wait_for_selector("[data-retry]", timeout=5000)
        p.screenshot(path=str(out / "375_9_error.png"))
        p.close()
        p = ctx.new_page()
        p.goto(url)
        p.wait_for_selector("#mapcount b", timeout=20000)
        p.click("#searchBtn")
        p.fill("#mapQ", "없는시설이름")
        p.click("#listBtn")
        p.wait_for_timeout(300)
        p.screenshot(path=str(out / "375_10_empty.png"))
        br.close()


def mvp(url, out):
    """MVP 새 기능 화면: 오늘 저녁·이번 주말 / 카드 공유 / 제보 / 구독 / 찜 묶음 — 375·768·1280 × 밝은·어두운"""
    import json
    data = json.loads((DIST / "data" / "all.json").read_text(encoding="utf-8"))
    favs = [f["id"] for f in data["facilities"] if f.get("ll") and f.get("rs") and f.get("gu") == "강남구"][:3]
    init = f"localStorage.setItem('dongnecourt.fav', {json.dumps(json.dumps(favs))})"
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for w, h, mob in WIDTHS:
            for scheme in ("light", "dark"):
                ctx = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if w < 800 else 1,
                                     is_mobile=mob and w < 700, has_touch=mob, locale="ko-KR", timezone_id="Asia/Seoul",
                                     color_scheme=scheme, service_workers="block")
                p = ctx.new_page()
                p.add_init_script(init)
                errs = []
                p.on("pageerror", lambda e: errs.append(str(e)))
                pre = f"{w}{'_dark' if scheme == 'dark' else ''}"
                sw = []
                p.goto(url)
                p.wait_for_selector("#mapcount b", timeout=20000)
                p.wait_for_timeout(1500)
                p.click("#condChips .chip[data-k=tonight]")
                p.wait_for_timeout(300)
                p.screenshot(path=str(out / f"{pre}_1_tonight.png"))
                p.click("#condChips .chip[data-k=weekend]")
                p.click("#listBtn")
                p.wait_for_timeout(300)
                p.screenshot(path=str(out / f"{pre}_2_weekend_list.png"))
                sw.append(p.evaluate("document.documentElement.scrollWidth"))
                p.locator("#mapList .row").first.click()
                p.wait_for_selector("#sheet.on .card")
                p.wait_for_timeout(400)
                p.screenshot(path=str(out / f"{pre}_3_card_share.png"))
                p.click("#sheet [data-report]")
                p.wait_for_timeout(300)
                p.screenshot(path=str(out / f"{pre}_4_report.png"))
                sw.append(p.evaluate("document.querySelector('#sheet').scrollWidth - document.querySelector('#sheet').clientWidth"))
                p.click("#sheetX")
                p.wait_for_timeout(300)
                p.click("nav.tabs button[data-tab=cal]")
                p.click("#calChips .chip[data-k=tennis]")
                p.select_option("#calGu", "강남구")
                p.wait_for_timeout(300)
                p.screenshot(path=str(out / f"{pre}_5_calendar.png"))
                sw.append(p.evaluate("document.documentElement.scrollWidth"))
                p.click("#calSubBox [data-sub]")
                p.wait_for_timeout(400)
                p.screenshot(path=str(out / f"{pre}_6_subscribe.png"))
                p.click("#sheetX")
                p.wait_for_timeout(300)
                p.click("nav.tabs button[data-tab=mine]")
                p.wait_for_timeout(300)
                p.screenshot(path=str(out / f"{pre}_7_mine_fav.png"))
                sw.append(p.evaluate("document.documentElement.scrollWidth"))
                print(pre, "넘침(페이지·시트·달력·내장소)", sw, "오류", errs)
                ctx.close()
        br.close()


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "after"
    if "--mvp" in sys.argv:
        out = ROOT / "docs" / "ui" / label
        out.mkdir(parents=True, exist_ok=True)
        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(DIST)))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        mvp(f"http://127.0.0.1:{httpd.server_address[1]}/", out)
        httpd.shutdown()
        return
    if "--states" in sys.argv:
        out = ROOT / "docs" / "ui" / label
        out.mkdir(parents=True, exist_ok=True)
        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(DIST)))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        states(f"http://127.0.0.1:{httpd.server_address[1]}/", out)
        httpd.shutdown()
        return
    dark = "--dark" in sys.argv
    only375 = "--375" in sys.argv
    out = ROOT / "docs" / "ui" / label
    out.mkdir(parents=True, exist_ok=True)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(DIST)))
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for w, h, mob in WIDTHS[:1] if only375 else WIDTHS:
            ctx = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if w < 800 else 1,
                                 is_mobile=mob, has_touch=mob, locale="ko-KR", timezone_id="Asia/Seoul",
                                 color_scheme="dark" if dark else "light", service_workers="block")
            p = ctx.new_page()
            errs = []
            p.on("pageerror", lambda e: errs.append(str(e)))
            pre = f"{w}{'_dark' if dark else ''}"
            p.goto(url)
            p.wait_for_selector("#mapcount b", timeout=20000)
            p.wait_for_timeout(1500)          # 지도 타일
            p.screenshot(path=str(out / f"{pre}_1_map.png"))
            p.click("#spChips .chip[data-k=basketball]")
            p.click("#listBtn")
            p.wait_for_timeout(300)
            p.screenshot(path=str(out / f"{pre}_2_list.png"))
            # 날씨가 붙은 실외 코트 카드
            rows = p.locator("#mapList .row")
            target = None
            for i in range(min(rows.count(), 60)):
                if "비 예보" in rows.nth(i).inner_text() or "실외" in rows.nth(i).inner_text():
                    target = rows.nth(i)
                    break
            (target or rows.first).click()
            p.wait_for_selector("#sheet.on .card", timeout=5000)
            p.wait_for_timeout(400)
            p.screenshot(path=str(out / f"{pre}_3_card.png"))
            p.evaluate("document.querySelector('#sheet').scrollTop = 9999")
            p.wait_for_timeout(200)
            p.screenshot(path=str(out / f"{pre}_4_card_bottom.png"))
            p.keyboard.press("Escape")
            p.wait_for_timeout(300)
            p.click("nav.tabs button[data-tab=cal]")
            p.wait_for_timeout(400)
            p.screenshot(path=str(out / f"{pre}_5_calendar.png"))
            p.click("nav.tabs button[data-tab=mine]")
            p.wait_for_timeout(300)
            p.screenshot(path=str(out / f"{pre}_6_mine.png"))
            p.click("nav.tabs button[data-tab=info]")
            p.wait_for_timeout(300)
            p.screenshot(path=str(out / f"{pre}_7_info.png"))
            sw = p.evaluate("document.documentElement.scrollWidth")
            print(pre, "scrollWidth", sw, "errors", errs)
            ctx.close()
        br.close()
    httpd.shutdown()


if __name__ == "__main__":
    main()
