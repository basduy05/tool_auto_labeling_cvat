#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fine-tune YOLO11-Face Pose on custom DMS Driver In-Cabin Dataset.
Supports exporting directly to ONNX for seamless integration into AutoCVAT.

Usage:
    python tools/train_face_model.py --data ./dataset_face_dms/data.yaml --epochs 100 --export-onnx
"""

import os
import sys
import argparse
import shutil
from pathlib import Path


def check_environment():
    """Kiểm tra môi trường thư viện Ultralytics & PyTorch."""
    try:
        import torch
        print(f"[*] PyTorch Version: {torch.__version__}")
        if torch.cuda.is_available():
            print(f"[*] GPU khả dụng: {torch.cuda.get_device_name(0)}")
            print(f"[*] CUDA Capability: {torch.cuda.get_device_capability(0)}")
            return '0'
        else:
            print("[CẢNH BÁO] Không tìm thấy GPU CUDA! Huấn luyện trên CPU sẽ chậm hơn.")
            return 'cpu'
    except ImportError:
        print("[LỖI] PyTorch chưa được cài đặt!", file=sys.stderr)
        print("  Cài đặt: pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121", file=sys.stderr)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Huấn luyện mô hình YOLO11-Face Pose cho bài toán DMS Tài Xế.")
    parser.add_argument("--data", required=True, help="Đường dẫn đến tệp cấu hình data.yaml")
    parser.add_argument("--model", default="yolo11n-pose.pt", help="Trọng số khởi tạo (yolo11n-pose.pt / yolo11s-pose.pt)")
    parser.add_argument("--epochs", type=int, default=100, help="Số epoch huấn luyện (mặc định 100)")
    parser.add_argument("--imgsz", type=int, default=640, help="Kích thước ảnh đầu vào (mặc định 640)")
    parser.add_argument("--batch", type=int, default=16, help="Kích thước batch (mặc định 16)")
    parser.add_argument("--device", default=None, help="Thiết bị tính toán ('0', 'cpu', ...)")
    parser.add_argument("--workers", type=int, default=4, help="Số worker nạp dữ liệu")
    parser.add_argument("--export-onnx", action="store_true", default=True, help="Tự động xuất sang ONNX sau khi train")
    parser.add_argument("--output-onnx", default="weights/yolo11_face_dms.onnx", help="Đường dẫn lưu file ONNX đầu ra")

    args = parser.parse_args()

    default_device = check_environment()
    device = args.device if args.device is not None else default_device

    try:
        from ultralytics import YOLO
    except ImportError:
        print("[LỖI] Thư viện 'ultralytics' chưa được cài đặt!", file=sys.stderr)
        print("  Vui lòng cài đặt: pip install ultralytics", file=sys.stderr)
        sys.exit(1)

    data_path = Path(args.data)
    if not data_path.exists():
        print(f"[LỖI] Tệp cấu hình '{data_path}' không tồn tại!", file=sys.stderr)
        sys.exit(1)

    print(f"\n{'='*70}")
    print(f"KHỞI ĐỘNG HUẤN LUYỆN YOLO11-FACE POSE CHO IN-CABIN DMS")
    print(f"{'='*70}")
    print(f"  - Model Base:  {args.model}")
    print(f"  - Data Config: {data_path.resolve()}")
    print(f"  - Epochs:      {args.epochs}")
    print(f"  - Image Size:  {args.imgsz}")
    print(f"  - Batch Size:  {args.batch}")
    print(f"  - Device:      {device}")
    print(f"{'='*70}\n")

    # Tải mô hình YOLO11 Pose
    model = YOLO(args.model)

    # Cấu hình hyperparameters tối ưu cho Keypoints mặt tài xế:
    # Tăng trọng số pose loss để tập trung độ chuẩn xác tọa độ điểm giải phẫu
    results = model.train(
        data=str(data_path.resolve()),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=device,
        workers=args.workers,
        pose=12.0,      # Trọng số lỗi Keypoint (pose loss gain)
        kobj=2.0,       # Trọng số objectness của Keypoint
        box=7.5,        # Bounding box loss gain
        cls=0.5,        # Class classification gain
        lr0=0.01,       # Learning rate ban đầu
        lrf=0.01,       # Final learning rate factor
        warmup_epochs=3,
        plots=True,
        save=True,
        name='yolo11_face_dms'
    )

    print("\n[THÀNH CÔNG] Huấn luyện hoàn tất!")
    best_weights = Path(model.trainer.save_dir) / "weights" / "best.pt"
    print(f"  - Trọng số tốt nhất đã lưu tại: {best_weights}")

    # Đánh giá trên tập Validation
    print("\n[*] Đang đánh giá chất lượng mô hình trên tập validation...")
    val_results = model.val(data=str(data_path.resolve()), imgsz=args.imgsz, device=device)
    print(f"  - mAP50 (Box):      {val_results.box.map50:.4f}")
    print(f"  - mAP50-95 (Box):   {val_results.box.map:.4f}")
    print(f"  - mAP50 (Pose):     {val_results.pose.map50:.4f}")
    print(f"  - mAP50-95 (Pose):  {val_results.pose.map:.4f}")

    # Xuất sang định dạng ONNX
    if args.export_onnx:
        print("\n[*] Đang chuyển đổi sang định dạng ONNX để tích hợp AutoCVAT...")
        onnx_path = model.export(format="onnx", imgsz=args.imgsz, dynamic=False, opset=12)
        print(f"  - File ONNX gốc: {onnx_path}")

        out_path = Path(args.output_onnx)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(onnx_path, out_path)
        print(f"  - Đã xuất bản sao đến: {out_path.resolve()}")
        print(f"\n[HOÀN TẤT] Bạn đã có thể nạp file '{out_path}' vào AutoCVAT Server!")


if __name__ == '__main__':
    main()
