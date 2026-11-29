"""예약 데이터와 시설 마스터를 '같은 시설'로 묶는다.

규칙 (기획서 7장)
- 예약 서비스는 장소명(PLACENM '공원>코트' 의 앞부분)이 같고 400m 안이면 한 시설로 묶는다.
- 시설 마스터 1곳 ↔ 예약 시설 1곳: 좌표 100m 안 + 이름 유사도 0.6 이상이면 자동으로 합친다.
  이름이 거의 같고(0.9↑) 종목도 맞으면 200m까지 자동. 종목이 다르면 유사도를 절반으로 깎는다(실데이터 반영 2026-11-23).
- 애매한 것(100m 안인데 유사도 0.3~0.6, 100~300m인데 유사도 0.8 이상, 후보가 둘 이상 비슷함)은
  합치지 않고 curated/match_review.csv 로 뽑는다. 그 파일의 '확인' 칸에 Y(같은 곳)/N(다른 곳)을 적으면 다음 빌드부터 따른다.
"""
from __future__ import annotations

import csv
import re
from difflib import SequenceMatcher
from pathlib import Path

from common import haversine_m, short_hash

AUTO_DIST, AUTO_SIM = 100.0, 0.6
AUTO_FAR_DIST, AUTO_FAR_SIM = 200.0, 0.9   # 이름이 거의 같고 종목도 맞으면 200m까지 자동(데이터마다 좌표가 조금씩 다름)
SPORT_MISMATCH = 0.5                        # 종목이 다르면(장충리틀야구장 ↔ 장충테니스장) 유사도를 깎는다
REVIEW_SIM_NEAR = 0.3
FAR_DIST, FAR_SIM = 300.0, 0.8
AMBIGUOUS_GAP = 0.1
GROUP_DIST = 400.0

# 이름에서 떼어내고 비교할 흔한 말 (긴 것부터 지운다)
GENERIC = sorted([
    "서울특별시", "서울시", "서울", "구립", "시립", "국립",
    "근린공원", "체육공원", "어린이공원", "한강공원", "생태공원", "공원", "유원지",
    "물재생센터", "문화체육센터", "국민체육센터", "체육센터", "스포츠센터", "복지관", "관리사무소", "센터",
    "인조잔디축구장", "천연잔디축구장", "인조잔디", "천연잔디", "축구장", "풋살장", "풋살경기장", "농구장", "야구장", "리틀야구장",
    "테니스장", "테니스코트", "배드민턴장", "족구장", "배구장", "게이트볼장", "다목적구장", "다목적경기장", "다목적운동장",
    "실내체육관", "체육관", "운동장", "경기장", "구장", "코트", "생활체육", "체육시설", "시설", "실내", "실외", "야외",
    "주간", "야간", "평일", "주말", "공휴일",
], key=len, reverse=True)
_PUNCT = re.compile(r"[\s\-_·.,/\\()\[\]{}<>~:;'\"!?@#$%^&*+=|○●◎■□▶▷※]+")


def norm_name(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"\d{4}년", "", s)
    return _PUNCT.sub("", s)


def core_name(s: str) -> str:
    n = norm_name(s)
    for w in GENERIC:
        n = n.replace(w, "")
    return re.sub(r"\d+(번|호|면)?", "", n)


def name_sim(a: str, b: str) -> float:
    na, nb = norm_name(a), norm_name(b)
    if not na or not nb:
        return 0.0
    best = SequenceMatcher(None, na, nb).ratio()
    ca, cb = core_name(a), core_name(b)
    if ca and cb:
        if ca == cb:
            return 1.0
        if min(len(ca), len(cb)) >= 2 and (ca in cb or cb in ca):
            best = max(best, 0.9)
        best = max(best, SequenceMatcher(None, ca, cb).ratio())
    elif min(len(na), len(nb)) >= 3 and (na in nb or nb in na):
        best = max(best, 0.85)
    return round(best, 3)


def parent_of(place: str) -> str:
    return (place or "").split(">")[0].strip()


def child_of(place: str) -> str:
    parts = (place or "").split(">")
    return parts[1].strip() if len(parts) > 1 else ""


# ── 예약 서비스 → 예약 시설 묶기 ──
def group_reservations(rows: list) -> list:
    groups = {}
    for r in rows:
        k = (parent_of(r.get("place")) or r.get("name") or "?", r.get("area") or "")
        groups.setdefault(k, []).append(r)
    out = []
    for (parent, area), rs in sorted(groups.items()):
        # 같은 이름이라도 400m 넘게 떨어지면 다른 시설 (단순 연결 묶기)
        clusters = []
        for r in rs:
            if not r.get("ll"):
                continue
            hit = [c for c in clusters if any(haversine_m(r["ll"], x["ll"]) <= GROUP_DIST for x in c)]
            if hit:
                merged = [x for c in hit for x in c] + [r]
                clusters = [c for c in clusters if c not in hit] + [merged]
            else:
                clusters.append([r])
        nocoord = [r for r in rs if not r.get("ll")]
        if not clusters:
            clusters = [nocoord]
        else:
            clusters[0] += nocoord       # 좌표 없는 서비스는 같은 이름의 첫 묶음에 붙인다
        for i, c in enumerate(clusters):
            lls = [x["ll"] for x in c if x.get("ll")]
            ll = [round(sum(p[0] for p in lls) / len(lls), 6), round(sum(p[1] for p in lls) / len(lls), 6)] if lls else None
            key = f"{parent}|{area}" + (f"|{ll[0]:.3f},{ll[1]:.3f}" if len(clusters) > 1 and ll else "")
            subs = sorted({child_of(x.get("place")) for x in c if child_of(x.get("place"))})
            out.append({"key": key, "id": "s_" + short_hash(key), "name": parent, "subs": subs,
                        "ll": ll, "lls": lls, "area": area, "rows": c, "sps": sorted({x.get("sp") or "etc" for x in c})})
    return out


def dist_to(m_ll, fac) -> float | None:
    if not m_ll or not fac.get("lls"):
        return None
    return min(haversine_m(m_ll, p) for p in fac["lls"])


def sport_ok(m_sp, fac) -> bool:
    sps = set(fac.get("sps") or [])
    return (not m_sp) or m_sp == "etc" or not sps or m_sp in sps or sps <= {"etc"}


def sim_to(m_name: str, fac, m_sp=None) -> float:
    names = [fac["name"]] + fac.get("subs", []) + [f"{fac['name']} {s}" for s in fac.get("subs", [])]
    s = max(name_sim(m_name, n) for n in names)
    return s if sport_ok(m_sp, fac) else round(s * SPORT_MISMATCH, 3)


# ── 시설 마스터 ↔ 예약 시설 ──
def load_overrides(path: Path) -> dict:
    """match_review.csv 의 '확인' 칸 (Y/N) → {(마스터id, 예약시설key): True/False}"""
    out = {}
    if not path.exists():
        return out
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            v = (row.get("확인") or "").strip().upper()
            if v in ("Y", "N") and row.get("master_id") and row.get("res_key"):
                out[(row["master_id"], row["res_key"])] = (v == "Y")
    return out


def match(masters: list, res_facs: list, overrides: dict | None = None):
    """반환: links {마스터id: 예약시설key}, review [검토 행], stats"""
    overrides = overrides or {}
    links, review = {}, []
    stats = {"auto": 0, "confirmed": 0, "review": 0, "rejected": 0, "alone": 0}
    for m in masters:
        cands = []
        for fac in res_facs:
            d = dist_to(m.get("ll"), fac)
            if d is None or d > FAR_DIST:
                continue
            cands.append((sim_to(m["name"], fac, m.get("sp")), d, fac))
        # 사람이 확인한 결정이 먼저
        decided = [(s, d, f) for s, d, f in cands if (m["id"], f["key"]) in overrides]
        yes = [(s, d, f) for s, d, f in decided if overrides[(m["id"], f["key"])]]
        if yes:
            links[m["id"]] = yes[0][2]["key"]
            stats["confirmed"] += 1
            review.append(review_row(m, yes[0], "확인됨", "Y"))
            continue
        rejected = {f["key"] for s, d, f in decided if not overrides[(m["id"], f["key"])]}
        for s, d, f in decided:
            if f["key"] in rejected:
                review.append(review_row(m, (s, d, f), "확인됨", "N"))
        cands = [c for c in cands if c[2]["key"] not in rejected]
        if not cands:
            stats["rejected" if rejected else "alone"] += 1
            continue
        cands.sort(key=lambda c: (-(c[0] - c[1] / 1000), c[1]))   # 이름이 비슷하면 가까운 쪽 먼저(1km당 유사도 1 차감)
        s, d, f = cands[0]
        near_rivals = [c for c in cands[1:] if c[1] <= AUTO_DIST and s - c[0] < AMBIGUOUS_GAP]
        if not near_rivals and ((d <= AUTO_DIST and s >= AUTO_SIM) or (d <= AUTO_FAR_DIST and s >= AUTO_FAR_SIM)):
            links[m["id"]] = f["key"]
            stats["auto"] += 1
        elif (d <= AUTO_DIST and s >= REVIEW_SIM_NEAR) or (d <= FAR_DIST and s >= FAR_SIM):
            reason = "후보 여럿" if near_rivals and s >= AUTO_SIM else ("100m 밖" if d > AUTO_DIST else "이름 다름")
            review.append(review_row(m, (s, d, f), reason, ""))
            for c in near_rivals:
                review.append(review_row(m, c, "후보 여럿", ""))
            stats["review"] += 1
        else:
            stats["alone"] += 1
    return links, review, stats


REVIEW_COLS = ["확인", "판단", "마스터_시설명", "마스터_주소", "예약_장소명", "예약_구", "거리m", "이름유사도",
               "master_id", "res_key"]


def review_row(m, cand, reason, confirm):
    s, d, f = cand
    return {"확인": confirm, "판단": reason, "마스터_시설명": m["name"], "마스터_주소": m.get("addr") or "",
            "예약_장소명": f["name"] + (f" ({', '.join(f['subs'][:4])})" if f.get("subs") else ""),
            "예약_구": f.get("area") or "", "거리m": round(d), "이름유사도": s, "master_id": m["id"], "res_key": f["key"]}


def write_review(path: Path, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    seen, uniq = set(), []
    for r in rows:
        k = (r["master_id"], r["res_key"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    uniq.sort(key=lambda r: (r["확인"] != "", r["판단"], -float(r["이름유사도"])))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:      # 엑셀에서 한글이 안 깨지게 BOM
        w = csv.DictWriter(f, fieldnames=REVIEW_COLS)
        w.writeheader()
        w.writerows(uniq)


def dedupe_masters(masters: list) -> tuple[list, int]:
    """전국체육시설과 배드민턴 API에 같은 곳이 두 번 나오는 경우(실측 85쌍): 이름이 같고 50m 안이면 하나로.
    먼저 나온 것(전국체육시설)을 남기고, 비어 있는 칸(운영시간·이용료·코트 수·실내외 등)만 채운다."""
    kept, merged = [], 0
    for m in masters:
        nm = norm_name(m["name"])
        if m.get("ll"):
            twin = next((k for k in kept if k.get("ll") and norm_name(k["name"]) == nm
                         and haversine_m(k["ll"], m["ll"]) <= 50), None)
        else:   # 좌표가 없으면 이름 + 구가 같을 때 (실측: 온조대왕문화체육관·일자산제1체육관이 두 번씩)
            twin = next((k for k in kept if not k.get("ll") and norm_name(k["name"]) == nm
                         and (k.get("gu") or "") == (m.get("gu") or "")), None)
        if twin is None:
            kept.append(dict(m))
            continue
        merged += 1
        for k, v in m.items():
            if v not in (None, "", []) and twin.get(k) in (None, "", []):
                twin[k] = v
        twin["src2"] = sorted(set(twin.get("src2", [])) | {m["src"]})
        twin["merged_ids"] = twin.get("merged_ids", []) + [m["id"]]
    return kept, merged
