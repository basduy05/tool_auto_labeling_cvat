"""Launch local Studio and Ollama on loopback. Cloud evaluators stay available only if their keys are set."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import webbrowser

import httpx

ROOT = Path(__file__).resolve().parents[1]
STUDIO = "http://127.0.0.1:5001"
OLLAMA = "http://127.0.0.1:11434"


def get(url):
    try:
        r = httpx.get(url, timeout=3, trust_env=False)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError):
        return None


def main():
    os.chdir(ROOT)
    os.environ.update(
        OLLAMA_HOST="127.0.0.1:11434",
        OLLAMA_NO_CLOUD="1",
        OLLAMA_NUM_PARALLEL="1",
        OLLAMA_KEEP_ALIVE="1m",
        AUTOCVAT_VLM_LOCAL_ONLY="1",
        PYTHONUTF8="1",
    )
    model = "qwen3-vl:4b-instruct"
    exe = ROOT / "scratch/ollama-local/ollama.exe"
    if not exe.is_file():
        exe = shutil.which("ollama")
    tags = get(OLLAMA + "/api/tags")
    if tags is None:
        if not exe:
            sys.exit("Cài Ollama cho Windows rồi chạy lại. https://ollama.com/download/windows")
        (ROOT / "scratch").mkdir(exist_ok=True)
        with open("scratch/ollama-local.log", "ab") as log:
            proc = subprocess.Popen(
                [exe, "serve"],
                env={k: v for k, v in os.environ.items() if k not in ("DASHSCOPE_API_KEY", "OPENROUTER_API_KEY")},
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        for _ in range(30):
            time.sleep(1)
            tags = get(OLLAMA + "/api/tags")
            if tags is not None or proc.poll() is not None:
                break
        if tags is None:
            sys.exit("Không mở được Ollama. Xem scratch/ollama-local.log")
    if not any(m["name"] == model for m in tags.get("models", [])):
        if not exe:
            sys.exit("Chạy ollama pull " + model)
        subprocess.run([exe, "pull", model], check=True)
    if not get(STUDIO + "/health"):
        subprocess.run([sys.executable, "tools/start_ace_web.py", "--daemon"], check=True)
    for _ in range(60):
        state = get(STUDIO + "/m31/ace/vlm/status?vlm_profile=local_4b")
        if state:
            if not state.get("ready"):
                sys.exit(state.get("error", "Cổng 5001 đang chạy cấu hình khác."))
            print("Studio · PAL5 mặc định · Qwen3-VL 4B cục bộ", STUDIO + "/studio")
            webbrowser.open(STUDIO + "/studio")
            return
        time.sleep(1)
    sys.exit("Chưa kết nối được Studio. Kiểm tra scratch/autocvat_server.log")


if __name__ == "__main__":
    main()
