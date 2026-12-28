"""Offline Korean TTS: spawn a local engine with untrusted text on stdin only."""
import io
import json
import re
import shutil
import subprocess
import threading
import wave
from typing import Protocol


class Provider(Protocol):
    def synthesize(self, text: str, rate: int) -> tuple[bytes, int]:
        """Return mono signed 16-bit little-endian PCM and sample rate."""


class EspeakNG:
    def synthesize(self, text, rate):
        # Prevent phoneme directives and keep all data out of process arguments.
        plain = re.sub(r"[\[\]\x00-\x1f]", " ", text)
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
