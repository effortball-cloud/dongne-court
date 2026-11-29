"""web/icon_src/icon.svg → web/pwa/icon-192.png · icon-512.png · apple-touch-icon.png (Playwright로 찍는다)
실행: python web/icon_src/make_icons.py"""
from pathlib import Path
from playwright.sync_api import sync_playwright
HERE = Path(__file__).resolve().parent
svg = (HERE / "icon.svg").read_text(encoding="utf-8")
with sync_playwright() as pw:
    br = pw.chromium.launch()
    for name, px in [("icon-512.png", 512), ("icon-192.png", 192), ("apple-touch-icon.png", 180)]:
        p = br.new_page(viewport={"width": px, "height": px})
        p.set_content(f'<html><body style="margin:0">{svg.replace("<svg ", f"<svg width=\"{px}\" height=\"{px}\" ", 1)}</body></html>')
        p.screenshot(path=str(HERE.parent / "pwa" / name), clip={"x": 0, "y": 0, "width": px, "height": px})
        p.close()
    br.close()
print("ok")
