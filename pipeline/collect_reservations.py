"""서울시 체육시설 공공서비스예약 정보(서울 열린데이터광장 OA-2266) 수집.

온라인: SEOUL_API_KEY 환경변수가 있으면 ListPublicReservationSport 전체(1,000건씩 끊어서)를 받는다.
        새로 보이는 서비스만 ListPublicReservationDetail로 주소·운영기관·접수 방법을 받아 data/cache/detail/에 쌓는다.
오프라인: 키가 없거나 --offline 이면 raw_samples/(sample 키로 받은 실제 응답, 종목별 5건)으로 돈다.

결과: data/cache/reservations.json
실행: python pipeline/collect_reservations.py [--offline] [--detail-limit 150]
"""
from __future__ import annotations

import argparse
import html
import re
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (CACHE, RAW_SAMPLES, env_key, fmt_dt, http_json, log, mark_status, now_kst, parse_dt,
                    read_json, sport_of_reservation, to_ll, write_json)

BASE = "http://openapi.seoul.go.kr:8088"      # 서울 Open API는 http·8088 포트만 연다
SVC_LIST = "ListPublicReservationSport"
SVC_DETAIL = "ListPublicReservationDetail"
PAGE = 1000                                   # 한 번에 최대 1,000건
# 예약 링크: 서울 공공서비스예약 말고 구 시설관리공단 사이트도 섞여 있다. http(s) 주소만 받는다.
OK_URL = re.compile(r"^https?://[^\s\"'<>]+$")


def fee_note(dtl: str) -> str | None:
    """상세내용(DTLCONT)에서 '이용료' 아래 줄 몇 개만 발췌. 원문 그대로, 최대 3줄."""
    if not dtl:
        return None
    txt = re.sub(r"<[^>]+>", "\n", dtl).replace("\r", "")
    # '시설이용료 납부는…' 같은 본문 말고, 줄 머리에 오는 '■ 이용료' / '○ 이용요금' 제목을 찾는다
    m = re.search(r"(?m)^[\s■◎○●▶□◇◆·\-\d.)]*이용(?:료|요금)", txt)
    if not m:
        return None
    lines = []
    for ln in txt[m.start():].split("\n")[1:12]:
        ln = ln.strip(" \t·")
        if not ln:
            if lines:
                break
            continue
        if ln.startswith(("※", "■", "◎", "○ 유의", "▶")) and lines:
            break
        if re.search(r"\d[\d,]*\s*원|무료", ln):          # 금액이나 '무료'가 있는 줄만
            lines.append(ln.lstrip("- ").strip())
        if len(lines) >= 3:
            break
    out = " / ".join(lines)
    return out[:160] or None


_ENT = {"middot": "·", "nbsp": " ", "amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'", "#39": "'"}


def clean_text(t: str) -> str:
    """실데이터에 '토middot;일' 처럼 &가 빠진 HTML 엔티티가 섞여 온다 → 원래 글자로."""
    t = html.unescape(t or "")
    t = re.sub(r"(?<![&A-Za-z])(middot|nbsp|amp|lt|gt|quot|apos|#39);", lambda m: _ENT[m.group(1)], t)   # 한글 바로 뒤도 잡게
    return re.sub(r"\s+", " ", t).strip()


def normalize(r: dict) -> dict:
    ll = to_ll(r.get("Y"), r.get("X"))
    url = html.unescape((r.get("SVCURL") or "").strip())
    return {
        "id": r.get("SVCID"),
        "cls": (r.get("MINCLASSNM") or "").strip(),
        "sp": sport_of_reservation((r.get("MINCLASSNM") or "").strip(), r.get("SVCNM") or ""),
        "name": clean_text(r.get("SVCNM")),
        "stTxt": (r.get("SVCSTATNM") or "").strip(),
        "pay": (r.get("PAYATNM") or "").strip(),
        "place": clean_text(r.get("PLACENM")),
        "tgt": (r.get("USETGTINFO") or "").strip(),
        "url": url if OK_URL.match(url) else None,
        "ll": list(ll) if ll else None,
        "useB": fmt_dt(parse_dt(r.get("SVCOPNBGNDT"))),
        "useE": fmt_dt(parse_dt(r.get("SVCOPNENDDT"))),
        "rb": fmt_dt(parse_dt(r.get("RCPTBGNDT"))),
        "re": fmt_dt(parse_dt(r.get("RCPTENDDT"))),
        "area": (r.get("AREANM") or "").strip(),
        "tel": (r.get("TELNO") or "").strip() or None,
        "vmin": (r.get("V_MIN") or "").strip() or None,
        "vmax": (r.get("V_MAX") or "").strip() or None,
        "fee": fee_note(r.get("DTLCONT") or ""),
        "cancel": ((r.get("REVSTDDAYNM") or "").strip() + " " + str(r.get("REVSTDDAY") or "").strip()).strip() or None,
    }


def detail_fields(d: dict) -> dict:
    def num(v):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return None
    days, hour = num(d.get("USEDAYSTDRCPTDAY")), num(d.get("USEDAYSTDRCPTTIME"))
    rolling = f"이용일 {days}일 전 {hour}시부터" if days and hour is not None else None
    return {
        "addr": (d.get("ADRES") or "").strip() or None,
        "org": (d.get("ORGNM") or "").strip() or None,
        "sel": (d.get("SELMTHDCODE_NM") or "").strip() or None,       # 선착순 / 추첨
        "how": (d.get("RCEPTMTH_NM") or "").strip() or None,          # 인터넷 등
        "unit": (d.get("UNICODE_NM") or "").strip() or None,          # 팀 / 개인
        "rolling": rolling,
    }


def rows_of(d: dict, svc: str) -> tuple[list, int | None]:
    blk = d.get(svc)
    if not isinstance(blk, dict):
        res = d.get("RESULT") or {}
        if res.get("CODE") == "INFO-200":          # 데이터 없음
            return [], 0
        raise RuntimeError(f"{svc} 응답 오류: {res}")
    res = blk.get("RESULT") or {}
    if res.get("CODE") not in ("INFO-000", None):
        raise RuntimeError(f"{svc} 응답 오류: {res}")
    return blk.get("row") or [], blk.get("list_total_count")


def fetch_online(key: str, detail_limit: int) -> dict:
    k = urllib.parse.quote(key, safe="")
    rows, total, start = [], None, 1
    while True:
        end = start + PAGE - 1
        d = http_json(f"{BASE}/{k}/json/{SVC_LIST}/{start}/{end}/")
        part, total = rows_of(d, SVC_LIST)
        rows += part
        log(f"  {start}~{end}: {len(part)}건 (전체 {total})")
        if not part or total is None or end >= total:
            break
        start = end + 1
        time.sleep(0.5)
    if total and len(rows) < total:
        raise RuntimeError(f"받은 건수({len(rows)})가 전체({total})보다 적음")
    out = [normalize(r) for r in rows]
    # 상세: 처음 보는 서비스만, 한 번에 detail_limit건까지 (나머지는 다음 실행 때)
    ddir = CACHE / "detail"
    new = [r["id"] for r in out if r["id"] and not (ddir / f"{r['id']}.json").exists()]
    for i, sid in enumerate(new[:detail_limit]):
        try:
            d = http_json(f"{BASE}/{k}/json/{SVC_DETAIL}/1/1/{urllib.parse.quote(sid)}/")
            drows, _ = rows_of(d, SVC_DETAIL)
            if drows:
                write_json(ddir / f"{sid}.json", detail_fields(drows[0]))
        except RuntimeError as e:
            log(f"  상세 실패 {sid}: {e}")
        time.sleep(0.2)
    if len(new) > detail_limit:
        log(f"  상세 {len(new) - detail_limit}건은 다음 실행에서 받음")
    return {"total": total, "rows": out}


def fetch_offline() -> dict:
    seen = {}
    files = sorted((RAW_SAMPLES / "by_class").glob("*.json")) + [RAW_SAMPLES / f"{SVC_LIST}.json"]
    total = None
    for f in files:
        d = read_json(f, {}) or {}
        part, t = rows_of(d, SVC_LIST)
        if f.name == f"{SVC_LIST}.json":
            total = t
        for r in part:
            if r.get("SVCID"):
                seen[r["SVCID"]] = normalize(r)
    # sample 상세 응답이 있으면 상세 캐시처럼 쓴다
    for f in RAW_SAMPLES.glob("detail_*.json"):
        d = read_json(f, {}) or {}
        drows, _ = rows_of(d, SVC_DETAIL)
        if drows and drows[0].get("SVCID"):
            write_json(CACHE / "detail" / f"{drows[0]['SVCID']}.json", detail_fields(drows[0]))
    return {"total": total, "rows": list(seen.values())}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="키 없이 raw_samples로 돌기")
    ap.add_argument("--detail-limit", type=int, default=150)
    a = ap.parse_args(argv)
    key = None if a.offline else env_key("SEOUL_API_KEY")
    if not key and not a.offline:
        # 키 없이 실데이터 모드로 불렸으면 가짜를 섞지 않고 건너뛴다 (키 없이 해 보려면 --offline)
        log("[예약] SEOUL_API_KEY 없음 → 건너뜀 (키 없이 해 보려면 --offline)")
        mark_status("reservations", False, "none", "SEOUL_API_KEY 없음")
        return 1
    mode = "online" if key else "offline-sample"
    log(f"[예약] {mode}")
    try:
        got = fetch_online(key, a.detail_limit) if key else fetch_offline()
    except Exception as e:  # 실패하면 마지막 성공본을 그대로 둔다
        log(f"[예약] 실패: {e}")
        mark_status("reservations", False, mode, str(e)[:200])
        return 1
    classes = {}
    for r in got["rows"]:
        classes[r["cls"]] = classes.get(r["cls"], 0) + 1
    write_json(CACHE / "reservations.json", {
        "fetched": fmt_dt(now_kst()), "mode": mode, "total_reported": got["total"],
        "classes": dict(sorted(classes.items(), key=lambda x: -x[1])), "rows": got["rows"],
    })
    mark_status("reservations", True, mode, count=len(got["rows"]))
    log(f"[예약] {len(got['rows'])}건 저장 · 소분류 {len(classes)}종: " + ", ".join(f"{k} {v}" for k, v in classes.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
