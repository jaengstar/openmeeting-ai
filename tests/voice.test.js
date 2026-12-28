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
test("200 ms pre-roll, 400 ms pause and exact sample count",()=>{
  assert.deepEqual(feed([1000,0],[400,0.4],[600,0]),[[16000,400,0]]);
});
test("short pause kept; longer pause splits",()=>{
  const out=feed([400,0.1],[300,0],[200,0.1],[500,0],[300,1],[500,0]);
  assert.deepEqual(out,[[20800,400,3277],[12800,400,0]]);
});
test("long speech bounded to 8 s without dropping samples",()=>{
  const out=feed([18100,1],[500,0]);
  assert.deepEqual(out.map(x=>x[0]),[128000,128000,59200]);
});
test("one simulated hour of silence emits zero segments",()=>{
  let count = 0;
  const gate = new Gate(()=>count++);
  const silence = new Float32Array(16000);
  for(let i=0;i<3600;i++) gate.push(silence);
  assert.equal(count,0);
  assert.ok(gate.length<=3200);
});
test("quiet speech after silence triggers once, low background does not",()=>{
  assert.equal(feed([2000,.001],[400,.004],[600,.001]).length,1);
  assert.deepEqual(feed([10000,.001]),[]);
});
test("end a long segment on a natural pause before the hard cut",()=>{
  const out=feed([6700,.1],[220,0],[2400,.2],[600,0]);
  assert.equal(out.length,2);
  assert.ok(out[0][0]>=6700*16 && out[0][0]<=6920*16);
  assert.ok(out[0][1]>=160);
});
test("keep a short final syllable with context, never emit overlap alone",()=>{
  const out=feed([8000,.2],[80,.4],[600,0]);
  assert.equal(out.length,2);
  assert.equal(out[1][2],6553);
  assert.equal(feed([8000,.2],[600,0]).length,1);
});
test("close within 400 ms of the final voiced frame",()=>{
  assert.equal(feed([1000,.3],[400,0]).length,1);
});
test("only forced splits replay the last 600 ms; reconstruct input exactly",()=>{
  const chunks=[];
  const g=new Gate((pcm,tail,overlap)=>chunks.push({pcm,overlap}));
  const samples=Float32Array.from({length:16*17300},(_,i)=>i<16*16900?.2+(i%71)*.01:0);
  g.push(samples);
  assert.deepEqual(chunks.map(c=>c.overlap),[false,true,true]);
  const rebuilt=chunks.flatMap(({pcm,overlap})=>Array.from(pcm.subarray(overlap?9600:0)));
  assert.deepEqual(rebuilt, Array.from(samples,x=>Math.round(x*32767)));
});
test("flush keeps speech in progress and drops noise",()=>{
  const out=[], g=new Gate(pcm=>out.push(pcm.length));
  g.push(new Float32Array(16000).fill(.2));
  g.flush();
  assert.deepEqual(out,[16000]);
  g.push(new Float32Array(3000));
  g.flush();
  assert.deepEqual(out,[16000]);
  assert.equal(g.length,0);
});
