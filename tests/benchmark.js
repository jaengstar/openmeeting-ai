// Synthetic 60 minutes at one final transcript segment every six seconds.
require("../web/context.js");
const m = new Meet.LocalMeeting();
m.start(true);
for(let i=0;i<600;i++) {
  m.add(i===178 ? "결제 테스트는 민지가 목요일까지 맡습니다." :
    "화면 " + i + "번의 문구와 글자 크기를 검토했습니다.");
}
const q="결제 테스트 담당자는 누구야?";
const manual="결제 테스트는 민지가 목요일까지 맡습니다.\n"+q;
const p = m.preview(q);
const bounded = m.preview(q, {manual});
if (bounded.prompt !== manual || !p.prompt.includes("민지") || p.prompt.includes("문구")) throw Error("bad retrieval");
const data = {question:q, manual, lean:p.prompt, bounded:bounded.prompt,
  full:m.lines.map(x=>x.body).join("\n")+"\n"+q};
const sizes = Object.fromEntries(Object.entries(data).map(([key,v])=>[key,Meet.size(v)]));
if(sizes.full !== p.full) throw Error("wrong baseline");
console.log(JSON.stringify(process.argv.includes("--text")?data:sizes));
