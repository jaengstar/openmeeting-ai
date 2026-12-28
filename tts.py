"""Offline Korean TTS: spawn a local engine with untrusted text on stdin only."""
import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
import threading
import wave
from pathlib import Path
from typing import Protocol


class Provider(Protocol):
    def synthesize(self, text: str, rate: int) -> tuple[bytes, int]:
        """Return mono signed 16-bit little-endian PCM and sample rate."""


def clean(text):
    # Prevent phoneme directives. Text reaches engines on stdin, never in arguments.
    return re.sub(r"[\[\]\x00-\x1f]", " ", text)


class MacVoice:
    """The Korean voice built into macOS, held in one helper process."""
    command = [sys.executable, str(Path(__file__).with_name("tts_macos.py"))]
    limit = 12

    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None

    def synthesize(self, text, rate):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                self.close()
                self.proc = subprocess.Popen(self.command, stdin=subprocess.PIPE,
                                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                             start_new_session=True)
            proc = self.proc
            timer = threading.Timer(self.limit, proc.kill)
            timer.start()
            try:
                proc.stdin.write(json.dumps({"text": clean(text), "rate": rate}).encode() + b"\n")
                proc.stdin.flush()
                head = proc.stdout.readline()
                if not head:
                    # Exit code 3: no Korean voice, or the bridge cannot load.
                    if proc.wait() == 3:
                        raise FileNotFoundError("Install a Korean voice")
                    raise OSError("speech helper stopped")
                info = json.loads(head)
                pcm = proc.stdout.read(info["bytes"])
                hz = info["hz"]
                if (len(pcm) != info["bytes"] or not pcm or not 8000 <= hz <= 48000
                        or len(pcm) > hz * 60):
                    raise ValueError("invalid audio")
                return pcm, hz
            except BaseException:
                # The pipe may hold a partial reply. Never reuse it.
                self.close()
                raise
            finally:
                timer.cancel()

    def close(self):
        proc, self.proc = self.proc, None
        if proc:
            proc.kill()
            proc.wait()
            for pipe in (proc.stdin, proc.stdout):
                try:
                    pipe.close()
                except OSError:
                    pass


class EspeakNG:
    def synthesize(self, text, rate):
        plain = clean(text)
        binary = shutil.which("espeak-ng")
        if not binary:
            raise FileNotFoundError("Install espeak-ng")
        result = subprocess.run(
            [binary, "-v", "ko", "-s", str(rate), "-b", "1", "--stdin", "--stdout"],
            input=plain.encode(), capture_output=True, timeout=8, check=True)
        # stdout WAV headers can have placeholder sizes. Use actual sample bytes.
        with wave.open(io.BytesIO(result.stdout), "rb") as wav:
            hz = wav.getframerate()
            if not 8000 <= hz <= 48000 or wav.getnchannels() != 1 or wav.getsampwidth() != 2:
                raise ValueError("unexpected sample format")
            pcm = wav.readframes(hz * 30 + 1)
            if not pcm or len(pcm) > hz * 60 or len(pcm) % 2:
                raise ValueError("invalid duration")
            return pcm, hz


def choose():
    if sys.platform == "darwin" and importlib.util.find_spec("AVFoundation"):
        return MacVoice()
    return EspeakNG()


provider = choose()


def prepare():
    """Load the voice early; the first sentence otherwise waits over a second."""
    if isinstance(provider, MacVoice):
        try:
            provider.synthesize("네", 165)
        except (OSError, ValueError):
            pass  # The page reports the problem when speech is requested.


_gate = threading.BoundedSemaphore(2)


def serve(handler, provider: Provider):
    if not _gate.acquire(blocking=False):
        return handler.reply({}, 429)
    try:
        size = int(handler.headers.get("Content-Length", "0"))
        if not 0 < size <= 4096 or handler.headers.get_content_type() != "application/json":
            return handler.reply({}, 400)
        handler.connection.settimeout(8)
        body = json.loads(handler.rfile.read(size))
        if not isinstance(body, dict):
            return handler.reply({}, 400)
        text, rate = body.get("text"), body.get("rate")
        if (not isinstance(text, str) or not text.strip() or len(text) > 180
                or type(rate) is not int or not 110 <= rate <= 240):
            return handler.reply({}, 400)
        pcm, hz = provider.synthesize(text, rate)
    except FileNotFoundError:
        return handler.reply({"error": "engine"}, 503)
    except (ValueError, OSError, RecursionError, wave.Error, EOFError, subprocess.SubprocessError):
        return handler.reply({}, 422)
    finally:
        _gate.release()
    handler.send_response(200)
    handler.send_header("Content-Type", "application/octet-stream")
    handler.send_header("X-Sample-Rate", str(hz))
    handler.send_header("Content-Length", str(len(pcm)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(pcm)
