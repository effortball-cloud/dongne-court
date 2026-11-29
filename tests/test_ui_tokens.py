"""색 토큰 대비 검사 (WCAG 4.5:1). style.css 의 밝은/어두운 :root 토큰을 읽어 글자-바탕 짝을 잰다."""
import re
import unittest
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "web" / "src" / "style.css").read_text(encoding="utf-8")

# (글자, 바탕) — 화면에서 실제로 같이 쓰는 짝
PAIRS = [("tx", "bg"), ("tx", "card"), ("tx2", "bg"), ("tx2", "card"), ("tx2", "soft"), ("tx3", "bg"), ("tx3", "card"),
         ("tx3", "soft"), ("on-ac", "ac"), ("ac-tx", "card"), ("ac-tx", "bg"), ("ac-tx", "ac-bg"), ("ac-tx", "soft"),
         ("warn", "warn-bg"), ("warn", "soft"), ("warn", "card")]


def tokens(block):
    out = {}
    for k, v in re.findall(r"--([\w-]+):#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b", block):
        out[k] = "#" + (v if len(v) == 6 else "".join(c * 2 for c in v))
    return out


def lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ratio(a, b):
    la, lb = sorted([lum(a), lum(b)], reverse=True)
    return (la + 0.05) / (lb + 0.05)


class Contrast(unittest.TestCase):
    def test_light_and_dark(self):
        light = tokens(CSS.split("@media (prefers-color-scheme:dark)")[0])
        dark = dict(light, **tokens(CSS.split("@media (prefers-color-scheme:dark)")[1].split("}")[0]))
        for name, t in (("밝은", light), ("어두운", dark)):
            for fg, bg in PAIRS:
                with self.subTest(mode=name, fg=fg, bg=bg):
                    r = ratio(t[fg], t[bg])
                    self.assertGreaterEqual(r, 4.5, f"{name} 모드 --{fg} on --{bg} = {r:.2f}")


if __name__ == "__main__":
    unittest.main()
