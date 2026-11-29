"""동네코트 파이프라인 공통 도구.

- API 키는 환경변수(SEOUL_API_KEY, DATA_GO_KR_KEY)로만 읽는다. 코드·로그·결과 파일에 키를 남기지 않는다.
- 시간은 모두 한국 시간(KST, UTC+9). 한국은 서머타임이 없어 고정 오프셋으로 충분하다.
- 내려받은 원본(raw_samples/, data/cache/raw/)은 믿지 않는 데이터로 다룬다: JSON으로만 읽고 실행하지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
# DC_DATA_DIR 를 주면 data/ 대신 그 폴더에 쓴다 → 테스트(--offline)가 실데이터를 덮어쓰지 않게
_DATA_ENV = os.environ.get("DC_DATA_DIR", "").strip()
DATA = Path(_DATA_ENV) if _DATA_ENV else ROOT / "data"
CACHE = DATA / "cache"
OUT = DATA / "out"
RAW_SAMPLES = ROOT / "raw_samples"          # 서울 Open API sample 키로 받은 실제 응답(5건씩)
EXAMPLE = ROOT / "samples" / "example"      # 키 없이 돌릴 때 쓰는 작은 예시 데이터(가짜 표시 붙음)
CURATED = ROOT / "curated"
REVIEW_CSV = (DATA / "match_review.csv") if _DATA_ENV else (CURATED / "match_review.csv")

UA = "dongne-court-pipeline/0.1 (+public data, non-commercial)"

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


# ── 시간 ──
def now_kst() -> datetime:
    """테스트·재현용으로 DC_NOW=2026-11-22T18:00 같이 넣으면 그 시각을 '지금'으로 쓴다."""
    fixed = os.environ.get("DC_NOW", "").strip()
    if fixed:
        return parse_dt(fixed) or datetime.now(KST)
    return datetime.now(KST)


def parse_dt(s) -> datetime | None:
    """'2025-12-02 09:00:00.0' / '2025-12-02 09:00' / '2025-12-02' / '2026-11-22T18:00' → KST datetime."""
    if not s:
        return None
    s = str(s).strip().replace("T", " ")
    s = re.sub(r"\.\d+$", "", s)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y%m%d%H%M", "%Y%m%d"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=KST)
        except ValueError:
            continue
    return None


def fmt_dt(dt: datetime | None) -> str | None:
    """화면·JSON용 'YYYY-MM-DDTHH:MM' (KST, 시간대 표기 없이)."""
    return dt.astimezone(KST).strftime("%Y-%m-%dT%H:%M") if dt else None


# ── 파일 ──
def read_json(p: Path, default=None):
    try:
        with open(p, encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def write_json(p: Path, obj, compact: bool = False) -> None:
    """임시 파일에 쓴 뒤 바꿔 끼운다 → 중간에 실패해도 마지막 성공본이 남는다."""
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def short_hash(*parts) -> str:
    return hashlib.sha1("|".join(str(x) for x in parts).encode("utf-8")).hexdigest()[:10]


# ── 키·네트워크 ──
def _read_dotenv(path: Path, name: str) -> str | None:
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.strip().startswith(name + "="):
            v = line.split("=", 1)[1].strip().strip('"').strip("'")
            return v or None
    return None


def env_key(name: str) -> str | None:
    """환경변수 → 이 폴더 .env → (공공데이터포털 키만) 빌라판독기 .env 순서로 찾는다. .env 는 git 제외."""
    v = os.environ.get(name, "").strip()
    if v:
        return v
    v = _read_dotenv(ROOT / ".env", name)
    if v:
        return v
    if name == "DATA_GO_KR_KEY":  # 공공데이터포털 키는 사람당 하나 — 빌라판독기에 넣은 키를 읽기만 함
        return _read_dotenv(ROOT.parent / "villa-check" / ".env", name)
    return None


def redact(url: str) -> str:
    """로그에 키가 찍히지 않게 가린다."""
    url = re.sub(r"(openapi\.seoul\.go\.kr:8088/)[^/]+", r"\1***", url)
    url = re.sub(r"(serviceKey=)[^&]+", r"\1***", url, flags=re.I)
    return url


def http_get(url: str, timeout: int = 30, retries: int = 3, wait: float = 2.0) -> bytes:
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            # 키 문제(403 SERVICE_KEY_IS_NOT_REGISTERED 등)는 다시 불러도 같으니 바로 멈추고 이유를 남긴다
            body = e.read()[:400].decode("utf-8", "replace")
            m = re.search(r"(SERVICE_KEY_IS_NOT_REGISTERED_ERROR|LIMITED_NUMBER_OF_SERVICE_REQUESTS[A-Z_]*|[A-Z_]{12,}_ERROR)", body)
            last = f"HTTP {e.code}" + (f" {m.group(1)}" if m else "")
            if e.code not in (429, 500, 502, 503, 504):
                break
            log(f"  재시도 {i + 1}/{retries}: {redact(url)} ({last})")
            time.sleep(wait * (i + 2))       # 429·503은 조금 더 기다린다
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            log(f"  재시도 {i + 1}/{retries}: {redact(url)} ({type(e).__name__})")
            time.sleep(wait * (i + 1))
    raise RuntimeError(f"요청 실패: {redact(url)} ({last})")


def http_json(url: str, **kw):
    raw = http_get(url, **kw)
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        # data.go.kr은 키 오류 등을 XML로 돌려줄 때가 있다
        txt = raw[:300].decode("utf-8", "replace")
        raise RuntimeError(f"JSON이 아닌 응답: {redact(url)} → {txt}")


def data_go_kr_url(base: str, params: dict, key: str) -> str:
    """data.go.kr 키는 '인코딩 키'(%가 들어 있음)와 '디코딩 키' 둘 다 받는다. 두 번 인코딩되지 않게 처리."""
    k = key if "%" in key else urllib.parse.quote(key, safe="")
    return f"{base}?serviceKey={k}&" + urllib.parse.urlencode(params)


def log(msg: str) -> None:
    print(msg, flush=True)


# ── 상태 기록 (데이터가 멈출 때 화면에 '점검 중' 띄우기용) ──
def mark_status(source: str, ok: bool, mode: str, note: str = "", count: int | None = None) -> None:
    p = CACHE / "status.json"
    st = read_json(p, {}) or {}
    prev = st.get(source, {})
    now = fmt_dt(now_kst())
    st[source] = {
        "ok": ok,
        "mode": mode,
        "tried": now,
        "last_ok": now if ok else prev.get("last_ok"),
        "note": note,
        "count": count if count is not None else prev.get("count"),
    }
    write_json(p, st)


# ── 지리 ──
def haversine_m(a, b) -> float:
    (la1, lo1), (la2, lo2) = a, b
    r = 6371008.8
    p1, p2 = math.radians(la1), math.radians(la2)
    dp, dl = p2 - p1, math.radians(lo2 - lo1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def to_ll(lat, lng):
    """문자열 좌표 → (위도, 경도). 비었거나 한국 밖이면 None. 위경도가 뒤바뀐 경우도 바로잡는다."""
    try:
        la, lo = float(str(lat).strip()), float(str(lng).strip())
    except (TypeError, ValueError):
        return None
    if 120 < la < 135 and 30 < lo < 45:
        la, lo = lo, la
    if not (33.0 < la < 39.5 and 124.0 < lo < 132.0):
        return None
    return (round(la, 6), round(lo, 6))


SEOUL_BBOX = (37.413, 126.734, 37.716, 127.270)   # 남, 서, 북, 동 (서울시 경계를 감싸는 사각형)


def in_seoul_bbox(ll) -> bool:
    s, w, n, e = SEOUL_BBOX
    return bool(ll) and s <= ll[0] <= n and w <= ll[1] <= e


SEOUL_GU = [
    "종로구", "중구", "용산구", "성동구", "광진구", "동대문구", "중랑구", "성북구", "강북구", "도봉구",
    "노원구", "은평구", "서대문구", "마포구", "양천구", "강서구", "구로구", "금천구", "영등포구", "동작구",
    "관악구", "서초구", "강남구", "송파구", "강동구",
]


def gu_from_text(*texts) -> str | None:
    for t in texts:
        if not t:
            continue
        for g in SEOUL_GU:
            # '중구'는 '강중구' 같은 오탐이 없지만 '서울 중구'처럼 앞에 공백/시작이 오는 경우만 인정
            if g == "중구":
                if re.search(r"(^|[\s>(])중구($|[\s)])", t):
                    return g
            elif g in t:
                return g
    return None


# ── 기상청 격자 (위경도 → nx, ny) : 기상청 단기예보 활용가이드의 Lambert 정각원추 변환 ──
def kma_grid(lat: float, lng: float) -> tuple[int, int]:
    RE, GRID, SLAT1, SLAT2, OLON, OLAT, XO, YO = 6371.00877, 5.0, 30.0, 60.0, 126.0, 38.0, 43, 136
    DEGRAD = math.pi / 180.0
    re_ = RE / GRID
    slat1, slat2, olon, olat = SLAT1 * DEGRAD, SLAT2 * DEGRAD, OLON * DEGRAD, OLAT * DEGRAD
    sn = math.tan(math.pi * 0.25 + slat2 * 0.5) / math.tan(math.pi * 0.25 + slat1 * 0.5)
    sn = math.log(math.cos(slat1) / math.cos(slat2)) / math.log(sn)
    sf = math.tan(math.pi * 0.25 + slat1 * 0.5)
    sf = math.pow(sf, sn) * math.cos(slat1) / sn
    ro = math.tan(math.pi * 0.25 + olat * 0.5)
    ro = re_ * sf / math.pow(ro, sn)
    ra = math.tan(math.pi * 0.25 + lat * DEGRAD * 0.5)
    ra = re_ * sf / math.pow(ra, sn)
    theta = lng * DEGRAD - olon
    if theta > math.pi:
        theta -= 2.0 * math.pi
    if theta < -math.pi:
        theta += 2.0 * math.pi
    theta *= sn
    x = math.floor(ra * math.sin(theta) + XO + 0.5)
    y = math.floor(ro - ra * math.cos(theta) + YO + 0.5)
    return int(x), int(y)


# ── 종목 ──
SPORTS = {
    "basketball": {"n": "농구", "ic": "🏀"},
    "baseball": {"n": "야구", "ic": "⚾"},
    "soccer": {"n": "풋살·축구", "ic": "⚽"},
    "tennis": {"n": "테니스", "ic": "🎾"},
    "badminton": {"n": "배드민턴", "ic": "🏸"},
    "etc": {"n": "기타", "ic": "🏃"},
}
_SPORT_WORDS = [
    ("basketball", ("농구",)),
    ("baseball", ("야구", "티볼")),
    ("soccer", ("풋살", "축구")),
    ("tennis", ("테니스", "정구")),
    ("badminton", ("배드민턴",)),
]
# 서울 예약 소분류(MINCLASSNM) → 종목. 체육관·다목적은 서비스명을 한 번 더 본다.
CLASS_SPORT = {
    "농구장": "basketball", "야구장": "baseball", "축구장": "soccer", "풋살장": "soccer",
    "테니스장": "tennis", "배드민턴장": "badminton",
}


def sport_from_text(*texts) -> str | None:
    t = " ".join(x for x in texts if x)
    for key, words in _SPORT_WORDS:
        if any(w in t for w in words):
            return key
    return None


def sport_of_reservation(min_class: str, svc_name: str) -> str:
    if min_class in CLASS_SPORT:
        return CLASS_SPORT[min_class]
    return sport_from_text(svc_name) or "etc"


# ── 예약 상태 (화면 app.js의 stateOf와 같은 규칙) ──
STATE_LABEL = {"soon": "접수예정", "open": "접수중", "full": "예약마감", "closed": "접수종료", "paused": "일시중지", "info": "안내중"}


def reservation_state(stat_txt: str, rb: datetime | None, re_: datetime | None, now: datetime) -> str:
    stat_txt = (stat_txt or "").strip()
    if rb and now < rb:
        return "soon"
    if re_ and now > re_:
        return "closed"
    if stat_txt == "접수중":
        return "open"
    if stat_txt in ("예약마감", "마감"):
        return "full"
    if stat_txt in ("접수종료", "예약종료"):
        return "closed"
    if "중지" in stat_txt:                      # 실데이터: '예약일시중지'
        return "paused"
    return "info"
