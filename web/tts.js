"use strict";
(() => {
  // Keep a trailing period until the next chunk disambiguates a decimal.
  function sentences(buffer, done=false) {
    const parts = [];
    while (buffer.length) {
      const split = /[!?。！？\n]|\.(?=\s)/u.exec(buffer);
      let length = split ? split.index+1 : done ? buffer.length : 0;
      if (buffer.length > 80 && (!length || length > 80)) {
        const space = buffer.lastIndexOf(" ",80);
        length = space >= 40 ? space : 80;
        if (/[\uD800-\uDBFF]/.test(buffer[length-1])) length--;
      }
      if (!length) break;
      const part = buffer.slice(0,length).trim();
      buffer = buffer.slice(length).trimStart();
      if (part) parts.push(part);
    }
    return {parts,buffer};
  }

  function spoken(text) {
    const terms = {GPT:"지피티",API:"에이피아이",AI:"에이아이",CPU:"씨피유",GPU:"지피유"};
    return text.replace(/https?:\/\/\S+/gi,"링크")
      .replace(/\b(GPT|API|AI|CPU|GPU)\b/gi, x=>terms[x.toUpperCase()])
      .replace(/(\d),(?=\d{3}(?:\D|$))/g,"$1")
      .replace(/(\d)\s*%/g,"$1 퍼센트").replace(/[*#`_]/g,"").trim();
  }

  class Queue {
    constructor(output) {this.output = output;}
    stop() {
      const run = this.run;
      if (!run) return;
      this.run = null;
      run.aborter.abort();
      run.jobs.length=0;
      run.buffer="";
      this.output.stop();
    }
    begin() {
      this.stop();
      const run = this.run = {aborter:new AbortController(),jobs:[],buffer:"",ended:false};
      const feed = (delta,done=false) => {
        if (this.run!==run || run.ended) return;
        const {parts,buffer}=sentences(run.buffer+delta,done);
        run.buffer=buffer;
        run.ended=done;
        run.jobs.push(...parts.map(spoken).filter(Boolean));
        if (run.jobs.length > 50) {
          this.stop(); this.output.fail(Error("long")); return;
        }
        if (!run.playing) this.drain(run);
      };
      return {chunk:feed,end:()=>feed("",true)};
    }
    async drain(run) {
      run.playing=true;
      try {
        while (this.run===run && run.jobs.length) {
          const audio = await this.output.synthesize(run.jobs.shift(),run.aborter.signal);
          if (this.run!==run) return;
          await this.output.play(audio);
        }
        if (this.run===run && run.ended) {
          this.run=null;
          this.output.done();
        }
      } catch(error) {
        if (this.run===run) {this.stop();this.output.fail(error);}
      } finally {run.playing=false;}
    }
  }

  if (typeof module !== "undefined") {module.exports={sentences,spoken,Queue};return;}
  const get = id=>document.getElementById(id);
  let context, source, gain, remote;
  function status(message, playing=false) {
    get("ttsStatus").textContent=message;
    get("ttsStop").disabled=!playing;
  }
  const volume=()=>Number(get("ttsVolume").value)/100;
  const queue = new Queue({
    async synthesize(text,signal) {
      const response=await fetch("/tts",{method:"POST",signal,headers:{
        "Content-Type":"application/json","X-Local-Meeting":"1"
      },body:JSON.stringify({text,rate:Number(get("ttsRate").value)})});
      if (!response.ok) throw Error(response.status===503?"engine":"audio");
      const rate=Number(response.headers.get("X-Sample-Rate"));
      const samples=new Int16Array(await response.arrayBuffer());
      return {pcm:Float32Array.from(samples,n=>n/32768),rate};
    },
    async play({pcm,rate}) {
      if (remote) {
        if (!remote.enabled) throw Error("output");
        return remote.play(pcm.map(x=>x*volume()),rate);
      }
      if (context.state!=="running") throw Error("audio");
      const buffer=context.createBuffer(1,pcm.length,rate);
      buffer.copyToChannel(pcm,0);
      source=context.createBufferSource();
      source.buffer=buffer;
      source.connect(gain);
      return new Promise(resolve=>{
        source.onended=resolve;
        source.start();
      });
    },
    stop() {
      if (remote) remote.stop();
      if (source) {source.stop();source.disconnect();source=null;}
      status("음성 정지");
    },
    done() {source=null;status("재생 완료");},
    fail(error) {
      status(error.message==="engine" ? "한국어 음성이 없습니다. macOS는 --setup을 다시 실행하고 한국어 음성을 확인하세요. 그 외에는 eSpeak NG를 설치하세요." :
        error.message==="long" ? "읽을 문장이 많아 음성 출력을 중지했습니다." :
        "합성 또는 출력 실패 · 음성 장치와 한국어 엔진을 확인하세요.");
    }
  });
  function begin(test=false) {
    queue.stop();
    if (!test && !get("ttsEnabled").checked) return null;
    remote = window.meetOutput?.enabled ? window.meetOutput : null;
    if (!remote) {
      try {
        if (!context) {
          context=new AudioContext();
          gain=context.createGain();
          gain.connect(context.destination);
        }
        gain.gain.value=volume();
        if (context.state==="suspended") context.resume().catch(()=>{});
      } catch {status("로컬 재생 장치 오류");return null;}
    }
    status(remote?"회의로 송출 중":"로컬 음성 재생 중",true);
    return queue.begin();
  }
  const stop=()=>queue.stop();
  get("ttsStop").onclick=stop;
  get("ttsVolume").oninput=()=>{if(gain)gain.gain.value=volume();};
  get("ttsEnabled").onchange=stop;
  get("ttsTest").onclick=()=>{
    const voice=begin(true);
    voice?.chunk("안녕하세요. 음성 출력 시험입니다.");
    voice?.end();
  };
  document.addEventListener("meetingend",()=>{stop();get("ttsEnabled").checked=false;});
  document.addEventListener("meetoutputchange",stop);
  window.addEventListener("pagehide",stop);
  window.meetingTTS={begin,stop};
})();
