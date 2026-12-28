"""Check both real services on loopback without an account or microphone."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chatgpt import Plan
from server import local_whisper, make_server


def check():
    with TemporaryDirectory() as temp, make_server(0, local_whisper("models/base")) as server:
        server.plan = Plan(server.host, directory=Path(temp))
        origin = "http://" + server.host
        headers = {"Origin": origin, "X-Local-Meeting": "1", "X-Meeting-Key": server.plan.key}
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with httpx.Client(base_url=origin, headers=headers, trust_env=False, timeout=30) as client:
                client.get("/context.js").raise_for_status()
                result = client.post("/stt", content=bytes(32000),
                                     headers={"Content-Type": "audio/x-pcm"})
                if result.raise_for_status().json() != {"text": ""}:
                    raise RuntimeError("Unexpected output for silence")
                state = client.post("/plan/state", json={}).raise_for_status().json()
                if state["active"] or state["requests"] != 0:
                    raise RuntimeError("Expected an idle, signed-out session")
        finally:
            server.shutdown()
            server.plan.client.close()


if __name__ == "__main__":
    check()
