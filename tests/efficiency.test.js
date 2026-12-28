"use strict";
const assert=require("node:assert/strict");
require("../web/context.js");
for(const model of ["gpt-4o","gpt-4"]) {
  for(const name of ["meetings","holdout"]) {
    const results=[];
    let hits=0, misses=0, unrelated=0;
    for(const {lines,questions} of require("./"+name+".js")) {
      const m=new Meet.LocalMeeting(); m.start(true); m.add(lines.join("\n"));
      for(const [question,reference,ids,facts=[]] of questions) {
        const full=m.preview(question,{model});
        const eco=m.preview(question,{model,compactEco:true});
        assert.equal(eco.total,Meet.count(eco.prompt,model));
        assert.ok(eco.extra<=50);
        if(!ids.length) {assert.equal(eco.prompt,question);unrelated++;continue;}
        const evidence=eco.prompt.slice(0,-question.length);
        const ok=JSON.stringify(eco.picks.map(x=>x.id))===JSON.stringify(ids)
          && facts.every(fact=>evidence.includes(fact));
        if(ok) hits++;
        else {misses++;if(misses<3) console.log("miss",question,eco.prompt);}
        if (!full.skipped) assert.ok(eco.total<=full.total);
        const manual=Meet.count(reference+"\n"+question,model);
        results.push([full.total/manual,eco.total/manual]);
      }
    }
    function stats(i) {
      const a=results.map(r=>r[i]).sort((x,y)=>x-y);
      return {median:(a[Math.floor((a.length-1)/2)]+a[Math.floor(a.length/2)])/2,
              p95:a[Math.ceil(a.length*.95)-1]};
    }
    console.log(model,name,{hits,misses,unrelated,raw:stats(0),compact:stats(1)});
    assert.ok(hits>=results.length*.90);
    assert.ok(stats(1).median<=1.10 && stats(1).p95<=1.25);
  }
}
