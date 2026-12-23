// 알림 Worker 배포: node live/deploy.mjs
// VAPID 서명 키가 .env 에 없으면 한 번 만들어 둔다(바꾸면 기존 구독이 모두 끊기므로 다시 만들지 않는다).
// 비밀값은 wrangler 표준입력으로만 넘기고 화면에 찍지 않는다.
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const dir = path.dirname(fileURLToPath(import.meta.url)), envPath = path.join(dir, "..", ".env");
const env = Object.fromEntries(fs.readFileSync(envPath, "utf8").split(/\r?\n/).filter((l) => /^\w+=/.test(l)).map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1).trim()]));
if (!env.VAPID_JWK) {
  const k = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
  const { kty, crv, x, y, d } = await crypto.subtle.exportKey("jwk", k.privateKey);
  env.VAPID_JWK = JSON.stringify({ kty, crv, x, y, d });
  fs.appendFileSync(envPath, `${fs.readFileSync(envPath, "utf8").endsWith("\n") ? "" : "\n"}VAPID_JWK=${env.VAPID_JWK}\n`);
  console.log("VAPID 키를 새로 만들어 .env 에 넣음");
}
const secrets = { SEOUL_API_KEY: env.SEOUL_API_KEY, VAPID_JWK: env.VAPID_JWK };
const run = (args, input) => {
  const r = spawnSync("npx", ["wrangler", ...args], { cwd: dir, input, encoding: "utf8", shell: true });
  let out = `${r.stdout || ""}${r.stderr || ""}`;
  for (const v of Object.values(secrets)) out = out.replaceAll(v, "***");
  if (r.status !== 0) { console.error(out.slice(-1500)); process.exit(1); }
  return out;
};
const url = (run(["deploy"]).match(/https:\/\/[\w.-]+\.workers\.dev/) || [])[0];
run(["secret", "bulk"], JSON.stringify(secrets));
console.log("배포·비밀값 완료:", url);
