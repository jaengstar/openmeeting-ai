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
    b.close()
    server.shutdown()
    print("PASS — synthetic tab audio, local transport, clipboard, reset, mobile width, no external requests")
