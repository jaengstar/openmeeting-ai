"""Prepare or start the combined desktop test without signing in or sending."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
MODEL = ROOT / "models/base"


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
    if sys.platform == "darwin":
        subprocess.run([PYTHON, "-m", "pip", "install", "-r", "requirements-tts-macos.txt"], check=True)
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
        try:
            command = [PYTHON, "server.py", "--model", MODEL, "--chatgpt"]
            if args.participant:
                command.extend(["--participant", args.participant])
            sys.exit(subprocess.call(command))
        except KeyboardInterrupt:
            pass
