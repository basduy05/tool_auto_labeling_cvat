"""Hugging Face Spaces entrypoint (Gradio SDK -> runs AutoCVAT FastAPI natively on port 7860)."""
import os
import subprocess
import sys
from pathlib import Path

from tools import ace_web_runtime

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("YOLO_CONFIG_DIR", "/tmp/Ultralytics")
space_id = os.environ.get("HF_SPACE_ID") or os.environ.get("SPACE_ID")
zero_gpu = os.environ.get("SPACES_ZERO_GPU", "").lower() in ("1", "t", "true")
if zero_gpu:
    import spaces  # Initialize ZeroGPU before the server imports PyTorch.

# Ensure writable scratch directories exist
(ROOT / "scratch" / "landing_data").mkdir(parents=True, exist_ok=True)
(ROOT / "scratch" / "ace_studio").mkdir(parents=True, exist_ok=True)

# Space builds may omit large files from the checkout. Resolve them from the Hub.
if space_id or zero_gpu:
    manifest = ace_web_runtime.manifest_for(ROOT)
if space_id:
    ace_web_runtime.install_from_space(ROOT, space_id, manifest)
else:
    required_models = (
        ROOT / "runs" / "ace_generators" / "bdd100k_yolo11s.pt",
        ROOT / "runs" / "pal_v223_archive" / "round5" / "checkpoint" / "last.pt",
    )
    if not all(p.is_file() for p in required_models):
        subprocess.check_call([sys.executable, str(ROOT / "tools" / "ace_web_runtime.py")], cwd=str(ROOT))

import uvicorn
from fastapi.responses import RedirectResponse
import server  # initializes FastAPI app + all AutoCVAT Studio, Landing & Admin routes

app = server.app
if zero_gpu:
    from autocvat.services.detector_execution import configure_zerogpu

    configure_zerogpu(app, ROOT, manifest)


@app.middleware("http")
async def _hf_root_redirect(request, call_next):
    if request.url.path == "/" and "text/html" in (request.headers.get("accept") or ""):
        return RedirectResponse(url="/landing", status_code=302)
    return await call_next(request)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "7860"))
    print(f"[AutoCVAT HF] Starting AutoCVAT Studio + Landing + Admin on 0.0.0.0:{port}", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=port)
