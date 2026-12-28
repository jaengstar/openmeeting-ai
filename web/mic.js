"use strict";

// Loaded in two separate environments: a worklet with no DOM, and the UI.
if (typeof AudioWorkletProcessor !== "undefined") {
  registerProcessor("question-pcm", class extends AudioWorkletProcessor {
    constructor() {
      super();
      this.pcm = new Int16Array(8 * sampleRate);
      this.at = 0;
      this.port.onmessage = () => this.finish();
    }
    finish() {
      if (!this.pcm) return;
      const result = this.pcm.slice(0, this.at);
      this.pcm = null;
      this.port.postMessage(result, [result.buffer]);
    }
    process(inputs) {
      const frame = inputs[0]?.[0];
      if (!this.pcm) return false;
      if (frame) {
        for (const x of frame) {
          this.pcm[this.at++] = Math.round(Math.min(1, Math.max(-1,x)) * 32767);
          if (this.at === this.pcm.length) {
            this.finish();
            return false;
          }
        }
      }
      return true;
    }
  });
} else {
  const button = el("ptt"), devices = el("micDevice"), cancel = el("micCancel");
  const status = message => {el("micStatus").textContent = message;};
  const allowed = () => available && meeting.active && el("consent").checked;
  let turn = null;
  const stopTracks = input => input?.getTracks().forEach(track => track.stop());

  async function listDevices() {
    if (!allowed()) return;
    const list = await navigator.mediaDevices.enumerateDevices().catch(()=>[]);
    if (!allowed()) return;
    const selected = devices.value;
    devices.options.length = 1;
    let count = 0;
    for (const d of list) {
      if (d.kind !== "audioinput" || !d.deviceId || d.deviceId === "default") continue;
      devices.add(new Option(d.label || "마이크 " + (++count), d.deviceId));
      if (d.deviceId === selected) devices.value = selected;
    }
  }
  function update() {
    button.disabled = !allowed();
    devices.disabled = !allowed() || !!turn;
    cancel.hidden = !turn;
    button.setAttribute("aria-pressed",String(!!turn?.node));
    button.textContent = turn?.node ? "녹음 중 · 놓으면 전사" : "누르고 질문";
  }
  function availability() {
    update();
    if (!allowed()) devices.options.length = 1;
    else listDevices();
    status(allowed() ? "Shift+F8 또는 버튼을 길게 누르세요. 최대 8초 · Esc 취소 · 자동 전송 없음"
                     : "전사기 준비와 참석자 동의 후 사용 가능합니다.");
  }
  function releaseAudio(t) {
    clearTimeout(t.timer);
    stopTracks(t.input);
    t.node?.disconnect();
    t.ctx?.close().catch(()=>{});
    t.node = null;
  }
  function end(message) {
    if (!turn) return;
    const t = turn;
    turn = null;
    t.abort.abort();
    if (!t.decoding) releaseAudio(t);
    update();
    status(message);
  }
  const abort = () => end("질문 녹음을 취소했습니다.");
  async function submit(t, pcm) {
    if (turn !== t || t.decoding) return;
    t.decoding = true;
    const started = performance.now();
    releaseAudio(t);
    update();
    if (pcm.length < 3200 || !pcm.some(x => Math.abs(x)>220))
      return end("음성이 너무 짧거나 조용합니다. 다시 눌러 주세요.");
    status("질문을 PC에서 전사하고 있습니다.");
    try {
      const text = (await decodePCM(pcm, t.abort.signal)).trim();
      if (turn !== t || !allowed()) return;
      if (!text) return end("인식된 질문이 없습니다.");
      end("질문 입력 완료 · " + Math.round(performance.now()-started) + " ms · 내용을 검토하세요.");
      el("question").value = text;
      el("question").dispatchEvent(new Event("input",{bubbles:true}));
    } catch {
      if (turn === t) end("질문 전사에 실패했습니다. 로컬 모델 상태를 확인하세요.");
    }
  }
  async function start(trigger) {
    if (turn || !allowed()) return;
    const t = turn = {trigger, abort:new AbortController()};
    status("마이크 준비 중입니다. 권한을 처음 허용한 후 다시 눌러 주세요.");
    update();
    try {
      t.ctx = new AudioContext({sampleRate:16000});
      await t.ctx.resume();
      if (turn !== t) return;
      const audio = {echoCancellation:true, noiseSuppression:true};
      if (devices.value) audio.deviceId = {exact:devices.value};
      t.input = await navigator.mediaDevices.getUserMedia({audio,video:false});
      if (turn !== t) {
        stopTracks(t.input);
        return listDevices();
      }
      const track = t.input.getAudioTracks()[0];
      track.onended = () => { if (turn===t) abort(); };
      listDevices();
      await t.ctx.audioWorklet.addModule("/mic.js");
      if (turn !== t) return;
      const node = t.node = new AudioWorkletNode(t.ctx,"question-pcm",
        {channelCountMode:"explicit",channelCount:1});
      node.port.onmessage = e => submit(t,e.data);
      node.onprocessorerror = () => { if (turn===t) abort(); };
      t.ctx.createMediaStreamSource(t.input).connect(node);
      node.connect(t.ctx.destination);
      t.timer = setTimeout(()=>{ if (turn===t) abort(); },9000);
      update();
      status("지금 말씀하세요. 질문란을 새 전사 결과로 교체합니다.");
    } catch {
      if (turn === t) end("마이크 권한과 입력 장치를 확인하세요.");
    }
  }
  function release(trigger) {
    if (turn?.trigger !== trigger || turn.decoding) return;
    if (!turn.node) return abort();
    turn.released = true;
    stopTracks(turn.input);
    turn.node.port.postMessage("finish");
  }

  document.addEventListener("sttavailability",availability);
  document.addEventListener("meetingend",abort);
  el("question").addEventListener("input",abort);
  for (const id of ["ask","copy"]) el(id).addEventListener("click",e=>{
    if (turn) {
      e.stopImmediatePropagation();
      status("질문 전사가 끝날 때까지 기다리거나 녹음을 취소하세요.");
    }
  },true);
  cancel.onclick = abort;
  button.onpointerdown = e=>{
    if (!e.isPrimary || e.button!==0 || turn) return;
    button.setPointerCapture(e.pointerId);
    start(e.pointerId);
  };
  button.onpointerup = e => release(e.pointerId);
  button.onpointercancel = button.onlostpointercapture = e=>{
    if (turn?.trigger === e.pointerId && !turn.released) abort();
  };
  window.addEventListener("keydown",e=>{
    if (e.key==="Escape") return abort();
    if (!(e.shiftKey && e.code==="F8" || e.target===button && e.code==="Space")) return;
    e.preventDefault();
    if (!e.repeat) start(e.code);
  });
  window.addEventListener("keyup",e=>release(e.code));
  window.addEventListener("blur",abort);
  document.addEventListener("visibilitychange",()=>{if(document.hidden) abort();});
  navigator.mediaDevices?.addEventListener("devicechange",()=>{abort();listDevices();});
  availability();
}
