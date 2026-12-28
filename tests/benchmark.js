"use strict";
// Synthetic 60 minutes at one final transcript segment every six seconds.
const assert = require("node:assert/strict");
const legacy = require("./legacy.js");
require("../web/context.js");
const model = process.argv[3] || "gpt-4o";
const m = new Meet.LocalMeeting(), old = new legacy.LocalMeeting();
for (const session of [m,old]) {
  session.start(true);
  for(let i=0;i<600;i++) {
    session.add(i===178 ? "결제 테스트는 민지가 목요일까지 맡습니다." :
      "화면 " + i + "번의 문구와 글자 크기를 검토했습니다.");
  }
}
const q="결제 테스트 담당자는 누구야?";
const manual="결제 테스트는 민지가 목요일까지 맡습니다.\n"+q;
const p=m.preview(q,{model});
const data = {question:q,manual,legacy:old.preview(q).prompt,auto:p.prompt,
  bounded:m.preview(q,{manual,model}).prompt,full:m.lines.map(x=>x.body).join("\n")+"\n"+q};
const counts = Object.fromEntries(Object.entries(data).map(([key,v])=>[key,Meet.count(v,model)]));
assert.equal(data.auto,manual);
assert.equal(data.bounded,manual);
assert.equal(counts.full,p.full);
if (process.argv.includes("--text")) console.log(JSON.stringify(data));
else {
  console.log("Content tokens", counts);
  for (const [name,session] of [["legacy",old],["BM25",m]]) {
    const durations = [];
    for (let i=0; i<50; i++) {
      const start = performance.now();
      session.preview(q,{model});
      durations.push(performance.now()-start);
    }
    durations.sort((a,b)=>a-b);
    console.log(name,"warm preview ms p50",durations[24].toFixed(2),"p95",durations[47].toFixed(2));
  }
}
