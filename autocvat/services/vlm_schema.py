"""Strict wire schema and conservative per-ID validation. Only pixel boxes leave this module."""

from collections import defaultdict

from jsonschema import Draft202012Validator

from autocvat.services.live_prelabel import iou_matrix
from autocvat.services.scoring_diagnostics import safe_text
from m31_core.guards import reject_ground_truth

# T-04 thresholds. Keep online serving independent from the offline GT matcher.
PAIR_IOU, KEEP_IOU = 0.50, 0.75
AXES = ("x1", "y1", "x2", "y2")


def schema(classes, with_candidates=False, label_ids=None, candidate_ids=None):
    def obj(**fields):
        return {
            "type": "object",
            "additionalProperties": False,
            "required": list(fields),
            "properties": fields,
        }

    def array(item):
        return {"type": "array", "items": item}

    def enum(*names):
        return {"type": "string", "enum": list(names)}

    def optional(item):
        return {"anyOf": [item, {"type": "null"}]}

    integer = {"type": "integer"}
    # Constrained decoding: small local models otherwise mix candidate IDs into the labels.
    label_id = {"type": "integer", "enum": list(label_ids)} if label_ids else integer
    box = obj(**dict.fromkeys(AXES, integer))
    issue = obj(
        label_id=label_id,
        verdict=enum("DELETE", "RELABEL", "RESIZE", "BOTH", "UNCERTAIN"),
        new_class=enum("none", *classes),
        new_box=optional(box),
        duplicate_of=optional(label_id),
        reason=enum(
            "no_object",
            "duplicate",
            "wrong_class",
            "loose_box",
            "cut_off",
            "too_small",
            "occluded",
            "blurred",
            "guideline",
        ),
        evidence={"type": "string"},
    )
    fields = {"keep": array(label_id), "issues": array(issue)}
    if label_ids is not None:
        for field in fields.values():
            field["maxItems"] = len(label_ids)
    missing = array(obj(class_name=enum(*classes), box=box, certain={"type": "boolean"}))
    if with_candidates:
        from autocvat.services.vlm_missing import LIMIT

        candidate_id = {"type": "integer", "enum": list(candidate_ids)} if candidate_ids else integer
        fields["confirmed_missing_ids"] = {**array(candidate_id), "maxItems": LIMIT}
        missing["maxItems"] = 2
    return obj(**fields, missing=missing)


def normalize(xy, w, h):
    return dict(zip(AXES, [round(1000 * v / d) for v, d in zip(xy, (w, h, w, h))]))


def pixels(box, w, h, origin=(0, 0)):
    if not box or any(type(box[k]) is not int or not 0 <= box[k] <= 1000 for k in AXES):
        return None
    if box["x1"] >= box["x2"] or box["y1"] >= box["y2"]:
        return None
    return [origin[i % 2] + box[k] * (w, h)[i % 2] / 1000 for i, k in enumerate(AXES)]


def overlap(a, b):
    return float(iou_matrix([a], [b])[0, 0])


def validate(raw, original, classes, w, h, candidate_ids=()):
    reject_ground_truth(raw)
    spec = schema(classes, bool(candidate_ids))
    if (
        not isinstance(raw, dict)
        or raw.keys() != spec["properties"].keys()
        or any(not isinstance(v, list) for v in raw.values())
    ):
        raise ValueError("invalid envelope")
    validators = {k: Draft202012Validator(v["items"]) for k, v in spec["properties"].items()}
    votes = defaultdict(list)
    errors = []
    for group in ("keep", "issues"):
        for item in raw[group]:
            idx = item if group == "keep" else item.get("label_id") if isinstance(item, dict) else None
            if type(idx) is not int or not 1 <= idx <= len(original):
                errors.append("unknown_id")
                continue
            if not validators[group].is_valid(item):
                errors.append("invalid_issue")
                votes[idx].append(None)
            else:
                votes[idx].append({"verdict": "KEEP"} if group == "keep" else item)
    results = []
    occupied = []
    for idx, src in enumerate(original, 1):
        row = {
            "box_id": src["box_id"],
            "class_name": src["class_name"],
            "xyxy": src["xyxy"],
            "label_id": idx,
            "verdict": "UNCERTAIN",
            "reason": "missing_or_conflicting_id",
        }
        results.append(row)
        occupied.append((src["class_name"], src["xyxy"]))
        if len(votes[idx]) != 1 or not votes[idx][0]:
            errors.append("id_coverage")
            continue
        v = votes[idx][0]
        kind = v["verdict"]
        if kind == "KEEP":
            row.update(verdict=kind, reason=None)
            continue
        reason = v["reason"]
        evidence = safe_text(v["evidence"], 300)
        row.update(reason=reason, evidence=evidence)
        if kind == "UNCERTAIN" or not evidence:
            continue
        ref = v["duplicate_of"]
        if kind == "DELETE":
            if v["new_class"] != "none" or v["new_box"] is not None:
                continue
            if reason == "duplicate":
                if (
                    type(ref) is not int
                    or ref == idx
                    or not 1 <= ref <= len(original)
                    or len(votes[ref]) != 1
                    or not votes[ref][0]
                    or votes[ref][0]["verdict"] != "KEEP"
                ):
                    continue
                target = original[ref - 1]
                if target["class_name"] != src["class_name"] or overlap(src["xyxy"], target["xyxy"]) < 0.85:
                    continue
                row["duplicate_of"] = target["box_id"]
            elif ref is not None or reason != "no_object":
                continue
            row.update(verdict=kind)
            continue
        if ref is not None or reason in ("no_object", "duplicate"):
            continue
        cls = v["new_class"]
        relabel = kind in ("RELABEL", "BOTH") and cls not in ("none", src["class_name"])
        xy = pixels(v["new_box"], w, h)
        if v["new_box"] is not None and not xy:
            errors.append("invalid_coordinates")
        iou = overlap(src["xyxy"], xy) if xy else 0
        resize = kind in ("RESIZE", "BOTH") and PAIR_IOU <= iou < KEEP_IOU
        if (kind == "RESIZE" and cls != "none") or (kind == "RELABEL" and v["new_box"] is not None):
            continue
        if relabel or resize:
            edit = {
                "class_name": cls if relabel else src["class_name"],
                "xyxy": xy if resize else src["xyxy"],
            }
            row.update(
                verdict="BOTH" if relabel and resize else "RELABEL" if relabel else "RESIZE",
                suggested_edit=edit,
            )
            occupied.append((edit["class_name"], edit["xyxy"]))
        elif kind == "RESIZE" and iou >= KEEP_IOU and reason in ("loose_box", "cut_off"):
            row.update(verdict="KEEP")
    missing = []
    if candidate_ids and len(raw["missing"]) > spec["properties"]["missing"]["maxItems"]:
        errors.append("too_many_missing")
    for item in raw["missing"][:2] if candidate_ids else raw["missing"]:
        if not validators["missing"].is_valid(item) or not (xy := pixels(item["box"], w, h)):
            errors.append("invalid_missing")
            continue
        name = item["class_name"]
        collisions = [(label, overlap(xy, box)) for label, box in occupied]
        if any(label == name and iou >= 0.85 for label, iou in collisions):
            continue
        ambiguous = any(iou >= (0.5 if label == name else 0.85) for label, iou in collisions)
        missing.append(
            {
                "class_name": name,
                "xyxy": xy,
                "certain": item["certain"] and not ambiguous,
                "candidate_id": f"vlm:add:{len(missing) + 1}",
                "ambiguous": ambiguous,
            }
        )
        occupied.append((name, xy))
    result = {"boxes": results, "missing": missing}
    if candidate_ids:
        ids = raw["confirmed_missing_ids"]
        if any(type(i) is not int or i not in candidate_ids for i in ids) or len(set(ids)) != len(ids):
            errors.append("invalid_missing_ids")
            ids = []
        result["confirmed_missing_ids"] = ids
    return dict(result, errors=sorted(set(errors)))
