"""Plain Entropy baseline: sum binary entropy of valid detections; class weights are 1."""
import math

from tools.validate_pal_contract import check_boxes, check_schema, no_ground_truth


def binary_entropy(probability):
    if isinstance(probability, bool) or not isinstance(probability, (float, int)) or not 0 <= probability <= 1:
        raise ValueError("Confidence must be a finite probability")
    if probability in (0, 1):
        return 0.0
    return -probability*math.log(probability)-(1-probability)*math.log1p(-probability)


def sample_entropy(predictions, candidates, budget, *, expected_rows, weights_sha256, round_id,
                   score_threshold=0.25):
    if not 0 <= score_threshold <= 1 or budget <= 0 or budget > len(candidates):
        raise ValueError("Invalid threshold or budget")
    rows = {}
    identities = set()
    for row in predictions:
        check_schema(row, "s1_prediction", "Entropy S1")
        no_ground_truth(row, "Entropy S1")
        key = row["image_id"]
        if key in rows or key not in expected_rows:
            raise ValueError("Duplicate or unexpected prediction ID")
        expected = expected_rows[key]
        if (row["is_fixture"] or row["pre_nms_method"] == "synthetic_fixture" or
                row["weights_sha256"] != weights_sha256 or row["round_id"] != round_id or
                row["image_sha256"] != expected["sha256"] or
                row["image_width"] != expected["image_width"] or row["image_height"] != expected["image_height"]):
            raise ValueError("S1 image/model/round identity mismatch")
        check_boxes(row["boxes"], row["image_width"], row["image_height"], "box_id", key)
        identities.add((row["run_id"], row["detector_id"], row["pre_nms_method"]))
        rows[key] = row
    if len(identities) != 1 or not set(candidates) <= set(rows):
        raise ValueError("Missing pool predictions or mixed detector/cache identities")
    scores = {key: sum(binary_entropy(b["conf"]) for b in rows[key]["boxes"]
                       if b["conf"] >= score_threshold) for key in candidates}
    selected = sorted(scores, key=lambda key: (-scores[key], key))[:budget]
    return selected, {"score_threshold": score_threshold, "entropy": "binary_natural_log_sum",
                      "class_weights": 1, "tie_break": "image_id_ascending",
                      "selected_scores": {key: scores[key] for key in selected}}
