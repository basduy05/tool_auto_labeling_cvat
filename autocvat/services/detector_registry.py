"""Add-only registry of extra BBox detectors (configs/detector_models.json).

A registered model is addressed by its file name, loads only when the file's SHA-256 matches
the registry (no fallback to any other checkpoint), and carries its own default imgsz. Models
outside the registry keep the legacy behaviour unchanged.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

REGISTRY_PATH = Path(__file__).resolve().parents[2] / "configs" / "detector_models.json"
SCHEMA_VERSION = "autocvat.detector_registry.v1"
LEGACY_DEFAULT_IMGSZ = 1280


def load_registry(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    path = Path(path) if path is not None else REGISTRY_PATH
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"{path}: unsupported schema_version {data.get('schema_version')!r}")
    models, seen = [], set()
    for entry in data.get("models", []):
        file_name = str(entry.get("file", ""))
        sha = str(entry.get("sha256", "")).lower()
        imgsz = entry.get("imgsz")
        if not file_name.endswith(".pt") or Path(file_name).name != file_name:
            raise ValueError(f"{path}: invalid file name {file_name!r}")
        if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise ValueError(f"{path}: {file_name} needs a SHA-256")
        if not isinstance(imgsz, int) or imgsz <= 0 or imgsz % 32:
            raise ValueError(f"{path}: {file_name} imgsz must be a positive multiple of 32")
        if file_name in seen:
            raise ValueError(f"{path}: duplicate entry {file_name}")
        seen.add(file_name)
        models.append({**entry, "sha256": sha})
    return models


def entry_for(model_name: str, registry: Optional[List[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    name = Path(str(model_name).replace("\\", "/")).name
    for entry in (registry if registry is not None else load_registry()):
        if entry["file"] == name or entry.get("id") == name:
            return entry
    return None


def file_names(registry: Optional[List[Dict[str, Any]]] = None) -> List[str]:
    return [entry["file"] for entry in (registry if registry is not None else load_registry())]


def default_imgsz(model_name: str, registry: Optional[List[Dict[str, Any]]] = None) -> int:
    entry = entry_for(model_name, registry)
    return int(entry["imgsz"]) if entry else LEGACY_DEFAULT_IMGSZ
