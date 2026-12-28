"use strict";
const assert = require("node:assert/strict");
const meetings = require("./meetings.js");
const {documentFor, bm25, words} = require("../web/search.js");
const legacy = require("./legacy.js");
require("../web/context.js");

function evaluate(model="gpt-4o",mode="eco") {
  const cases = [];
  for (const {lines,questions} of meetings) {
    const old = new legacy.LocalMeeting(), m = new Meet.LocalMeeting();
    for (const index of [old,m]) {
      index.start(true);
      index.add(lines.join("\n"));
      assert.deepEqual(index.lines.map(x=>x.body), lines);
    }
    const docs = m.lines.map(line=>documentFor(line));
    for (const [question, background, gold] of questions) {
      const manual = [background,question].filter(Boolean).join("\n");
      const reference = [...gold.map(i=>lines[i-1]),question].join("\n");
      const before = old.preview(question);
      // Isolate lexical BM25 top-1 from attribute, correction, and budget rules.
      const score = bm25(docs,words(question.toLowerCase().replace(/[^\p{L}\p{N}]+/gu," ").trim()));
      const top = docs.map(d=>({line:d.line,score:score(d)})).sort((a,b)=>b.score-a.score || b.line.id-a.line.id)[0];
      const topHit = top.score>0 && top.line.id===gold[0];
      const p = m.preview(question,{mode,model});
      assert.ok(p.extra<=Meet.budgets[mode] && p.total===Meet.count(p.prompt,model));
      cases.push({question,manual,reference,full:lines.join("\n")+"\n"+question,
        single:gold.length===1,topHit,legacy:before.prompt,auto:p.prompt,input:p.input,total:p.total,extra:p.extra,
        fullTokens:p.full,hit:p.prompt===reference,oldHit:before.prompt===reference,skipped:p.skipped});
    }
  }
  return cases;
}
module.exports = {evaluate,meetings};

if (require.main===module) {
  const cases = evaluate(process.argv[3],process.argv[4]);
  if (process.argv.includes("--text")) console.log(JSON.stringify(cases));
  else {
    const facts = cases.filter(c=>c.question!==c.reference);
    const single = facts.filter(c=>c.single);
    console.log("Single-line questions", single.length,"legacy",single.filter(c=>c.oldHit).length,
      "lexical BM25",single.filter(c=>c.topHit).length,"BM25 + rules",single.filter(c=>c.hit).length);
    const misses = facts.filter(c=>!c.hit);
    console.log(meetings.length,"meetings,",cases.length,"questions. Exact evidence:",
      "legacy",facts.filter(c=>c.oldHit).length,"BM25 + rules",facts.length-misses.length,"/",facts.length);
    for (const c of cases.filter(c=>!c.hit)) console.log(c.question, "=>",c.auto.split("\n").slice(0,-1),"expected",c.reference.split("\n").slice(0,-1));
    assert.ok(meetings.length>=20 && facts.length>=100 && misses.length<=facts.length*0.10);
    assert.ok(cases.every(c=>c.question!==c.reference || c.hit));
  }
}
