"""시설 마스터 수집 — 국민체육진흥공단(공공데이터포털) 두 API.

1) 서울올림픽기념국민체육진흥공단_전국체육시설 정보 (data.go.kr 15113986)
   GET https://apis.data.go.kr/B551014/SRVC_API_SFMS_FACI/TODZ_API_SFMS_FACI  (cp_nm=서울특별시)
2) 서울올림픽기념국민체육진흥공단_전국 배드민턴 시설 현황 정보 (data.go.kr 15161298)
   GET https://apis.data.go.kr/B551014/SRVC_API_SFMS_BADMINTON_FACI/TODZ_API_SFMS_BADMINTON_FACI

온라인: DATA_GO_KR_KEY 환경변수. 오프라인(--offline 또는 키 없음): samples/example/ 의 작은 예시 응답(가짜 표시 붙음).
결과: data/cache/facilities.json , data/cache/facility_values.json(시설유형·구분 값 목록 — 명세 확인용)
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (CACHE, EXAMPLE, data_go_kr_url, env_key, fmt_dt, gu_from_text, http_json, in_seoul_bbox, log,
                    mark_status, now_kst, read_json, short_hash, sport_from_text, to_ll, write_json)

FACI_URL = "https://apis.data.go.kr/B551014/SRVC_API_SFMS_FACI/TODZ_API_SFMS_FACI"
BAD_URL = "https://apis.data.go.kr/B551014/SRVC_API_SFMS_BADMINTON_FACI/TODZ_API_SFMS_BADMINTON_FACI"
PAGE = 1000

# 코트 찾기와 상관없는 시설은 뺀다(이름·유형에 이 말이 있으면 제외)
SKIP_WORDS = ("수영", "골프", "볼링", "빙상", "스케이트", "사격", "승마", "국궁", "양궁", "궁도", "요트", "조정", "카누",
              "당구", "체력단련", "헬스", "무도", "태권", "검도", "유도", "에어로빅", "썰매", "스키", "자동차", "경륜", "경정",
              "클라이밍", "암벽", "씨름", "역도", "펜싱", "복싱", "레슬링", "탁구", "수상", "낚시", "가상체험")
GENERIC_WORDS = ("운동장", "다목적", "체육관", "생활체육", "족구", "배구", "게이트볼", "구장", "경기장", "코트")
NAMED_GROUND = ("족구", "배구", "게이트볼", "다목적", "구장", "경기장", "코트", "체육공원", "운동장")
OK_HOME = re.compile(r"^https?://", re.I)


def items_of(d: dict) -> tuple[list, int | None]:
    """data.go.kr 응답은 {response:{header,body}} 또는 {header,body} 두 모양이 섞여 있다."""
    blk = d.get("response", d)
    head = blk.get("header") or {}
    code = str(head.get("resultCode", "00"))
    if code not in ("00", "0", "000"):
        raise RuntimeError(f"API 오류 {code}: {head.get('resultMsg')}")
    body = blk.get("body") or {}
    items = body.get("items") or []
    if isinstance(items, dict):
        items = items.get("item") or []
    if isinstance(items, dict):
        items = [items]
    try:
        total = int(body.get("totalCount"))
    except (TypeError, ValueError):
        total = None
    return items, total


def fetch_all(url: str, params: dict, key: str) -> list:
    out, page = [], 1
    while True:
        d = http_json(data_go_kr_url(url, dict(params, pageNo=page, numOfRows=PAGE, resultType="json"), key))
        part, total = items_of(d)
        out += part
        log(f"  {page}쪽: {len(part)}건 (전체 {total})")
        if not part or total is None or len(out) >= total:
            break
        page += 1
        time.sleep(0.5)
    return out


def clean(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def seoul_ll(lat, lng):
    """서울 시설인데 서울 밖에 찍힌 좌표는 대체값(실측: 세종 36.497877,127.265434 등)이라 버린다."""
    ll = to_ll(lat, lng)
    return ll if ll and in_seoul_bbox(ll) else None


def norm_faci(it: dict) -> dict | None:
    name = clean(it.get("faci_nm"))
    if not name:
        return None
    ftype, fcob, gb = clean(it.get("ftype_nm")), clean(it.get("fcob_nm")), clean(it.get("faci_gb_nm"))
    text = " ".join([name, ftype, fcob])
    if any(w in text for w in SKIP_WORDS) and not sport_from_text(ftype, name):
        return None
    stat = clean(it.get("faci_stat_nm"))
    if clean(it.get("sdwn_ymd")) or "폐업" in stat or "휴업" in stat:
        return None
    if gb and "공공" not in gb:            # 등록·신고 체육시설업(민간 영업장)은 뺀다
        return None
    sp = sport_from_text(ftype, fcob, name)
    if not sp:
        if not any(w in text for w in GENERIC_WORDS):
            return None
        # 실데이터(2026-11-23): 간이운동장 1,089곳 대부분이 '솔향기'·'주민센터'·아파트 이름의 동네 운동기구 터라
        # 코트 지도에는 이름에 종목·구장 말이 있는 것만 남긴다
        if ftype in ("간이운동장", "기타시설") and not any(w in name for w in NAMED_GROUND):
            return None
        sp = "etc"
    ll = seoul_ll(it.get("faci_lat"), it.get("faci_lot"))
    io = clean(it.get("inout_gbn_nm"))
    addr = clean(" ".join([clean(it.get("faci_road_addr")) or clean(it.get("faci_addr")), clean(it.get("faci_road_daddr"))]))
    home = clean(it.get("faci_homepage"))
    return {
        "id": "k_" + short_hash(it.get("faci_cd") or name, addr),
        "src": "kspo_faci",
        "name": name,
        "type": ftype or fcob or None,
        "sp": sp,
        "io": "in" if io.startswith("실내") else "out" if io.startswith("실외") else None,
        "addr": addr or None,
        "ll": list(ll) if ll else None,
        "gu": clean(it.get("cpb_nm")) or gu_from_text(addr),
        "tel": clean(it.get("faci_tel_no")) or None,
        "home": home if OK_HOME.match(home) else None,
        "owner": clean(it.get("fmng_type_gb_nm")) or None,
        "base": clean(it.get("base_ymd")) or None,
        "example": bool(it.get("_example")),
    }


DAYS = [("mon", "월"), ("tue", "화"), ("wed", "수"), ("thu", "목"), ("fri", "금"), ("sat", "토"), ("sun", "일")]


def hours_text(it: dict) -> str | None:
    """요일별 운영시간을 '월~금 06:00~22:00 · 토 08:00~18:00' 처럼 묶는다."""
    vals = [(k, n, clean(it.get(f"{k}_opr_tm"))) for k, n in DAYS]
    if not any(v for _, _, v in vals):
        return None
    groups = []
    for _, n, v in vals:
        if groups and groups[-1][2] == v:
            groups[-1][1] = n
        else:
            groups.append([n, n, v])
    return " · ".join(f"{a}{'~' + b if a != b else ''} {v or '휴무'}" for a, b, v in groups)


def norm_badminton(it: dict) -> dict | None:
    name = clean(it.get("faci_nm"))
    addr = clean(it.get("faci_road_addr")) or clean(it.get("faci_addr"))
    if not name or not addr.startswith("서울"):
        return None
    ll = seoul_ll(it.get("faci_lat"), it.get("faci_lot"))
    gb = clean(it.get("faci_gb_nm"))          # 실데이터 값은 '공공'/'민간' (실내외 아님)
    if gb and gb != "공공":                   # 민간 아카데미·주식회사 등은 뺀다
        return None
    return {
        "id": "b_" + short_hash(name, addr),
        "src": "kspo_badminton",
        "name": name,
        "type": "배드민턴장(공공)",
        "sp": "badminton",
        "io": "in" if re.search(r"체육관|체육센터|스포츠센터|실내", name) else None,
        "addr": addr,
        "ll": list(ll) if ll else None,
        "gu": gu_from_text(addr),
        "tel": clean(it.get("faci_tel_no")) or None,
        "hours": hours_text(it),
        "closed": clean(it.get("closed_day")) or None,
        "fee": clean(it.get("use_fee")) or None,
        "courts": clean(it.get("court_cnt")) or None,
        "base": clean(it.get("data_base_date")) or None,
        "example": bool(it.get("_example")),
    }


def value_counts(raw: list, fields: tuple) -> dict:
    out = {}
    for f in fields:
        c = {}
        for it in raw:
            v = clean(it.get(f)) or "(빈칸)"
            c[v] = c.get(v, 0) + 1
        out[f] = dict(sorted(c.items(), key=lambda x: -x[1])[:80])
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args(argv)
    key = None if a.offline else env_key("DATA_GO_KR_KEY")
    if not key and not a.offline:
        log("[시설] DATA_GO_KR_KEY 없음 → 건너뜀 (예약 데이터만으로 지도를 만든다)")
        if not (CACHE / "facilities.json").exists() or (read_json(CACHE / "facilities.json", {}) or {}).get("mode", "").startswith("offline"):
            write_json(CACHE / "facilities.json", {"fetched": fmt_dt(now_kst()), "mode": "none", "raw_counts": {}, "rows": []})
        mark_status("facilities", True, "none", "DATA_GO_KR_KEY 없음")
        return 0
    mode = "online" if key else "offline-example"
    log(f"[시설] {mode}")
    try:
        if key:
            raw_f = fetch_all(FACI_URL, {"cp_nm": "서울특별시"}, key)
            # 전국 10만 건 중 서울만: 도로명주소 부분 일치 필터 (실측 103쪽 → 9쪽)
            raw_b = fetch_all(BAD_URL, {"faci_road_addr": "서울"}, key)
        else:
            raw_f, _ = items_of(read_json(EXAMPLE / "kspo_faci_example.json", {}))
            raw_b, _ = items_of(read_json(EXAMPLE / "kspo_badminton_example.json", {}))
    except Exception as e:
        log(f"[시설] 실패: {e}")
        mark_status("facilities", False, mode, str(e)[:200])
        return 1
    fac = [x for x in (norm_faci(it) for it in raw_f) if x]
    # 배드민턴 API는 같은 시설이 수십 번 반복돼 온다(실측: 서울 1만 행 = 105곳) → id 로 한 번만
    bad = list({x["id"]: x for x in (norm_badminton(it) for it in raw_b) if x}.values())
    write_json(CACHE / "facility_values.json", {
        "kspo_faci": value_counts(raw_f, ("faci_gb_nm", "ftype_nm", "fcob_nm", "inout_gbn_nm", "faci_stat_nm", "cpb_nm")),
        "kspo_badminton": value_counts(raw_b, ("faci_gb_nm",)),
    })
    write_json(CACHE / "facilities.json", {
        "fetched": fmt_dt(now_kst()), "mode": mode,
        "raw_counts": {"kspo_faci": len(raw_f), "kspo_badminton": len(raw_b)},
        "rows": fac + bad,
    })
    mark_status("facilities", True, mode, count=len(fac) + len(bad))
    log(f"[시설] 전국체육시설 {len(raw_f)}건 중 {len(fac)}곳 · 배드민턴 {len(raw_b)}행 중 서울 공공 {len(bad)}곳 저장")
    return 0


if __name__ == "__main__":
    sys.exit(main())
