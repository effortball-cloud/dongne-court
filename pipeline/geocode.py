"""좌표 없는 시설의 위치 찾기 — 브이월드(VWORLD_KEY).

1) 주소가 있으면 주소 → 좌표(지오코더, 도로명 먼저 · 안 되면 지번)
2) 주소가 없으면(구 공단 사이트로 연결된 예약 등) 장소 검색 — 이름이 거의 같고(0.8↑) 같은 구이고 서울 안일 때만 받는다
   (실측: '천호체육센터'를 찾으면 '해공체육문화센터'가 나오는 등 엉뚱한 결과가 섞임)
결과는 data/cache/geocode.json 에 쌓아 같은 것을 다시 부르지 않는다(못 찾은 것도 기록 → 30일 뒤 다시 시도).
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
from datetime import timedelta

from common import CACHE, fmt_dt, http_get, in_seoul_bbox, log, now_kst, parse_dt, read_json, to_ll, write_json
from match import name_sim

ADDR_URL = "https://api.vworld.kr/req/address"
SEARCH_URL = "https://api.vworld.kr/req/search"
RETRY_DAYS = 30


def clean_addr(a: str, gu: str | None = None) -> list[str]:
    """'서울특별시 구로구 서울특별시 구로구 구로동 642-71' · '… 45 (망원동) 망원나들목 공영주차장B동 옆' 같은 것을 다듬어 후보 몇 개로."""
    a = re.sub(r"\([^)]*\)", " ", a or "")
    a = re.sub(r"\s+", " ", a).strip()
    a = re.sub(r"^(서울특별시 \S+구) \1 ", r"\1 ", a)              # 앞부분이 두 번 적힌 경우
    a = re.sub(r"^서울(시)? ", "서울특별시 ", a)
    if gu and not a.startswith("서울"):                              # '장안동 356' 처럼 시·구가 빠진 주소
        a = f"서울특별시 {gu} {a}"
    out = []
    m = re.match(r"^(.*?\S+(?:로|길)\s?\d+(?:-\d+)?)", a)        # 도로명 + 건물번호까지
    if m:
        out.append(("road", m.group(1)))
    m = re.match(r"^(.*?\S+(?:동|가|리)\d*\s(?:산\s?)?\d+(?:-\d+)?)", a)   # 동 + 번지까지
    if m:
        out.append(("parcel", m.group(1)))
    if a and not out:
        out.append(("road", a))
    return out


def _get_json(url: str):
    return json.loads(http_get(url, retries=2).decode("utf-8"))


def by_address(addr: str, key: str, gu: str | None = None):
    for typ, a in clean_addr(addr, gu):
        q = {"service": "address", "request": "getcoord", "version": "2.0", "crs": "epsg:4326", "address": a,
             "refine": "true", "simple": "false", "format": "json", "type": typ, "key": key}
        r = _get_json(ADDR_URL + "?" + urllib.parse.urlencode(q)).get("response", {})
        pt = (r.get("result") or {}).get("point") if r.get("status") == "OK" else None
        ll = to_ll(pt.get("y"), pt.get("x")) if pt else None
        if ll and in_seoul_bbox(ll):
            return list(ll)
        time.sleep(0.1)
    return None


def by_place(name: str, gu: str | None, key: str):
    q = {"service": "search", "request": "search", "version": "2.0", "crs": "EPSG:4326", "size": 5, "page": 1,
         "query": f"{gu} {name}" if gu else name, "type": "place", "format": "json", "errorformat": "json", "key": key}
    r = _get_json(SEARCH_URL + "?" + urllib.parse.urlencode(q)).get("response", {})
    for it in ((r.get("result") or {}).get("items") or []):
        addr = (it.get("address") or {})
        full = " ".join(x for x in (addr.get("road"), addr.get("parcel")) if x)
        pt = it.get("point") or {}
        ll = to_ll(pt.get("y"), pt.get("x"))
        if ll and in_seoul_bbox(ll) and (not gu or gu in full) and name_sim(it.get("title") or "", name) >= 0.8:
            return list(ll)
    return None


def fill(facilities: list, key: str, limit: int = 300, name: str = "n", addr: str = "ad", gu: str = "gu") -> dict:
    """좌표 없는 것에 ll·llSrc 를 채운다(이름·주소·구 칸 이름은 바꿔 쓸 수 있음). 반환: 통계"""
    path = CACHE / "geocode.json"
    cache = read_json(path, {}) or {}
    now = now_kst()
    st = {"missing": 0, "cached": 0, "called": 0, "found": 0}
    for f in facilities:
        if f.get("ll") or f.get("mine"):
            continue
        st["missing"] += 1
        nm, ad, g = f.get(name) or "", f.get(addr), f.get(gu)
        ck = f"a:{g or ''}|{ad}" if ad else f"p:{g or ''}|{nm}"
        hit = cache.get(ck)
        fresh = hit and (hit.get("ll") or (parse_dt(hit.get("tried")) and now - parse_dt(hit["tried"]) < timedelta(days=RETRY_DAYS)))
        if not fresh:
            if st["called"] >= limit:
                continue
            try:
                ll = by_address(ad, key, g) if ad else by_place(nm, g, key)
                if not ll and ad:
                    ll = by_place(nm, g, key)
            except Exception as e:                    # 한 곳 실패가 빌드를 막지 않게
                log(f"  위치 찾기 실패: {nm} ({type(e).__name__})")
                ll = None
            hit = cache[ck] = {"ll": ll, "tried": fmt_dt(now), "how": "주소" if ad else "장소검색"}
            st["called"] += 1
            time.sleep(0.1)
        else:
            st["cached"] += 1
        if hit and hit.get("ll"):
            f["ll"], f["llSrc"] = hit["ll"], hit.get("how") or "주소"
            st["found"] += 1
    write_json(path, cache)
    return st
