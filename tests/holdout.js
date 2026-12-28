"use strict";
// New controlled fixtures. 35 meetings × 6 questions, not independent human calls.
const topics = "소방훈련 단체사진 개막식 기획전 신제품 물류센터 사내행사 수련회 콘서트 기술발표회 요리교실 네트워킹 시낭송회 체육대회 박람회 간담회 문화행사 시상식 컨퍼런스 독서모임 산책모임 프로토타입 판매전 직원연수 뉴스레터 경진대회 워크북 좌담회 간식행사 심포지엄 스터디 공모전 설명자료 실습교육 졸업식".split(" ");
const names = ["유림","건우","은서","강민","태리","지은","수현"];
const meetings = topics.map((topic,i)=>{
  const person=names[i%7], day=(i%20+2)+"일", first=(i%20+1)+"일", price=(91+i)+"만원";
  const other=topics[(i+1)%topics.length];
  const lines=[
    topic+" 일정은 4월 "+first+"입니다.",
    topic+" 담당자는 "+person+"입니다.",
    other+" 담당자는 지호입니다.",
    topic+" 예산은 "+price+"입니다.",
    topic+" 일정은 4월 "+day+"로 변경됐습니다.",
    other+" 일정은 5월 28일입니다.",
    topic+" 장소는 별관입니다."
  ];
  if(i%2) [lines[1],lines[2]]=[lines[2],lines[1]];
  const questions=[
    [topic+" 담당자가 누구였지?",topic+" 담당 "+person,[i%2?3:2],[person]],
    [topic+" 일정이 언제로 바뀌었어?",topic+" 4월 "+day+"로 변경",[5],["4월 "+day,"변경"]],
    [topic+" 처음 일정은 언제야?",topic+" 4월 "+first,[1],["4월 "+first]],
    [topic+" 예산은 얼마였어?",topic+" 예산 "+price,[4],[price]],
    [topic+" 장소가 어디였어?",topic+" 장소 별관",[7],["별관"]],
    [topic+" 기획서 작성법 알려줘","",[],[]]
  ];
  return {lines,questions};
});
module.exports=meetings;
