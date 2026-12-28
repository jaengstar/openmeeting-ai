"use strict";
(async () => {
  // Only the window launched by the local server receives this capability.
  const key = new URLSearchParams(location.hash.slice(1)).get("connect");
  if (!key || location.hostname !== "127.0.0.1") return;
  history.replaceState(null,"",location.pathname);
  el("plan").hidden = false;
  let ticket, timer, active, sending = false, controller, generation = 0;
  const notice = text => {el("notice").textContent = text;};
  const errors = {limit:"사용 한도에 도달했습니다. Manage usage를 확인하세요.",
    busy:"앞선 요청이 처리 중입니다.", permission:"권한을 확인한 뒤 다시 연결하세요.",
    prompt:"질문과 발췌를 합해 6,000바이트 이내로 줄여 주세요.",
    incomplete:"응답이 도중에 끊겼습니다. 앞부분만 표시됩니다."};
  const report = ex => notice(errors[ex.message] || "연결에 실패했습니다. 자동 재시도하지 않습니다.");
  async function send(action, body={}, signal) {
    const response = await fetch("/plan/"+action, {method:"POST",signal,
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
  async function sync() {
    const data = await send("state");
    ticket = data.ticket;
    const wasActive = active;
    active = data.active;
    el("localOptions").hidden = !!active;
    el("state").textContent = "서버 시작 후 GPT 요청 " + data.requests + "회";
    el("signed").hidden = el("logout").hidden = !active;
    el("accounts").disabled = el("login").hidden = !!active;
    fill(el("accounts"),{...data.accounts,"":"새 계정"});
    if (active) {
      clearInterval(timer);
      el("accounts").value = active;
      const previous = el("models").value;
      fill(el("models"),data.models);
      if (Object.hasOwn(data.models,previous)) el("models").value = previous;
      if (!wasActive || previous !== el("models").value) preview();
      if (!localStorage.getItem("planNotice")) {
        alert("ChatGPT 구독 사용량은 ChatGPT 설정에서 확인할 수 있습니다. 전송 버튼을 눌러 승인한 요청에만 사용됩니다.");
        localStorage.setItem("planNotice","seen");
      }
    }
  }
  el("models").onchange = preview;
  el("login").onclick = async () => {
    const popup = window.open("about:blank","_blank");
    if (!popup) return notice("로그인 팝업을 허용하세요.");
    popup.opener = null;
    clearInterval(timer);
    try {
      const data = await send("login",{account:el("accounts").value});
      popup.location.href = data.url;
      notice("새 창에서 구독 사용을 승인한 후 돌아오세요.");
      const until = Date.now()+305000;
      timer = setInterval(async () => {
        if (Date.now()>until) {clearInterval(timer);return;}
        try {await sync(); if (active) notice("연결되었습니다.");} catch { /* callback in progress */ }
      },1800);
    } catch (ex) {popup.close(); report(ex);}
  };
  document.addEventListener("meetingend",()=>{
    generation++;
    controller?.abort();
    el("answer").textContent = el("usage").textContent = "";
    notice("");
  });
  el("logout").onclick = async () => {
    try {
      const response = await send("logout");
      finish();
      await sync();
      notice(response.warning ? "로컬 로그아웃 완료. ChatGPT 설정에서 원격 연결 해제를 확인하세요." : "로그아웃 완료");
    } catch(ex) {report(ex);}
  };
  el("ask").onclick = async () => {
    if (sending || !ticket || !active) return;
    const prompt = el("out").value;
    if (!meeting.active || !prompt.trim()) return notice("먼저 질문을 준비하세요.");
    const model = el("models").value;
    if (prepared?.model !== model || prepared.prompt !== prompt) {
      preview();
      return notice("모델과 미리보기를 다시 확인하세요.");
    }
    if (prepared.skipped) return notice("발췌 한도를 늘리거나 Direct를 선택하세요.");
    if (Meet.size(prompt)>6000) return notice(errors.prompt);
    if (!confirm(model+" · 예상 입력 "+prepared.total+" 토큰 (본문)\n아래 내용만 1회 보내시겠습니까? 구독 사용량이 차감될 수 있습니다.\n\n"+prompt)) return;
    const current = generation;
    sending = el("ask").disabled = el("logout").disabled = true;
    controller = new AbortController();
    el("answer").textContent = el("usage").textContent = "";
    notice("응답을 기다리고 있습니다.");
    try {
      const res = await send("ask",{model,prompt,ticket,confirmed:true}, controller.signal);
      const stream = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buf = "", completed = false;
      while (true) {
        const {value, done} = await stream.read();
        if (generation!==current) return;
        if (done) break;
        const lines = (buf+value).split("\n");
        buf = lines.pop();
        for (const line of lines) {
          const item = JSON.parse(line);
          if (item.error) throw Error(item.error);
          if (item.delta) el("answer").textContent += item.delta;
          if (item.done) {
            completed = true;
            el("usage").textContent = "입력 "+(item.input ?? "미제공")+" · 출력 "+(item.output ?? "미제공")+" 토큰";
          }
        }
      }
      if (!completed) throw Error("incomplete");
      notice("답변 완료");
    } catch(ex) {if (current===generation) report(ex);}
    finally {
      try {await sync();} catch {notice("상태 동기화 대기 중입니다. 잠시 후 상태를 확인하세요.");}
      sending = el("ask").disabled = el("logout").disabled = false;
      controller = null;
    }
  };
  window.addEventListener("focus",()=>{ if (!sending) sync().catch(()=>{}); });
  try {await sync();} catch(ex) {report(ex);}
})();
