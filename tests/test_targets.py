import pytest

from m31_audit.detection_eval import coco_bbox_ap, detection_counts
from m31_audit.matcher import Box, edit_targets

SCOPE = {"car", "pedestrian"}
EXACT = (0.0, 0.0, 20.0, 20.0)
SHIFTED = (9.5, 0.0, 29.5, 20.0)
FAR = (60.0, 60.0, 80.0, 80.0)


def pred(label="car", xyxy=EXACT, confidence=0.9):
    return Box(label, xyxy, confidence)


def match(predictions, gt):
    result = edit_targets(predictions, gt, SCOPE, pair_iou=0.1, keep_iou=0.5)
    for key, expected in (("pred_index", predictions), ("gt_index", gt)):
        assert sorted(op[key] for op in result["operations"] if key in op) == list(range(len(expected)))
    return result


@pytest.mark.parametrize(
    "label,rect,kind,effort",
    [
        ("car", EXACT, "TP", 0),
        ("pedestrian", EXACT, "relabel", 1),
        ("car", SHIFTED, "resize", 1),
        ("pedestrian", SHIFTED, "both", 2),
        ("car", FAR, None, 2),
    ],
)
def test_edit_categories(label, rect, kind, effort):
    result = match([pred(label, rect)], [Box("car", EXACT)])
    assert result["counts"] == ({kind: 1} if kind else {"delete": 1, "add": 1})
    assert result["B_full"] == effort


def test_wrong_class_same_box_counts_as_false_positive_and_false_negative():
    predictions = [pred("pedestrian")]
    gt = [Box("car", EXACT)]
    assert detection_counts(predictions, gt, SCOPE) == {
        "TP": 0, "FP": 1, "FN": 1, "F1": 0.0, "prediction_outcomes": ["FP"],
    }
    assert coco_bbox_ap([("one", predictions, gt)], SCOPE)["AP50"] == 0


def test_duplicate_and_missed():
    gt = [Box("car", EXACT), Box("car", FAR)]
    predictions = [pred(), pred(confidence=0.8)]
    result = match(predictions, gt)
    assert result["counts"] == {"TP": 1, "delete": 1, "add": 1}
    assert result["B_full"] == 2
    assert result["needs_adjudication"]
    observed = detection_counts(predictions, gt, SCOPE)
    assert (observed["TP"], observed["FP"], observed["FN"]) == (1, 1, 1)


@pytest.mark.parametrize(
    "predictions,gt,counts,effort",
    [
        ([], [], {}, 0),
        ([], [Box("car", EXACT)], {"add": 1}, 1),
        ([pred()], [], {"delete": 1}, 1),
    ],
)
def test_empty_sides(predictions, gt, counts, effort):
    result = match(predictions, gt)
    assert result["counts"] == counts
    assert result["B_full"] == effort
    ap = coco_bbox_ap([("empty-side", predictions, gt)], SCOPE)
    assert ap["AP50"] == (0.0 if gt else None)


def test_explicit_ignore_and_unsupported_gt_are_accounted_for():
    gt = [Box("car", (0, 0, 40, 40), ignored=True), Box("train", FAR)]
    predictions = [pred()]
    result = match(predictions, gt)
    assert result["counts"] == {"ignore": 2, "unsupported": 1}
    assert result["N_GT_supported"] == 0
    assert result["N_GT_unsupported_by_class"] == {"train": 1}
    assert result["B_full"] == 0
    observed = detection_counts(predictions, gt, SCOPE)
    assert observed["prediction_outcomes"] == ["ignore"]
    assert observed["F1"] is None


def test_candidate_inside_ignore_can_still_match_a_regular_gt():
    gt = [Box("car", (0, 0, 40, 40), ignored=True), Box("car", EXACT)]
    predictions = [pred()]
    assert match(predictions, gt)["counts"] == {"ignore": 1, "TP": 1}
    assert detection_counts(predictions, gt, SCOPE)["prediction_outcomes"] == ["TP"]


def test_tiny_and_invalid_are_distinguished():
    gt = [Box("car", (0, 0, 2, 2)), Box("car", (20, 20, 20, 30))]
    result = match([], gt)
    assert result["counts"] == {"invalid_geometry": 1, "add": 1}
    assert result["N_GT_supported"] == 1
    assert result["needs_adjudication"]


def test_high_overlap_pass_consumes_pair_before_resize():
    gt = [Box("car", EXACT), Box("car", (-9.5, 0, 10.5, 20))]
    predictions = [pred(), pred(xyxy=SHIFTED)]
    result = match(predictions, gt)
    assert result["counts"] == {"TP": 1, "delete": 1, "add": 1}
    assert {(op["pred_index"], op["gt_index"]) for op in result["operations"] if "iou" in op} == {(0, 0)}


def test_coco_ap_uses_confidence_ranking():
    gt = [Box("car", EXACT)]
    bad_first = [pred(xyxy=FAR, confidence=0.9), pred(confidence=0.6)]
    good_first = [pred(xyxy=FAR, confidence=0.6), pred(confidence=0.9)]
    for sample, expected in ((bad_first, 0.5), (good_first, 1.0)):
        scores = coco_bbox_ap([("confidence", sample, gt)], SCOPE)
        assert scores["AP50"] == pytest.approx(expected)
        assert scores["AP50_95"] == pytest.approx(expected)
    left = detection_counts(bad_first, gt, SCOPE)
    right = detection_counts(good_first, gt, SCOPE)
    assert left["F1"] == right["F1"] == pytest.approx(2 / 3)


def test_confidence_and_threshold_bounds_are_checked():
    with pytest.raises(ValueError, match="Confidence"):
        pred(confidence=90)
    with pytest.raises(ValueError, match="pair_iou"):
        edit_targets([], [], SCOPE, pair_iou=0.8, keep_iou=0.5)


@pytest.mark.parametrize("width,expected", [(1,"resize"), (5,"TP"), (4.99,"resize")])
def test_r2_boundaries(width, expected):
    gt = Box("car", (0, 0, 10, 10))
    result = edit_targets([pred(xyxy=(0, 0, width, 10))], [gt], SCOPE, pair_iou=.1, keep_iou=.5)
    assert result["counts"] == {expected: 1}


def test_r2_class_priority():
    result = edit_targets([pred()], [Box("pedestrian", EXACT), Box("car", (5, 0, 25, 20))],
                          SCOPE, pair_iou=.1, keep_iou=.5)
    assert result["counts"] == {"TP": 1, "add": 1}


def test_r2_below_pair_threshold_is_unmatched():
    result = match([pred(xyxy=(0, 0, 0.99, 10))], [Box("car", (0, 0, 10, 10))])
    assert result["counts"] == {"delete": 1, "add": 1}


def test_r2_relabel_precedes_resize():
    result = match([pred()], [Box("pedestrian", EXACT), Box("car", SHIFTED)])
    assert result["counts"] == {"relabel": 1, "add": 1}
