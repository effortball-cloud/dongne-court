"""빌드 결과(data/out/all.json) 검사.

오류(배포 막음): 필수 값 없음, id 중복, 예약 링크가 http(s) 주소가 아님, 실데이터인데 예시 데이터가 섞임, 파일이 너무 큼.
경고(검토 목록): 좌표 없음, 서울 밖 좌표, 한강 물 위로 보이는 좌표(대략 검사), 같은 이름 시설 50m 안 중복,
               접수 시작이 마감보다 늦음, 데이터가 36시간 넘게 갱신 안 됨.
결과: 화면 출력 + data/cache/check_report.md
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CACHE, OUT, haversine_m, in_seoul_bbox, log, read_json
from match import norm_name

MAX_BYTES = 5 * 1024 * 1024
OK_URL = re.compile(r"^https?://")
GOV_URL = re.compile(r"^https?://[^/]+\.(go\.kr|or\.kr|seoul\.kr)(/|$)")
STATES = {"soon", "open", "full", "closed", "paused", "info"}

# 한강 가운데 선(다리 가운데 지점을 이은 대략 선, 행주대교~광진교). 이 선 120m 안이면 '물 위 좌표' 경고.
HAN_RIVER = [
    (37.5955, 126.8095), (37.5845, 126.8265), (37.5735, 126.8618), (37.5610, 126.8770), (37.5531, 126.8913),
    (37.5435, 126.9025), (37.5385, 126.9238), (37.5335, 126.9355), (37.5270, 126.9455), (37.5175, 126.9585),
    (37.5110, 126.9805), (37.5140, 126.9960), (37.5270, 127.0125), (37.5345, 127.0200), (37.5370, 127.0350),
    (37.5320, 127.0575), (37.5265, 127.0675), (37.5240, 127.0930), (37.5335, 127.1050), (37.5420, 127.1120),
    (37.5450, 127.1150),
]
RIVER_M = 120.0


def dist_to_segment_m(p, a, b) -> float:
    # 작은 범위라 위경도를 평면(m)으로 펴서 계산
    import math
    k = 111320.0
    cx = math.cos(math.radians(p[0]))
    ax, ay = (a[1] - p[1]) * k * cx, (a[0] - p[0]) * k
    bx, by = (b[1] - p[1]) * k * cx, (b[0] - p[0]) * k
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
    return math.hypot(ax + t * dx, ay + t * dy)


def on_han_river(ll) -> bool:
    return any(dist_to_segment_m(ll, HAN_RIVER[i], HAN_RIVER[i + 1]) <= RIVER_M for i in range(len(HAN_RIVER) - 1))


def run(path: Path = OUT / "all.json"):
    errors, warns = [], []
    if not path.exists():
        return ["all.json 없음 — build.py를 먼저 실행"], []
    size = path.stat().st_size
    if size > MAX_BYTES:
        errors.append(f"all.json {size / 1024 / 1024:.1f}MB — 5MB 넘음(구별 파일로 나눠 읽기 검토)")
    d = read_json(path, {}) or {}
    meta, facs = d.get("meta") or {}, d.get("facilities") or []
    if not facs:
        errors.append("시설이 0곳")
    ids = {}
    for f in facs:
        if not f.get("id") or not f.get("n"):
            errors.append(f"id/이름 없음: {f.get('id')} {f.get('n')}")
        ids[f.get("id")] = ids.get(f.get("id"), 0) + 1
        if f.get("ex") and not meta.get("offline"):
            errors.append(f"실데이터 빌드에 예시 데이터가 섞임: {f.get('n')}")
        ll = f.get("ll")
        if not ll:
            warns.append(f"좌표 없음(목록에만 보임): {f.get('n')} [{f.get('gu') or f.get('area') or '?'}]")
        else:
            if not in_seoul_bbox(ll):
                warns.append(f"서울 밖 좌표: {f.get('n')} {ll} [{f.get('area') or f.get('gu') or '?'}]")
            if on_han_river(ll):
                warns.append(f"한강 물 위로 보이는 좌표(확인): {f.get('n')} {ll}")
        for s in f.get("rs", []):
            if s.get("url") and not OK_URL.match(s["url"]):
                errors.append(f"예약 링크 이상: {f.get('n')} / {s.get('n')} → {s['url'][:60]}")
            elif s.get("url") and not GOV_URL.match(s["url"]):
                warns.append(f"예약 링크가 공공기관 주소가 아님(확인): {f.get('n')} → {s['url'][:60]}")
            if s.get("st") not in STATES:
                errors.append(f"상태 값 이상: {s.get('id')} {s.get('st')}")
            if s.get("rb") and s.get("re") and s["rb"] > s["re"]:
                warns.append(f"접수 시작이 마감보다 늦음: {f.get('n')} / {s.get('n')} {s['rb']} > {s['re']}")
    for i, c in ids.items():
        if c > 1:
            errors.append(f"id 중복 {c}번: {i}")
    # 같은 이름 50m 안 중복
    with_ll = [f for f in facs if f.get("ll")]
    for i, a in enumerate(with_ll):
        for b in with_ll[i + 1:]:
            if norm_name(a["n"]) == norm_name(b["n"]) and haversine_m(a["ll"], b["ll"]) <= 50:
                warns.append(f"중복 의심(같은 이름 50m 안): {a['n']} ({a['id']} / {b['id']})")
    for k, v in (meta.get("stale") or {}).items():
        if v:
            warns.append(f"원천 데이터 갱신 실패 또는 36시간 넘음: {k} (화면에 '점검 중' 표시)")
    return errors, warns


def main(argv=None) -> int:
    errors, warns = run()
    lines = ["# 데이터 검사 결과", "", f"- 오류 {len(errors)}건 · 경고 {len(warns)}건", ""]
    if errors:
        lines += ["## 오류", *[f"- {e}" for e in errors], ""]
    if warns:
        lines += ["## 경고", *[f"- {w}" for w in warns], ""]
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / "check_report.md").write_text("\n".join(lines), encoding="utf-8")
    log(f"[검사] 오류 {len(errors)} · 경고 {len(warns)} → data/cache/check_report.md")
    for e in errors[:20]:
        log("  ✗ " + e)
    for w in warns[:12]:
        log("  · " + w)
    if len(warns) > 12:
        log(f"  · …경고 {len(warns) - 12}건 더 (보고서 참고)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
