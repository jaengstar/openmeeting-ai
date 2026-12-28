"use strict";
const el = id => document.getElementById(id);
const meeting = new Meet.LocalMeeting();
let excluded = [], available = false, stream, recorder, epoch = 0, busy = false, req;
const empty = () => { el("picks").replaceChildren(); el("out").value = ""; el("copy").disabled = true;
  el("hint").textContent = el("compare").textContent = "";
  el("base").textContent = el("total").textContent = "0 B"; el("extra").textContent = "+0 B"; };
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
}
function preview() {
  empty();
  if (!meeting.active || !el("question").value.trim()) return;
  const p = meeting.preview(el("question").value, {
    mode: el("mode").value, manual: el("manual").value, excluded
  });
  el("base").textContent = p.input + " B"; el("total").textContent = p.total + " B";
  el("extra").textContent = "+" + p.extra + " B";
  el("compare").textContent = "회의 전문 포함 시 " + p.full.toLocaleString() + " B" +
    (p.manual ? " · 직접 작성 " + p.manual + " B" : "") + " · 추가 한도 " + p.cap + " B";
  el("out").value = p.prompt;
  for (const pick of p.picks) {
    const button = document.createElement("button");
    button.textContent = "#" + pick.id + " 제외";
    button.onclick = () => { excluded.push(pick.id); preview(); };
    el("picks").append(button);
  }
  if (!p.picks.length && el("mode").value !== "off")
    el("hint").textContent = p.skipped ? "한도 때문에 발췌를 생략했습니다." : "관련 발언이 없어 질문만 복사됩니다.";
  if (p.manual && p.manual < p.input) el("hint").textContent = "질문 자체가 비교문보다 깁니다.";
  el("copy").disabled = false;
}
function stop() {
  epoch++;
  req?.abort(); req = null; busy = false;
  if (recorder?.state === "recording") recorder.stop();
  stream?.getTracks().forEach(t=>t.stop());
  stream = recorder = null;
  el("listen").textContent = "탭 음성 전사 시작";
}
function reset() {
  stop(); meeting.end(); excluded = [];
  for (const id of ["notes","manual","question"]) el(id).value = "";
  el("mode").value = "lean"; el("consent").checked = false;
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
for (const id of ["question","mode","manual"]) el(id).oninput = refresh;
el("refresh").onclick = refresh;
el("copy").onclick = async () => {
  try { await navigator.clipboard.writeText(el("out").value); el("hint").textContent = "복사했습니다. 외부 AI에는 아직 보내지 않았습니다."; }
  catch {el("out").select();el("hint").textContent="선택된 문장을 직접 복사하세요.";}
};

// Each chunk is a complete WebM file. Never queue unbounded meeting audio.
function capture(token) {
  if (token !== epoch || !stream) return;
  const audio = new MediaStream(stream.getAudioTracks());
  const r = recorder = new MediaRecorder(audio, {mimeType:"audio/webm;codecs=opus"});
  r.ondataavailable = async e => {
    if (token !== epoch || !e.data.size) return;
    if (busy) { el("status").textContent = "처리가 늦어 한 구간을 건너뛰었습니다."; return; }
    busy = true; req = new AbortController();
    try {
      const res = await fetch("/stt", {method:"POST", body:e.data, signal:req.signal,headers:{"X-Local-Meeting":"1"}});
      if (!res.ok) throw Error();
      const {text} = await res.json();
      if (token !== epoch) return;
      if (text) { meeting.add(text); renderLog(); }
      el("status").textContent = "전사 중 · 질문 작성 중에는 최신 발언 반영을 눌러 갱신하세요.";
    } catch {
      if (token === epoch) { stop(); el("status").textContent = "전사기 연결 실패로 공유를 멈췄습니다."; }
    } finally { if (token === epoch) busy=false; }
  };
  r.onstop = () => { if (token === epoch) capture(token); };
  r.onerror = () => { if (token === epoch) {stop(); el("status").textContent="오디오 장치를 확인하세요.";} };
  r.start();
  setTimeout(() => { if (r.state === "recording") r.stop(); }, 5500);
}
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
    capture(token);
  } catch { if (token === epoch) {stop(); el("status").textContent="Chrome에서 Meet 탭을 선택하고 탭 오디오 공유를 켜세요.";} }
};
async function check() {
  try {
    if (location.hostname !== "127.0.0.1") throw Error();
    const s = await (await fetch("/health")).json();
    available = s.stt && MediaRecorder.isTypeSupported("audio/webm;codecs=opus");
  } catch {available = false;}
  el("engine").textContent = available ? "로컬 전사기 준비됨" : "수동 입력 모드";
  controls();
}
check();
