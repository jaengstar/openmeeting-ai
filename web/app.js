"use strict";
const el = id => document.getElementById(id);
const meeting = new Meet.LocalMeeting();
let prepared, excluded = [], available = false, stream, epoch = 0, busy = false, req;
const empty = () => { prepared = null; el("picks").replaceChildren(); el("out").value = ""; el("copy").disabled = true;
  el("hint").textContent = el("compare").textContent = "";
  el("base").textContent = el("total").textContent = "0 토큰"; el("extra").textContent = "+0 토큰"; };
function renderLog() {
  const log = el("log");
  log.replaceChildren();
  const lines = meeting.lines;
  el("count").textContent = lines.length + "개 발언";
  for (const {id,body} of lines.slice(-60)) {
    const d = document.createElement("div"), n = document.createElement("span");
    n.textContent = String(id).padStart(3,"0"); d.append(n, body); log.append(d);
  }
  log.scrollTop = log.scrollHeight;
}
function controls() {
  el("add").disabled = el("notes").disabled = !el("consent").checked;
  el("listen").disabled = !available || !el("consent").checked;
  document.dispatchEvent(new Event("sttavailability"));
}
function preview() {
  empty();
  if (!meeting.active || !el("question").value.trim()) return;
  const connected = !el("plan").hidden && !el("signed").hidden;
  const model = connected ? el("models").value : el("target").value;
  const p = prepared = meeting.preview(el("question").value, {
    mode: el("mode").value, manual: el("manual").value, excluded, model,
    compactEco: el("compactEco").checked, continuing: !connected && el("continuing").checked
  });
  el("base").textContent = p.input + " 토큰";
  el("total").textContent = p.total + " 토큰";
  el("extra").textContent = "+" + p.extra + " 토큰";
  el("compare").textContent = (connected ? model + " · " : "") + p.encoding +
    (p.known ? "" : " (미등록 모델 추정치)") + " · 추가 한도 " + p.cap + " 토큰" +
    (p.manual !== null ? " · 직접 작성 " + p.manual + " 토큰" : "") +
    " · 회의 전문 포함 시 " + p.full.toLocaleString() + " 토큰";
  el("out").value = p.prompt;
  for (const pick of p.picks) {
    const button = document.createElement("button");
    button.textContent = "#" + pick.id + " 제외";
    button.onclick = () => { excluded.push(pick.id); preview(); };
    el("picks").append(button);
  }
  const hints = [];
  if (p.saved) hints.push("원문보다 "+p.saved+"토큰 줄였습니다. 의미가 다르면 어미 줄이기를 해제하세요.");
  if (p.skipped) hints.push("관련 발언 " + p.skipped + "개가 한도를 넘어 질문만 남았습니다. 한도를 늘리거나 질문만 보내려면 Direct를 선택하세요.");
  else if (!p.picks.length && !p.reused && el("mode").value !== "direct")
    hints.push("추가할 발언이 없어 질문만 준비합니다.");
  if (p.reused) hints.push("같은 대화에서 이미 복사한 발언 " + p.reused + "개를 생략했습니다.");
  if (p.manual !== null && p.manual < p.input) hints.push("질문 자체가 비교문보다 깁니다.");
  if (connected && Meet.size(p.prompt)>6000) hints.push("구독 전송 한도 6,000바이트를 초과했습니다.");
  el("hint").textContent = hints.join(" ");
  el("copy").disabled = !!p.skipped;
}
let suppressPlayback = 0;
document.addEventListener("botplaystart",()=>{suppressPlayback++;node?.port.postMessage(true);});
document.addEventListener("botplayend",()=>setTimeout(()=>{
  if (--suppressPlayback===0) node?.port.postMessage(false);
},700));
let audioCtx, node;
const queue = [];
let completed = 0, lost = 0, blank = 0, delays = [];
let previous = "", gap = false, failures = 0;
// Only compare adjacent segments that share PCM. Preserve a repeated name or
// correction in a new utterance. Allow punctuation and spacing to differ.
function withoutOverlap(previous, text) {
  const letters = /[\p{L}\p{N}]/gu;
  const suffix = (previous.match(letters) || []).join("").slice(-16);
  const prefix = [...text.matchAll(letters)].slice(0,16);
  for (let n = prefix.length; n >= 2; n--) {
    if (!suffix.endsWith(prefix.slice(0,n).map(m=>m[0]).join(""))) continue;
    const last = prefix[n-1];
    return text.slice(last.index+last[0].length).replace(/^[\s.,!?。]+/u,"");
  }
  return text;
}
function metrics() {
  const sorted = [...delays].sort((a,b)=>a-b);
  const pct = k=>Math.round(sorted[Math.ceil(sorted.length*k)-1]||0);
  el("audioStats").textContent = "처리 " + completed + " · 누락 " + lost +
    " · 빈 결과 " + blank + " · 대기 " + queue.length + " · 최근 발화 지연 추정 p50 / p95 " + pct(.5) + " / " + pct(.95) + " ms";
}
function stop() {
  epoch++;
  lost += queue.length + Number(busy);
  previous = "";
  gap = false;
  failures = 0;
  req?.abort(); req = null; busy = false;
  queue.length = 0;
  node?.disconnect(); node = null;
  audioCtx?.close(); audioCtx = null;
  stream?.getTracks().forEach(t=>t.stop());
  stream = null;
  el("listen").textContent = "탭 음성 전사 시작";
  metrics();
}
// Keep a single in-flight request for both tab and microphone. Abort queued
// work before posting; discard cancelled in-flight results without racing
// the single local decoder, which does not stop when its client disconnects.
let sttTail = Promise.resolve();
function decodePCM(pcm, signal) {
  const result = sttTail.then(async () => {
    signal.throwIfAborted();
    const res = await fetch("/stt", {method:"POST", body:pcm,
      headers:{"Content-Type":"audio/x-pcm","X-Local-Meeting":"1"}});
    if (!res.ok) throw Error(String(res.status));
    const {text} = await res.json();
    signal.throwIfAborted();
    return text;
  });
  sttTail = result.catch(()=>{});
  return result;
}
async function drain(token) {
  if (busy || token !== epoch) return;
  busy = true;
  try {
    while (queue.length && token === epoch) {
      const {pcm, end, overlap} = queue.shift();
      metrics();
      req = new AbortController();
      let text;
      try {text = await decodePCM(pcm, req.signal);}
      catch (error) {
        if (token !== epoch) return;
        // One undecodable segment must not end the whole transcription.
        if (!["422","429"].includes(error.message) || ++failures >= 3) throw error;
        lost++; previous=""; metrics(); continue;
      }
      failures = 0;
      if (token !== epoch) return;
      completed++;
      const fresh = overlap ? withoutOverlap(previous, text) : text;
      previous = text;
      if (!text.trim()) blank++;
      if (fresh.trim()) {
        meeting.add(fresh);
        renderLog();
        delays.push(performance.now()-end);
        if (delays.length > 200) delays.shift();
      }
      metrics();
    }
  } catch {
    if (token === epoch) {
      stop();
      el("status").textContent = "전사 오류로 중지했습니다. 로컬 전사기를 확인하세요.";
    }
  } finally { if (token === epoch) busy=false; }
}
async function capture(token) {
  const ctx = audioCtx = new AudioContext({sampleRate:16000});
  await ctx.resume();
  if (token !== epoch) return;
  await ctx.audioWorklet.addModule("/voice.js");
  if (token !== epoch) return;
  node = new AudioWorkletNode(ctx,"meeting-gate",{channelCountMode:"explicit",channelCount:1});
  if(suppressPlayback) node.port.postMessage(true);
  node.port.onmessage = ({data})=>{
    if (token !== epoch) return;
    if (queue.length >= 6) {lost++;gap=true;metrics();return;}
    const deliveryMs = Math.max(0, (ctx.currentTime - data.at) * 1000);
    queue.push({pcm:data.pcm, overlap:data.overlap && !gap,
      end:performance.now()-data.tailMs-deliveryMs});
    gap = false;
    metrics();
    drain(token);
  };
  node.onprocessorerror = ()=>{
    if (token === epoch) {stop();el("status").textContent="오디오 처리 중단. 탭을 다시 선택하세요.";}
  };
  ctx.createMediaStreamSource(new MediaStream(stream.getAudioTracks())).connect(node);
  // Worklet output is always silence. Do not replay the remote speakers.
  node.connect(ctx.destination);
}
function reset() {
  document.dispatchEvent(new Event("meetingend"));
  stop(); completed = lost = blank = 0; delays=[]; metrics(); meeting.end(); excluded = [];
  for (const id of ["notes","manual","question"]) el(id).value = "";
  el("mode").value = "eco"; el("continuing").checked = false; el("consent").checked = false;
  el("status").textContent = ""; empty(); controls(); renderLog();
}
function refresh() { excluded = []; preview(); }
el("example").onclick = () => {
  if (meeting.active && !confirm("현재 기록을 지우고 예시로 바꿀까요?")) return;
  reset(); meeting.start(true);
  meeting.add("점심 회의는 두 시에 시작합니다.\n결제 테스트는 민지가 목요일까지 맡습니다.\n앱 출시는 금요일로 잡았습니다.\n디자인 검토는 준호가 맡습니다.");
  el("question").value = "결제 테스트 담당자는 누구야?";
  el("status").textContent = "가상 회의입니다. 실제 회의로 바꾸려면 먼저 종료하세요.";
  el("consent").disabled = true; renderLog(); refresh();
};
function finish(){reset();el("consent").disabled=false;}
el("clear").onclick = finish;
window.addEventListener("pagehide",finish);
el("consent").onchange = () => {
  if (!el("consent").checked) return finish();
  meeting.start(true); controls(); refresh();
};
el("add").onclick = () => { meeting.add(el("notes").value); el("notes").value = ""; renderLog(); refresh(); };
for (const id of ["question","mode","manual","target","continuing","compactEco"]) el(id).oninput = refresh;
el("refresh").onclick = refresh;
el("copy").onclick = async () => {
  const snapshot = prepared;
  try {
    await navigator.clipboard.writeText(snapshot.prompt);
    if (!el("localOptions").hidden) meeting.rememberCopy(snapshot.picks);
    if (snapshot === prepared) el("hint").textContent = "복사했습니다. 복사 동작은 AI를 호출하지 않습니다.";
  }
  catch {el("out").select();el("hint").textContent="선택된 문장을 직접 복사하세요.";}
};

el("listen").onclick = async () => {
  if (stream) { stop(); el("status").textContent = "전사 중지"; return; }
  const token = ++epoch;
  try {
    const s = await navigator.mediaDevices.getDisplayMedia({video:true,audio:true});
    if (token !== epoch) { s.getTracks().forEach(t=>t.stop()); return; }
    stream = s;
    if (s.getVideoTracks()[0]?.getSettings().displaySurface !== "browser" || !s.getAudioTracks().length) throw Error();
    s.getTracks().forEach(t => t.onended = () => { if (token === epoch) {stop(); el("status").textContent = "공유 종료";} });
    el("listen").textContent="전사 중지";
    el("status").textContent="선택한 탭 음성 전사 중 · 영상은 처리하지 않습니다.";
    await capture(token);
  } catch { if (token === epoch) {stop(); el("status").textContent="Chrome에서 Meet 탭을 선택하고 탭 오디오 공유를 켜세요.";} }
};
async function check() {
  try {
    if (location.hostname !== "127.0.0.1") throw Error();
    const s = await (await fetch("/health")).json();
    available = s.stt && !!window.AudioWorkletNode;
  } catch {available = false;}
  el("engine").textContent = available ? "로컬 전사기 준비됨" : "수동 입력 모드";
  controls();
}
check();
