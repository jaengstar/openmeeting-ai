// Three reference questions in each of ten synthetic meetings.
// Each item has a transcript, a user question, the minimal handwritten context and a required fact.
require("../web/context.js");
const topics = [
  ["결제", "민지", "목요일", "35만원"], ["보안", "준호", "금요일", "12만원"],
  ["마케팅", "미영", "수요일", "80만원"], ["디자인", "수진", "월요일", "42만원"],
  ["배송", "지우", "화요일", "16만원"], ["통관", "현아", "금요일", "58만원"],
  ["촬영", "주영", "월요일", "90만원"], ["인프라", "선우", "목요일", "45만원"],
  ["번역", "다현", "화요일", "30만원"], ["채용", "유진", "수요일", "23만원"]
];
const examples = [];
for (let index=0; index<topics.length; index++) {
  const [topic,owner,day,amount] = topics[index];
  const other = topics[(index+1)%topics.length][0];
  const m = new Meet.LocalMeeting();
  m.start(true);
  const lines = [
    topic+" 담당자는 "+owner+"입니다.",
    topic+" 시연일은 "+day+"입니다.",
    topic+" 예산은 "+amount+"입니다."
  ];
  m.add(topic+" 시연일은 일요일입니다.");
  m.add(other+" 담당자는 길동입니다.");
  for (const line of lines) m.add(line);
  m.add(other+" 예산은 99만원입니다.");
  m.add("다음 회의 때 의견을 모읍시다.");
  const refs = [
    [topic+" 담당자는 누구야?",owner],
    [topic+" 시연일은 언제로 바뀌었어?",day],
    [topic+" 예산이 얼마야?",amount]
  ];
  refs.forEach(([question,fact],i) => {
    const answer = m.preview(question);
    examples.push({manual:lines[i]+"\n"+question, auto:answer.prompt, fact,
      hit:answer.picks.some(x=>x.body.includes(fact))});
  });
}
if (process.argv.includes("--text")) console.log(JSON.stringify(examples));
else {
  const errors=examples.filter(x=>!x.hit);
  console.log("Fact hits:",examples.length-errors.length,"/",examples.length);
  if (errors.length) console.log(errors.slice(0,3));
  if (errors.length > 3) process.exitCode=1;
}
