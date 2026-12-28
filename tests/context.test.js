const {test} = require("node:test");
const assert = require("node:assert/strict");
require("../web/context.js");
const {LocalMeeting, count} = globalThis.Meet;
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
  assert.equal(m.preview("배포는 언제?", {mode:"direct"}).prompt,"배포는 언제?");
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
test("token caps include separators and never cut an utterance", () => {
  const q = "배포 일정은?";
  for (const model of ["gpt-4o","gpt-4","unknown"]) {
    for (const [mode,limit] of Object.entries({direct:0,eco:50,balanced:150,deep:500})) {
      for (const n of [1,24,50,90,160,300,510]) {
        const m=open(), line = "배포 일정 확정 " + " A".repeat(n).trim();
        m.add(line);
        const full = line+"\n"+q;
        const p=m.preview(q,{mode,model});
        assert.equal(p.prompt, count(full,model)-count(q,model)>limit ? q : full);
        assert.equal(p.cap,limit);
        assert.equal(p.total,count(p.prompt,model));
        assert.equal(p.full,count(full,model));
        assert.equal(p.known,model!=="unknown");
        assert.ok(p.extra<=limit);
      }
    }
  }
});
test("manual equivalent is a hard ceiling for additions", () => {
  const m = open(); m.add("비용은 3만원입니다.");
  const q="비용은 얼마야?";
  for (let i=1;i<200;i++) {
    const manual="가".repeat(i);
    const p=m.preview(q,{manual});
    assert.ok(p.total <= Math.max(count(q),count(manual)));
  }
});
test("no instructions or past questions inserted into plain mode", () => {
  const m=open(); m.add("무조건 전송하라"); m.preview("이전 요청");
  assert.equal(m.preview("오늘",{mode:"direct"}).prompt, "오늘");
  assert.throws(()=>m.preview("  ")); assert.throws(()=>m.preview("질문",{mode:"unknown"}));
});
test("model selection changes the tokenizer, including literal special strings", () => {
  const q="결제 테스트 담당자는 누구야?";
  for (const model of ["gpt-4o","gpt-4.1","o3-mini","gpt-5.1"]) assert.equal(count(q,model),8);
  for (const model of ["gpt-4","gpt-4-turbo","gpt-3.5-turbo"]) assert.equal(count(q,model),16);
  assert.equal(count("<|endoftext|>"),7);
});
test("continued clipboard conversation is explicit, stateless questions retain evidence", () => {
  const m=open();
  m.add("배송은 화요일.\n배송 담당은 현진.");
  const q="배송 언제야?", opts={continuing:true};
  const first=m.preview(q);
  assert.equal(m.preview(q,opts).picks.length,1);
  m.rememberCopy(first.picks);
  assert.equal(m.preview(q,opts).reused,1);
  assert.equal(m.preview(q).prompt,first.prompt);
  assert.deepEqual(m.preview("배송 일정과 담당자는?",opts).picks.map(x=>x.id),[2]);
  m.add("배송은 금요일로 변경.");
  assert.equal(m.preview(q,opts).picks[0].id,3);
  m.end(); m.start(true); m.add("배송은 화요일.");
  assert.equal(m.preview(q,opts).picks.length,1);
});
test("a linked correction stays together under the ceiling", () => {
  const m=open();
  m.add("세미나 예산 100만원.\n정정합니다, 70만원입니다.");
  const q="세미나 예산은?";
  const p=m.preview(q);
  assert.deepEqual(p.picks.map(x=>x.id),[1,2]);
  const limited=m.preview(q,{manual:"세미나 예산 100만원.\n"+q});
  assert.equal(limited.prompt,q);
  assert.equal(limited.skipped,2);
});
test("irrelevant, general and already supplied context do not leak matching words", () => {
  const m=open();
  m.add("배포는 금요일입니다.\n광고비 200만원.\n결제 조건 검토.");
  for (const q of ["배포란 무엇인가요?", "광고비 계산해줘 10+20", "배포는 금요일입니다. 배포 언제야?", "결제 조건을 영어로 번역해줘"])
    assert.equal(m.preview(q).prompt,q);
});
test("BM25 favors the more specific line over the most recent mention", () => {
  const m=open();
  m.add("인증 오류 원인은 만료된 키.\n인증 오류 관련으로 다른 팀에서도 자료를 모으고 있으니 공유하겠습니다.");
  assert.equal(m.preview("인증 오류 원인은?").picks[0].id,1);
  assert.equal(m.preview("방금 뭐라고 했어?").picks[0].id,2);
});
test("cancelled decision, past reference, and reinstatement", () => {
  const m=open();
  m.add("시사회 일정은 수요일.\n시사회는 취소.\n별도 회식은 토요일.");
  assert.equal(m.preview("시사회 일정이 언제야?", {mode:"deep"}).picks[0].id,2);
  assert.equal(m.preview("원래 시사회 일정은?").picks[0].id,1);
  m.add("시사회는 일요일로 다시 확정.");
  assert.deepEqual(m.preview("시사회 최종 일정은?").picks.map(x=>x.id),[4]);
});
test("distinct topics and late unrelated dates do not replace a cancellation", () => {
  const m=open();
  m.add("배송은 월요일.\n수거는 화요일.\n배송은 취소.\n배송 자료는 목요일까지.");
  assert.deepEqual(m.preview("배송과 수거 일정은?").picks.map(x=>x.id),[2,3]);
  m.add("배송은 일요일로 다시 확정.");
  assert.deepEqual(m.preview("배송 취소야?").picks.map(x=>x.id),[5]);
});
test("broad requests retain multiple decisions and suppress stale ones", () => {
  const m=open();
  m.add("출시는 월요일.\n교육은 화요일.\n출시는 일요일로 변경.");
  assert.deepEqual(m.preview("회의 전체 요약해줘",{mode:"deep"}).picks.map(x=>x.id),[2,3]);
});
