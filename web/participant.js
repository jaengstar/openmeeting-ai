"use strict";
(() => {
  const $ = id => document.getElementById(id);
  let sid, generation, state="idle", timer, playing, waitStop=Promise.resolve();
  const joinErrors = {
    docker_missing:"Docker가 설치되어 있지 않습니다.",
    docker_stopped:"Docker가 실행 중이 아닙니다. Docker Desktop을 켜고 다시 시도하세요.",
    image_missing:"참가자 이미지가 없습니다. 먼저 docker compose -f compose.meet.yaml build participant 를 실행하세요.",
    refused:"주최자가 입장을 거절했거나 응답하지 않았습니다.",
    timeout:"승인 대기 시간이 지났습니다. 주최자에게 확인한 후 다시 요청하세요."
  };
  const changed = () => document.dispatchEvent(new Event("meetoutputchange"));
  const active = () => state==="ready" && $("relay").checked;
  function display(next, msg) {
    state = next;
    $("participantStatus").textContent = msg;
    $("joinBot").disabled = state!=="idle";
    $("leaveBot").disabled = state==="idle";
    $("muteBot").disabled = !["ready","muted"].includes(state);
    $("muteBot").textContent = state==="ready"?"봇 음소거":"음소거 해제";
    $("relay").disabled = state!=="ready";
    if (state!=="ready") $("relay").checked = false;
  }
  async function command(op,data={}) {
    const key=sid;
    const pcm=op==="play";
    const response=await fetch("/participant/"+op,{method:"POST",
      headers:{"Content-Type":pcm?"audio/x-pcm":"application/json","X-Local-Meeting":"1",
        "X-Participant-Session":key,"X-Output-Generation":String(generation||0)},
      body:pcm?data:JSON.stringify(data),keepalive:op==="leave"});
    if (key!==sid) throw Error("participant");
    const value=await response.json();
    if (!response.ok) throw Error(value.error || "participant");
    if(key!==sid) throw Error("session");
    if(value.generation) generation=Math.max(value.generation,generation||0);
    return value.state;
  }
  function leave(message) {
    clearInterval(timer);
    if(sid) command("leave").catch(()=>{});
    sid=null;
    generation=0;
    display("idle",message);
    changed();
  }
  function stop() {
    if(!sid || !playing) return;
    playing=null;
    const key=sid;
    waitStop=command("stop").catch(()=>{if(sid===key) leave("중단 오류 · 참가자를 확인하세요.");});
  }
  window.meetOutput={
    get enabled(){return active();},
    stop,
    async play(samples,rate){
      const key=sid;
      await waitStop;
      if (!active() || key!==sid || playing || !(samples instanceof Float32Array) ||
          !Number.isInteger(rate) || rate<8000 || rate>48000 ||
          !samples.length || samples.length>30*rate) throw Error("PCM");
      const pcm=new Int16Array(Math.ceil(samples.length*24000/rate));
      for(let i=0;i<pcm.length;i++){
        const pos=i*rate/24000, j=Math.floor(pos), t=pos-j;
        const value=samples[j]*(1-t)+(samples[j+1]??samples[j])*t;
        pcm[i]=Math.round(Math.max(-1,Math.min(1,value))*32767);
      }
      const instance=playing={};
      document.dispatchEvent(new Event("botplaystart"));
      try {
        if(await command("play",pcm)!=="played") throw Error("output");
      } finally {
        if (playing===instance) playing=null;
        document.dispatchEvent(new Event("botplayend"));
      }
    }
  };
  $("joinBot").onclick=async()=>{
    if (!$("consent").checked) return display("idle","먼저 참석자 동의를 확인하세요.");
    if (!confirm("AI 참가자 입장을 요청할까요? 주최자 승인이 필요할 수 있습니다.")) return;
    const key=sid=crypto.randomUUID().replaceAll("-","");
    display("joining","입장 요청 중");
    clearInterval(timer);
    // Also keeps the server-side watchdog alive while the host decides.
    timer=setInterval(()=>command("ping").then(now=>{
      if(sid===key && state==="joining" && now==="waiting")
        display("joining","대기실 · 주최자의 승인을 기다리는 중");
    }).catch(()=>{if(sid===key && state!=="joining")leave("봇 연결 끊김");}),5000);
    try {
      await command("join",{url:$("botUrl").value.trim(),name:$("botName").value.trim(),consent:true});
      if (key!==sid) return;
      display("muted","입장 완료 · 음소거");
    } catch(error) {
      if(sid===key)leave(joinErrors[error.message] || "입장 실패 · 회의 주소와 게스트 허용 여부를 확인하세요.");
    }
  };
  $("muteBot").onclick=async()=>{
    const key=sid, mute=state==="ready";
    display("changing","전환 중"); changed();
    try {
      await waitStop;
      if(key!==sid) return;
      const next=await command(mute?"mute":"unmute");
      display(next,mute?"음소거됨":"마이크 열림 · 송출 여부를 선택하세요.");
    } catch {if(key===sid) leave("전환 오류 · 참가자를 확인하세요.");}
  };
  $("relay").onchange=changed;
  $("leaveBot").onclick=()=>leave("퇴장 요청 완료 · 참가자 목록에서 확인하세요.");
  document.addEventListener("meetingend",()=>{leave("");$("botUrl").value="";});
  display("idle","");
  fetch("/health").then(r=>r.json()).then(data=>{
    if(!data.participant) return;
    $("participant").hidden=false;
    $("participantMode").textContent=data.participant==="mock"?"모의 시험 · Meet 연결 없음":"Joinly · Docker";
  }).catch(()=>{});
})();
