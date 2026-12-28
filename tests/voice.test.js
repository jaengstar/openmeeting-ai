const test = require("node:test");
const assert = require("node:assert/strict");
const Gate = require("../web/voice.js");
function feed(...parts) {
  const out=[];
  const g=new Gate((pcm,tail)=>out.push([pcm.length,tail,pcm[0]]));
  for(const [ms,level] of parts) {
    const data=new Float32Array(ms*16).fill(level);
    for(let i=0;i<data.length;i+=128) g.push(data.subarray(i,i+128));
  }
  return out;
}
test("silence and clicks make no request",()=>{
  assert.deepEqual(feed([12000,0],[60,1],[800,0]),[]);
});
test("200 ms pre-roll, 500 ms pause and exact sample count",()=>{
  assert.deepEqual(feed([1000,0],[400,0.4],[600,0]),[[17600,500,0]]);
});
test("short pause kept; longer pause splits",()=>{
  const out=feed([400,0.1],[300,0],[200,0.1],[500,0],[300,1],[500,0]);
  assert.deepEqual(out,[[22400,500,3277],[12800,500,32767]]);
});
test("long speech bounded to 8 s without dropping samples",()=>{
  const out=feed([18100,1],[500,0]);
  assert.deepEqual(out.map(x=>x[0]),[128000,128000,41600]);
});
test("one simulated hour of silence emits zero segments",()=>{
  let count = 0;
  const gate = new Gate(()=>count++);
  const silence = new Float32Array(16000);
  for(let i=0;i<3600;i++) gate.push(silence);
  assert.equal(count,0);
  assert.ok(gate.length<=3200);
});
