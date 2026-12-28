"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {compact} = require("../web/compact.js");
require("../web/context.js");

test("Eco never spends more tokens or rewrites the stored line",()=>{
  const m=new Meet.LocalMeeting();m.start(true);
  m.add("설계 담당자는 연주입니다.");
  for(const mode of Object.keys(Meet.budgets)) {
    const full=m.preview("설계 담당자는 누구야?",{mode});
    const p=m.preview("설계 담당자는 누구야?",{mode,compactEco:true});
    assert.ok(p.total<=full.total);
    assert.equal(full.total-p.total,p.saved);
    if(mode==="eco") {
      assert.match(p.prompt,/설계 담당자 연주/);
      assert.equal(p.picks[0].body,"설계 담당자는 연주입니다.");
    } else assert.equal(p.prompt,full.prompt);
  }
});
test("retain negation, tentative dates, money and cancellation direction",()=>{
  for(const line of ["자재는 취소하지 않습니다.","예산은 1억이 아닙니다.","임시 일정은 보류입니다.",
    "참가비는 무료인가요?","기간은 미정입니다.","취소 안 합니다."])
    assert.equal(compact(line),line);
  assert.match(compact("예산은 1,203.50달러입니다."),/1,203\.50달러/);
  assert.match(compact("상영은 취소합니다."),/취소/);
  assert.match(compact("검수는 금요일에서 토요일로 변경됐습니다."),/금요일에서 토요일로 변경/);
});
