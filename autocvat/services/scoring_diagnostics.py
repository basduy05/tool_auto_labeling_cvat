"""Bounded diagnostics shared by the scoring journal and Studio error reports."""

import re
from collections.abc import Mapping
from pathlib import Path
from traceback import extract_tb


_CREDENTIAL = re.compile(
    r"(?i)data:image/[^;]+;base64,[A-Za-z0-9+/=]+|[A-Za-z0-9+/]{120,}={0,2}|"
    r"\bsk-[\w-]{6,}|\b(?:openrouter|dashscope)_api_key\s*[:=]\s*\S+|"
    r"\bauthorization\s*[:=]\s*(?:bearer|basic)\s+\S+|\b(?:bearer|basic)\s+[^\s,;]+|"
    r"\b(token|password|passwd|secret|api[_-]?key|authorization|cookie)\s*[:=]\s*(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)|"
    r"\b(?:hf_|ghp_|gho_|github_pat_)[\w-]+",
)
_URL = re.compile(r"(?i)\b(?:https?|redis|rediss)://[^\s<>\"']+")
_ABSOLUTE_PATH = re.compile(r"""(?<![\w:/])(?:[a-zA-Z]:[\\/]|/)(?:[^\s<>\"',;:()]+[\\/])+[^\s<>\"',;:()]*""")

TEXT_FIELDS = {
    "job_id": 80, "dataset_id": 100, "image_id": 160, "image_name": 180,
    "profile": 100, "source": 40, "scoring_method": 60, "prelabel_pipeline": 80,
    "model": 160, "detector": 160, "evaluator": 160, "estimator": 120,
    "checkpoint": 128, "reference_checkpoint": 128,
    "device": 40, "annotation_format": 60, "result_id": 80,
    "exception_type": 80, "origin": 350, "technical_detail": 800,
}
NUMBER_FIELDS = (
    "width", "height", "image_number", "box_count", "annotation_boxes", "elapsed_ms", "wait_ms", "run_elapsed_ms",
    "total", "done", "failed", "unscored", "http_status",
)
PIPELINE_STAGES = ("input", "prelabel", "scoring", "routing")


def safe_text(value, size):
    if not isinstance(value, str):
        return ""
    value = _CREDENTIAL.sub("[đã ẩn]", value)
    value = _URL.sub("[URL]", value)
    value = _ABSOLUTE_PATH.sub("[đường dẫn]", value)
    return " ".join(value.split())[:size]


def clean_diagnostics(raw):
    if not isinstance(raw, Mapping):
        return {}
    clean = {key: text for key, size in TEXT_FIELDS.items() if (text := safe_text(raw.get(key), size))}
    for key in NUMBER_FIELDS:
        value = raw.get(key)
        if type(value) is int and 0 <= value <= 10**12:
            clean[key] = value
    if isinstance(raw.get("fallback"), bool):
        clean["fallback"] = raw["fallback"]
    stages = raw.get("stages")
    if isinstance(stages, Mapping):
        clean["stages"] = {
            stage: {key: text for key, size in (("status", 40), ("code", 80), ("message", 320))
                    if (text := safe_text(value.get(key), size))}
            for stage in PIPELINE_STAGES if isinstance(value := stages.get(stage), Mapping)
        }
    return clean


def exception_diagnostics(error):
    frames = extract_tb(error.__traceback__)[-4:]
    return {
        "exception_type": type(error).__name__,
        "origin": " → ".join(f"{Path(f.filename).name}:{f.lineno} ({f.name})" for f in frames),
        "technical_detail": str(error),
    }
