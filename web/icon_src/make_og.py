"""web/icon_src/og.html(+icon.svg) → web/pwa/og.png (링크 공유 미리보기 1200×630)
실행: python web/icon_src/make_og.py"""
from pathlib import Path
from playwright.sync_api import sync_playwright
HERE = Path(__file__).resolve().parent
svg = (HERE / "icon.svg").read_text(encoding="utf-8")
with sync_playwright() as pw:
    br = pw.chromium.launch()
    p = br.new_page(viewport={"width": 1200, "height": 630})
    p.set_content((HERE / "og.html").read_text(encoding="utf-8").replace("__ICON__", svg))
    p.wait_for_load_state("networkidle")
    p.evaluate("document.fonts.ready")
    p.screenshot(path=str(HERE.parent / "pwa" / "og.png"))
    br.close()
print("ok")
