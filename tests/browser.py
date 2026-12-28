"""Optional Chrome integration test using synthetic audio and a stub transcriber."""
import os
import sys
import threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import make_server
from playwright.sync_api import sync_playwright

calls = []
def fake_stt(data):
    assert data.startswith(b'RIFF')
    calls.append(len(data))
    return "주문 검증은 수요일입니다." if len(calls)==1 else "배포 일정은 목요일로 변경됐습니다."

with make_server(0, fake_stt) as server, sync_playwright() as p:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    page = b.new_page(permissions=["clipboard-read","clipboard-write"])
    errors,external = [],[]
    page.on("pageerror",lambda e: errors.append(str(e)))
    url="http://"+server.host
    page.on("request", lambda r: external.append(r.url) if not r.url.startswith(url+"/") else None)
    synthetic = """navigator.mediaDevices.getDisplayMedia=async () => {
      const sound = new AudioContext();
      const oscillator=sound.createOscillator(), sink=sound.createMediaStreamDestination();
      oscillator.connect(sink); oscillator.start(); oscillator.stop(sound.currentTime+1);
      const video=document.createElement("canvas").captureStream(1).getVideoTracks()[0];
      video.getSettings=()=>({displaySurface:"browser"});
      return new MediaStream([video,...sink.stream.getTracks()]);
    }"""
    page.add_init_script(synthetic)
    page.goto(url)
    page.click("#example")
    assert "민지" in page.input_value("#out")
    assert page.inner_text("#total") == "20 토큰"
    assert "+12 토큰" == page.inner_text("#extra")
    page.select_option("#target", "gpt-4")
    assert page.inner_text("#total") == "38 토큰"
    page.select_option("#target", "gpt-4o")
    page.click("#copy")
    assert page.evaluate("navigator.clipboard.readText()") == page.input_value("#out")
    page.check("#continuing")
    assert page.input_value("#out") == page.input_value("#question")
    assert "이미 복사" in page.inner_text("#hint")
    page.uncheck("#continuing")
    page.click("#picks button")
    assert "민지" not in page.input_value("#out")
    page.select_option("#mode","direct")
    assert page.input_value("#out")==page.input_value("#question")
    page.click("#clear")
    assert not page.input_value("#out") and not page.inner_text("#log")
    page.check("#consent")
    page.fill("#notes","<script>alert('x')</script>\n주문은 취소됐습니다.")
    page.click("#add")
    assert not page.locator("#log script").count()
    page.click("#listen")
    page.get_by_text("주문 검증은 수요일입니다.",exact=False).last.wait_for(timeout=12000)
    page.click("#listen")
    page.fill("#question","주문 검증은 언제야?")
    assert "수요일" in page.input_value("#out")
    page.set_viewport_size({"width":375,"height":812})
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.uncheck("#consent")
    assert not page.inner_text("#log") and page.is_disabled("#copy")
    assert not errors and not external and len(calls)==1, (errors,external,calls)
    # No external login or model traffic. Exercise the actual browser approval gate.
    class FakePlan:
        key = "test-only"
        lock = threading.Lock()
        prompts = []
        active = "test"
        stopped = threading.Event()
        def cancel(self, ticket):
            assert ticket == "demo"
            self.stopped.set()
            return {}
        def execute(self, action, payload):
            if action == "logout":
                self.active = None
                return {"warning":"revoke"}
            assert action == "state"
            if not self.active:
                return dict(active=None, accounts={}, models={}, requests=0)
            return dict(active=self.active,accounts={self.active:"mock"},models={"test-model":"모의 모델","gpt-4":"GPT-4"},
                        ticket="demo",requests=len(self.prompts))
        def ask(self, model, prompt, ticket):
            assert model=="test-model" and ticket=="demo"
            self.prompts.append(prompt)
            if len(self.prompts)>1:
                yield {"delta":"첫 부분"}
                self.stopped.wait(5)
                yield {"delta":"늦은 부분"}
            else:
                yield {"delta":"테스트 응답"}
            yield {"done":True,"input":12,"output":3}
    server.plan = FakePlan()
    demo = b.new_page()
    demo.add_init_script(synthetic)
    demo.on("pageerror",lambda e: errors.append(str(e)))
    demo.on("request", lambda r: external.append(r.url) if not r.url.startswith(url+"/") else None)
    demo.once("dialog", lambda d: d.accept())
    demo.goto(url+"/#connect=test-only")
    demo.locator("#ask").wait_for()
    assert "#connect" not in demo.url
    demo.check("#consent")
    demo.fill("#notes","배포 일정은 월요일입니다.\n배포 담당자는 민지입니다.\n비공개 자료가 있습니다.")
    demo.click("#add")
    demo.fill("#question","최신 배포 일정과 담당자는 누구야?")
    assert "월요일" in demo.input_value("#out")
    demo.click("#listen")
    demo.get_by_text("목요일로 변경",exact=False).last.wait_for(timeout=12000)
    assert not server.plan.prompts and "0회" in demo.inner_text("#state")
    # A correction that arrives after the preview must be reviewed before sending.
    assert "월요일" in demo.input_value("#out")
    demo.click("#ask")
    assert "새 발언" in demo.inner_text("#notice") and not server.plan.prompts
    assert "목요일" in demo.input_value("#out")
    demo.click("#refresh")
    assert demo.is_hidden("#localOptions")
    assert "미등록" in demo.inner_text("#compare")
    demo.select_option("#models","gpt-4")
    assert "cl100k_base" in demo.inner_text("#compare")
    demo.select_option("#models","test-model")
    assert "o200k_base" in demo.inner_text("#compare")
    prompt = demo.input_value("#out")
    assert "민지" in prompt and "목요일" in prompt and "월요일" not in prompt
    demo.uncheck("#compactEco")
    prompt = demo.input_value("#out")
    assert prompt == "배포 담당자는 민지입니다.\n배포 일정은 목요일로 변경됐습니다.\n최신 배포 일정과 담당자는 누구야?"
    def cancel(d):
        assert demo_total in d.message and prompt in d.message
        d.dismiss()
    demo.click("details:has(#manual) > summary")
    demo.fill("#manual", "짧게")
    assert demo.is_disabled("#copy")
    demo.click("#ask")
    assert not server.plan.prompts and "한도" in demo.inner_text("#notice")
    demo.fill("#manual", "")
    assert demo.input_value("#out") == prompt
    demo_total = demo.inner_text("#total")
    demo.once("dialog", cancel)
    demo.click("#ask")
    assert not server.plan.prompts
    demo.once("dialog", lambda d: d.accept())
    demo.click("#ask")
    demo.get_by_text("답변 완료").wait_for(timeout=5000)
    assert demo.inner_text("#answer")=="테스트 응답"
    assert server.plan.prompts==[prompt]
    demo.locator('#ask:disabled').wait_for(timeout=3000)
    demo.get_by_text("현재 연결의 GPT 요청 1회").wait_for(timeout=3000)
    assert "입력 12 · 출력 3" in demo.inner_text("#usage")
    demo.click("#clear")
    assert not demo.inner_text("#log") and not demo.inner_text("#usage")
    assert not demo.inner_text("#answer") and not demo.input_value("#out")
    assert demo.is_visible("#logout") and demo.inner_text("#listen")=="탭 음성 전사 시작"
    assert server.plan.prompts == [prompt]
    demo.check("#consent")
    demo.fill("#notes","계정 전환 이전 기록")
    demo.click("#add")
    demo.fill("#question","새 질문")
    demo.locator('#ask:enabled').wait_for(timeout=3000)
    server.plan.active = "other"
    demo.evaluate("window.dispatchEvent(new Event('focus'))")
    demo.locator('#accounts option[value=other]').wait_for(state='attached',timeout=3000)
    assert not demo.inner_text("#log") and not demo.input_value("#question")
    assert not demo.input_value("#out") and not demo.inner_text("#answer")
    assert not demo.is_checked("#consent")
    demo.check("#consent")
    demo.fill("#question","중단할 질문")
    demo.once("dialog", lambda d: d.accept())
    demo.click("#ask")
    demo.get_by_text("첫 부분",exact=True).wait_for(timeout=3000)
    demo.click("#cancel")
    assert server.plan.stopped.wait(2)
    demo.locator('#logout:enabled').wait_for(timeout=3000)
    assert demo.inner_text("#answer")=="첫 부분" and not demo.inner_text("#usage")
    assert server.plan.prompts==[prompt,"중단할 질문"]
    demo.click("#logout")
    demo.get_by_text("로컬 로그아웃 완료",exact=False).wait_for(timeout=3000)
    assert not demo.input_value("#question") and not demo.inner_text("#answer")
    assert demo.locator("#signed").is_hidden() and not demo.is_checked("#consent")
    demo.click("#clear")
    assert not demo.inner_text("#answer") and not errors and not external
    # Use a synthetic microphone and the real AudioWorklet. No automatic inference.
    demo.add_init_script("""navigator.mediaDevices.getUserMedia = async () => {
      const sound = new AudioContext();
      const tone = sound.createOscillator(), sink = sound.createMediaStreamDestination();
      tone.connect(sink); tone.start();
      window.testMic = sink.stream;
      return sink.stream;
    }""")
    demo.goto(url)
    demo.check("#consent")
    demo.locator("#ptt:enabled").wait_for(timeout=3000)
    mic_start = len(calls)
    demo.keyboard.down("Shift")
    demo.keyboard.down("F8")
    demo.locator('#ptt[aria-pressed=true]').wait_for(timeout=5000)
    demo.keyboard.press("Escape")
    demo.keyboard.up("F8")
    demo.keyboard.up("Shift")
    assert not demo.input_value("#question") and len(calls)==mic_start
    assert demo.evaluate("testMic.getAudioTracks()[0].readyState")=="ended"
    demo.locator("#ptt").hover()
    demo.mouse.down()
    demo.locator('#ptt[aria-pressed=true]').wait_for(timeout=5000)
    demo.wait_for_timeout(600)  # Generate >200ms of non-silent input.
    demo.mouse.up()
    demo.get_by_text("질문 입력 완료",exact=False).wait_for(timeout=5000)
    assert "목요일" in demo.input_value("#question") and "목요일" in demo.input_value("#out")
    assert len(calls)==mic_start+1 and not demo.inner_text("#log")
    assert demo.evaluate("testMic.getAudioTracks()[0].readyState")=="ended"
    assert len(server.plan.prompts)==2 and not errors and not external
    # Exercise the actual synthesis and PCM conversion with a mock room.
    import shutil
    if shutil.which("espeak-ng"):
        from meet_bridge import Bridge
        server.participant = Bridge("mock")
        room = b.new_page()
        room.on("pageerror", lambda e: errors.append(str(e)))
        room.on("request", lambda r: external.append(r.url) if not r.url.startswith(url+"/") else None)
        room.set_default_timeout(7000)
        room.goto(url)
        room.check("#consent")
        room.click("#participant summary")
        room.fill("#botUrl","https://meet.google.com/abc-defg-hij")
        room.once("dialog", lambda d: d.accept())
        room.click("#joinBot")
        room.click("#muteBot")
        room.check("#relay")
        with room.expect_response(url+"/participant/play") as sent:
            room.click("#ttsTest")
        assert sent.value.ok and any(sent.value.request.post_data_buffer)
        room.get_by_text("재생 완료", exact=True).wait_for()
        with room.expect_response(url+"/participant/leave") as left:
            room.uncheck("#consent")
        assert left.value.ok and not room.is_checked("#relay")
        assert len(server.plan.prompts)==2 and not errors and not external
        server.participant.close()
        print("PASS — Korean TTS to mock participant, consent withdrawal, no extra model call")
    b.close()
    server.shutdown()
    print("PASS — synthetic tab audio, local transport, clipboard, reset, mobile width, no external requests")
