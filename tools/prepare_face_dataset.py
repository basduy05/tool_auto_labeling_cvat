#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Prepare Face Landmark Dataset for YOLO11 Pose Fine-Tuning.
Convert CVAT exports (XML 1.1 or JSON) into YOLO Pose dataset structure:
  dataset/
    images/train/, images/val/
    labels/train/, labels/val/
    data.yaml

Usage:
    python tools/prepare_face_dataset.py --input cvat_export.xml --images-dir ./raw_images --output ./face_dataset
"""

import os
import sys
import json
import shutil
import random
import argparse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Tuple, Any

# Định nghĩa thứ tự 7 thành phần giải phẫu khuôn mặt DMS
ANATOMICAL_PARTS = [
    ('songmui', 6),
    ('longmaytrai', 5),
    ('longmayphai', 5),
    ('mattrai', 16),
    ('matphai', 16),
    ('moingoai', 21),
    ('moitrong', 21),
]

TOTAL_KEYPOINTS = sum(count for _, count in ANATOMICAL_PARTS) # 90 keypoints


def parse_cvat_xml(xml_path: str) -> Dict[str, Dict[str, Any]]:
    """Đọc tệp CVAT XML 1.1 và trích xuất annotations theo từng ảnh."""
    tree = ET.parse(xml_path)
    root = tree.getroot()

    images_data = {}

    for image_el in root.findall('image'):
        file_name = image_el.get('name')
        width = float(image_el.get('width', 1.0))
        height = float(image_el.get('height', 1.0))

        # Gom các nhãn theo từng khuôn mặt
        face_boxes = []
        skeletons = []
        polylines = []

        for box_el in image_el.findall('box'):
            label = box_el.get('label', '').lower()
            if 'face' in label or label in ['driver', 'person']:
                xtl = float(box_el.get('xtl', 0))
                ytl = float(box_el.get('ytl', 0))
                xbr = float(box_el.get('xbr', 0))
                ybr = float(box_el.get('ybr', 0))
                face_boxes.append([xtl, ytl, xbr, ybr])

        for skel_el in image_el.findall('skeleton'):
            label = skel_el.get('label', '').lower()
            elements = []
            for pt_el in skel_el.findall('points'):
                pt_label = pt_el.get('label', '').lower()
                pts_str = pt_el.get('points', '')
                outside = pt_el.get('outside', '0') == '1'
                if pts_str and not outside:
                    coords = [float(c) for c in pts_str.replace(';', ',').split(',') if c.strip()]
                    elements.append({'label': pt_label, 'coords': coords})
            skeletons.append({'label': label, 'elements': elements})

        for poly_el in image_el.findall('polyline') + image_el.findall('points'):
            label = poly_el.get('label', '').lower()
            pts_str = poly_el.get('points', '')
            if pts_str:
                pairs = []
                for pair in pts_str.split(';'):
                    if ',' in pair:
                        x, y = pair.split(',')
                        pairs.extend([float(x), float(y)])
                polylines.append({'label': label, 'points': pairs})

        images_data[file_name] = {
            'width': width,
            'height': height,
            'boxes': face_boxes,
            'skeletons': skeletons,
            'polylines': polylines
        }

    return images_data


def parse_cvat_json(json_path: str) -> Dict[str, Dict[str, Any]]:
    """Đọc tệp CVAT JSON export và trích xuất annotations."""
    with open(json_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    images_data = {}
    shapes = data.get('shapes', [])
    for s in shapes:
        frame = s.get('frame', 0)
        file_name = f"frame_{frame:06d}.jpg"
        if file_name not in images_data:
            images_data[file_name] = {
                'width': 1920,
                'height': 1080,
                'boxes': [],
                'skeletons': [],
                'polylines': []
            }
        label = (s.get('label') or '').lower()
        stype = s.get('type')
        if stype == 'skeleton':
            images_data[file_name]['skeletons'].append(s)
        elif stype in ['polyline', 'polygon', 'points']:
            images_data[file_name]['polylines'].append(s)
        elif stype == 'rectangle':
            pts = s.get('points', [])
            if len(pts) >= 4:
                images_data[file_name]['boxes'].append(pts[:4])

    return images_data


def convert_to_yolo_pose(img_info: Dict[str, Any]) -> List[str]:
    """Chuyển đổi các hình vẽ thành dòng nhãn YOLO Pose."""
    w = max(1.0, img_info['width'])
    h = max(1.0, img_info['height'])
    lines = []

    # Gom tất cả toạ độ landmarks cho khuôn mặt
    all_kpts = []
    
    # 1. Từ Skeletons
    for skel in img_info.get('skeletons', []):
        elements = skel.get('elements', [])
        for el in elements:
            coords = el.get('coords') or el.get('points') or []
            if len(coords) >= 2:
                all_kpts.append((coords[0], coords[1]))

    # 2. Từ Polylines
    for poly in img_info.get('polylines', []):
        pts = poly.get('points', [])
        for i in range(0, len(pts), 2):
            if i + 1 < len(pts):
                all_kpts.append((pts[i], pts[i+1]))

    if not all_kpts and not img_info.get('boxes'):
        return []

    # Xác định Bounding Box khuôn mặt
    if img_info.get('boxes'):
        box = img_info['boxes'][0]
        x1, y1, x2, y2 = box[0], box[1], box[2], box[3]
    elif all_kpts:
        xs = [p[0] for p in all_kpts]
        ys = [p[1] for p in all_kpts]
        pad_x = (max(xs) - min(xs)) * 0.15
        pad_y = (max(ys) - min(ys)) * 0.15
        x1 = max(0.0, min(xs) - pad_x)
        y1 = max(0.0, min(ys) - pad_y)
        x2 = min(w, max(xs) + pad_x)
        y2 = min(h, max(ys) + pad_y)
    else:
        return []

    # Chuyển BBox sang normalized YOLO (center_x, center_y, width, height)
    bw = max(1.0, x2 - x1)
    bh = max(1.0, y2 - y1)
    cx = (x1 + x2) / 2.0 / w
    cy = (y1 + y2) / 2.0 / h
    norm_w = bw / w
    norm_h = bh / h

    # Chuẩn hoá keypoints (px, py, visibility)
    # Visibility: 2 = visible & labeled, 1 = occluded, 0 = outside/absent
    kpt_tokens = []
    for kpt in all_kpts:
        kx = min(1.0, max(0.0, kpt[0] / w))
        ky = min(1.0, max(0.0, kpt[1] / h))
        v = 2
        kpt_tokens.extend([f"{kx:.6f}", f"{ky:.6f}", str(v)])

    line = f"0 {cx:.6f} {cy:.6f} {norm_w:.6f} {norm_h:.6f} " + " ".join(kpt_tokens)
    lines.append(line)
    return lines


def main():
    parser = argparse.ArgumentParser(description="Chuyển đổi dữ liệu CVAT sang định dạng YOLO Pose để huấn luyện.")
    parser.add_argument("--input", required=True, help="Đường dẫn file annotations.xml hoặc annotations.json từ CVAT")
    parser.add_argument("--images-dir", required=True, help="Thư mục chứa ảnh gốc đã tải từ CVAT")
    parser.add_argument("--output", default="./dataset_face_dms", help="Thư mục xuất dữ liệu huấn luyện")
    parser.add_argument("--split-ratio", type=float, default=0.8, help="Tỷ lệ tập Train (mặc định 0.8)")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")

    args = parser.parse_args()

    input_path = Path(args.input)
    images_dir = Path(args.images_dir)
    output_dir = Path(args.output)

    if not input_path.exists():
        print(f"[LỖI] Tệp annotations '{input_path}' không tồn tại!", file=sys.stderr)
        sys.exit(1)

    print(f"[*] Đang phân tích cú pháp dữ liệu từ {input_path}...")
    if input_path.suffix.lower() == '.xml':
        data = parse_cvat_xml(str(input_path))
    else:
        data = parse_cvat_json(str(input_path))

    print(f"[*] Tổng số ảnh có nhãn trong tệp: {len(data)}")

    # Tạo cấu trúc thư mục
    train_img_dir = output_dir / "images" / "train"
    val_img_dir = output_dir / "images" / "val"
    train_lbl_dir = output_dir / "labels" / "train"
    val_lbl_dir = output_dir / "labels" / "val"

    for d in [train_img_dir, val_img_dir, train_lbl_dir, val_lbl_dir]:
        d.mkdir(parents=True, exist_ok=True)

    items = list(data.items())
    random.seed(args.seed)
    random.shuffle(items)

    split_idx = int(len(items) * args.split_ratio)
    train_items = items[:split_idx]
    val_items = items[split_idx:]

    print(f"[*] Phân chia tập dữ liệu: {len(train_items)} Train | {len(val_items)} Val")

    def process_split(split_items, img_target_dir, lbl_target_dir):
        saved_count = 0
        for fname, info in split_items:
            yolo_lines = convert_to_yolo_pose(info)
            if not yolo_lines:
                continue

            # Sao chép ảnh nếu tồn tại
            src_img = images_dir / fname
            if not src_img.exists():
                src_img = images_dir / Path(fname).name
            if src_img.exists():
                shutil.copy(src_img, img_target_dir / Path(fname).name)

            # Ghi tệp nhãn .txt
            lbl_file = lbl_target_dir / f"{Path(fname).stem}.txt"
            with open(lbl_file, 'w', encoding='utf-8') as lf:
                lf.write("\n".join(yolo_lines) + "\n")
            saved_count += 1
        return saved_count

    n_train = process_split(train_items, train_img_dir, train_lbl_dir)
    n_val = process_split(val_items, val_img_dir, val_lbl_dir)

    # Ghi tệp cấu hình data.yaml
    yaml_content = f"""# Cấu hình huấn luyện mô hình YOLO11-Face Pose cho DMS
path: {output_dir.resolve().as_posix()}
train: images/train
val: images/val

# Số lượng và tên các lớp đối tượng
names:
  0: face

# Cấu hình Keypoints (90 điểm giải phẫu: sống mũi, lông mày, mắt, môi)
kpt_shape: [90, 3] # [số điểm, (x, y, visibility)]
flip_idx: [] # Thứ tự hoán đổi khi data augmentation flip ngang
"""

    yaml_file = output_dir / "data.yaml"
    with open(yaml_file, 'w', encoding='utf-8') as yf:
        yf.write(yaml_content)

    print(f"\n[THÀNH CÔNG] Đã chuẩn bị xong bộ dữ liệu:")
    print(f"  - Train: {n_train} ảnh & nhãn tại {train_img_dir}")
    print(f"  - Val:   {n_val} ảnh & nhãn tại {val_img_dir}")
    print(f"  - Config YAML: {yaml_file}")
    print(f"\nBước tiếp theo: Chạy lệnh sau để huấn luyện:")
    print(f"  python tools/train_face_model.py --data {yaml_file.resolve().as_posix()} --epochs 100")


if __name__ == '__main__':
    main()
