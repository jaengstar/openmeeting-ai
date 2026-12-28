"""Single-user loopback server. Only accept audio from the local project page."""
import argparse
import io
import wave
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB = Path(__file__).resolve().parent / "web"
ASSETS = {"/voice.js": ("voice.js", "text/javascript"), "/": ("index.html", "text/html"), "/context.js": ("context.js", "text/javascript"),
          "/app.js": ("app.js", "text/javascript")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, data, status=200, mime="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                         "style-src 'unsafe-inline'; connect-src 'self'; worker-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.reply({}, 403)
        if self.path == "/health":
            return self.reply({"stt": self.server.transcribe is not None})
        if self.path not in ASSETS:
            return self.reply({}, 404)
        name, mime = ASSETS[self.path]
        self.reply((WEB / name).read_bytes(), mime=mime)

    def do_POST(self):
        if (self.path != "/stt" or self.headers.get("Host") != self.server.host
                or self.headers.get("Origin") != "http://" + self.server.host
                or self.headers.get("X-Local-Meeting") != "1"):
            return self.reply({}, 403)
        if self.server.transcribe is None:
            return self.reply({}, 503)
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.reply({}, 400)
        if self.headers.get_content_type() != "audio/x-pcm" or length % 2 or not 0 < length <= 256_000:
            return self.reply({}, 400)
        if not self.server.lock.acquire(blocking=False):
            return self.reply({}, 429)
        try:
            self.connection.settimeout(12)
            blob = self.rfile.read(length)
            if len(blob) != length:
                return self.reply({}, 400)
            audio = io.BytesIO()
            with wave.open(audio,"wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", ""))
                wav.writeframes(blob)
            text = self.server.transcribe(audio.getvalue())
        except Exception:
            return self.reply({}, 422)
        finally:
            self.server.lock.release()
        self.reply({"text": text})


def make_server(port, transcribe=None):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.host = f"127.0.0.1:{server.server_port}"
    server.transcribe = transcribe
    server.lock = threading.Lock()
    return server


def local_whisper(model_path):
    from faster_whisper import WhisperModel
    model = WhisperModel(str(Path(model_path).resolve(strict=True)),
                         device="cpu", compute_type="int8", local_files_only=True)

    def transcribe(blob):
        segments, _ = model.transcribe(io.BytesIO(blob), language="ko", vad_filter=True,
                                      condition_on_previous_text=False, beam_size=1)
        return " ".join(segment.text.strip() for segment in segments)
    return transcribe


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--model", help="Path to a pre-downloaded faster-whisper model")
    args = parser.parse_args()
    with make_server(args.port, local_whisper(args.model) if args.model else None) as server:
        print("http://" + server.host, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
