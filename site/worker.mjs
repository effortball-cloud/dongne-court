// 새 주소(dongne-court.hwarang-app.workers.dev): GitHub Pages에 올라간 화면과 자료를 그대로 전달한다.
// 배포는 지금처럼 GitHub Actions 한 곳에서만 하고, 두 주소가 같은 내용을 보여 준다.
// shortcut: 파일 하나마다 Cloudflare 무료 한도(계정 전체 하루 10만 건)를 쓴다. 방문이 늘면 Workers 정적 파일로 바꾼다.
const UPSTREAM = "https://effortball-cloud.github.io/dongne-court";

export default {
  async fetch(req) {
    if (req.method !== "GET" && req.method !== "HEAD") return new Response("", { status: 405, headers: { allow: "GET, HEAD" } });
    const { protocol, host, pathname, search } = new URL(req.url);
    if (protocol === "http:") return Response.redirect(`https://${host}${pathname}${search}`, 301);
    return fetch(new Request(UPSTREAM + pathname + search, req), { redirect: "follow" });
  },
};
