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
        def execute(self, action, payload):
            assert action == "state"
            return dict(active="test",accounts={"test":"mock"},models={"test-model":"모의 모델","gpt-4":"GPT-4"},
                        ticket="demo",requests=len(self.prompts))
        def ask(self, model, prompt, ticket):
            assert model=="test-model" and ticket=="demo"
            self.prompts.append(prompt)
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
    assert demo.is_hidden("#localOptions")
    assert "미등록" in demo.inner_text("#compare")
    demo.select_option("#models","gpt-4")
    assert "cl100k_base" in demo.inner_text("#compare")
    demo.select_option("#models","test-model")
    assert "o200k_base" in demo.inner_text("#compare")
    prompt = demo.input_value("#out")
    assert "수요일" in prompt and "비공개" not in prompt
    def cancel(d):
        assert demo_total in d.message and prompt in d.message
        d.dismiss()
    demo.click("summary")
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
    demo.click("#clear")
    assert not demo.inner_text("#answer") and not errors and not external
    b.close()
    server.shutdown()
    print("PASS — synthetic tab audio, local transport, clipboard, reset, mobile width, no external requests")
