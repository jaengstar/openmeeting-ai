"""Single-user loopback server. Only accept audio from the local project page."""
import argparse
import errno
from contextlib import closing, suppress
import secrets
import signal
from urllib.parse import parse_qs, urlsplit
import io
import wave
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB = Path(__file__).resolve().parent / "web"
ASSETS = {"/participant.js": ("participant.js", "text/javascript"),
          "/plan.js": ("plan.js", "text/javascript"),
          "/voice.js": ("voice.js", "text/javascript"), "/": ("index.html", "text/html"), "/context.js": ("context.bundle.js", "text/javascript"),
          "/mic.js": ("mic.js", "text/javascript"),
          "/app.js": ("app.js", "text/javascript")}


ASSETS["/tts.js"] = ("tts.js", "text/javascript")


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
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                         "style-src 'unsafe-inline'; connect-src 'self'; worker-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.reply({}, 403)
        if self.path.startswith("/auth/callback?") and self.server.plan:
            return self.callback()
        if self.path == "/health":
            return self.reply({"stt": self.server.transcribe is not None,
                               "participant": getattr(self.server.participant,"mode",None)})
        if self.path not in ASSETS:
            return self.reply({}, 404)
        name, mime = ASSETS[self.path]
        self.reply((WEB / name).read_bytes(), mime=mime)

    def callback(self):
        from chatgpt import Problem
        plan = self.server.plan
        if not plan or not plan.lock.acquire(blocking=False):
            return self.reply({}, 409)
        try:
            values = parse_qs(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=20)
            if any(len(v) != 1 for v in values.values()):
                raise Problem("state")
            plan.callback({k: v[0] for k,v in values.items()})
            message = "연결되었습니다. 이 창을 닫고 OpenMeeting AI로 돌아가세요."
        except Problem as exc:
            message = "연결하지 못했습니다. 앱에서 권한과 계정을 확인하고 다시 시도하세요. (" + str(exc) + ")"
            if str(exc) == "scope":
                message = "계정은 확인했지만 구독 사용 권한이 없습니다. 앱에서 권한을 설정하세요."
        except Exception:
            message = "로그인 응답을 확인할 수 없습니다. 앱에서 다시 연결하세요."
        finally:
            plan.lock.release()
        self.reply(message.encode(), mime="text/plain")

    def plan_request(self):
        plan = self.server.plan
        key = self.headers.get("X-Meeting-Key", "")
        if not plan or not key.isascii() or not secrets.compare_digest(key, plan.key):
            return self.reply({}, 403)
        from chatgpt import Problem
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 32768 or self.headers.get_content_type() != "application/json":
                return self.reply({}, 400)
            self.connection.settimeout(8)
            params = json.loads(self.rfile.read(length))
            if not isinstance(params, dict):
                return self.reply({}, 400)
        except (ValueError, RecursionError, OSError):
            return self.reply({}, 400)

        command = self.path[6:]
        # A blocked upstream read holds plan.lock. Only the matching attempt
        # can be cancelled concurrently, using the same loopback protections.
        if command == "cancel":
            try:
                return self.reply(plan.cancel(params.get("ticket")))
            except Problem as exc:
                return self.reply({"error":str(exc)}, 409)
            except Exception:
                return self.reply({"error":"network"}, 400)
        if not plan.lock.acquire(blocking=False):
            return self.reply({"error":"busy"}, 409)
        streaming = False
        try:
            if command != "ask":
                return self.reply(plan.execute(command, params))
            if params.get("confirmed") is not True or not all(
                    isinstance(params.get(k), str) for k in ("model", "prompt", "ticket")):
                return self.reply({}, 400)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            streaming = True
            with closing(plan.ask(params["model"], params["prompt"], params["ticket"])) as stream:
                for item in stream:
                    self.wfile.write(json.dumps(item).encode() + b"\n")
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception as exc:
            error = {"error": str(exc) if isinstance(exc, Problem) else "provider"}
            with suppress(OSError):
                if streaming:
                    self.wfile.write(json.dumps(error).encode() + b"\n")
                else:
                    self.reply(error, 400)
        finally:
            plan.lock.release()

    def do_POST(self):
        if (self.headers.get("Host") != self.server.host
                or self.headers.get("Origin") != "http://" + self.server.host
                or self.headers.get("X-Local-Meeting") != "1"):
            return self.reply({}, 403)
        if self.path == "/tts":
            import tts
            return tts.serve(self, tts.EspeakNG())
        if self.path.startswith("/participant/"):
            from meet_bridge import handle
            return handle(self)
        if self.path.startswith("/plan/"):
            return self.plan_request()
        if self.path != "/stt":
            return self.reply({},404)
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
    server.participant = None
    server.plan = None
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


def shutdown(server):
    """Leave the meeting and revoke the ChatGPT grant within a bounded time."""
    if server.participant:
        server.participant.close()
    plan = server.plan
    if not plan:
        return
    # An unfinished answer holds plan.lock. Cancel it instead of waiting for it.
    attempt = plan.attempt
    if attempt:
        with suppress(Exception):
            plan.cancel(attempt["ticket"])
    if not plan.lock.acquire(timeout=8):
        print("ChatGPT 연결을 해제하지 못했습니다. ChatGPT 설정에서 확인하세요.")
        return
    try:
        if plan.logout().get("warning"):
            print("ChatGPT 설정에서 연결 해제 상태를 확인하세요.")
        plan.client.close()
    finally:
        plan.lock.release()


def interrupt(*_):
    raise KeyboardInterrupt


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--model", help="Path to a pre-downloaded faster-whisper model")
    parser.add_argument("--chatgpt", action="store_true", help="Enable optional ChatGPT plan integration")
    parser.add_argument("--participant", choices=["mock","docker"])
    args = parser.parse_args()
    if not (WEB / "context.bundle.js").is_file():
        parser.error("Run npm ci and npm run build before starting the server.")
    try:
        server = make_server(args.port, local_whisper(args.model) if args.model else None)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        parser.error(f"Port {args.port} is in use. Stop the other server or pass --port.")
    # A closed terminal window or a stop request needs the same cleanup as Ctrl+C.
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), interrupt)
    with server:
        if args.participant:
            from meet_bridge import Bridge
            server.participant = Bridge(args.participant)
        url = "http://" + server.host
        if args.chatgpt:
            import webbrowser
            from chatgpt import Plan
            server.plan = Plan(server.host)
            if not webbrowser.open(url + "/#connect=" + server.plan.key):
                raise SystemExit("Open this mode on a desktop with a default browser.")
            print("ChatGPT 연결은 자동으로 열린 탭에서만 사용할 수 있습니다.", flush=True)
        print(url, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            # Every step above is time-bounded; a second Ctrl+C must not cut it short.
            for name in ("SIGINT", "SIGTERM", "SIGHUP"):
                if hasattr(signal, name):
                    signal.signal(getattr(signal, name), signal.SIG_IGN)
            shutdown(server)
