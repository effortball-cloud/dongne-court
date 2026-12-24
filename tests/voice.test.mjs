// 말로 찾기 문장 시험: node --test tests/voice.test.mjs   (오늘을 2026-12-25 금요일로 고정)
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const { parse } = createRequire(import.meta.url)("../web/src/voice.js");

const gus = ["강남구", "강동구", "강서구", "광진구", "구로구", "동대문구", "마포구", "서대문구", "성동구", "송파구", "양천구", "중구", "중랑구"];
const PLACES = "서울숲 농구장 성동구 성수동1가 / 장충테니스장 중구 장충동 / 잠실유수지 송파구 잠실동 / 마포구민체육센터 / 보라매공원 / 망원한강공원 / 목동테니스장 양천구 / 신도림테니스장 / 탁구장";
const ctx = { today: "2026-12-25", gus, hit: s => PLACES.includes(s) };
const none = { sp: [], conds: [], day: null, gu: "", q: "", near: false, dropped: [] };
const day = (d, eve = false) => ({ conds: ["day"], day: { d, eve } });

const CASES = {
  "토요일 저녁 성동구 농구장": { sp: ["basketball"], gu: "성동구", ...day("2026-12-26", true) },
  "토요일저녁성동구농구장": { sp: ["basketball"], gu: "성동구", ...day("2026-12-26", true) },
  "성동구에서 토요일 저녁 7시에 농구할 수 있는 곳 찾아줘.": { sp: ["basketball"], gu: "성동구", ...day("2026-12-26", true) },
  "오늘 저녁 배드민턴 칠 데 있어?": { sp: ["badminton"], conds: ["tonight"] },
  "퇴근하고 풋살할 곳": { sp: ["soccer"], conds: ["tonight"] },
  "이번 주말 마포 무료 농구장": { sp: ["basketball"], conds: ["weekend", "free"], gu: "마포구" },
  "주말 저녁 테니스": { sp: ["tennis"], conds: ["weekend", "night"] },
  "토요일이나 일요일에 축구": { sp: ["soccer"], conds: ["weekend"] },
  "내일 테니스 예약 가능한 곳": { sp: ["tennis"], conds: ["day", "open"], day: { d: "2026-12-26", eve: false } },
  "일요일": day("2026-12-27"),
  "금요일 야구": { sp: ["baseball"], ...day("2026-12-25") },
  "다음 주 토요일 야구장": { sp: ["baseball"], ...day("2027-01-02") },
  "다음 주 월요일 농구": { sp: ["basketball"], ...day("2026-12-28") },
  "1월 3일 축구장": { sp: ["soccer"], ...day("2027-01-03") },
  "모레 저녁 농구": { sp: ["basketball"], ...day("2026-12-27", true) },
  "비 와도 되는 배드민턴장": { sp: ["badminton"], conds: ["in"] },
  "실내 말고 야외 테니스장": { sp: ["tennis"], conds: ["out"] },
  "농구나 풋살 되는 데": { sp: ["basketball", "soccer"] },
  "장충 테니스장 자리 있어?": { sp: ["tennis"], conds: ["open"], gu: "all", q: "장충" },
  "잠실역 근처 농구장": { sp: ["basketball"], gu: "all", q: "잠실" },
  "성수동 농구장": { sp: ["basketball"], gu: "all", q: "성수동" },
  "보라매 공원 농구장": { sp: ["basketball"], gu: "all", q: "보라매공원" },
  "마포구민체육센터": { gu: "all", q: "마포구민체육센터" },
  "서울숲 농구장": { sp: ["basketball"], gu: "all", q: "서울숲" },
  "서울에서 야간 조명 있는 농구장": { sp: ["basketball"], conds: ["night"], gu: "all" },
  "내 주변 농구장": { sp: ["basketball"], gu: "all", near: true },
  "강남역 근처 풋살장": { sp: ["soccer"], gu: "강남구" },
  "중구 탁구장": { gu: "중구", q: "탁구장" },
  "찜한 곳 중에 지금 접수중인 곳": { conds: ["open", "fav"] },
  // 못 거르는 말은 버리지 않고 알려 준다
  "토요일 아침 10시 성동구 농구장": { sp: ["basketball"], gu: "성동구", ...day("2026-12-26"), dropped: ["아침 10시"] },
  "홍대 농구장": { sp: ["basketball"], gu: "all", dropped: ["홍대"] },
  "성동구나 광진구 농구장": { sp: ["basketball"], gu: "성동구", dropped: ["광진구"] },
  "예약 없이 하는 농구장": { sp: ["basketball"], dropped: ["예약 없이"] },
  "2월 30일 농구": { sp: ["basketball"], dropped: ["2월 30일"] },
};
for (const [say, want] of Object.entries(CASES)) test(say, () => {
  const { any, ...got } = parse(say, ctx);
  assert.deepEqual({ ...got, conds: got.conds.sort() }, { ...none, ...want, conds: [...(want.conds || [])].sort() });
  assert.equal(any, true);
});
test("조건이 없는 말", () => { for (const s of ["", "안녕하세요", "음 그러니까", "짜장면 두 그릇"]) assert.equal(parse(s, ctx).any, false, s); });
