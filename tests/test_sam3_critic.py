"""Unit & Integration tests for Meta SAM 3 FP16 Hybrid Concept Critic, Hardware Guard, Offline JSONL, and Remote Worker."""

from __future__ import annotations

import base64
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

import server
from m31_core.sam3_critic import (
    Sam3HardwareError,
    assess_sam3_hardware_capability,
    extract_sam3_box_boundaries,
    load_sam3_offline_jsonl,
    run_sam3_local_concept_critic,
    save_sam3_offline_jsonl,
)
from tools.sam3_gpu_worker import create_sam3_worker_app


def _make_jpg_bytes() -> bytes:
    img = np.zeros((360, 480, 3), dtype=np.uint8)
    ok, enc = cv2.imencode(".jpg", img)
    assert ok
    return enc.tobytes()


def test_sam3_hardware_preflight_guard_p1000_vs_rtx4080_vs_cpu():
    # 1) Quadro P1000 4GB (Pascal sm_61): MUST refuse local FP16 (VRAM < 7.5GB & no Tensor Cores)
    p1000 = assess_sam3_hardware_capability(
        _cuda_probe={"cuda_available": True, "gpu_name": "NVIDIA Quadro P1000", "vram_gb": 4.0, "cc_major": 6, "cc_minor": 1}
    )
    assert p1000["can_run_local_fp16"] is False
    assert p1000["status"] == "gpu_vram_insufficient_or_no_tensor_cores"
    assert p1000["recommended_mode"] == "remote"

    # 2) RTX 4080 16GB (Ada sm_89): READY for local FP16
    rtx = assess_sam3_hardware_capability(
        _cuda_probe={"cuda_available": True, "gpu_name": "NVIDIA GeForce RTX 4080", "vram_gb": 16.0, "cc_major": 8, "cc_minor": 9}
    )
    assert rtx["can_run_local_fp16"] is True
    assert rtx["status"] == "fp16_gpu_ready"
    assert rtx["recommended_mode"] == "local"

    # 3) CPU-only: cannot run FP16; local call without allow_cpu_fp32 raises Sam3HardwareError
    cpu_hw = assess_sam3_hardware_capability(_cuda_probe={"cuda_available": False})
    assert cpu_hw["can_run_local_fp16"] is False
    assert cpu_hw["status"] == "cpu_only_fp32_slow_use_remote"
    with pytest.raises(Sam3HardwareError):
        run_sam3_local_concept_critic(
            np.zeros((100, 100, 3), dtype=np.uint8),
            text_prompts=["car"],
            _cuda_probe={"cuda_available": False},
        )


def test_sam3_offline_jsonl_roundtrip_and_audit_frame_endpoint(tmp_path: Path):
    jsonl_path = tmp_path / "sam3_tune.jsonl"
    save_sam3_offline_jsonl(
        jsonl_path,
        [
            {
                "image_id": "sam3_f0",
                "precision": "fp16",
                "text_prompts": ["car", "bus", "custom_forklift"],
                "boxes": [
                    {
                        "box_id": "s0",
                        "xyxy": [50, 60, 180, 190],
                        "mask_tight_xyxy": [68, 82, 162, 175],  # tighter mask -> IoU < 0.55 triggers sam3_mask Loc Mismatch
                        "confidence": 0.92,
                        "class_canonical": "car",
                    },
                    {
                        "box_id": "s1",
                        "xyxy": [260, 80, 400, 220],
                        "mask_tight_xyxy": [260, 80, 400, 220],
                        "confidence": 0.88,
                        "class_canonical": "custom_forklift",
                    },
                ],
            }
        ],
    )
    loaded = load_sam3_offline_jsonl(jsonl_path)
    assert "sam3_f0" in loaded
    assert loaded["sam3_f0"]["family"] == "sam3_pcs_foundation"
    assert len(loaded["sam3_f0"]["boxes"]) == 2

    # Verify tight mask boundary extraction
    bounds = extract_sam3_box_boundaries([{"box_id": "cvat_1", "xyxy": [45, 55, 195, 205]}], loaded["sam3_f0"]["boxes"])
    assert "cvat_1" in bounds
    assert bounds["cvat_1"]["source"] == "sam3_mask"
    assert bounds["cvat_1"]["box_mask_iou"] < 0.55

    # Upload Offline JSONL via POST /m31/sam3/config and audit a CVAT frame via offline_cache
    client = TestClient(server.app)
    r_up = client.post(
        "/m31/sam3/config",
        files={"jsonl_file": ("sam3_tune.jsonl", jsonl_path.read_bytes(), "application/jsonl")},
    )
    assert r_up.status_code == 200, r_up.text
    assert r_up.json()["offline_cache_count"] == 1

    r_cat = client.get("/m31/critic/catalog")
    assert r_cat.status_code == 200
    assert r_cat.json()["sam3_status"]["offline_cache_count"] == 1

    b64 = base64.b64encode(_make_jpg_bytes()).decode("ascii")
    r_aud = client.post(
        "/m31/critic/audit_frame",
        json={
            "image_base64": b64,
            "image_id": "sam3_f0",
            "critic_models": ["sam3"],
            "source_model_name": "weights/bdd10_best.pt",
            "sam3_mode": "offline_cache",
            "text_prompts": ["car", "custom_forklift"],
            "existing_boxes": [
                {"box_id": "cvat_1", "label": "car", "xyxy": [45, 55, 195, 205]},
                {"box_id": "cvat_fp", "label": "car", "xyxy": [410, 260, 470, 340]},
            ],
        },
    )
    assert r_aud.status_code == 200, r_aud.text
    ca = r_aud.json()["critic_audit"]
    assert ca["independence"]["self_referential_warning"] is False  # SAM 3 is strictly independent from bdd10_best!
    assert ca["tide_counts"]["suspected_missed"] == 1                # custom_forklift caught as missed!
    assert ca["tide_counts"]["suspected_spurious"] == 1              # cvat_fp caught as spurious!
    assert ca["tide_counts"]["localization_mismatch"] == 1           # cvat_1 caught by sam3_mask IoU!
    assert ca["candidates"]["localization_mismatch"][0]["source"] == "sam3_mask"

    # Cleanup cache so later tests start clean
    client.post("/m31/sam3/config", json={"clear_cache": True})


def test_sam3_gpu_worker_app_health_and_predict():
    def fake_runner(img_bgr, **kwargs):
        return (
            {
                "model_name": "weights/sam3.pt",
                "model_resolved": "sam3_fp16",
                "weights_sha256": "sam3_fp16_mock",
                "family": "sam3_pcs_foundation",
                "supported_classes": None,
                "boxes": [{"box_id": "sam3_0", "xyxy": [10, 10, 120, 120], "mask_tight_xyxy": [12, 12, 118, 118], "confidence": 0.93, "class_canonical": "car"}],
            },
            {},
            {"mode": "local", "precision": "fp16", "text_prompts": kwargs.get("text_prompts", [])},
        )

    worker_app = create_sam3_worker_app(runner_override=fake_runner)
    wclient = TestClient(worker_app)
    rh = wclient.get("/health")
    assert rh.status_code == 200
    assert rh.json()["service"] == "sam3_fp16_worker"

    b64 = base64.b64encode(_make_jpg_bytes()).decode("ascii")
    rp = wclient.post("/sam3/predict_concepts", json={"image_id": "w0", "image_base64": b64, "text_prompts": ["car", "truck"]})
    assert rp.status_code == 200, rp.text
    assert rp.json()["critic_run"]["family"] == "sam3_pcs_foundation"
    assert len(rp.json()["critic_run"]["boxes"]) == 1
    assert "needs_colab" in rh.json()


def test_sam3_colab_notebook_pair_toggle_and_ui_deduplication(monkeypatch):
    import json as json_mod
    import m31_core.sam3_critic as sc

    # Reset SAM 3 state cleanly before testing
    server._M31_SAM3_STATE["enabled"] = False
    server._M31_SAM3_STATE["active_mode"] = "off"
    server._M31_SAM3_STATE["remote_url"] = ""
    server._M31_SAM3_STATE["remote_gpu_name"] = ""
    server._M31_SAM3_STATE["offline_cache"] = {}

    client = TestClient(server.app)

    # 1) Colab notebook download endpoint returns valid Jupyter Notebook with 1-click pair link
    r_nb = client.get("/m31/sam3/colab_notebook")
    assert r_nb.status_code == 200
    nb = json_mod.loads(r_nb.text)
    assert nb["nbformat"] == 4
    code_cells = [c for c in nb["cells"] if c["cell_type"] == "code"]
    assert len(code_cells) == 1
    joined_src = "\n".join("".join(c["source"]) for c in code_cells)
    assert "trycloudflare.com" in joined_src
    assert "/m31/sam3/pair?url=" in joined_src

    # 2) Toggle ON without setup -> needs_setup = True
    r_tog0 = client.post("/m31/sam3/toggle", json={"enabled": True})
    assert r_tog0.status_code == 200
    assert r_tog0.json()["needs_setup"] is True
    assert r_tog0.json()["sam3_status"]["enabled"] is False

    # 3) /m31/sam3/pair?url=... validates & connects 1-click
    r_bad = client.get("/m31/sam3/pair?url=not-a-url")
    assert r_bad.status_code == 400

    import requests as req_mod

    class _FakeHealthResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "status": "ok",
                "service": "sam3_fp16_worker",
                "fp16_active": True,
                "hardware": {"gpu_name": "Tesla T4", "vram_gb": 15.0},
            }

    monkeypatch.setattr(req_mod, "get", lambda url, headers=None, timeout=5.0: _FakeHealthResp())
    r_pair = client.get("/m31/sam3/pair?url=https://demo-tunnel.trycloudflare.com")
    assert r_pair.status_code == 200
    assert "Tesla T4" in r_pair.text
    assert server._M31_SAM3_STATE["enabled"] is True
    assert server._M31_SAM3_STATE["active_mode"] == "remote"
    assert server._M31_SAM3_STATE["remote_url"] == "https://demo-tunnel.trycloudflare.com"

    # 4) Toggle OFF then ON cleanly
    r_off = client.post("/m31/sam3/toggle", json={"enabled": False})
    assert r_off.status_code == 200
    assert r_off.json()["sam3_status"]["enabled"] is False
    assert r_off.json()["sam3_status"]["active_mode"] == "off"

    r_on = client.post("/m31/sam3/toggle", json={"enabled": True})
    assert r_on.status_code == 200
    assert r_on.json()["needs_setup"] is False
    assert r_on.json()["sam3_status"]["enabled"] is True
    assert r_on.json()["sam3_status"]["active_mode"] == "remote"

    # 5) UI contract check: no duplicate local reload button, no M31 motto banner, zero plaintext emojis, SVG + loading state
    import re

    root_dir = Path(__file__).resolve().parent.parent
    snippet = (root_dir / "web_client" / "devtools_snippet.js").read_text(encoding="utf-8")
    hub_html = (root_dir / "web_client" / "m31_hub.html").read_text(encoding="utf-8")
    assert "autocvat-btn-reload-local" not in snippet
    assert "autocvat-btn-restart-local" in snippet
    assert "autocvat-colab-modal" in snippet
    assert "autocvat-m31-sam3-toggle" in snippet
    assert "autocvat-m31-help-popover" in snippet
    assert "autocvat-m31-advanced" in snippet
    assert "autocvat-m31-loading-bar" in snippet
    assert "m31-btn-loading" in snippet

    # Dark motto banner must be removed from Tab M31
    m31_block = snippet.split('id="autocvat-tab-m31"', 1)[1].split('id="autocvat-tab-labels"', 1)[0]
    assert "autocvat-motto-banner" not in m31_block
    assert m31_block.index('data-m31-meta="weather"') < m31_block.index('id="autocvat-m31-critic-run"')

    emoji_pat = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u23F0-\u23FF\u21A9\u21AA\u231B]")
    assert not emoji_pat.findall(snippet), f"Leftover emojis in devtools_snippet.js: {emoji_pat.findall(snippet)[:5]}"
    assert not emoji_pat.findall(hub_html), f"Leftover emojis in m31_hub.html: {emoji_pat.findall(hub_html)[:5]}"
    assert not emoji_pat.findall(r_pair.text), f"Leftover emojis in /m31/sam3/pair: {emoji_pat.findall(r_pair.text)[:5]}"

    # Cleanup global state
    server._M31_SAM3_STATE["enabled"] = False
    server._M31_SAM3_STATE["active_mode"] = "off"
    server._M31_SAM3_STATE["remote_url"] = ""
    server._M31_SAM3_STATE["remote_gpu_name"] = ""


def test_direct_colab_url_persistence_and_one_cell_notebook_and_json_pair(monkeypatch, tmp_path):
    """Verify persistent Drive/Colab URL normalization, CORS PNA JSON pairing, and 1-cell Drive-cached notebook."""
    from fastapi.testclient import TestClient
    import m31_core.sam3_critic as sam3_mod
    import server

    import requests as req_mod

    class _FakeL4Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"status": "ok", "hardware": {"gpu_name": "Tesla L4"}}

    cfg_file = tmp_path / "sam3_colab_config.json"
    monkeypatch.setattr(server, "_SAM3_COLAB_CONFIG_PATH", cfg_file)
    monkeypatch.setattr(req_mod, "get", lambda url, headers=None, timeout=5.0: _FakeL4Resp())

    client = TestClient(server.app)

    # 1) Save Google Drive share link -> normalized to direct Colab Drive URL and persisted
    r_save = client.post(
        "/m31/sam3/colab_url",
        json={"direct_colab_url": "https://drive.google.com/file/d/1AbCdEfGhIjKlMnOp/view?usp=sharing"},
    )
    assert r_save.status_code == 200
    d_save = r_save.json()
    assert d_save["direct_colab_url"] == "https://colab.research.google.com/drive/1AbCdEfGhIjKlMnOp"
    assert d_save["has_direct_colab_url"] is True
    assert d_save["effective_colab_url"] == "https://colab.research.google.com/drive/1AbCdEfGhIjKlMnOp"
    assert d_save["direct_source"] == "custom"
    assert cfg_file.is_file()

    # 2) GET /m31/sam3/colab_info reads persisted URL immediately
    r_info = client.get("/m31/sam3/colab_info")
    assert r_info.status_code == 200
    assert r_info.json()["effective_colab_url"] == "https://colab.research.google.com/drive/1AbCdEfGhIjKlMnOp"
    assert r_info.json()["has_direct_colab_url"] is True

    # 3) Invalid non-Colab URL rejected cleanly with 400
    r_bad = client.post("/m31/sam3/colab_url", json={"direct_colab_url": "https://example.com/not-colab"})
    assert r_bad.status_code == 400

    # 4) 0-Click JSON auto-pair & CORS Private Network Access headers
    try:
        r_pair_json = client.get("/m31/sam3/pair?url=https://auto-pair.trycloudflare.com&format=json")
        assert r_pair_json.status_code == 200
        assert r_pair_json.headers.get("access-control-allow-private-network") == "true"
        pj = r_pair_json.json()
        assert pj["status"] == "connected"
        assert pj["gpu_name"] == "Tesla L4"
        assert pj["remote_url"] == "https://auto-pair.trycloudflare.com"

        r_opt = client.options(
            "/m31/sam3/pair",
            headers={
                "Origin": "https://colab.research.google.com",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Private-Network": "true",
            },
        )
        assert r_opt.status_code == 200
        assert r_opt.headers.get("access-control-allow-private-network") == "true"
    finally:
        server._M31_SAM3_STATE["enabled"] = False
        server._M31_SAM3_STATE["active_mode"] = "off"
        server._M31_SAM3_STATE["remote_url"] = ""
        server._M31_SAM3_STATE["remote_gpu_name"] = ""

    # 5) Verify 1-Cell Drive-cached Notebook structure
    import json

    root_dir = Path(__file__).resolve().parent.parent
    nb = json.loads((root_dir / "notebooks" / "AutoCVAT_SAM3_Colab.ipynb").read_text(encoding="utf-8"))
    code_cells = [c for c in nb["cells"] if c.get("cell_type") == "code"]
    assert len(code_cells) == 1
    src = "".join(code_cells[0]["source"])
    assert "USE_GOOGLE_DRIVE_CACHE = True" in src
    assert "ultralytics/CLIP.git" in src
    assert "'save': False" in src
    assert "labels=[1]" in src
    assert "format=json" in src
    assert "m31/sam3/pair" in src

    # 6) Verify UI synchronous launch (no await before window.open) & direct URL inputs exist
    snippet = (root_dir / "web_client" / "devtools_snippet.js").read_text(encoding="utf-8")
    hub_html = (root_dir / "web_client" / "m31_hub.html").read_text(encoding="utf-8")
    assert "autocvat-colab-direct-url" in snippet
    assert "autocvat-colab-direct-save" in snippet
    assert "hub-colab-direct-url" in hub_html
    assert "btn-hub-colab-save" in hub_html
    launch_fn = snippet.split("const launchColabFlow = async () => {", 1)[1].split("if (yesBtn)", 1)[0]
    assert "window.open(" in launch_fn and "await " not in launch_fn.split("window.open(", 1)[0]


def test_shared_team_gpu_registry_auto_connect_opt_out_and_team_key_security(monkeypatch, tmp_path):
    """Verify 1-Host -> Shared Team GPU auto-discovery, opt-out respect, sync_shared, and secret redaction."""
    import json
    from fastapi.testclient import TestClient
    import m31_core.sam3_critic as sam3_mod
    import server

    cfg_file = tmp_path / "sam3_colab_config.json"
    cfg_file.write_text(
        json.dumps(
            {
                "direct_colab_url": "https://colab.research.google.com/drive/demoSharedNotebook",
                "shared_registry_url": "https://drive.google.com/uc?export=download&id=demoRegId123",
                "auto_connect_shared": True,
                "prefer_github_direct": False,
                "updated_at": "",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(server, "_SAM3_COLAB_CONFIG_PATH", cfg_file)
    monkeypatch.setenv("AUTOCVAT_TEAM_KEY", "acvt_team_secret_should_never_leak")

    captured_headers = []

    def fake_fetch_reg(reg_url, timeout=4.0):
        return {
            "remote_url": "https://team-shared-host.trycloudflare.com",
            "gpu_name": "Tesla T4",
            "worker_version": "1.3.0",
            "host_label": "AutoCVAT Team Host",
            "updated_at": "2026-12-05T04:00:00Z",
        }

    def fake_health(url, timeout=5.0, api_key=None):
        captured_headers.append(("health", url, api_key))
        return {
            "status": "ok",
            "worker_version": "1.3.0",
            "host_label": "AutoCVAT Team Host",
            "hardware": {"gpu_name": "Tesla T4"},
        }

    monkeypatch.setattr(server, "_fetch_shared_registry_record", fake_fetch_reg)
    monkeypatch.setattr(sam3_mod, "check_sam3_remote_health", fake_health)

    # Reset state cleanly
    server._M31_SAM3_STATE.update(
        {
            "enabled": False,
            "active_mode": "off",
            "remote_url": "",
            "remote_gpu_name": "",
            "connection_source": "none",
            "user_opted_out": False,
            "_shared_checked_at": 0.0,
        }
    )

    try:
        client = TestClient(server.app)

        # 1) /m31/critic/catalog auto-discovers live Shared Host GPU & NEVER leaks team_api_key
        r_cat = client.get("/m31/critic/catalog")
        assert r_cat.status_code == 200
        cat_txt = r_cat.text
        assert "acvt_team_secret_should_never_leak" not in cat_txt
        s3 = r_cat.json()["sam3_status"]
        assert s3["enabled"] is True
        assert s3["active_mode"] == "remote"
        assert s3["connection_source"] == "shared_registry"
        assert s3["remote_url"] == "https://team-shared-host.trycloudflare.com"
        assert s3["remote_gpu_name"] == "Tesla T4"
        assert s3["shared_registry_configured"] is True

        # 2) /m31/sam3/colab_info also never leaks team_api_key
        r_info = client.get("/m31/sam3/colab_info")
        assert r_info.status_code == 200
        assert "acvt_team_secret_should_never_leak" not in r_info.text
        assert r_info.json()["shared_registry_url"] == "https://drive.google.com/uc?export=download&id=demoRegId123"

        # 3) Toggling OFF sets user_opted_out=True; cached catalog does not override manual OFF
        r_off = client.post("/m31/sam3/toggle", json={"enabled": False})
        assert r_off.status_code == 200
        assert r_off.json()["sam3_status"]["enabled"] is False
        assert server._M31_SAM3_STATE["user_opted_out"] is True

        r_cat2 = client.get("/m31/critic/catalog")
        assert r_cat2.json()["sam3_status"]["enabled"] is False

        # 4) Explicit POST /m31/sam3/sync_shared resets opt-out and re-connects immediately
        r_sync = client.post("/m31/sam3/sync_shared")
        assert r_sync.status_code == 200
        assert "acvt_team_secret_should_never_leak" not in r_sync.text
        d_sync = r_sync.json()
        assert d_sync["discovery"]["online"] is True
        assert d_sync["sam3_status"]["enabled"] is True
        assert d_sync["sam3_status"]["connection_source"] == "shared_registry"
        assert any(k == "acvt_team_secret_should_never_leak" for _, _, k in captured_headers)

        # 5) Verify run_sam3_remote_critic passes X-AutoCVAT-Team-Key header
        posted_hdrs = {}

        class _Resp:
            ok = True
            status_code = 200

            def json(self):
                return {"critic_run": {"model_name": "sam3.pt", "model_resolved": "sam3.pt", "weights_sha256": "x", "boxes": []}, "sam_boundaries": {}}

        import requests as req_mod

        def fake_post(url, json=None, headers=None, timeout=60.0):
            posted_hdrs.update(headers or {})
            return _Resp()

        monkeypatch.setattr(req_mod, "post", fake_post)
        sam3_mod.run_sam3_remote_critic(
            "https://team-shared-host.trycloudflare.com",
            b"fakeimg",
            image_id="im1",
            text_prompts=["car"],
            api_key="acvt_team_secret_should_never_leak",
        )
        assert posted_hdrs.get("X-AutoCVAT-Team-Key") == "acvt_team_secret_should_never_leak"

        # 6) Verify Notebook 1-Cell v1.3.0 has _INFER_LOCK, Team Key verification, live_worker.json, Gist & finally cleanup
        root_dir = Path(__file__).resolve().parent.parent
        nb = json.loads((root_dir / "notebooks" / "AutoCVAT_SAM3_Colab.ipynb").read_text(encoding="utf-8"))
        code_cells = [c for c in nb["cells"] if c.get("cell_type") == "code"]
        assert len(code_cells) == 1
        nb_src = "".join(code_cells[0]["source"])
        assert "_INFER_LOCK = threading.Lock()" in nb_src
        assert "x-autocvat-team-key" in nb_src
        assert "live_worker.json" in nb_src
        assert "AUTOCVAT_GIST_ID" in nb_src
        assert "_publish_live_worker('')" in nb_src

        # 7) UI checks for sync button & 0 emojis
        snippet = (root_dir / "web_client" / "devtools_snippet.js").read_text(encoding="utf-8")
        hub_html = (root_dir / "web_client" / "m31_hub.html").read_text(encoding="utf-8")
        assert "autocvat-m31-sam3-sync" in snippet
        assert "Shared Team GPU" in snippet
        assert "btn-hub-sam3-sync" in hub_html
        assert "hub-colab-registry-url" in hub_html
    finally:
        server._M31_SAM3_STATE.update(
            {
                "enabled": False,
                "active_mode": "off",
                "remote_url": "",
                "remote_gpu_name": "",
                "connection_source": "none",
                "user_opted_out": False,
                "_shared_checked_at": 0.0,
            }
        )


def test_team_key_never_persisted_in_committed_config(monkeypatch, tmp_path):
    """Team key must come from env / git-ignored local file and never be written to the committed JSON."""
    import json
    import server

    cfg_file = tmp_path / "sam3_colab_config.json"
    cfg_file.write_text(json.dumps({"direct_colab_url": "", "team_api_key": "legacy_leak"}), encoding="utf-8")
    monkeypatch.setattr(server, "_SAM3_COLAB_CONFIG_PATH", cfg_file)
    monkeypatch.delenv("AUTOCVAT_TEAM_KEY", raising=False)

    # Legacy key inside JSON is ignored
    assert server._load_sam3_colab_config()["team_api_key"] == ""

    # Local git-ignored file is used
    (tmp_path / "sam3_team_key.local").write_text("acvt_team_local_value", encoding="utf-8")
    assert server._load_sam3_colab_config()["team_api_key"] == "acvt_team_local_value"

    # Env var wins over local file
    monkeypatch.setenv("AUTOCVAT_TEAM_KEY", "acvt_team_env_value")
    assert server._load_sam3_colab_config()["team_api_key"] == "acvt_team_env_value"

    # Saving never writes the secret to the JSON
    server._save_sam3_colab_config(server._load_sam3_colab_config())
    saved = cfg_file.read_text(encoding="utf-8")
    assert "team_api_key" not in saved and "acvt_team_" not in saved

    # The real repo config file ships without any key
    real_cfg = Path(__file__).resolve().parent.parent / "m31" / "sam3_colab_config.json"
    assert "team_api_key" not in real_cfg.read_text(encoding="utf-8")
