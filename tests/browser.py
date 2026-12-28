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
    return "주문 검증은 수요일입니다."

with make_server(0, fake_stt) as server, sync_playwright() as p:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    page = b.new_page(permissions=["clipboard-read","clipboard-write"])
    errors,external = [],[]
    page.on("pageerror",lambda e: errors.append(str(e)))
    url="http://"+server.host
    page.on("request", lambda r: external.append(r.url) if not r.url.startswith(url+"/") else None)
    page.add_init_script("""navigator.mediaDevices.getDisplayMedia=async () => {
      const sound = new AudioContext();
      const oscillator=sound.createOscillator(), sink=sound.createMediaStreamDestination();
      oscillator.connect(sink); oscillator.start(); oscillator.stop(sound.currentTime+1);
      const video=document.createElement("canvas").captureStream(1).getVideoTracks()[0];
      video.getSettings=()=>({displaySurface:"browser"});
      return new MediaStream([video,...sink.stream.getTracks()]);
    }""")
    page.goto(url)
    page.click("#example")
    assert "민지" in page.input_value("#out")
    page.click("#copy")
    assert page.evaluate("navigator.clipboard.readText()") == page.input_value("#out")
    page.click("#picks button")
    assert "민지" not in page.input_value("#out")
    page.select_option("#mode","off")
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
            return dict(active=self.active,accounts={self.active:"mock"},models={"test-model":"모의 모델"},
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
    demo.on("pageerror",lambda e: errors.append(str(e)))
    demo.on("request", lambda r: external.append(r.url) if not r.url.startswith(url+"/") else None)
    demo.once("dialog", lambda d: d.accept())
    demo.goto(url+"/#connect=test-only")
    demo.locator("#ask").wait_for()
    assert "#connect" not in demo.url
    demo.check("#consent")
    demo.fill("#notes","일정은 수요일입니다.\n비공개 자료가 있습니다.")
    demo.click("#add")
    demo.fill("#question","일정은 언제야?")
    prompt = demo.input_value("#out")
    assert "수요일" in prompt and "비공개" not in prompt
    demo.once("dialog", lambda d: d.dismiss())
    demo.click("#ask")
    assert not server.plan.prompts
    demo.once("dialog", lambda d: d.accept())
    demo.click("#ask")
    demo.get_by_text("답변 완료").wait_for(timeout=5000)
    assert demo.inner_text("#answer")=="테스트 응답"
    assert server.plan.prompts==[prompt]
    demo.locator('#ask:disabled').wait_for(timeout=3000)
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
    b.close()
    server.shutdown()
    print("PASS — synthetic tab audio, local transport, clipboard, reset, mobile width, no external requests")
