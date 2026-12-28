"use strict";

// Match question wording and spoken answers on a shared set of attributes.
const attributes = {
  owner: /담당|책임자|맡|누가|누구|진행자|진행합|오너|[가-힣]{2,4}[이가] (?:작성|준비|검토|진행|처리|관리|발표|수행|제작|확인|배포)/,
  date: /일정|기한|마감|날짜|[가-힣]일(?:은|이|을|$)|일시|시각|언제|몇\s*시|시간|요일|내일|모레|오늘|[0-9]+\s*(?:월|일|시|분)|오전|오후/,
  cost: /금액|비용|예산|가격|얼마|총액|단가|유료|무료|[0-9]+\s*[천만억]?\s*원/,
  count: /인원|수량|몇\s*(?:명|개|건|대)|[0-9]+\s*(?:명|개|건|대|ms|%)/,
  place: /장소|어디|위치|강당|창고|회의실/,
  status: /취소|철회|보류|폐기|무산|중단|왜|사유|이유/
};
const fields = text => Object.keys(attributes).filter(k => attributes[k].test(text));
const correction = /정정|변경|바뀌|연기|수정|확정|앞당|전환|줄입|대신|취소|철회|보류|폐기|무산|중단/;
const cancelled = /취소|철회|보류|폐기|무산|중단/;
const historical = /원래|당초|최초|처음|전임|예전|초기|기존|변경\s*전|정정\s*전|이전\s*결정/;
const compare = /전후|이력|변천|어떻게\s*바뀌|무엇에서/;
const recent = /방금|직전|마지막|최근|just now|last point/;
const standalone = /^(?:회의와?\s*무관|일반적으로)|(?:란|이란)\s*무엇|날씨|뜻[이가 ]|작성법|하는\s*법|방법\s*알려|추천해|예시를?\s*만들|번역해|맞춤법|계산해/;
const filler = /^(?:알려|어떻게|관련|회의$|전체$|모두$|내용|얘기|우리|최종|최근|방금|직전|지금|아까|당초|처음|원래|기존|예전|최초|초기|전임|정리|요약|결정|바뀌|바뀐|변경|정정|확정|사항|전후|비교|얼마|언제|누구|누가|어디|무슨|어떤|뭐|맡|했|하나|인가|됐|the$|what$|when$|who$|how$|where$)/;
const attributeWord = /^(?:담당자?|책임자|진행자|일정|마감일?|기한|일시|날짜|시각|시간|장소|위치|예산|금액|비용|가격|총액|수량|인원|취소|사유|이유|왜|유료|무료|몇|오너)$/;

function words(key) {
  return key.split(" ").map(w => w.length < 3 ? w.replace(/^([앱웹팀봇])(?:은|는|이|가|을|를)$/,"$1") :
    w.replace(/(?:에서는|에서|까지|으로|이랑|하고|인가요|이야|야|은|는|이|가|을|를|에|도|로|와|과|랑)$/u,""))
    .filter(w => w && !filler.test(w));
}
function grams(word) {
  const result = [];
  for (let i=0; i<word.length-1; i++) result.push(word.slice(i,i+2));
  return result;
}
function terms(list) {
  // Prefixes keep word matches separate from overlapping Hangul bigrams.
  return list.flatMap(w => /^[가-힣]+$/.test(w) ? [w,...grams(w).map(g=>"#"+g)] : [w]);
}

function documentFor(line, previous) {
  const implicit = /^(?:정정(?:할게요|합니다)?|아니(?:요|고|라)?|취소(?:합니다|할게요)?|그건|그거는)(?: |$)/.test(line.key);
  const parent = implicit && previous && !previous.parent ? previous : null;
  const list = words(line.key);
  const freq = new Map();
  for (const k of terms(list)) freq.set(k,(freq.get(k)||0)+1);
  // A correction without its own subject needs the preceding statement for interpretation.
  if (parent) for (const k of parent.freq.keys()) if (!freq.has(k)) freq.set(k,1);
  const tags = fields(line.key);
  // A named subject scopes a cancellation or date to its own agenda item.
  const subject = line.key.match(/^(.{1,36}?)(?:은|는|이|가|을|를)(?: |$)/)?.[1];
  const head = parent?.head ?? (subject ? words(subject).filter(w=>!attributeWord.test(w)) : []);
  const cancel = cancelled.test(line.key) && !/취소\s*(?:안|아니|하지 않|철회)|취소되지 않/.test(line.key);
  return {line, parent:parent?.line, head, freq, length:Math.max(1,list.length),
    tags:tags.length ? tags : parent?.tags || [], cancel, changed:correction.test(line.key)};
}

function bm25(docs, query) {
  const n = docs.length;
  const avg = docs.reduce((sum,d)=>sum+d.length,0)/n;
  const weights = new Map();
  for (const key of new Set(terms(query))) {
    const df = docs.reduce((sum,d)=>sum+Number(d.freq.has(key)),0);
    const idf = Math.log(1+(n-df+0.5)/(df+0.5));
    weights.set(key,idf*(key.startsWith("#") ? 0.45 : 1));
  }
  const k1 = 1.2, b = 0.75;
  return d => {
    let score = 0;
    for (const [key,idf] of weights) {
      const tf = d.freq.get(key) || 0;
      score += idf * tf * (k1+1) / (tf + k1*(1-b+b*d.length/avg));
    }
    return score;
  };
}

function matches(d, word) {
  if (d.freq.has(word)) return true;
  if (!/^[가-힣]{2,}$/.test(word)) return false;
  const parts = grams(word);
  return parts.filter(g=>d.freq.has("#"+g)).length >= Math.ceil(parts.length/2);
}

function retrieve(docs, key) {
  if (!docs.length || (standalone.test(key) && !/회의에서|논의|합의|결정한/.test(key))) return [];
  // Resolve explicit parallel topics independently (e.g. 배송과 수거 날짜).
  const pair = key.match(/^(\S+?)(?:과|와|랑|이랑) (\S+)( .+)$/);
  if (pair && !attributeWord.test(pair[1]) && !attributeWord.test(words(pair[2])[0])) {
    return [...new Set([pair[1],pair[2]].flatMap(topic=>select(docs,topic+pair[3])))]
      .sort((a,b)=>a.id-b.id);
  }
  return select(docs,key);
}

function select(docs, key) {
  const list = words(key);
  const topics = list.filter(w=>!attributeWord.test(w) && (w.length>=2 || /^[앱웹팀봇a-z0-9]$/.test(w)));
  const wanted = fields(key);
  const history = compare.test(key);
  const past = historical.test(key) && !history;
  const now = recent.test(key);
  const broad = /요약|전체|정리|결정 사항|모두/.test(key);
  const rank = bm25(docs,list);
  const latest = docs.at(-1).line.id;
  const rows = docs.map(d=>{
    const hits = topics.filter(w=>matches(d,w)).length;
    const age = latest-d.line.id;
    return {d, hits, score:rank(d)+(now?4:0.6)/(1+age)};
  });
  const best = Math.max(...rows.map(r=>r.hits));
  // Do not match a different agenda just because it also has a date or owner.
  if (!best && topics.length && !now) return [];
  if (!best && !wanted.length && !broad && !now) return [];
  const pool = rows.filter(r=>r.hits===best);
  const picks = [];
  function include(d) {
    for (const line of [d.parent,d.line]) if (line && !picks.includes(line)) picks.push(line);
  }
  if (broad && !past && !history) {
    // Keep different decisions, even when the last statement is a correction.
    const relevant = pool.filter(({d})=>!wanted.length || d.cancel || wanted.some(f=>d.tags.includes(f)));
    const current = new Map();
    for (const row of relevant) {
      const {d} = row;
      const subject = d.head.join(" ");
      const group = subject && d.tags.length ? subject+"|"+d.tags.join() : d.line.id;
      if (d.cancel && subject) {
        for (const [id,r] of current) if (r.d.head.join(" ")===subject) current.delete(id);
      }
      current.set(group,row);
    }
    for (const {d} of [...current.values()].sort((a,b)=>b.score-a.score).slice(0,6)) include(d);
    return picks.sort((a,b)=>a.id-b.id);
  }

  const scoped = pool.filter(({d})=>!d.head.length ||
    d.head.every(w=>topics.some(t=>t.includes(w))));
  for (const field of wanted.length ? wanted : [null]) {
    const matchesField = ({d})=>!field || d.tags.includes(field) ||
      (!past && (d.cancel || (field==="status" && d.changed)));
    const sameSubject = scoped.filter(matchesField);
    const candidates = sameSubject.length ? sameSubject : pool.filter(matchesField);
    if (!candidates.length) continue;
    if (past || history) include(candidates[0].d);
    if (past) continue;
    const last = candidates.at(-1).d;
    // For a named attribute, resolve revisions before ranking: an implicit
    // replacement need not repeat the exact terms of the original statement.
    if (history || last.changed || (field && best && sameSubject.length)) include(last);
    else include(candidates.sort((a,b)=>b.score-a.score)[0].d);
  }
  return picks.sort((a,b)=>a.id-b.id);
}

module.exports = {documentFor, retrieve, bm25, words};
