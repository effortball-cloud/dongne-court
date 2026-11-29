"""web/dist 를 GitHub Pages 저장소(effortball-cloud/dongne-court, main 브랜치 루트)에 올린다.
실행: node web/build.mjs  →  python web/deploy_pages.py
- 올리는 건 web/dist 뿐이다(수집 코드·.env·원본 응답은 안 올라간다).
- 공개(2027-02-14) 전 미리보기라 검색에 안 잡히게 noindex 를 넣는다. 공개할 때 --public 으로 뺀다.
- 키가 든 값(VWORLD_KEY 등)이 들어 있으면 올리지 않고 멈춘다.
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "web" / "dist"
REPO = ROOT / ".pages"                      # 배포용 git 작업 폴더 (.gitignore)
REMOTE = "https://github.com/effortball-cloud/dongne-court.git"
NAME, MAIL = "effortball-cloud", "285561750+effortball-cloud@users.noreply.github.com"


def git(*a):
    subprocess.run(["git", "-C", str(REPO), *a], check=True)


def main():
    # 2026-11-29부터 저장소에 수집 코드가 올라가고 GitHub Actions(daily.yml)가 수집·빌드·배포한다.
    # 이 스크립트로 화면만 올리면 저장소가 화면 파일로 덮이므로 막는다. 지금 바로 새로 하려면:
    #   gh workflow run daily -R effortball-cloud/dongne-court
    if "--legacy" not in sys.argv:
        sys.exit("자동 갱신(GitHub Actions)으로 바뀌었어요. 지금 바로 새로 하려면: gh workflow run daily -R effortball-cloud/dongne-court")
    if not (DIST / "index.html").exists():
        sys.exit("web/dist 가 없어요. 먼저 node web/build.mjs")
    html = (DIST / "index.html").read_text(encoding="utf-8")
    if re.search(r'VWORLD_KEY:\s*"[^"]+"', html) or "serviceKey" in html:
        sys.exit("화면에 키가 들어 있어요. 키 없이 다시 빌드하세요.")
    if not (REPO / ".git").exists():
        REPO.mkdir(exist_ok=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(REPO)], check=True)
        git("config", "user.name", NAME)
        git("config", "user.email", MAIL)
        git("remote", "add", "origin", REMOTE)
    git("config", "core.autocrlf", "false")  # .ics 는 CRLF 그대로 올라가야 한다(RFC 5545)
    for p in REPO.iterdir():                 # .git 만 남기고 비운 뒤 dist 복사
        if p.name != ".git":
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    shutil.copytree(DIST, REPO, dirs_exist_ok=True)
    (REPO / ".nojekyll").write_text("")
    (REPO / ".gitattributes").write_text("* -text\n")
    if "--public" not in sys.argv:
        idx = REPO / "index.html"
        idx.write_text(idx.read_text(encoding="utf-8").replace(
            "<head>", '<head><meta name="robots" content="noindex">', 1), encoding="utf-8")
    git("add", "-A")
    git("add", "--renormalize", ".")
    if subprocess.run(["git", "-C", str(REPO), "diff", "--cached", "--quiet"]).returncode == 0:
        print("바뀐 것이 없어요.")
        return
    built = re.search(r"\d{4}-\d\d-\d\d \d\d:\d\d KST", html)
    git("commit", "-q", "-m", f"배포 {built.group(0) if built else ''}".strip(),
        "-m", "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>")
    git("push", "-q", "-u", "origin", "main")
    print("올림: https://effortball-cloud.github.io/dongne-court/")


if __name__ == "__main__":
    main()
