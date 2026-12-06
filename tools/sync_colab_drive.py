"""Sync notebooks/AutoCVAT_SAM3_Colab.ipynb in-place to the fixed Google Drive Colab file.

Preserves the Drive File ID and sharing permissions so all team members keep using the
exact same direct Colab link (`m31/sam3_colab_config.json -> direct_colab_url`) whenever
the notebook is updated in Git.

Usage:
    python tools/sync_colab_drive.py
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def _extract_drive_file_id(url: str) -> str:
    s = str(url or "").strip()
    for pat in (
        r"colab\.research\.google\.com/drive/([A-Za-z0-9_-]+)",
        r"drive\.google\.com/file/d/([A-Za-z0-9_-]+)",
        r"[?&]id=([A-Za-z0-9_-]+)",
    ):
        m = re.search(pat, s, flags=re.IGNORECASE)
        if m:
            return m.group(1)
    return ""


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    cfg_path = root / "m31" / "sam3_colab_config.json"
    nb_path = root / "notebooks" / "AutoCVAT_SAM3_Colab.ipynb"

    if not nb_path.is_file():
        print(f"ERROR: Missing notebook at {nb_path}", file=sys.stderr)
        return 1
    if not cfg_path.is_file():
        print(f"ERROR: Missing config at {cfg_path}", file=sys.stderr)
        return 1

    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    local_cfg_path = cfg_path.with_suffix(".local.json")
    if local_cfg_path.is_file():
        cfg.update(json.loads(local_cfg_path.read_text(encoding="utf-8")))
    file_id = _extract_drive_file_id(cfg.get("direct_colab_url", ""))
    if not file_id:
        print("ERROR: m31/sam3_colab_config.json does not contain a Google Drive Colab file ID.", file=sys.stderr)
        return 1

    gdrive_bin = shutil.which("gdrive")
    if not gdrive_bin:
        print("ERROR: 'gdrive' CLI not found on PATH. Sign in to the Google Drive plugin first.", file=sys.stderr)
        return 1

    # Validate notebook JSON before pushing
    nb_obj = json.loads(nb_path.read_text(encoding="utf-8"))
    code_cells = [c for c in nb_obj.get("cells", []) if c.get("cell_type") == "code"]
    print(f"Validating {nb_path.name}: nbformat={nb_obj.get('nbformat')}, code_cells={len(code_cells)}")

    cmd = [
        gdrive_bin,
        "mutate",
        "update",
        file_id,
        str(nb_path),
        "--mime-type",
        "application/vnd.google.colaboratory",
        "--json",
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    print(f"Synced in-place to Drive File ID {file_id}:")
    print(out or '{"status": "updated"}')
    print(f"Direct Colab URL (unchanged): https://colab.research.google.com/drive/{file_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
