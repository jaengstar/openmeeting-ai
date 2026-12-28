"use strict";

// Selected evidence remains in picks. Only rewrite a small set of affirmative
// endings for the optional Eco preview. Never infer facts or split clauses.
function compact(body) {
  if (/[?!"'“”‘’]|않|없|아니|아닌|아닙|아님|안된|불가|금지|말고|보류|미정|잠정|검토 중|논의 중|예정|가능성|추정|안\s|다면|경우|조건|(?:^|\s)못/.test(body))
    return body;
  const phrase = body
    .replace(/^(?:음,|네,|자,|어,)\s+/, "")
    .replace(/([가-힣0-9])입니다[.]?$/, "$1")
    .replace(/([가-힣]+)(?:이|가) 맡(?:기로 했어요|기로 했습니다|아요|습니다)[.]?$/, "$1 담당")
    .replace(/(취소|변경|연기|확정)(?:합니다|할게요|해요|됐어요|됐습니다)[.]?$/, "$1")
    .replace(/로 바뀌었어요[.]?$/, "로 변경")
    .replace(/([가-힣])\.$/, "$1")
    .replace(/(담당자|마감일|수량|시간|진행자|기한|예산|비용|장소|일정|시연일|가격|날짜|인원|담당)(은|는|을|를) /gu,"$1 ");
  return phrase || body;
}
module.exports = {compact};
