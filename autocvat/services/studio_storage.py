"""Filesystem location for user data, separate from code and model assets."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory


SPACE_VOLUME = Path("/data/autocvat-studio")
VOLUME_MARKER = ".autocvat-storage"


def configured_root():
    raw = os.environ.get("AUTOCVAT_STUDIO_DATA_DIR")
    if raw:
        path = Path(raw)
        if not path.is_absolute():
            raise RuntimeError("AUTOCVAT_STUDIO_DATA_DIR must be an absolute path")
        return path.resolve()
    if SPACE_VOLUME.is_mount():
        if not (SPACE_VOLUME / VOLUME_MARKER).is_file():
            raise RuntimeError("Studio volume is mounted without its AutoCVAT marker")
        return SPACE_VOLUME.resolve()
    return None


def data_root(repo):
    return configured_root() or Path(repo) / "runs"


def data_folder(repo, relative):
    path = Path(relative)
    if path.is_absolute():
        return path
    if path.is_relative_to("runs"):
        return data_root(repo) / path.relative_to("runs")
    return Path(repo) / path


def validate():
    root = configured_root()
    if root is None:
        return
    hosted = os.environ.get("SPACE_ID") or os.environ.get("HF_SPACE_ID")
    if hosted and not any(path.parent != path and path.is_mount() for path in (root, *root.parents)):
        raise RuntimeError("Configured Studio storage is not on a mounted volume")
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".storage-check-", dir=root) as directory:
        folder = Path(directory)
        source = folder / "temporary"
        source.write_bytes(b"AutoCVAT")
        destination = source.with_name("ready")
        source.replace(destination)
        if destination.read_bytes() != b"AutoCVAT":
            raise RuntimeError("Could not verify read and write on configured Studio storage")
        staging = folder / "staging"
        staging.mkdir()
        destination.replace(staging / "ready")
        staging.rename(folder / "published")
        if (folder / "published" / "ready").read_bytes() != b"AutoCVAT":
            raise RuntimeError("Could not publish a directory on configured Studio storage")
