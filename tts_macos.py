"""Persistent macOS speech process: JSON lines in, a JSON header plus PCM out.

Loading a voice takes over a second, so keep one process. Never plays audio.
"""
import json
import sys
from array import array

try:
    import AVFoundation as av
    from Foundation import NSDate, NSRunLoop
except ImportError:
    sys.exit(3)  # Reported as a missing engine, not as a failed sentence.


def korean_voice():
    voices = [v for v in av.AVSpeechSynthesisVoice.speechVoices() if v.language() == "ko-KR"]
    # Enhanced voices that the user installed rank above the compact default.
    return max(voices, key=lambda v: (v.quality(), "Yuna" in v.identifier()), default=None)


def synthesize(engine, voice, text, rate):
    utterance = av.AVSpeechUtterance.speechUtteranceWithString_(text)
    utterance.setVoice_(voice)
    utterance.setRate_(.5 + (rate - 165) * .002)
    samples, state = array("h"), {"done": False, "hz": 0}

    def receive(buffer):
        count = buffer.frameLength()
        if not count:
            state["done"] = True
            return
        fmt = buffer.format()
        state["hz"] = int(fmt.sampleRate())
        if buffer.floatChannelData():
            data = buffer.floatChannelData()[0]
            samples.extend(round(max(-1, min(1, x)) * 32767) for x in data[0:count])
        else:
            samples.extend(buffer.int16ChannelData()[0][0:count])

    engine.writeUtterance_toBufferCallback_(utterance, receive)
    loop = NSRunLoop.mainRunLoop()
    while not state["done"]:  # The parent process enforces the time limit.
        loop.runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(.005))
    if sys.byteorder == "big":
        samples.byteswap()
    return state["hz"], samples.tobytes()


def main():
    voice, engine = korean_voice(), av.AVSpeechSynthesizer.alloc().init()
    if voice is None:
        sys.exit(3)
    for line in sys.stdin.buffer:
        job = json.loads(line)
        hz, pcm = synthesize(engine, voice, job["text"], job["rate"])
        sys.stdout.buffer.write(json.dumps({"hz": hz, "bytes": len(pcm)}).encode() + b"\n" + pcm)
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
