# -*- coding: utf-8 -*-
"""저장소에 쌓인 하루 여러 번의 접수 상태에서 '예약마감 → 접수중'을 찾아 live/seed.json 으로 (한 번만).
Worker 가 처음 돌 때 이 기록을 넣고 시작해, '최근 30일에 다시 열린 횟수'가 0부터 시작하지 않는다.
하루 3~4번 찍은 것이라 실제보다 적게 잡힌다."""
import json
import subprocess
import time

git = lambda *a: subprocess.run(["git", *a], capture_output=True).stdout  # noqa: E731
fid = json.load(open("data/out/svcmap.json", encoding="utf-8"))["svc"]
prev, ev = {}, []
since = int(time.time()) - 30 * 86400
for line in git("log", "--reverse", "--format=%H %ct", "--", "data/cache/reservations.json").decode().split("\n"):
    if not line:
        continue
    h, t = line.split()
    if int(t) < since - 86400:
        continue
    d = json.loads(git("show", f"{h}:data/cache/reservations.json"))
    rows = d if isinstance(d, list) else next(v for v in d.values() if isinstance(v, list))
    for r in rows:
        i, s = r["id"], r["stTxt"]
        if prev.get(i) == "예약마감" and s == "접수중" and i in fid and int(t) >= since:
            ev.append([int(t) * 1000, i, fid[i]])
        prev[i] = s
json.dump(ev, open("live/seed.json", "w", encoding="utf-8"), separators=(",", ":"))
print(len(ev), "건", time.strftime("%m-%d", time.localtime(ev[0][0] / 1000)), "~", time.strftime("%m-%d", time.localtime(ev[-1][0] / 1000)))
