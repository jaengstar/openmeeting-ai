const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const mic = fs.readFileSync("web/mic.js","utf8");
function record() {
  const frames = [];
  let Processor;
  vm.runInNewContext(mic, {
    sampleRate:16000,
    AudioWorkletProcessor:class {
      constructor() { this.port = {postMessage: frame => frames.push(frame)}; }
    },
    registerProcessor(name, klass) { Processor=klass; }
  });
  return {frames, processor:new Processor()};
}
test("PTT captures the held interval and flushes only once",()=>{
  const {frames,processor} = record();
  processor.process([[[-2,0,.25,1.5]]]);
  assert.equal(frames.length,0);
  processor.port.onmessage();
  processor.port.onmessage();
  assert.equal(frames.length,1);
  assert.deepEqual(Array.from(frames[0]),[-32767,0,8192,32767]);
});
test("cap at 8 seconds respects the local PCM decoder size limit",()=>{
  const {frames,processor} = record();
  processor.process([[new Float32Array(200000)]]);
  assert.equal(frames[0].byteLength,256000);
  assert.equal(processor.process([]),false);
});
test("mic and tab share a serial decoder; cancelled pending audio never posts", async()=>{
  const app = fs.readFileSync("web/app.js","utf8");
  const sent=[];
  let complete;
  const env = {fetch:(_,opts)=>{
    sent.push(opts.body);
    return new Promise(resolve=>{complete=()=>resolve({ok:true,json:()=>({text:"done"})});});
  }};
  vm.runInNewContext(app.slice(app.indexOf("let sttTail"),app.indexOf("async function drain")),env);
  const ctrl = new AbortController();
  const run = key => env.decodePCM(key,new AbortController().signal);
  const first = run("tab");
  const cancelled = env.decodePCM("cancelled", ctrl.signal);
  const last = run("mic");
  await Promise.resolve();
  ctrl.abort();
  assert.deepEqual(sent,["tab"]);
  complete();
  await first;
  await assert.rejects(cancelled);
  assert.deepEqual(sent,["tab","mic"]);
  complete();
  assert.equal(await last,"done");
});
