"use strict";
(async () => {
  // Only the window launched by the local server receives this capability.
  const key = new URLSearchParams(location.hash.slice(1)).get("connect");
  if (!key || location.hostname !== "127.0.0.1") return;
  history.replaceState(null,"",location.pathname);
  el("plan").hidden = false;
  let ticket, timer, active, attempt, submitted = false, revision = 0;
  const notice = text => {el("notice").textContent = text;};
  const errors = {
    limit:"앱 또는 구독 사용 한도에 도달했습니다. Manage usage에서 확인 후 모델 목록을 다시 확인하세요.",
    busy:"앞선 요청이 처리 중입니다.",
    permission:"승인이 만료되었습니다. 계정과 질문을 다시 확인하세요.",
    unauthorized:"인증 또는 구독 권한을 확인하지 못했습니다. 로그아웃 후 계정을 다시 연결하세요.",
    forbidden:"선택한 계정, 워크스페이스 또는 정책에서 구독 사용을 허용하지 않습니다.",
    client:"앱 등록을 확인할 수 없습니다. 등록 정보를 확인하세요.",
    expired:"인증이 만료되었습니다. 저장된 계정으로 다시 로그인하세요.",
    scope:"로그인했지만 구독 사용 권한이 없습니다. 권한을 승인해야 전송할 수 있습니다.",
    models:"사용 가능한 모델이 변경되었거나 목록을 불러오지 못했습니다. 모델을 확인하세요.",
    unsupported:"선택한 모델 또는 요청 형식을 사용할 수 없습니다.",
    prompt:"질문과 발췌를 합해 6,000바이트 이내로 줄여 주세요.",
    network:"네트워크 연결이 끊겼습니다. 자동 재전송하지 않습니다.",
    unavailable:"현재 구독 사용 여부를 확인할 수 없습니다. 자동 재전송하지 않습니다.",
    incomplete:"응답이 도중에 끊겼습니다. 앞부분만 표시됩니다.",
    cancelled:"응답을 중단했습니다. 이미 보낸 요청은 차감될 수 있습니다."
  };
  const report = ex => notice(errors[ex.message] || "연결에 실패했습니다. 자동 재시도하지 않습니다.");

  async function send(action, body={}) {
    const response = await fetch("/plan/"+action, {method:"POST", keepalive:action==="cancel",
      headers:{"Content-Type":"application/json","X-Local-Meeting":"1","X-Meeting-Key":key},
      body:JSON.stringify(body)});
    if (action==="ask" && response.ok) return response;
    const result = await response.json();
    if (!response.ok) throw Error(result.error);
    return result;
  }
  function fill(select, options) {
    select.replaceChildren();
    for (const [value,label] of Object.entries(options)) select.add(new Option(label,value));
  }
  function controls() {
    el("ask").disabled = !!attempt || submitted || !ticket;
    el("logout").disabled = !!attempt;
    el("cancel").hidden = !attempt || attempt.stopped;
  }
  async function sync() {
    const current = ++revision;
    const data = await send("state");
    if (current !== revision) return;
    const changed = active !== data.active;
    if (active && changed) finish();
    ticket = data.ticket;
    active = data.active;
    el("state").textContent = "현재 연결의 GPT 요청 " + data.requests + "회";
    el("signed").hidden = !ticket;
    el("logout").hidden = !active;
    el("localOptions").hidden = !!active;
    el("accounts").disabled = el("login").hidden = !!active;
    el("grant").hidden = data.blocked !== "scope";
    el("resume").hidden = !["limit","models"].includes(data.blocked);
    el("manage").hidden = data.blocked !== "limit";
    const selected = el("accounts").value;
    fill(el("accounts"),{...data.accounts,"":"새 계정"});
    el("accounts").value = active || (Object.hasOwn(data.accounts, selected) ? selected : "");
    const previous = el("models").value;
    fill(el("models"),data.models);
    if (!changed && Object.hasOwn(data.models,previous)) el("models").value = previous;
    if (changed || previous !== el("models").value) preview();
    controls();
    if (!data.pending && timer) {
      clearInterval(timer);
      timer = null;
      notice(ticket ? "연결되었습니다." : "인증이 완료되지 않았습니다. 로그인 창을 확인하세요.");
    }
    if (data.blocked) report(Error(data.blocked));
    if (ticket && !localStorage.getItem("planNotice")) {
      alert("ChatGPT 구독 사용량은 ChatGPT 설정에서 확인할 수 있습니다. 전송 버튼을 눌러 승인한 요청에만 사용됩니다.");
      localStorage.setItem("planNotice","seen");
    }
  }
  async function login(action) {
    const popup = window.open("about:blank","_blank");
    if (!popup) return notice("로그인 팝업을 허용하세요.");
    popup.opener = null;
    clearInterval(timer);
    try {
      const data = await send(action,{account:el("accounts").value});
      popup.location.href = data.url;
      notice("새 창에서 구독 사용을 승인한 후 돌아오세요.");
      const until = Date.now()+305000;
      timer = setInterval(async () => {
        if (Date.now()>until) {
          clearInterval(timer);
          timer = null;
          notice("로그인 시간이 만료되었습니다.");
          return;
        }
        try {await sync();} catch { /* callback in progress */ }
      },1800);
    } catch (ex) {popup.close(); report(ex);}
  }
  el("models").onchange = preview;
  el("login").onclick = () => login("login");
  el("grant").onclick = () => login("consent");
  el("resume").onclick = async () => {
    try {await send("resume"); notice("");}
    catch (ex) {report(ex);}
    await sync().catch(report);
  };

  function cancel() {
    if (!attempt || attempt.stopped) return;
    attempt.stopped = true;
    window.meetingTTS.stop();
    controls();
    // Ignore late chunks immediately. Keep reading until the server releases
    // the attempt lock, then obtain a fresh ticket without resending the ask.
    send("cancel",{ticket:attempt.ticket}).catch(()=>{});
    notice(errors.cancelled);
  }
  el("cancel").onclick = cancel;
  el("question").addEventListener("input",()=>{submitted = false; controls();});
  document.addEventListener("meetingend",()=>{
    cancel();
    submitted = false;
    controls();
    el("answer").textContent = el("usage").textContent = "";
    notice("");
  });
  el("logout").onclick = async () => {
    revision++;
    clearInterval(timer);
    timer = null;
    ticket = null;
    finish();
    el("signed").hidden = true;
    el("logout").disabled = true;
    try {
      const response = await send("logout");
      await sync();
      notice(response.warning ? "로컬 로그아웃 완료. ChatGPT 설정에서 원격 연결 해제를 확인하세요." : "로그아웃 완료");
    } catch(ex) {report(ex);}
    finally {controls();}
  };
  el("ask").onclick = async () => {
    if (attempt || submitted || !ticket || !active) return;
    const prompt = el("out").value;
    if (!meeting.active || !prompt.trim()) return notice("먼저 질문을 준비하세요.");
    if (Meet.size(prompt)>6000) return report(Error("prompt"));
    const model = el("models").value;
    if (prepared?.model !== model || prepared.prompt !== prompt) {
      preview();
      return notice("모델과 미리보기를 다시 확인하세요.");
    }
    // Statements transcribed after the preview may correct its evidence.
    preview();
    if (prepared?.prompt !== prompt)
      return notice("새 발언이 반영되어 미리보기가 바뀌었습니다. 확인 후 다시 전송하세요.");
    const waiting = queue.length + Number(busy);
    if (prepared.skipped) return notice("발췌 한도를 늘리거나 Direct를 선택하세요.");
    if (!confirm(model+" · 예상 입력 "+prepared.total+" 토큰 (본문)\n아래 내용만 1회 보내시겠습니까? 구독 사용량이 차감될 수 있습니다."+
        (waiting ? "\n아직 전사 중인 음성 "+waiting+"개는 포함되지 않았습니다." : "")+"\n\n"+prompt)) return;
    revision++;
    attempt = {ticket, stopped:false, voice:window.meetingTTS.begin()};
    submitted = true;
    ticket = null;
    controls();
    el("answer").textContent = el("usage").textContent = "";
    notice("응답을 기다리고 있습니다.");
    try {
      const res = await send("ask",{model,prompt,ticket:attempt.ticket,confirmed:true});
      const stream = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buf = "", completed = false;
      while (true) {
        const {value, done} = await stream.read();
        if (done) break;
        if (attempt.stopped) continue;
        const lines = (buf+value).split("\n");
        buf = lines.pop();
        for (const line of lines) {
          const item = JSON.parse(line);
          if (item.error) throw Error(item.error);
          if (item.delta) {
            el("answer").textContent += item.delta;
            attempt.voice?.chunk(item.delta);
          }
          if (item.done) {
            completed = true;
            el("usage").textContent = "입력 "+(item.input ?? "미제공")+" · 출력 "+(item.output ?? "미제공")+" 토큰";
          }
        }
      }
      if (attempt.stopped) return;
      if (!completed || buf) throw Error("incomplete");
      attempt.voice?.end();
      notice("답변 완료 · 새 질문을 입력하면 다시 전송할 수 있습니다.");
    } catch(ex) {window.meetingTTS.stop(); if (!attempt.stopped) report(ex);}
    finally {
      attempt = null;
      try {await sync();} catch {notice("상태 확인에 실패했습니다. 창을 다시 선택해 계정을 확인하세요.");}
      controls();
    }
  };
  window.addEventListener("focus",()=>{ if (!attempt) sync().catch(()=>{}); });
  try {await sync();} catch(ex) {report(ex);}
})();
