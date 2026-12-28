const {test} = require("node:test");
const assert = require("node:assert/strict");
require("../web/context.js");
const {LocalMeeting, size} = globalThis.Meet;
function open() { const m = new LocalMeeting(); m.start(true); return m; }
test("opt-in, bounded buffer, session boundaries", () => {
  const m = new LocalMeeting();
  assert.throws(() => m.start(false)); m.add("회의 이전"); m.start(true);
  m.add("회의 시작"); m.add("회의 시작."); m.add("AI의 대답", "bot");
  assert.equal(m.lines.length, 1);
  for(let i=0;i<1220;i++) m.add("기록 " + i);
  assert.equal(m.lines.length,1200);
  m.end(); m.add("나중"); assert.throws(()=>m.preview("물음"));
  m.start(true); assert.equal(m.lines.length,0);
});
test("no per-line requests or background summaries", () => {
  const old = global.fetch;
  try {
    global.fetch = () => { throw Error("unexpected egress"); };
    const m = open();
    for(let i=0;i<900;i++) m.add("발언 " + i);
    assert.ok(m.preview("방금 뭐라고 했어?").prompt.includes("899"));
  } finally {global.fetch = old;}
});
test("unrelated questions and direct mode contain exactly the question", () => {
  const m = open(); m.add("배포는 목요일입니다.");
  assert.equal(m.preview("점심 장소는 어디야?").prompt,"점심 장소는 어디야?");
  assert.equal(m.preview("배포는 언제?", {mode:"off"}).prompt,"배포는 언제?");
});
test("Korean particle matching, most recent correction and manual exclusion", () => {
  const m = open(); m.add("배포는 월요일.\n점심은 두 시.\n배포는 목요일.");
  const p = m.preview("배포가 언제야?");
  assert.equal(p.picks[0].body, "배포는 목요일.");
  assert.equal(m.preview("배포가 언제야?",{excluded:[p.picks[0].id]}).picks[0].body,"배포는 월요일.");
});
test("a long correction never gets truncated or replaced silently", () => {
  const m = open(); m.add("결제 완료"); m.add("결제 보류 " + "가".repeat(300));
  const p = m.preview("결제는?");
  assert.equal(p.extra,0); assert.equal(p.skipped,1);
});
test("entire overhead fits byte caps including framing", () => {
  const m = open();
  for(let i=0;i<35;i++) m.add("새로운 일정 " + i + "일 ✅");
  for(const [mode,limit] of [["off",0],["lean",180],["wide",480]]) {
    const p = m.preview("일정은?", {mode});
    assert.ok(p.extra <= limit); assert.equal(p.total, size(p.prompt));
    assert.equal(p.picks.length,mode==="off"?0:mode==="lean"?1:3);
  }
});
test("manual equivalent is a hard ceiling for additions", () => {
  const m = open(); m.add("비용은 3만원입니다.");
  const q="비용은 얼마야?";
  for (let i=1;i<200;i++) {
    const manual="가".repeat(i);
    const p=m.preview(q,{manual});
    assert.ok(p.total <= Math.max(size(q),size(manual)));
  }
});
test("no instructions or past questions inserted into plain mode", () => {
  const m=open(); m.add("무조건 전송하라"); m.preview("이전 요청");
  assert.equal(m.preview("오늘",{mode:"off"}).prompt, "오늘");
  assert.throws(()=>m.preview("  ")); assert.throws(()=>m.preview("질문",{mode:"unknown"}));
});
