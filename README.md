# 동네코트 (가칭)

[English](README.en.md) · **한국어**

"이번 주말 어디서 농구·야구·풋살 할 수 있지?"에 답하는 **서울 공공 체육시설 지도**.
무료 코트 위치, 공공서비스예약 접수 상태, 이번 주말 날씨를 한 화면에. 예약·결제는 하지 않고 항상 원래 예약 사이트로 보낸다.
ROOKIE B와는 별개의 독립 서비스. 시설 데이터는 `data/out/gu/*.json`으로 따로 있어 나중에 링크 한 줄로 연결할 수 있다.

## MVP 기능 (2026-11-23 개편)

- **오늘 저녁 / 이번 주말** 칩: 조명·야간 이용, 실내외, 그날 비 예보로 '지금 칠 수 있는 곳'만
- **접수일 캘린더 구독**: 고른 구·종목의 새 접수일이 폰 캘린더에 저절로 들어옴(앱 설치·가입 없음)
- **공유 링크**: 시설 카드 `?f=<id>`, 접수 달력 `?gu=<구>&sp=<종목>#cal`
- **제보**: 무엇이 틀렸는지 고르고 한 줄 → 구글 폼 미리 채운 주소(`REPORT_URL`, 없으면 보내기 잠김)
- **찜한 곳 묶음**: 지도에서 모아 보기, 접수일 한꺼번에 캘린더
- 유사 서비스 조사·차별점·뺀 것: `Desktop/claude/공공데이터_서비스4종/2026-11-23_MVP_개편/C_동네코트_MVP.md`

## 말로 찾기 (2026-12-25, 시험판)

- 검색창 마이크 → "토요일 저녁 성동구 농구장" → 구·종목·날짜 조건이 저절로 골라진다
- 소리 → 글자는 브라우저 받아쓰기(Web Speech API, 한국어). 글자 → 조건은 `web/src/voice.js`의 규칙. 동네코트 서버로는 아무것도 안 보낸다
- 알아듣는 말: 오늘·내일·모레·요일·다음 주·N월 N일·주말, 저녁(18시부터), 구, 시설 자료에 있는 동네·시설 이름, 종목, 무료·실내·실외·야간·접수중·찜·내 주변. 못 거른 말(아침, 자료에 없는 동네)은 "빼고 찾았어요"로 알려 준다
- 받아쓰기가 없는 브라우저(파이어폭스 등)에서는 마이크 대신 돋보기
- 시험: `node --test tests/voice.test.mjs`(문장 35개), `test_ui_mvp.py`의 `test_say`

## 디자인 '코트 도면' (2026-11-23 개편)

- 브랜드는 먹(#141a17)과 콘크리트 바탕(#eef0ec) 두 색. 색은 종목만 쓴다(실제 바닥색: 농구 주황·야구 흙·풋살 잔디·테니스 하드코트 파랑·배드민턴 보라·기타 회색)
- 시설 카드 맨 위에 그 종목 코트를 위에서 본 흰 선 그림(`app.js`의 `COURT`). 종목 아이콘은 이모지 대신 같은 굵기 선 아이콘(`index.html`의 `s-*`)
- 글꼴 원티드 산스 한 가지(jsDelivr), 지도는 회색으로 눌러 종목색 핀이 뜨게. 핀: 네모 = 예약, 동그라미 = 무료, 검은 점 = 지금 접수중
- 지도 아래 서랍(몇 곳·한 문장·내 주변·목록·날씨 한 줄)이 목록으로 펼쳐진다. 탭바는 떠 있는 알약
- 앱 아이콘 원본 `web/icon_src/icon.svg` → `python web/icon_src/make_icons.py`
- 진단·전후 사진: `Desktop/claude/동네코트_디자인개편_2026-11-23/`

## 키 없이 돌려 보기

```bash
python pipeline/build.py --offline     # 수집(예시) → 매칭 → data/out/*.json → 검사
node web/build.mjs                     # web/src → web/dist (한 파일 index.html + 데이터 + 오프라인 캐시)
cd web/dist && python -m http.server 8000
```

키가 없으면 서울 Open API `sample` 키로 받아 둔 실제 응답(`raw_samples/`, 종목별 5건)과 작은 가짜 예시(`samples/example/`)로 돈다. 화면 위에 '예시 화면' 띠가 뜬다.

## 실데이터

```bash
SEOUL_API_KEY=... DATA_GO_KR_KEY=... python pipeline/build.py --collect
```

키는 환경변수로만 읽는다(코드·화면·로그에 안 남김). 키가 없는 수집은 건너뛰고 가짜를 섞지 않는다. 자세한 건 `docs/사용자_할일.md`, 데이터 필드는 `docs/data_spec.md`.

## 공개 링크·자동 갱신 (2026-11-29)

https://dongne-court.hwarang-app.workers.dev/ (2026-12-25부터. `site/worker.mjs`가 GitHub Pages 내용을 그대로 전달, 옛 주소 https://effortball-cloud.github.io/dongne-court/ 도 같은 내용으로 열려 있음) — 저장소 `effortball-cloud/dongne-court`(공개)에 수집 코드가 올라가 있고, GitHub Actions(`.github/workflows/daily.yml`)가 수집 → 빌드 → GitHub Pages 배포를 한다. 키는 저장소 Secrets(SEOUL_API_KEY·DATA_GO_KR_KEY·VWORLD_KEY)에만 있다. 화면에는 브이월드 키를 넣지 않고(OSM 지도), 정식 공개(2027-02-14) 전이라 noindex.

| 무엇 | 언제(한국 시간) |
|---|---|
| 예약 정보 | 매일 06:00 · 18:00 |
| 날씨·미세먼지 | 매일 05:00 · 17:00 |
| 시설 목록 | 매주 월 04:30 |

GitHub 예약 실행은 몇 분~수십 분 늦을 수 있다. 수집이 실패하면 마지막 성공 데이터로 올리고 실패 메일이 온다. 지금 바로 새로 하려면:

```bash
gh workflow run daily -R effortball-cloud/dongne-court
```

Actions가 데이터를 저장소에 커밋하므로 PC에서 고치기 전에 `git pull`을 먼저 한다. 예전 `web/deploy_pages.py`(화면만 올리기)는 저장소를 덮으므로 막아 두었다. 공개 저장소에 안 올리는 것: `.env`, `docs/사용자_할일.md`, `docs/ui/`(사진), 로그.

## 자리·접수 알림 (2026-12-24)

- `live/` 는 따로 도는 Cloudflare Worker(dongne-court-live)다. 서울 공공서비스예약 상태를 1분마다 200건씩 읽어(한 바퀴 약 4분) 마감됐던 예약이 다시 열리거나 접수가 시작되면 고른 시설의 구독자에게 웹 푸시를 보낸다.
- 저장하는 것은 푸시 주소와 고른 시설 id뿐이다. 알림을 끄거나 주소가 죽으면 지운다.
- 푸시에는 내용을 싣지 않는다. 서비스워커가 `/api/inbox` 에서 글을 받아 띄운다.
- 배포는 `node live/deploy.mjs`. 서명 키(VAPID_JWK)는 `.env` 에 한 번만 만들어지고, 바꾸면 기존 구독이 모두 끊긴다.
- 상태 확인은 https://dongne-court-live.hwarang-app.workers.dev/api/health . `ok` 가 false 면 20분 넘게 한 바퀴를 못 돈 것이다.
- `live/seed.json` 은 11-30부터 쌓인 갱신 기록에서 뽑은 '다시 열린 예약' 363건이다(`live/seed.py`, 한 번만).
- 시험은 `node --test tests/live.test.mjs`.

## 구조

| 경로 | 내용 |
|---|---|
| `pipeline/collect_reservations.py` | 서울 체육시설 공공서비스예약(OA-2266) 전체 + 새 서비스 상세 |
| `pipeline/collect_facilities.py` | 국민체육진흥공단 전국체육시설·배드민턴 시설 API (서울만) |
| `pipeline/collect_weather.py` | 기상청 단기예보(격자 단위) + 서울 실시간 대기환경(구별) |
| `pipeline/match.py` | 예약 ↔ 시설 마스터 매칭: 좌표 100m(이름 같으면 200m) + 이름 유사도 + 종목, 애매한 건 `curated/match_review.csv` |
| `pipeline/geocode.py` | 좌표 없는 시설을 브이월드 주소→좌표·장소 검색으로 찾기 (`VWORLD_KEY`, 결과 캐시) |
| `pipeline/build.py` | 합치기 → `data/out/all.json`·`meta.json`·`gu/NN.json` |
| `pipeline/ics_feed.py` | 접수 시작 구독 캘린더 `data/out/ics/*.ics`(서울·구 × 종목, 정적 파일이라 서버 없이 캘린더 앱이 다시 읽음) |
| `pipeline/check_data.py` | 좌표 없음·서울 밖·한강 위·중복·예시 섞임·링크 검사 |
| `curated/curated.json` | 직접 확인한 코트(골대·조명·바닥·확인일). 양식 `curated/checklist.md` |
| `web/` | hk-guide의 build.mjs·src·sw_offline_template.js를 복사해 고친 화면 (PWA·오프라인) |
| `tests/` | `test_match.py` · `test_ics.py` · `test_pipeline.py` · `test_ui_375.py`(Playwright, 44px 터치 포함) · `test_ui_desktop.py`(1280px 카드 패널 열린 채 확대 버튼) · `test_feeds.py`(구독 캘린더·중기예보) · `test_ui_mvp.py`(오늘 저녁·이번 주말, 구독, 공유, 제보, 찜 묶음) · `test_ui_qa.py`(11-24 검수: 뒤로가기·서랍 끌기·같은 자리 핀·새로고침·날씨 없음·빈 검색·첫 진입) · `test_ui_tokens.py`(색 대비 4.5:1) · `ui_shots.py`(화면 점검 스크린샷 → `docs/ui/`, `--mvp` 는 새 기능 화면) |
| `.github/workflows/daily.yml` | 자동 갱신·배포 (2026-11-29 켬) |

## 테스트

```bash
python -m unittest discover -s tests -v
```

## 매칭 검토

`curated/match_review.csv`를 엑셀로 열어 `확인` 칸에 Y(같은 곳)/N(다른 곳)을 적고 다시 빌드하면 그대로 따른다.

## 출처

코드는 [MIT](LICENSE), 직접 확인한 코트 자료(`curated/`)는 CC BY 4.0. 서울 열린데이터광장(공공누리 제1유형), 공공데이터포털(국민체육진흥공단·기상청), 지도 © OpenStreetMap 기여자 · Leaflet. 만든 사람: hwarang
