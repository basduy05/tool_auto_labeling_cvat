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


@pytest.mark.parametrize(
    ("log", "expected"),
    [
        ('ERR Post "https://api.trycloudflare.com/tunnel": EOF\n', None),
        ("INF | https://api.trycloudflare.com |\n", None),
        (
            "INF requesting https://api.trycloudflare.com/tunnel\n"
            "2026-12-05T03:00:00Z INF |  https://team-worker.trycloudflare.com  |\n",
            "https://team-worker.trycloudflare.com",
        ),
    ],
)
def test_colab_quick_tunnel_log_uses_only_the_assigned_worker_url(log, expected):
    import ast
    import io
    import json
    import queue
    import re
    from collections import deque
    from types import SimpleNamespace

    notebook_path = Path(__file__).resolve().parents[1] / "notebooks" / "AutoCVAT_SAM3_Colab.ipynb"
    notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
    source = next("".join(cell["source"]) for cell in notebook["cells"] if cell["cell_type"] == "code")
    function = next(
        node for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef) and node.name == "_read_tunnel_log"
    )
    namespace = {"re": re}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(notebook_path), "exec"), namespace)

    urls = queue.Queue()
    log_tail = deque(maxlen=12)
    namespace["_read_tunnel_log"](SimpleNamespace(stdout=io.StringIO(log)), log_tail, urls)

    assert urls.get_nowait() == expected
    assert urls.empty()
    assert list(log_tail) == log.splitlines()


def _load_colab_tunnel_helpers(*names, **namespace):
    import ast
    import json

    notebook = Path(__file__).resolve().parents[1] / "notebooks" / "AutoCVAT_SAM3_Colab.ipynb"
    cells = json.loads(notebook.read_text(encoding="utf-8"))["cells"]
    source = next("".join(cell["source"]) for cell in cells if cell["cell_type"] == "code")
    definitions = [node for node in ast.walk(ast.parse(source))
                   if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names]
    exec(compile(ast.Module(body=definitions, type_ignores=[]), str(notebook), "exec"), namespace)
    return namespace


@pytest.mark.parametrize(("rejections", "success"), [(2, True), (4, False)])
def test_colab_quick_tunnel_429_keeps_the_same_origin_and_backs_off(rejections, success):
    from types import SimpleNamespace

    sleeps = []
    chosen = []
    ns = _load_colab_tunnel_helpers("_QuickTunnelRateLimit", "_connect_tunnel",
                                    time=SimpleNamespace(sleep=sleeps.append))
    def open_tunnel(worker_url, protocol=None):
        chosen.append((worker_url, protocol))
        if len(chosen) <= rejections:
            raise ns["_QuickTunnelRateLimit"]("provisioning HTTP 429")
        return "process", "https://assigned.trycloudflare.com"

    ns["_open_tunnel"] = open_tunnel
    origin = "http://127.0.0.1:40035"
    if success:
        assert ns["_connect_tunnel"](origin) == ("process", "https://assigned.trycloudflare.com")
    else:
        with pytest.raises(RuntimeError, match="Named Tunnel"):
            ns["_connect_tunnel"](origin)
    assert sleeps == [120, 240, 480][:len(chosen) - 1]
    assert chosen == [(origin, None)] * (min(rejections, 3) + 1)


def test_colab_named_tunnel_uses_fixed_hostname_and_passes_secret_only_in_environment():
    import io
    import os
    import re
    import subprocess
    import threading
    import urllib.parse
    from collections import deque
    from types import SimpleNamespace

    secret = "simulated-tunnel-token"
    probes = []
    wanted_url = "https://gpu.example.org"
    process = SimpleNamespace(stdout=io.StringIO("INF tunnel connected"), poll=lambda: None)

    def spawn(command, **kwargs):
        assert command[-1] == "run"
        assert "--url" not in command
        assert not any(secret in arg for arg in command)
        assert kwargs["env"]["TUNNEL_TOKEN"] == secret
        return process

    def wait(url, *, timeout, is_running):
        assert is_running()
        probes.append((url, timeout))

    ns = _load_colab_tunnel_helpers(
        "_QuickTunnelRateLimit", "_connect_tunnel", "_open_tunnel", "_read_tunnel_log", "_named_tunnel_url",
        os=os, re=re, urllib=urllib, deque=deque, threading=threading, CLOUDFLARED_BIN="cloudflared",
        subprocess=SimpleNamespace(Popen=spawn, PIPE=subprocess.PIPE, STDOUT=subprocess.STDOUT),
        _wait_for_worker=wait,
    )
    assert ns["_named_tunnel_url"](wanted_url + "/") == wanted_url
    for bad in ("http://gpu.example.org", "https://foo.trycloudflare.com", "https://gpu.example.org/route"):
        with pytest.raises(ValueError, match="Named Tunnel"):
            ns["_named_tunnel_url"](bad)
    assert ns["_connect_tunnel"]("http://127.0.0.1:8787", wanted_url, secret) == (process, wanted_url)
    assert probes == [(wanted_url, 90)]

    tail = deque()
    log = SimpleNamespace(stdout=io.StringIO("prefix " + secret + " " + "x" * 580))
    ns["_read_tunnel_log"](log, tail, None, secret)
    assert secret not in tail[0] and "[đã ẩn]" in tail[0]


def test_colab_waits_for_its_own_worker_before_publishing_a_named_tunnel(monkeypatch):
    import io
    import json
    import urllib.request
    from types import SimpleNamespace

    seen = []
    sleeps = []
    instance_ids = iter(["another-runtime", "current-runtime"])
    def fetch(request, timeout):
        seen.append(request.full_url)
        body = {"status": "ok", "service": "sam3_fp16_worker", "worker_instance": next(instance_ids)}
        response = io.BytesIO(json.dumps(body).encode())
        response.status = 200
        return response

    monkeypatch.setattr(urllib.request, "urlopen", fetch)
    ns = _load_colab_tunnel_helpers(
        "_wait_for_worker", urllib=urllib, json=json, WORKER_INSTANCE_ID="current-runtime",
        time=SimpleNamespace(monotonic=lambda: 0, sleep=sleeps.append),
    )
    ns["_wait_for_worker"]("https://gpu.example.org", timeout=5, is_running=lambda: True)
    assert sleeps == [1]
    assert seen == ["https://gpu.example.org/health?_autocvat_probe=current-runtime"] * 2


def test_colab_worker_retries_oom_with_smaller_prompt_batches_and_no_partial_results():
    import ast
    import json
    import threading
    import time
    from types import SimpleNamespace

    from fastapi import FastAPI, HTTPException, Request
    from fastapi.concurrency import run_in_threadpool

    class GPUOutOfMemory(RuntimeError):
        pass

    class Array:
        def __init__(self, data):
            self.data = data

        def cpu(self):
            return self

        def numpy(self):
            return self.data

    class Boxes:
        def __init__(self, count):
            self.xyxy = Array(np.tile([1, 2, 10, 12], (count, 1)))
            self.conf = Array(np.full(count, 0.9))
            self.cls = Array(np.arange(count))

        def __len__(self):
            return len(self.conf.data)

    class Predictor:
        def __init__(self):
            self.args = SimpleNamespace()
            self.calls = []
            self.resets = 0
            self.results = None
            self.fail_all = False

        def set_image(self, image):
            self.image = image

        def reset_image(self):
            self.resets += 1
            self.image = None

        def __call__(self, *, text):
            self.calls.append((self.args.imgsz, tuple(text)))
            if self.fail_all or (self.args.imgsz == 1008 and text[0] == "truck"):
                raise GPUOutOfMemory("simulated GPU error")
            self.results = [SimpleNamespace(boxes=Boxes(len(text)), names=text, masks=None)]
            return self.results

    notebook_path = Path(__file__).resolve().parents[1] / "notebooks" / "AutoCVAT_SAM3_Colab.ipynb"
    notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
    source = next("".join(cell["source"]) for cell in notebook["cells"] if cell["cell_type"] == "code")
    functions = {"_run_sam3", "predict_concepts"}
    body = [
        node for node in ast.walk(ast.parse(source))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in functions
    ]
    app = FastAPI()
    predictor = Predictor()
    cache_clears = []
    namespace = {
        "app": app, "Request": Request, "HTTPException": HTTPException, "run_in_threadpool": run_in_threadpool,
        "base64": base64, "cv2": cv2, "np": np, "time": time, "TEAM_KEY": "", "_GPU_NAME": "Tesla T4",
        "WORKER_VERSION": "test", "WEIGHTS_SHA256": "fixture", "_PREDICTOR": predictor,
        "_INFER_LOCK": threading.Lock(),
        "torch": SimpleNamespace(OutOfMemoryError=GPUOutOfMemory,
                                 cuda=SimpleNamespace(empty_cache=lambda: cache_clears.append(True))),
    }
    exec(compile(ast.Module(body=body, type_ignores=[]), str(notebook_path), "exec"), namespace)

    prompts = ["car", "bus", "truck", "pedestrian", "bicycle"]
    client = TestClient(app)
    payload = {
        "image_id": "fixture",
        "image_base64": base64.b64encode(_make_jpg_bytes()).decode(),
        "text_prompts": prompts,
    }
    response = client.post("/sam3/predict_concepts", json=payload)

    assert response.status_code == 200
    result = response.json()
    assert [box["class_original"] for box in result["critic_run"]["boxes"]] == prompts
    assert result["meta"]["imgsz"] == 672
    assert predictor.calls == [(1008, ("car", "bus")), (1008, ("truck", "pedestrian"))] + [
        (672, (prompt,)) for prompt in prompts
    ]
    assert cache_clears == [True]
    assert predictor.resets == 2
    assert predictor.results is None

    predictor.fail_all = True
    failure = client.post("/sam3/predict_concepts", json=payload)
    assert failure.status_code == 503
    assert "VRAM" in failure.json()["detail"]
    assert [size for size, _ in predictor.calls[-3:]] == [1008, 672, 448]
    assert predictor.results is None


def test_sam3_colab_notebook_pair_toggle_and_ui_deduplication(monkeypatch):
    import json as json_mod
    import m31_core.sam3_critic as sc

    monkeypatch.setattr(server, "_load_sam3_colab_config", lambda: {})
    monkeypatch.setattr(sc, "assess_sam3_hardware_capability", lambda **_: {"can_run_local_fp16": False})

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


def test_colab_github_mode_opens_the_published_commit_matching_the_local_notebook(monkeypatch, tmp_path):
    import subprocess
    import urllib.request

    rel = Path("notebooks/AutoCVAT_SAM3_Colab.ipynb")
    notebook = tmp_path / rel
    notebook.parent.mkdir()
    def git(*args):
        result = subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True, text=True)
        return result.stdout.strip()

    git("init", "-b", "main")
    git("config", "user.name", "Notebook test")
    git("config", "user.email", "notebook@example.invalid")
    notebook.write_text("v1.3.0", encoding="utf-8")
    git("add", str(rel))
    git("commit", "-m", "Old release")
    old = git("rev-parse", "HEAD")
    git("update-ref", "refs/remotes/origin/main", old)
    git("switch", "-c", "feature/notebook")
    notebook.write_text("v1.3.4", encoding="utf-8")
    git("add", str(rel))
    git("commit", "-m", "Updated notebook")
    published = git("rev-parse", "HEAD")
    git("update-ref", "refs/remotes/origin/feature/notebook", published)

    config = {"prefer_github_direct": True, "direct_colab_url": "https://colab.research.google.com/drive/old"}
    monkeypatch.setattr(server, "__file__", str(tmp_path / "server.py"))
    monkeypatch.setattr(server, "_load_sam3_colab_config", lambda: config)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *_a, **_k: pytest.fail("Private mode must not probe public GitHub"))

    info = server._resolve_colab_notebook_info(force_check=True)
    assert info["direct_source"] == "github"
    assert info["github_branch"] == "feature/notebook"
    assert info["github_revision"] == published
    assert info["effective_colab_url"].endswith(f"/blob/{published}/{rel.as_posix()}")
    assert info["github_notebook_published"] is True

    notebook.write_text("unpublished local update", encoding="utf-8")
    info = server._resolve_colab_notebook_info()
    assert info["direct_source"] == "custom"
    assert info["effective_colab_url"] == config["direct_colab_url"]
    assert info["github_revision"] == ""

    saved_link = config.pop("direct_colab_url")
    info = server._resolve_colab_notebook_info()
    assert info["direct_source"] == "upload"
    assert info["has_direct_colab_url"] is False

    config["direct_colab_url"] = saved_link
    config["prefer_github_direct"] = False
    info = server._resolve_colab_notebook_info()
    assert info["direct_source"] == "custom"
    assert info["effective_colab_url"] == config["direct_colab_url"]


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
    assert not cfg_file.exists()
    assert cfg_file.with_suffix(".local.json").is_file()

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


def test_hybrid_colab_keeps_personal_worker_until_explicit_team_switch(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from m31_core import sam3_critic

    group_url = "https://team.trycloudflare.com"
    personal_url = "https://personal.trycloudflare.com"
    team_key = "hybrid-test-key"
    configured_key = team_key
    registry_url = group_url
    registry_online = True
    refresh_started, release_refresh = Event(), Event()
    hold_refresh = False

    def fake_health_get(url, headers, timeout):
        if url == f"{group_url}/health":
            if not registry_online:
                raise OSError("team worker offline")
            if hold_refresh:
                refresh_started.set()
                assert release_refresh.wait(8)
            info = {"status": "ok", "hardware": {"gpu_name": "Team T4"}}
        else:
            assert url == f"{personal_url}/health"
            info = {
                "status": "ok",
                "worker_mode": "personal",
                "auth_required": True,
                "auth_verified": headers.get("X-AutoCVAT-Team-Key") == team_key,
                "hardware": {"gpu_name": "Personal T4"},
            }
        return type("Response", (), {"raise_for_status": lambda self: None, "json": lambda self: info})()

    state = dict(server._M31_SAM3_STATE, remote_url="", connection_source="none",
                 active_mode="off", enabled=False, user_opted_out=False, _shared_checked_at=0.0)
    monkeypatch.setattr(server, "_M31_SAM3_STATE", state)
    monkeypatch.setattr(server, "_load_sam3_colab_config", lambda: {
        "team_api_key": configured_key, "shared_registry_url": "https://example.com/registry",
        "auto_connect_shared": True,
    })
    monkeypatch.setattr(server, "_fetch_shared_registry_record", lambda *_args, **_kw: {"remote_url": registry_url})
    monkeypatch.setattr(sam3_critic.requests, "get", fake_health_get)
    monkeypatch.setattr(server, "_resolve_colab_notebook_info", lambda *_args: {})
    monkeypatch.setattr(server, "_build_sam3_status_payload", lambda *_args, **_kw: {
        key: state[key] for key in ("remote_url", "enabled", "connection_source", "active_mode")
    })

    client = TestClient(server.app)
    endpoint = "/m31/sam3"
    assert client.get(f"{endpoint}/colab_info?force_check=true").json()["sam3_status"]["remote_url"] == group_url

    configured_key = "wrong-key"
    failed_pair = client.get(f"{endpoint}/pair", params={"url": personal_url, "format": "json"})
    assert failed_pair.status_code == 502
    assert "AUTOCVAT_TEAM_KEY" in failed_pair.json()["detail"]
    assert state["remote_url"] == group_url

    configured_key = team_key
    hold_refresh = True
    with ThreadPoolExecutor(max_workers=1) as executor:
        pending = executor.submit(client.get, f"{endpoint}/colab_info?force_check=true")
        try:
            assert refresh_started.wait(5)
            paired = client.get(f"{endpoint}/pair", params={"url": personal_url, "format": "json"})
        finally:
            release_refresh.set()
        assert pending.result(timeout=8).json()["sam3_status"]["remote_url"] == personal_url
    hold_refresh = False
    assert paired.status_code == 200
    assert paired.json()["connection_source"] == "personal_colab"
    assert team_key not in paired.text
    refreshed = client.get(f"{endpoint}/colab_info?force_check=true").json()["sam3_status"]
    assert refreshed["connection_source"] == "personal_colab" and refreshed["remote_url"] == personal_url

    registry_url = personal_url
    invalid_switch = client.post(f"{endpoint}/sync_shared").json()
    assert invalid_switch["discovery"]["online"] is False
    assert state["remote_url"] == personal_url

    registry_url = group_url
    registry_online = False
    failed_switch = client.post(f"{endpoint}/sync_shared").json()
    assert failed_switch["discovery"]["online"] is False
    assert state["remote_url"] == personal_url

    registry_online = True
    switched = client.post(f"{endpoint}/sync_shared").json()["sam3_status"]
    assert switched["connection_source"] == "shared_registry" and switched["remote_url"] == group_url

    manual = client.post(f"{endpoint}/config", json={"remote_url": personal_url})
    assert manual.status_code == 200
    assert state["connection_source"] == "personal_colab"


def test_colab_personal_failure_does_not_resend_frame_to_team(monkeypatch):
    from m31_core import sam3_critic

    personal_url = "https://personal.trycloudflare.com"
    group_url = "https://team.trycloudflare.com"
    state = dict(server._M31_SAM3_STATE, remote_url=personal_url, connection_source="personal_colab")
    monkeypatch.setattr(server, "_M31_SAM3_STATE", state)
    monkeypatch.setattr(server, "_load_sam3_colab_config", lambda: {})
    monkeypatch.setattr(server, "_discover_shared_sam3_worker",
                        lambda **_kw: pytest.fail("Personal inference must not fall back to the team"))
    urls = []

    def failed_remote(url, *_args, **_kw):
        urls.append(url)
        # Model a switch from another tab while this inference is pending.
        state.update(remote_url=group_url, connection_source="shared_registry")
        raise RuntimeError("personal worker disconnected")

    monkeypatch.setattr(sam3_critic, "run_sam3_remote_critic", failed_remote)
    with pytest.raises(server.HTTPException) as error:
        server._execute_critic_frame_audit(
            file_bytes=_make_jpg_bytes(), filename="probe.jpg", image_id="probe",
            existing_boxes=[], critic_models=[], source_model_name=None, use_mobilesam=False,
            conf=0.25, iou=0.5, imgsz=640, qa_policy=None, sam3_mode="remote",
        )
    assert error.value.status_code == 502
    assert urls == [personal_url]


def test_shared_colab_retry_accepts_new_team_url_after_restart(monkeypatch):
    from m31_core import sam3_critic

    old_url = "https://old-team.trycloudflare.com"
    new_url = "https://new-team.trycloudflare.com"
    state = dict(server._M31_SAM3_STATE, remote_url=old_url, connection_source="shared_registry")
    monkeypatch.setattr(server, "_M31_SAM3_STATE", state)
    monkeypatch.setattr(server, "_load_sam3_colab_config", lambda: {})
    urls = []

    def refresh_team(*, force=False):
        assert force
        state["remote_url"] = new_url
        return {"online": True, "remote_url": new_url}

    def run_remote(url, *_args, **_kwargs):
        urls.append(url)
        if url == old_url:
            raise RuntimeError("team worker restarted")
        return {
            "model_name": "sam3.pt", "model_resolved": "sam3.pt", "weights_sha256": "fixture",
            "family": "sam3_pcs_foundation", "boxes": [], "supported_classes": None,
        }, {}, {"mode": "remote"}

    monkeypatch.setattr(server, "_discover_shared_sam3_worker", refresh_team)
    monkeypatch.setattr(sam3_critic, "run_sam3_remote_critic", run_remote)
    output = server._execute_critic_frame_audit(
        file_bytes=_make_jpg_bytes(), filename="probe.jpg", image_id="probe",
        existing_boxes=[], critic_models=[], source_model_name=None, use_mobilesam=False,
        conf=0.25, iou=0.5, imgsz=640, qa_policy=None, sam3_mode="remote",
    )
    assert output["status"] == "success"
    assert urls == [old_url, new_url]


def test_colab_notebook_personal_is_authenticated_and_does_not_publish_registry(tmp_path):
    import ast
    import hmac
    import json
    import time

    from fastapi import FastAPI, Request

    notebook_path = Path(__file__).resolve().parents[1] / "notebooks" / "AutoCVAT_SAM3_Colab.ipynb"
    notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
    source = next("".join(cell["source"]) for cell in notebook["cells"] if cell["cell_type"] == "code")
    tree = ast.parse(source)
    selected = {"_has_team_key", "health", "_publish_live_worker"}
    body = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name in selected]
    registry = tmp_path / "live_worker.json"
    registry.write_text('{"remote_url":"https://team.trycloudflare.com"}', encoding="utf-8")
    original = registry.read_bytes()
    app = FastAPI()
    namespace = {
        "app": app, "Request": Request, "hmac": hmac, "json": json, "time": time,
        "TEAM_KEY": "test-local-colab", "WORKER_MODE": "personal", "PUBLISH_SHARED_WORKER": False,
        "DRIVE_LIVE_WORKER": registry, "drive_ready": True, "_GPU_NAME": "T4",
        "WORKER_VERSION": "test", "HOST_LABEL": "test worker", "WEIGHTS_PATH": "fixture.pt",
        "WORKER_INSTANCE_ID": "fixture-runtime",
        "_VRAM_GB": 15, "_CC_MAJ": 7, "_CC_MIN": 5,
        "_get_secret": lambda _: pytest.fail("Personal workers must not request registry credentials."),
    }
    exec(compile(ast.Module(body=body, type_ignores=[]), str(notebook_path), "exec"), namespace)
    publish = namespace["_publish_live_worker"]
    assert publish("https://personal.trycloudflare.com") == []
    assert publish("") == []
    assert registry.read_bytes() == original

    client = TestClient(app)
    health = client.get("/health")
    assert health.json()["worker_mode"] == "personal"
    assert health.json()["auth_required"] is True
    assert health.json()["auth_verified"] is False
    authorized = client.get("/health", headers={"X-AutoCVAT-Team-Key": "test-local-colab"})
    assert authorized.json()["auth_verified"] is True
    assert "test-local-colab" not in authorized.text

    namespace.update(WORKER_MODE="shared", PUBLISH_SHARED_WORKER=True, _get_secret=lambda _: "")
    assert publish("https://new-team.trycloudflare.com")
    assert json.loads(registry.read_bytes())["remote_url"] == "https://new-team.trycloudflare.com"
    assert publish("")
    assert json.loads(registry.read_bytes())["remote_url"] == ""


def test_colab_update_only_runs_a_newer_verified_worker_and_keeps_form_values(monkeypatch, tmp_path):
    import ast
    import hashlib
    import io
    import json
    import os
    import re
    import urllib.request

    p = Path(__file__).resolve().parents[1] / "notebooks" / "AutoCVAT_SAM3_Colab.ipynb"
    code = "".join(json.loads(p.read_text(encoding="utf-8"))["cells"][1]["source"])
    definitions = [
        node for node in ast.parse(code).body
        if isinstance(node, ast.FunctionDef) and node.name in {"_notebook_worker_update", "_check_colab_update"}
    ]
    scope = {
        "ast": ast, "base64": base64, "hashlib": hashlib, "json": json, "os": os, "re": re, "urllib": urllib,
        "Path": lambda _name: tmp_path, "WORKER_VERSION": "1.3.6", "_COLAB_UPDATE_PROTOCOL": 1,
        "_COLAB_NOTEBOOK_PATH": "notebooks/AutoCVAT_SAM3_Colab.ipynb",
        "_COLAB_REPO": "basduy05/tool_auto_labeling_cvat", "CHECK_COLAB_UPDATE": True,
        "COLAB_UPDATE_REF": "main", "WORKER_MODE": "personal",
    }
    exec(compile(ast.Module(body=definitions, type_ignores=[]), str(p), "exec"), scope)

    def response_blob(version, *, protocol=1):
        remote = [
            'WORKER_MODE = "shared"\n',
            f'WORKER_VERSION = "{version}"\n',
            f'_COLAB_UPDATE_PROTOCOL = {protocol}\n',
            'if _colab_update is None:\n',
            '    launched_mode = WORKER_MODE\n',
        ]
        raw = json.dumps({"cells": [{"cell_type": "code", "source": remote}]}).encode()
        oid = hashlib.sha1(f"blob {len(raw)}".encode() + bytes(1) + raw, usedforsecurity=False).hexdigest()
        return {
            "path": scope["_COLAB_NOTEBOOK_PATH"], "encoding": "base64",
            "content": base64.b64encode(raw).decode(), "sha": oid,
        }

    load = scope["_notebook_worker_update"]
    assert load(response_blob("1.3.5")) is None
    assert load(response_blob("1.3.6")) is None
    with pytest.raises(ValueError, match="hash"):
        load(dict(response_blob("1.3.7"), sha="wrong"))
    with pytest.raises(ValueError, match="protocol|launcher"):
        load(response_blob("1.3.7", protocol=2))

    def open_update(request, timeout):
        assert request.full_url == (
            "https://api.github.com/repos/basduy05/tool_auto_labeling_cvat/contents/"
            "notebooks/AutoCVAT_SAM3_Colab.ipynb?ref=main"
        )
        assert request.get_header("Authorization") == "Bearer test-read-only-token"
        assert timeout == 10
        return io.BytesIO(json.dumps(response_blob("1.3.7")).encode())

    monkeypatch.setenv("AUTOCVAT_GITHUB_READ_TOKEN", "test-read-only-token")
    from types import SimpleNamespace

    monkeypatch.setattr(urllib.request, "build_opener", lambda handler: SimpleNamespace(open=open_update))
    version, updated = scope["_check_colab_update"]()
    assert version == "1.3.7"
    assert (tmp_path / "AutoCVAT_SAM3_Colab_v1.3.7.ipynb").is_file()
    exec(updated, scope)
    assert scope["launched_mode"] == "personal"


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
    original = cfg_file.read_bytes()
    server._save_sam3_colab_config(server._load_sam3_colab_config())
    saved = cfg_file.with_suffix(".local.json").read_text(encoding="utf-8")
    assert cfg_file.read_bytes() == original
    assert "team_api_key" not in saved and "acvt_team_" not in saved

    # The real repo config file ships without any key
    real_cfg = Path(__file__).resolve().parent.parent / "m31" / "sam3_colab_config.json"
    assert "team_api_key" not in real_cfg.read_text(encoding="utf-8")
