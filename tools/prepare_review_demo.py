"""Prepare a real-data CVAT demo for the ACE review flow (images + pre-labels from S1).

    python -X utf8 tools/prepare_review_demo.py --profile bdd10_round5 \
        --images-zip D:/bdd100k_images_100k.zip --out runs/ace_demo --n 40

Picks Pool images only (reads the `split` column of the S3 manifest, never GT paths or GT files), mixing
high-, medium- and low-risk images and a few without detections. Writes:
  out/images/<image_id>.jpg         the original images (upload these to a new CVAT task)
  out/prelabels_cvat_images_1.1.xml the S1 boxes as "CVAT for images 1.1" annotations (Upload annotations)
  out/labels.json                   the CVAT label constructor list (10 BDD classes, rectangle)
  out/demo_manifest.json            which images were chosen and why
No server, detector or training is started.
"""
import argparse
import json
import random
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import quoteattr

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from autocvat.services import ace_review as AR  # noqa: E402
from m31_core.pal import scoring as PS  # noqa: E402
from m31_core.ace import review_hints as RH  # noqa: E402


def pool_ids(bundle_dir: Path) -> set:
    manifest = json.loads((bundle_dir / "contract_manifest.json").read_text(encoding="utf-8"))
    s3 = bundle_dir / manifest["files"]["s3"]
    out = set()
    with open(s3, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                row = json.loads(line)
                if row.get("split") == "pool":
                    out.add(row["image_id"])  # gt_path / gt files are never opened
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", default="bdd10_round5")
    ap.add_argument("--images-zip", required=True, help="BDD100K images zip (100k/<split>/<id>.jpg)")
    ap.add_argument("--out", default="runs/ace_demo")
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--n-empty", type=int, default=4, help="images without detections to include")
    ap.add_argument("--seed", type=int, default=31)
    args = ap.parse_args(argv)
    rt = AR.runtime_for(ROOT, args.profile)
    pool = pool_ids(rt.bundle_dir)
    ids = sorted(set(rt.index()) & pool)
    rng = random.Random(args.seed)
    rng.shuffle(ids)
    scored, empty = [], []
    for iid in ids:
        rec = rt.record(iid)
        if not rec["boxes"]:
            if len(empty) < args.n_empty:
                empty.append((iid, None))
            continue
        if len(scored) >= args.n * 6:
            continue
        row = PS.score_record(rt.model, rec)
        if row["assessment_status"] == "ok":
            ace = RH.ace_block(row, rec, rt.policy)
            scored.append((iid, ace["route_proxy"]))
        if len(scored) >= args.n * 6 and len(empty) >= args.n_empty:
            break
    want = args.n - len(empty)
    by_route = {r: [i for i, rr in scored if rr == r] for r in ("Manual", "Hybrid-assisted", "Full-assisted")}
    chosen, k = [], 0
    while len(chosen) < want and any(by_route.values()):
        r = ("Manual", "Hybrid-assisted", "Full-assisted")[k % 3]
        if by_route[r]:
            chosen.append((by_route[r].pop(0), r))
        k += 1
    chosen += empty
    out = Path(args.out)
    (out / "images").mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.images_zip) as z:
        names = {Path(n).stem: n for n in z.namelist() if n.lower().endswith(".jpg")}
        missing = [i for i, _ in chosen if i not in names]
        if missing:
            raise SystemExit(f"{len(missing)} chosen images not in the zip, e.g. {missing[:3]}")
        for iid, _ in chosen:
            (out / "images" / f"{iid}.jpg").write_bytes(z.read(names[iid]))
    classes = rt.manifest["class_names"]
    xml = ['<?xml version="1.0" encoding="utf-8"?>', "<annotations>", "  <version>1.1</version>"]
    for idx, (iid, _) in enumerate(sorted(chosen)):
        rec = rt.record(iid)
        xml.append(f'  <image id="{idx}" name={quoteattr(iid + ".jpg")} width="{rec["image_width"]}" '
                   f'height="{rec["image_height"]}">')
        for b in rec["boxes"]:
            x1, y1, x2, y2 = (round(float(v), 2) for v in b["xyxy"])
            xml.append(f'    <box label={quoteattr(b["class_name"])} source="auto" occluded="0" '
                       f'xtl="{x1}" ytl="{y1}" xbr="{x2}" ybr="{y2}" z_order="0"></box>')
        xml.append("  </image>")
    xml.append("</annotations>")
    (out / "prelabels_cvat_images_1.1.xml").write_text("\n".join(xml) + "\n", encoding="utf-8")
    (out / "labels.json").write_text(json.dumps([{"name": c, "type": "rectangle", "attributes": []} for c in classes],
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    manifest = {"profile": args.profile, "split": "pool", "seed": args.seed, "n_images": len(chosen),
                "checkpoint_sha256": rt.manifest["weights_sha256"], "policy_id": rt.policy["policy_id"],
                "images": [{"image_id": i, "route_proxy_at_prepare": r, "n_boxes": len(rt.record(i)["boxes"])}
                           for i, r in sorted(chosen)],
                "note": "Chỉ dùng ảnh Pool; không đọc GT. Route ở đây chỉ để chọn mẫu đa dạng."}
    (out / "demo_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"out": str(out), "n_images": len(chosen), "n_boxes": sum(x["n_boxes"] for x in manifest["images"]),
                      "routes": {r: sum(1 for x in manifest["images"] if x["route_proxy_at_prepare"] == r)
                                 for r in ("Manual", "Hybrid-assisted", "Full-assisted", None)}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
