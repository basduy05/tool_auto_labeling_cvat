"""ACE P3b: per-kind denominators, weak rule statuses, Pool never confirmed, L without status, no GT."""
import importlib.util
from pathlib import Path

from m31_core.ace import stats as ST

ROOT = Path(__file__).resolve().parents[1]
RULE = {"n_min_pool": 200, "n_min_labelled": 30, "ratio_to_median": 1.5, "min_abs_diff": 0.05}


def _tool():
    spec = importlib.util.spec_from_file_location("ace_class_report", ROOT / "tools" / "ace_class_report.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def op(bid, cls, kind, gt_class=None):
    return {"box_id": bid, "class_name": cls, "kind": kind, "gt_class": gt_class or cls}


def test_labelled_denominators_three_classes():
    rows = [{"box_ops": [op("1", "car", "TP"), op("2", "car", "both", "truck"), op("3", "car", "delete"),
                         op("4", "truck", "relabel", "car"), op("5", "truck", "resize"),
                         op("6", "bus", "ignore")],
             "missed": [{"class_name": "bus"}, {"class_name": "car"}]}]
    counts, confusion = _tool().labelled_counts(rows)
    # predictions (ignore excluded): car 3, truck 2
    assert counts["class_confusion"]["car"] == {"k": 1, "n": 3}       # both
    assert counts["geometry"]["car"] == {"k": 1, "n": 3}              # both counted again
    assert counts["spurious"]["car"] == {"k": 1, "n": 3}
    assert counts["class_confusion"]["truck"] == {"k": 1, "n": 2} and counts["geometry"]["truck"]["k"] == 1
    # missed: denominator = n GT of the class (matched GT + missed)
    assert counts["missed"]["car"] == {"k": 1, "n": 3}               # TP gt car, relabel gt car, missed car
    assert counts["missed"]["truck"] == {"k": 0, "n": 2}             # both gt truck, resize gt truck
    assert counts["missed"]["bus"] == {"k": 1, "n": 1}
    assert confusion[("car", "truck")] == 1 and confusion[("truck", "car")] == 1


def test_pool_counts_from_hints():
    ace = {"boxes": [
        {"box_id": "a", "class_name": "car", "p_tp": 0.2, "competing_class": "truck",
         "review_hints": [{"type": "class_conflict"}, {"type": "suspected_spurious"}]},
        {"box_id": "b", "class_name": "car", "p_tp": 0.9, "review_hints": [{"type": "suspected_duplicate"}]},
        {"box_id": "c", "class_name": "car", "p_tp": 0.9, "review_hints": []}]}
    counts, extra = _tool().pool_counts([("img", ace)])
    assert counts["class_confusion"]["car"] == {"k": 1, "n": 3}
    assert counts["spurious"]["car"] == {"k": 2, "n": 3}
    assert counts["geometry"]["car"] == {"k": 0, "n": 3}
    assert "missed" not in counts
    assert extra["car"]["pairs"]["car -> truck"] == 1 and len(extra["car"]["examples"]) == 2


def test_statuses_median_zero_small_n_pool_never_confirmed():
    counts = {"a": {"k": 0, "n": 300}, "b": {"k": 0, "n": 300}, "c": {"k": 120, "n": 300}, "d": {"k": 3, "n": 20}}
    lab = ST.weak_status(counts, RULE, labelled=True)
    assert lab["a"]["status"] == "not_flagged" and lab["c"]["status"] == "confirmed_weak"
    assert lab["d"]["status"] == "insufficient_evidence"
    pool = ST.weak_status(counts, RULE, labelled=False)
    assert pool["c"]["status"] == "suspected_weak"
    assert all(v["status"] != "confirmed_weak" for v in pool.values())
    summ = _tool().class_summary({"spurious": lab})
    assert [w["kind"] for w in summ["c"]["weak_kinds"]] == ["spurious"] and summ["a"]["weak_kinds"] == []


def test_cli_has_no_gt_input_and_L_has_no_status():
    src = (ROOT / "tools" / "ace_class_report.py").read_text(encoding="utf-8")
    assert "--gt-root" not in src and "gt_io" not in src and "load_verified_gt" not in src
    lc, _ = _tool().labelled_counts([{"box_ops": [op("1", "car", "TP")], "missed": []}])
    appendix = {k: {c: {"k": v["k"], "n": v["n"], "label": "in_sample"} for c, v in per.items()}
                for k, per in lc.items()}
    assert all("status" not in v for per in appendix.values() for v in per.values())
