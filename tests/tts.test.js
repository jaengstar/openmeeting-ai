const {test}=require("node:test");
const assert=require("node:assert/strict");
const {Queue,sentences,spoken}=require("../web/tts.js");
const tick=()=>new Promise(r=>setImmediate(r));

test("decimal split across deltas and a final unpunctuated line",()=>{
  const one=sentences("요율은 2.");
  assert.equal(one.parts.length,0);
  const two=sentences(one.buffer+"5%입니다. 확인!");
  assert.deepEqual(two.parts,["요율은 2.5%입니다.","확인!"]);
  assert.deepEqual(sentences("마지막",true).parts,["마지막"]);
  assert.equal(spoken("GPT API 비용 12,000원, 5%"), "지피티 에이피아이 비용 12000원, 5 퍼센트");
});
test("first sentence starts before the last, serial playback",async()=>{
  let release;
  const audio=[];
  const q=new Queue({synthesize:async text=>text,play:text=>{
    audio.push(text);return new Promise(resolve=>release=resolve);
  },stop:()=>{},done:()=>audio.push("done"),fail:assert.fail});
  const a=q.begin();
  a.chunk("하나. 둘");
  await tick();
  assert.deepEqual(audio,["하나."]);
  a.end(); release();await tick();
  assert.deepEqual(audio,["하나.","둘"]);
  release();await tick();
  assert.equal(audio[2],"done");
});
test("discard late audio and stale deltas when interrupted",async()=>{
  const audio=[];
  const q=new Queue({synthesize:async text=>text,play:text=>audio.push(text),
    stop:()=>audio.push("stop"),done:()=>audio.push("done"),fail:assert.fail});
  const old=q.begin();
  old.chunk("이전! 남은 문장!");
  const current=q.begin();
  old.chunk("늦은 문장!"); old.end();
  current.chunk("다음");current.end();
  await tick();
  assert.deepEqual(audio,["stop","다음","done"]);
});
test("output failure does not replay or reroute",async()=>{
  const seen=[];
  const q=new Queue({synthesize:async text=>text,play:async text=>{seen.push(text);throw Error();},
    stop:()=>{},done:assert.fail,fail:()=>seen.push("fail")});
  const a=q.begin();
  a.chunk("첫째! 둘째!");a.end();
  await tick();
  assert.deepEqual(seen,["첫째!","fail"]);
});
