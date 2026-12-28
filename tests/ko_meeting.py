"""Synthetic Korean meeting for macOS. No files containing speech or transcripts."""
import argparse
import base64
import io
import math
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import local_whisper, make_server
from tools.verify_stt import normalize


def agenda():
    topics = "결제 배송 보안 홍보 교육 행사 계약 구매 개발 상담".split()
    names = "민지 준호 지수 현우 수진 은지 유진 지훈 정우 수빈".split()
    days = "월화수목금토일월화수목금토"
    amounts = "백 이백 삼백 오백 팔백 천 이천 삼천 오천 일".split()
    numbers = [100, 200, 300, 500, 800, 1000, 2000, 3000, 5000, 1]
    for i, topic in enumerate(topics):
        start, end = days[i] + "요일", days[i+3] + "요일"
        unit = "만" if i < 9 else "억"
        yield f"{topic} 담당자는 {names[i]}입니다.", names[i]
        yield f"{topic} 일정은 {start}에서 {end}로 변경되었습니다.", start + "에서" + end + "로"
        amount = amounts[i] + unit
        # Avoid counting 백만원 inside 이백만원 or 100만원 inside 1100만원.
        number = numbers[i]
        mixed = f"{number//1000}천" if number >= 1000 else f"{number//100}백" if number >= 100 else "1"
        pattern = rf"(?<![0-9일이삼사오육칠팔구십백천만억])(?:{amount}|{number}{unit}|{mixed}{unit})원"
        yield f"{topic} 예산은 {amount} 원입니다.", pattern


def synthesize():
    import numpy as np

    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / "synth"
        subprocess.run(["swiftc", Path(__file__).with_name("synth_ko.swift"), "-o", binary], check=True)
        for phrase, _ in agenda():
            p = subprocess.run([binary, phrase], capture_output=True, check=True, timeout=20)
            hz = float(p.stderr.splitlines()[-1])
            raw = np.frombuffer(p.stdout, dtype="<f4")
            data = np.interp(np.arange(0, len(raw), hz / 16000), np.arange(len(raw)), raw)
            yield (data.clip(-1, 1) * 32767).round().astype("<i2").tobytes()


def wav(pcm):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", ""))
        out.writeframes(pcm)
    return buf.getvalue()


def percentiles(values):
    if not values:
        return None
    return [round(statistics.median(values)), round(sorted(values)[math.ceil(.95 * len(values)) - 1])]


def benchmark(model, clips):
    import psutil

    run = local_whisper(model)
    elapsed, hits, rss = [], [0, 0, 0], []
    for i, (pcm, (_, expected)) in enumerate(zip(clips, agenda(), strict=True)):
        audio = wav(pcm)
        start = time.perf_counter()
        text = run(audio)
        elapsed.append((time.perf_counter()-start)*1000)
        hits[i%3] += bool(re.search(expected, normalize(text)))
        rss.append(round(psutil.Process().memory_info().rss / 2**20))
    print(model, "hits", hits, "p50/p95 ms", percentiles(elapsed),
          "max sampled RSS MiB", max(rss), flush=True)


# Connect a synthetic browser stream to the normal AudioWorklet. No device access.
STREAM = """
navigator.mediaDevices.getDisplayMedia = async () => {
    const v = document.createElement("canvas").captureStream(1).getVideoTracks()[0];
    v.getSettings = () => ({displaySurface:"browser"});
    const context = new AudioContext({sampleRate:16000});
    await context.resume();
    const sink = context.createMediaStreamDestination();
    window.playClip = encoded => {
        const pcm = new Int16Array(Uint8Array.from(atob(encoded), c=>c.charCodeAt(0)).buffer);
        const buffer = context.createBuffer(1,pcm.length,16000);
        buffer.copyToChannel(Float32Array.from(pcm,x=>x/32768),0);
        const source = context.createBufferSource();
        source.buffer = buffer;
        source.connect(sink);
        source.start(context.currentTime + .1);
    };
    return new MediaStream([v,...sink.stream.getTracks()]);
};
"""


def wait_for(page, condition, arg=None, timeout=10):
    # page.wait_for_function() can need eval(), which the app's CSP forbids.
    deadline = time.monotonic() + timeout
    while not page.evaluate(condition, arg):
        assert time.monotonic() < deadline, condition
        page.wait_for_timeout(30)


def soak(model, clips, seconds, interval):
    import psutil
    from playwright.sync_api import sync_playwright

    outside, asks, responses, errors = [], [], [], []
    process = psutil.Process()

    def guard(event, args):
        if event == "socket.connect" and isinstance(args[1], tuple) and args[1][0] != "127.0.0.1":
            outside.append(1)
            raise PermissionError("non-loopback connection")

    sys.addaudithook(guard)
    run = local_whisper(model)

    def timed(blob):
        start = time.perf_counter()
        text = run(blob)
        responses.append((text, (time.perf_counter() - start)*1000))
        return text

    with make_server(0, timed) as server, sync_playwright() as p:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = "http://" + server.host
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        page = browser.new_page()
        page.on("pageerror", lambda _: errors.append(1))

        def route(r):
            if not r.request.url.startswith(base + "/"):
                outside.append(1)
                return r.abort()
            if r.request.url == base + "/plan/ask":
                asks.append(1)
            r.continue_()

        page.route("**/*", route)
        page.add_init_script(STREAM)
        page.goto(base)
        page.check("#consent")
        page.click("#listen")
        wait_for(page, "() => !!node?.port.onmessage")
        start = time.monotonic()
        hits, counts = [0]*3, [0]*3
        patterns = [pattern for _, pattern in agenda()]
        memory = []
        previous = 0
        for i in range(math.ceil(seconds / interval)):
            pcm = clips[i % len(clips)]
            page.evaluate("data => playClip(data)", base64.b64encode(pcm).decode())
            counts[i%3] += 1
            deadline = start + min((i+1)*interval, seconds)
            while time.monotonic() < deadline:
                memory.append(round(process.memory_info().rss / 2**20))
                page.wait_for_timeout(min(1000, (deadline - time.monotonic())*1000))
            fresh = responses[previous:]
            previous = len(responses)
            text = normalize(" ".join(t for t, _ in fresh))
            hits[i%3] += bool(re.search(patterns[i%len(patterns)], text))
            print("seconds", round(time.monotonic()-start), "clips", sum(counts),
                  "hits", hits, "RSS MiB", memory[-1], "max", max(memory),
                  "outside", len(outside), "ask", len(asks), "errors", len(errors),
                  page.inner_text("#audioStats"), flush=True)
        print("counts", counts, "hits", hits, "responses", len(responses),
              "STT ms", percentiles([ms for _, ms in responses]),
              "UI ms", percentiles(page.evaluate("delays")),
              "RSS first/last minute median", statistics.median(memory[:60]),
              statistics.median(memory[-60:]), flush=True)
        assert page.evaluate("() => !!stream && !busy && !queue.length")
        page.uncheck("#consent")
        assert not page.inner_text("#log") and not outside and not asks and not errors
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("models", nargs="+")
    parser.add_argument("--seconds", type=int, default=0, help="real-time Chrome soak per model")
    parser.add_argument("--interval", type=int, default=30)
    args = parser.parse_args()
    if args.seconds and (args.interval < 7 or args.seconds % args.interval):
        parser.error("use whole intervals of at least 7 seconds")
    samples = list(synthesize())
    for path in args.models:
        if args.seconds:
            soak(path, samples, args.seconds, args.interval)
        else:
            benchmark(path, samples)
