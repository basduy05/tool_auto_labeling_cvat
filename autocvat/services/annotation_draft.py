"""Review state for proposed XML repairs, independent of the unchanged original score."""
from __future__ import annotations


REPAIRS = {"relabel", "resize", "relabel_resize"}


def pending(decision, sent, edits, reviewed_original):
    """A reusable low-score box needs explicit edits or a reviewed keep-original choice."""
    keep_original = set(reviewed_original or [])
    sent = set(sent)
    out = []
    for b in decision["boxes"]:
        bid = b["box_id"]
        if bid not in sent or b.get("suggested_action") not in REPAIRS or bid in keep_original:
            continue
        e = (edits or {}).get(bid, {})
        need_class = b["suggested_action"] in ("relabel", "relabel_resize")
        need_xy = b["suggested_action"] in ("resize", "relabel_resize")
        if ((need_class and e.get("class_name", b["class_name"]) == b["class_name"]) or
                (need_xy and e.get("xyxy", b["xyxy"]) == b["xyxy"])):
            out.append(bid)
    return out
