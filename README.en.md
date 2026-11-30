# Dongne Court (working title)

[한국어](README.md) · **English**

A map of **public sports courts in Seoul** that answers one question: *"Where can I play basketball, baseball, futsal or tennis this weekend?"*
Free court locations, the booking status from Seoul's public reservation system, and this weekend's weather, on one screen.
It never takes bookings or payments itself. It always sends you to the official reservation page.

**Live preview:** https://effortball-cloud.github.io/dongne-court/ (UI in Korean, not indexed until the public launch)

## Why this exists

Seoul publishes a lot of open data about public sports facilities, but it is split across several systems: one dataset for reservations, another for the facility list, another for weather. Nobody joins them, so finding "a lit outdoor basketball court near me that's free tonight and won't be rained out" means opening four sites. This project joins them into one static, offline-capable map that refreshes itself with GitHub Actions.

## Features

- **Tonight / This weekend** filters: lighting and night use, indoor vs outdoor, and the rain forecast for that day, so you only see places you can actually play
- **Calendar subscription for booking openings**: pick a district and sport, and new booking-open dates show up in your phone's calendar on their own (static `.ics` files, no app or account)
- **Share links** for a facility card (`?f=<id>`) or a booking calendar (`?gu=<district>&sp=<sport>#cal`)
- **Report a mistake** in one line through a pre-filled form
- **Saved places**: see your favorites together on the map and add all their booking dates to your calendar at once
- Installable PWA, works offline after the first visit

## How it works

```
Seoul Open Data (reservations) ─┐
KSPO facility APIs (facilities) ─┼─► match.py ─► build.py ─► data/out/*.json + ics/ ─► web/build.mjs ─► GitHub Pages
KMA forecast + Seoul air quality ┘     (100 m radius + name similarity + sport)
```

| Path | Content |
|---|---|
| `pipeline/collect_reservations.py` | Seoul public sports facility reservations (OA-2266) |
| `pipeline/collect_facilities.py` | Korea Sports Promotion Foundation facility APIs (Seoul only) |
| `pipeline/collect_weather.py` | Korea Meteorological Administration short-term forecast (grid) + Seoul real-time air quality (by district) |
| `pipeline/match.py` | Joins reservations to the facility master: within 100 m (200 m if names match) + name similarity + sport. Ambiguous pairs go to `curated/match_review.csv` |
| `pipeline/geocode.py` | Finds coordinates for facilities that have none (VWorld address and place search, cached) |
| `pipeline/build.py` | Writes `data/out/all.json`, `meta.json`, `gu/NN.json` |
| `pipeline/ics_feed.py` | Subscribable booking calendars `data/out/ics/*.ics` (static files, so calendar apps re-read them without a server) |
| `pipeline/check_data.py` | Checks for missing coordinates, places outside Seoul or on the Han River, duplicates, sample data leaking in, broken links |
| `curated/curated.json` | Courts checked by hand (hoops, lighting, surface, date checked). Template in `curated/checklist.md` |
| `web/` | The PWA front end (adapted from [hk-guide](https://github.com/effortball-cloud/hk-guide)) |
| `.github/workflows/daily.yml` | Scheduled collect → build → deploy |

Refresh schedule (KST): reservations daily 06:00 and 18:00, weather and air quality daily 05:00 and 17:00, facility list every Monday 04:30. If a collection run fails, the last good data is published.

## Run it without any API key

```bash
python pipeline/build.py --offline     # collect (samples) → match → data/out/*.json → checks
node web/build.mjs                     # web/src → web/dist
cd web/dist && python -m http.server 8000
```

Without keys it runs on real responses saved with Seoul Open API's public `sample` key (`raw_samples/`, 5 rows per sport) plus a tiny fake example (`samples/example/`). A "sample data" banner is shown on screen.

## Real data

```bash
SEOUL_API_KEY=... DATA_GO_KR_KEY=... python pipeline/build.py --collect
```

Keys are read from environment variables only and never written to code, the page or logs. If a key is missing, that collection step is skipped. Fake data is never mixed in. In GitHub Actions the keys live in repository secrets (`SEOUL_API_KEY`, `DATA_GO_KR_KEY`, `VWORLD_KEY`).

## Tests

```bash
python -m unittest discover -s tests -v
```

Covers matching, calendar feeds, the pipeline, and UI checks with Playwright (375 px mobile with 44 px touch targets, 1280 px desktop, color contrast 4.5:1).

## Contributing

Wrong location, closed court, missing hoop? Open an [issue](https://github.com/effortball-cloud/dongne-court/issues). Pull requests that add hand-checked courts to `curated/curated.json` (template: `curated/checklist.md`) are very welcome. English or Korean is fine.

## License and sources

- Code: [MIT](LICENSE) · data and content terms: [DATA_LICENSE.md](DATA_LICENSE.md)
- Hand-checked court data (`curated/`): [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- Data collected from public sources (`data/`, `raw_samples/`) stays under its providers' terms: Seoul Open Data Plaza (KOGL Type 1, attribution required) and data.go.kr (Korea Sports Promotion Foundation, Korea Meteorological Administration)
- Map: © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors · [Leaflet](https://leafletjs.com/)

Made by hwarang
