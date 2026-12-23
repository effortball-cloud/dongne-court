"""시설 마스터 + 예약 + 내가 확인한 정보(curated) + 날씨 → 화면이 읽는 JSON.

  python pipeline/build.py --offline   # 키 없이: 수집(오프라인 예시) + 빌드 + 검사
  python pipeline/build.py --collect   # 수집(키 있는 것만 실데이터로, 키 없는 것은 건너뜀) + 빌드 + 검사
  python pipeline/build.py             # data/cache 에 이미 있는 것으로 빌드 + 검사 (GitHub Actions에서 수집 뒤 실행)

결과: data/out/all.json (화면용 전체) · data/out/meta.json · data/out/gu/NN.json (구별) · curated/match_review.csv
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_data
import collect_facilities
import collect_reservations
import collect_weather
import ics_feed
import geocode
from common import (CACHE, CURATED, EXAMPLE, OUT, REVIEW_CSV, SEOUL_GU, SPORTS, STATE_LABEL, env_key, fmt_dt, gu_from_text,
                    haversine_m,
                    in_seoul_bbox, kma_grid, log, now_kst, parse_dt, read_json, reservation_state, short_hash,
                    sport_from_text, to_ll, write_json)
from match import dedupe_masters, group_reservations, load_overrides, match, name_sim, write_review

INDOOR_CLASS = {"체육관", "수영장", "탁구장"}
OUTDOOR_CLASS = {"농구장", "야구장", "축구장", "풋살장", "테니스장", "족구장", "배구장", "다목적경기장", "운동장", "파크골프장",
                 "배드민턴장"}
CITY_HALL = (37.5665, 126.978)   # 지도 첫 화면 날씨 한 줄 기준

SOURCES = [
    {"k": "reservations", "n": "서울시 체육시설 공공서비스예약 정보", "by": "서울 열린데이터광장 (OA-2266)",
     "url": "https://data.seoul.go.kr/dataList/OA-2266/S/1/datasetView.do", "lic": "공공누리 제1유형(출처표시)"},
    {"k": "facilities", "n": "전국체육시설 정보 · 전국 배드민턴 시설 현황", "by": "서울올림픽기념국민체육진흥공단 (공공데이터포털 15113986 · 15161298)",
     "url": "https://www.data.go.kr/data/15113986/openapi.do", "lic": "이용허락범위 제한 없음(공공데이터포털 표기)"},
    {"k": "weather", "n": "단기예보", "by": "기상청 (공공데이터포털 15084084)",
     "url": "https://www.data.go.kr/data/15084084/openapi.do", "lic": "공공누리 제1유형(출처표시)"},
    {"k": "air", "n": "서울시 실시간 대기환경 정보", "by": "서울 열린데이터광장",
     "url": "https://data.seoul.go.kr/", "lic": "공공누리 제1유형(출처표시)"},
]


def short_svc_name(name: str, parent: str) -> str:
    n = re.sub(r"^\s*\d{4}년\s*", "", name or "").strip()
    if parent:
        n = re.sub(r"\s*[-–]\s*" + re.escape(parent) + r"\s*$", "", n)
    return n.strip(" -") or name


def svc_record(r: dict, parent: str, now) -> dict:
    det = read_json(CACHE / "detail" / f"{r['id']}.json", {}) or {}
    st = reservation_state(r.get("stTxt"), parse_dt(r.get("rb")), parse_dt(r.get("re")), now)
    rec = {"id": r["id"], "n": short_svc_name(r.get("name"), parent), "sp": r["sp"], "cls": r.get("cls"),
           "st": st, "stTxt": r.get("stTxt"), "rb": r.get("rb"), "re": r.get("re"), "useB": r.get("useB"),
           "useE": r.get("useE"), "pay": r.get("pay"), "url": r.get("url"), "tgt": r.get("tgt"),
           "vmin": r.get("vmin"), "vmax": r.get("vmax"), "fee": r.get("fee"), "cancel": r.get("cancel"),
           "sel": det.get("sel"), "how": det.get("how"), "unit": det.get("unit"), "rolling": det.get("rolling")}
    return {k: v for k, v in rec.items() if v not in (None, "", [])}


def row_io(r: dict, parent: str):
    """서비스 한 건의 실내/실외. (값, 추정인지)"""
    t = " ".join([r.get("name") or "", r.get("place") or ""])
    if "실내" in t or "체육관" in t:
        return "in", False
    if "실외" in t or "야외" in t:
        return "out", False
    if r.get("cls") in INDOOR_CLASS:
        return "in", True
    if r.get("cls") in OUTDOOR_CLASS and re.search(r"공원|한강|유원지|운동장|물재생|야구|축구|풋살", t + parent):
        return "out", True
    return None, False


def guess_io(fac_rows: list, parent: str):
    vals = [row_io(r, parent) for r in fac_rows]
    kinds = {v for v, _ in vals if v}
    if not kinds:
        return None, False
    if len(kinds) > 1:
        return "mixed", any(g for _, g in vals)
    return kinds.pop(), all(g for v, g in vals if v)


def fee_kind(pays: list):
    pays = [p for p in pays if p]
    if not pays:
        return None
    free = [p for p in pays if p.startswith("무료")]
    return "free" if len(free) == len(pays) else ("mixed" if free else "paid")


def load_curated(include_example: bool) -> list:
    items = []
    for f, ex in ((CURATED / "curated.json", False), (EXAMPLE / "curated_example.json", True)):
        if ex and not include_example:
            continue
        for c in (read_json(f, []) or []):
            if isinstance(c, dict) and c.get("n"):
                c = dict(c)
                c["example"] = ex or bool(c.get("example"))
                items.append(c)
    return items


# 자료마다 받는 주기가 다르다: 시설 목록은 매주 월요일, 나머지는 하루 두 번
STALE_AFTER = {"facilities": timedelta(days=9)}


def is_stale(kind: str, ok, last, now) -> bool:
    """'원천 점검 중' 띠를 띄울지. 한 번 실패해도 마지막 성공이 기준 안이면 띄우지 않는다."""
    if last is None:
        return not ok
    return now - last > STALE_AFTER.get(kind, timedelta(hours=36))


def build(include_example: bool) -> dict:
    now = now_kst()
    res = read_json(CACHE / "reservations.json", {}) or {}
    fac = read_json(CACHE / "facilities.json", {}) or {}
    wx = read_json(CACHE / "weather.json", {}) or {}
    status = read_json(CACHE / "status.json", {}) or {}

    res_facs = group_reservations(res.get("rows", []))
    masters, n_dup = dedupe_masters(fac.get("rows", []))
    # 좌표 없는 시설은 매칭 전에 브이월드로 위치를 찾는다 → 새로 위치가 생긴 것끼리도 합치고 예약과 묶을 수 있게
    vkey = None if include_example else env_key("VWORLD_KEY")
    geo_st = {}
    if vkey:
        geo_st["master"] = geocode.fill(masters, vkey, name="name", addr="addr", gu="gu")
        masters, n_dup2 = dedupe_masters(masters)
        n_dup += n_dup2
        for f in res_facs:
            if not f.get("ll"):
                dets = [read_json(CACHE / "detail" / f"{r['id']}.json", {}) or {} for r in f["rows"]]
                f["ad"] = next((d["addr"] for d in dets if d.get("addr")), None)
                f["gu"] = f["area"] if f["area"] in SEOUL_GU else None
        geo_st["reservation"] = geocode.fill(res_facs, vkey, name="name", addr="ad", gu="gu")
        for f in res_facs:
            if f.get("ll") and not f.get("lls"):
                f["lls"] = [f["ll"]]
        log(f"[위치] 시설 마스터 {geo_st['master']} · 예약 시설 {geo_st['reservation']}")
    review_path = REVIEW_CSV
    links, review, mstats = match(masters, res_facs, load_overrides(review_path))
    write_review(review_path, review)

    by_key = {f["key"]: f for f in res_facs}
    absorbed = {}
    for mid, key in links.items():
        absorbed.setdefault(key, []).append(mid)
    mby = {m["id"]: m for m in masters}

    out = []
    # 1) 예약 시설 (+ 묶인 마스터)
    for f in res_facs:
        rows = f["rows"]
        ms = [mby[i] for i in absorbed.get(f["key"], [])]
        io, io_guess = next(((m["io"], False) for m in ms if m.get("io")), (None, False))
        if not io:
            io, io_guess = guess_io(rows, f["name"])
        dets = [read_json(CACHE / "detail" / f"{r['id']}.json", {}) or {} for r in rows]
        addr = next((m["addr"] for m in ms if m.get("addr")), None) or next((d["addr"] for d in dets if d.get("addr")), None)
        gu = f["area"] if f["area"] in SEOUL_GU else (gu_from_text(addr) or next((m.get("gu") for m in ms if m.get("gu") in SEOUL_GU), None))
        vmins = sorted(r["vmin"] for r in rows if r.get("vmin"))
        vmaxs = sorted(r["vmax"] for r in rows if r.get("vmax"))
        svcs = sorted((svc_record(r, f["name"], now) for r in rows), key=lambda s: (s.get("rb") or "", s["n"]))
        rec = {
            "id": f["id"], "n": f["name"], "subs": f["subs"][:12], "gu": gu, "area": None if gu else (f["area"] or None),
            "ad": addr or f.get("ad"), "ll": f["ll"], "llSrc": f.get("llSrc"),
            "sp": sorted({r["sp"] for r in rows} | {m["sp"] for m in ms}, key=list(SPORTS).index),
            "io": io, "ioG": io_guess or None,
            "fee": fee_kind([r.get("pay") for r in rows]),
            "night": any((r.get("vmax") or "") >= "20:00" or "야간" in (r.get("name") or "") for r in rows) or None,
            "hrs": next((m["hours"] for m in ms if m.get("hours")), None) or (f"{vmins[0]}~{vmaxs[-1]}" if vmins and vmaxs else None),
            "closed": next((m["closed"] for m in ms if m.get("closed")), None),
            "feeTxt": next((m["fee"] for m in ms if m.get("fee")), None),
            "tel": next((r["tel"] for r in rows if r.get("tel")), None) or next((m["tel"] for m in ms if m.get("tel")), None),
            "org": next((d["org"] for d in dets if d.get("org")), None),
            "home": next((m["home"] for m in ms if m.get("home")), None),
            "src": ["seoul_yeyak"] + sorted({x for m in ms for x in [m["src"], *m.get("src2", [])]}),
            "ex": any(m.get("example") for m in ms) or None,
            "rs": svcs,
        }
        out.append(rec)
    # 2) 예약과 안 묶인 마스터 → 자기 시설
    for m in masters:
        if m["id"] in links:
            continue
        out.append({
            "id": m["id"], "n": m["name"], "subs": [], "gu": m.get("gu") if m.get("gu") in SEOUL_GU else gu_from_text(m.get("addr")),
            "ad": m.get("addr"), "ll": m.get("ll"), "llSrc": m.get("llSrc"), "sp": [m["sp"]], "io": m.get("io"), "typ": m.get("type"),
            "hrs": m.get("hours"), "closed": m.get("closed"), "feeTxt": m.get("fee"), "courts": m.get("courts"),
            "tel": m.get("tel"), "home": m.get("home"), "src": sorted({m["src"], *m.get("src2", [])}), "ex": m.get("example") or None, "rs": [],
        })
    # 3) 내가 직접 확인한 정보: 기존 시설 위에 덮거나(50m 안 + 이름 비슷 / id 지정) 새 시설(무료 코트)로
    for c in load_curated(include_example):
        ll = to_ll(*(c.get("ll") or [None, None]))
        cur = {k: c.get(k) for k in ("hoops", "light", "lightTo", "floor", "wc", "park", "free", "note", "checked", "photos")
               if c.get(k) not in (None, "", [])}
        target = next((o for o in out if c.get("id") and o["id"] == c["id"]), None)
        if not target and ll:
            near = [(haversine_m(ll, o["ll"]), o) for o in out if o.get("ll")]
            near = [(d, o) for d, o in near if d <= 50 and name_sim(c["n"], o["n"]) >= 0.6]
            target = min(near, key=lambda x: x[0])[1] if near else None
        sp = [s for s in (c.get("sp") or []) if s in SPORTS] or [sport_from_text(c["n"]) or "etc"]
        if target:
            target["cur"] = cur
            target["sp"] = sorted(set(target["sp"]) | set(sp), key=list(SPORTS).index)
            if c.get("example"):
                target["ex"] = True
            continue
        out.append({
            "id": c.get("id") or "c_" + short_hash(c["n"], ll), "n": c["n"], "subs": [], "gu": c.get("gu") or gu_from_text(c.get("ad")),
            "ad": c.get("ad"), "ll": list(ll) if ll else None, "sp": sp, "io": c.get("io") or "out",
            "fee": "free" if c.get("free", True) else None, "night": True if c.get("light") else None,
            "hrs": c.get("hrs"), "src": ["curated"], "ex": True if c.get("example") else None, "rs": [], "cur": cur,
        })
    # 4) 남은 것(직접 확인한 코트 등)도 한 번 더
    if vkey:
        geo_st["rest"] = geocode.fill(out, vkey)
    # 마무리: 날씨 격자·정리
    for o in out:
        if o.get("ll"):
            o["wx"] = "%d_%d" % kma_grid(*o["ll"])
            if not in_seoul_bbox(o["ll"]) and not o.get("gu"):
                o["area"] = o.get("area") or "서울 밖"
        if o.get("cur", {}).get("light"):
            o["night"] = True
        if o.get("cur", {}).get("free") is True:
            o["fee"] = "free"
    out = [{k: v for k, v in o.items() if v not in (None, "", [], {})} for o in out]
    out.sort(key=lambda o: (o.get("gu") or "힣", o["n"]))

    used = {o["wx"] for o in out if o.get("wx")}
    grids = {k: v for k, v in (wx.get("grids") or {}).items() if k in used}
    city = "%d_%d" % kma_grid(*CITY_HALL)
    modes = {"reservations": res.get("mode"), "facilities": fac.get("mode"), "weather": wx.get("mode"),
             "air": (wx.get("air") or {}).get("mode")}
    offline = any(m and m.startswith("offline") for m in modes.values())
    stale = {}
    for k, st in status.items():
        last = parse_dt(st.get("last_ok"))
        stale[k] = is_stale(k, st.get("ok"), last, now)
    counts_sp = {k: sum(1 for o in out if k in o.get("sp", [])) for k in SPORTS}
    meta = {
        "built": fmt_dt(now), "offline": offline, "modes": modes, "stale": stale,
        "src_time": {"reservations": res.get("fetched"), "facilities": fac.get("fetched"),
                     "weather": wx.get("base"), "air": (wx.get("air") or {}).get("time")},
        "sources": SOURCES, "states": STATE_LABEL,
        "counts": {"facilities": len(out), "services": sum(len(o.get("rs", [])) for o in out),
                   "reservations_reported": res.get("total_reported"), "by_sport": counts_sp,
                   "match": mstats, "review_rows": len(review), "master_dups_merged": n_dup, "geocode": geo_st or None},
        "city_wx": city if city in (wx.get("grids") or {}) else (next(iter(grids), None)),
        "gu_files": {g: f"gu/{i + 1:02d}.json" for i, g in enumerate(SEOUL_GU)},
    }
    # 접수 시작 구독 캘린더(.ics) — 구·종목별 정적 파일
    meta["feeds"] = ics_feed.write_feeds(out, SPORTS, SEOUL_GU, now, OUT / "ics")
    city_grid = (wx.get("grids") or {}).get(city)
    if city_grid and city not in grids:
        grids[city] = city_grid
    all_ = {"meta": meta, "sports": SPORTS, "facilities": out,
            "weather": {"base": wx.get("base"), "mode": wx.get("mode"), "grids": grids,
                        **({"mid": wx["mid"]} if (wx.get("mid") or {}).get("days") else {})},
            "air": wx.get("air") or {}}
    write_json(OUT / "all.json", all_, compact=True)
    write_json(OUT / "meta.json", meta)
    # 알림 Worker(live/)가 예약 서비스 → 시설 카드를 잇는 표
    write_json(OUT / "svcmap.json", {"svc": {s["id"]: o["id"] for o in out for s in o.get("rs", [])},
                                     "names": {o["id"]: o["n"] for o in out if o.get("rs")}}, compact=True)
    for g, fn in meta["gu_files"].items():
        write_json(OUT / fn, {"gu": g, "built": meta["built"], "facilities": [o for o in out if o.get("gu") == g]}, compact=True)
    log(f"[빌드] 시설 {len(out)}곳 · 예약 서비스 {meta['counts']['services']}건 · 매칭 {mstats} · 검토 {len(review)}행"
        f" · {'오프라인 예시' if offline else '실데이터'} · {(OUT / 'all.json').stat().st_size / 1024:.0f}KB")
    return all_


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="키 없이 수집(오프라인 예시)부터 전부")
    ap.add_argument("--collect", action="store_true", help="수집부터 (키 있는 것만 실데이터, 없는 것은 건너뜀)")
    a = ap.parse_args(argv)
    rc = 0
    if a.offline or a.collect:
        flag = ["--offline"] if a.offline else []
        rc |= collect_reservations.main(flag)
        rc |= collect_facilities.main(flag)
        rc |= collect_weather.main(flag)      # 시설 좌표가 있어야 격자를 정하므로 마지막
    res_mode = (read_json(CACHE / "reservations.json", {}) or {}).get("mode") or ""
    build(include_example=a.offline or res_mode.startswith("offline"))
    rc_check = check_data.main([])
    return 1 if rc_check else 0 if not rc else 2


if __name__ == "__main__":
    sys.exit(main())
