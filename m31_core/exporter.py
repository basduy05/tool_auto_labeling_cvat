"""Annotation exporters (COCO via AutoCVAT COCOConverter + CVAT XML 1.1) and round-trip checks."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from xml.dom import minidom

import numpy as np

from elements.Element import Element
from nodes.AnnotMaker import COCOConverter


def build_cvat_xml(
    predictions: Sequence[Dict[str, Any]],
    *,
    core_outputs: Optional[Dict[str, Dict[str, Any]]] = None,
    include_drop_candidates: bool = False,
    respect_routes: bool = False,
) -> str:
    """Serialize normalized M31 predictions into CVAT for Images 1.1 XML."""
    root = ET.Element("annotations")
    ET.SubElement(root, "version").text = "1.1"

    for idx, pred in enumerate(predictions):
        img_id = pred["image_id"]
        img_el = ET.SubElement(
            root,
            "image",
            id=str(idx),
            name=f"{img_id}.jpg" if "." not in img_id else img_id,
            width=str(int(pred["image_width"])),
            height=str(int(pred["image_height"])),
        )

        decisions = {}
        if core_outputs and img_id in core_outputs:
            decisions = {d["box_id"]: d for d in core_outputs[img_id].get("box_decisions", [])}
            if respect_routes and core_outputs[img_id].get('route') == 'Manual':
                continue  # Empty preview canvas; immutable prediction cache remains the undo source.

        for box in pred.get("boxes", []):
            dec = decisions.get(box["box_id"], {})
            if not include_drop_candidates and dec.get("action") == "drop_candidate":
                continue
            x1, y1, x2, y2 = [float(v) for v in box["xyxy"]]
            box_el = ET.SubElement(
                img_el,
                "box",
                label=str(box["class_canonical"]),
                source="auto",
                occluded="0",
                xtl=f"{x1:.2f}",
                ytl=f"{y1:.2f}",
                xbr=f"{x2:.2f}",
                ybr=f"{y2:.2f}",
                z_order="0",
            )
            ET.SubElement(box_el, "attribute", name="confidence").text = f"{float(box['confidence']):.4f}"
            ET.SubElement(box_el, "attribute", name="model_resolved").text = str(pred["model_resolved"])

    raw_xml = ET.tostring(root, encoding="utf-8")
    return minidom.parseString(raw_xml).toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")


def export_with_existing_coco_converter(
    predictions: Sequence[Dict[str, Any]],
    *,
    out_path: Optional[str | Path] = None,
) -> str:
    """Reuse AutoCVAT's nodes.AnnotMaker.COCOConverter to export COCO JSON."""
    all_classes = sorted(
        {
            str(b["class_canonical"])
            for pred in predictions
            for b in pred.get("boxes", [])
        }
    )
    if not all_classes:
        all_classes = ["object"]

    cls_to_idx = {name: i for i, name in enumerate(all_classes)}
    elements: List[Element] = []
    dummy_img = np.zeros((1, 1, 3), dtype=np.uint8)

    for img_idx, pred in enumerate(predictions, start=1):
        img_id = pred["image_id"]
        file_name = f"{img_id}.jpg" if "." not in img_id else img_id
        elem = Element(
            image=dummy_img,
            image_id=img_idx,
            file_name=file_name,
            width=int(pred["image_width"]),
            height=int(pred["image_height"]),
        )
        bboxes: List[List[float]] = []
        areas: List[float] = []
        cat_ids: List[int] = []
        for box in pred.get("boxes", []):
            x1, y1, x2, y2 = [float(v) for v in box["xyxy"]]
            w = round(max(0.0, x2 - x1), 2)
            h = round(max(0.0, y2 - y1), 2)
            bboxes.append([round(x1, 2), round(y1, 2), w, h])
            areas.append(round(w * h, 2))
            cat_ids.append(cls_to_idx[str(box["class_canonical"])] + 1)
        elem.bbox = bboxes
        elem.areas = areas
        elem.category_id = cat_ids
        elem.detected_masks = []
        elements.append(elem)

    converter = COCOConverter(elements, all_classes, list(range(len(all_classes))))
    coco_json = converter.convert_to_coco()
    if out_path is not None:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(coco_json, encoding="utf-8")
    return coco_json


def verify_cvat_xml_roundtrip(
    predictions: Sequence[Dict[str, Any]],
    xml_text: str,
    *,
    tol_px: float = 0.05,
) -> Dict[str, Any]:
    """Parse generated CVAT XML 1.1 and verify image count, labels, and xyxy boxes."""
    root = ET.fromstring(xml_text)
    images = root.findall(".//image")
    if len(images) != len(predictions):
        raise AssertionError(f"Image count mismatch: expected {len(predictions)}, got {len(images)}")

    total_boxes = 0
    max_coord_err = 0.0
    for pred, img_el in zip(predictions, images):
        xml_boxes = img_el.findall(".//box")
        src_boxes = pred.get("boxes", [])
        if len(xml_boxes) != len(src_boxes):
            raise AssertionError(
                f"Box count mismatch on {pred['image_id']}: expected {len(src_boxes)}, got {len(xml_boxes)}"
            )
        for sb, xb in zip(src_boxes, xml_boxes):
            total_boxes += 1
            if xb.get("label") != sb["class_canonical"]:
                raise AssertionError(
                    f"Label mismatch on {pred['image_id']}: expected {sb['class_canonical']}, got {xb.get('label')}"
                )
            parsed = [
                float(xb.get("xtl", 0.0)),
                float(xb.get("ytl", 0.0)),
                float(xb.get("xbr", 0.0)),
                float(xb.get("ybr", 0.0)),
            ]
            err = max(abs(a - b) for a, b in zip(parsed, sb["xyxy"]))
            max_coord_err = max(max_coord_err, err)
            if err > tol_px:
                raise AssertionError(f"Coordinate round-trip error {err} > {tol_px} on {pred['image_id']}")

    return {"passed": True, "images": len(images), "boxes": total_boxes, "max_coord_error_px": round(max_coord_err, 5)}


def verify_coco_roundtrip(
    predictions: Sequence[Dict[str, Any]],
    coco_json_text: str,
    *,
    tol_px: float = 0.05,
) -> Dict[str, Any]:
    """Verify COCO JSON generated via COCOConverter preserves images, labels, and boxes."""
    data = json.loads(coco_json_text)
    cat_map = {c["id"]: c["name"] for c in data.get("categories", [])}
    anns = data.get("annotations", [])
    expected_boxes = [
        (pred["image_id"], b["class_canonical"], b["xyxy"])
        for pred in predictions
        for b in pred.get("boxes", [])
    ]
    if len(anns) != len(expected_boxes):
        raise AssertionError(f"COCO box count mismatch: expected {len(expected_boxes)}, got {len(anns)}")

    max_coord_err = 0.0
    for (img_id, exp_lbl, exp_xyxy), ann in zip(expected_boxes, anns):
        got_lbl = cat_map.get(ann["category_id"])
        if got_lbl != exp_lbl:
            raise AssertionError(f"COCO label mismatch on {img_id}: expected {exp_lbl}, got {got_lbl}")
        x, y, w, h = ann["bbox"]
        got_xyxy = [x, y, x + w, y + h]
        err = max(abs(a - b) for a, b in zip(got_xyxy, exp_xyxy))
        max_coord_err = max(max_coord_err, err)
        if err > tol_px:
            raise AssertionError(f"COCO coord error {err} > {tol_px} on {img_id}")

    return {"passed": True, "images": len(data.get("images", [])), "boxes": len(anns), "max_coord_error_px": round(max_coord_err, 5)}
