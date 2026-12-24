// hk-guide build.mjs를 가져와 고친 것.
// src/ 를 한 파일(dist/index.html)로 합치고, 홈 화면 아이콘·오프라인 캐시·데이터(JSON)를 dist/에 같이 넣는다.
// 실행: node web/build.mjs  →  web/dist/ 를 그대로 정적 호스팅(GitHub Pages·Cloudflare Pages)에 올리면 된다.
// 데이터는 먼저 python pipeline/build.py (--offline) 로 data/out/ 에 만들어 둔다.
// 환경변수(선택): VWORLD_KEY(브이월드 바탕지도, 도메인 제한 필수) · REPORT_URL(제보 구글 폼 주소)
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const dir = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(dir, "..");
const src = f => fs.readFileSync(path.join(dir, "src", f), "utf8");
const DATA = path.join(root, "data", "out");
if (!fs.existsSync(path.join(DATA, "all.json"))) {
  console.error("data/out/all.json 이 없어요. 먼저: python pipeline/build.py --offline");
  process.exit(1);
}

const built = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 16).replace("T", " ") + " KST";
// </script> 가 들어가지 않도록 방어
const safe = s => s.replace(/<\/script/gi, "<\\/script");
// 환경변수 값은 JSON 문자열로만 넣는다 (따옴표·역슬래시 깨짐 방지)
const envStr = k => JSON.stringify(String(process.env[k] || "").trim()).slice(1, -1);
const config = src("config.js")
  .replace("__REPORT_URL__", envStr("REPORT_URL"))
  .replace("__VWORLD_KEY__", envStr("VWORLD_KEY"))
  .replace("__BUILT__", built);

const html = src("index.html")
  .replace("/*STYLE*/", () => src("style.css"))
  .replace("/*CONFIG*/", () => safe(config))
  .replace("/*ICS*/", () => safe(src("ics.js")))
  .replace("/*VOICE*/", () => safe(src("voice.js")))
  .replace("/*APP*/", () => safe(src("app.js")));

const DIST = path.join(dir, "dist");
fs.rmSync(DIST, { recursive: true, force: true });
fs.mkdirSync(DIST, { recursive: true });
fs.writeFileSync(path.join(DIST, "index.html"), html);
// 홈 화면 아이콘·manifest
const PWA = path.join(dir, "pwa");
for (const f of fs.readdirSync(PWA)) fs.copyFileSync(path.join(PWA, f), path.join(DIST, f));
// 데이터 JSON (all.json · meta.json · gu/*.json)
fs.cpSync(DATA, path.join(DIST, "data"), { recursive: true });
// 오프라인 캐시 서비스워커 (빌드 시각이 버전 → 새로 배포하면 캐시가 갈아끼워짐)
fs.writeFileSync(path.join(DIST, "sw.js"), fs.readFileSync(path.join(dir, "sw_offline_template.js"), "utf8").replace("__VERSION__", built)
  .replace("__LIVE_URL__", (src("config.js").match(/LIVE_URL: "([^"]*)"/) || [])[1] || ""));
const kb = f => (fs.statSync(f).size / 1024).toFixed(0) + "KB";
console.log("web/dist/index.html", kb(path.join(DIST, "index.html")), "· data/all.json", kb(path.join(DIST, "data", "all.json")), "·", built,
  process.env.VWORLD_KEY ? "· 브이월드 지도" : "· OpenStreetMap 지도");
