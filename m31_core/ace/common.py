"""Hashing and JSON helpers shared by the ACE tools (same byte format as tools/pal_select.py)."""
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List

BDD10_CLASSES = ("pedestrian", "rider", "car", "truck", "bus", "train", "motorcycle", "bicycle",
                 "traffic light", "traffic sign")


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_ids(ids: Iterable[str]) -> str:
    return sha256_text("".join(f"{i}\n" for i in sorted(ids)))


def box_kind_map(rows: Iterable[Dict[str, Any]]) -> Dict[tuple, str]:
    """{(image_id, box_id): matcher kind} from B_full rows. box_id is only unique inside one image,
    so every join between scores and matcher ops goes through (image_id, box_id)."""
    out: Dict[tuple, str] = {}
    for r in rows:
        for b in r["box_ops"]:
            key = (r["image_id"], b["box_id"])
            if key in out:
                raise ValueError(f"duplicate box {key} in B_full rows")
            out[key] = b["kind"]
    return out


def write_json(path, payload: Any) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
                          newline="\n")


def read_json(path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def iter_jsonl(path) -> Iterator[Dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{path}:{n}: bad JSON ({exc})") from exc


def read_jsonl(path) -> List[Dict[str, Any]]:
    return list(iter_jsonl(path))


def write_jsonl(path, rows: Iterable[Dict[str, Any]]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def split_sets(s3_rows: Iterable[Dict[str, Any]], round_id: int) -> Dict[str, List[str]]:
    """S3 -> sorted id lists: L (pool, labeled_round <= R), calib, test, pool_unlabeled."""
    out = {"L": [], "calib": [], "test": [], "pool_unlabeled": []}
    for r in s3_rows:
        split, lr = r["split"], r.get("labeled_round")
        if split == "pool":
            out["L" if lr is not None and int(lr) <= round_id else "pool_unlabeled"].append(r["image_id"])
        elif split in ("calib", "test"):
            out[split].append(r["image_id"])
        else:
            raise ValueError(f"unknown split {split!r} for {r['image_id']}")
    return {k: sorted(v) for k, v in out.items()}
