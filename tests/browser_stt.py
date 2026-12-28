"""Chrome regression tests with in-memory PCM, no real capture or permission."""
import os
import sys
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import make_server

responses = iter(["배포는 다음 주 목요일", "목요일 오후입니다.", "오후입니다. 취소합니다.", ""])
urls = []

def wait_for(page, condition, arg=None, timeout=10):
    # page.wait_for_function() can need eval(), which the app's CSP forbids.
    deadline = time.monotonic() + timeout
    while not page.evaluate(condition, arg):
        assert time.monotonic() < deadline, condition
        page.wait_for_timeout(30)


broken = []


def transcribe(_):
    if broken:
        raise broken.pop()
    return next(responses, "")


with make_server(0, transcribe) as server, sync_playwright() as p:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    page = browser.new_page()
    base = "http://" + server.host
    page.on("request", lambda r: urls.append(r.url))
    page.add_init_script("""navigator.mediaDevices.getDisplayMedia = async () => {
        const v = document.createElement("canvas").captureStream(1).getVideoTracks()[0];
        v.getSettings = () => ({displaySurface:"browser"});
        const sink = new AudioContext().createMediaStreamDestination();
        return new MediaStream([v,...sink.stream.getTracks()]);
    }""")
    page.goto(base)
    assert page.is_disabled("#listen")
    page.check("#consent")
    page.evaluate("""() => {
        window.synthetic = navigator.mediaDevices.getDisplayMedia;
        navigator.mediaDevices.getDisplayMedia = async () => {
            window.bad = await synthetic();
            bad.getVideoTracks()[0].getSettings = () => ({displaySurface:"monitor"});
            return bad;
        };
    }""")
    page.click("#listen")
    wait_for(page, "() => bad.getTracks().every(t=>t.readyState==='ended')")
    page.evaluate("""() => {
        navigator.mediaDevices.getDisplayMedia = async () => {
            window.silent = new MediaStream((await synthetic()).getVideoTracks());
            return silent;
        };
    }""")
    page.click("#listen")
    wait_for(page, "() => silent.getTracks().every(t=>t.readyState==='ended')")
    assert not any(x.endswith("/stt") for x in urls)
    page.evaluate("() => {navigator.mediaDevices.getDisplayMedia = synthetic}")
    page.click("#listen")
    wait_for(page, "() => !!node?.port.onmessage")
    page.evaluate("""() => {
        window.sendPCM = overlap => node.port.onmessage({data:{
            pcm:new Int16Array(16000), tailMs:400, overlap, at:audioCtx.currentTime
        }});
        sendPCM(false);
        sendPCM(true);
    }""")
    wait_for(page, "() => completed === 2")
    assert page.inner_text("#log").count("목요일") == 1
    page.evaluate("sendPCM(false)")
    wait_for(page, "() => completed === 3")
    assert "취소합니다" in page.inner_text("#log")
    page.evaluate("sendPCM(false)")
    wait_for(page, "() => completed === 4")
    assert "빈 결과 1" in page.inner_text("#audioStats")
    assert page.evaluate("delays.length") == 3
    page.evaluate("() => {sendPCM(false); sendPCM(false); document.querySelector('#listen').click()}")
    assert "누락 2" in page.inner_text("#audioStats")
    page.click("#listen")
    wait_for(page, "() => !!node?.port.onmessage")
    before = page.evaluate("completed")
    broken.append(ValueError())
    page.evaluate("() => {sendPCM(false); sendPCM(false)}")
    wait_for(page, "n => completed === n", arg=before + 1)
    assert page.inner_text("#listen") == "전사 중지", "one bad segment stopped transcription"
    broken.extend(ValueError() for _ in range(3))
    page.evaluate("() => {sendPCM(false); sendPCM(false); sendPCM(false)}")
    page.get_by_text("전사 오류로 중지", exact=False).wait_for(timeout=5000)
    page.uncheck("#consent")
    assert not page.inner_text("#log")
    assert all(x.startswith(base + "/") for x in urls)
    browser.close()
    server.shutdown()
    print("PASS — overlap, independent correction, empty response, cancellation")
