// 동네코트 알림 Worker: 서울 공공서비스예약(체육) 상태를 1분마다 일부씩 읽어, 바뀐 것을 구독자에게 웹 푸시로 알린다.
// 저장하는 것: 푸시 주소와 고른 시설 id뿐. 이름·전화번호·위치는 받지 않는다. 알림을 끄면 바로 지운다.
import { DurableObject } from "cloudflare:workers";
import past from "./seed.json";
import { json, makeLive } from "./store.mjs";

export default {
  async fetch(req, env) {
    const origin = req.headers.get("origin") || "";
    const ok = env.SITE_ORIGIN.split(" ").includes(origin) || /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(origin);
    const cors = ok ? { "access-control-allow-origin": origin, "access-control-allow-headers": "content-type", "access-control-allow-methods": "GET,POST", "access-control-max-age": "86400", vary: "origin" } : {};
    if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: cors });
    const { pathname } = new URL(req.url);
    if (!pathname.startsWith("/api/")) return new Response("dongne-court live", { headers: { "x-robots-tag": "noindex" } });
    if (req.method === "POST" && !ok) return json({ error: "origin" }, 403);
    const res = await env.LIVE.get(env.LIVE.idFromName("seoul")).fetch(req);
    const h = new Headers(res.headers); for (const [k, v] of Object.entries(cors)) h.set(k, v);
    return new Response(res.body, { status: res.status, headers: h });
  },
  // 하루 몇 번 깨워서 알람이 끊기지 않았는지 본다
  async scheduled(_e, env) { await env.LIVE.get(env.LIVE.idFromName("seoul")).fetch("https://x/api/health"); },
};

export class Live extends makeLive(DurableObject, past) {}
