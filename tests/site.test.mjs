// node --test tests/site.test.mjs : 새 주소가 동네코트 파일만 전달하는지
import test from "node:test";
import assert from "node:assert/strict";
import site from "../site/worker.mjs";

const UP = "https://effortball-cloud.github.io/dongne-court/", NEW = "https://dongne-court.example/";
const sent = [];
globalThis.fetch = async (r) => { sent.push(r.url); return new Response("ok"); };
const go = (u, o) => site.fetch(new Request(u, o));

test("경로와 물음표 뒤를 그대로 전달한다", async () => {
  for (const p of ["", "sw.js", "data/ics/seoul.ics", "?f=ab%20c"]) { await go(NEW + p); assert.equal(sent.at(-1), UP + p); }
});
test("다른 사이트나 다른 저장소로는 못 나간다", async () => {
  for (const p of ["../hk-guide/", "%2e%2e/hk-guide/", "/evil.com/x", "@evil.com/"]) { await go(NEW + p); assert.ok(sent.at(-1).startsWith(UP), sent.at(-1)); }
});
test("보내기 요청은 막고 http는 https로 돌린다", async () => {
  const n = sent.length;
  assert.equal((await go(NEW, { method: "POST", body: "x" })).status, 405);
  const r = await go("http://dongne-court.example/a?b=1");
  assert.equal(r.status, 301); assert.equal(r.headers.get("location"), "https://dongne-court.example/a?b=1");
  assert.equal(sent.length, n);
});
