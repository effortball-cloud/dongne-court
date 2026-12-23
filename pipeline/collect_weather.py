"""날씨·미세먼지 수집.

- 기상청_단기예보 조회서비스(data.go.kr 15084084) getVilageFcst — 시설 좌표를 5km 격자로 묶어 격자당 1번만 부른다.
- 기상청_중기예보 조회서비스(data.go.kr 15059468) getMidLandFcst — 4~10일 뒤 '서울·인천·경기' 한 구역의 오전/오후 강수확률·하늘.
  같은 DATA_GO_KR_KEY 로 부르지만 활용신청을 따로 해야 한다. 신청 전이면 오류가 나고 중기예보 없이 그대로 간다(화면은 단기예보만).
- 미세먼지: 서울시 실시간 대기환경(서울 열린데이터광장 RealtimeCityAir, 구별 25곳)을 SEOUL_API_KEY 하나로 받는다.
  서울 키가 없고 DATA_GO_KR_KEY만 있으면 에어코리아 시도별 실시간 측정(getCtprvnRltmMesureDnsty, sidoName=서울)으로 대신한다.
오프라인(--offline): 날씨는 날짜만 오늘 기준으로 맞춘 '예시 예보'(가짜), 미세먼지는 raw_samples/RealtimeCityAir.json(실제 sample 5개 구).
키가 없는데 --offline도 아니면 가짜를 섞지 않고 비워 둔다.

결과: data/cache/weather.json
"""
from __future__ import annotations

import argparse
import sys
import time
import urllib.parse
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (CACHE, CURATED, EXAMPLE, KST, RAW_SAMPLES, SEOUL_GU, data_go_kr_url, env_key, fmt_dt, http_json,
                    kma_grid, log, mark_status, now_kst, read_json, short_hash, write_json)

KMA_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
MID_URL = "https://apis.data.go.kr/1360000/MidFcstInfoService/getMidLandFcst"
MID_REG = "11B00000"                                 # 중기 육상예보 구역: 서울·인천·경기도
AIRKOREA_URL = "https://apis.data.go.kr/B552584/ArpltnInforInqireSvc/getCtprvnRltmMesureDnsty"
SEOUL_AIR = "http://openapi.seoul.go.kr:8088/{key}/json/RealtimeCityAir/1/25/"
BASE_TIMES = [2, 5, 8, 11, 14, 17, 20, 23]          # 하루 8번 발표, 발표 후 약 10분 뒤부터 제공
PTY = {"1": "비", "2": "비/눈", "3": "눈", "4": "소나기"}
SKY = {"1": "맑음", "3": "구름많음", "4": "흐림"}


def all_points() -> list:
    pts = []
    for f in (CACHE / "reservations.json", CACHE / "facilities.json"):
        for r in (read_json(f, {}) or {}).get("rows", []):
            if r.get("ll"):
                pts.append(tuple(r["ll"]))
    for v in (read_json(CACHE / "geocode.json", {}) or {}).values():     # 브이월드로 찾은 위치
        if isinstance(v, dict) and v.get("ll"):
            pts.append(tuple(v["ll"]))
    for f in (CURATED / "curated.json", EXAMPLE / "curated_example.json"):
        for c in (read_json(f, []) or []):
            if isinstance(c, dict) and c.get("ll"):
                pts.append(tuple(c["ll"]))
    return pts


def latest_base(now: datetime) -> datetime:
    t = now - timedelta(minutes=15)
    for h in reversed(BASE_TIMES):
        cand = t.replace(hour=h, minute=0, second=0, microsecond=0)
        if cand <= t:
            return cand
    return (t - timedelta(days=1)).replace(hour=23, minute=0, second=0, microsecond=0)


def base_candidates(now: datetime, n: int = 3) -> list:
    """가장 최근 발표부터 n개. 막 발표된 시각은 아직 비어 있을 수 있다(NO_DATA)."""
    out, t = [], now
    for _ in range(n):
        b = latest_base(t)
        out.append(b)
        t = b + timedelta(minutes=14)      # 바로 앞 발표로
    return out


def fetch_with_fallback(grids: list, key: str, now: datetime) -> tuple:
    err = None
    for base in base_candidates(now):
        try:
            return base, fetch_kma(grids, key, base)
        except Exception as e:              # NO_DATA·시간 초과 → 앞 발표로 물러선다
            err = e
            log(f"[날씨] {base:%m-%d %H:%M} 발표를 못 받아 앞 발표로: {str(e)[:80]}")
    raise err


def summarize(items: list) -> dict:
    """시간별 예보 → 날짜별 요약(낮 06~21시 기준): 강수확률 최고·그 시각, 강수형태, 하늘, 최저·최고기온."""
    by = {}
    for it in items:
        d, h, cat, v = it.get("fcstDate"), it.get("fcstTime"), it.get("category"), str(it.get("fcstValue"))
        if not (d and h and cat):
            continue
        day = by.setdefault(f"{d[:4]}-{d[4:6]}-{d[6:]}", {"pop": [], "pty": [], "sky": [], "tmp": [], "tmn": None, "tmx": None})
        hh = int(h[:2])
        try:
            if cat == "POP" and 6 <= hh <= 21:
                day["pop"].append((int(float(v)), hh))
            elif cat == "PTY" and 6 <= hh <= 21 and v in PTY:
                day["pty"].append(PTY[v])
            elif cat == "SKY" and 9 <= hh <= 18 and v in SKY:
                day["sky"].append(SKY[v])
            elif cat == "TMP":
                day["tmp"].append(float(v))
            elif cat == "TMN":
                day["tmn"] = float(v)
            elif cat == "TMX":
                day["tmx"] = float(v)
        except ValueError:
            continue
    out = {}
    for d, x in sorted(by.items()):
        # 낮(06~21시) 강수확률이 없는 날은 뺀다 — 실데이터: 예보 끝날(글피)은 새벽 몇 시간만 와서 '8~8°' 같은 반쪽 날이 됨
        if len(x["pop"]) < 6:
            continue
        pop, poph = max(x["pop"], key=lambda t: (t[0], -t[1]))     # 같은 확률이면 이른 시각
        mode = lambda arr: max(set(arr), key=arr.count) if arr else None
        tmn = x["tmn"] if x["tmn"] is not None else (min(x["tmp"]) if x["tmp"] else None)
        tmx = x["tmx"] if x["tmx"] is not None else (max(x["tmp"]) if x["tmp"] else None)
        out[d] = {"pop": pop, "popH": poph, "pty": mode(x["pty"]), "sky": mode(x["sky"]),
                  "tmn": round(tmn) if tmn is not None else None, "tmx": round(tmx) if tmx is not None else None}
    return out


def kma_items(d: dict) -> tuple[list, int | None]:
    blk = d.get("response", d)
    head = blk.get("header") or {}
    if str(head.get("resultCode", "00")) not in ("00", "0"):
        raise RuntimeError(f"기상청 오류 {head.get('resultCode')}: {head.get('resultMsg')}")
    body = blk.get("body") or {}
    items = (body.get("items") or {}).get("item") or []
    try:
        total = int(body.get("totalCount"))
    except (TypeError, ValueError):
        total = None
    return items, total


def fetch_kma(grids: list, key: str, base: datetime) -> dict:
    out = {}
    for nx, ny in grids:
        items, page = [], 1
        while True:
            params = {"pageNo": page, "numOfRows": 1000, "dataType": "JSON", "base_date": base.strftime("%Y%m%d"),
                      "base_time": base.strftime("%H%M"), "nx": nx, "ny": ny}
            part, total = kma_items(http_json(data_go_kr_url(KMA_URL, params, key)))
            items += part
            if not part or total is None or len(items) >= total:
                break
            page += 1
        out[f"{nx}_{ny}"] = {"days": summarize(items)}
        time.sleep(0.2)
    return out


def example_weather(grids: list, now: datetime) -> dict:
    """오프라인 예시: 오늘~3일 뒤. 값은 격자·날짜로 정해지는 가짜 숫자(실제 예보 아님)."""
    out = {}
    for nx, ny in grids:
        days = {}
        for i in range(4):
            d = (now + timedelta(days=i)).strftime("%Y-%m-%d")
            h = int(short_hash(nx, ny, d), 16)
            pop = [0, 10, 20, 30, 60, 70][h % 6]
            days[d] = {"pop": pop, "popH": 12 + h % 7, "pty": "비" if pop >= 60 else None,
                       "sky": "흐림" if pop >= 60 else ["맑음", "구름많음"][h % 2], "tmn": -2 + h % 5, "tmx": 6 + h % 6}
        out[f"{nx}_{ny}"] = {"days": days}
    return out


def mid_base(now: datetime) -> datetime:
    """중기예보는 06시·18시 발표(약 30분 뒤부터 제공)."""
    t = now - timedelta(minutes=40)
    if t.hour >= 18:
        return t.replace(hour=18, minute=0, second=0, microsecond=0)
    if t.hour >= 6:
        return t.replace(hour=6, minute=0, second=0, microsecond=0)
    return (t - timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)


def wf_simple(wfs: list) -> tuple:
    """'구름많고 비' 같은 중기예보 하늘 글 → (하늘, 강수형태). 강수형태는 오전·오후 중 하나라도 있으면 붙인다."""
    txt = " ".join(w for w in wfs if w)
    pty = ("비/눈" if ("비/눈" in txt or ("비" in txt and "눈" in txt)) else "소나기" if "소나기" in txt
           else "비" if "비" in txt else "눈" if "눈" in txt else None)
    main = next((w for w in wfs if w), "") or ""
    sky = "맑음" if main.startswith("맑") else "흐림" if main.startswith("흐") else "구름많음" if main.startswith("구름") else None
    return sky, pty


def mid_days(item: dict, base: datetime) -> dict:
    """getMidLandFcst 한 줄 → 날짜별 {pop(오전·오후 중 큰 값), popAm, popPm, sky, pty, wf}.
    n일 뒤 필드: rnSt{n}Am/Pm·wf{n}Am/Pm (앞쪽 날) 또는 rnSt{n}·wf{n} (뒤쪽 날). 없는 날은 건너뛴다."""
    days = {}
    for n in range(3, 11):
        am, pm, one = num(item.get(f"rnSt{n}Am")), num(item.get(f"rnSt{n}Pm")), num(item.get(f"rnSt{n}"))
        wfs = [item.get(f"wf{n}Pm"), item.get(f"wf{n}Am"), item.get(f"wf{n}")]
        pops = [p for p in (am, pm, one) if p is not None]
        if not pops and not any(wfs):
            continue
        sky, pty = wf_simple(wfs)
        d = (base + timedelta(days=n)).strftime("%Y-%m-%d")
        days[d] = {k: v for k, v in {"pop": max(pops) if pops else None, "popAm": am, "popPm": pm, "sky": sky, "pty": pty,
                                     "wf": next((w for w in wfs if w), None)}.items() if v is not None}
    return days


def fetch_mid(key: str, now: datetime) -> dict:
    base = mid_base(now)
    params = {"pageNo": 1, "numOfRows": 10, "dataType": "JSON", "regId": MID_REG, "tmFc": base.strftime("%Y%m%d%H%M")}
    items, _ = kma_items(http_json(data_go_kr_url(MID_URL, params, key)))
    if not items:
        raise RuntimeError("중기예보 응답이 비어 있음")
    return {"base": fmt_dt(base), "reg": MID_REG, "days": mid_days(items[0], base)}


def example_mid(now: datetime) -> dict:
    """오프라인 예시: 4~7일 뒤(가짜 숫자)."""
    base = mid_base(now)
    item = {}
    for n in range(3, 8):
        h = int(short_hash("mid", n, base.strftime("%Y%m%d")), 16)
        item[f"rnSt{n}Am"], item[f"rnSt{n}Pm"] = [0, 10, 20, 30, 60][h % 5], [10, 20, 30, 70][h % 4]
        item[f"wf{n}Am"] = "맑음"
        item[f"wf{n}Pm"] = "흐리고 비" if item[f"rnSt{n}Pm"] >= 60 else ["맑음", "구름많음"][h % 2]
    return {"base": fmt_dt(base), "reg": MID_REG, "days": mid_days(item, base)}


def grade10(v):
    return None if v is None else "좋음" if v <= 30 else "보통" if v <= 80 else "나쁨" if v <= 150 else "매우나쁨"


def grade25(v):
    return None if v is None else "좋음" if v <= 15 else "보통" if v <= 35 else "나쁨" if v <= 75 else "매우나쁨"


def num(v):
    try:
        f = float(v)
        return None if f < 0 else round(f)
    except (TypeError, ValueError):
        return None


def air_from_seoul(d: dict) -> dict:
    blk = d.get("RealtimeCityAir") or {}
    rows = blk.get("row") or []
    gu, t = {}, None
    for r in rows:
        name = (r.get("MSRSTN_NM") or "").strip()
        if name not in SEOUL_GU:
            continue
        p10, p25 = num(r.get("PM")), num(r.get("FPM"))
        gu[name] = {"pm10": p10, "pm25": p25, "g10": grade10(p10), "g25": grade25(p25)}
        s = str(r.get("MSRMT_DT") or "")
        if len(s) >= 12:
            t = f"{s[:4]}-{s[4:6]}-{s[6:8]}T{s[8:10]}:{s[10:12]}"
    return {"time": t, "gu": gu}


def air_from_airkorea(key: str) -> dict:
    d = http_json(data_go_kr_url(AIRKOREA_URL, {"sidoName": "서울", "returnType": "json", "numOfRows": 100,
                                                 "pageNo": 1, "ver": "1.3"}, key))
    items, _ = kma_items(d)
    gu, t = {}, None
    for r in items:
        name = (r.get("stationName") or "").strip()
        if name not in SEOUL_GU:
            continue
        p10, p25 = num(r.get("pm10Value")), num(r.get("pm25Value"))
        gu[name] = {"pm10": p10, "pm25": p25, "g10": grade10(p10), "g25": grade25(p25)}
        t = (r.get("dataTime") or "").replace(" ", "T") or t
    return {"time": t, "gu": gu}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args(argv)
    now = now_kst()
    grids = sorted({kma_grid(la, lo) for la, lo in all_points()})
    old = read_json(CACHE / "weather.json", {}) or {}
    res = {"fetched": fmt_dt(now), "grids_n": len(grids)}
    ok_all = True

    kkey = None if a.offline else env_key("DATA_GO_KR_KEY")
    try:
        if kkey:
            base, got = fetch_with_fallback(grids, kkey, now)
            res.update(mode="online", base=fmt_dt(base), grids=got)
        elif a.offline:
            res.update(mode="offline-example", base=fmt_dt(latest_base(now)), grids=example_weather(grids, now))
        else:
            log("[날씨] DATA_GO_KR_KEY 없음 → 날씨 없이 (가짜 예보를 섞지 않는다)")
            res.update(mode="none", base=None, grids={})
        mark_status("weather", True, res["mode"], count=len(res["grids"]))
    except Exception as e:
        log(f"[날씨] 실패: {e}")
        mark_status("weather", False, "online", str(e)[:200])
        ok_all = False
        if (old.get("mode") or "").startswith("offline"):
            res.update(mode="none", base=None, grids={})     # 예전 것이 가짜 예시면 남기지 않는다
        else:
            res.update({k: old.get(k) for k in ("mode", "base", "grids")})   # 마지막 성공본 유지

    # 중기예보(4~10일 뒤) — 활용신청 전이면 실패하고 그냥 없이 간다. 상태(stale) 표시에는 넣지 않는다.
    try:
        if kkey:
            res["mid"] = dict(fetch_mid(kkey, now), mode="online")
        elif a.offline:
            res["mid"] = dict(example_mid(now), mode="offline-example")
        else:
            res["mid"] = None
    except Exception as e:
        log(f"[중기예보] 건너뜀(활용신청 전이거나 일시 오류): {str(e)[:160]}")
        res["mid"] = None if ((old.get("mid") or {}).get("mode") or "").startswith("offline") else old.get("mid")

    skey = None if a.offline else env_key("SEOUL_API_KEY")
    try:
        if skey:
            air = air_from_seoul(http_json(SEOUL_AIR.format(key=urllib.parse.quote(skey, safe=""))))
            air["mode"], air["src"] = "online", "seoul"
        elif kkey:
            air = air_from_airkorea(kkey)
            air["mode"], air["src"] = "online", "airkorea"
        elif a.offline:
            air = air_from_seoul(read_json(RAW_SAMPLES / "RealtimeCityAir.json", {}) or {})
            air["mode"], air["src"] = "offline-sample", "seoul"
        else:
            air = {"time": None, "gu": {}, "mode": "none", "src": None}
        res["air"] = air
        mark_status("air", True, air["mode"], count=len(air["gu"]))
    except Exception as e:
        log(f"[미세먼지] 실패: {e}")
        mark_status("air", False, "online", str(e)[:200])
        ok_all = False
        res["air"] = None if ((old.get("air") or {}).get("mode") or "").startswith("offline") else old.get("air")

    write_json(CACHE / "weather.json", res)
    log(f"[날씨] 격자 {len(grids)}곳 · {res.get('mode')} · 발표 {res.get('base')} / 미세먼지 {len((res.get('air') or {}).get('gu', {}))}개 구")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
