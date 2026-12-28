"""Prepare or start the combined desktop test without signing in or sending."""
import argparse
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import venv

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
MODEL = ROOT / "models/base"


def launch(command, grace=45):
    """Let Ctrl+C reach the server and wait until it leaves Meet and signs out."""
    child = subprocess.Popen(command)
    # subprocess.call() would kill the server 0.25 s after Ctrl+C.
    signal.signal(signal.SIGTERM, lambda *_: child.terminate())
    deadline = None
    while True:
        try:
            left = None if deadline is None else max(0, deadline - time.monotonic())
            return child.wait(left)
        except KeyboardInterrupt:
            deadline = deadline or time.monotonic() + grace
        except subprocess.TimeoutExpired:
            child.kill()
            return child.wait()


def setup():
    npm = shutil.which("npm")
    if not npm or sys.version_info < (3, 10):
        raise SystemExit("Python 3.10+ 및 Node.js 22+ (npm 포함)를 설치하세요.")
    subprocess.run([npm, "ci", "--ignore-scripts"], check=True)
    subprocess.run([npm, "run", "build"], check=True)
    if not PYTHON.exists():
        venv.create(ENV, with_pip=True)
    subprocess.run([PYTHON, "-m", "pip", "install", "-r", "requirements-chatgpt.txt",
                    "faster-whisper==1.2.1", "av==16.1.0", "huggingface_hub"], check=True)
    subprocess.run([PYTHON, "-c",
                    "from huggingface_hub import snapshot_download; "
                    "snapshot_download('Systran/faster-whisper-base', local_dir='models/base', "
                    "allow_patterns=['*.json','model.bin','vocabulary.*'])"], check=True)
    subprocess.run([PYTHON, "tools/check_local.py"], check=True)
    print("모델 로드 성공. 같은 명령에서 --setup을 빼고 실행하세요.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--setup", action="store_true", help="Install dependencies and test model loading")
    parser.add_argument("--participant", choices=["mock", "docker"])
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.setup:
        setup()
    elif not all(p.is_file() for p in (PYTHON, MODEL / "model.bin", ROOT / "web/context.bundle.js")):
        raise SystemExit("먼저 python run_meet.py --setup 을 실행하세요.")
    else:
        command = [PYTHON, "server.py", "--model", MODEL, "--chatgpt"]
        if args.participant:
            command.extend(["--participant", args.participant])
        sys.exit(launch(command))
