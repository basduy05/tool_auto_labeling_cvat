"""Read P4 evidence and S3 metadata without opening unselected pool/Test GT."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
from zipfile import ZipFile

from tools.validate_pal_contract import check_schema, load_json, load_rows

FILES = ("split_manifest.jsonl", "test.lock.json", "leakage.json", "provenance.md")
POOL_SIZES = (5000, 10000)
TEST_COUNT = 1000


def digest(path):
    h = sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def safe_child(root, name, *, exists=True):
    require(isinstance(name, str) and bool(name), "Empty relative path")
    parts = PurePosixPath(name)
    require(not parts.is_absolute() and ".." not in parts.parts and ":" not in name and "\\" not in name,
            "Unsafe relative path: " + name)
    result = (Path(root) / name).resolve()
    require(result.is_relative_to(Path(root).resolve()), "Path escapes handoff root")
    if exists:
        require(result.is_file(), "Missing handoff file: " + name)
    return result


def check_handoff(root):
    root = Path(root).resolve()
    for name in FILES:
        safe_child(root, name)
    manifest = root / FILES[0]
    rows = load_rows(manifest)
    by_id, groups, hashes, bdd_prefixes, base_groups = {}, {}, {}, {}, {}
    for row in rows:
        check_schema(row, "s3_split", "P4 S3")
        key, split = row["image_id"], row["split"]
        require(re.fullmatch(r"[A-Za-z0-9_-]+", key), "Unsafe image_id: " + key)
        require(key not in by_id, "Duplicate image_id: " + key)
        require(row["is_fixture"] is False, "P4 handoff cannot contain fixture data")
        match = re.fullmatch(r"([0-9a-fA-F]{8})-[0-9a-fA-F]{8}", key)
        if match:
            prefix = match.group(1).lower()
            require(prefix not in bdd_prefixes or bdd_prefixes[prefix] == split,
                    "BDD session prefix crosses splits; old split is superseded: " + prefix)
            bdd_prefixes[prefix] = split
            if row["extensions"].get("base_group_source") == "bdd_session_prefix":
                require(row["extensions"].get("base_group") == prefix, "Declared BDD base_group differs from ID prefix")
        base = row["extensions"].get("base_group")
        if base is not None:
            require(isinstance(base, str) and bool(base), "Invalid declared base_group")
            require(base not in base_groups or base_groups[base] == split, "Declared base_group crosses splits")
            base_groups[base] = split
        for field in ("image_path", "gt_path"):
            safe_child(root, row[field], exists=False)
        for index, value in ((groups, row["group_id"]), (hashes, row["sha256"])):
            require(value not in index or index[value] == split, "Cross-split group/image hash leakage")
            index[value] = split
        by_id[key] = row
    counts = Counter(r["split"] for r in rows)
    require(counts["pool"] in POOL_SIZES and counts["test"] == TEST_COUNT and counts["calib"] > 0,
            "Expected pool 5000/10000, test 1000 and nonempty calib; obtain P4's official split")
    mh = digest(manifest)
    lock, leakage = load_json(root / "test.lock.json"), load_json(root / "leakage.json")
    test_ids = sorted(k for k, r in by_id.items() if r["split"] == "test")
    th = sha256(("\n".join(test_ids) + "\n").encode()).hexdigest()
    require(lock.get("split_manifest_sha256") == mh and lock.get("test_ids_sha256") == th and
            lock.get("test_count") == len(test_ids), "Test lock does not match this exact S3 manifest")
    if "entries" in lock:
        entries = [{k: by_id[key][k] for k in ("image_id", "group_id", "sha256", "gt_sha256")}
                   for key in test_ids]
        entry_hash = sha256(json.dumps(entries, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
        require(lock["entries"] == entries and lock.get("test_set_sha256") == entry_hash,
                "Native Test lock entries/hash disagree with S3")
    require(leakage.get("passed") is True and leakage.get("split_manifest_sha256") == mh and
            leakage.get("n_records_checked") == len(rows), "Leakage report missing/pending/stale")
    require(leakage.get("group_leakage_count") == 0 and
            leakage.get("cross_split_duplicate_count") == 0, "P4 reports cross-split leakage")
    for field in ("base_group_leakage_count", "sha256_leakage_count"):
        if field in leakage:
            require(leakage[field] == 0, "P4 reports leakage: " + field)
    near = leakage.get("near_duplicate_check", {})
    require(near.get("passed") is True and near.get("dhash_images_checked") == len(rows) and
            near.get("embedding_images_checked") == len(rows) and near.get("dhash_hamming_threshold") == 6,
            "Need P4 near-duplicate evidence: dhash/embedding coverage for every S3 image, threshold 6")
    for name, expected_sha in leakage.get("evidence_files_sha256", {}).items():
        require(digest(safe_child(root, name)) == expected_sha, "Bound leakage evidence changed: " + name)
    require(bool((root / "provenance.md").read_text(encoding="utf-8").strip()), "Empty provenance.md")
    evidence = {name: digest(root / name) for name in FILES}
    policy = None
    if (root / "normalization_policy.json").is_file():
        from tools.p2.p4_gt import load_policy
        policy = load_policy(root, mh)
        evidence["normalization_policy.json"] = digest(root / "normalization_policy.json")
    return {"root": root, "rows": by_id, "split_manifest_sha256": mh, "normalization_policy": policy,
            "evidence_sha256": evidence, "counts": dict(counts),
            "status": "accepted_p4_evidence", "p2_checks": ["schema", "identity", "groups", "bdd_session_prefixes", "exact_hashes", "test_lock"],
            "p4_attestations": ["checkpoint_provenance", "dhash", "embedding"]}


def import_handoff(source, destination):
    """Copy a new isolated bundle; never merge over existing P4 or P2 files."""
    source, destination = Path(source).resolve(), Path(destination).resolve()
    require(not destination.exists(), "Destination already exists; choose a new handoff directory")
    require(not destination.is_relative_to(source), "Destination cannot be inside source")
    if source.is_dir():
        checked = check_handoff(source)
        # Kaggle can expand code/data/handoff ZIPs into one Dataset root. Copy the
        # handoff and available oracle GT only, never the whole 100k image tree.
        names = set(FILES)
        leakage = load_json(source / "leakage.json")
        names.update(leakage.get("evidence_files_sha256", {}))
        for name in ("normalization_policy.json", "P2_REVIEW.md", "groups.json",
                     "independent_audit.json", "gt_recovery_audit.json", "upstream_files_sha256.json"):
            if (source / name).is_file():
                names.add(name)
        if checked["normalization_policy"] is not None:
            names.add(checked["normalization_policy"]["source_builder_path"])
        for row in checked["rows"].values():
            if row["split"] != "test" and safe_child(source, row["gt_path"], exists=False).is_file():
                names.add(row["gt_path"])
        planned = []
        for name in sorted(names):
            require(not (source / name).is_symlink(), "Symlinks are not allowed in handoff")
            planned.append((safe_child(source, name), safe_child(destination, name, exists=False)))
        destination.mkdir(parents=True)
        for src, dst in planned:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    else:
        with ZipFile(source) as archive:
            files = [f for f in archive.infolist() if not f.is_dir()]
            names = {f.filename for f in files}
            roots = {PurePosixPath(f.filename).parent for f in files
                     if PurePosixPath(f.filename).name == FILES[0] and
                     all((PurePosixPath(f.filename).parent / name).as_posix() in names for name in FILES)}
            require(len(roots) == 1, "ZIP must contain exactly one folder with all four handoff metadata files")
            base = next(iter(roots))
            planned, seen = [], set()
            require(sum(f.file_size for f in files) <= 2*1024**3, "Handoff ZIP exceeds 2 GB")
            for entry in files:
                full = PurePosixPath(entry.filename)
                require(not full.is_absolute() and ".." not in full.parts and
                        ":" not in entry.filename and "\\" not in entry.filename, "Unsafe ZIP member")
                require(not stat.S_ISLNK(entry.external_attr >> 16), "ZIP symlinks are not allowed")
                require(full.is_relative_to(base), "ZIP files outside the handoff folder")
                relative = full.relative_to(base).as_posix()
                target = safe_child(destination, relative, exists=False)
                require(str(target).casefold() not in seen, "Duplicate/case-colliding ZIP member")
                seen.add(str(target).casefold())
                planned.append((entry, target))
            destination.mkdir(parents=True)
            for entry, target in planned:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
    return check_handoff(destination)
