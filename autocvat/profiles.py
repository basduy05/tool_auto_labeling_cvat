"""The application now serves PAL/BBox only; compat keeps the old CLI spelling."""
import os

FEATURES = ("detection", "qa", "face", "pose", "segmentation", "sam3", "cohere", "hub", "updates", "road", "legacy_mining")
PROFILES = {name: frozenset(("detection", "qa")) for name in ("pal", "compat")}


def validate_profile(name):
    if name not in PROFILES:
        raise ValueError("AUTOCVAT_PROFILE must be compat or pal")
    return name


def features(name):
    return {key: key in PROFILES[validate_profile(name)] for key in FEATURES}


def route_feature(path):
    if path.startswith(("/m31/sam3/", "/m31/critic/")):
        return "sam3"
    if path == "/m31/job/verify_frame_visual":
        return "sam3"
    if path.startswith("/m31/cohere/") or "/explain" in path:
        return "cohere"
    if path.startswith(("/hub", "/m31/assets/mascot")):
        return "hub"
    if path == "/api/restart" or path.startswith(("/api/update/", "/api/system/autostart")):
        return "updates"
    if path.startswith("/road/"):
        return "road"
    if path == "/m31/mining/analyze_batch":
        return "legacy_mining"
    return None
