"""Local region proposals for review. Never modify the input annotations."""

from collections import defaultdict
from itertools import zip_longest

from autocvat.services import annotation_review as ann
from autocvat.services import vlm_schema as wire

LIMIT = 16
INSTRUCTIONS = """
labels rows = [label_id,class_name,x1,y1,x2,y2]. possible_missing rows = [candidate_id,class_name,x1,y1,x2,y2].
Check each candidate visually. Include only its integer candidate_id in confirmed_missing_ids if clearly visible, correctly boxed and classified, absent from labels.
Never put candidates in keep, issues or missing. Omit doubtful candidate IDs. Return missing=[] unless you see up to two OTHER objects outside all the listed boxes."""
# Keep the schema reminder from the successful repair prompt in the first pass.
INSTRUCTIONS += " Retry: return complete schema JSON, cover every input ID exactly once."


def covered(candidate, occupied):
    # A rider and the vehicle can validly occupy almost the same region.
    x1, y1, x2, y2 = candidate["xyxy"]
    area = (x2 - x1) * (y2 - y1)
    for other in occupied:
        names = {candidate["class_name"], other["class_name"]}
        if "rider" in names and names.intersection({"bicycle", "motorcycle"}):
            continue
        a, b, c, d = other["xyxy"]
        shared = max(0, min(x2, c) - max(x1, a)) * max(0, min(y2, d) - max(y1, b))
        other_area = (c - a) * (d - b)
        if shared >= wire.PAIR_IOU * (area + other_area - shared):
            return True
        if len(names) == 1 and shared >= 0.85 * min(area, other_area):
            return True
    return False


def propose(detections, originals, classes, w, h):
    occupied = list(originals)
    groups = defaultdict(list)
    for det in detections:
        if det.get("class_name") not in classes or not ann._geometry(det, w, h):
            continue
        if covered(det, occupied):
            continue
        box = wire.normalize(det["xyxy"], w, h)
        if not wire.pixels(box, w, h):
            continue
        occupied.append(det)
        groups[det["class_name"]].append(det)
    # Round-robin across classes so dense traffic cannot crowd out riders or signs.
    proposals = {}
    for row in zip_longest(*groups.values()):
        for det in row:
            if det:
                idx = len(originals) + len(proposals) + 1
                proposals[idx] = {
                    "class_name": det["class_name"],
                    "xyxy": det["xyxy"],
                    "candidate_id": f"vlm:scan:{idx}",
                    "source": "yolo11s",
                }
    return proposals


def prompt_rows(proposals, w, h):
    return [
        [idx, p["class_name"], *wire.normalize(p["xyxy"], w, h).values()]
        for idx, p in list(proposals.items())[:LIMIT]
    ]


def merge(verified, proposals, shown):
    occupied = list(verified["boxes"])
    occupied.extend([b["suggested_edit"] for b in verified["boxes"] if b.get("suggested_edit")])
    confirmed = set(verified.get("confirmed_missing_ids", []))
    missing = []
    for idx, proposal in proposals.items():
        if covered(proposal, occupied):
            continue
        missing.append(dict(proposal, certain=idx in confirmed, sent_to_qwen=idx in shown))
        occupied.append(proposal)
    for item in verified["missing"]:
        if covered(item, occupied):
            continue
        missing.append(dict(item, source="qwen"))
        occupied.append(item)
    return sorted(missing, key=lambda m: not m["certain"])
