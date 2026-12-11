"""Hugging Face Spaces entrypoint (Gradio SDK -> runs AutoCVAT FastAPI natively on port 7860)."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("YOLO_CONFIG_DIR", "/tmp/Ultralytics")

# Ensure writable scratch directories exist
(ROOT / "scratch" / "landing_data").mkdir(parents=True, exist_ok=True)
(ROOT / "scratch" / "ace_studio").mkdir(parents=True, exist_ok=True)

# Auto-download & verify ACE Web Runtime models (YOLO11s + PAL5) on first boot
_REQ_MODELS = (
    ROOT / "runs" / "ace_generators" / "bdd100k_yolo11s.pt",
    ROOT / "runs" / "pal_v223_archive" / "round5" / "checkpoint" / "last.pt",
)
if not all(p.is_file() for p in _REQ_MODELS):
    print("[AutoCVAT HF] Downloading & verifying ACE Web Runtime models...", flush=True)
    subprocess.check_call([sys.executable, str(ROOT / "tools" / "ace_web_runtime.py")], cwd=str(ROOT))

import uvicorn
from fastapi.responses import RedirectResponse
import server  # initializes FastAPI app + all AutoCVAT Studio, Landing & Admin routes

app = server.app


@app.middleware("http")
async def _hf_root_redirect(request, call_next):
    if request.url.path == "/" and "text/html" in (request.headers.get("accept") or ""):
        return RedirectResponse(url="/landing", status_code=302)
    return await call_next(request)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "7860"))
    print(f"[AutoCVAT HF] Starting AutoCVAT Studio + Landing + Admin on 0.0.0.0:{port}", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=port)
