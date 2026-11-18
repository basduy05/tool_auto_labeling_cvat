#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Train YOLO11 Pose on real empirical data from VINAI Lab Day 4.
Extracts annotations from student CVAT exports, builds YOLO Pose dataset,
fine-tunes yolo11n-pose.pt, evaluates validation metrics, and exports weights.
"""

import os
import sys
import json
import shutil
import zipfile
from pathlib import Path
from ultralytics import YOLO

WORKSPACE = Path(__file__).resolve().parent.parent
LAB_EXPORTS = Path(r"C:\Users\basduy05\Downloads\VINAI\lab\lab-day4\K5-L2-NguyenBaDuy-2A202603192-KeypointPose-Student\src\exports")
LAB_IMAGES = Path(r"C:\Users\basduy05\Downloads\VINAI\lab\lab-day4\K5-L2-NguyenBaDuy-2A202603192-KeypointPose-Student\src\lab\images")
DATASET_DIR = WORKSPACE / "dataset_empirical_pose"


def prepare_dataset():
    """Extract and convert COCO Keypoint format to YOLO Pose format."""
    print("[*] Chuẩn bị dữ liệu thực nghiệm từ CVAT exports...")
    
    train_img_dir = DATASET_DIR / "images" / "train"
    val_img_dir = DATASET_DIR / "images" / "val"
    train_lbl_dir = DATASET_DIR / "labels" / "train"
    val_lbl_dir = DATASET_DIR / "labels" / "val"
    
    for d in [train_img_dir, val_img_dir, train_lbl_dir, val_lbl_dir]:
        d.mkdir(parents=True, exist_ok=True)
        
    zips = [
        ("NguyenBaDuy_persons.zip", "train"),
        ("NguyenBaDuy_bonus_persons.zip", "val")
    ]
    
    total_imgs = 0
    total_anns = 0
    
    for zip_name, split in zips:
        zip_path = LAB_EXPORTS / zip_name
        if not zip_path.exists():
            print(f"[CẢNH BÁO] Không tìm thấy file {zip_path}")
            continue
            
        with zipfile.ZipFile(zip_path, 'r') as z:
            ann_file = [f for f in z.namelist() if f.endswith('.json')][0]
            coco_data = json.loads(z.read(ann_file))
            
        target_img_dir = train_img_dir if split == "train" else val_img_dir
        target_lbl_dir = train_lbl_dir if split == "train" else val_lbl_dir
        
        # Build map: image_id -> list of annotations
        img_map = {im['id']: im for im in coco_data['images']}
        ann_map = {}
        for a in coco_data['annotations']:
            ann_map.setdefault(a['image_id'], []).append(a)
            
        for img_id, im_info in img_map.items():
            fname = im_info['file_name']
            src_img = LAB_IMAGES / fname
            if not src_img.exists():
                continue
                
            # Copy image
            shutil.copy(src_img, target_img_dir / fname)
            
            # Convert annotations to YOLO Pose
            w = float(im_info['width'])
            h = float(im_info['height'])
            
            yolo_lines = []
            for ann in ann_map.get(img_id, []):
                bbox = ann['bbox'] # [x, y, w, h]
                cx = (bbox[0] + bbox[2] / 2.0) / w
                cy = (bbox[1] + bbox[3] / 2.0) / h
                norm_w = bbox[2] / w
                norm_h = bbox[3] / h
                
                kpts = ann.get('keypoints', []) # [x1, y1, v1, x2, y2, v2, ...]
                kpt_tokens = []
                for i in range(0, len(kpts), 3):
                    kx = min(1.0, max(0.0, kpts[i] / w))
                    ky = min(1.0, max(0.0, kpts[i+1] / h))
                    v = int(kpts[i+2])
                    kpt_tokens.extend([f"{kx:.6f}", f"{ky:.6f}", str(v)])
                    
                line = f"0 {cx:.6f} {cy:.6f} {norm_w:.6f} {norm_h:.6f} " + " ".join(kpt_tokens)
                yolo_lines.append(line)
                total_anns += 1
                
            lbl_file = target_lbl_dir / f"{Path(fname).stem}.txt"
            with open(lbl_file, 'w', encoding='utf-8') as lf:
                lf.write("\n".join(yolo_lines) + "\n")
            total_imgs += 1

    # Write data.yaml
    yaml_content = f"""# Cấu hình huấn luyện YOLO11 Pose thực nghiệm
path: {DATASET_DIR.resolve().as_posix()}
train: images/train
val: images/val

names:
  0: person

kpt_shape: [17, 3]
flip_idx: [0, 2, 1, 4, 3, 6, 5, 8, 7, 10, 9, 12, 11, 14, 13, 16, 15]
"""
    yaml_file = DATASET_DIR / "data.yaml"
    with open(yaml_file, 'w', encoding='utf-8') as yf:
        yf.write(yaml_content)
        
    print(f"[*] Đã chuẩn bị {total_imgs} ảnh, {total_anns} annotations tại {DATASET_DIR}")
    return yaml_file


def train_and_evaluate(yaml_path: Path):
    """Fine-tune yolo11n-pose.pt and evaluate on validation set."""
    base_model_path = WORKSPACE / "weights" / "yolo11n-pose.pt"
    if not base_model_path.exists():
        base_model_path = "yolo11n-pose.pt"
        
    print(f"\n{'='*70}")
    print(f"BẮT ĐẦU HUẤN LUYỆN THẬT (FINE-TUNING) TRÊN CPU")
    print(f"{'='*70}")
    print(f"Base model: {base_model_path}")
    print(f"Data config: {yaml_path}")
    
    model = YOLO(str(base_model_path))
    
    # Train 5 epochs on CPU for empirical verification
    results = model.train(
        data=str(yaml_path.resolve()),
        epochs=5,
        imgsz=384,
        batch=4,
        device='cpu',
        workers=0,
        pose=12.0,
        kobj=2.0,
        box=7.5,
        cls=0.5,
        lr0=0.01,
        lrf=0.01,
        plots=True,
        save=True,
        name='yolo11_pose_empirical'
    )
    
    print("\n[*] Đánh giá kết quả trên tập validation...")
    val_res = model.val(data=str(yaml_path.resolve()), imgsz=384, device='cpu')
    
    box_map50 = getattr(val_res.box, 'map50', 0.0)
    box_map = getattr(val_res.box, 'map', 0.0)
    pose_map50 = getattr(val_res.pose, 'map50', 0.0)
    pose_map = getattr(val_res.pose, 'map', 0.0)
    
    print(f"\n{'='*70}")
    print(f"KẾT QUẢ ĐÁNH GIÁ THỰC NGHIỆM:")
    print(f"{'='*70}")
    print(f"  - mAP50 (Box):      {box_map50:.4f}")
    print(f"  - mAP50-95 (Box):   {box_map:.4f}")
    print(f"  - mAP50 (Pose):     {pose_map50:.4f}")
    print(f"  - mAP50-95 (Pose):  {pose_map:.4f}")
    print(f"{'='*70}\n")
    
    # Save best weights
    best_pt = Path(model.trainer.save_dir) / "weights" / "best.pt"
    out_pt = WORKSPACE / "weights" / "yolo11_face_dms.pt"
    if best_pt.exists():
        shutil.copy(best_pt, out_pt)
        print(f"[THÀNH CÔNG] Đã lưu trọng số best.pt vào {out_pt}")
    else:
        last_pt = Path(model.trainer.save_dir) / "weights" / "last.pt"
        if last_pt.exists():
            shutil.copy(last_pt, out_pt)
            print(f"[THÀNH CÔNG] Đã lưu trọng số last.pt vào {out_pt}")
            
    # Export to ONNX
    print("[*] Đang xuất sang định dạng ONNX...")
    try:
        onnx_file = model.export(format="onnx", imgsz=384, dynamic=False, opset=12)
        out_onnx = WORKSPACE / "weights" / "yolo11_face_dms.onnx"
        shutil.copy(onnx_file, out_onnx)
        print(f"[THÀNH CÔNG] Đã xuất ONNX vào {out_onnx}")
    except Exception as e:
        print(f"[CẢNH BÁO] Lỗi xuất ONNX: {e}")
        
    return {
        "box_map50": box_map50,
        "box_map": box_map,
        "pose_map50": pose_map50,
        "pose_map": pose_map
    }


if __name__ == '__main__':
    yaml_p = prepare_dataset()
    res = train_and_evaluate(yaml_p)
    print("\n[HOÀN TẤT HUẤN LUYỆN THỰC NGHIỆM]")
