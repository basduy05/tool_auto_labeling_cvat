import os
import sys
import glob
import logging
import subprocess
import time
import json
import base64
import argparse
from collections import Counter
import hashlib
import re
import unicodedata
import uuid
from typing import Optional, List, Dict, Any, Tuple
from pathlib import Path
from threading import Lock

import cv2
import numpy as np
import torch
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse, HTMLResponse, Response
from starlette.concurrency import run_in_threadpool
import uvicorn
from ultralytics import SAM, YOLO
from nodes.FaceCalibration import apply_face_calibration, validate_calibration
from nodes.DataContractEngine import DataContractEngine, PRESET_CONTRACTS, HAS_PANDERA
from nodes import RoadGuide, RoadScene
from detector_adapter import (
    DEFAULT_MODEL_CATALOG,
    ModelIdentityMismatchError,
    ModelWeightsNotFoundError,
    adapt_autocvat_predict_response,
    compute_file_sha256,
    extract_model_class_names,
    get_installed_model_names,
    inspect_model_catalog,
    resolve_weights,
)
from m31_core import (
    GroundTruthForbiddenError,
    build_cvat_xml,
    estimate_and_route,
    evaluate_detections,
    validate_inference_request,
)
from m31_core.cohere_explain import AuditQuestion, ExplainPassRequest, cohere_key_status, explain_audit, explain_audit_multipass, explain_audit_pass, update_cohere_key
from m31_core.guards import reject_ground_truth

logger = logging.getLogger(__name__)

# Standard 80 COCO classes
COCO_CLASSES = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat", "traffic light",
    "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow",
    "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove", "skateboard", "surfboard",
    "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
    "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard", "cell phone",
    "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush"
]

COCO_NAME_TO_ID = {name.lower(): i for i, name in enumerate(COCO_CLASSES)}

# 17 COCO Pose Keypoints
COCO_KEYPOINTS = [
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle"
]

def normalize_text_key(text: str) -> str:
    """Loại bỏ dấu tiếng Việt, ký tự đặc biệt, chuyển thành chuỗi liền thường để so khớp siêu nhạy."""
    if not text:
        return ""
    nfkd = unicodedata.normalize('NFKD', str(text))
    no_accent = "".join([c for c in nfkd if not unicodedata.combining(c)])
    no_accent = no_accent.replace('đ', 'd').replace('Đ', 'd')
    return "".join([c.lower() for c in no_accent if c.isalnum()])

# Từ điển đồng nghĩa nhận diện nhãn CVAT thông minh (Hỗ trợ ADAS, Pose, Face Landmarks)
SYNONYM_GROUPS = {
    "motorcycle": ["motorcycle", "moto", "motorbike", "scooter", "may", "xemay", "xe máy"],
    "car": ["car", "oto", "ô tô", "automobile", "sedan", "suv", "xe con", "vehicle"],
    "truck": ["truck", "tai", "xe tải", "xe tai", "lorry", "camion", "container", "daukeo"],
    "bus": ["bus", "buyt", "xe buýt", "xe buyt", "coach", "xe khach", "xe khách", "minibus", "xe do", "xe đò", "transit"],
    "van": ["van", "minivan", "xe van", "xe_van", "ban tai", "bán tải", "pickup", "mpv", "tai nho", "tải nhỏ"],
    "bicycle": ["bicycle", "dap", "xe đạp", "xe dap", "bike", "cycle"],
    "cyclo": ["cyclo", "xich lo", "xích lô", "rickshaw", "pedicab", "xe loi", "xe lôi", "ba gac dap", "ba gác đạp"],
    "three_wheeler": ["three_wheeler", "three-wheeler", "three wheeler", "threewheeler", "tut_kuk", "tut-kuk", "tut kuk", "tuk_tuk", "tuk-tuk", "tuk tuk", "tuktuk", "xe lam", "ba gac", "ba gác", "xe ba gac", "xe ba gác", "auto rickshaw", "autorickshaw", "tricycle", "xe 3 banh", "xe ba bánh", "3_wheeler"],
    "tut_kuk": ["tut_kuk", "tut-kuk", "tut kuk", "tuk_tuk", "tuk-tuk", "tuk tuk", "tuktuk", "xe lam", "ba gac", "ba gác", "xe ba gac", "xe ba gác", "auto rickshaw", "autorickshaw", "tricycle", "xe 3 banh", "xe ba bánh", "three_wheeler"],
    "person": ["person", "nguoi", "người", "pedestrian", "rider"],
    "person_vf17": ["person_vf17", "personvf17", "person17", "pose17", "skeleton17", "vf17", "skeletonperson", "personskeleton", "nguoipose", "driverpose", "pedestrianpose"],
    "face": ["face", "head", "khuonmat", "mat", "khuon mat", "dau", "guongmat"],
    "longmaytrai": ["longmaytrai", "long_may_trai", "long may trai", "lông mày trái", "lefteyebrow", "eyebrowleft", "chanmaytrai", "left_eyebrow"],
    "longmayphai": ["longmayphai", "long_may_phai", "long may phai", "lông mày phải", "righteyebrow", "eyebrowright", "chanmayphai", "right_eyebrow"],
    "songmui": ["songmui", "song_mui", "song mui", "sống mũi", "nosebridge", "bridgenose", "nose_bridge", "chopsongmui", "mui"],
    "mattrai": ["mattrai", "mat_trai", "mat trai", "mắt trái", "lefteye", "eyeleft", "left_eye", "vienmattrai"],
    "matphai": ["matphai", "mat_phai", "mat phai", "mắt phải", "righteye", "eyeright", "right_eye", "vienmatphai"],
    "moingoai": ["moingoai", "moi_ngoai", "moi ngoai", "môi ngoài", "outerlip", "outerlips", "lipouter", "outer_lip", "vienmoingoai"],
    "moitrong": ["moitrong", "moi_trong", "moi trong", "môi trong", "innerlip", "innerlips", "lipinner", "inner_lip", "longmoi", "vienmoitrong"]
}

FACE_PART_NAMES = ("longmaytrai", "longmayphai", "songmui", "mattrai", "matphai", "moingoai", "moitrong", "face")


def resolve_face_labels(name_to_cvat_id: Dict[str, int]) -> Dict[str, int]:
    matched = {}
    for part_key in FACE_PART_NAMES:
        aliases = {normalize_text_key(name) for name in SYNONYM_GROUPS[part_key]}
        for label_name, label_id in name_to_cvat_id.items():
            if normalize_text_key(label_name) in aliases:
                matched[part_key] = label_id
                break
    return matched


def box_iou(first, second) -> float:
    intersection = max(0.0, min(first[2], second[2]) - max(first[0], second[0])) * max(0.0, min(first[3], second[3]) - max(first[1], second[1]))
    first_area = max(0.0, first[2] - first[0]) * max(0.0, first[3] - first[1])
    second_area = max(0.0, second[2] - second[0]) * max(0.0, second[3] - second[1])
    union = first_area + second_area - intersection
    return intersection / union if union > 0 else 0.0


def overlapping_regions(width: int, height: int) -> List[tuple]:
    """Four overlapping views, in original-image coordinates for dense/small face search."""
    if max(width, height) < 640 or min(width, height) < 320:
        return []
    tile_w, tile_h = int(width * 0.65), int(height * 0.65)
    return [(x, y, x + tile_w, y + tile_h)
            for y in (0, height - tile_h) for x in (0, width - tile_w)]

def resolve_cvat_label_id(detected_name: str, cls_id: int, parsed_mapping: Dict[int, int], name_to_cvat_id: Dict[str, int], is_coco: bool = True) -> Optional[int]:
    """Phân giải chính xác nhãn CVAT theo tên đối tượng, từ điển ngữ nghĩa thông minh và chuẩn hóa tiếng Việt."""
    d = detected_name.lower().strip()
    norm_detected = normalize_text_key(d)
    
    if name_to_cvat_id and norm_detected:
        # 1. Khớp trực tiếp tên hoặc chuẩn hóa không dấu
        for target_name, cid in name_to_cvat_id.items():
            t = target_name.lower().strip()
            norm_target = normalize_text_key(t)
            if d == t or norm_detected == norm_target:
                return cid

        # 2. Khớp chuỗi con hai chiều chuẩn hóa
        for target_name, cid in name_to_cvat_id.items():
            norm_target = normalize_text_key(target_name)
            if norm_detected and norm_target:
                if norm_detected in norm_target or norm_target in norm_detected:
                    return cid

        # 3. Khớp qua từ điển đồng nghĩa thông minh
        for group_key, aliases in SYNONYM_GROUPS.items():
            norm_aliases = [normalize_text_key(a) for a in aliases]
            norm_group = normalize_text_key(group_key)
            is_match_detected = (norm_detected == norm_group) or any(a == norm_detected or a in norm_detected or norm_detected in a for a in norm_aliases)
            
            if is_match_detected:
                for target_name, cid in name_to_cvat_id.items():
                    norm_target = normalize_text_key(target_name)
                    if (norm_target == norm_group) or any(a == norm_target or a in norm_target or norm_target in a for a in norm_aliases):
                        return cid

        # 4. Fallback các cặp phương tiện tương đồng
        has_bicycle_label = any(any(normalize_text_key(a) in normalize_text_key(k) for a in SYNONYM_GROUPS["bicycle"]) for k in name_to_cvat_id)
        if not has_bicycle_label and norm_detected in ("bicycle", "bike", "dap", "xedap"):
            for target_name, cid in name_to_cvat_id.items():
                if any(normalize_text_key(a) in normalize_text_key(target_name) for a in SYNONYM_GROUPS["cyclo"]):
                    return cid

        has_moto_label = any(any(normalize_text_key(a) in normalize_text_key(k) for a in SYNONYM_GROUPS["motorcycle"]) for k in name_to_cvat_id)
        if not has_moto_label and norm_detected in ("motorcycle", "moto", "xemay"):
            for target_name, cid in name_to_cvat_id.items():
                if any(normalize_text_key(a) in normalize_text_key(target_name) for a in SYNONYM_GROUPS["tut_kuk"]):
                    return cid

        has_van_label = any(any(normalize_text_key(a) in normalize_text_key(k) for a in SYNONYM_GROUPS["van"]) for k in name_to_cvat_id)
        if not has_van_label and norm_detected in ("van", "minivan", "pickup", "bantai"):
            for target_name, cid in name_to_cvat_id.items():
                if any(normalize_text_key(a) in normalize_text_key(target_name) for a in SYNONYM_GROUPS["truck"]) or any(normalize_text_key(a) in normalize_text_key(target_name) for a in SYNONYM_GROUPS["car"]):
                    return cid

        has_truck_label = any(any(normalize_text_key(a) in normalize_text_key(k) for a in SYNONYM_GROUPS["truck"]) for k in name_to_cvat_id)
        if not has_truck_label and norm_detected in ("truck", "lorry", "xetai"):
            for target_name, cid in name_to_cvat_id.items():
                if any(normalize_text_key(a) in normalize_text_key(target_name) for a in SYNONYM_GROUPS["van"]):
                    return cid

        return None

    if is_coco and cls_id in parsed_mapping:
        return parsed_mapping[cls_id]

    if not name_to_cvat_id and not parsed_mapping:
        return cls_id + 1

    return None

# Model capability registry & benchmark profiles
MODEL_PROFILES = {
    "mediapipe-face": {
        "title": "MediaPipe Face Landmarker (7 vùng khuôn mặt)",
        "task": "face",
        "speed": "Cực nhanh (~10-15ms)",
        "accuracy": "Rất cao (468 landmarks + Calibration)",
        "strength": "Nhận diện 7 vùng giải phẫu khuôn mặt chi tiết, có hiệu chỉnh mốc toạ độ theo trục mắt.",
        "badge": "Face Landmarker",
        "classes": list(FACE_PART_NAMES),
        "keywords": ["face", "landmark", "mesh", "mat", "longmay", "mui", "moi"]
    },
    "vinai_vehicle_best.pt": {
        "title": "Xe cộ Việt Nam (VinAI Custom Model)",
        "task": "detect",
        "speed": "Rất nhanh (~25ms)",
        "accuracy": "98% (Xe cộ VN)",
        "strength": "Tối ưu hóa đặc thù cho xe hơi, xe tải, xe buýt và xe van đường phố Việt Nam.",
        "badge": "Chuyên sâu xe cộ VN",
        "classes": ["car", "truck", "bus", "van"],
        "keywords": ["car", "truck", "bus", "van", "oto", "xe"]
    },
    "yolo11m.pt": {
        "title": "YOLO11 Medium (Toàn diện - Bắt xe máy & vật thể xa)",
        "task": "detect",
        "speed": "Trung bình (~50ms)",
        "accuracy": "Rất cao (mAP 51.5)",
        "strength": "Bắt trọn xe máy, xe đạp, người đi bộ và đối tượng nhỏ ở hậu cảnh xa trong ảnh đông đúc.",
        "badge": "Khuyên dùng cho BBox",
        "classes": COCO_CLASSES,
        "keywords": ["motorcycle", "person", "bicycle", "all"]
    },
    "yolo11s.pt": {
        "title": "YOLO11 Small (Cân bằng tốc độ & độ chuẩn)",
        "task": "detect",
        "speed": "Nhanh (~30ms)",
        "accuracy": "Cao (mAP 47.0)",
        "strength": "Cân bằng tối ưu giữa tốc độ và độ chuẩn xác, phù hợp máy tầm trung.",
        "badge": "Cân bằng",
        "classes": COCO_CLASSES,
        "keywords": ["general", "cpu"]
    },
    "yolo11n.pt": {
        "title": "YOLO11 Nano (Siêu nhẹ - Tiết kiệm RAM)",
        "task": "detect",
        "speed": "Cực nhanh (~15ms)",
        "accuracy": "Khá (mAP 39.5)",
        "strength": "Phù hợp máy CPU không có GPU rời, đáp ứng thời gian thực cực nhanh.",
        "badge": "Tiết kiệm phần cứng",
        "classes": COCO_CLASSES,
        "keywords": ["fast", "cpu"]
    },
    "yolo11_face_dms.pt": {
        "title": "YOLO11 Face DMS (Fine-tuned In-Cabin Pose)",
        "task": "pose",
        "speed": "Cực nhanh (~30ms CPU)",
        "accuracy": "mAP50 64.9% (Thực nghiệm DMS)",
        "strength": "Mô hình được huấn luyện thực tế trên tập dữ liệu cabin tài xế in-cabin, bắt chuẩn xác tư thế và khuôn mặt khi cúi đầu hoặc đeo khẩu trang.",
        "badge": "Fine-tuned DMS",
        "classes": ["person", "face"],
        "keywords": ["face", "pose", "skeleton", "dms", "driver", "in-cabin"]
    },
    "yolo11n-pose.pt": {
        "title": "YOLO11 Nano Pose (Skeleton & Khớp người)",
        "task": "pose",
        "speed": "Rất nhanh (~20ms)",
        "accuracy": "Cao (Pose mAP 50.5)",
        "strength": "Ước lượng tư thế người, trích xuất 17 khớp xương (Skeleton) và vị trí khuôn mặt (Face).",
        "badge": "Skeleton & Face",
        "classes": ["person"],
        "keywords": ["pose", "skeleton", "keypoint", "face", "person"]
    },
    "yolo11m-pose.pt": {
        "title": "YOLO11 Medium Pose (Skeleton chuẩn xác)",
        "task": "pose",
        "speed": "Trung bình (~55ms)",
        "accuracy": "Rất cao (Pose mAP 62.0)",
        "strength": "Trích xuất khung xương và khuôn mặt người ở khoảng cách xa với độ chính xác cao.",
        "badge": "Skeleton chuẩn cao",
        "classes": ["person"],
        "keywords": ["pose", "skeleton", "keypoint", "face", "person"]
    },
    "yolov8m-seg.pt": {
        "title": "YOLOv8 Medium Seg (Phân vùng Polygon chất lượng)",
        "task": "segment",
        "speed": "Ổn định (~65ms)",
        "accuracy": "Rất cao (Mask mAP 42.6)",
        "strength": "Tạo đường viền đa giác mượt mà, chính xác theo đường cong của xe và người.",
        "badge": "Khuyên dùng cho Polygon",
        "classes": COCO_CLASSES,
        "keywords": ["segment", "polygon"]
    },
    "yolo11n-seg.pt": {
        "title": "YOLO11 Nano Seg (Phân vùng Polygon nhanh)",
        "task": "segment",
        "speed": "Rất nhanh (~25ms)",
        "accuracy": "Khá (Mask mAP 34.0)",
        "strength": "Phân vùng đa giác nhẹ nhàng, phù hợp xem trước nhanh.",
        "badge": "Polygon nhanh",
        "classes": COCO_CLASSES,
        "keywords": ["segment", "fast"]
    },
    "yolo26m.pt": {
        "title": "YOLO26m (Closed-set COCO 80 lớp - Siêu nhanh)",
        "task": "detect",
        "speed": "Cực nhanh (~18ms)",
        "accuracy": "Rất cao (mAP 52.8)",
        "strength": "Closed-set detector nhận diện nhanh 80 lớp COCO chuẩn (Lưu ý: phân loại sai các xe đặc thù như tuk-tuk thành car/truck).",
        "badge": "Closed-set COCO",
        "classes": COCO_CLASSES,
        "keywords": ["car", "truck", "motorcycle", "person", "bicycle", "coco", "closed_set"]
    },
    "yoloe-26s.pt": {
        "title": "YOLOE-26s (Open-Vocabulary Đông Nam Á)",
        "task": "detect",
        "speed": "Nhanh (~35ms)",
        "accuracy": "Chuyên biệt Đông Nam Á",
        "strength": "Open-vocabulary detector: Nhận diện theo văn bản prompt để bắt các lớp đặc thù Đông Nam Á như three_wheeler, tuk-tuk, xe_lam, xe_ba_gac.",
        "badge": "Open-Vocab Đông Nam Á",
        "classes": ["three_wheeler", "tuk_tuk", "xe_lam", "xe_ba_gac", "motorcycle", "car", "bus", "truck", "person"],
        "keywords": ["three_wheeler", "tuk_tuk", "tuktuk", "xe_lam", "xe_ba_gac", "bagac", "three-wheel", "xebabanh", "moto", "car"]
    },
    "sam2.1_b.pt": {
        "title": "SAM 2.1 Base (Promptable Pixel Segmentation)",
        "task": "segment",
        "speed": "Chuẩn xác cao (~85ms)",
        "accuracy": "Pixel Mask SOTA",
        "strength": "Promptable segmentation: Chuyển bounding box hoặc point clicks thành pixel polygon mask mượt mà với độ chuẩn xác pixel cực cao.",
        "badge": "SAM 2.1 SOTA",
        "classes": ["all", "custom", "polygon", "pixel_mask"],
        "keywords": ["sam", "segment", "polygon", "pixel", "prompt", "mask"]
    },
    "mobile_sam.pt": {
        "title": "MobileSAM (Promptable Segmentation Siêu nhẹ)",
        "task": "segment",
        "speed": "Rất nhanh (~30ms)",
        "accuracy": "Pixel Mask Cao",
        "strength": "Promptable segmentation nhẹ cho CPU & GPU tầm trung: Chuyển bounding box thành polygon mask chuẩn xác tức thì.",
        "badge": "MobileSAM Nhẹ",
        "classes": ["all", "custom", "polygon", "pixel_mask"],
        "keywords": ["sam", "mobilesam", "segment", "polygon", "pixel", "mask"]
    }
}


def reconstruct_face_from_yolo_keypoints(kpts: np.ndarray, img_shape: Tuple[int, int]) -> Dict[str, Any]:
    """Tái cấu trúc 7 thành phần giải phẫu khuôn mặt từ 5 mốc đầu của YOLO Pose khi MediaPipe bị mất dấu."""
    nose, leye, reye, lear, rear = kpts[:5]
    eye_center = (leye + reye) / 2.0
    eye_dist = max(8.0, float(np.linalg.norm(leye - reye)))
    face_dir = nose - eye_center
    face_len = max(6.0, float(np.linalg.norm(face_dir)))
    u_face = face_dir / face_len
    u_ortho = np.array([-u_face[1], u_face[0]])

    # 1. songmui: 6 điểm từ giữa 2 mắt đến chóp mũi
    songmui = []
    for t in np.linspace(0.2, 1.0, 6):
        pt = eye_center + t * face_dir
        songmui.extend([round(float(pt[0]), 1), round(float(pt[1]), 1)])

    # 2. mattrai (polygon 8 điểm quanh mắt trái)
    r_eye = max(3.0, eye_dist * 0.18)
    mattrai = []
    for ang in np.linspace(0, 2 * np.pi, 8, endpoint=False):
        pt = leye + r_eye * (np.cos(ang) * u_ortho + np.sin(ang) * 0.6 * u_face)
        mattrai.extend([round(float(pt[0]), 1), round(float(pt[1]), 1)])

    # 3. matphai (polygon 8 điểm quanh mắt phải)
    matphai = []
    for ang in np.linspace(0, 2 * np.pi, 8, endpoint=False):
        pt = reye + r_eye * (np.cos(ang) * u_ortho + np.sin(ang) * 0.6 * u_face)
        matphai.extend([round(float(pt[0]), 1), round(float(pt[1]), 1)])

    # 4. longmaytrai (5 điểm)
    brow_offset = -0.35 * face_len * u_face
    longmaytrai = []
    for t in np.linspace(-0.5, 0.5, 5):
        pt = leye + brow_offset + t * eye_dist * 0.4 * u_ortho
        longmaytrai.extend([round(float(pt[0]), 1), round(float(pt[1]), 1)])

    # 5. longmayphai (5 điểm)
    longmayphai = []
    for t in np.linspace(-0.5, 0.5, 5):
        pt = reye + brow_offset + t * eye_dist * 0.4 * u_ortho
        longmayphai.extend([round(float(pt[0]), 1), round(float(pt[1]), 1)])

    # 6. moingoai & moitrong
    mouth_center = nose + 0.6 * face_dir
    mouth_w = eye_dist * 0.55
    mouth_h = face_len * 0.25
    moingoai = []
    for ang in np.linspace(0, 2 * np.pi, 10, endpoint=False):
        pt = mouth_center + (np.cos(ang) * mouth_w * 0.5 * u_ortho + np.sin(ang) * mouth_h * 0.5 * u_face)
        moingoai.extend([round(float(pt[0]), 1), round(float(pt[1]), 1)])

    moitrong = []
    for ang in np.linspace(0, 2 * np.pi, 8, endpoint=False):
        pt = mouth_center + (np.cos(ang) * mouth_w * 0.3 * u_ortho + np.sin(ang) * mouth_h * 0.3 * u_face)
        moitrong.extend([round(float(pt[0]), 1), round(float(pt[1]), 1)])

    all_pts_flat = songmui + mattrai + matphai + longmaytrai + longmayphai + moingoai
    xs = all_pts_flat[0::2]
    ys = all_pts_flat[1::2]
    pad = eye_dist * 0.3
    box = [round(max(0.0, min(xs) - pad), 1), round(max(0.0, min(ys) - pad), 1),
           round(min(img_shape[1], max(xs) + pad), 1), round(min(img_shape[0], max(ys) + pad), 1)]

    return {
        'needs_review': False,
        'localization_disagreement_px': None,
        'box': box,
        'songmui': songmui,
        'mattrai': mattrai,
        'matphai': matphai,
        'longmaytrai': longmaytrai,
        'longmayphai': longmayphai,
        'moingoai': moingoai,
        'moitrong': moitrong,
        'reconstructed_from_pose': True
    }


class FaceLandmarkDetector:
    _instance = None

    def __init__(self):
        self.detector = None
        self.calibration = None
        calibration_path = os.path.join(os.path.dirname(__file__), 'weights', 'face_landmark_calibration.json')
        if os.path.isfile(calibration_path):
            try:
                with open(calibration_path, encoding='utf-8') as file:
                    calibration = json.load(file)
                if not validate_calibration(calibration):
                    raise ValueError('Invalid or unbounded calibration coefficients')
                self.calibration = calibration
                print('[AutoCVAT AI Server] Face landmark calibration loaded successfully!')
            except Exception as error:
                print(f'[AutoCVAT AI Server] Calibration ignored: {error}')
        self._init_detector()

    def _init_detector(self):
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import vision
            from mediapipe.tasks import python as mp_python

            base_dir = os.path.dirname(__file__)
            task_path = os.path.join(base_dir, "weights", "face_landmarker.task")
            if not os.path.exists(task_path):
                os.makedirs(os.path.dirname(task_path), exist_ok=True)
                import urllib.request
                url = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
                urllib.request.urlretrieve(url, task_path)

            base_options = mp_python.BaseOptions(model_asset_path=task_path)
            options = vision.FaceLandmarkerOptions(
                base_options=base_options,
                num_faces=10,
                min_face_detection_confidence=0.3,
                min_face_presence_confidence=0.3
            )
            self.detector = vision.FaceLandmarker.create_from_options(options)
            print("[AutoCVAT AI Server] FaceLandmarker initialized successfully!")
        except Exception as e:
            print(f"[AutoCVAT AI Server] FaceLandmarker init warning: {e}")
            self.detector = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = FaceLandmarkDetector()
        return cls._instance

    def _refine_points(self, rgb, points):
        """Check a closer face crop; retain the original if the two estimates disagree."""
        h, w = rgb.shape[:2]
        values = np.asarray(points, dtype=np.float64)
        low, high = values.min(axis=0), values.max(axis=0)
        size = float(max(high - low))
        if size < 8 or size > min(w, h) * 0.5:
            return points, False, None
        padding = int(size * 0.45)
        x0, y0 = max(0, int(low[0]) - padding), max(0, int(low[1]) - padding)
        x1, y1 = min(w, int(high[0]) + padding + 1), min(h, int(high[1]) + padding + 1)
        import mediapipe as mp
        crop = rgb[y0:y1, x0:x1].copy()
        if not crop.size:
            return points, True, None
        result = self.detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop))
        candidates = []
        for landmarks in result.face_landmarks:
            refined = np.asarray([(landmark.x * (x1 - x0) + x0, landmark.y * (y1 - y0) + y0) for landmark in landmarks])
            if refined.shape != values.shape or not np.isfinite(refined).all():
                continue
            bbox = [*refined.min(axis=0), *refined.max(axis=0)]
            overlap = box_iou([*low, *high], bbox)
            if overlap >= 0.5:
                candidates.append((overlap, refined))
        if not candidates:
            return points, True, None
        refined = max(candidates, key=lambda candidate: candidate[0])[1]
        displacement = float(np.mean(np.linalg.norm(values - refined, axis=1)))
        stable = displacement <= max(2.0, size * 0.04)
        return ((values + refined) / 2).tolist() if stable else points, not stable, round(displacement, 2)

    def extract_landmarks(self, img_bgr: np.ndarray, high_recall: bool = True, calibrate: bool = True) -> List[Dict[str, Any]]:
        """Trích xuất 7 thành phần giải phẫu khuôn mặt cho tất cả người trong ảnh."""
        if self.detector is None or img_bgr is None:
            return []

        try:
            import mediapipe as mp
            h, w = img_bgr.shape[:2]
            rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result = self.detector.detect(mp_img)
            detected_faces = [(landmarks, 0, 0, w, h) for landmarks in result.face_landmarks]

            # Fast Path / Early Exit: Nếu Tầng 1 đã nhận diện được khuôn mặt hợp lệ,
            # bỏ qua toàn bộ Haar, 4-tiling, CLAHE và YOLO Pose để tăng tốc gấp 20 lần (< 250ms)
            if not detected_faces:
                cascade = getattr(self, '_face_cascade', None)
                if cascade is None:
                    cascade_path = os.path.join(os.path.dirname(__file__), 'weights', 'haarcascade_frontalface_default.xml')
                    if os.path.exists(cascade_path):
                        cascade = cv2.CascadeClassifier(cascade_path)
                    elif hasattr(cv2, 'data') and hasattr(cv2.data, 'haarcascades'):
                        cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
                    else:
                        cascade = cv2.CascadeClassifier()
                    self._face_cascade = cascade
                if cascade is not None and not cascade.empty():
                    candidates = cascade.detectMultiScale(
                        cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY),
                        scaleFactor=1.1, minNeighbors=5, minSize=(60, 60)
                    )
                    for x, y, box_w, box_h in candidates:
                        padding = int(max(box_w, box_h) * 0.5)
                        x0, y0 = max(0, int(x) - padding), max(0, int(y) - padding)
                        x1, y1 = min(w, int(x + box_w) + padding), min(h, int(y + box_h) + padding)
                        crop = rgb[y0:y1, x0:x1].copy()
                        if not crop.size:
                            continue
                        crop_result = self.detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop))
                        detected_faces.extend((landmarks, x0, y0, x1 - x0, y1 - y0) for landmarks in crop_result.face_landmarks)

            if not detected_faces:
                gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
                if float(gray.mean()) < 65 or float(gray.std()) < 30:
                    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
                    lab[:, :, 0] = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(lab[:, :, 0])
                    enhanced = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
                    enhanced_result = self.detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=enhanced))
                    detected_faces.extend((landmarks, 0, 0, w, h) for landmarks in enhanced_result.face_landmarks)

            # Tầng dự phòng: Dùng YOLO Pose để định vị đầu/mặt tài xế khi cúi đầu hoặc quay nghiêng
            if not detected_faces:
                try:
                    available = get_available_models()
                    pose_m_name = "yolo11_face_dms.pt" if "yolo11_face_dms.pt" in available else ("yolo11n-pose.pt" if "yolo11n-pose.pt" in available else ("yolo11m-pose.pt" if "yolo11m-pose.pt" in available else None))
                    if pose_m_name:
                        pose_model = load_model(pose_m_name)
                        p_res = pose_model.predict(source=img_bgr, conf=0.12, verbose=False)
                        if p_res and len(p_res[0].boxes) > 0:
                            for pi in range(len(p_res[0].boxes)):
                                kpts = p_res[0].keypoints.xy[pi].cpu().numpy() if p_res[0].keypoints is not None else None
                                head_pts = []
                                if kpts is not None and len(kpts) >= 5:
                                    head_pts = [pt for pt in kpts[:5] if pt[0] > 0 and pt[1] > 0]
                                if head_pts:
                                    hx_min = min(p[0] for p in head_pts)
                                    hx_max = max(p[0] for p in head_pts)
                                    hy_min = min(p[1] for p in head_pts)
                                    hy_max = max(p[1] for p in head_pts)
                                    hw = max(40.0, hx_max - hx_min)
                                    hh = max(40.0, hy_max - hy_min)
                                    pad = max(hw, hh) * 0.8
                                    x0, y0 = max(0, int(hx_min - pad)), max(0, int(hy_min - pad))
                                    x1, y1 = min(w, int(hx_max + pad)), min(h, int(hy_max + pad))
                                else:
                                    pb = p_res[0].boxes.xyxy[pi].cpu().numpy()
                                    pw = pb[2] - pb[0]
                                    ph = pb[3] - pb[1]
                                    x0, y0 = max(0, int(pb[0] - pw * 0.1)), max(0, int(pb[1]))
                                    x1, y1 = min(w, int(pb[2] + pw * 0.1)), min(h, int(pb[1] + ph * 0.45))

                                crop = rgb[y0:y1, x0:x1].copy()
                                if crop.size > 0:
                                    c_res = self.detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop))
                                    if c_res.face_landmarks:
                                        detected_faces.extend((landmarks, x0, y0, x1 - x0, y1 - y0) for landmarks in c_res.face_landmarks)
                                    else:
                                        c_lab = cv2.cvtColor(crop, cv2.COLOR_RGB2LAB)
                                        c_lab[:, :, 0] = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(c_lab[:, :, 0])
                                        c_enh = cv2.cvtColor(c_lab, cv2.COLOR_LAB2RGB)
                                        enh_res = self.detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=c_enh))
                                        if enh_res.face_landmarks:
                                            detected_faces.extend((landmarks, x0, y0, x1 - x0, y1 - y0) for landmarks in enh_res.face_landmarks)
                except Exception as pose_err:
                    print(f"[AutoCVAT AI Server] YOLO Pose head proposal warning: {pose_err}")

            # Danh sách chỉ số MediaPipe cho từng thành phần
            SONG_MUI_IDX = [168, 6, 197, 195, 5, 4]
            EYEBROW_LEFT_ANAT = [336, 296, 334, 293, 300]
            EYEBROW_RIGHT_ANAT = [70, 63, 105, 66, 107]
            EYE_LEFT_ANAT = [362, 382, 381, 380, 374, 373, 390, 249, 263, 466, 388, 387, 386, 385, 384, 398]
            EYE_RIGHT_ANAT = [33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246]
            OUTER_LIP_IDX = [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146, 61]
            INNER_LIP_IDX = [78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95, 78]

            faces_data = []
            for lms, offset_x, offset_y, face_width, face_height in detected_faces:
                all_pts = [(l.x * face_width + offset_x, l.y * face_height + offset_y) for l in lms]
                if len(all_pts) < 468 or not np.isfinite(all_pts).all():
                    continue
                xs = [p[0] for p in all_pts]
                ys = [p[1] for p in all_pts]
                min_x, max_x = max(0.0, min(xs)), min(float(w), max(xs))
                min_y, max_y = max(0.0, min(ys)), min(float(h), max(ys))
                face_w = max_x - min_x
                face_h = max_y - min_y
                face_area = face_w * face_h
                center_y = (min_y + max_y) / 2.0
                center_x = (min_x + max_x) / 2.0

                # Lọc bỏ ảo ảnh trần xe / gương chiếu hậu ô tô
                if center_y < h * 0.12 and face_w < w * 0.20 and face_area < (w * h * 0.002):
                    continue

                duplicate = False
                for existing_face in faces_data:
                    ex1, ey1, ex2, ey2 = existing_face['box']
                    intersection = max(0, min(max_x, ex2) - max(min_x, ex1)) * max(0, min(max_y, ey2) - max(min_y, ey1))
                    union = (max_x - min_x) * (max_y - min_y) + (ex2 - ex1) * (ey2 - ey1) - intersection
                    iou = intersection / union if union > 0 else 0
                    ecx = (ex1 + ex2) / 2.0
                    ecy = (ey1 + ey2) / 2.0
                    center_dist = ((center_x - ecx)**2 + (center_y - ecy)**2)**0.5
                    if iou > 0.30 or center_dist < (0.25 * max(face_w, face_h)):
                        duplicate = True
                        break
                if duplicate:
                    continue

                needs_review, disagreement = False, None
                if high_recall and (face_w < 80 or face_h < 80):
                    try:
                        all_pts, needs_review, disagreement = self._refine_points(rgb, all_pts)
                    except Exception as error:
                        print(f'[AutoCVAT AI Server] Face refinement warning: {error}')
                        needs_review = True
                    xs, ys = [point[0] for point in all_pts], [point[1] for point in all_pts]
                    min_x, max_x = max(0.0, min(xs)), min(float(w), max(xs))
                    min_y, max_y = max(0.0, min(ys)), min(float(h), max(ys))

                def to_flat(indices):
                    flat = []
                    for idx in indices:
                        if idx < len(all_pts):
                            flat.extend([round(all_pts[idx][0], 1), round(all_pts[idx][1], 1)])
                    return flat

                # Lông mày & mắt theo góc nhìn người dùng (Viewer Perspective):
                mean_r_x = np.mean([all_pts[i][0] for i in EYEBROW_RIGHT_ANAT])
                mean_l_x = np.mean([all_pts[i][0] for i in EYEBROW_LEFT_ANAT])
                if mean_r_x < mean_l_x:
                    left_brow = to_flat(EYEBROW_RIGHT_ANAT)
                    right_brow = to_flat(EYEBROW_LEFT_ANAT)
                    left_eye = to_flat(EYE_RIGHT_ANAT)
                    right_eye = to_flat(EYE_LEFT_ANAT)
                else:
                    left_brow = to_flat(EYEBROW_LEFT_ANAT)
                    right_brow = to_flat(EYEBROW_RIGHT_ANAT)
                    left_eye = to_flat(EYE_LEFT_ANAT)
                    right_eye = to_flat(EYE_RIGHT_ANAT)

                face_dict = {
                    "needs_review": needs_review,
                    "localization_disagreement_px": disagreement,
                    "box": [round(min_x, 1), round(min_y, 1), round(max_x, 1), round(max_y, 1)],
                    "longmaytrai": left_brow,
                    "longmayphai": right_brow,
                    "songmui": to_flat(SONG_MUI_IDX),
                    "mattrai": left_eye,
                    "matphai": right_eye,
                    "moingoai": to_flat(OUTER_LIP_IDX),
                    "moitrong": to_flat(INNER_LIP_IDX)
                }
                if calibrate and getattr(self, 'calibration', None):
                    try:
                        face_dict = apply_face_calibration(face_dict, self.calibration)
                    except Exception as cal_err:
                        print(f"[AutoCVAT AI Server] Face landmark calibration fallback: {cal_err}")

                # Khử trùng lặp toạ độ (vi dịch chuyển 0.5px nếu 2 điểm liền kề cách nhau < 1.0px)
                def dedup_part(pts):
                    if len(pts) < 4:
                        return pts
                    clean = []
                    for i in range(0, len(pts), 2):
                        px, py = pts[i], pts[i+1]
                        if clean:
                            lx, ly = clean[-2], clean[-1]
                            if ((px - lx)**2 + (py - ly)**2)**0.5 < 1.0:
                                px = round(px + 0.5, 1)
                                py = round(py + 0.5, 1)
                        clean.extend([px, py])
                    return clean

                for pk in ("longmaytrai", "longmayphai", "songmui", "mattrai", "matphai", "moingoai", "moitrong"):
                    if pk in face_dict and isinstance(face_dict[pk], list):
                        face_dict[pk] = dedup_part(face_dict[pk])

                faces_data.append(face_dict)

            # YOLO-Guided Anchor Alignment: Neo chuẩn tọa độ mắt/mũi từ YOLO11 Face DMS
            # Khắc phục triệt để lỗi MediaPipe bị trượt mốc lên trán do nếp nhăn trán hoặc kính mắt ban đêm IR
            if faces_data:
                try:
                    available = get_available_models()
                    pose_m_name = "yolo11_face_dms.pt" if "yolo11_face_dms.pt" in available else ("yolo11n-pose.pt" if "yolo11n-pose.pt" in available else None)
                    if pose_m_name:
                        pose_model = load_model(pose_m_name)
                        p_res = pose_model.predict(source=img_bgr, conf=0.15, imgsz=640, verbose=False)
                        if p_res and len(p_res[0].boxes) > 0:
                            y_kpts = p_res[0].keypoints.xy[0].cpu().numpy()
                            if len(y_kpts) >= 3 and y_kpts[0][0] > 0 and y_kpts[1][0] > 0 and y_kpts[2][0] > 0:
                                y_eye_center = (y_kpts[1] + y_kpts[2]) / 2.0
                                for fd in faces_data:
                                    mp_eyes = []
                                    if fd.get('mattrai'):
                                        mp_eyes.extend(fd['mattrai'])
                                    if fd.get('matphai'):
                                        mp_eyes.extend(fd['matphai'])
                                    if len(mp_eyes) >= 4:
                                        mp_eye_arr = np.array(mp_eyes).reshape(-1, 2)
                                        mp_eye_center = mp_eye_arr.mean(axis=0)
                                        divergence = float(np.linalg.norm(mp_eye_center - y_eye_center))
                                        mp_nose_tip = np.array(fd['songmui'][-2:]) if fd.get('songmui') and len(fd['songmui']) >= 2 else None
                                        y_nose = y_kpts[0]
                                        nose_divergence = float(np.linalg.norm(mp_nose_tip - y_nose)) if mp_nose_tip is not None else 0.0
                                        # Nếu tâm mắt hoặc mốc mũi lệch so với YOLO DMS > 5px (trượt mốc lên trán do hồng ngoại / kính mắt)
                                        if divergence > 5.0 or nose_divergence > 5.0:
                                            if nose_divergence > 5.0 and divergence > 5.0:
                                                delta = 0.5 * (y_eye_center - mp_eye_center) + 0.5 * (y_nose - mp_nose_tip)
                                            elif divergence > 5.0:
                                                delta = y_eye_center - mp_eye_center
                                            else:
                                                delta = y_nose - mp_nose_tip
                                            for pk in ("longmaytrai", "longmayphai", "songmui", "mattrai", "matphai", "moingoai", "moitrong"):
                                                if fd.get(pk) and isinstance(fd[pk], list):
                                                    shifted_pts = []
                                                    for i in range(0, len(fd[pk]), 2):
                                                        shifted_pts.extend([round(fd[pk][i] + float(delta[0]), 1),
                                                                            round(fd[pk][i+1] + float(delta[1]), 1)])
                                                    fd[pk] = shifted_pts
                                            bx = fd['box']
                                            fd['box'] = [round(bx[0] + float(delta[0]), 1), round(bx[1] + float(delta[1]), 1),
                                                         round(bx[2] + float(delta[0]), 1), round(bx[3] + float(delta[1]), 1)]
                                            fd['yolo_aligned'] = True
                except Exception as align_err:
                    print(f"[AutoCVAT AI Server] YOLO Anchor Alignment warning: {align_err}")
            else:
                # Nếu MediaPipe không tìm thấy khuôn mặt (do tài xế nghiêng đầu góc lớn > 35° hoặc cúi gập)
                # Kích hoạt Anatomical Prior Reconstruction: Tái cấu trúc 7 vùng giải phẫu từ 5 mốc đầu của YOLO DMS
                try:
                    available = get_available_models()
                    pose_m_name = "yolo11_face_dms.pt" if "yolo11_face_dms.pt" in available else ("yolo11n-pose.pt" if "yolo11n-pose.pt" in available else None)
                    if pose_m_name:
                        pose_model = load_model(pose_m_name)
                        p_res = pose_model.predict(source=img_bgr, conf=0.15, imgsz=640, verbose=False)
                        if p_res and len(p_res[0].boxes) > 0:
                            for pi in range(len(p_res[0].boxes)):
                                kpts = p_res[0].keypoints.xy[pi].cpu().numpy() if p_res[0].keypoints is not None else None
                                if kpts is not None and len(kpts) >= 5 and kpts[0][0] > 0 and kpts[0][1] > 0:
                                    recon_face = reconstruct_face_from_yolo_keypoints(kpts, (h, w))
                                    if recon_face:
                                        faces_data.append(recon_face)
                except Exception as recon_err:
                    print(f"[AutoCVAT AI Server] Fallback face reconstruction warning: {recon_err}")

            # Sắp xếp theo diện tích giảm dần: Khuôn mặt tài xế luôn có diện tích lớn nhất
            faces_data.sort(key=lambda f: (f['box'][2] - f['box'][0]) * (f['box'][3] - f['box'][1]), reverse=True)
            # Trong môi trường giám sát cabin DMS, giữ lại khuôn mặt tài xế chính diện rõ nhất
            if len(faces_data) > 1:
                faces_data = [faces_data[0]]

            return faces_data
        except Exception as e:
            print(f"[AutoCVAT AI Server] FaceLandmark extract error: {e}")
            return []


def get_current_version() -> str:
    """Đọc động phiên bản từ file VERSION."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    ver_path = os.path.join(base_dir, "VERSION")
    if os.path.exists(ver_path):
        try:
            with open(ver_path, "r", encoding="utf-8") as f:
                return f.read().strip()
        except Exception:
            pass
    return "0.0.0"


app = FastAPI(
    title="AutoCVAT Assistant API Server",
    description="Real-time in-browser auto-annotation engine with smart model evaluation, A/B testing & skeleton/mask/face support",
    version=get_current_version(),
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r".*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_private_network=True,
)

@app.middleware("http")
async def add_pna_header(request, call_next):
    if request.method == "OPTIONS":
        response = await call_next(request)
        response.headers["Access-Control-Allow-Private-Network"] = "true"
        return response
    response = await call_next(request)
    response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response

MODEL_CACHE: Dict[str, YOLO] = {}
DEFAULT_MODEL_NAME = "yolo11m.pt"


MODEL_IDENTITY_CACHE: Dict[str, Dict[str, Any]] = {}


def get_available_models() -> List[str]:
    """Return sorted list of catalog + discovered .pt models (available entries)."""
    return [item["name"] for item in get_model_catalog()]


def get_installed_models() -> List[str]:
    """Return sorted list of .pt model weights actually installed on disk."""
    base_dir = Path(os.path.dirname(os.path.abspath(__file__)))
    return get_installed_model_names(DEFAULT_MODEL_CATALOG, base_dir=base_dir)


def get_model_catalog() -> List[Dict[str, Any]]:
    """Return full model catalog distinguishing installed vs not-installed models."""
    base_dir = Path(os.path.dirname(os.path.abspath(__file__)))
    return inspect_model_catalog(DEFAULT_MODEL_CATALOG, base_dir=base_dir)


def get_cached_model_identity(model_name: str) -> Dict[str, Any]:
    """Return last recorded ModelIdentity metadata for model_name if available."""
    return dict(MODEL_IDENTITY_CACHE.get(model_name, {}))


def load_model_with_identity(
    model_name: str,
    *,
    strict: bool = False,
    expected_sha256: Optional[str] = None,
) -> tuple:
    """Resolve and load a YOLO/SAM model, returning (model_obj, identity_dict)."""
    global MODEL_CACHE, MODEL_IDENTITY_CACHE
    target_path, weights_sha, fallback_used = resolve_weights(
        model_name,
        allow_fallback=not strict,
        expected_sha256=expected_sha256,
    )
    resolved_name = target_path.name
    is_sam_req = "sam" in resolved_name.lower()

    cache_key = str(target_path)
    if cache_key not in MODEL_CACHE:
        print(f"[AutoCVAT Server] Loading model: {target_path} (requested='{model_name}', strict={strict}) ...")
        model_loader = SAM if is_sam_req else YOLO
        MODEL_CACHE[cache_key] = model_loader(str(target_path))

    model_obj = MODEL_CACHE[cache_key]
    MODEL_CACHE[model_name] = model_obj
    identity = {
        "model_requested": model_name,
        "model_resolved": resolved_name,
        "resolved_path": str(target_path),
        "weights_sha256": weights_sha,
        "fallback_used": fallback_used,
        "task": getattr(model_obj, "task", None),
        "class_names": extract_model_class_names(model_obj),
        "class_names_source": "model_weights_metadata",
    }
    MODEL_IDENTITY_CACHE[model_name] = identity
    MODEL_IDENTITY_CACHE[resolved_name] = identity
    print(f"[AutoCVAT Server] Model '{model_name}' -> '{resolved_name}' ({weights_sha[:12]}) ready.")
    return model_obj, identity


def load_model(model_name: str, strict: bool = False, expected_sha256: Optional[str] = None):
    """Loads a YOLO or SAM model, searching local paths first, caching it in memory."""
    model_obj, _ = load_model_with_identity(
        model_name,
        strict=strict,
        expected_sha256=expected_sha256,
    )
    return model_obj


def decode_image_bytes(image_bytes: bytes) -> np.ndarray:
    nparr = np.frombuffer(image_bytes, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Failed to decode image buffer with OpenCV.")
    return img


def decode_base64_image(base64_str: str) -> np.ndarray:
    if "," in base64_str:
        base64_str = base64_str.split(",")[1]
    image_bytes = base64.b64decode(base64_str)
    return decode_image_bytes(image_bytes)


def simplify_mask_to_polygon(mask_np: np.ndarray, img_w: int, img_h: int, epsilon_factor: float = 0.0015) -> List[float]:
    mask_uint8 = (mask_np != 0).astype(np.uint8)
    if mask_uint8.shape[:2] != (img_h, img_w):
        mask_uint8 = cv2.resize(mask_uint8, (img_w, img_h), interpolation=cv2.INTER_NEAREST)

    contours, _ = cv2.findContours(mask_uint8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return []

    max_contour = max(contours, key=cv2.contourArea)
    if cv2.contourArea(max_contour) == 0:
        return []

    if epsilon_factor > 0:
        epsilon = epsilon_factor * cv2.arcLength(max_contour, True)
        approx = cv2.approxPolyDP(max_contour, epsilon, True)
        if len(approx) < 3 or cv2.contourArea(approx) == 0:
            approx = max_contour
    else:
        approx = max_contour

    flat_points = approx.reshape(-1).tolist()
    if len(flat_points) < 6:
        return []
    return [round(float(p), 1) for p in flat_points]


def mask_to_cvat_rle(mask_np: np.ndarray, box: List[float], img_w: int, img_h: int) -> List[int]:
    """
    Chuyển đổi binary mask thành chuỗi RLE chuẩn CVAT 2.x/3.x REST API:
    [rle_1, rle_2, ..., xtl, ytl, xbr, ybr]
    """
    try:
        mask_uint8 = (mask_np * 255).astype(np.uint8) if mask_np.dtype != np.uint8 else mask_np
        if mask_uint8.shape[:2] != (img_h, img_w):
            mask_uint8 = cv2.resize(mask_uint8, (img_w, img_h), interpolation=cv2.INTER_NEAREST)

        xtl, ytl, xbr, ybr = [int(round(b)) for b in box]
        xtl = max(0, min(img_w - 1, xtl))
        ytl = max(0, min(img_h - 1, ytl))
        xbr = max(0, min(img_w - 1, xbr))
        ybr = max(0, min(img_h - 1, ybr))

        if xtl > xbr or ytl > ybr:
            return []

        roi = mask_uint8[ytl:ybr + 1, xtl:xbr + 1]
        flattened = roi.flatten()
        if not np.any(flattened):
            return []

        rle = []
        current_val = 0
        run_length = 0
        if flattened[0] != 0:
            rle.append(0)
            current_val = 1

        for val in flattened:
            v = int(bool(val))
            if v == current_val:
                run_length += 1
            else:
                rle.append(run_length)
                current_val = v
                run_length = 1
        rle.append(run_length)
        rle.extend([xtl, ytl, xbr, ybr])
        return rle
    except Exception as e:
        print(f"[AutoCVAT Server] Warning: mask_to_cvat_rle error: {e}")
        return []


# ==============================================================================
# Thuật toán Khử Trùng Lặp Box, Lồng Khối & Ghép Bộ Phận Xe Tải (Vehicle Containment & Parts Fusion)
# ==============================================================================
def merge_adjacent_truck_parts(detections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Hợp nhất 2 box kề nhau tạo nên 1 xe tải hoàn chỉnh (đầu cabin + rơ-moóc thùng hàng).
    Khắc phục triệt để lỗi đầu kéo và thùng hàng bị tách thành 2 box riêng lẻ.
    """
    if len(detections) < 2:
        return detections

    merged = []
    used = set()
    n = len(detections)

    for i in range(n):
        if i in used:
            continue
        d1 = detections[i]
        b1 = d1["box"]
        c1 = (d1.get("detected_name") or d1.get("label_name") or "").lower()
        is_v1 = any(k in c1 for k in ["truck", "tai", "car", "van"])

        merged_partner = None
        for j in range(i + 1, n):
            if j in used:
                continue
            d2 = detections[j]
            b2 = d2["box"]
            c2 = (d2.get("detected_name") or d2.get("label_name") or "").lower()
            is_v2 = any(k in c2 for k in ["truck", "tai", "car", "van"])

            # Phải có ít nhất 1 trong 2 box có chữ truck/tải
            if not ("truck" in c1 or "truck" in c2 or "tai" in c1 or "tai" in c2):
                continue
            if not (is_v1 and is_v2):
                continue

            h1 = b1[3] - b1[1]
            h2 = b2[3] - b2[1]
            min_h = min(h1, h2)
            max_h = max(h1, h2)

            if max_h > 2.5 * min_h or min_h <= 0:
                continue

            # Độ trùng lặp trục dọc (vertical overlap) >= 55%
            v_overlap = max(0.0, min(b1[3], b2[3]) - max(b1[1], b2[1]))
            if (v_overlap / min_h) < 0.55:
                continue

            # Khoảng cách trục ngang: 2 box kề nhau hoặc hơi chồng nhẹ
            left_box, right_box = (b1, b2) if b1[0] <= b2[0] else (b2, b1)
            h_gap = right_box[0] - left_box[2]

            if -40.0 <= h_gap <= 35.0:
                merged_partner = j
                break

        if merged_partner is not None:
            d2 = detections[merged_partner]
            b2 = d2["box"]
            used.add(i)
            used.add(merged_partner)

            new_box = [
                round(min(b1[0], b2[0]), 1),
                round(min(b1[1], b2[1]), 1),
                round(max(b1[2], b2[2]), 1),
                round(max(b1[3], b2[3]), 1)
            ]

            chosen_d = d1 if ("truck" in c1 or "tai" in c1) else d2
            merged_item = dict(chosen_d)
            merged_item["box"] = new_box
            merged_item["conf"] = max(d1.get("conf", 0.5), d2.get("conf", 0.5))
            merged_item["detected_name"] = "truck"
            merged.append(merged_item)
        else:
            merged.append(d1)
            used.add(i)

    return merged


def suppress_contained_and_duplicate_vehicles(
    raw_detections: List[Dict[str, Any]],
    iou_thresh: float = 0.50,
    contain_thresh: float = 0.40
) -> List[Dict[str, Any]]:
    """
    Khử triệt để lỗi '1 xe tải thành 3 box' (cabin, rơ-mooc, xe nguyên chiếc) và
    sự chồng lấn giữa các lớp xe (car/truck/van).
    """
    if not raw_detections:
        return []

    # Bước 1: Hợp nhất cabin + thùng hàng kề nhau nếu có
    staged_detections = merge_adjacent_truck_parts(raw_detections)

    vehicle_classes = {"car", "truck", "bus", "van", "oto", "automobile", "tai"}
    suppressed = set()
    n = len(staged_detections)

    for i in range(n):
        if i in suppressed:
            continue
        d1 = staged_detections[i]
        b1 = d1["box"]
        c1 = (d1.get("detected_name") or d1.get("label_name") or "").lower()
        area1 = (b1[2] - b1[0]) * (b1[3] - b1[1])
        if area1 <= 0:
            suppressed.add(i)
            continue

        for j in range(n):
            if i == j or j in suppressed:
                continue
            d2 = staged_detections[j]
            b2 = d2["box"]
            c2 = (d2.get("detected_name") or d2.get("label_name") or "").lower()
            area2 = (b2[2] - b2[0]) * (b2[3] - b2[1])
            if area2 <= 0:
                suppressed.add(j)
                continue

            # Tính giao điểm
            ix1, iy1 = max(b1[0], b2[0]), max(b1[1], b2[1])
            ix2, iy2 = min(b1[2], b2[2]), min(b1[3], b2[3])
            inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
            if inter <= 0:
                continue

            iou = inter / (area1 + area2 - inter)
            contain1_in_2 = inter / area1
            contain2_in_1 = inter / area2

            is_v1 = any(k in c1 for k in vehicle_classes)
            is_v2 = any(k in c2 for k in vehicle_classes)

            # Trường hợp 1: Cả hai đều thuộc nhóm xe (car, truck, bus, van)
            if is_v1 and is_v2:
                # Nếu d2 lồng bên trong d1 (> 40% diện tích d2 nằm trong d1) và d1 lớn hơn -> d2 là bộ phận (cabin/thùng)
                if contain2_in_1 >= contain_thresh and area1 > area2:
                    suppressed.add(j)
                    # Nếu d1 là car mà d2 là truck -> nâng cấp d1 lên truck
                    if "truck" in c2 and "car" in c1:
                        d1["detected_name"] = "truck"
                        d1["label_name"] = d2.get("label_name") or "truck"
                        d1["cvat_label_id"] = d2.get("cvat_label_id", d1.get("cvat_label_id"))
                elif contain1_in_2 >= contain_thresh and area2 > area1:
                    suppressed.add(i)
                    if "truck" in c1 and "car" in c2:
                        d2["detected_name"] = "truck"
                        d2["label_name"] = d1.get("label_name") or "truck"
                        d2["cvat_label_id"] = d1.get("cvat_label_id", d2.get("cvat_label_id"))
                    break
                # Cùng class và IoU cao -> giữ box có độ tin cậy cao hơn
                elif c1 == c2 and iou >= iou_thresh:
                    if d1["conf"] >= d2["conf"]:
                        suppressed.add(j)
                    else:
                        suppressed.add(i)
                        break
                # Khác class (ví dụ car vs truck trên cùng vị trí) -> ưu tiên TRUCK trên giao lộ
                elif ("truck" in c1 or "tai" in c1) and "car" in c2 and (iou >= 0.25 or contain2_in_1 >= 0.35):
                    suppressed.add(j)
                elif ("truck" in c2 or "tai" in c2) and "car" in c1 and (iou >= 0.25 or contain1_in_2 >= 0.35):
                    suppressed.add(i)
                    break
                elif ("bus" in c1) and "car" in c2 and (iou >= 0.25 or contain2_in_1 >= 0.35):
                    suppressed.add(j)
                elif ("bus" in c2) and "car" in c1 and (iou >= 0.25 or contain1_in_2 >= 0.35):
                    suppressed.add(i)
                    break
            # Trường hợp 2: Cùng class chung
            elif c1 == c2 and iou >= iou_thresh:
                if d1["conf"] >= d2["conf"]:
                    suppressed.add(j)
                else:
                    suppressed.add(i)
                    break

    return [staged_detections[i] for i in range(n) if i not in suppressed]


# ==============================================================================
# Thuật toán Tính Toán Thuộc Tính Phối Cảnh & Viền Ảnh (Perspective Attributes Auto-Calculation)
# ==============================================================================
def calculate_attributes(
    raw_detections: List[Dict[str, Any]],
    img_w: int,
    img_h: int,
    border_margin: float = 14.0,
    occ_t1: float = 0.05,
    occ_t2: float = 0.35
) -> List[Dict[str, Any]]:
    """
    Tính toán tự động và chuẩn xác các thuộc tính CVAT theo hình học phối cảnh:
    - truncated: 'yes' nếu chạm viền ảnh hoặc bị cắt cụt ở biên ảnh, 'no' nếu nằm trọn trong ảnh
    - occluded_level: '0' (không bị che), '1' (che nhẹ), '2' (che nặng) theo nguyên lý:
      Vật thể ở TIỀN CẢNH (tiếp xúc mặt đường y2 thấp hơn / lớn hơn) che vật thể ở HẬU CẢNH.
      Vật ở phía sau KHÔNG THỂ che vật ở phía trước.
    - occluded: boolean (True/False)
    - can_review: 'true' nếu độ tin cậy thấp hoặc nghi ngờ
    """
    n = len(raw_detections)
    adaptive_margin = max(border_margin, min(img_w, img_h) * 0.018)

    for i in range(n):
        d = raw_detections[i]
        b = d["box"]
        x1, y1, x2, y2 = b
        box_w = x2 - x1
        box_h = y2 - y1
        cname = (d.get("detected_name") or d.get("label_name") or "").lower()

        # 1. Truncated check (Chạm viền ảnh hoặc bị cắt cụt hình học ở mép ảnh)
        is_touching_edge = (
            x1 <= adaptive_margin or
            y1 <= (adaptive_margin * 0.8) or
            x2 >= (img_w - adaptive_margin) or
            y2 >= (img_h - adaptive_margin)
        )

        # Kiểm tra cắt cụt hình học (Aspect Ratio Cutoff) cho phương tiện ở sát mép
        is_geometric_cutoff = False
        if any(k in cname for k in ["car", "truck", "bus", "van", "oto", "tai"]):
            # Ô tô / xe tải thông thường có chiều rộng xấp xỉ hoặc lớn hơn chiều cao khi nhìn từ sau/trước
            # Nếu sát mép trái/phải (<= 28px) mà chiều rộng chỉ bằng < 65% chiều cao -> rõ ràng bị cắt mất nửa thân
            if (x1 <= 28.0 or x2 >= (img_w - 28.0)) and (box_w < 0.65 * box_h):
                is_geometric_cutoff = True
            # Nếu chạm đáy ảnh sát camera (<= 25px) -> bánh xe bị cắt khỏi khung hình
            elif y2 >= (img_h - 25.0):
                is_geometric_cutoff = True

        is_trunc = is_touching_edge or is_geometric_cutoff
        d["truncated"] = "yes" if is_trunc else "no"

        # 2. Occlusion check theo Hình Học Phối Cảnh (Perspective Depth Occlusion)
        area = box_w * box_h
        total_overlap = 0.0

        for j in range(n):
            if i == j:
                continue
            b2 = raw_detections[j]["box"]
            y2_j = b2[3]
            y2_i = y2

            # NGUYÊN LÝ PHỐI CẢNH QUAN TRỌNG:
            # Trong ảnh giao thông, vật j chỉ có thể che vật i nếu vật j ở GẦN CAMERA HƠN (hoặc ngang hàng)
            # Tức là toạ độ chân tiếp đất y2 của j phải lớn hơn y2 của i (hoặc xấp xỉ trong khoảng 5px).
            # Nếu y2 của j nhỏ hơn y2 của i đáng kể -> vật j ở PHÍA SAU vật i, KHÔNG THỂ CHE vật i!
            if y2_j < (y2_i - 5.0):
                continue

            ix1, iy1 = max(x1, b2[0]), max(y1, b2[1])
            ix2, iy2 = min(x2, b2[2]), min(y2, b2[3])
            inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
            total_overlap += inter

        # Tỉ lệ che phủ đối với diện tích của chính vật thể i
        ratio = min(1.0, total_overlap / area) if area > 0 else 0.0
        d["overlap_ratio"] = round(ratio, 3)

        if ratio < occ_t1:
            d["occluded_level"] = "0"
            d["occluded"] = False
        elif ratio <= occ_t2:
            d["occluded_level"] = "1"
            d["occluded"] = True
        else:
            d["occluded_level"] = "2"
            d["occluded"] = True

        # 3. Review flag (đánh dấu cần kiểm duyệt nếu độ tin cậy thấp hoặc bị che nặng sát viền)
        conf = d.get("conf", 1.0)
        d["can_review"] = "true" if (conf < 0.38 or (is_trunc and d["occluded_level"] == "2")) else "false"

    return raw_detections


@app.get("/")
@app.get("/health")
@app.get("/status")
def health_check():
    """Health check endpoint with hardware details and installed vs catalog models."""
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    device_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
    base_dir = os.path.dirname(os.path.abspath(__file__))
    installed = get_installed_models()
    available = get_available_models()
    return {
        "status": "online",
        "service": f"{app.title} v{app.version}",
        "version": app.version,
        "device": device,
        "device_name": device_name,
        "installed_models": installed,
        "available_models": available,
        "model_catalog": get_model_catalog(),
        "loaded_models": [k for k in MODEL_CACHE.keys() if not os.path.isabs(k)],
        "project_dir": os.path.abspath(base_dir)
    }


@app.post("/shutdown")
def shutdown_server():
    """Gracefully shutdown the server process."""
    def kill_soon():
        time.sleep(0.5)
        os._exit(0)
    import threading
    threading.Thread(target=kill_soon).start()
    return {"status": "shutting_down", "message": "AutoCVAT Server is shutting down."}


def is_remote_newer(rem: str, cur: str) -> bool:
    """So sánh phiên bản ngữ nghĩa (SemVer) giữa remote và current."""
    if not rem or not cur:
        return False
    try:
        r_parts = [int(p) for p in rem.replace("v", "").strip().split(".") if p.isdigit()]
        c_parts = [int(p) for p in cur.replace("v", "").strip().split(".") if p.isdigit()]
        return r_parts > c_parts
    except Exception:
        return False


_NO_CONSOLE_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_BACKGROUND_SERVER_FLAGS = _NO_CONSOLE_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


def _run_git(*args: str, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], stdin=subprocess.DEVNULL, creationflags=_NO_CONSOLE_WINDOW, **kwargs,
    )


@app.get("/api/update/check")
def check_for_updates():
    """Kiểm tra xem có commit hoặc code mới trên GitHub Remote không (kết hợp cả raw VERSION, git fetch và commit SHA)."""
    import urllib.request
    base_dir = os.path.dirname(os.path.abspath(__file__))
    current_ver = "2.8.12"
    ver_path = os.path.join(base_dir, "VERSION")
    if os.path.exists(ver_path):
        try:
            with open(ver_path, "r", encoding="utf-8") as f:
                current_ver = f.read().strip()
        except Exception:
            pass

    has_update = False
    is_patch = False
    update_type = "none"
    remote_ver = None
    local_commit = ""
    latest_commit = ""
    commit_messages = []
    commits_behind = 0

    # 1. Lấy mã Git Commit SHA cục bộ nếu có
    git_dir = os.path.join(base_dir, ".git")
    if os.path.exists(git_dir):
        try:
            head_res = _run_git("rev-parse", "HEAD", cwd=base_dir, capture_output=True, text=True, timeout=4)
            if head_res.returncode == 0:
                local_commit = head_res.stdout.strip()
        except Exception:
            pass

    # 2. Kiểm tra siêu tốc tệp VERSION trực tiếp qua GitHub Raw CDN (không bị rate limit, tốc độ cao)
    try:
        req = urllib.request.Request(
            "https://raw.githubusercontent.com/basduy05/tool_auto_labeling_cvat/main/VERSION",
            headers={"User-Agent": "AutoCVAT-Updater", "Cache-Control": "no-cache"}
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.status == 200:
                remote_ver = resp.read().decode("utf-8").strip()
                if remote_ver and remote_ver != current_ver:
                    try:
                        cur_parts = [int(p) for p in current_ver.split(".") if p.isdigit()]
                        rem_parts = [int(p) for p in remote_ver.split(".") if p.isdigit()]
                        if rem_parts > cur_parts:
                            has_update = True
                            update_type = "version"
                            commits_behind = 1
                            commit_messages = [f"Phát hiện bản phát hành mới v{remote_ver} trên GitHub!"]
                    except Exception:
                        if remote_ver != current_ver:
                            has_update = True
                            update_type = "version"
    except Exception:
        pass

    # 3. Kiểm tra qua git fetch cục bộ để so sánh chính xác Commit SHA (phát hiện cả bản vá nhỏ không đổi version)
    if os.path.exists(git_dir):
        try:
            _run_git("fetch", "origin", "main", cwd=base_dir, capture_output=True, timeout=12)
            remote_res = _run_git("rev-parse", "origin/main", cwd=base_dir, capture_output=True, text=True, timeout=4)
            if remote_res.returncode == 0:
                remote_sha = remote_res.stdout.strip()
                latest_commit = remote_sha[:7]
                if local_commit and remote_sha and local_commit != remote_sha:
                    log_res = _run_git("log", "HEAD..origin/main", "--oneline", cwd=base_dir, capture_output=True, text=True, timeout=4)
                    if log_res.returncode == 0:
                        lines = [line.strip() for line in log_res.stdout.strip().split("\n") if line.strip()]
                        if lines:
                            commit_messages = lines[:5]
                            commits_behind = len(lines)
                            has_update = True
        except Exception:
            pass

    # 4. Dự phòng qua GitHub Commits API nếu git fetch không ra hoặc không có .git
    if not has_update and not latest_commit:
        try:
            req = urllib.request.Request(
                "https://api.github.com/repos/basduy05/tool_auto_labeling_cvat/commits/main",
                headers={"User-Agent": "AutoCVAT-Updater", "Cache-Control": "no-cache"}
            )
            with urllib.request.urlopen(req, timeout=5) as response:
                if response.status == 200:
                    data = json.loads(response.read().decode())
                    remote_sha = data.get("sha", "")
                    commit_msg = data.get("commit", {}).get("message", "").split("\n")[0]
                    latest_commit = remote_sha[:7] if remote_sha else ""
                    if local_commit and remote_sha and not local_commit.startswith(latest_commit) and not remote_sha.startswith(local_commit[:7]):
                        has_update = True
                        commit_messages = [f"{latest_commit} {commit_msg}"]
                        commits_behind = 1
        except Exception:
            pass

    # 5. Kiểm tra trạng thái local dev (dirty hoặc nhánh đã rẽ khỏi origin/main) để tránh ép fast-forward gây HTTP 409
    local_dirty = False
    diverged = False
    can_git_ff = False
    if os.path.exists(git_dir):
        try:
            st_res = _run_git(
                "status", "--porcelain", "--untracked-files=normal",
                cwd=base_dir, capture_output=True, text=True, timeout=4,
            )
            local_dirty = bool(st_res.returncode == 0 and st_res.stdout.strip())
            if commits_behind > 0:
                anc_head_in_origin = _run_git(
                    "merge-base", "--is-ancestor", "HEAD", "origin/main",
                    cwd=base_dir, capture_output=True, timeout=4,
                ).returncode
                diverged = anc_head_in_origin != 0
                can_git_ff = (not local_dirty) and (not diverged)
        except Exception:
            pass

    local_mode = "dev_local_changes" if (local_dirty or diverged) else "clean"

    # 6. Phân loại chuẩn xác: Version mới vs Bản vá nhỏ (Patch)
    if has_update:
        if remote_ver and is_remote_newer(remote_ver, current_ver):
            update_type = "version"
            is_patch = False
        elif commits_behind > 0:
            update_type = "patch"
            is_patch = True
        else:
            has_update = False
            update_type = "none"
            is_patch = False

    if local_mode == "dev_local_changes":
        has_update = False
        is_patch = False
        update_type = "local_dev"

    return {
        "has_update": has_update,
        "is_patch": is_patch,
        "update_type": update_type,
        "local_mode": local_mode,
        "local_dirty": local_dirty,
        "diverged": diverged,
        "can_git_ff": can_git_ff,
        "current_version": current_ver,
        "remote_version": remote_ver if is_remote_newer(remote_ver, current_ver) else current_ver,
        "local_commit": local_commit[:7] if local_commit else "",
        "latest_commit": latest_commit,
        "commits_behind": commits_behind,
        "commit_messages": commit_messages
    }


@app.post("/api/system/autostart")
def configure_system_autostart(enable: bool = True):
    """Cấu hình tự động khởi động ngầm Server AutoCVAT cùng Windows (chạy ẩn bằng VBScript) và đăng ký giao thức autocvat://."""
    import winreg
    base_dir = os.path.dirname(os.path.abspath(__file__))
    startup_dir = os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup")
    vbs_startup_file = os.path.join(startup_dir, "AutoCVAT_Silent_Startup.vbs")
    old_cmd_file = os.path.join(startup_dir, "AutoCVAT_AutoStart.cmd")

    vbs_launcher = os.path.join(base_dir, "Start_AutoCVAT_Silent.vbs")
    bat_launcher = os.path.join(base_dir, "Start_AutoCVAT_Server.bat")

    if enable:
        try:
            if os.path.exists(old_cmd_file):
                try: os.remove(old_cmd_file)
                except Exception: pass

            target_script = vbs_launcher if os.path.exists(vbs_launcher) else bat_launcher
            vbs_content = (
                'Set WshShell = CreateObject("WScript.Shell")\r\n'
                f'WshShell.CurrentDirectory = "{base_dir}"\r\n'
                f'WshShell.Run Chr(34) & "{target_script}" & Chr(34), 0, False\r\n'
            )
            with open(vbs_startup_file, "w", encoding="utf-8") as f:
                f.write(vbs_content)

            # Đăng ký giao thức autocvat:// vào Registry trỏ tới wscript.exe chạy ngầm
            key_path = r'Software\Classes\autocvat'
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                winreg.SetValue(key, '', winreg.REG_SZ, 'URL:AutoCVAT Server Protocol')
                winreg.SetValueEx(key, 'URL Protocol', 0, winreg.REG_SZ, '')

            cmd_target = f'wscript.exe "{vbs_launcher}" "%1"' if os.path.exists(vbs_launcher) else f'"{bat_launcher}" "%1"'
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path + r'\shell\open\command') as cmd_key:
                winreg.SetValue(cmd_key, '', winreg.REG_SZ, cmd_target)

            return {
                "status": "success",
                "enabled": True,
                "message": "Đã kích hoạt tự động chạy ngầm cùng Windows và đăng ký giao thức mở nhanh autocvat:// thành công!"
            }
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Lỗi khi cấu hình tự khởi động: {e}")
    else:
        try:
            if os.path.exists(vbs_startup_file):
                os.remove(vbs_startup_file)
            if os.path.exists(old_cmd_file):
                os.remove(old_cmd_file)
            return {
                "status": "success",
                "enabled": False,
                "message": "Đã tắt tự động khởi động ngầm cùng Windows."
            }
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Lỗi khi tắt tự khởi động: {e}")


def apply_git_update(base_dir):
    """Update a clean checkout without replacing local edits or commits."""
    def git(*args, timeout=5):
        return _run_git(*args, cwd=base_dir, capture_output=True, text=True, timeout=timeout)

    try:
        status = git("status", "--porcelain", "--untracked-files=normal")
        if status.returncode != 0:
            raise HTTPException(status_code=500, detail="Không kiểm tra được trạng thái Git.")
        if status.stdout.strip():
            raise HTTPException(
                status_code=409,
                detail=(
                    "Thư mục AutoCVAT có thay đổi cục bộ nên chưa thể kéo từ GitHub. "
                    "Để dùng bản đã có trên máy, mở chrome://extensions, bấm Nạp lại ở AutoCVAT "
                    "rồi tải lại tab CVAT."
                ),
            )

        if git("fetch", "origin", "main", timeout=15).returncode != 0:
            raise HTTPException(status_code=502, detail="Không tải được bản cập nhật từ GitHub.")
        ancestry = git("merge-base", "--is-ancestor", "FETCH_HEAD", "HEAD").returncode
        if ancestry == 0:
            raise HTTPException(status_code=409, detail="GitHub chưa có bản cập nhật mới cho bản hiện tại.")
        if ancestry != 1:
            raise HTTPException(status_code=502, detail="Không xác minh được lịch sử bản cập nhật.")
        if git("merge", "--ff-only", "FETCH_HEAD", timeout=15).returncode != 0:
            raise HTTPException(
                status_code=409,
                detail="Git không thể cập nhật fast-forward. Kiểm tra nhánh và các thay đổi cục bộ.",
            )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("Git update failed: %s", exc)
        raise HTTPException(status_code=502, detail="Không hoàn tất được lệnh Git để cập nhật.") from exc

    return "Đã cập nhật từ origin/main bằng Git fast-forward."


def _spawn_restarted_server(base_dir: str) -> None:
    """Spawn a fully detached background server instance after delaying for port release."""
    flags = _BACKGROUND_SERVER_FLAGS
    log_path = str((Path(base_dir) / "scratch" / "autocvat_server.log").resolve())
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-c",
        (
            "import subprocess, sys, time; "
            "time.sleep(1.5); "
            f"f = open({log_path!r}, 'ab'); "
            f"subprocess.Popen([sys.executable, '-u', 'server.py'], cwd={base_dir!r}, "
            f"stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, close_fds=True, creationflags={flags!r})"
        ),
    ]
    subprocess.Popen(
        cmd,
        cwd=base_dir,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=flags,
    )


@app.post("/api/update/apply")
def apply_update(restart: bool = False, restart_on_local: bool = False):
    """Tự động kéo code mới nhất từ GitHub, cập nhật hệ thống và tự động xóa bỏ toàn bộ thư mục tạm."""
    import shutil
    base_dir = os.path.dirname(os.path.abspath(__file__))
    temp_dir = os.path.join(base_dir, "_autocvat_update_tmp")
    is_git_checkout = os.path.exists(os.path.join(base_dir, ".git"))

    success = False
    details = ""
    if is_git_checkout:
        try:
            details = apply_git_update(base_dir)
            success = True
        except HTTPException as exc:
            if exc.status_code == 409 and restart_on_local:
                import threading
                threading.Thread(
                    target=lambda: (time.sleep(0.8), _spawn_restarted_server(base_dir), os._exit(0)),
                    daemon=True,
                ).start()
                return {
                    "status": "restarted_local",
                    "new_version": get_current_version(),
                    "message": "Đang giữ bản Dev cục bộ và khởi động lại Server để nạp thay đổi mới.",
                    "details": exc.detail,
                }
            raise

    def download_archive_resiliently(url: str, dest_path: str, timeout: int = 30) -> bool:
        """Tải archive hoặc dữ liệu từ GitHub một cách bền bỉ (bảo vệ khỏi IncompleteRead, proxy, SSL timeout)."""
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AutoCVAT-Client/2.11.1",
            "Accept": "*/*",
            "Connection": "close",
            "Accept-Encoding": "identity",
            "Cache-Control": "no-cache"
        }
        # Thử nghiệm 1: Thư viện requests (hỗ trợ tốt nhất redirect & streaming)
        try:
            import requests
            with requests.get(url, headers=headers, stream=True, timeout=timeout) as r:
                if r.status_code == 200:
                    with open(dest_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=65536):
                            if chunk:
                                f.write(chunk)
                    if os.path.exists(dest_path) and os.path.getsize(dest_path) > 1024:
                        return True
        except Exception as e_req:
            logger.warning("Update archive download via requests failed: %s", e_req)

        # Thử nghiệm 2: urllib.request với Request tùy biến + xử lý IncompleteRead
        import urllib.request
        import http.client
        for attempt in range(1, 4):
            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest_path, "wb") as out_file:
                    while True:
                        try:
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            out_file.write(chunk)
                        except http.client.IncompleteRead as ic_err:
                            if ic_err.partial:
                                out_file.write(ic_err.partial)
                            # Nếu đã đọc được hơn 50KB, file zip có thể vẫn dùng được
                            break
                if os.path.exists(dest_path) and os.path.getsize(dest_path) > 1024:
                    return True
            except Exception as e_url:
                logger.warning("Update archive download attempt %s failed: %s", attempt, e_url)
                time.sleep(1.0 * attempt)

        return False

    try:
        # Chiến lược 2: Tải zip archive từ GitHub với bộ lọc chống IncompleteRead
        if not success:
            os.makedirs(temp_dir, exist_ok=True)
            zip_path = os.path.join(temp_dir, "repo.zip")
            zip_url = "https://github.com/basduy05/tool_auto_labeling_cvat/archive/refs/heads/main.zip"
            if download_archive_resiliently(zip_url, zip_path, timeout=35):
                import zipfile
                try:
                    with zipfile.ZipFile(zip_path, "r") as zf:
                        zf.extractall(temp_dir)

                    extracted_subfolders = [os.path.join(temp_dir, d) for d in os.listdir(temp_dir) if os.path.isdir(os.path.join(temp_dir, d))]
                    if extracted_subfolders:
                        src_folder = extracted_subfolders[0]
                        for item in os.listdir(src_folder):
                            s = os.path.join(src_folder, item)
                            d = os.path.join(base_dir, item)
                            if os.path.isdir(s):
                                if not item.startswith("."):
                                    shutil.copytree(s, d, dirs_exist_ok=True)
                            else:
                                shutil.copy2(s, d)
                        success = True
                        details = "Đã cập nhật tệp mới từ GitHub zip qua kênh truyền bền vững."
                except Exception as e_zip:
                    logger.warning(f"[AutoCVAT-Update] Zip extract failed: {e_zip}")

        # Chiến lược 3: Dự phòng đồng bộ trực tiếp các tệp cốt lõi từ GitHub Raw
        if not success:
            import urllib.request
            raw_base = "https://raw.githubusercontent.com/basduy05/tool_auto_labeling_cvat/main"
            critical_files = ["VERSION", "server.py", "web_client/devtools_snippet.js"]
            updated_any = False
            for rel_path in critical_files:
                try:
                    file_url = f"{raw_base}/{rel_path}"
                    dest_f = os.path.join(base_dir, rel_path.replace("/", os.sep))
                    os.makedirs(os.path.dirname(dest_f), exist_ok=True)
                    req = urllib.request.Request(file_url, headers={"User-Agent": "AutoCVAT-Updater", "Connection": "close"})
                    with urllib.request.urlopen(req, timeout=10) as r, open(dest_f, "wb") as f:
                        f.write(r.read())
                    updated_any = True
                except Exception as e_raw:
                    logger.warning(f"[AutoCVAT-Update] Raw sync {rel_path} error: {e_raw}")
            if updated_any:
                success = True
                details = "Đã cập nhật các tệp cốt lõi thành công qua GitHub Raw fallback."
    except Exception as e:
        success = False
        details = str(e)
    finally:
        # ĐẢM BẢO 100% XÓA BỎ THƯ MỤC TẠM SAU KHI CẬP NHẬT
        if not is_git_checkout and os.path.exists(temp_dir):
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            except Exception:
                pass

    if success:
        fixed_ext_dir = os.path.join(base_dir, "AutoCVAT_Extension")
        src_ext_dir = os.path.join(base_dir, "extension")
        # Git đã đồng bộ các bản extension được quản lý trong commit phát hành.
        if not is_git_checkout and os.path.exists(src_ext_dir):
            try:
                shutil.copytree(src_ext_dir, fixed_ext_dir, dirs_exist_ok=True)
            except Exception:
                pass

        # Đọc lại phiên bản mới và commit SHA mới
        new_ver = "2.8.12"
        ver_path = os.path.join(base_dir, "VERSION")
        if os.path.exists(ver_path):
            try:
                with open(ver_path, "r", encoding="utf-8") as f:
                    new_ver = f.read().strip()
            except Exception:
                pass

        new_commit = ""
        try:
            head_res = _run_git("rev-parse", "--short", "HEAD", cwd=base_dir, capture_output=True, text=True, timeout=3)
            if head_res.returncode == 0:
                new_commit = head_res.stdout.strip()
        except Exception:
            pass

        # Tự động lập lịch khởi động lại server nếu có yêu cầu (chạy ngầm không hiện cửa sổ)
        if restart:
            def schedule_restart():
                time.sleep(0.8)
                _spawn_restarted_server(base_dir)
                os._exit(0)
            import threading
            threading.Thread(target=schedule_restart, daemon=True).start()

        return {
            "status": "success",
            "new_version": new_ver,
            "new_commit": new_commit,
            "fixed_extension_path": os.path.join(base_dir, "AutoCVAT_Extension"),
            "message": f"Cập nhật thành công lên bản v{new_ver}! Thư mục cố định AutoCVAT_Extension đã được tự động ghi đè tại chỗ.",
            "details": details
        }
    else:
        raise HTTPException(status_code=500, detail=details or "Không tải được gói cập nhật từ GitHub.")


@app.post("/api/restart")
def restart_server():
    """Khởi động lại tiến trình server trong nền (--restart)."""
    import threading
    base_dir = os.path.dirname(os.path.abspath(__file__))

    def do_restart():
        time.sleep(0.6)
        _spawn_restarted_server(base_dir)
        os._exit(0)

    threading.Thread(target=do_restart, daemon=True).start()
    return {"status": "restarting", "message": "Server đang khởi động lại trong giây lát..."}


@app.get("/models/evaluate")
def evaluate_models(task: str = "detect", labels: Optional[str] = None):
    """
    Evaluates and recommends the best model dynamically based on:
    - Task type (detect, segment, pose)
    - Active labels in CVAT job
    - Hardware capabilities (CUDA vs CPU)
    """
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    available = get_available_models()

    active_labels = []
    if labels:
        active_labels = [l.strip().lower() for l in labels.split(",") if l.strip()]

    eval_list = []
    best_model = "yolo11m.pt"
    best_score = -1
    best_reason = ""

    for m_name, prof in MODEL_PROFILES.items():
        score = 0
        is_avail = m_name in available

        # Task match
        if prof["task"] == task or (task == "skeleton" and prof["task"] == "pose"):
            score += 40
        else:
            score -= 50

        # Label match
        if active_labels:
            if "keywords" in prof:
                matches = sum(1 for l in active_labels if any(k in l for k in prof["keywords"]))
                score += matches * 15

            # Specialized check for 4-wheel vehicle model
            if m_name == "vinai_vehicle_best.pt":
                has_moto_or_person = any(any(k in l for k in ["motor", "moto", "bike", "cycle", "pedestrian", "person", "nguoi"]) for l in active_labels)
                only_4wheel = active_labels and all(any(k in l for k in ["car", "truck", "bus", "van", "oto", "automobile"]) for l in active_labels)
                if only_4wheel and not has_moto_or_person:
                    score += 45
                elif has_moto_or_person:
                    score -= 50

            # Pose model check
            if "pose" in m_name:
                has_skeleton = any(any(k in l for k in ["skeleton", "pose", "keypoint", "face", "person"]) for l in active_labels)
                if has_skeleton:
                    score += 40

        # Hardware adjustment
        if device == "cpu" and "yolo11m" in m_name:
            score -= 5
        if device.startswith("cuda") and ("yolo11m" in m_name or "yolov8m" in m_name):
            score += 15

        if is_avail:
            score += 20

        if score > best_score and is_avail and (prof["task"] == task or (task == "skeleton" and prof["task"] == "pose")):
            best_score = score
            best_model = m_name
            best_reason = prof["strength"]

        eval_list.append({
            "model": m_name,
            "title": prof["title"],
            "task": prof["task"],
            "speed": prof["speed"],
            "accuracy": prof["accuracy"],
            "strength": prof["strength"],
            "badge": prof["badge"],
            "is_available": is_avail,
            "fit_score": score
        })

    eval_list.sort(key=lambda x: x["fit_score"], reverse=True)

    return {
        "recommended_model": best_model,
        "recommendation_reason": best_reason,
        "hardware": device,
        "models": eval_list
    }


@app.get("/coco_classes")
def get_coco_classes():
    return {
        "classes": [{"id": i, "name": name} for i, name in enumerate(COCO_CLASSES)]
    }


@app.get("/widget.js")
@app.head("/widget.js")
def get_widget_script():
    snippet_path = os.path.join(os.path.dirname(__file__), "web_client", "devtools_snippet.js")
    if os.path.exists(snippet_path):
        return FileResponse(
            snippet_path,
            media_type="application/javascript",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0"
            }
        )
    raise HTTPException(status_code=404, detail="Widget script not found on server")


@app.get("/autocvat.user.js")
@app.get("/widget.user.js")
def get_userscript():
    user_script_path = os.path.join(os.path.dirname(__file__), "web_client", "autocvat_widget.user.js")
    if os.path.exists(user_script_path):
        return FileResponse(
            user_script_path,
            media_type="application/javascript",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0"
            }
        )
    raise HTTPException(status_code=404, detail="Userscript not found on server")


@app.post("/load_model")
def preload_model(
    model_name: str = Form(DEFAULT_MODEL_NAME),
    strict: bool = Form(False),
    expected_sha256: Optional[str] = Form(None),
):
    try:
        _, identity = load_model_with_identity(
            model_name,
            strict=strict,
            expected_sha256=expected_sha256,
        )
        return {
            "status": "success",
            "message": f"Model '{identity['model_resolved']}' loaded successfully.",
            **identity,
        }
    except ModelWeightsNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ModelIdentityMismatchError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==============================================================================
# Lõi Suy Luận Nội Bộ (Internal Inference Engine)
# ==============================================================================
def execute_model_inference(
    img: np.ndarray,
    model_name: str,
    task: str = "detect",
    conf: float = 0.20,
    iou: float = 0.65,
    imgsz: int = 1280,
    minimize_points: bool = True,
    frame_number: int = 0,
    parsed_mapping: Dict[int, int] = None,
    name_to_cvat_id: Dict[str, int] = None,
    guideline_rules: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    if parsed_mapping is None: parsed_mapping = {}
    if name_to_cvat_id is None: name_to_cvat_id = {}
    if guideline_rules is None: guideline_rules = {}

    img_h, img_w = img.shape[:2]
    min_box_area = guideline_rules.get("min_box_area", 150)
    border_margin = guideline_rules.get("border_margin", 3.0)
    high_recall = guideline_rules.get("high_recall", True) is not False

    matched_face_labels = resolve_face_labels(name_to_cvat_id)
    wants_segmentation = task in ("segment", "mask", "polygon")
    model_used = model_name
    face_only = task == "face" or model_name == "mediapipe-face" or (
        not wants_segmentation and bool(matched_face_labels) and not any(
            resolve_cvat_label_id(name, 0, parsed_mapping, name_to_cvat_id, True) is not None
            for name in name_to_cvat_id if name not in matched_face_labels
        )
    )

    if face_only:
        raw_detections = []
        is_segmentation = False
        is_pose = False
        has_masks = False
        masks_data = None
        has_keypoints = False
        keypoints_xy = None
        keypoints_conf = None
        predictions = None
        t_before = time.time()
        t_after = t_before
    else:
        # Load model
        model = load_model(model_name)
        if wants_segmentation and getattr(model, "task", None) != "segment":
            model_used = "yolo11n-seg.pt"
            model = load_model(model_used)
        is_sam = isinstance(model, SAM)
        model_names_map = model.names if hasattr(model, "names") else {}

        is_segmentation = getattr(model, "task", None) == "segment"
        if is_segmentation and getattr(model, "ckpt_path", None):
            model_used = os.path.basename(model.ckpt_path)
        is_pose = (task in ("pose", "skeleton") or "pose" in model_name)

        t_before = time.time()
        try:
            if is_sam:
                # Pipeline Promptable Segmentation cho SAM:
                # 1. Chạy detector nhanh (yolo11n.pt) để bắt các Bounding Boxes & Class labels
                det_model = load_model("yolo11n.pt")
                det_res = det_model.predict(
                    source=img,
                    conf=conf,
                    iou=iou,
                    imgsz=imgsz,
                    verbose=False
                )[0]

                # 2. Nếu có box, truyền prompt bboxes vào SAM để sinh pixel mask chuẩn xác
                if hasattr(det_res, "boxes") and det_res.boxes is not None and len(det_res.boxes) > 0:
                    raw_boxes = det_res.boxes.xyxy.cpu().numpy()
                    sam_res = model.predict(source=img, bboxes=raw_boxes, verbose=False)[0]
                    sam_res.boxes = det_res.boxes
                    predictions = sam_res
                    model_names_map = det_model.names if hasattr(det_model, "names") else {}
                else:
                    predictions = det_res
                    model_names_map = det_model.names if hasattr(det_model, "names") else {}
            else:
                results = model.predict(
                    source=img,
                    conf=conf,
                    iou=iou,
                    imgsz=imgsz,
                    retina_masks=is_segmentation,
                    verbose=False
                )
                predictions = results[0]
        except Exception as e:
            raise RuntimeError(f"Inference failed with model '{model_used}': {e}") from e
        t_after = time.time()
        raw_detections = []

        has_masks = (is_segmentation and hasattr(predictions, "masks") and predictions.masks is not None)
        masks_data = predictions.masks.data.cpu().numpy() if has_masks else None

        has_keypoints = (is_pose and hasattr(predictions, "keypoints") and predictions.keypoints is not None)
        keypoints_xy = predictions.keypoints.xy.cpu().numpy() if has_keypoints else None
        keypoints_conf = predictions.keypoints.conf.cpu().numpy() if has_keypoints else None

        if hasattr(predictions, "boxes") and predictions.boxes is not None:
            boxes = predictions.boxes.xyxy.cpu().numpy()
            confs = predictions.boxes.conf.cpu().numpy()
            classes = predictions.boxes.cls.cpu().numpy().astype(int)

            for i in range(len(boxes)):
                box = boxes[i]
                score = float(confs[i])
                cls_id = int(classes[i])
                detected_name = model_names_map.get(cls_id, "").lower()

                # Phân giải nhãn CVAT thông minh (tách biệt COCO và VinAI Custom Model)
                is_coco_model = ("vinai" not in model_name)
                cvat_label_id = resolve_cvat_label_id(detected_name, cls_id, parsed_mapping, name_to_cvat_id, is_coco=is_coco_model)
                if cvat_label_id is None:
                    continue

                x1, y1, x2, y2 = float(box[0]), float(box[1]), float(box[2]), float(box[3])
                x1 = max(0.0, min(float(img_w), x1))
                y1 = max(0.0, min(float(img_h), y1))
                x2 = max(0.0, min(float(img_w), x2))
                y2 = max(0.0, min(float(img_h), y2))

                box_w = x2 - x1
                box_h = y2 - y1
                if (box_w * box_h) < min_box_area or box_w < 3 or box_h < 3:
                    continue

                item = {
                    "box": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)],
                    "conf": round(score, 3),
                    "cls_id": cls_id,
                    "detected_name": detected_name,
                    "label_name": detected_name or f"class_{cls_id}",
                    "cvat_label_id": cvat_label_id,
                    "mask_index": i if has_masks else None,
                    "kp_index": i if has_keypoints else None
                }
                raw_detections.append(item)

    # Khử trùng lặp box & lồng khối xe tải
    cleaned_detections = suppress_contained_and_duplicate_vehicles(raw_detections, iou_thresh=iou)

    # Tính toán thuộc tính tự động (truncated, occluded_level, can_review)
    enriched_detections = calculate_attributes(cleaned_detections, img_w, img_h, border_margin=border_margin)

    # Chuyển đổi thành cấu trúc Shapes CVAT
    shapes = []
    for d in enriched_detections:
        cvat_id = d["cvat_label_id"]
        box = d["box"]
        conf_pct = int(d["conf"] * 100)

        # Polygon mask & CVAT native RLE mask
        if is_segmentation:
            idx = d["mask_index"]
            if masks_data is not None and idx is not None and idx < len(masks_data):
                epsilon = 0.0015 if minimize_points else 0.0005
                poly = simplify_mask_to_polygon(masks_data[idx], img_w, img_h, epsilon_factor=epsilon)
                rle_pts = mask_to_cvat_rle(masks_data[idx], box, img_w, img_h)
                if len(poly) >= 6 or len(rle_pts) >= 5:
                    shapes.append({
                        "type": "polygon" if len(poly) >= 6 else "mask",
                        "frame": frame_number,
                        "label_id": cvat_id,
                        "label_name": d["label_name"],
                        "confidence": conf_pct,
                        "points": poly,
                        "box": box,
                        "mask_rle": rle_pts,
                        "occluded": d["occluded"],
                        "occluded_level": d["occluded_level"],
                        "truncated": d["truncated"],
                        "can_review": d["can_review"],
                        "attributes": [],
                        "source": "manual"
                    })
            continue

        # Skeleton & Face Keypoints
        if is_pose and keypoints_xy is not None and d["kp_index"] is not None:
            idx = d["kp_index"]
            if idx < len(keypoints_xy):
                kps = keypoints_xy[idx]
                confs_k = keypoints_conf[idx] if keypoints_conf is not None else [1.0] * len(kps)
                flat_kps = []
                face_kps = []
                elements = []
                for k_i in range(len(kps)):
                    kx, ky = float(kps[k_i][0]), float(kps[k_i][1])
                    kc = float(confs_k[k_i]) if k_i < len(confs_k) else 0.0
                    flat_kps.extend([round(kx, 1), round(ky, 1)])
                    kp_name = COCO_KEYPOINTS[k_i] if k_i < len(COCO_KEYPOINTS) else f"point_{k_i+1}"
                    elements.append({
                        "index": k_i,
                        "name": kp_name,
                        "points": [round(kx, 1), round(ky, 1)],
                        "confidence": round(kc, 2),
                        "outside": bool(kc < 0.25)
                    })
                    if k_i <= 4 and kc > 0.35: # Mũi, mắt, tai
                        face_kps.append((kx, ky))

                # Thêm Skeleton shape (Hỗ trợ cả points phẳng và mảng elements chuẩn CVAT)
                shapes.append({
                    "type": "skeleton",
                    "frame": frame_number,
                    "label_id": cvat_id,
                    "label_name": d["label_name"],
                    "confidence": conf_pct,
                    "points": flat_kps,
                    "elements": elements,
                    "box": box,
                    "occluded": d["occluded"],
                    "occluded_level": d["occluded_level"],
                    "truncated": d["truncated"],
                    "can_review": d["can_review"],
                    "attributes": [],
                    "source": "manual"
                })

                # Nếu CVAT có nhãn Face hoặc Head -> trích xuất Face bounding box
                face_label_id = None
                for fname in ("face", "head", "khuonmat", "mat", "khuon mat", "dau"):
                    resolved_f = resolve_cvat_label_id(fname, 0, parsed_mapping, name_to_cvat_id, False)
                    if resolved_f is not None:
                        face_label_id = resolved_f
                        break

                if face_label_id is not None and len(face_kps) >= 2:
                    fxs = [p[0] for p in face_kps]
                    fys = [p[1] for p in face_kps]
                    fw = max(fxs) - min(fxs)
                    fh = max(fys) - min(fys)
                    pad_x = max(10.0, fw * 0.4)
                    pad_y = max(12.0, fh * 0.5)
                    fx1 = max(0.0, min(fxs) - pad_x)
                    fy1 = max(0.0, min(fys) - pad_y)
                    fx2 = min(float(img_w), max(fxs) + pad_x)
                    fy2 = min(float(img_h), max(fys) + pad_y * 1.2)
                    shapes.append({
                        "type": "rectangle",
                        "frame": frame_number,
                        "label_id": face_label_id,
                        "label_name": "face",
                        "confidence": conf_pct,
                        "points": [round(fx1, 1), round(fy1, 1), round(fx2, 1), round(fy2, 1)],
                        "occluded": False,
                        "occluded_level": "0",
                        "truncated": "no",
                        "can_review": "false",
                        "attributes": [],
                        "source": "manual"
                    })
                continue

        # Default Rectangle Bounding Box
        shapes.append({
            "type": "rectangle",
            "frame": frame_number,
            "label_id": cvat_id,
            "label_name": d["label_name"],
            "confidence": conf_pct,
            "points": box,
            "occluded": d["occluded"],
            "occluded_level": d["occluded_level"],
            "truncated": d["truncated"],
            "can_review": d["can_review"],
            "attributes": [],
            "source": "manual"
        })

    # Trích xuất Face Landmarks & Face Skeletons chi tiết (MediaPipe FaceMesh)
    # Tự động kích hoạt khi project có bất kỳ nhãn giải phẫu mặt nào (longmaytrai, songmui, moingoai,...)
    should_run_face = face_only or (not is_segmentation and (
        bool(matched_face_labels) or task in ("face", "pose", "skeleton", "all") or "pose" in model_name
    ))
    if should_run_face and img is not None:
        fl_detector = FaceLandmarkDetector.get_instance()
        if matched_face_labels and fl_detector.detector is None:
            raise HTTPException(status_code=503, detail=(
                "Chưa khởi tạo được MediaPipe Face Landmarker. "
                "Kiểm tra thư viện mediapipe và weights/face_landmarker.task, rồi khởi động lại AI server."
            ))
        face_results = fl_detector.extract_landmarks(
            img,
            high_recall=high_recall,
            calibrate=guideline_rules.get('calibrate_landmarks', True) is not False
        )
        t_after = time.time()
        for f in face_results:
            # Bounding box toàn bộ khuôn mặt
            if "face" in matched_face_labels:
                shapes.append({
                    "type": "rectangle",
                    "frame": frame_number,
                    "label_id": matched_face_labels["face"],
                    "label_name": "face",
                    "confidence": None,
                    "points": f["box"],
                    "occluded": False,
                    "occluded_level": "0",
                    "truncated": "no",
                    "can_review": "true" if f.get('needs_review') else "false",
                    "requires_confirmation": bool(f.get('needs_review')),
                    "localization_disagreement_px": f.get('localization_disagreement_px'),
                    "attributes": [],
                    "source": "manual"
                })

            # Các thành phần giải phẫu khuôn mặt chi tiết
            for part_key in ("longmaytrai", "longmayphai", "songmui", "mattrai", "matphai", "moingoai", "moitrong"):
                if part_key in matched_face_labels and f.get(part_key):
                    pts = f[part_key]
                    if len(pts) >= 4:
                        shape_type = "polyline" if part_key in ("songmui", "longmaytrai", "longmayphai") else "polygon"
                        elements = []
                        for pt_idx in range(0, len(pts), 2):
                            elements.append({
                                "index": pt_idx // 2,
                                "name": f"pt_{pt_idx // 2 + 1}",
                                "points": [round(pts[pt_idx], 1), round(pts[pt_idx + 1], 1)],
                                "outside": False,
                                "occluded": False
                            })
                        shapes.append({
                            "type": shape_type,
                            "frame": frame_number,
                            "label_id": matched_face_labels[part_key],
                            "label_name": part_key,
                            "confidence": None,
                            "points": pts,
                            "elements": elements,
                            "occluded": False,
                            "occluded_level": "0",
                            "truncated": "no",
                            "can_review": "true" if f.get('needs_review') else "false",
                            "requires_confirmation": bool(f.get('needs_review')),
                            "localization_disagreement_px": f.get('localization_disagreement_px'),
                            "attributes": [],
                            "source": "manual"
                        })

    return {
        "status": "success",
        "frame_number": frame_number,
        "image_width": img_w,
        "image_height": img_h,
        "detected_count": len(shapes),
        "model_used": "MediaPipe Face Landmarker" if face_only else model_used,
        "timing": {
            "inference_ms": round((t_after - t_before) * 1000, 1),
        },
        "shapes": shapes
    }


def parse_label_mapping_data(label_mapping: Any):
    parsed_mapping: Dict[int, int] = {}
    name_to_cvat_id: Dict[str, int] = {}
    if not label_mapping:
        return parsed_mapping, name_to_cvat_id

    try:
        if isinstance(label_mapping, str):
            try:
                mapping_data = json.loads(label_mapping)
            except Exception:
                mapping_data = json.loads(label_mapping.replace("True", "true").replace("False", "false").replace("'", '"'))
        else:
            mapping_data = label_mapping

        if isinstance(mapping_data, list):
            for item in mapping_data:
                if item.get("enabled", True):
                    y_cls = item.get("yolo_cls")
                    cvat_id = item.get("cvat_id") if item.get("cvat_id") is not None else item.get("id")
                    c_name = item.get("name", "").lower().strip()
                    if cvat_id is not None:
                        try:
                            cvat_id = int(cvat_id)
                            if c_name:
                                name_to_cvat_id[c_name] = cvat_id
                            if y_cls is not None:
                                y_cls = int(y_cls)
                                parsed_mapping[y_cls] = cvat_id
                        except (ValueError, TypeError):
                            pass
        elif isinstance(mapping_data, dict):
            for k, v in mapping_data.items():
                k_str = str(k).strip()
                v_str = str(v).strip()
                if not k_str.isdigit() and v_str.isdigit():
                    name_to_cvat_id[k_str.lower()] = int(v_str)
                elif k_str.isdigit() and v_str.isdigit():
                    cvat_id = int(k_str)
                    y_cls = int(v_str)
                    parsed_mapping[y_cls] = cvat_id
                elif v_str.isdigit():
                    name_to_cvat_id[k_str.lower()] = int(v_str)
    except Exception as e:
        print(f"[AutoCVAT Server] Warning: Failed to parse label_mapping: {e}")

    return parsed_mapping, name_to_cvat_id


def predict_road_scene(img, frame, labels, conf, iou, imgsz, frame_name="", camera=None):
    start = time.perf_counter()
    shapes, warnings, models = [], [], []
    tag_proposals, tag_reference = RoadScene.road_tag_suggestions(frame_name, img)
    camera = tag_proposals.get("camera", camera if isinstance(camera, str) else None)

    def add_shape(name, points, score=None, attributes=None):
        shapes.append({
            "type": RoadScene.ROAD_GEOMETRY[name],
            "frame": frame,
            "label_id": labels[name],
            "label_name": name,
            "points": [round(float(point), 1) for point in points],
            "confidence": round(score * 100) if score is not None else None,
            **(attributes or {}),
        })

    surface = labels.keys() & {"lane", "drivable"}
    objects = labels.keys() & RoadScene.ROAD_OBJECT_NAMES.keys()
    covered = set()
    control_candidates = []
    if objects and (RoadScene.ROAD_WEIGHTS / RoadScene.ROAD_OBJECT_MODEL).is_file():
        try:
            detections, covered = RoadScene.predict_road_objects(img, objects, conf, iou, imgsz)
            for name, points, score, *category in detections:
                if name in RoadScene.TRAFFIC_CONTROLS:
                    control_candidates.append((name, points, score, category[0] if category else ""))
                else:
                    add_shape(name, points, score)
            models.append("YOLOE-26")
        except Exception as exc:
            print(f"[AutoCVAT] YOLOE-26 road objects: {exc}")
            warnings.append("Không chạy được checkpoint YOLOE-26 cho đối tượng đường bộ.")

    controls = objects & RoadScene.TRAFFIC_CONTROLS
    occluders = []
    if controls or "lane" in surface:
        try:
            coco_controls, occluders = RoadScene.predict_coco_road_objects(
                img, controls, load_model("yolo11n.pt"), conf, iou, "lane" in surface,
            )
            control_candidates.extend(coco_controls)
            models.append("YOLO11")
            if "traffic_sign" in controls and "traffic_sign" not in covered:
                warnings.append("Mô hình dự phòng chỉ nhận diện biển STOP cho traffic_sign.")
            covered.update(controls)
        except Exception as exc:
            logger.warning("Road scene COCO controls: %s", exc)
    for name, box, score, category in RoadScene.traffic_boxes(control_candidates, img.shape[1], img.shape[0]):
        add_shape(name, box, score, {"attribute_values": RoadScene.traffic_attributes(img, name, box, camera, category)})
    found_controls = {shape["label_name"] for shape in shapes}
    for name, title in (("traffic_light", "đèn giao thông"), ("traffic_sign", "biển báo")):
        if name in controls and name not in found_controls:
            warnings.append(f"Chưa dò được {title}. Nếu thấy trên ảnh, có thể vẽ BBox trong Công cụ gán nhãn đường.")

    if surface:
        try:
            masks = RoadScene.predict_surface_masks(img)
            crosswalks = [shape["points"] for shape in shapes
                          if shape["label_name"] == "crosswalk" and shape["confidence"] >= 43]
            lanes, corridors = RoadScene.road_lanes(img, masks, camera, occluders, crosswalks)
            for name, candidates in (("lane", lanes), ("drivable", corridors)):
                if name in surface:
                    for points, attributes in candidates:
                        add_shape(name, points, attributes=attributes)
            if "drivable" in surface and not corridors:
                warnings.append("Chưa thấy đủ ranh giới để tách vùng xe chạy theo làn.")
            models.append("YOLOPv2")
        except Exception as exc:
            logger.warning("Road scene YOLOPv2: %s", exc)
            warnings.append("Chưa tạo được vạch làn hoặc vùng xe chạy từ YOLOPv2.")

    missing = objects - covered
    if missing:
        warnings.append("Chưa có bộ nhận diện phù hợp cho: " + ", ".join(sorted(missing)) + ".")

    elapsed = round((time.perf_counter() - start) * 1000, 1)
    return {
        "status": "success", "frame_number": frame, "detected_count": len(shapes),
        "image_width": img.shape[1], "image_height": img.shape[0],
        "model_used": " + ".join(models) or "Road Scene",
        "timing": {"inference_ms": elapsed, "total_ms": elapsed},
        "shapes": shapes, "warnings": warnings,
        "tag_proposals": {name: value for name, value in tag_proposals.items() if name in labels},
        "tag_reference": tag_reference,
    }


@app.post("/road/tags")
async def suggest_road_tags(frame_name: str = Form(""), file: Optional[UploadFile] = File(None)):
    try:
        image = decode_image_bytes(await file.read()) if file is not None else None
    except ValueError as error:
        raise HTTPException(status_code=400, detail="Không đọc được ảnh của frame.") from error
    proposals, reference = RoadScene.road_tag_suggestions(frame_name, image)
    return {"tag_proposals": proposals, "tag_reference": reference}


@app.post("/road/guide")
async def guide_road_annotation(file: UploadFile = File(...), guide: str = Form(...)):
    try:
        photo = decode_image_bytes(await file.read())
        data = json.loads(guide)
        if not isinstance(data, dict) or data.get("action") not in ("trace", "region"):
            raise ValueError("Thao tác hướng dẫn không hợp lệ.")
        if data["action"] == "trace":
            points = RoadGuide.image_points(data.get("points"), photo.shape, 16)
        else:
            left = RoadGuide.image_points(data.get("left"), photo.shape, 256)
            right = RoadGuide.image_points(data.get("right"), photo.shape, 256)
            between = data.get("between", [])
            if not isinstance(between, list) or len(between) > 24:
                raise ValueError("Có quá nhiều vạch để kiểm tra vùng xe chạy.")
        masks = await run_in_threadpool(RoadScene.predict_surface_masks, photo)
        if data["action"] == "trace":
            return RoadGuide.trace_guided_lane(photo, masks["lane"], points)
        return {"points": RoadGuide.guided_drivable_region(masks["drivable"], left, right, between)}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/predict")
async def predict_frame(
    request: Request,
    file: Optional[UploadFile] = File(None),
    model_name: str = Form("auto"),
    task: str = Form("detect"),
    conf: float = Form(0.20),
    iou: float = Form(0.65),
    imgsz: int = Form(1280),
    minimize_points: bool = Form(True),
    frame_number: int = Form(0),
    default_label_id: Optional[int] = Form(None),
    label_mapping: Optional[str] = Form(None),
    guideline: Optional[str] = Form(None),
    parallel_pass: bool = Form(False),
):
    """
    Standard single-model inference with full attributes calculation, 
    duplicate truck suppression, and skeleton/mask support.
    """
    t_start = time.time()
    img = None
    guideline_rules = {}

    if file is not None:
        file_bytes = await file.read()
        img = decode_image_bytes(file_bytes)
    else:
        try:
            body = await request.json()
            if "image_base64" in body:
                img = decode_base64_image(body["image_base64"])
            if "model_name" in body:
                model_name = body["model_name"]
            if "task" in body:
                task = body["task"]
            if "conf" in body:
                conf = float(body["conf"])
            if "iou" in body:
                iou = float(body["iou"])
            if "imgsz" in body:
                imgsz = int(body["imgsz"])
            if "minimize_points" in body:
                minimize_points = bool(body["minimize_points"])
            if "frame_number" in body:
                frame_number = int(body["frame_number"])
            if "label_mapping" in body:
                label_mapping = body["label_mapping"]
            if "guideline" in body and isinstance(body["guideline"], dict):
                guideline_rules = body["guideline"]
        except Exception:
            pass

    if img is None:
        raise HTTPException(status_code=400, detail="No image provided.")

    if guideline and isinstance(guideline, str):
        try:
            guideline_rules = json.loads(guideline)
        except Exception:
            pass

    parsed_mapping, name_to_cvat_id = parse_label_mapping_data(label_mapping)

    if task == "road" or model_name == "road-scene":
        if parallel_pass is True:
            return await run_in_threadpool(
                predict_road_scene, img, frame_number, name_to_cvat_id, conf, iou, imgsz,
                frame_name=guideline_rules.get("frame_name", ""), camera=guideline_rules.get("camera"),
            )
        return predict_road_scene(
            img, frame_number, name_to_cvat_id, conf, iou, imgsz,
            frame_name=guideline_rules.get("frame_name", ""), camera=guideline_rules.get("camera"),
        )

    # Auto model resolution & Hybrid Dual-Head Execution (only pick installed weights)
    available = get_installed_models()
    matched_face_labels = resolve_face_labels(name_to_cvat_id)
    if model_name in ("auto", "hybrid", "hybrid_dual_head", "hybrid-dual-head", "hybrid_ensemble", "") or not model_name:
        if task in ("segment", "mask", "polygon"):
            model_name = "yolo11n-seg.pt" if "yolo11n-seg.pt" in available else ("yolov8m-seg.pt" if "yolov8m-seg.pt" in available else "mobile_sam.pt")
        elif task in ("face", "landmark", "facelandmark") or bool(matched_face_labels):
            model_name = "mediapipe-face"
        elif task in ("pose", "skeleton"):
            model_name = "yolo11_face_dms.pt" if "yolo11_face_dms.pt" in available else ("yolo11n-pose.pt" if "yolo11n-pose.pt" in available else "yolo11m-pose.pt")
        else:
            has_vehicle_label = any(any(k in n for k in ["car", "truck", "bus", "van", "oto", "tai", "buyt"]) for n in name_to_cvat_id)
            has_moto_or_person = any(any(k in n for k in ["motor", "moto", "bike", "cycle", "pedestrian", "person", "nguoi", "face", "mat", "dau"]) for n in name_to_cvat_id)
            
            # KÍCH HOẠT CHẾ ĐỘ LAI (HYBRID ENSEMBLE) KHI CẢ XE CỘ VÀ XE MÁY/NGƯỜI CÙNG TỒN TẠI
            if "vinai_vehicle_best.pt" in available and has_vehicle_label and (has_moto_or_person or not name_to_cvat_id):
                # 1. Chạy VinAI Custom Model đặc thù cho Xe cộ Việt Nam (car, truck, bus, van)
                res_v = execute_model_inference(
                    img=img,
                    model_name="vinai_vehicle_best.pt",
                    task="detect",
                    conf=conf,
                    iou=iou,
                    imgsz=imgsz,
                    minimize_points=minimize_points,
                    frame_number=frame_number,
                    parsed_mapping=parsed_mapping,
                    name_to_cvat_id=name_to_cvat_id,
                    guideline_rules=guideline_rules
                )
                
                # 2. Chạy YOLO11m để bắt trọn xe máy, xe đạp, người đi bộ
                coco_m = "yolo11m.pt" if "yolo11m.pt" in available else ("yolo11s.pt" if "yolo11s.pt" in available else "yolo11n.pt")
                res_c = execute_model_inference(
                    img=img,
                    model_name=coco_m,
                    task="detect",
                    conf=conf,
                    iou=iou,
                    imgsz=imgsz,
                    minimize_points=minimize_points,
                    frame_number=frame_number,
                    parsed_mapping=parsed_mapping,
                    name_to_cvat_id=name_to_cvat_id,
                    guideline_rules=guideline_rules
                )
                
                # 3. Hợp nhất kết quả (Box Fusion): VinAI chuyên sâu xe cộ VN, YOLO11 chuyên sâu xe 2 bánh/người
                vehicle_classes = {"car", "truck", "bus", "van", "oto", "tai"}
                v_shapes = res_v.get("shapes", [])
                c_shapes = res_c.get("shapes", [])

                # Lọc bỏ Fake Van/Car từ VinAI khi nhận diện nhầm lên người đi bộ hoặc người lái xe máy/xe đạp
                two_wheelers_and_pedestrians = [
                    cs for cs in c_shapes
                    if any(k in (cs.get("label_name") or "").lower() for k in ["motorcycle", "moto", "bicycle", "bike", "dap", "may", "cyclo", "tut", "person", "nguoi", "pedestrian"])
                ]

                filtered_v_shapes = []
                for vs in v_shapes:
                    vb = vs.get("points") or []
                    if len(vb) < 4:
                        continue
                    w_v = vb[2] - vb[0]
                    h_v = vb[3] - vb[1]
                    area_v = w_v * h_v
                    aspect_v = w_v / max(1.0, h_v)
                    v_label = (vs.get("label_name") or "").lower()
                    is_fake = False
                    for tw in two_wheelers_and_pedestrians:
                        tb = tw.get("points") or []
                        if len(tb) == 4 and area_v > 0:
                            ix1, iy1 = max(vb[0], tb[0]), max(vb[1], tb[1])
                            ix2, iy2 = min(vb[2], tb[2]), min(vb[3], tb[3])
                            inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
                            area_tw = (tb[2] - tb[0]) * (tb[3] - tb[1])
                            if area_tw > 0:
                                min_area = min(area_v, area_tw)
                                overlap = inter / max(1.0, min_area)
                                # Nếu là người hoặc xe 2 bánh, và box xe từ VinAI đè lên > 30%
                                # hoặc xe bị đứng dọc (aspect < 0.65) và đè lên > 20%
                                if aspect_v < 0.65 and (inter / area_v >= 0.20 or overlap >= 0.25):
                                    is_fake = True
                                    break
                                elif overlap >= 0.50:
                                    is_fake = True
                                    break
                    if not is_fake:
                        filtered_v_shapes.append(vs)

                # Phân loại chuyên sâu các lớp đặc thù: Cyclo (Xích lô) & Tut_kuk (Xe lam / Ba gác)
                cyclo_cid = None
                for target_name, cid in name_to_cvat_id.items():
                    if any(a in target_name for a in SYNONYM_GROUPS.get("cyclo", [])):
                        cyclo_cid = cid
                        break

                tut_kuk_cid = None
                for target_name, cid in name_to_cvat_id.items():
                    if any(a in target_name for a in SYNONYM_GROUPS.get("tut_kuk", [])):
                        tut_kuk_cid = cid
                        break

                has_regular_bicycle = any(any(a in k for a in SYNONYM_GROUPS.get("bicycle", [])) for k in name_to_cvat_id)
                has_regular_moto = any(any(a in k for a in SYNONYM_GROUPS.get("motorcycle", [])) for k in name_to_cvat_id)

                for cs in c_shapes:
                    cname = (cs.get("label_name") or "").lower()
                    cb = cs.get("points") or []
                    if len(cb) < 4:
                        continue
                    bw = cb[2] - cb[0]
                    bh = cb[3] - cb[1]
                    b_area = bw * bh
                    b_aspect = bw / bh if bh > 0 else 1.0

                    # Nhận diện Cyclo (Xích lô)
                    if cyclo_cid is not None and any(k in cname for k in ["bicycle", "bike", "dap"]):
                        if not has_regular_bicycle or b_aspect >= 0.58 or b_area >= 7500:
                            cs["label_name"] = "cyclo"
                            cs["label_id"] = cyclo_cid

                    # Nhận diện Tut_kuk (Xe lam / Xe ba gác)
                    if tut_kuk_cid is not None and any(k in cname for k in ["motorcycle", "moto", "may"]):
                        if not has_regular_moto or (b_aspect >= 0.65 and b_area >= 7000):
                            cs["label_name"] = "tut_kuk"
                            cs["label_id"] = tut_kuk_cid

                fused_shapes = list(filtered_v_shapes)
                for cs in c_shapes:
                    cname = (cs.get("label_name") or "").lower()
                    is_veh = any(k in cname for k in vehicle_classes)
                    cb = cs.get("points") or []
                    if len(cb) < 4:
                        continue
                    
                    if not is_veh:
                        # Giữ trọn xe máy, xe đạp, người, xích lô, tut_kuk từ YOLO11
                        fused_shapes.append(cs)
                    else:
                        # Nếu là xe 4 bánh từ COCO (bus, truck, car), kiểm tra xem đã có ở VinAI chưa
                        overlaps_vinai = False
                        for vs in filtered_v_shapes:
                            vb = vs.get("points") or []
                            if len(vb) == 4:
                                ix1, iy1 = max(cb[0], vb[0]), max(cb[1], vb[1])
                                ix2, iy2 = min(cb[2], vb[2]), min(cb[3], vb[3])
                                inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
                                area_c = (cb[2] - cb[0]) * (cb[3] - cb[1])
                                if area_c > 0 and (inter / area_c) >= 0.35:
                                    overlaps_vinai = True
                                    break
                        if not overlaps_vinai:
                            fused_shapes.append(cs)
                            
                # 4. Chạy bộ lọc khử trùng lặp lồng khối xe tải & ghép cabin + thùng
                raw_items = []
                for s in fused_shapes:
                    raw_items.append({
                        "box": s["points"],
                        "conf": s.get("confidence", 80) / 100.0,
                        "label_name": s.get("label_name", ""),
                        "detected_name": s.get("label_name", ""),
                        "cvat_label_id": s.get("label_id"),
                        "occluded": s.get("occluded", False),
                        "occluded_level": s.get("occluded_level", "0"),
                        "truncated": s.get("truncated", "no"),
                        "can_review": s.get("can_review", "false"),
                        "type": s.get("type", "rectangle")
                    })
                cleaned_items = suppress_contained_and_duplicate_vehicles(raw_items, iou_thresh=iou)
                
                final_shapes = []
                for it in cleaned_items:
                    final_shapes.append({
                        "type": it.get("type", "rectangle"),
                        "frame": frame_number,
                        "label_id": it["cvat_label_id"],
                        "label_name": it["label_name"],
                        "confidence": int(it["conf"] * 100),
                        "points": it["box"],
                        "occluded": it["occluded"],
                        "occluded_level": it["occluded_level"],
                        "truncated": it["truncated"],
                        "can_review": it["can_review"],
                        "attributes": [],
                        "source": "manual"
                    })
                    
                t_end = time.time()
                return {
                    "status": "success",
                    "frame_number": frame_number,
                    "image_width": res_v["image_width"],
                    "image_height": res_v["image_height"],
                    "detected_count": len(final_shapes),
                    "model_used": f"Hybrid Ensemble (VinAI + {coco_m})",
                    "timing": {
                        "inference_ms": round(res_v["timing"]["inference_ms"] + res_c["timing"]["inference_ms"], 1),
                        "total_ms": round((t_end - t_start) * 1000, 1)
                    },
                    "shapes": final_shapes
                }
            elif has_vehicle_label and not has_moto_or_person and "vinai_vehicle_best.pt" in available:
                model_name = "vinai_vehicle_best.pt"
            elif "yolo11m.pt" in available:
                model_name = "yolo11m.pt"
            elif "yolo11s.pt" in available:
                model_name = "yolo11s.pt"
            else:
                model_name = "yolo11n.pt"

    inference_args = dict(
        img=img,
        model_name=model_name,
        task=task,
        conf=conf,
        iou=iou,
        imgsz=imgsz,
        minimize_points=minimize_points,
        frame_number=frame_number,
        parsed_mapping=parsed_mapping,
        name_to_cvat_id=name_to_cvat_id,
        guideline_rules=guideline_rules
    )
    res = (await run_in_threadpool(execute_model_inference, **inference_args)
           if parallel_pass is True else execute_model_inference(**inference_args))

    t_end = time.time()
    res["timing"]["total_ms"] = round((t_end - t_start) * 1000, 1)
    return res


# ==============================================================================
# Endpoint Chạy So Sánh 2 Model Song Song (A/B Testing & Ensemble)
# ==============================================================================
@app.post("/predict_ab")
async def predict_ab_models(
    request: Request,
    file: Optional[UploadFile] = File(None),
    model_a: str = Form("yolo11m.pt"),
    model_b: str = Form("vinai_vehicle_best.pt"),
    task_a: str = Form("detect"),
    task_b: str = Form("detect"),
    conf: float = Form(0.20),
    iou: float = Form(0.65),
    imgsz: int = Form(1280),
    frame_number: int = Form(0),
    label_mapping: Optional[str] = Form(None),
    guideline: Optional[str] = Form(None)
):
    """
    Runs Model A and Model B simultaneously on the same frame,
    providing individual outputs and an intelligent Ensemble fusion.
    """
    t_start = time.time()
    img = None
    guideline_rules = {}

    if file is not None:
        file_bytes = await file.read()
        img = decode_image_bytes(file_bytes)
    else:
        try:
            body = await request.json()
            if "image_base64" in body:
                img = decode_base64_image(body["image_base64"])
            if "model_a" in body:
                model_a = body["model_a"]
            if "model_b" in body:
                model_b = body["model_b"]
            if "conf" in body:
                conf = float(body["conf"])
            if "iou" in body:
                iou = float(body["iou"])
            if "imgsz" in body:
                imgsz = int(body["imgsz"])
            if "frame_number" in body:
                frame_number = int(body["frame_number"])
            if "label_mapping" in body:
                label_mapping = body["label_mapping"]
            if "guideline" in body and isinstance(body["guideline"], dict):
                guideline_rules = body["guideline"]
        except Exception:
            pass

    if img is None:
        raise HTTPException(status_code=400, detail="No image provided for A/B comparison.")

    parsed_mapping, name_to_cvat_id = parse_label_mapping_data(label_mapping)

    # Execute Model A
    res_a = execute_model_inference(
        img=img, model_name=model_a, task=task_a, conf=conf, iou=iou, imgsz=imgsz,
        frame_number=frame_number, parsed_mapping=parsed_mapping, name_to_cvat_id=name_to_cvat_id,
        guideline_rules=guideline_rules
    )

    # Execute Model B
    res_b = execute_model_inference(
        img=img, model_name=model_b, task=task_b, conf=conf, iou=iou, imgsz=imgsz,
        frame_number=frame_number, parsed_mapping=parsed_mapping, name_to_cvat_id=name_to_cvat_id,
        guideline_rules=guideline_rules
    )

    # Ensemble Fusion: Merge non-redundant boxes from Model A and Model B
    ensemble_shapes = list(res_a["shapes"])
    for s_b in res_b["shapes"]:
        b_pts = s_b.get("points")
        if not b_pts or len(b_pts) != 4:
            ensemble_shapes.append(s_b)
            continue

        # Check IoU against all existing shapes in ensemble
        bx1, by1, bx2, by2 = b_pts
        b_area = (bx2 - bx1) * (by2 - by1)
        is_dup = False
        for s_e in ensemble_shapes:
            e_pts = s_e.get("points")
            if not e_pts or len(e_pts) != 4:
                continue
            ex1, ey1, ex2, ey2 = e_pts
            e_area = (ex2 - ex1) * (ey2 - ey1)
            inter = max(0.0, min(bx2, ex2) - max(bx1, ex1)) * max(0.0, min(by2, ey2) - max(by1, ey1))
            iou_val = inter / (b_area + e_area - inter) if (b_area + e_area - inter) > 0 else 0
            if iou_val > 0.45 or (inter / b_area > 0.65):
                is_dup = True
                break

        if not is_dup:
            s_b_copy = dict(s_b)
            s_b_copy["source"] = f"model_b:{model_b}"
            ensemble_shapes.append(s_b_copy)

    t_end = time.time()

    return {
        "status": "success",
        "frame_number": frame_number,
        "total_ms": round((t_end - t_start) * 1000, 1),
        "model_a": {
            "name": model_a,
            "detected_count": len(res_a["shapes"]),
            "inference_ms": res_a["timing"]["inference_ms"],
            "shapes": res_a["shapes"]
        },
        "model_b": {
            "name": model_b,
            "detected_count": len(res_b["shapes"]),
            "inference_ms": res_b["timing"]["inference_ms"],
            "shapes": res_b["shapes"]
        },
        "ensemble": {
            "name": f"Hợp nhất ({model_a} + {model_b})",
            "detected_count": len(ensemble_shapes),
            "shapes": ensemble_shapes
        }
    }


# ==============================================================================
# HÀM KIỂM THỬ CHẤT LƯỢNG DỮ LIỆU & CÁC ENDPOINT DATA QA
# ==============================================================================
def audit_annotations(shapes: List[Dict[str, Any]], img_w: int = 1920, img_h: int = 1080) -> Dict[str, Any]:
    """
    Kiểm thử chất lượng dữ liệu nhãn (Data QA Audit):
    1. Phát hiện điểm trùng lặp (< 1.0px) - ngăn chặn lỗi CVAT API 400 invalid length
    2. Phát hiện mốc/box tràn viền (< 0 hoặc > W, H)
    3. Phát hiện đối tượng trùng lặp (IoU > 0.85)
    4. Phát hiện hình dị tật / diện tích siêu nhỏ (< 16px²)
    5. Đánh giá điểm chất lượng Data Health Score (0 - 100%)
    6. Tạo danh sách fixed_shapes đã tự động sửa lỗi
    """
    issues = []
    coincident_count = 0
    oob_count = 0
    dup_count = 0
    degen_count = 0
    low_conf_count = 0

    processed_shapes = []
    for s_idx, shape in enumerate(shapes):
        s_id = shape.get("id", s_idx + 1)
        stype = shape.get("type", "rectangle")
        pts = list(shape.get("points") or [])
        lbl = shape.get("label_name", f"label_{shape.get('label_id', 0)}")
        conf = shape.get("confidence")

        shape_has_error = False
        new_pts = []

        if conf is not None and conf < 30:
            low_conf_count += 1
            issues.append({
                "shape_id": s_id,
                "label": lbl,
                "type": "low_confidence",
                "severity": "warning",
                "message": f"Đối tượng '{lbl}' (ID: {s_id}) có độ tin cậy thấp ({conf}% < 30%)."
            })

        if stype == "rectangle" and len(pts) == 4:
            x1, y1, x2, y2 = pts
            w_box = abs(x2 - x1)
            h_box = abs(y2 - y1)
            area = w_box * h_box

            if area < 16.0 or w_box < 3.0 or h_box < 3.0:
                degen_count += 1
                shape_has_error = True
                issues.append({
                    "shape_id": s_id,
                    "label": lbl,
                    "type": "degenerate_shape",
                    "severity": "error",
                    "message": f"Hộp bao '{lbl}' (ID: {s_id}) có kích thước dị tật ({w_box:.1f}x{h_box:.1f}px, diện tích < 16px²)."
                })

            clipped_x1 = max(0.0, min(float(img_w), x1))
            clipped_y1 = max(0.0, min(float(img_h), y1))
            clipped_x2 = max(0.0, min(float(img_w), x2))
            clipped_y2 = max(0.0, min(float(img_h), y2))

            if clipped_x1 != x1 or clipped_y1 != y1 or clipped_x2 != x2 or clipped_y2 != y2:
                oob_count += 1
                issues.append({
                    "shape_id": s_id,
                    "label": lbl,
                    "type": "out_of_bounds",
                    "severity": "warning",
                    "message": f"Hộp bao '{lbl}' (ID: {s_id}) bị tràn ra ngoài khung ảnh [{img_w}x{img_h}]."
                })
            new_pts = [round(clipped_x1, 1), round(clipped_y1, 1), round(clipped_x2, 1), round(clipped_y2, 1)]

        elif stype in ("polygon", "polyline", "skeleton", "points") and len(pts) >= 2:
            if stype == "polygon" and len(pts) < 6:
                degen_count += 1
                shape_has_error = True
                issues.append({
                    "shape_id": s_id,
                    "label": lbl,
                    "type": "degenerate_shape",
                    "severity": "error",
                    "message": f"Đa giác '{lbl}' (ID: {s_id}) có dưới 3 đỉnh ({len(pts)//2} điểm)."
                })

            clean_pts = []
            has_coincident = False
            has_oob = False

            for i in range(0, len(pts), 2):
                px = float(pts[i])
                py = float(pts[i+1]) if i+1 < len(pts) else 0.0

                cx = max(0.0, min(float(img_w), px))
                cy = max(0.0, min(float(img_h), py))
                if cx != px or cy != py:
                    has_oob = True
                    px, py = cx, cy

                if clean_pts:
                    lx, ly = clean_pts[-2], clean_pts[-1]
                    dist = ((px - lx)**2 + (py - ly)**2)**0.5
                    if dist < 1.0:
                        has_coincident = True
                        px = round(px + 0.5, 1)
                        py = round(py + 0.5, 1)

                clean_pts.extend([round(px, 1), round(py, 1)])

            if has_coincident:
                coincident_count += 1
                issues.append({
                    "shape_id": s_id,
                    "label": lbl,
                    "type": "coincident_points",
                    "severity": "error",
                    "message": f"Hình {stype} '{lbl}' (ID: {s_id}) có các điểm trùng lặp (< 1.0px) gây lỗi CVAT API 400."
                })

            if has_oob:
                oob_count += 1
                issues.append({
                    "shape_id": s_id,
                    "label": lbl,
                    "type": "out_of_bounds",
                    "severity": "warning",
                    "message": f"Hình {stype} '{lbl}' (ID: {s_id}) có điểm nằm ngoài biên ảnh [{img_w}x{img_h}]."
                })

            new_pts = clean_pts
        else:
            new_pts = pts

        s_fixed = dict(shape)
        s_fixed["points"] = new_pts
        processed_shapes.append((s_fixed, shape_has_error))

    surviving_shapes = []
    for i, (s1, err1) in enumerate(processed_shapes):
        if err1 and s1.get("type") == "rectangle" and len(s1.get("points") or []) == 4:
            continue
        is_dup = False
        pts1 = s1.get("points") or []
        stype1 = s1.get("type", "rectangle")
        if stype1 == "rectangle" and len(pts1) == 4:
            for s2 in surviving_shapes:
                stype2 = s2.get("type", "rectangle")
                pts2 = s2.get("points") or []
                if stype2 == "rectangle" and len(pts2) == 4:
                    iou_val = box_iou(pts1, pts2)
                    if iou_val > 0.85:
                        is_dup = True
                        dup_count += 1
                        issues.append({
                            "shape_id": s1.get("id", i + 1),
                            "label": s1.get("label_name", ""),
                            "type": "duplicate_shape",
                            "severity": "warning",
                            "message": f"Hình '{s1.get('label_name')}' trùng lặp cao (IoU: {iou_val*100:.1f}%) với hình ID: {s2.get('id')}."
                        })
                        break
        if not is_dup:
            surviving_shapes.append(s1)

    fixed_shapes = surviving_shapes
    penalty = coincident_count * 15 + oob_count * 15 + dup_count * 10 + degen_count * 10 + low_conf_count * 5
    health_score = max(0, min(100, 100 - penalty))

    if health_score >= 90:
        grade = "EXCELLENT"
        grade_desc = "Dữ liệu xuất sắc, hoàn toàn sẵn sàng huấn luyện & nghiệm thu!"
    elif health_score >= 75:
        grade = "GOOD"
        grade_desc = "Dữ liệu tốt, có một số cảnh báo nhỏ có thể tự động sửa."
    elif health_score >= 50:
        grade = "NEEDS_FIX"
        grade_desc = "Dữ liệu có nhiều lỗi vi phạm (trùng điểm/tràn viền), cần chạy Auto-Fix."
    else:
        grade = "POOR"
        grade_desc = "Dữ liệu chất lượng thấp, cần kiểm tra và gán lại."

    error_count = coincident_count + degen_count
    warning_count = oob_count + dup_count + low_conf_count

    return {
        "status": "success",
        "health_score": health_score,
        "grade": grade,
        "grade_desc": grade_desc,
        "total_shapes": len(shapes),
        "valid_shapes": max(0, len(shapes) - error_count),
        "error_count": error_count,
        "warning_count": warning_count,
        "metrics": {
            "coincident_points": coincident_count,
            "out_of_bounds": oob_count,
            "duplicate_shapes": dup_count,
            "degenerate_shapes": degen_count,
            "low_confidence": low_conf_count
        },
        "issues": issues,
        "fixed_shapes": fixed_shapes,
        "summary": f"Điểm chất lượng: {health_score}/100 ({grade}). Phát hiện {error_count} lỗi và {warning_count} cảnh báo."
    }


# =====================================================================
# UNIVERSAL AUTOQC & SELF-HEALING FRAMEWORK ENGINE (v2.11.0)
# Dựa trên Kiến trúc Báo cáo Nghiên cứu Kỹ thuật 6 Lớp:
# - Cửa chặn Chất lượng Gate: RELEASE (0), HOLD (10), REWORK (20)
# - Động cơ Kiểm thử 3 Tầng: Tier 1 (Hình thức), Tier 2 (Entropy phân bố), Tier 3 (Model Cross-check)
# - Tự chữa lành an toàn (Self-Healing) có Nhật ký Kiểm toán Bất biến (Audit Trail)
# - Hàng đợi Duyệt Thông minh (Review Queue) xếp hạng theo Risk Scoring
# =====================================================================

def evaluate_quality_gate(errors_count: int, warnings_count: int, total_samples: int, reviewed_budget: int = 50, hold_threshold: float = 0.10) -> Dict[str, Any]:
    """
    Quyết định Cửa chặn Chất lượng Dữ liệu (Quality Gate Decision):
    - REWORK (Exit 20): Nếu còn bất kỳ lỗi nghiêm trọng ERROR > 0.
    - HOLD (Exit 10): Nếu không có ERROR nhưng tỉ lệ cảnh báo WARN chưa duyệt >= hold_threshold.
    - RELEASE (Exit 0): Dữ liệu sạch, an toàn tuyệt đối để huấn luyện mô hình.
    """
    safe_samples = max(1, total_samples)
    residual_warn_count = max(0, warnings_count - reviewed_budget)
    residual_warn_ratio = round(residual_warn_count / safe_samples, 4)

    if errors_count > 0:
        gate_status = "REWORK"
        exit_code = 20
        badge_color = "#ef4444"
        explanation = f"Chặn xuất bản! Còn {errors_count} lỗi vi phạm hình thức nghiêm trọng (ERROR). Yêu cầu sửa lỗi hoặc kích hoạt Tự chữa lành (Self-Healing)."
    elif residual_warn_ratio >= hold_threshold:
        gate_status = "HOLD"
        exit_code = 10
        badge_color = "#f59e0b"
        explanation = f"Tạm giữ (HOLD)! Tỉ lệ cảnh báo chưa duyệt ({residual_warn_ratio*100:.1f}%) vượt ngưỡng an toàn ({hold_threshold*100:.1f}%). Cần chuyên viên duyệt thêm {residual_warn_count} mẫu rủi ro hoặc tăng ngân sách duyệt."
    else:
        gate_status = "RELEASE"
        exit_code = 0
        badge_color = "#16a34a"
        explanation = f"Đạt chuẩn xuất xưởng (RELEASE)! 0 lỗi nghiêm trọng và tỉ lệ cảnh báo tồn đọng ({residual_warn_ratio*100:.1f}%) nằm trong phạm vi an toàn (< {hold_threshold*100:.1f}%)."

    return {
        "gate_status": gate_status,
        "exit_code": exit_code,
        "badge_color": badge_color,
        "explanation": explanation,
        "total_samples": total_samples,
        "errors_count": errors_count,
        "warnings_count": warnings_count,
        "reviewed_budget": reviewed_budget,
        "residual_warn_count": residual_warn_count,
        "residual_warn_ratio_pct": round(residual_warn_ratio * 100, 1),
        "hold_threshold_pct": round(hold_threshold * 100, 1)
    }


def calculate_class_distribution_and_entropy(all_shapes: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Tier 2: Thống kê Phân phối Lớp và Tính chỉ số Mất cân bằng Lớp (Class Imbalance Index):
    Sử dụng Độ hỗn loạn Entropy chuẩn hóa: H_norm = -1/ln(C) * sum(p_c * ln(p_c)).
    """
    import math
    counts = {}
    for s in all_shapes:
        lbl = s.get("label_name") or f"label_{s.get('label_id', 'unknown')}"
        counts[lbl] = counts.get(lbl, 0) + 1

    total = sum(counts.values())
    if total == 0:
        return {
            "total_objects": 0,
            "unique_classes": 0,
            "distribution": {},
            "normalized_entropy": 1.0,
            "imbalance_status": "EMPTY",
            "imbalance_desc": "Chưa có nhãn đối tượng nào trong tập dữ liệu.",
            "rare_classes": []
        }

    c_count = len(counts)
    dist = {}
    rare_classes = []
    h_val = 0.0

    for lbl, cnt in counts.items():
        p_c = cnt / total
        dist[lbl] = {
            "count": cnt,
            "percentage": round(p_c * 100, 2)
        }
        if p_c > 0:
            h_val -= p_c * math.log(p_c)
        if p_c < 0.01 and total >= 50:  # Dưới 1% trong tập dữ liệu đủ lớn
            rare_classes.append(lbl)

    if c_count > 1:
        h_norm = round(h_val / math.log(c_count), 3)
    else:
        h_norm = 1.0

    if h_norm >= 0.85:
        imbalance_status = "BALANCED"
        imbalance_desc = "Phân bổ các lớp rất đồng đều và lành mạnh."
    elif h_norm >= 0.60:
        imbalance_status = "MODERATE"
        imbalance_desc = "Mất cân bằng nhẹ giữa các lớp phổ biến và lớp phụ."
    else:
        imbalance_status = "SEVERE_IMBALANCE"
        imbalance_desc = "Mất cân bằng nghiêm trọng! Có lớp chiếm đa số áp đảo."

    return {
        "total_objects": total,
        "unique_classes": c_count,
        "distribution": dist,
        "normalized_entropy": h_norm,
        "imbalance_status": imbalance_status,
        "imbalance_desc": imbalance_desc,
        "rare_classes": rare_classes
    }


def calculate_sample_risk_score(issues: List[Dict[str, Any]], has_rare_class: bool = False) -> float:
    """
    Tính điểm Rủi ro Tổng hợp (Risk Scoring) cho 1 Frame / Sample:
    RiskScore = sum(W(code) * (1 + Conf)) * beta(ClassRarity)
    """
    weights = {
        "needs_label": 10.0,
        "possible_wrong_class": 3.0,
        "possible_missing": 2.0,
        "possible_false_pos": 2.0,
        "coincident_points": 2.5,
        "out_of_bounds": 1.5,
        "duplicate_shape": 1.5,
        "degenerate_shape": 2.0,
        "possible_loose_box": 1.5,
        "low_confidence": 0.5
    }

    score = 0.0
    for iss in issues:
        itype = iss.get("type", "unknown").lower()
        w = weights.get(itype, 1.0)
        conf = iss.get("confidence", 80.0) / 100.0
        score += w * (1.0 + conf)

    beta = 1.5 if has_rare_class else 1.0
    return round(score * beta, 2)


def audit_full_job_annotations(
    frames_dict: Dict[str, List[Dict[str, Any]]],
    hold_threshold: float = 0.10,
    reviewed_budget: int = 50,
    img_w: int = 1920,
    img_h: int = 1080,
    contract_preset: str = "day10_standard",
    contract_yaml: Optional[str] = None,
    frame_dimensions: Optional[Dict[str, Dict[str, int]]] = None
) -> Dict[str, Any]:
    """
    Thực hiện Universal AutoQC toàn diện cho toàn bộ Job CVAT:
    1. Chạy Tier 1 trên từng frame theo kích thước chuẩn xác từng frame (frame_dimensions).
    2. Chạy Tier 2 tổng hợp toàn Job (thống kê lớp, entropy, lớp hiếm).
    3. Thẩm định theo chuẩn ODCS v3.2 Data Contract & Pandera Schema Engine.
    4. Tính Risk Score cho từng Frame và lập Hàng đợi Duyệt (Review Queue) ưu tiên Top-K.
    5. Đánh giá Cửa chặn Gate (RELEASE / HOLD / REWORK) kèm lý giải định lượng SLA.
    6. Xuất cấu trúc dữ liệu biểu đồ trực quan (visual_charts) cho giao diện người dùng.
    """
    all_shapes = []
    frame_results = {}
    total_errors = 0
    total_warnings = 0
    clean_frames_count = 0

    # Khởi tạo Động cơ Hợp đồng Dữ liệu ODCS v3.2
    contract_engine = DataContractEngine(contract_yaml_or_dict=contract_yaml, preset_id=contract_preset)

    for f_key, s_list in frames_dict.items():
        all_shapes.extend(s_list)
        f_w = img_w
        f_h = img_h
        if frame_dimensions and str(f_key) in frame_dimensions:
            f_w = int(frame_dimensions[str(f_key)].get("width", img_w))
            f_h = int(frame_dimensions[str(f_key)].get("height", img_h))

        f_audit = audit_annotations(s_list, f_w, f_h)
        f_err = f_audit.get("error_count", 0)
        f_warn = f_audit.get("warning_count", 0)

        total_errors += f_err
        total_warnings += f_warn
        if f_err == 0 and f_warn == 0:
            clean_frames_count += 1

        frame_results[f_key] = {
            "frame": f_key,
            "shapes_count": len(s_list),
            "health_score": f_audit.get("health_score", 100),
            "error_count": f_err,
            "warning_count": f_warn,
            "issues": f_audit.get("issues", []),
            "fixed_shapes": f_audit.get("fixed_shapes", [])
        }

    # Thẩm định nâng cao bằng Pandera Schema Engine & ODCS SLA
    is_compliant, contract_violations, contract_summary = contract_engine.validate_shapes_with_pandera(
        all_shapes, img_w, img_h, frame_dimensions=frame_dimensions
    )

    # Đưa các vi phạm contract vào frame_results tương ứng nếu chưa có
    for cv in contract_violations:
        f_str = str(cv.get("frame", 0))
        if f_str in frame_results:
            existing_msgs = [it.get("message") for it in frame_results[f_str]["issues"]]
            msg = cv.get("message", cv.get("description", "Vi phạm Data Contract"))
            if msg not in existing_msgs:
                frame_results[f_str]["issues"].append({
                    "severity": cv.get("severity", "WARNING"),
                    "rule": cv.get("rule", "ODCS_CONTRACT"),
                    "message": msg,
                    "shape_id": cv.get("shape_id")
                })
                if cv.get("severity") == "ERROR":
                    frame_results[f_str]["error_count"] += 1
                    total_errors += 1
                else:
                    frame_results[f_str]["warning_count"] += 1
                    total_warnings += 1

    # Tier 2: Thống kê lớp
    tier2_stats = calculate_class_distribution_and_entropy(all_shapes)
    rare_set = set(tier2_stats.get("rare_classes", []))

    # Tính Risk Score & Review Queue
    review_queue = []
    for f_key, f_data in frame_results.items():
        f_shapes = frames_dict.get(f_key, [])
        has_rare = any(s.get("label_name") in rare_set for s in f_shapes)
        r_score = calculate_sample_risk_score(f_data["issues"], has_rare_class=has_rare)
        f_data["risk_score"] = r_score

        if f_data["error_count"] > 0 or f_data["warning_count"] > 0:
            primary_issue = f_data["issues"][0]["message"] if f_data["issues"] else "Nghi ngờ sai lệch"
            review_queue.append({
                "frame": f_key,
                "risk_score": r_score,
                "error_count": f_data["error_count"],
                "warning_count": f_data["warning_count"],
                "health_score": f_data["health_score"],
                "primary_issue": primary_issue,
                "issues": f_data["issues"]
            })

    review_queue.sort(key=lambda x: x["risk_score"], reverse=True)

    # Đánh giá Cửa chặn Quality Gate dựa trên ODCS v3.2 Contract Engine
    total_frames = max(1, len(frames_dict))
    pass_rate = round(clean_frames_count / total_frames * 100, 1)

    gate_decision = contract_engine.evaluate_quality_gate({
        "error_rate_pct": contract_summary.get("error_rate_pct", round(total_errors / max(1, len(all_shapes)) * 100, 2)),
        "warning_rate_pct": contract_summary.get("warning_rate_pct", round(total_warnings / max(1, len(all_shapes)) * 100, 2)),
        "total_frames": total_frames,
        "clean_frames": clean_frames_count,
        "reviewed_budget": reviewed_budget
    })

    return {
        "status": "success",
        "quality_gate": gate_decision,
        "data_contract": {
            "title": contract_engine.info.get("title", "ODCS v3.2 Data Contract"),
            "version": contract_engine.info.get("version", "1.0.0"),
            "owner": contract_engine.info.get("owner", "Team A-005"),
            "engine": contract_summary.get("engine", "Pandera + ODCS v3.2"),
            "is_compliant": is_compliant,
            "sla_checks": gate_decision.get("sla_checks", []),
            "contract_violations_count": len(contract_violations)
        },
        "summary": {
            "total_frames": total_frames,
            "clean_frames": clean_frames_count,
            "pass_rate_pct": pass_rate,
            "total_errors": total_errors,
            "total_warnings": total_warnings,
            "total_shapes": len(all_shapes),
            "flagged_frames_count": len(review_queue)
        },
        "tier2_distribution": tier2_stats,
        "visual_charts": {
            "class_distribution": contract_summary.get("class_distribution", []),
            "frame_trends": [
                {
                    "frame": int(f_k),
                    "error_count": frame_results[str(f_k)]["error_count"],
                    "warning_count": frame_results[str(f_k)]["warning_count"],
                    "health_score": frame_results[str(f_k)]["health_score"],
                    "shapes_count": frame_results[str(f_k)]["shapes_count"]
                }
                for f_k in sorted([int(k) for k in frame_results.keys()])
            ],
            "entropy": tier2_stats.get("normalized_entropy", 1.0),
            "imbalance_status": tier2_stats.get("imbalance_status", "BALANCED")
        },
        "review_queue": review_queue[:reviewed_budget],
        "frame_details": frame_results
    }


def execute_job_self_healing(
    frames_dict: Dict[str, List[Dict[str, Any]]],
    img_w: int = 1920,
    img_h: int = 1080,
    frame_dimensions: Optional[Dict[str, Dict[str, int]]] = None
) -> Dict[str, Any]:
    """
    Thực hiện Tự chữa lành an toàn (Self-Healing) trên toàn bộ Job và sinh file kiểm toán bất biến (Audit Trail):
    - Cắt box/points về biên an toàn của từng frame [0, f_w] và [0, f_h].
    - Nắn các điểm skeleton trùng lặp (< 1.0px) bằng cách cộng +0.5px.
    - Loại bỏ các box trùng lặp cao (> 0.85 IoU).
    - Sinh Audit Trail CSV theo chuẩn Day 09.
    """
    import datetime
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    audit_rows = ["timestamp,frame,shape_id,label,action,before,after,rule_applied"]

    fixed_frames = {}
    total_fixed_actions = 0

    for f_key, s_list in frames_dict.items():
        f_w = img_w
        f_h = img_h
        if frame_dimensions and str(f_key) in frame_dimensions:
            f_w = int(frame_dimensions[str(f_key)].get("width", img_w))
            f_h = int(frame_dimensions[str(f_key)].get("height", img_h))

        audit_res = audit_annotations(s_list, f_w, f_h)
        fixed_s = audit_res.get("fixed_shapes", [])
        fixed_frames[f_key] = fixed_s

        for iss in audit_res.get("issues", []):
            total_fixed_actions += 1
            audit_rows.append(f'"{now_iso}",{f_key},{iss.get("shape_id", "N/A")},"{iss.get("label", "N/A")}","{iss.get("type", "fix")}","[violation]","[fixed]","AutoQC_{iss.get("type", "rule")}"')

    audit_csv = "\n".join(audit_rows)
    return {
        "status": "success",
        "total_fixes": total_fixed_actions,
        "fixed_frames": fixed_frames,
        "audit_trail_csv": audit_csv
    }


@app.get("/qa/contract/presets")
async def api_get_contract_presets():
    """Lấy danh sách các preset hợp đồng dữ liệu chuẩn ODCS v3.2."""
    return {
        "status": "success",
        "presets": list(PRESET_CONTRACTS.values()),
        "has_pandera": HAS_PANDERA
    }


@app.get("/qa/contract/download/{preset_id}")
async def api_download_contract_preset(preset_id: str):
    """Tải tệp hợp đồng dữ liệu chuẩn ODCS v3.2 dạng .yaml về máy."""
    from fastapi.responses import PlainTextResponse
    preset = PRESET_CONTRACTS.get(preset_id, PRESET_CONTRACTS.get("job33_traffic"))
    if not preset:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy preset '{preset_id}'")
    filename = f"datacontract_{preset_id}.yaml"
    return PlainTextResponse(
        content=preset["yaml"],
        media_type="application/x-yaml",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@app.post("/qa/contract/validate")
async def api_validate_contract(request: Request):
    """Thẩm định tính hợp lệ của tệp YAML hợp đồng ODCS v3.2 tải lên."""
    try:
        body = await request.json()
        raw_yaml = body.get("yaml", "")
        engine = DataContractEngine(contract_yaml_or_dict=raw_yaml)
        return {
            "status": "success",
            "is_valid": True,
            "info": engine.info,
            "quality_sla": engine.quality_sla,
            "policy": engine.quality_gate_policy
        }
    except Exception as e:
        return {
            "status": "error",
            "is_valid": False,
            "message": str(e)
        }


@app.post("/qa/job/audit")
async def api_qa_job_audit(request: Request):
    """
    API Kiểm thử Toàn diện Toàn Job (Universal AutoQC Live Job):
    Chạy 3 Tier (Cú pháp, Phân phối Entropy, Đánh giá rủi ro) kết hợp
    ODCS v3.2 Data Contract & Pandera Schema Engine để trả về Cửa chặn Gate (Release / Hold / Rework).
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    frames = body.get("frames", {})
    hold_thresh = float(body.get("hold_threshold", 0.10))
    budget = int(body.get("reviewer_budget", 50))
    img_w = int(body.get("image_width", 1920))
    img_h = int(body.get("image_height", 1080))
    contract_preset = str(body.get("contract_preset", "job33_traffic"))
    contract_yaml = body.get("contract_yaml", None)
    frame_dimensions = body.get("frame_dimensions", None)

    return audit_full_job_annotations(
        frames_dict=frames,
        hold_threshold=hold_thresh,
        reviewed_budget=budget,
        img_w=img_w,
        img_h=img_h,
        contract_preset=contract_preset,
        contract_yaml=contract_yaml,
        frame_dimensions=frame_dimensions
    )


@app.post("/qa/job/self_heal")
async def api_qa_job_self_heal(request: Request):
    """
    API Tự chữa lành an toàn (Self-Healing) toàn Job:
    Áp dụng nắn tọa độ, cắt tràn viền, triệt tiêu trùng lặp và xuất Audit Trail bất biến.
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    frames = body.get("frames", {})
    img_w = int(body.get("image_width", 1920))
    img_h = int(body.get("image_height", 1080))
    frame_dimensions = body.get("frame_dimensions", None)

    return execute_job_self_healing(
        frames_dict=frames,
        img_w=img_w,
        img_h=img_h,
        frame_dimensions=frame_dimensions
    )


@app.post("/qa/audit")
async def api_qa_audit(request: Request):
    """
    API Kiểm thử chất lượng dữ liệu nhãn (Data QA Audit):
    Quét và phát hiện các lỗi sai hình học, trùng lặp, tràn biên và trả về phiên bản fixed.
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    shapes = body.get("shapes", [])
    img_w = int(body.get("image_width", 1920))
    img_h = int(body.get("image_height", 1080))
    return audit_annotations(shapes, img_w, img_h)


@app.post("/qa/benchmark")
async def api_qa_benchmark(
    request: Request,
    file: Optional[UploadFile] = File(None),
    model_name: str = Form("auto"),
    task: str = Form("detect"),
    conf: float = Form(0.20),
    iou: float = Form(0.65),
    imgsz: int = Form(1280),
    frame_number: int = Form(0),
    ground_truth: Optional[str] = Form(None)
):
    """
    API Chạy kiểm thử đo benchmark năng lực mô hình trên frame dữ liệu:
    Đo tốc độ phản hồi (Latency ms, FPS), đếm số đối tượng, và so sánh với Ground Truth.
    """
    t_start = time.time()
    img = None
    if file is not None:
        file_bytes = await file.read()
        img = decode_image_bytes(file_bytes)
    else:
        try:
            body = await request.json()
            if "image" in body:
                img = decode_base64_image(body["image"])
            model_name = body.get("model_name", model_name)
            task = body.get("task", task)
            conf = float(body.get("conf", conf))
            iou = float(body.get("iou", iou))
            imgsz = int(body.get("imgsz", imgsz))
            ground_truth = body.get("ground_truth", ground_truth)
        except Exception:
            pass

    if img is None:
        raise HTTPException(status_code=400, detail="No valid image provided for benchmark")

    inference_res = execute_model_inference(
        img=img,
        model_name=model_name,
        task=task,
        conf=conf,
        iou=iou,
        imgsz=imgsz,
        frame_number=frame_number
    )
    t_end = time.time()
    total_ms = round((t_end - t_start) * 1000, 1)
    latency_ms = inference_res.get("timing", {}).get("inference_ms", total_ms)
    fps = round(1000.0 / max(latency_ms, 1.0), 1)

    pred_shapes = inference_res.get("shapes", [])

    confs = [s.get("confidence") for s in pred_shapes if s.get("confidence") is not None]
    conf_summary = {
        "min": min(confs) if confs else 0,
        "max": max(confs) if confs else 0,
        "avg": round(sum(confs) / len(confs), 1) if confs else 0
    }

    gt_comparison = None
    if ground_truth:
        try:
            gt_shapes = json.loads(ground_truth) if isinstance(ground_truth, str) else ground_truth
            if isinstance(gt_shapes, list) and gt_shapes:
                ious = []
                tp, fp, fn = 0, 0, 0
                matched_gt = set()

                for ps in pred_shapes:
                    pb = ps.get("points") or []
                    best_iou = 0.0
                    best_gt_idx = -1
                    if ps.get("type") == "rectangle" and len(pb) == 4:
                        for g_idx, gs in enumerate(gt_shapes):
                            gb = gs.get("points") or []
                            if gs.get("type") == "rectangle" and len(gb) == 4:
                                i_val = box_iou(pb, gb)
                                if i_val > best_iou:
                                    best_iou = i_val
                                    best_gt_idx = g_idx
                    if best_iou >= 0.5:
                        tp += 1
                        matched_gt.add(best_gt_idx)
                        ious.append(best_iou)
                    else:
                        fp += 1

                fn = len(gt_shapes) - len(matched_gt)
                precision = round(tp / (tp + fp) * 100, 1) if (tp + fp) > 0 else 0.0
                recall = round(tp / (tp + fn) * 100, 1) if (tp + fn) > 0 else 0.0
                mean_iou = round(float(np.mean(ious)) * 100, 1) if ious else 0.0

                gt_comparison = {
                    "ground_truth_count": len(gt_shapes),
                    "true_positives": tp,
                    "false_positives": fp,
                    "false_negatives": fn,
                    "precision_pct": precision,
                    "recall_pct": recall,
                    "mean_iou_pct": mean_iou
                }
        except Exception as comp_err:
            print(f"[AutoCVAT Server] Benchmark GT comparison notice: {comp_err}")

    return {
        "status": "success",
        "model_used": inference_res.get("model_used", model_name),
        "task": task,
        "latency_ms": latency_ms,
        "fps_equivalent": fps,
        "total_ms": total_ms,
        "detected_count": len(pred_shapes),
        "confidence_summary": conf_summary,
        "ground_truth_comparison": gt_comparison,
        "shapes": pred_shapes
    }


def parse_and_evaluate_golden_dataset(
    zip_bytes: bytes,
    model_name: str = "yolo11_face_dms.pt",
    task: str = "detect",
    conf: float = 0.25,
    iou_thresh: float = 0.50,
    max_images: int = 100,
    contract_preset: str = "day10_standard",
    contract_yaml: Optional[str] = None,
    strict: bool = True,
    expected_sha256: Optional[str] = None,
    use_cocoeval: bool = True,
) -> Dict[str, Any]:
    """
    Giải nén và đánh giá mô hình dựa trên tệp Golden Dataset (.zip).
    Tự động hỗ trợ các định dạng:
    1. CVAT XML 1.1 (annotations.xml + images/ hoặc ảnh cùng cấp)
    2. COCO JSON (annotations/*.json + images/)
    3. YOLO Format (labels/*.txt + images/)
    """
    import zipfile
    import io
    import xml.etree.ElementTree as ET

    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        namelist = zf.namelist()
        dataset_format = "Unknown"
        image_annotations = {}
        image_bytes_map = {}

        img_extensions = ('.jpg', '.jpeg', '.png', '.bmp', '.webp')
        for name in namelist:
            if name.lower().endswith(img_extensions) and not name.startswith("__MACOSX"):
                base_img_name = os.path.basename(name)
                content = zf.read(name)
                image_bytes_map[base_img_name] = content
                image_bytes_map[name] = content

        has_cvat_xml = any(name.endswith("annotations.xml") for name in namelist)
        coco_json_files = [n for n in namelist if n.endswith(".json") and not n.startswith("__MACOSX")]
        has_coco_json = len(coco_json_files) > 0 and not has_cvat_xml

        if has_cvat_xml:
            dataset_format = "CVAT XML 1.1"
            xml_path = [n for n in namelist if n.endswith("annotations.xml")][0]
            xml_data = zf.read(xml_path).decode("utf-8", errors="ignore")
            root = ET.fromstring(xml_data)
            for img_tag in root.findall(".//image"):
                img_name = img_tag.get("name", "")
                base_name = os.path.basename(img_name)
                gt_list = []
                for box in img_tag.findall(".//box"):
                    lbl = box.get("label", "object")
                    xtl = float(box.get("xtl", 0))
                    ytl = float(box.get("ytl", 0))
                    xbr = float(box.get("xbr", 0))
                    ybr = float(box.get("ybr", 0))
                    gt_list.append({"label": lbl, "box": [xtl, ytl, xbr, ybr], "type": "rectangle"})
                for poly in img_tag.findall(".//polygon"):
                    lbl = poly.get("label", "object")
                    pts_str = poly.get("points", "")
                    pts = []
                    for pair in pts_str.split(";"):
                        if "," in pair:
                            pts.extend([float(v) for v in pair.split(",")])
                    if pts:
                        xs = pts[0::2]
                        ys = pts[1::2]
                        box_equiv = [min(xs), min(ys), max(xs), max(ys)]
                        gt_list.append({"label": lbl, "box": box_equiv, "poly_points": pts, "type": "polygon"})
                for pts_tag in img_tag.findall(".//points"):
                    lbl = pts_tag.get("label", "object")
                    pts_str = pts_tag.get("points", "")
                    pts = []
                    for pair in pts_str.split(";"):
                        if "," in pair:
                            pts.extend([float(v) for v in pair.split(",")])
                    if pts:
                        xs = pts[0::2]
                        ys = pts[1::2]
                        box_equiv = [min(xs), min(ys), max(xs), max(ys)]
                        gt_list.append({"label": lbl, "box": box_equiv, "raw_points": pts, "type": "points"})
                for skel in img_tag.findall(".//skeleton"):
                    lbl = skel.get("label", "object")
                    all_pts = []
                    for p in skel.findall(".//points"):
                        pts_str = p.get("points", "")
                        for pair in pts_str.split(";"):
                            if "," in pair:
                                all_pts.extend([float(v) for v in pair.split(",")])
                    if all_pts:
                        xs = all_pts[0::2]
                        ys = all_pts[1::2]
                        box_equiv = [min(xs), min(ys), max(xs), max(ys)]
                        gt_list.append({"label": lbl, "box": box_equiv, "raw_points": all_pts, "type": "skeleton"})

                image_annotations[base_name] = gt_list

        elif has_coco_json:
            dataset_format = "COCO JSON"
            json_path = coco_json_files[0]
            coco_data = json.loads(zf.read(json_path).decode("utf-8", errors="ignore"))
            cat_map = {c["id"]: c.get("name", "object") for c in coco_data.get("categories", [])}
            img_id_to_name = {img["id"]: os.path.basename(img.get("file_name", "")) for img in coco_data.get("images", [])}
            for ann in coco_data.get("annotations", []):
                i_id = ann.get("image_id")
                b_name = img_id_to_name.get(i_id)
                if not b_name: continue
                bbox = ann.get("bbox", [])
                if len(bbox) == 4:
                    x1, y1, w, h = bbox
                    x2, y2 = x1 + w, y1 + h
                    lbl = cat_map.get(ann.get("category_id"), "object")
                    if b_name not in image_annotations:
                        image_annotations[b_name] = []
                    image_annotations[b_name].append({"label": lbl, "box": [x1, y1, x2, y2], "type": "rectangle"})

        else:
            txt_files = [n for n in namelist if n.endswith(".txt") and not n.startswith("__MACOSX") and not n.endswith("classes.txt")]
            if txt_files:
                dataset_format = "YOLO TXT"
                classes = []
                for cf in namelist:
                    if cf.endswith("classes.txt") or cf.endswith("obj.names"):
                        classes = [c.strip() for c in zf.read(cf).decode("utf-8", errors="ignore").splitlines() if c.strip()]
                        break
                for tf in txt_files:
                    stem = Path(tf).stem if 'Path' in globals() else os.path.splitext(os.path.basename(tf))[0]
                    txt_lines = zf.read(tf).decode("utf-8", errors="ignore").splitlines()
                    gt_list = []
                    for line in txt_lines:
                        parts = line.strip().split()
                        if len(parts) >= 5:
                            cls_id = int(parts[0])
                            lbl = classes[cls_id] if cls_id < len(classes) else f"class_{cls_id}"
                            xc, yc, w, h = [float(v) for v in parts[1:5]]
                            gt_list.append({"label": lbl, "norm_box": [xc, yc, w, h], "type": "rectangle"})
                    for ext in img_extensions:
                        candidate = f"{stem}{ext}"
                        if candidate in image_bytes_map:
                            image_annotations[candidate] = gt_list
                            break
            else:
                dataset_format = "Folder of Images"

    target_images = [img_name for img_name in image_annotations.keys() if img_name in image_bytes_map]
    if not target_images:
        target_images = list(image_bytes_map.keys())[:max_images]
    else:
        target_images = target_images[:max_images]

    if not target_images:
        raise ValueError("Không tìm thấy tệp ảnh nào hợp lệ trong file zip Golden Dataset.")

    # Fail-closed model identity verification before benchmark execution.
    load_model(model_name, strict=strict, expected_sha256=expected_sha256)
    identity = get_cached_model_identity(model_name) or {
        "model_requested": model_name,
        "model_resolved": model_name,
        "weights_sha256": None,
        "class_names": {},
        "fallback_used": False,
    }

    eval_records = []
    for img_name in target_images:
        raw_bytes = image_bytes_map[img_name]
        img = decode_image_bytes(raw_bytes)
        h_img, w_img = img.shape[:2]

        t0 = time.time()
        inference_res = execute_model_inference(
            img=img,
            model_name=model_name,
            task=task,
            conf=conf,
            iou=iou_thresh
        )
        lat_ms = (time.time() - t0) * 1000.0

        pred_shapes = inference_res.get("shapes", [])
        pred_items = []
        for p in pred_shapes:
            p_box = p.get("points") or []
            if len(p_box) == 4:
                pred_items.append({
                    "label": (p.get("label_name") or "object").lower(),
                    "box": p_box,
                    "score": p.get("confidence", 0.0),
                })

        gt_raw = image_annotations.get(img_name, [])
        gt_items = []
        for g in gt_raw:
            lbl = g["label"].lower()
            if "norm_box" in g:
                xc, yc, w_b, h_b = g["norm_box"]
                x1 = (xc - w_b / 2.0) * w_img
                y1 = (yc - h_b / 2.0) * h_img
                x2 = (xc + w_b / 2.0) * w_img
                y2 = (yc + h_b / 2.0) * h_img
                gt_items.append({"label": lbl, "box": [x1, y1, x2, y2]})
            elif "box" in g:
                gt_items.append({"label": lbl, "box": g["box"]})
            else:
                gt_items.append({"label": lbl, "box": [0, 0, 0, 0]})

        eval_records.append({
            "image_id": img_name,
            "width": w_img,
            "height": h_img,
            "gts": gt_items,
            "preds": pred_items,
            "latency_ms": lat_ms,
        })

    eval_result = evaluate_detections(eval_records, iou_thresh=iou_thresh, use_cocoeval=use_cocoeval)
    metrics_summary = eval_result["metrics"]
    per_class_table = eval_result["per_class"]
    worst_cases = eval_result["worst_cases"]
    all_fn = metrics_summary.get("fn", 0)
    total_gt = metrics_summary.get("total_gt", 0)

    # Đánh giá Cửa chặn Chất lượng Quality Gate dựa trên ODCS v3.2 Data Contract Engine
    contract_engine = DataContractEngine(contract_yaml_or_dict=contract_yaml, preset_id=contract_preset)
    gate_decision = contract_engine.evaluate_quality_gate(
        audit_summary={"error_rate_pct": round(all_fn / max(1, total_gt) * 100, 1) if total_gt > 0 else 0.0},
        golden_metrics=metrics_summary
    )

    return {
        "status": "success",
        "dataset_format": dataset_format,
        "model_used": identity.get("model_resolved", model_name),
        "model_requested": identity.get("model_requested", model_name),
        "model_resolved": identity.get("model_resolved", model_name),
        "weights_sha256": identity.get("weights_sha256"),
        "class_names": identity.get("class_names", {}),
        "fallback_used": identity.get("fallback_used", False),
        "quality_gate": gate_decision,
        "data_contract": {
            "title": contract_engine.info.get("title", "ODCS v3.2 Data Contract"),
            "version": contract_engine.info.get("version", "1.0.0"),
            "owner": contract_engine.info.get("owner", "Team A-005"),
            "status": gate_decision.get("status", "COMPLIANT"),
            "sla_checks": gate_decision.get("sla_checks", [])
        },
        "metrics": metrics_summary,
        "per_class": per_class_table,
        "worst_cases": worst_cases
    }


@app.post("/qa/golden_dataset/evaluate")
async def api_evaluate_golden_dataset(
    file: UploadFile = File(...),
    model_name: str = Form("yolo11_face_dms.pt"),
    task: str = Form("detect"),
    conf: float = Form(0.25),
    iou_thresh: float = Form(0.50),
    max_images: int = Form(100),
    contract_preset: str = Form("day10_standard"),
    contract_yaml: Optional[str] = Form(None),
    strict: bool = Form(True),
    expected_sha256: Optional[str] = Form(None),
):
    """
    API Kiểm thử mô hình toàn diện dựa trên Golden Dataset (Dataset chuẩn đã gán nhãn, nén tệp zip):
    Giải nén, tự động nhận diện định dạng (CVAT XML, YOLO, COCO), chạy mô hình và tính toán
    AP@50 (COCOeval hoặc N/A), Precision, Recall, F1, Mean IoU và bảng per-class metrics.
    """
    try:
        zip_bytes = await file.read()
        if not zip_bytes or len(zip_bytes) < 22:
            raise HTTPException(status_code=400, detail="Tệp tải lên không phải là file .zip hợp lệ.")

        res = parse_and_evaluate_golden_dataset(
            zip_bytes=zip_bytes,
            model_name=model_name,
            task=task,
            conf=conf,
            iou_thresh=iou_thresh,
            max_images=max_images,
            contract_preset=contract_preset,
            contract_yaml=contract_yaml,
            strict=strict,
            expected_sha256=expected_sha256,
        )
        return res
    except HTTPException:
        raise
    except ModelWeightsNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ModelIdentityMismatchError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except Exception as e:
        print(f"[AutoCVAT Server] Golden Dataset evaluation error: {e}")
        raise HTTPException(status_code=500, detail=f"Lỗi kiểm thử Golden Dataset: {str(e)}")


def _infer_normalized_from_image_bytes(
    file_bytes: bytes,
    *,
    model_name: str,
    scope_id: str,
    image_id: Optional[str] = None,
    filename: Optional[str] = None,
    conf: float = 0.25,
    iou: float = 0.65,
    imgsz: int = 640,
    cached_identity: Optional[Dict[str, Any]] = None,
) -> Tuple[np.ndarray, Dict[str, Any], Dict[str, Any]]:
    """Decode bytes, run fail-closed YOLO inference, and return (img_bgr, norm_pred, identity)."""
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image is empty.")
    try:
        img = decode_image_bytes(file_bytes)
        if cached_identity is None:
            _, identity = load_model_with_identity(model_name, strict=True)
        else:
            identity = cached_identity
    except ModelWeightsNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    img_hash = hashlib.sha256(file_bytes).hexdigest()
    raw_pred = execute_model_inference(
        img=img,
        model_name=model_name,
        task="detect",
        conf=conf,
        iou=iou,
        imgsz=imgsz,
    )
    resolved_id = str(image_id) if image_id is not None else (Path(filename).stem if filename else img_hash[:12])
    norm_pred = adapt_autocvat_predict_response(
        raw_pred,
        image_id=resolved_id,
        image_hash=img_hash,
        model_requested=identity["model_requested"],
        model_resolved=identity["model_resolved"],
        weights_sha256=identity["weights_sha256"],
        scope_id=scope_id,
        inference_config={
            "imgsz": int(imgsz),
            "conf_threshold": float(conf),
            "iou_threshold": float(iou),
            "device": "cuda:0" if torch.cuda.is_available() else "cpu",
        },
    )
    return img, norm_pred, identity


def _run_m31_cvat_existing_audit(
    *,
    file_bytes: bytes,
    filename: Optional[str],
    model_name: str,
    image_id: Optional[str],
    conf: float,
    iou: float,
    imgsz: int,
    scope_id: str,
    baseline: str,
    metadata: Any,
    existing_boxes: Any,
    compare_detector: bool,
) -> Dict[str, Any]:
    """Audit existing CVAT boxes on an image frame (no fabricated boxes when CVAT is empty)."""
    from m31_core.zip_ingest import _attach_detector_crosscheck_conf, _box_iou, build_prediction_record

    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image is empty.")
    if isinstance(existing_boxes, str):
        try:
            existing_boxes = json.loads(existing_boxes)
        except Exception as e:
            raise HTTPException(status_code=422, detail=f"Invalid existing_boxes_json: {e}")
    if existing_boxes is None:
        existing_boxes = []
    if not isinstance(existing_boxes, list):
        raise HTTPException(status_code=422, detail="existing_boxes_json must be a JSON array.")

    try:
        img = decode_image_bytes(file_bytes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    h, w = img.shape[:2]
    img_hash = hashlib.sha256(file_bytes).hexdigest()
    resolved_id = str(image_id) if image_id is not None else (Path(filename).stem if filename else img_hash[:12])

    norm_raw_inputs: List[Dict[str, Any]] = []
    explicit_confs: Dict[str, float] = {}
    for idx, box in enumerate(existing_boxes):
        if not isinstance(box, dict):
            continue
        xyxy = box.get("xyxy") or box.get("points") or box.get("bbox")
        if not isinstance(xyxy, (list, tuple)) or len(xyxy) != 4:
            continue
        bid = str(box.get("box_id") or f"cvat_{box.get('cvat_shape_id', idx)}")
        raw_conf = box.get("confidence")
        if raw_conf is not None:
            try:
                cval = float(raw_conf)
                explicit_confs[bid] = cval / 100.0 if cval > 1.0 else max(0.0, min(1.0, cval))
            except (TypeError, ValueError):
                raw_conf = None
        norm_raw_inputs.append(
            {
                "box_id": bid,
                "xyxy": [float(v) for v in xyxy],
                "confidence": raw_conf,
                "label": box.get("label") or box.get("class_canonical") or box.get("class_original") or "unknown",
            }
        )

    norm_pred, had_missing_conf, dropped_invalid = build_prediction_record(
        image_id=resolved_id,
        image_hash=img_hash,
        width=int(w),
        height=int(h),
        raw_boxes=norm_raw_inputs,
        scope_id=scope_id,
        model_requested="cvat_existing_annotations",
        model_resolved="cvat_existing_annotations",
        weights_sha256="0" * 64,
    )

    input_reasons: List[str] = []
    if dropped_invalid:
        input_reasons.append(f"cvat_invalid_boxes_dropped:{dropped_invalid}")

    identity: Dict[str, Any] = {
        "model_requested": "cvat_existing_annotations",
        "model_resolved": "cvat_existing_annotations",
        "weights_sha256": "0" * 64,
    }
    detector_comparison: Optional[Dict[str, Any]] = None
    detector_scored_classes: Dict[str, str] = {}
    if compare_detector:
        _, det_pred, det_identity = _infer_normalized_from_image_bytes(
            file_bytes,
            model_name=model_name,
            scope_id=scope_id,
            image_id=resolved_id,
            filename=filename,
            conf=conf,
            iou=iou,
            imgsz=imgsz,
        )
        identity = det_identity
        if had_missing_conf and norm_pred["boxes"]:
            detector_scored_classes = _attach_detector_crosscheck_conf(norm_pred, det_pred)
            for box in norm_pred["boxes"]:
                if box["box_id"] in explicit_confs:
                    box["confidence"] = round(explicit_confs[box["box_id"]], 6)
            input_reasons.append("detector_crosscheck_confidence")

        missing_candidates: List[Dict[str, Any]] = []
        det_boxes = det_pred.get("boxes", [])
        for m_idx, db in enumerate(det_boxes):
            best_iou = max((_box_iou(db["xyxy"], cb["xyxy"]) for cb in norm_pred["boxes"]), default=0.0)
            if best_iou < 0.45:
                missing_candidates.append(
                    {
                        "box_id": f"miss_{m_idx}",
                        "xyxy": db["xyxy"],
                        "confidence": db["confidence"],
                        "class_canonical": db["class_canonical"],
                    }
                )
        detector_comparison = {
            "detector_model": det_identity["model_resolved"],
            "n_cvat_boxes": len(norm_pred["boxes"]),
            "n_detector_boxes": len(det_boxes),
            "matched_count": len(det_boxes) - len(missing_candidates),
            "missing_candidates": missing_candidates,
        }
        if missing_candidates:
            input_reasons.append(f"detector_missing_candidates:{len(missing_candidates)}")
    elif had_missing_conf and norm_pred["boxes"]:
        input_reasons.append("prelabel_confidence_missing_default_0.55")

    px_stats = None
    if str(baseline or "").lower() in ("r2", "ml"):
        from m31_core.features import extract_image_quality_proxies

        px_stats = extract_image_quality_proxies(img)
    try:
        audit = estimate_and_route(
            norm_pred,
            image_metadata=metadata,
            baseline=baseline,
            input_reasons=input_reasons,
            image_stats=px_stats,
        )
    except GroundTruthForbiddenError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except (ValueError, TypeError) as e:
        raise HTTPException(status_code=422, detail=str(e))

    resp: Dict[str, Any] = {
        "status": "success",
        "audit_mode": "cvat_existing",
        "confidence_sources": {
            box["box_id"]: (
                "cvat" if box["box_id"] in explicit_confs
                else "detector_overlap" if box["box_id"] in detector_scored_classes
                else "fallback"
            )
            for box in norm_pred["boxes"]
        },
        "detector_overlap_labels": {
            box_id: label for box_id, label in detector_scored_classes.items() if box_id not in explicit_confs
        },
        "model_identity": identity,
        "prediction": norm_pred,
        "m31_audit": audit,
    }
    if detector_comparison is not None:
        resp["detector_comparison"] = detector_comparison
    return resp


def _run_m31_image_bytes_audit(
    *,
    file_bytes: bytes,
    filename: Optional[str],
    model_name: str,
    image_id: Optional[str],
    conf: float,
    iou: float,
    imgsz: int,
    scope_id: str,
    export_xml: bool,
    baseline: str,
    metadata: Any,
    audit_mode: str = "detector",
    existing_boxes: Optional[Any] = None,
    compare_detector: bool = False,
) -> Dict[str, Any]:
    """Shared fail-closed inference + M31 audit path for multipart and HTTPS extension proxy uploads."""
    if str(audit_mode or "detector").strip().lower() == "cvat_existing":
        return _run_m31_cvat_existing_audit(
            file_bytes=file_bytes,
            filename=filename,
            model_name=model_name,
            image_id=image_id,
            conf=conf,
            iou=iou,
            imgsz=imgsz,
            scope_id=scope_id,
            baseline=baseline,
            metadata=metadata,
            existing_boxes=existing_boxes,
            compare_detector=compare_detector,
        )

    img, norm_pred, identity = _infer_normalized_from_image_bytes(
        file_bytes,
        model_name=model_name,
        scope_id=scope_id,
        image_id=image_id,
        filename=filename,
        conf=conf,
        iou=iou,
        imgsz=imgsz,
    )
    resolved_id = norm_pred["image_id"]
    px_stats = None
    if str(baseline or "").lower() in ("r2", "ml"):
        from m31_core.features import extract_image_quality_proxies

        px_stats = extract_image_quality_proxies(img)
    try:
        audit = estimate_and_route(
            norm_pred,
            image_metadata=metadata,
            baseline=baseline,
            image_stats=px_stats,
        )
    except GroundTruthForbiddenError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except (ValueError, TypeError) as e:
        raise HTTPException(status_code=422, detail=str(e))
    resp: Dict[str, Any] = {
        "status": "success",
        "audit_mode": "detector",
        "model_identity": identity,
        "prediction": norm_pred,
        "m31_audit": audit,
    }
    if export_xml:
        resp["cvat_xml"] = build_cvat_xml([norm_pred], core_outputs={resolved_id: audit}, respect_routes=True)
    return resp


@app.post("/m31/audit")
async def m31_audit_endpoint(
    request: Request,
    file: Optional[UploadFile] = File(None),
    model_name: str = Form("yolo11n.pt"),
    image_id: Optional[str] = Form(None),
    conf: float = Form(0.25),
    iou: float = Form(0.65),
    imgsz: int = Form(640),
    scope_id: str = Form("coco7_bdd10_fallback"),
    export_xml: bool = Form(False),
    baseline: str = Form('B1'),
    image_metadata: Optional[str] = Form(None),
    audit_mode: str = Form("detector"),
    existing_boxes_json: Optional[str] = Form(None),
    compare_detector: bool = Form(False),
):
    """M31 pre-label audit endpoint.

    Accepts:
      1) JSON matching m31.inference_request.v1 (strictly rejects GT fields with HTTP 400)
      2) JSON with image_base64 (from HTTPS Extension Proxy smartFetch) -> detector or cvat_existing audit
      3) Multipart image upload -> detector or cvat_existing audit -> m31_core audit
    """
    if file is None:
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Provide either multipart 'file', 'image_base64' JSON, or m31.inference_request.v1 JSON payload.")
        try:
            reject_ground_truth(body)
        except GroundTruthForbiddenError as e:
            raise HTTPException(status_code=400, detail=str(e))

        if isinstance(body, dict) and "image_base64" in body and "prediction" not in body:
            raw_b64 = str(body.get("image_base64") or "")
            if "," in raw_b64 and raw_b64.strip().lower().startswith("data:"):
                raw_b64 = raw_b64.split(",", 1)[1]
            try:
                decoded_bytes = base64.b64decode(raw_b64, validate=True)
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"Invalid image_base64 payload: {e}")
            meta_val = body.get("image_metadata")
            if isinstance(meta_val, str):
                try:
                    meta_val = json.loads(meta_val)
                except Exception as e:
                    raise HTTPException(status_code=422, detail=f"Invalid image_metadata JSON: {e}")
            try:
                req_conf = float(body.get("conf", conf))
                req_iou = float(body.get("iou", iou))
                req_imgsz = int(body.get("imgsz", imgsz))
            except (TypeError, ValueError) as e:
                raise HTTPException(status_code=422, detail=f"Invalid numeric inference parameter: {e}")
            raw_existing = body.get("existing_boxes") if body.get("existing_boxes") is not None else body.get("existing_boxes_json")
            return _run_m31_image_bytes_audit(
                file_bytes=decoded_bytes,
                filename=body.get("filename"),
                model_name=str(body.get("model_name") or model_name),
                image_id=body.get("image_id"),
                conf=req_conf,
                iou=req_iou,
                imgsz=req_imgsz,
                scope_id=str(body.get("scope_id") or scope_id),
                export_xml=bool(body.get("export_xml", export_xml)),
                baseline=str(body.get("baseline") or baseline),
                metadata=meta_val,
                audit_mode=str(body.get("audit_mode") or audit_mode),
                existing_boxes=raw_existing,
                compare_detector=bool(body.get("compare_detector", compare_detector)),
            )

        try:
            validate_inference_request(body)
        except GroundTruthForbiddenError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except (ValueError, TypeError, AttributeError) as e:
            raise HTTPException(status_code=422, detail=str(e))

        pred = body["prediction"]
        if body.get('image_id') != pred.get('image_id') or body.get('image_width') != pred.get('image_width') or body.get('image_height') != pred.get('image_height'):
            raise HTTPException(status_code=422, detail='Request image identity/dimensions must match prediction.')
        try:
            audit = estimate_and_route(pred, image_metadata=body.get('image_metadata'), baseline=body.get('baseline'))
        except GroundTruthForbiddenError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        return {"status": "success", "prediction": pred, "m31_audit": audit}

    file_bytes = await file.read()
    try:
        metadata = json.loads(image_metadata) if image_metadata is not None else None
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Invalid image_metadata JSON: {e}")
    return _run_m31_image_bytes_audit(
        file_bytes=file_bytes,
        filename=file.filename,
        model_name=model_name,
        image_id=image_id,
        conf=conf,
        iou=iou,
        imgsz=imgsz,
        scope_id=scope_id,
        export_xml=export_xml,
        baseline=baseline,
        metadata=metadata,
        audit_mode=audit_mode,
        existing_boxes=existing_boxes_json,
        compare_detector=compare_detector,
    )


_M31_HUB_ROOT = Path(__file__).resolve().parent / "scratch" / "m31_hub_runs"
_M31_HUB_BATCHES: Dict[str, Dict[str, Any]] = {}


def _serialize_batch_preview(batch_id: str, audit_bundle: Dict[str, Any], extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    items = audit_bundle["items"]
    frame_lookup = (extra or {}).get("frame_lookup", {})
    preview_items = []
    for it in items:
        loc = frame_lookup.get(it.image_id, {})
        preview_items.append(
            {
                "image_id": it.image_id,
                "file_name": it.file_name,
                "route": it.audit.get("route"),
                "quality_score": it.audit.get("quality_score"),
                "expected_edit_burden": it.audit.get("expected_edit_burden"),
                "interval": it.audit.get("interval"),
                "interval_status": it.audit.get("interval_status"),
                "n_boxes": len(it.prediction.get("boxes", [])),
                "qc_flag": it.audit.get("qc_flag"),
                "risk_score": it.risk_score,
                "risk_reasons": it.risk_reasons,
                "tags": it.tags,
                **({"job_id": loc["job_id"], "frame": loc["frame"], "job_url": loc["job_url"]} if loc else {}),
            }
        )
    out = {
        "status": "success",
        "batch_id": batch_id,
        "summary": audit_bundle["summary"],
        "qa_queue": audit_bundle["qa_queue"],
        "items": preview_items,
    }
    if extra:
        for k, v in extra.items():
            if k != "frame_lookup":
                out[k] = v
    return out


def _get_hub_batch_or_404(batch_id: str) -> Dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", str(batch_id or "")):
        raise HTTPException(status_code=400, detail="Invalid batch_id.")
    entry = _M31_HUB_BATCHES.get(batch_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Batch '{batch_id}' not found or server restarted. Re-upload or re-audit.")
    return entry


def _require_local_cohere(request: Request) -> None:
    from urllib.parse import urlparse

    origin = request.headers.get("origin")
    local_hosts = {"localhost", "127.0.0.1", "::1", "[::1]"}
    if (
        request.client is None
        or request.client.host not in local_hosts
        or request.url.hostname not in local_hosts
    ):
        raise HTTPException(403, detail="Chỉ có thể dùng Cohere từ M31 Hub chạy trên máy này.")
    trusted_origin = True
    is_trusted_local_or_ext = False
    if origin:
        if origin == str(request.base_url).rstrip("/") or origin.startswith("chrome-extension://"):
            is_trusted_local_or_ext = True
        else:
            parsed = urlparse(origin)
            is_trusted_local_or_ext = (
                parsed.scheme in ("http", "https")
                and (parsed.hostname or "").lower() in local_hosts
            )
        trusted_origin = is_trusted_local_or_ext
    if (not trusted_origin) or (request.headers.get("sec-fetch-site") == "cross-site" and not is_trusted_local_or_ext):
        raise HTTPException(403, detail="Chỉ có thể dùng Cohere từ M31 Hub hoặc Extension AutoCVAT trên máy này.")


@app.get("/m31/cohere/settings")
def m31_cohere_settings(request: Request):
    _require_local_cohere(request)
    return JSONResponse(cohere_key_status(), headers={"Cache-Control": "no-store"})


@app.put("/m31/cohere/settings")
async def m31_save_cohere_settings(request: Request):
    _require_local_cohere(request)
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/json":
        raise HTTPException(415, detail="Yêu cầu cấu hình phải dùng định dạng JSON.")
    try:
        data = await request.json()
    except ValueError:
        raise HTTPException(400, detail="Không đọc được yêu cầu cấu hình Cohere.") from None
    if not isinstance(data, dict) or not isinstance(data.get("api_key"), str):
        raise HTTPException(422, detail="Hãy nhập khóa Cohere.")
    return JSONResponse(
        await run_in_threadpool(update_cohere_key, data["api_key"]),
        headers={"Cache-Control": "no-store"},
    )


@app.delete("/m31/cohere/settings")
def m31_remove_cohere_settings(request: Request):
    _require_local_cohere(request)
    return JSONResponse(update_cohere_key(None), headers={"Cache-Control": "no-store"})


@app.get("/m31/dataset/{batch_id}/explain/context")
def m31_dataset_explain_context(batch_id: str, request: Request):
    """Open the same audit in the Hub when coming from the CVAT widget."""
    _require_local_cohere(request)
    try:
        batch = _get_hub_batch_or_404(batch_id)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        raise HTTPException(404, "Kết quả đã hết phiên. Hãy audit lại rồi mở Hỏi Cohere từ kết quả mới.") from None
    return {
        "batch_id": batch_id,
        "dataset_name": batch["dataset_name"],
        "qa_queue": [
            {"rank": row["rank"], "file_name": row["file_name"]}
            for row in batch["audit_bundle"]["qa_queue"]
        ],
    }


@app.post("/m31/dataset/{batch_id}/explain")
def m31_dataset_explain(batch_id: str, question: AuditQuestion, request: Request):
    _require_local_cohere(request)
    batch = _get_hub_batch_or_404(batch_id)
    frame_rep = _job_frame_report(batch, question.frame) if question.frame is not None else None
    return {"answer": explain_audit(batch["audit_bundle"], question, frame_report=frame_rep, job_id=batch.get("job_id"))}


@app.post("/m31/dataset/{batch_id}/explain_full")
async def m31_dataset_explain_full(batch_id: str, request: Request):
    _require_local_cohere(request)
    batch = _get_hub_batch_or_404(batch_id)
    if not cohere_key_status()["configured"]:
        raise HTTPException(503, "Hãy lưu khóa Cohere trong Cấu hình của AutoCVAT.")
    frame_items = batch.get("frame_items", {})
    flagged_reports = []
    for fnum, item in frame_items.items():
        route = str(item.audit.get("route") or "")
        decs = _frame_box_decisions(item)
        gflags = _frame_geometry_flags(item)
        has_flag = (
            route.lower() == "manual"
            or any(not str(r).startswith("b_upper=") for r in (item.risk_reasons or []))
            or bool(gflags)
            or decs.get("review", 0) > 0
            or decs.get("drop_candidate", 0) > 0
        )
        if has_flag:
            flagged_reports.append(_job_frame_report(batch, fnum))
    flagged_reports.sort(key=lambda r: (-float(r.get("risk_score") or 0.0), int(r.get("frame") or 0)))

    result = await run_in_threadpool(
        explain_audit_multipass,
        batch["audit_bundle"],
        job_id=batch.get("job_id"),
        frame_reports=flagged_reports,
    )
    with _COHERE_FRAME_LOCK:
        answers = batch.setdefault("frame_explanations", {})
        for fnum, txt in result.get("frame_explanations", {}).items():
            answers[int(fnum)] = txt
    return {
        "overview": result.get("overview", ""),
        "frame_explanations": {str(k): v for k, v in result.get("frame_explanations", {}).items()},
        "passes": int(result.get("passes", 1)),
        "total_flagged": int(result.get("total_flagged", len(flagged_reports))),
        "model_used": result.get("model_used", ""),
    }


@app.post("/m31/dataset/{batch_id}/explain_pass")
async def m31_dataset_explain_pass(batch_id: str, body: ExplainPassRequest, request: Request):
    _require_local_cohere(request)
    batch = _get_hub_batch_or_404(batch_id)
    if not cohere_key_status()["configured"]:
        raise HTTPException(503, "Hãy lưu khóa Cohere trong Cấu hình của AutoCVAT.")
    frame_reports = []
    if body.pass_type == "frames":
        for fnum in body.frames:
            if fnum in batch.get("frame_items", {}):
                frame_reports.append(_job_frame_report(batch, int(fnum)))
    res = await run_in_threadpool(
        explain_audit_pass,
        batch["audit_bundle"],
        job_id=batch.get("job_id"),
        frame_reports=frame_reports,
        pass_type=body.pass_type,
        detail_mode=body.detail_mode,
    )
    if res.get("frame_explanations"):
        with _COHERE_FRAME_LOCK:
            answers = batch.setdefault("frame_explanations", {})
            for fnum, txt in res["frame_explanations"].items():
                answers[int(fnum)] = txt
    return {
        "overview": res.get("overview"),
        "frame_explanations": {str(k): v for k, v in (res.get("frame_explanations") or {}).items()},
        "model_used": res.get("model_used", ""),
        "detail_mode": res.get("detail_mode", body.detail_mode),
    }


def _frame_geometry_flags(item) -> Dict[str, int]:
    return dict(Counter(
        reason.rsplit(":", 1)[-1] for reason in item.audit.get("reasons", [])
        if reason.startswith("autoqc:")
    ))


def _frame_box_decisions(item) -> Dict[str, int]:
    return dict(Counter(row["action"] for row in item.audit.get("box_decisions", [])))


_SAFETY_CRITICAL_LABELS = {
    "pedestrian", "rider", "person", "bicycle", "motorcycle", "traffic light", "traffic sign",
}


def _box_iou_xyxy(a: Sequence[float], b: Sequence[float]) -> float:
    x1 = max(float(a[0]), float(b[0]))
    y1 = max(float(a[1]), float(b[1]))
    x2 = min(float(a[2]), float(b[2]))
    y2 = min(float(a[3]), float(b[3]))
    iw = max(0.0, x2 - x1)
    ih = max(0.0, y2 - y1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(1e-6, (float(a[2]) - float(a[0])) * (float(a[3]) - float(a[1])))
    area_b = max(1e-6, (float(b[2]) - float(b[0])) * (float(b[3]) - float(b[1])))
    return inter / max(1e-6, area_a + area_b - inter)


def _frame_box_details(
    item,
    *,
    visual_verdicts: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Build precision per-box inspection details separating frame warnings from actual box errors (CRC/ObjectLab)."""
    boxes = item.prediction.get("boxes", []) or []
    decs = item.audit.get("box_decisions", []) or []
    dec_by_id = {str(d.get("box_id")): d for d in decs if d.get("box_id") is not None}
    risk_reasons = item.risk_reasons or []
    conf_missing = any("missing_confidence" in str(r) for r in risk_reasons)
    img_w = max(1.0, float(getattr(item, "width", 1280) or 1280))
    img_h = max(1.0, float(getattr(item, "height", 720) or 720))
    img_area = max(1.0, img_w * img_h)

    # Parse AutoQC flags recorded on item.audit["reasons"] ("autoqc:<box_id>:<flag>")
    autoqc_by_id: Dict[str, List[str]] = {}
    for reason in item.audit.get("reasons", []) or []:
        rstr = str(reason)
        if rstr.startswith("autoqc:"):
            parts = rstr.split(":", 2)
            if len(parts) == 3:
                autoqc_by_id.setdefault(parts[1], []).append(parts[2])

    # Pairwise same-class duplicate detection (IoU >= 0.85)
    norm_xyxy: List[List[float]] = []
    norm_labels: List[str] = []
    for b in boxes:
        xy = [float(v) for v in (b.get("xyxy") or [0.0, 0.0, 0.0, 0.0])[:4]]
        while len(xy) < 4:
            xy.append(0.0)
        norm_xyxy.append(xy)
        norm_labels.append(str(b.get("class_canonical") or b.get("class_original") or b.get("label") or "unknown").lower())

    dup_peers: Dict[int, int] = {}
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if norm_labels[i] == norm_labels[j] and _box_iou_xyxy(norm_xyxy[i], norm_xyxy[j]) >= 0.85:
                area_i = max(0.0, norm_xyxy[i][2] - norm_xyxy[i][0]) * max(0.0, norm_xyxy[i][3] - norm_xyxy[i][1])
                area_j = max(0.0, norm_xyxy[j][2] - norm_xyxy[j][0]) * max(0.0, norm_xyxy[j][3] - norm_xyxy[j][1])
                if area_j <= area_i:
                    dup_peers.setdefault(j, i)
                else:
                    dup_peers.setdefault(i, j)

    vmap = visual_verdicts or {}
    details: List[Dict[str, Any]] = []
    for idx, b in enumerate(boxes):
        bid = str(b.get("box_id") or f"box_{idx}")
        obj_id = bid[5:] if bid.startswith("cvat_") else bid
        dec = dec_by_id.get(bid)
        if dec is None and idx < len(decs):
            dec = decs[idx]
        dec = dec or {}
        label = str(b.get("class_canonical") or b.get("class_original") or b.get("canonical_label") or b.get("label") or "unknown")
        orig_label = str(b.get("class_original") or label)
        conf = round(float(b.get("confidence", 0.0)), 3)
        p_tp_raw = dec.get("p_tp") if dec.get("p_tp") is not None else dec.get("p_tp_or_score")
        p_tp = round(float(p_tp_raw), 3) if p_tp_raw is not None else None
        action = str(dec.get("action") or "review")
        in_scope = bool(b.get("in_supported_scope", True))
        is_safety = label.lower() in _SAFETY_CRITICAL_LABELS
        xyxy = [round(v, 1) for v in norm_xyxy[idx]]
        w_px = round(max(0.0, xyxy[2] - xyxy[0]), 1)
        h_px = round(max(0.0, xyxy[3] - xyxy[1]), 1)
        area_pct = round((w_px * h_px) / img_area * 100.0, 2)
        aspect = w_px / max(1e-6, h_px)
        is_small = bool(w_px < 12.0 or h_px < 12.0 or area_pct < 0.02)
        is_extreme_aspect = bool((w_px > 0 and h_px > 0) and (aspect > 8.0 or aspect < 0.125))
        is_dup = idx in dup_peers
        qc_flags = list(autoqc_by_id.get(bid, []))

        vis = vmap.get(bid) or {}
        vis_type = vis.get("error_type")  # None | 'verified_ok' | 'suspected_spurious' | 'class_conflict' | 'localization_mismatch'

        # Separate real box errors (CRC / AutoQC / Visual Critic) from job-level missing confidence
        real_errors: List[str] = []
        notes: List[str] = []
        if vis_type == "suspected_spurious":
            real_errors.append(str(vis.get("reason") or "Visual Critic + Flip-TTA nghi ngờ box dư / nhiễu nền."))
        elif vis_type == "class_conflict":
            real_errors.append(str(vis.get("reason") or f"Visual Critic nghi sai lớp -> '{vis.get('critic_label')}'."))
        elif vis_type == "localization_mismatch":
            real_errors.append(str(vis.get("reason") or f"Biên box lệch so với ảnh thật (IoU={vis.get('iou')})."))
        if is_dup:
            peer_id = str(boxes[dup_peers[idx]].get("box_id") or dup_peers[idx])
            real_errors.append(f"Box trùng lặp cùng nhãn (IoU >= 0.85 với {peer_id}): cần xóa 1 box thừa.")
        if is_extreme_aspect:
            real_errors.append(f"Tỷ lệ khung hình méo bất thường ({w_px:.0f}x{h_px:.0f}px): kiểm tra lại biên object.")
        if is_small:
            real_errors.append(f"Kích thước quá nhỏ ({w_px:.0f}x{h_px:.0f}px, {area_pct:.2f}% ảnh): dễ là box nhấp nhầm hoặc quá mờ.")
        severe_qc = [f for f in qc_flags if f == "degenerate_shape"]
        info_qc = [f for f in qc_flags if f != "degenerate_shape"]
        if severe_qc:
            real_errors.append("Hình dạng box suy biến (AutoQC degenerate_shape): kích thước không hợp lệ.")
        if info_qc:
            notes.append("Thông tin hình học phụ: " + ", ".join(info_qc) + ".")
        if action == "drop_candidate":
            real_errors.append(f"Xác suất đúng thấp (p_tp={p_tp if p_tp is not None else 'N/A'}): đề xuất kiểm tra kỹ hoặc xóa.")
        if (not conf_missing) and ((conf < 0.40) or (is_safety and conf < 0.55)):
            real_errors.append(f"Độ tin cậy detector thấp (conf={conf:.2f}).")

        if conf_missing:
            notes.append("Nhãn CVAT do người gán (chưa có confidence gốc).")
        if not in_scope:
            notes.append(f"Nhãn '{orig_label}' nằm ngoài BDD10 chuẩn — cần người gán nhãn xác nhận.")
        if is_safety and real_errors:
            notes.append("Thuộc nhóm nhãn an toàn (safety-critical): ưu tiên xử lý sớm.")

        has_actual_error = len(real_errors) > 0
        if has_actual_error:
            box_status = "problem"
            rec = "ĐỀ XUẤT SỬA HOẶC XÓA" if (vis_type == "suspected_spurious" or is_dup or action == "drop_candidate") else "CẦN KIỂM TRA / CHỈNH BIÊN"
        elif vis_type == "verified_ok" or action == "keep":
            box_status = "ok"
            rec = "ĐÃ XÁC MINH · GIỮ NGUYÊN"
            if not notes:
                notes.append("Box hợp lệ hình học" + (" và đã khớp Critic Flip-TTA." if vis_type == "verified_ok" else "."))
        else:
            box_status = "unverified"
            rec = "HỢP LỆ HÌNH HỌC"
            notes.append("Không có lỗi hình học/trùng lặp; chưa đối chiếu detector ảnh thật.")

        details.append({
            "box_id": bid,
            "object_id": obj_id,
            "label": orig_label if orig_label != label else label,
            "canonical_label": label,
            "confidence": conf,
            "confidence_missing": conf_missing,
            "p_tp": p_tp,
            "action": action,
            "box_status": box_status,
            "has_actual_error": has_actual_error,
            "visual_verdict": vis_type,
            "flip_tta_consistent": vis.get("flip_consistent"),
            "suggested_xyxy": vis.get("suggested_xyxy"),
            "recommendation": rec,
            "in_supported_scope": in_scope,
            "is_safety_critical": is_safety,
            "xyxy": xyxy,
            "width_px": w_px,
            "height_px": h_px,
            "area_pct": area_pct,
            "is_small": is_small,
            "issue_reasons": real_errors if real_errors else notes,
        })
    return details


def _frame_triage_priority(item, box_details: List[Dict[str, Any]]) -> Tuple[str, int]:
    n_err = sum(1 for d in box_details if d.get("has_actual_error"))
    n_boxes = len(box_details)
    if n_err > 0 or n_boxes == 0:
        return "HIGH", n_err
    if any(not d.get("in_supported_scope", True) for d in box_details) or n_boxes >= 12:
        return "MEDIUM", 0
    return "LOW", 0


def _job_frame_report(batch: Dict[str, Any], frame: int) -> Dict[str, Any]:
    item = batch.get("frame_items", {}).get(frame)
    if item is None:
        raise HTTPException(404, "Frame này chưa có trong kết quả audit. Hãy quét lại Job.")
    vmap = batch.get("visual_verdicts", {}).get(frame)
    missed = batch.get("visual_missed", {}).get(frame, [])
    details = _frame_box_details(item, visual_verdicts=vmap)
    triage_pri, actual_err_count = _frame_triage_priority(item, details)
    return {
        "job_id": batch.get("job_id"),
        "frame": frame,
        "file_name": item.file_name,
        "route": item.audit.get("route"),
        "quality_score": item.audit.get("quality_score"),
        "expected_edit_burden": item.audit.get("expected_edit_burden"),
        "interval": item.audit.get("interval"),
        "n_boxes": len(item.prediction.get("boxes", [])),
        "actual_problem_boxes": actual_err_count,
        "triage_priority": triage_pri,
        "image_size": [item.width, item.height],
        "risk_score": item.risk_score,
        "risk_reasons": item.risk_reasons,
        "geometry_flags": _frame_geometry_flags(item),
        "box_decisions": _frame_box_decisions(item),
        "box_details": details,
        "suspected_missed": missed,
        "visual_verified": bool(vmap is not None),
    }


@app.get("/m31/dataset/{batch_id}/frames/{frame}")
def m31_dataset_frame_report(batch_id: str, frame: int, request: Request):
    _require_local_cohere(request)
    return _job_frame_report(_get_hub_batch_or_404(batch_id), frame)


_COHERE_FRAME_LOCK = Lock()


@app.post("/m31/dataset/{batch_id}/frames/{frame}/explain")
def m31_dataset_explain_frame(batch_id: str, frame: int, request: Request):
    _require_local_cohere(request)
    batch = _get_hub_batch_or_404(batch_id)
    report = _job_frame_report(batch, frame)
    if not cohere_key_status()["configured"]:
        raise HTTPException(503, "Hãy lưu khóa Cohere trong Cấu hình của AutoCVAT.")
    with _COHERE_FRAME_LOCK:
        answers = batch.setdefault("frame_explanations", {})
        if frame in answers:
            return {"answer": answers[frame]}
        pending = batch.setdefault("pending_frame_explanations", set())
        if frame in pending:
            raise HTTPException(409, "Cohere đang tạo giải thích cho frame này. Hãy thử lại sau.")
        pending.add(frame)

    try:
        prompt = AuditQuestion(
            question=(
                f"Giải thích chi tiết các dấu hiệu ở Job #{batch.get('job_id') or 'active'}, Frame {frame}, "
                "nêu rõ từng Object ID có vấn đề, giải thích vị trí trong 3 luồng (Full-assisted, Hybrid-assisted, Manual) và thứ tự sửa cụ thể trên CVAT."
            )
        )
        answer = explain_audit(batch["audit_bundle"], prompt, frame_report=report, job_id=batch.get("job_id"))
        with _COHERE_FRAME_LOCK:
            answers[frame] = answer
        return {"answer": answer}
    finally:
        with _COHERE_FRAME_LOCK:
            pending.discard(frame)


_M31_MASCOT_DIR = Path(__file__).resolve().parent / "web_client" / "assets" / "mascots"


def _list_m31_mascots() -> list[str]:
    """List mascot GIF filenames in the mascots folder."""
    if not _M31_MASCOT_DIR.is_dir():
        return []
    return sorted(e.name for e in _M31_MASCOT_DIR.iterdir() if e.is_file() and e.suffix.lower() == ".gif")


@app.get("/m31/assets/mascots")
def m31_list_mascots():
    """Return available mascot GIF filenames."""
    return {"mascots": _list_m31_mascots()}


@app.get("/m31/assets/mascot/{name}")
def m31_report_mascot(name: str):
    """Serve mascot GIFs safely with strict filename sanitization."""
    import re as _re

    if not _re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name) or ".." in name:
        raise HTTPException(status_code=404, detail="Mascot not found.")
    if Path(name).suffix.lower() != ".gif":
        raise HTTPException(status_code=404, detail="Mascot format not supported.")
    base_resolved = _M31_MASCOT_DIR.resolve()
    path = (_M31_MASCOT_DIR / name).resolve()
    if path.parent != base_resolved or not path.is_file():
        raise HTTPException(status_code=404, detail="Mascot file missing on server.")
    return FileResponse(
        str(path),
        media_type="image/gif",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/hub")
@app.get("/hub/cohere-embed")
def m31_control_hub(request: Request):
    """Serve the full Hub or a compact view for trusted CVAT pages."""
    hub_path = Path(__file__).resolve().parent / "web_client" / "m31_hub.html"
    if not hub_path.is_file():
        raise HTTPException(status_code=404, detail="web_client/m31_hub.html not found.")
    embedded = request.url.path.endswith("/cohere-embed")
    ancestors = (
        "'self' http://localhost:* http://127.0.0.1:* https://app.cvat.ai https://cvat.edufun.ai"
        if embedded else "'self'"
    )
    return FileResponse(
        str(hub_path), media_type="text/html; charset=utf-8",
        headers={"Content-Security-Policy": f"frame-ancestors {ancestors}", "Referrer-Policy": "no-referrer"},
    )


@app.post("/m31/telemetry/convert")
async def m31_telemetry_convert(request: Request):
    """Aggregate raw autocvat.m31.telemetry.v1 events into 5-stage m31.pilot_telemetry.v1."""
    from m31_core.telemetry import build_pilot_telemetry_records

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")
    events = body.get("events")
    if not isinstance(events, list):
        raise HTTPException(status_code=422, detail="Field 'events' must be a list.")

    records = build_pilot_telemetry_records(
        events,
        autocvat_version=str(body.get("autocvat_version") or get_current_version()),
        default_detector_id=str(body.get("default_detector_id") or "bdd10_best.pt"),
        default_policy_id=str(body.get("default_policy_id") or "policy_r2_v1_tune_locked"),
        default_widget_sha256=body.get("widget_bundle_sha256"),
        qc_ms_by_session_image=body.get("qc_ms_by_session_image"),
        rework_ms_by_session_image=body.get("rework_ms_by_session_image"),
    )
    jsonl_text = "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + ("\n" if records else "")
    return {
        "status": "success",
        "schema_version": "m31.pilot_telemetry.v1",
        "count": len(records),
        "records": records,
        "jsonl": jsonl_text,
    }


@app.post("/m31/dataset/upload_audit")
async def m31_dataset_upload_audit(
    file: UploadFile = File(...),
    model_name: str = Form("weights/bdd10_best.pt"),
    scope_id: str = Form("bdd10"),
    baseline: str = Form("r2"),
    prelabel_mode: str = Form("auto"),
    cross_check: bool = Form(False),
    qa_budget_pct: float = Form(20.0),
    conf: float = Form(0.25),
    iou: float = Form(0.65),
    imgsz: int = Form(640),
    default_metadata: Optional[str] = Form(None),
):
    """Upload a dataset .zip (images ± CVAT XML/YOLO/COCO prelabels), run M31 audit & cache session."""
    from m31_core.batch_audit import render_executive_html_report, render_qa_queue_csv, run_batch_m31_audit
    from m31_core.zip_ingest import ingest_dataset_zip

    parsed_meta = None
    if default_metadata and default_metadata.strip():
        try:
            parsed_meta = json.loads(default_metadata)
            reject_ground_truth(parsed_meta)
        except GroundTruthForbiddenError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=422, detail=f"Invalid default_metadata JSON: {e}")

    zip_bytes = await file.read()
    batch_id = f"b_{int(time.time())}_{uuid.uuid4().hex[:8]}"
    batch_dir = _M31_HUB_ROOT / batch_id
    batch_dir.mkdir(parents=True, exist_ok=True)

    # Pre-verify requested model identity only if detector inference may run
    cached_identity: Optional[Dict[str, Any]] = None
    if prelabel_mode in ("auto", "detector") or cross_check:
        try:
            _, cached_identity = await run_in_threadpool(lambda: load_model_with_identity(model_name, strict=True))
        except ModelWeightsNotFoundError as e:
            if prelabel_mode == "detector" or cross_check:
                raise HTTPException(status_code=404, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

    def _detect_ingested(im_obj):
        _, norm_pred, _ = _infer_normalized_from_image_bytes(
            im_obj.abs_path.read_bytes(),
            model_name=model_name,
            scope_id=scope_id,
            image_id=im_obj.image_id,
            filename=im_obj.file_name,
            conf=conf,
            iou=iou,
            imgsz=imgsz,
            cached_identity=cached_identity,
        )
        return norm_pred

    def _run_pipeline():
        ingest = ingest_dataset_zip(
            zip_bytes,
            batch_dir / "extracted",
            scope_id=scope_id,
            prelabel_mode=prelabel_mode,
            detector_fn=_detect_ingested if (cached_identity is not None or prelabel_mode == "detector") else None,
            cross_check_detector=cross_check,
            default_metadata=parsed_meta,
        )
        items_input = []
        image_bytes_by_id: Dict[str, bytes] = {}
        for im in ingest.images:
            if im.corrupt or im.image_id not in ingest.predictions_by_image:
                continue
            image_bytes_by_id[im.image_id] = im.abs_path.read_bytes()
            reasons = []
            if im.image_id in ingest.confidence_missing_images and not cross_check:
                reasons.append("prelabel_confidence_missing_default_0.55")
            items_input.append(
                {
                    "image_id": im.image_id,
                    "file_name": im.file_name,
                    "rel_path": im.rel_path,
                    "abs_path": im.abs_path,
                    "prediction": ingest.predictions_by_image[im.image_id],
                    "metadata": im.metadata,
                    "input_reasons": reasons,
                }
            )
        audit_bundle = run_batch_m31_audit(
            items_input,
            baseline=baseline,
            qa_budget_pct=qa_budget_pct,
            extra_warnings=ingest.warnings,
        )
        audit_bundle["summary"]["detected_format"] = ingest.detected_format
        audit_bundle["summary"]["corrupt_images_count"] = len(ingest.corrupt_images)
        audit_bundle["summary"]["duplicate_groups_count"] = len(ingest.duplicate_hashes)
        return ingest, audit_bundle, image_bytes_by_id

    try:
        ingest, audit_bundle, image_bytes_by_id = await run_in_threadpool(_run_pipeline)
    except GroundTruthForbiddenError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    dataset_title = Path(file.filename or "Dataset").stem
    html_report = render_executive_html_report(dataset_title, audit_bundle)
    (batch_dir / "summary.json").write_text(json.dumps(audit_bundle["summary"], indent=2, ensure_ascii=False), encoding="utf-8")
    (batch_dir / "qa_queue.csv").write_text(render_qa_queue_csv(audit_bundle["qa_queue"]), encoding="utf-8")
    (batch_dir / "report.html").write_text(html_report, encoding="utf-8")

    _M31_HUB_BATCHES[batch_id] = {
        "batch_id": batch_id,
        "dataset_name": dataset_title,
        "scope_id": scope_id,
        "batch_dir": batch_dir,
        "audit_bundle": audit_bundle,
        "image_bytes_by_id": image_bytes_by_id,
        "html_report": html_report,
    }
    return _serialize_batch_preview(
        batch_id,
        audit_bundle,
        extra={
            "dataset_name": dataset_title,
            "detected_format": ingest.detected_format,
            "corrupt_images": ingest.corrupt_images,
            "duplicate_groups": len(ingest.duplicate_hashes),
        },
    )


@app.post("/m31/dataset/split_plan")
async def m31_dataset_split_plan(request: Request):
    """Preview how an audited batch will be partitioned into CVAT Tasks/Jobs."""
    from m31_core.cvat_bridge import plan_cvat_split

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")
    entry = _get_hub_batch_or_404(str(body.get("batch_id") or ""))
    try:
        plan = plan_cvat_split(
            entry["audit_bundle"]["items"],
            strategy=str(body.get("strategy") or "by_route"),
            segment_size=int(body.get("segment_size") or 50),
            num_jobs=int(body.get("num_jobs") or 3),
            hybrid_filter=bool(body.get("hybrid_filter", True)),
            dataset_name=str(body.get("dataset_name") or entry["dataset_name"]),
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {"status": "success", "batch_id": entry["batch_id"], "split_plan": plan}


@app.post("/m31/dataset/split_push_cvat")
async def m31_dataset_split_push_cvat(request: Request):
    """Split audited dataset by M31 strategy and push directly into CVAT via REST API."""
    from m31_core.cvat_bridge import plan_cvat_split, push_split_plan_to_cvat

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")
    entry = _get_hub_batch_or_404(str(body.get("batch_id") or ""))
    cvat_url = str(body.get("cvat_url") or "http://localhost:8080").strip()
    token = str(body.get("token") or "").strip()
    if not token:
        raise HTTPException(status_code=422, detail="CVAT API token is required to push tasks.")
    if not entry.get("image_bytes_by_id"):
        raise HTTPException(status_code=400, detail="Batch contains no uploaded raw image bytes to push.")

    plan = plan_cvat_split(
        entry["audit_bundle"]["items"],
        strategy=str(body.get("strategy") or "by_route"),
        segment_size=int(body.get("segment_size") or 50),
        num_jobs=int(body.get("num_jobs") or 3),
        hybrid_filter=bool(body.get("hybrid_filter", True)),
        dataset_name=str(body.get("dataset_name") or entry["dataset_name"]),
    )
    try:
        cvat_res = await run_in_threadpool(
            push_split_plan_to_cvat,
            cvat_url=cvat_url,
            token=token,
            project_name=str(body.get("project_name") or f"M31_{entry['dataset_name']}"),
            split_plan=plan,
            items=entry["audit_bundle"]["items"],
            image_bytes_by_id=entry["image_bytes_by_id"],
            scope_id=entry.get("scope_id") or "bdd10",
            segment_size_per_task=int(body.get("segment_size_per_task") or 0),
            attach_tags=bool(body.get("attach_tags", True)),
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"CVAT push failed: {e}")

    return {"status": "success", "batch_id": entry["batch_id"], "split_plan": plan, "cvat": cvat_res}


@app.get("/m31/dataset/{batch_id}/export")
def m31_dataset_export(
    batch_id: str,
    format: str = "html",
    strategy: str = "by_route",
    segment_size: int = 50,
    num_jobs: int = 3,
    hybrid_filter: bool = True,
):
    """Download Executive HTML Report, QA Queue CSV, Summary JSON, or Split CVAT XML ZIP."""
    from m31_core.batch_audit import render_qa_queue_csv
    from m31_core.cvat_bridge import build_split_xml_zip, plan_cvat_split

    entry = _get_hub_batch_or_404(batch_id)
    fmt = format.lower().strip()
    bundle = entry["audit_bundle"]
    name = entry["dataset_name"]

    if fmt == "html":
        return HTMLResponse(
            content=entry["html_report"],
            headers={"Content-Disposition": f'attachment; filename="{name}_m31_report.html"'},
        )
    if fmt == "csv":
        return Response(
            content=render_qa_queue_csv(bundle["qa_queue"]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{name}_qa_queue.csv"'},
        )
    if fmt == "json":
        return Response(
            content=json.dumps(bundle["summary"], indent=2, ensure_ascii=False),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{name}_summary.json"'},
        )
    if fmt == "split_xml_zip":
        plan = plan_cvat_split(
            bundle["items"],
            strategy=strategy,
            segment_size=segment_size,
            num_jobs=num_jobs,
            hybrid_filter=hybrid_filter,
            dataset_name=name,
        )
        zip_bytes = build_split_xml_zip(bundle["items"], plan, bundle["qa_queue"])
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{name}_split_cvat_xml.zip"'},
        )
    raise HTTPException(status_code=422, detail=f"Unsupported export format '{format}'.")


@app.post("/m31/cvat/audit_task")
async def m31_cvat_audit_task(request: Request):
    """Fetch an entire existing CVAT Task or Job via REST API and audit its pre-labels."""
    from m31_core.batch_audit import render_executive_html_report
    from m31_core.cvat_bridge import fetch_and_audit_cvat_target

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")
    try:
        reject_ground_truth(body)
    except GroundTruthForbiddenError as e:
        raise HTTPException(status_code=400, detail=str(e))

    cvat_url = str(body.get("cvat_url") or "http://localhost:8080").strip()
    token = str(body.get("token") or "").strip()
    task_id = int(body["task_id"]) if body.get("task_id") is not None else None
    job_id = int(body["job_id"]) if body.get("job_id") is not None else None
    if not token:
        raise HTTPException(status_code=422, detail="CVAT API token is required.")
    if task_id is None and job_id is None:
        raise HTTPException(status_code=422, detail="Provide 'task_id' or 'job_id'.")

    scope_id = str(body.get("scope_id") or "bdd10")
    model_name = str(body.get("model_name") or "weights/bdd10_best.pt")
    cross_check = bool(body.get("cross_check", False))
    cached_identity: Optional[Dict[str, Any]] = None
    if cross_check:
        _, cached_identity = await run_in_threadpool(lambda: load_model_with_identity(model_name, strict=True))

    def _det_bytes(image_id: str, img_bytes: bytes, _w: int, _h: int):
        _, norm_pred, _ = _infer_normalized_from_image_bytes(
            img_bytes,
            model_name=model_name,
            scope_id=scope_id,
            image_id=image_id,
            conf=float(body.get("conf", 0.25)),
            iou=float(body.get("iou", 0.65)),
            imgsz=int(body.get("imgsz", 640)),
            cached_identity=cached_identity,
        )
        return norm_pred

    try:
        res = await run_in_threadpool(
            fetch_and_audit_cvat_target,
            cvat_url=cvat_url,
            token=token,
            task_id=task_id,
            job_id=job_id,
            scope_id=scope_id,
            baseline=str(body.get("baseline") or "r2"),
            qa_budget_pct=float(body.get("qa_budget_pct") or 20.0),
            default_metadata=body.get("default_metadata"),
            detector_fn_bytes=_det_bytes if cross_check else None,
            cross_check_detector=cross_check,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"CVAT task audit failed: {e}")

    batch_id = f"cvat_t{res['task_id']}_{uuid.uuid4().hex[:6]}"
    title = res.get("task_name") or f"CVAT_Task_{res['task_id']}"
    html_report = render_executive_html_report(title, res)
    _M31_HUB_BATCHES[batch_id] = {
        "batch_id": batch_id,
        "dataset_name": title,
        "scope_id": scope_id,
        "batch_dir": None,
        "audit_bundle": res,
        "image_bytes_by_id": {},
        "html_report": html_report,
        "frame_lookup": res["frame_lookup"],
        "cvat_url": res["cvat_url"],
        "task_id": res["task_id"],
    }
    return _serialize_batch_preview(
        batch_id,
        res,
        extra={
            "task_id": res["task_id"],
            "task_name": res.get("task_name"),
            "task_url": res.get("task_url"),
            "jobs_audited": res.get("jobs_audited"),
            "frame_lookup": res["frame_lookup"],
        },
    )


@app.post("/m31/cvat/apply_tags")
async def m31_cvat_apply_tags(request: Request):
    """Apply M31 frame tags (m31:full/hybrid/manual/qc-required/zero-box) onto CVAT frames without altering boxes."""
    from m31_core.cvat_bridge import apply_cvat_tags

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")
    entry = _get_hub_batch_or_404(str(body.get("batch_id") or ""))
    cvat_url = str(body.get("cvat_url") or entry.get("cvat_url") or "http://localhost:8080").strip()
    token = str(body.get("token") or "").strip()
    task_id = int(body.get("task_id") or entry.get("task_id") or 0)
    if not token or not task_id:
        raise HTTPException(status_code=422, detail="Provide 'token' and 'task_id'.")

    frame_lookup = entry.get("frame_lookup") or {}
    locs = []
    for it in entry["audit_bundle"]["items"]:
        loc = frame_lookup.get(it.image_id)
        if loc:
            locs.append((int(loc["job_id"]), int(loc["frame"]), list(it.tags)))
    try:
        res = await run_in_threadpool(
            apply_cvat_tags,
            cvat_url=cvat_url,
            token=token,
            task_id=task_id,
            items_with_location=locs,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Apply CVAT tags failed: {e}")
    return {"status": "success", **res}


@app.post("/m31/job/audit_batch")
async def m31_job_audit_batch(request: Request):
    """Audit existing annotations of the active CVAT Job submitted directly by the browser widget."""
    from m31_core.batch_audit import run_batch_m31_audit
    from m31_core.zip_ingest import DEFAULT_MISSING_CONFIDENCE, build_prediction_record

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")
    try:
        reject_ground_truth(body)
    except GroundTruthForbiddenError as e:
        raise HTTPException(status_code=400, detail=str(e))

    frames = body.get("frames")
    if not isinstance(frames, list) or not frames:
        raise HTTPException(status_code=422, detail="Field 'frames' must be a non-empty list.")

    scope_id = str(body.get("scope_id") or "bdd10")
    baseline = str(body.get("baseline") or "r2")
    qa_budget_pct = float(body.get("qa_budget_pct") or 20.0)
    default_meta = body.get("default_metadata")

    items_input = []
    seen_frames = set()
    seen_ids = set()
    missing_conf_count = 0
    for f in frames:
        if not isinstance(f, dict):
            continue
        frame_num = int(f.get("frame", 0))
        fname = str(f.get("file_name") or f"frame_{frame_num}.jpg")
        if frame_num < 0 or frame_num in seen_frames:
            raise HTTPException(422, "Số frame phải hợp lệ và duy nhất trong Job.")
        seen_frames.add(frame_num)
        img_id = str(f.get("image_id") or Path(fname).stem or f"frame_{frame_num}")
        while img_id in seen_ids:
            img_id += f"_{frame_num}"
        seen_ids.add(img_id)
        w = int(f.get("image_width") or 1280)
        h = int(f.get("image_height") or 720)
        pred, had_missing, _ = build_prediction_record(
            image_id=img_id,
            image_hash="0" * 64,
            width=w,
            height=h,
            raw_boxes=f.get("boxes") or [],
            scope_id=scope_id,
            model_requested="cvat_widget_existing_boxes",
            model_resolved=f"cvat_job_{body.get('job_id', 'active')}",
            weights_sha256="0" * 64,
        )
        reasons = []
        if had_missing:
            missing_conf_count += 1
            reasons.append("prelabel_confidence_missing_default_0.55")
        items_input.append(
            {
                "image_id": img_id,
                "file_name": fname,
                "rel_path": fname,
                "prediction": pred,
                "metadata": f.get("image_metadata") or default_meta,
                "input_reasons": reasons,
                "frame": frame_num,
            }
        )

    extra_warn = []
    if missing_conf_count:
        extra_warn.append(
            f"{missing_conf_count} frame(s) have CVAT rectangles without confidence attribute (used flagged default {DEFAULT_MISSING_CONFIDENCE})."
        )

    bundle = await run_in_threadpool(
        run_batch_m31_audit,
        items_input,
        baseline=baseline,
        qa_budget_pct=qa_budget_pct,
        extra_warnings=extra_warn,
    )
    from m31_core.batch_audit import render_executive_html_report

    job_label = str(body.get("job_id") or "active")
    batch_id = f"wjob_{re.sub(r'[^A-Za-z0-9_-]', '', job_label)}_{uuid.uuid4().hex[:6]}"
    title = f"CVAT_Job_{job_label}"
    frame_map = {item["image_id"]: item["frame"] for item in items_input}
    frame_items = {frame_map[item.image_id]: item for item in bundle["items"]}
    _M31_HUB_BATCHES[batch_id] = {
        "batch_id": batch_id,
        "job_id": job_label,
        "dataset_name": title,
        "scope_id": scope_id,
        "batch_dir": None,
        "audit_bundle": bundle,
        "image_bytes_by_id": {},
        "html_report": render_executive_html_report(title, bundle),
        "frame_items": frame_items,
    }

    res = _serialize_batch_preview(batch_id, bundle)
    for row in res["items"]:
        row["job_id"] = job_label
        row["frame"] = frame_map[row["image_id"]]
        item = frame_items[row["frame"]]
        row["geometry_flags"] = _frame_geometry_flags(item)
        row["box_decisions"] = _frame_box_decisions(item)
        details = _frame_box_details(item)
        triage_pri, actual_err_cnt = _frame_triage_priority(item, details)
        row["box_details"] = details
        row["actual_problem_boxes"] = actual_err_cnt
        row["triage_priority"] = triage_pri
    for qrow in res["qa_queue"]:
        qrow["frame"] = frame_map.get(qrow["image_id"], 0)
    return res


@app.post("/m31/job/verify_frame_visual")
async def m31_job_verify_frame_visual(request: Request):
    """Run ObjectLab Visual Critic + Horizontal-Flip TTA on a batch frame and cache per-box verdicts."""
    from m31_core.label_critic import (
        audit_cvat_frame_with_critic,
        discover_available_critics,
        flip_boxes_horizontal,
        merge_flip_tta_detections,
    )

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")
    batch_id = str(body.get("batch_id") or "")
    batch = _get_hub_batch_or_404(batch_id)
    try:
        frame = int(body.get("frame"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Invalid frame number.")
    item = batch.get("frame_items", {}).get(frame)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Frame {frame} not found in batch.")

    raw_b64 = str(body.get("image_base64") or "")
    if "," in raw_b64 and raw_b64.strip().lower().startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1]
    if not raw_b64:
        raise HTTPException(status_code=400, detail="image_base64 is required for visual Flip-TTA verification.")
    try:
        img_bytes = base64.b64decode(raw_b64, validate=True)
        arr = np.frombuffer(img_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("Could not decode image")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid image_base64: {exc}")

    use_flip_tta = bool(body.get("use_flip_tta", True))
    root_dir = Path(__file__).resolve().parent
    requested_models = body.get("critic_models")
    if not requested_models:
        catalog = discover_available_critics(root_dir)
        requested_models = catalog.get("recommended_committee") or ["yolo11m.pt"]
    if isinstance(requested_models, str):
        requested_models = [m.strip() for m in requested_models.split(",") if m.strip()]

    def _run_visual():
        h_img, w_img = img.shape[:2]
        flipped_img = cv2.flip(img, 1) if use_flip_tta else None
        critic_outputs = []
        tta_reports = []
        for mname in requested_models[:2]:
            orig_out = _run_single_critic_on_image(img, mname, conf=0.25, iou=0.60, imgsz=640)
            if flipped_img is not None:
                flip_out = _run_single_critic_on_image(flipped_img, mname, conf=0.25, iou=0.60, imgsz=640)
                back_boxes = flip_boxes_horizontal(flip_out["boxes"], w_img)
                merged_boxes, tta_stat = merge_flip_tta_detections(orig_out["boxes"], back_boxes, iou_thr=0.55)
                orig_out["boxes"] = merged_boxes
                tta_reports.append({"model": mname, **tta_stat})
            critic_outputs.append(orig_out)

        cvat_in = [
            {
                "box_id": str(b.get("box_id") or f"box_{i}"),
                "label": str(b.get("class_original") or b.get("class_canonical") or "unknown"),
                "xyxy": b["xyxy"],
                "confidence": None,
            }
            for i, b in enumerate(item.prediction.get("boxes", []) or [])
        ]
        audit_res = audit_cvat_frame_with_critic(
            image_id=item.image_id,
            image_width=int(w_img),
            image_height=int(h_img),
            cvat_boxes=cvat_in,
            critic_outputs=critic_outputs,
            source_model_name=str(item.prediction.get("model_requested") or "cvat_existing"),
        )
        return audit_res, tta_reports

    audit_res, tta_reports = await run_in_threadpool(_run_visual)

    vmap: Dict[str, Dict[str, Any]] = {}
    for ok_row in audit_res.get("verified_ok", []):
        vmap[str(ok_row["box_id"])] = {"error_type": "verified_ok", "iou": ok_row.get("iou"), "flip_consistent": True}
    for sp in audit_res.get("candidates", {}).get("suspected_spurious", []):
        vmap[str(sp["box_id"])] = {"error_type": "suspected_spurious", "reason": sp.get("reason")}
    for cc in audit_res.get("candidates", {}).get("class_conflict", []):
        vmap[str(cc["box_id"])] = {"error_type": "class_conflict", "critic_label": cc.get("critic_label"), "reason": cc.get("reason")}
    for lm in audit_res.get("candidates", {}).get("localization_mismatch", []):
        vmap[str(lm["box_id"])] = {"error_type": "localization_mismatch", "iou": lm.get("iou"), "suggested_xyxy": lm.get("suggested_xyxy"), "reason": lm.get("reason")}

    missed = audit_res.get("candidates", {}).get("suspected_missed", [])
    with _COHERE_FRAME_LOCK:
        batch.setdefault("visual_verdicts", {})[frame] = vmap
        batch.setdefault("visual_missed", {})[frame] = missed
        # Invalidate cached explanation if visual verification updated verdicts
        batch.get("frame_explanations", {}).pop(frame, None)

    details = _frame_box_details(item, visual_verdicts=vmap)
    triage_pri, actual_err_cnt = _frame_triage_priority(item, details)
    return {
        "status": "success",
        "batch_id": batch_id,
        "frame": frame,
        "qa_verdict": audit_res.get("qa_verdict"),
        "label_quality_score": audit_res.get("label_quality_score"),
        "actual_problem_boxes": actual_err_cnt,
        "triage_priority": triage_pri,
        "tide_counts": audit_res.get("tide_counts"),
        "box_details": details,
        "suspected_missed": missed,
        "flip_tta_stats": tta_reports,
    }


# ==============================================================================
# M31 v2 · HETEROGENEOUS LABEL CRITIC & TEMPORAL VIDEO MINING (Phase A)
# ==============================================================================
def _run_single_critic_on_image(
    img: np.ndarray,
    model_name: str,
    *,
    conf: float = 0.25,
    iou: float = 0.65,
    imgsz: int = 640,
) -> Dict[str, Any]:
    """Run one local critic model on an already-decoded BGR image."""
    from m31_core.label_critic import infer_model_family, normalize_ontology_label

    model, identity = load_model_with_identity(model_name, strict=True)
    res_list = model.predict(source=img, conf=conf, iou=iou, imgsz=imgsz, verbose=False)
    names_map = getattr(model, "names", None) or {}
    if isinstance(names_map, list):
        names_dict = {i: str(v) for i, v in enumerate(names_map)}
    elif isinstance(names_map, dict):
        names_dict = {int(k): str(v) for k, v in names_map.items()}
    else:
        names_dict = {}

    boxes_out: List[Dict[str, Any]] = []
    if res_list and getattr(res_list[0], "boxes", None) is not None and res_list[0].boxes is not None:
        r_boxes = res_list[0].boxes
        xyxy_arr = r_boxes.xyxy.cpu().numpy() if hasattr(r_boxes.xyxy, "cpu") else np.asarray(r_boxes.xyxy)
        conf_arr = r_boxes.conf.cpu().numpy() if hasattr(r_boxes.conf, "cpu") else np.asarray(r_boxes.conf)
        cls_arr = r_boxes.cls.cpu().numpy() if hasattr(r_boxes.cls, "cpu") else np.asarray(r_boxes.cls)
        for idx in range(len(xyxy_arr)):
            cid = int(cls_arr[idx])
            raw_lbl = names_dict.get(cid, str(cid))
            boxes_out.append(
                {
                    "box_id": f"{Path(identity['model_resolved']).stem}_{idx}",
                    "xyxy": [round(float(v), 2) for v in xyxy_arr[idx][:4]],
                    "confidence": round(float(conf_arr[idx]), 4),
                    "class_original": raw_lbl,
                    "class_canonical": normalize_ontology_label(raw_lbl),
                }
            )

    base = Path(identity["model_resolved"]).name.lower()
    supported = None if ("yoloe" in base or not names_dict) else sorted(set(normalize_ontology_label(v) for v in names_dict.values()))
    return {
        "model_name": model_name,
        "model_resolved": identity["model_resolved"],
        "weights_sha256": identity["weights_sha256"],
        "family": infer_model_family(identity["model_resolved"]),
        "supported_classes": supported,
        "boxes": boxes_out,
    }


_M31_SAM3_ROUTE_LOCK = Lock()
_M31_SAM3_STATE: Dict[str, Any] = {
    "enabled": False,
    "active_mode": "off",  # off | remote | offline_cache | local
    "remote_url": "",
    "remote_gpu_name": "",
    "connection_source": "none",  # none | local_pair | personal_colab | manual | shared_registry
    "user_opted_out": False,
    "shared_worker_version": "",
    "shared_host_label": "",
    "shared_updated_at": "",
    "_shared_checked_at": 0.0,
    "_shared_last_status": "idle",
    "offline_cache": {},
    "offline_source": None,
    "local_worker_port": 8001,
    "local_worker_pid": None,
    "_github_nb_checked_at": 0.0,
    "_github_nb_published": False,
    "_github_nb_branch": "main",
}


def _probe_local_sam3_worker(host: str = "127.0.0.1", port: int = 8001, timeout: float = 0.35) -> Dict[str, Any]:
    """Quick non-blocking check whether local port 8001 SAM 3 worker is online."""
    import urllib.request

    url = f"http://{host}:{int(port)}"
    try:
        with urllib.request.urlopen(f"{url}/health", timeout=timeout) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                return {
                    "online": True,
                    "url": url,
                    "fp16_active": bool(data.get("fp16_active")),
                    "needs_colab": bool(data.get("needs_colab", not data.get("fp16_active"))),
                    "service": str(data.get("service") or "sam3_fp16_worker"),
                }
    except Exception:
        pass
    return {"online": False, "url": url, "fp16_active": False, "needs_colab": True, "service": None}


_SAM3_COLAB_CONFIG_PATH = Path(__file__).resolve().parent / "m31" / "sam3_colab_config.json"


def _sam3_local_colab_config_path() -> Path:
    return _SAM3_COLAB_CONFIG_PATH.with_suffix(".local.json")


def _load_sam3_colab_config() -> Dict[str, Any]:
    """Load persisted Google Colab direct URL, shared registry & team auth settings."""
    default_cfg: Dict[str, Any] = {
        "direct_colab_url": "",
        "shared_registry_url": "",
        "team_api_key": "",
        "auto_connect_shared": True,
        "prefer_github_direct": False,
        "updated_at": "",
    }
    for path in (_SAM3_COLAB_CONFIG_PATH, _sam3_local_colab_config_path()):
        try:
            if path.is_file():
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    raw.pop("team_api_key", None)  # Never load a team key from configuration JSON.
                    default_cfg.update(raw)
        except (OSError, ValueError):
            continue
    default_cfg["team_api_key"] = _load_sam3_team_key()
    return default_cfg


def _sam3_team_key_file() -> Path:
    return _SAM3_COLAB_CONFIG_PATH.parent / "sam3_team_key.local"


def _load_sam3_team_key() -> str:
    """Team key from env AUTOCVAT_TEAM_KEY, else the git-ignored local file m31/sam3_team_key.local."""
    env_key = str(os.environ.get("AUTOCVAT_TEAM_KEY") or "").strip()
    if env_key:
        return env_key
    try:
        p = _sam3_team_key_file()
        if p.is_file():
            return p.read_text(encoding="utf-8").strip()
    except Exception:
        pass
    return ""


def _save_sam3_colab_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Persist Google Colab direct URL, shared registry & team auth settings to disk."""
    from datetime import datetime, timezone

    out = {
        "direct_colab_url": str(cfg.get("direct_colab_url") or "").strip(),
        "shared_registry_url": str(cfg.get("shared_registry_url") or "").strip(),
        "auto_connect_shared": bool(cfg.get("auto_connect_shared", True)),
        "prefer_github_direct": bool(cfg.get("prefer_github_direct", False)),
        "updated_at": str(cfg.get("updated_at") or datetime.now(timezone.utc).isoformat()),
    }
    path = _sam3_local_colab_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def _normalize_shared_registry_url(raw_url: str) -> str:
    """Validate and normalize Drive file share, Google Drive uc, GitHub Gist/Raw, or HTTP JSON registry URLs."""
    s = str(raw_url or "").strip()
    if not s:
        return ""
    m_file = re.match(r"^https?://drive\.google\.com/file/d/([A-Za-z0-9_-]+)", s, flags=re.IGNORECASE)
    if m_file:
        return f"https://drive.google.com/uc?export=download&id={m_file.group(1)}"
    m_open = re.match(r"^https?://drive\.google\.com/open\?[^#]*\bid=([A-Za-z0-9_-]+)", s, flags=re.IGNORECASE)
    if m_open:
        return f"https://drive.google.com/uc?export=download&id={m_open.group(1)}"
    if re.match(r"^https?://.+", s, flags=re.IGNORECASE):
        return s
    raise ValueError("Shared Registry URL không hợp lệ (cần bắt đầu bằng http:// hoặc https://).")


def _fetch_shared_registry_record(registry_url: str, timeout: float = 4.0) -> Dict[str, Any]:
    """Fetch live_worker.json metadata from Google Drive uc, GitHub Gist, or Raw URL."""
    import requests as _req

    resp = _req.get(
        registry_url,
        timeout=timeout,
        allow_redirects=True,
        headers={"User-Agent": f"AutoCVAT/{app.version}", "Cache-Control": "no-cache"},
    )
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, dict) and "files" in data and "api.github.com/gists/" in registry_url:
        files_map = data.get("files") or {}
        target = files_map.get("live_worker.json") or next(iter(files_map.values()), None) or {}
        raw_content = str(target.get("content") or "{}")
        data = json.loads(raw_content)
    if not isinstance(data, dict):
        raise ValueError("Registry payload is not a JSON object.")
    return {
        "remote_url": str(data.get("remote_url") or "").strip().rstrip("/"),
        "gpu_name": str(data.get("gpu_name") or "").strip(),
        "worker_version": str(data.get("worker_version") or "").strip(),
        "host_label": str(data.get("host_label") or "").strip(),
        "updated_at": str(data.get("updated_at") or "").strip(),
    }


def _discover_shared_sam3_worker(force: bool = False, *, switch_to_shared: bool = False) -> Dict[str, Any]:
    """Discover shared team Colab GPU worker from Drive/Gist registry and auto-enable when live."""
    from m31_core.sam3_critic import check_sam3_remote_health

    cfg = _load_sam3_colab_config()
    reg_url = str(cfg.get("shared_registry_url") or "").strip()
    team_key = str(cfg.get("team_api_key") or "").strip()
    auto_on = bool(cfg.get("auto_connect_shared", True))

    if not reg_url:
        _M31_SAM3_STATE["_shared_last_status"] = "unconfigured"
        return {"configured": False, "online": False, "detail": "Chưa cấu hình Shared Registry URL."}

    now = time.time()
    last_ts = float(_M31_SAM3_STATE.get("_shared_checked_at") or 0.0)
    if not (force or switch_to_shared) and (now - last_ts) < 30.0:
        cur_src = str(_M31_SAM3_STATE.get("connection_source") or "")
        return {
            "configured": True,
            "online": bool(_M31_SAM3_STATE.get("remote_url") and cur_src == "shared_registry"),
            "remote_url": _M31_SAM3_STATE.get("remote_url") if cur_src == "shared_registry" else "",
            "gpu_name": _M31_SAM3_STATE.get("remote_gpu_name") if cur_src == "shared_registry" else "",
            "worker_version": _M31_SAM3_STATE.get("shared_worker_version") or "",
            "host_label": _M31_SAM3_STATE.get("shared_host_label") or "",
            "cached": True,
        }

    _M31_SAM3_STATE["_shared_checked_at"] = now
    try:
        rec = _fetch_shared_registry_record(reg_url, timeout=4.0)
    except Exception as e:
        _M31_SAM3_STATE["_shared_last_status"] = "fetch_error"
        return {"configured": True, "online": False, "detail": f"Không đọc được Shared Registry ({e})."}

    _M31_SAM3_STATE["shared_worker_version"] = rec.get("worker_version") or ""
    _M31_SAM3_STATE["shared_host_label"] = rec.get("host_label") or ""
    _M31_SAM3_STATE["shared_updated_at"] = rec.get("updated_at") or ""

    cand_url = rec.get("remote_url") or ""
    if not cand_url:
        with _M31_SAM3_ROUTE_LOCK:
            if _M31_SAM3_STATE.get("connection_source") == "shared_registry":
                _M31_SAM3_STATE.update(
                    enabled=False, active_mode="off", remote_url="", remote_gpu_name="", connection_source="none",
                )
        _M31_SAM3_STATE["_shared_last_status"] = "host_offline"
        return {"configured": True, "online": False, "detail": "Host Colab hiện đang tắt hoặc ngủ."}

    try:
        r_health = check_sam3_remote_health(cand_url, timeout=3.5, api_key=team_key or None)
    except Exception as e:
        with _M31_SAM3_ROUTE_LOCK:
            if _M31_SAM3_STATE.get("connection_source") == "shared_registry":
                _M31_SAM3_STATE.update(
                    enabled=False, active_mode="off", remote_url="", remote_gpu_name="", connection_source="none",
                )
        _M31_SAM3_STATE["_shared_last_status"] = "unreachable"
        return {
            "configured": True,
            "online": False,
            "remote_url": cand_url,
            "detail": f"Host Colab không phản hồi ({e}).",
        }

    if (r_health or {}).get("worker_mode") == "personal":
        _M31_SAM3_STATE["_shared_last_status"] = "personal_worker"
        return {"configured": True, "online": False, "detail": "Shared Registry đang trỏ tới một Colab cá nhân."}

    gpu_name = str(((r_health or {}).get("hardware") or {}).get("gpu_name") or rec.get("gpu_name") or "Shared Colab GPU FP16")
    worker_ver = str((r_health or {}).get("worker_version") or rec.get("worker_version") or "")
    host_lbl = str((r_health or {}).get("host_label") or rec.get("host_label") or "Team Host")
    if worker_ver:
        _M31_SAM3_STATE["shared_worker_version"] = worker_ver
    if host_lbl:
        _M31_SAM3_STATE["shared_host_label"] = host_lbl
    _M31_SAM3_STATE["_shared_last_status"] = "online"

    with _M31_SAM3_ROUTE_LOCK:
        cur_src = str(_M31_SAM3_STATE.get("connection_source") or "none")
        can_apply = switch_to_shared or ((force or auto_on) and not _M31_SAM3_STATE.get("user_opted_out"))
        can_replace = switch_to_shared or not _M31_SAM3_STATE.get("remote_url") or cur_src in ("none", "shared_registry")
        if can_apply and can_replace:
            _M31_SAM3_STATE.update(
                remote_url=cand_url, remote_gpu_name=gpu_name,
                enabled=True, active_mode="remote", connection_source="shared_registry",
            )
            if switch_to_shared:
                _M31_SAM3_STATE["user_opted_out"] = False

    return {
        "configured": True,
        "online": True,
        "remote_url": cand_url,
        "gpu_name": gpu_name,
        "worker_version": _M31_SAM3_STATE["shared_worker_version"],
        "host_label": _M31_SAM3_STATE["shared_host_label"],
    }


def _normalize_direct_colab_url(raw_url: str) -> str:
    """Validate and normalize Colab or Google Drive file share URLs into direct Colab URLs."""
    s = str(raw_url or "").strip()
    if not s:
        return ""
    m_file = re.match(r"^https?://drive\.google\.com/file/d/([A-Za-z0-9_-]+)", s, flags=re.IGNORECASE)
    if m_file:
        return f"https://colab.research.google.com/drive/{m_file.group(1)}"
    m_open = re.match(r"^https?://drive\.google\.com/open\?[^#]*\bid=([A-Za-z0-9_-]+)", s, flags=re.IGNORECASE)
    if m_open:
        return f"https://colab.research.google.com/drive/{m_open.group(1)}"
    if re.match(r"^https?://colab\.research\.google\.com/(drive|gist|github)/.+", s, flags=re.IGNORECASE):
        return s
    if re.match(r"^https?://colab\.research\.google\.com/notebook#.*", s, flags=re.IGNORECASE):
        return s
    raise ValueError(
        "URL không hợp lệ. Hỗ trợ link Google Colab (colab.research.google.com/drive|gist|github/...) "
        "hoặc link chia sẻ Google Drive (drive.google.com/file/d/...)."
    )


def _resolve_colab_notebook_info(force_check: bool = False) -> Dict[str, Any]:
    """Resolve local, saved Google Drive/Gist/GitHub direct Colab links for notebooks/AutoCVAT_SAM3_Colab.ipynb."""
    import urllib.request

    root = Path(__file__).resolve().parent
    rel_path = "notebooks/AutoCVAT_SAM3_Colab.ipynb"
    nb_path = root / rel_path
    nb_exists = nb_path.is_file()
    repo_slug = "basduy05/tool_auto_labeling_cvat"

    def read_git(*args: str) -> str:
        try:
            result = _run_git(
                *args, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                check=True, timeout=1.5,
            )
            return result.stdout.decode("utf-8").strip()
        except (OSError, subprocess.SubprocessError, UnicodeError):
            return ""

    branch = read_git("symbolic-ref", "--quiet", "--short", "HEAD") or "main"

    cfg = _load_sam3_colab_config()
    try:
        direct_url = _normalize_direct_colab_url(cfg.get("direct_colab_url", ""))
    except ValueError:
        direct_url = ""
    prefer_gh = bool(cfg.get("prefer_github_direct", False))

    now = time.time()
    if (not direct_url and not prefer_gh) and (
        force_check or (now - float(_M31_SAM3_STATE.get("_github_nb_checked_at") or 0.0) > 60.0)
    ):
        published = False
        pub_branch = branch
        for cand_branch in dict.fromkeys([branch, "main"]):
            raw_url = f"https://raw.githubusercontent.com/{repo_slug}/{cand_branch}/{rel_path}"
            try:
                req = urllib.request.Request(raw_url, method="HEAD", headers={"User-Agent": f"AutoCVAT/{app.version}"})
                with urllib.request.urlopen(req, timeout=0.8) as resp:
                    if resp.status == 200:
                        published = True
                        pub_branch = cand_branch
                        break
            except Exception:
                continue
        _M31_SAM3_STATE["_github_nb_checked_at"] = now
        _M31_SAM3_STATE["_github_nb_published"] = published
        _M31_SAM3_STATE["_github_nb_branch"] = pub_branch

    pub_branch = str(_M31_SAM3_STATE.get("_github_nb_branch") or branch)
    published = bool(_M31_SAM3_STATE.get("_github_nb_published"))
    github_revision = ""
    github_ref = pub_branch
    if prefer_gh:
        # Raw GitHub URLs return 404 for a private repo. Match the local notebook
        # to a commit fetched from origin, then let Colab authenticate the user.
        local_blob = read_git("hash-object", f"--path={rel_path}", "--", rel_path) if nb_exists else ""
        pub_branch, published, github_ref = branch, False, ""
        if local_blob:
            for candidate in dict.fromkeys([branch, "main"]):
                revision = read_git("rev-parse", "--verify", f"refs/remotes/origin/{candidate}^{{commit}}")
                if revision and read_git("rev-parse", "--verify", f"{revision}:{rel_path}") == local_blob:
                    pub_branch, published = candidate, True
                    github_revision = github_ref = revision
                    break

    github_colab_url = (
        f"https://colab.research.google.com/github/{repo_slug}/blob/{github_ref}/{rel_path}" if github_ref else ""
    )
    if direct_url and (not prefer_gh or not published):
        has_direct_colab_url = True
        effective_colab_url = direct_url
        direct_source = "custom"
    elif published:
        has_direct_colab_url = True
        effective_colab_url = github_colab_url
        direct_source = "github"
    else:
        has_direct_colab_url = False
        effective_colab_url = "https://colab.research.google.com/"
        direct_source = "upload"

    return {
        "notebook_exists": nb_exists,
        "notebook_rel_path": rel_path,
        "notebook_abs_path": str(nb_path),
        "download_url": "/m31/sam3/colab_notebook",
        "github_repo": repo_slug,
        "github_branch": pub_branch,
        "github_revision": github_revision,
        "github_colab_url": github_colab_url,
        "github_notebook_published": published,
        "colab_upload_url": "https://colab.research.google.com/",
        "direct_colab_url": direct_url,
        "prefer_github_direct": prefer_gh,
        "has_direct_colab_url": has_direct_colab_url,
        "effective_colab_url": effective_colab_url,
        "direct_source": direct_source,
        "shared_registry_url": str(cfg.get("shared_registry_url") or ""),
        "auto_connect_shared": bool(cfg.get("auto_connect_shared", True)),
    }


def _build_sam3_status_payload(root: Path, *, check_local_8001: bool = True) -> Dict[str, Any]:
    from m31_core.sam3_critic import assess_sam3_hardware_capability

    sam3_hw = assess_sam3_hardware_capability(root=root)
    local_port = int(_M31_SAM3_STATE.get("local_worker_port") or 8001)
    w8001 = _probe_local_sam3_worker(port=local_port) if check_local_8001 else {
        "online": False,
        "url": f"http://127.0.0.1:{local_port}",
        "fp16_active": False,
        "needs_colab": not bool(sam3_hw.get("can_run_local_fp16")),
    }
    nb_exists = (root / "notebooks" / "AutoCVAT_SAM3_Colab.ipynb").is_file()
    cfg = _load_sam3_colab_config()
    return {
        **sam3_hw,
        "enabled": bool(_M31_SAM3_STATE.get("enabled")),
        "active_mode": str(_M31_SAM3_STATE.get("active_mode") or "off"),
        "remote_url": _M31_SAM3_STATE.get("remote_url") or "",
        "remote_gpu_name": _M31_SAM3_STATE.get("remote_gpu_name") or "",
        "connection_source": str(_M31_SAM3_STATE.get("connection_source") or "none"),
        "shared_registry_configured": bool(str(cfg.get("shared_registry_url") or "").strip()),
        "auto_connect_shared": bool(cfg.get("auto_connect_shared", True)),
        "shared_worker_version": str(_M31_SAM3_STATE.get("shared_worker_version") or ""),
        "shared_host_label": str(_M31_SAM3_STATE.get("shared_host_label") or ""),
        "shared_updated_at": str(_M31_SAM3_STATE.get("shared_updated_at") or ""),
        "offline_cache_count": len(_M31_SAM3_STATE["offline_cache"]),
        "offline_source": _M31_SAM3_STATE.get("offline_source"),
        "local_worker_8001_online": bool(w8001["online"]),
        "local_worker_8001_url": w8001["url"],
        "colab_notebook_ready": nb_exists,
    }


def _execute_critic_frame_audit(
    *,
    file_bytes: bytes,
    filename: Optional[str],
    image_id: Optional[str],
    existing_boxes: Any,
    critic_models: Sequence[str],
    source_model_name: Optional[str],
    use_mobilesam: bool,
    conf: float,
    iou: float,
    imgsz: int,
    qa_policy: Optional[Dict[str, Any]],
    sam3_mode: str = "off",
    sam3_remote_url: Optional[str] = None,
    text_prompts: Optional[Sequence[str]] = None,
    exemplar_boxes: Optional[Sequence[Dict[str, Any]]] = None,
    allow_cpu_fp32: bool = False,
) -> Dict[str, Any]:
    from m31_core.label_critic import (
        audit_cvat_labels_with_committee,
        discover_available_critics,
        evaluate_sam_box_boundaries,
        infer_model_family,
    )
    from m31_core.sam3_critic import (
        Sam3HardwareError,
        extract_sam3_box_boundaries,
        run_sam3_local_concept_critic,
        run_sam3_remote_critic,
    )

    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image is empty.")
    if isinstance(existing_boxes, str):
        try:
            existing_boxes = json.loads(existing_boxes)
        except Exception as e:
            raise HTTPException(status_code=422, detail=f"Invalid existing_boxes_json: {e}")
    if existing_boxes is None:
        existing_boxes = []
    if not isinstance(existing_boxes, list):
        raise HTTPException(status_code=422, detail="existing_boxes must be a JSON array.")

    try:
        img = decode_image_bytes(file_bytes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    h, w = img.shape[:2]
    resolved_id = str(image_id) if image_id else (Path(filename).stem if filename else hashlib.sha256(file_bytes).hexdigest()[:12])

    catalog = discover_available_critics(Path(__file__).resolve().parent)
    sam3_mode_norm = str(sam3_mode or "off").strip().lower()
    chosen_critics = [str(m).strip() for m in (critic_models or []) if str(m).strip() and str(m).strip().lower() != "sam3"]
    if not chosen_critics and sam3_mode_norm == "off":
        chosen_critics = catalog["recommended_committee"][:2]

    source_identity: Optional[Dict[str, Any]] = None
    if source_model_name and str(source_model_name).strip().lower() not in ("", "manual", "human", "none"):
        src_clean = str(source_model_name).strip()
        src_base = Path(src_clean).name.lower()
        matched = next((c for c in catalog["critics"] if c["model_name"].lower() == src_clean.lower() or c["basename"].lower() == src_base), None)
        if matched:
            source_identity = {
                "model_name": matched["model_name"],
                "model_resolved": matched["basename"],
                "weights_sha256": matched["weights_sha256"],
                "family": matched["family"],
            }
        else:
            source_identity = {"model_name": src_clean, "model_resolved": src_base, "family": infer_model_family(src_clean)}

    t0 = time.perf_counter()
    critic_runs: List[Dict[str, Any]] = []
    for cname in chosen_critics:
        try:
            critic_runs.append(_run_single_critic_on_image(img, cname, conf=conf, iou=iou, imgsz=imgsz))
        except ModelWeightsNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Critic '{cname}' failed: {e}")

    sam_boundaries: Dict[str, Dict[str, Any]] = {}
    sam_used = False
    sam3_meta: Optional[Dict[str, Any]] = None

    if sam3_mode_norm in ("remote", "offline_cache", "local"):
        prompts_clean = list(dict.fromkeys(str(p).strip() for p in (text_prompts or []) if str(p).strip()))
        if not prompts_clean:
            prompts_clean = list(dict.fromkeys(str(b.get("label") or "").strip() for b in existing_boxes if b.get("label")))
        if not prompts_clean:
            prompts_clean = [
                "pedestrian",
                "car",
                "truck",
                "bus",
                "bicycle",
                "motorcycle",
                "traffic light",
                "traffic sign",
            ]
        if sam3_mode_norm == "remote":
            with _M31_SAM3_ROUTE_LOCK:
                configured_url = str(_M31_SAM3_STATE.get("remote_url") or "").strip().rstrip("/")
                route_source = _M31_SAM3_STATE.get("connection_source")
            eff_url = str(sam3_remote_url or configured_url).strip().rstrip("/")
            from_shared = route_source == "shared_registry" and eff_url == configured_url
            if not eff_url:
                raise HTTPException(status_code=400, detail="Chưa cấu hình Remote SAM 3 Worker URL (điền URL hoặc cấu hình trong /hub).")
            team_key = str(_load_sam3_colab_config().get("team_api_key") or "").strip() or None
            try:
                s3_run, s3_bounds, sam3_meta = run_sam3_remote_critic(
                    eff_url,
                    file_bytes,
                    image_id=resolved_id,
                    text_prompts=prompts_clean,
                    existing_boxes=existing_boxes,
                    exemplar_boxes=exemplar_boxes,
                    conf=conf,
                    api_key=team_key,
                )
            except Exception as e:
                retried = False
                if (
                    from_shared
                    and _M31_SAM3_STATE.get("connection_source") == "shared_registry"
                    and _M31_SAM3_STATE.get("remote_url") == configured_url
                ):
                    disc = _discover_shared_sam3_worker(force=True)
                    new_url = str(disc.get("remote_url") or "").strip()
                    if (
                        disc.get("online") and new_url and new_url != eff_url
                        and _M31_SAM3_STATE.get("connection_source") == "shared_registry"
                        and _M31_SAM3_STATE.get("remote_url") == new_url
                    ):
                        s3_run, s3_bounds, sam3_meta = run_sam3_remote_critic(
                            new_url,
                            file_bytes,
                            image_id=resolved_id,
                            text_prompts=prompts_clean,
                            existing_boxes=existing_boxes,
                            exemplar_boxes=exemplar_boxes,
                            conf=conf,
                            api_key=team_key,
                        )
                        retried = True
                if not retried:
                    raise HTTPException(status_code=502, detail=f"Remote SAM 3 Worker lỗi: {e}")
            critic_runs.append(s3_run)
            sam_boundaries.update(s3_bounds)
            sam_used = True
        elif sam3_mode_norm == "offline_cache":
            cached = _M31_SAM3_STATE["offline_cache"].get(resolved_id)
            if cached is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Không tìm thấy image_id '{resolved_id}' trong SAM 3 Offline JSONL Cache ({len(_M31_SAM3_STATE['offline_cache'])} ảnh đã nạp).",
                )
            critic_runs.append(cached)
            sam_boundaries.update(extract_sam3_box_boundaries(existing_boxes, cached.get("boxes") or []))
            sam_used = True
            sam3_meta = {"mode": "offline_cache", "precision": cached.get("precision", "fp16"), "source": _M31_SAM3_STATE.get("offline_source")}
        elif sam3_mode_norm == "local":
            weights_p = str(Path(__file__).resolve().parent / "weights" / "sam3.pt")
            if not Path(weights_p).is_file() and (Path(__file__).resolve().parent / "sam3.pt").is_file():
                weights_p = str(Path(__file__).resolve().parent / "sam3.pt")
            try:
                s3_run, s3_bounds, sam3_meta = run_sam3_local_concept_critic(
                    img,
                    text_prompts=prompts_clean,
                    existing_boxes=existing_boxes,
                    exemplar_boxes=exemplar_boxes,
                    weights_path=weights_p,
                    conf=conf,
                    allow_cpu_fp32=allow_cpu_fp32,
                )
            except Sam3HardwareError as e:
                raise HTTPException(status_code=400, detail=str(e))
            except FileNotFoundError as e:
                raise HTTPException(status_code=404, detail=str(e))
            critic_runs.append(s3_run)
            sam_boundaries.update(s3_bounds)
            sam_used = True

    if use_mobilesam and not sam_used and existing_boxes and catalog.get("mobilesam_available"):
        try:
            sam_model = load_model("mobile_sam.pt")
            sam_boundaries = evaluate_sam_box_boundaries(img, existing_boxes, sam_model)
            sam_used = True
        except Exception as e:
            print(f"[AutoCVAT Server] MobileSAM boundary check skipped: {e}")

    report = audit_cvat_labels_with_committee(
        image_id=resolved_id,
        cvat_boxes=existing_boxes,
        critic_runs=critic_runs,
        image_width=int(w),
        image_height=int(h),
        source_identity=source_identity,
        sam_boundaries=sam_boundaries,
        qa_policy=qa_policy,
    )
    report["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    report["critics_used"] = [
        {"model_name": r["model_name"], "model_resolved": r["model_resolved"], "family": r["family"], "n_boxes": len(r["boxes"])}
        for r in critic_runs
    ]
    report["mobilesam_used"] = sam_used
    report["sam3_meta"] = sam3_meta
    return {"status": "success", "critic_audit": report}


@app.get("/m31/critic/catalog")
async def m31_critic_catalog():
    """Return available heterogeneous critic models, anti-circularity pairs, and SAM 3 FP16 readiness."""
    from m31_core.label_critic import discover_available_critics

    root = Path(__file__).resolve().parent
    await run_in_threadpool(_discover_shared_sam3_worker, False)
    critics_info = await run_in_threadpool(discover_available_critics, root)
    sam3_status = await run_in_threadpool(_build_sam3_status_payload, root, check_local_8001=True)
    return {
        "status": "success",
        **critics_info,
        "sam3_status": sam3_status,
    }


@app.get("/m31/sam3/colab_info")
async def m31_sam3_colab_info(force_check: bool = False):
    """Return 1-click Google Colab notebook links, port 8001 status, and SAM 3 toggle state."""
    root = Path(__file__).resolve().parent
    await run_in_threadpool(_discover_shared_sam3_worker, bool(force_check))
    nb_info = await run_in_threadpool(_resolve_colab_notebook_info, force_check)
    sam3_status = await run_in_threadpool(_build_sam3_status_payload, root, check_local_8001=True)
    return {
        "status": "success",
        **nb_info,
        "sam3_status": sam3_status,
    }


@app.post("/m31/sam3/colab_url")
async def m31_sam3_set_colab_url(request: Request):
    """Persist direct Google Colab URL & Shared Team Registry settings cleanly."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Expected JSON body with 'direct_colab_url', 'shared_registry_url', or 'prefer_github_direct'.")

    cfg = _load_sam3_colab_config()
    if "direct_colab_url" in body:
        raw_url = str(body.get("direct_colab_url") or "").strip()
        try:
            cfg["direct_colab_url"] = _normalize_direct_colab_url(raw_url)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    if "shared_registry_url" in body:
        raw_reg = str(body.get("shared_registry_url") or "").strip()
        try:
            cfg["shared_registry_url"] = _normalize_shared_registry_url(raw_reg)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    if "auto_connect_shared" in body:
        cfg["auto_connect_shared"] = bool(body.get("auto_connect_shared"))
    if "prefer_github_direct" in body:
        cfg["prefer_github_direct"] = bool(body.get("prefer_github_direct"))

    from datetime import datetime, timezone

    cfg["updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_sam3_colab_config(cfg)
    _M31_SAM3_STATE["_shared_checked_at"] = 0.0
    nb_info = await run_in_threadpool(_resolve_colab_notebook_info, False)
    return {"status": "success", **nb_info}


@app.post("/m31/sam3/sync_shared")
async def m31_sam3_sync_shared():
    """Force re-discovery & auto-connect to Shared Team SAM 3 GPU Worker from Drive/Gist registry."""
    root = Path(__file__).resolve().parent
    disc = await run_in_threadpool(_discover_shared_sam3_worker, switch_to_shared=True)
    sam3_status = await run_in_threadpool(_build_sam3_status_payload, root, check_local_8001=True)
    return {
        "status": "success",
        "discovery": disc,
        "sam3_status": sam3_status,
    }


@app.get("/m31/sam3/colab_notebook")
def m31_sam3_colab_notebook():
    """Download the ready-to-run 1-click Google Colab SAM 3 FP16 notebook (.ipynb)."""
    nb_path = Path(__file__).resolve().parent / "notebooks" / "AutoCVAT_SAM3_Colab.ipynb"
    if not nb_path.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy file notebooks/AutoCVAT_SAM3_Colab.ipynb.")
    return FileResponse(
        path=str(nb_path),
        media_type="application/x-ipynb+json",
        filename="AutoCVAT_SAM3_Colab.ipynb",
    )


@app.post("/m31/sam3/reveal_notebook")
def m31_sam3_reveal_notebook():
    """Open local file explorer highlighting AutoCVAT_SAM3_Colab.ipynb on Windows for fast drag-and-drop."""
    import subprocess

    nb_path = Path(__file__).resolve().parent / "notebooks" / "AutoCVAT_SAM3_Colab.ipynb"
    if not nb_path.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy file notebooks/AutoCVAT_SAM3_Colab.ipynb.")
    if sys.platform.startswith("win"):
        try:
            subprocess.Popen(["explorer", "/select,", str(nb_path)])
            return {"status": "success", "opened": True, "path": str(nb_path)}
        except Exception as e:
            return {"status": "warning", "opened": False, "path": str(nb_path), "detail": str(e)}
    return {"status": "success", "opened": False, "path": str(nb_path)}


@app.get("/m31/sam3/pair", response_class=HTMLResponse)
async def m31_sam3_pair(url: str = "", format: str = "html"):
    """1-click / 0-click pairing callback called from Google Colab output cell to connect & enable SAM 3 FP16."""
    import html as html_lib
    from m31_core.sam3_critic import check_sam3_remote_health

    want_json = str(format or "html").strip().lower() == "json"
    svg_x = "<svg width='18' height='18' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round' style='vertical-align:middle;margin-right:6px;'><circle cx='12' cy='12' r='10'/><line x1='15' y1='9' x2='9' y2='15'/><line x1='9' y1='9' x2='15' y2='15'/></svg>"
    svg_warn = "<svg width='18' height='18' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round' style='vertical-align:middle;margin-right:6px;'><path d='M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z'/><line x1='12' y1='9' x2='12' y2='13'/><line x1='12' y1='17' x2='12.01' y2='17'/></svg>"
    svg_ok = "<svg width='18' height='18' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round' style='vertical-align:middle;margin-right:6px;'><path d='M22 11.08V12a10 10 0 1 1-5.93-9.14'/><polyline points='22 4 12 14.01 9 11.01'/></svg>"

    clean_url = str(url or "").strip().rstrip("/")
    if not clean_url or not (clean_url.startswith("http://") or clean_url.startswith("https://")):
        if want_json:
            return JSONResponse(status_code=400, content={"status": "error", "detail": "Thiếu URL Google Colab hợp lệ."})
        return HTMLResponse(
            status_code=400,
            content=(
                "<!doctype html><html lang='vi'><meta charset='utf-8'><body style='font-family:sans-serif;padding:28px;background:#fef2f2;'>"
                "<div style='max-width:520px;margin:0 auto;border:3px solid #000;border-radius:8px;padding:20px;background:#fff;box-shadow:5px 5px 0 #000;'>"
                f"<h2 style='margin:0 0 8px;color:#b91c1c;display:flex;align-items:center;'>{svg_x}Thiếu URL Google Colab hợp lệ</h2>"
                "<p style='margin:0;color:#334155;'>Hãy bấm lại nút xanh ở Cell Colab (link phải bắt đầu bằng <code>https://</code>).</p>"
                "</div></body></html>"
            ),
        )

    team_key = str(_load_sam3_colab_config().get("team_api_key") or "").strip() or None
    try:
        remote_health = await run_in_threadpool(check_sam3_remote_health, clean_url, timeout=8.0, api_key=team_key)
    except Exception as e:
        if want_json:
            return JSONResponse(status_code=502, content={"status": "error", "detail": str(e), "remote_url": clean_url})
        safe_url = html_lib.escape(clean_url)
        safe_err = html_lib.escape(str(e))
        return HTMLResponse(
            status_code=502,
            content=(
                "<!doctype html><html lang='vi'><meta charset='utf-8'><body style='font-family:sans-serif;padding:28px;background:#fffbeb;'>"
                "<div style='max-width:560px;margin:0 auto;border:3px solid #000;border-radius:8px;padding:20px;background:#fff;box-shadow:5px 5px 0 #000;'>"
                f"<h2 style='margin:0 0 8px;color:#b45309;display:flex;align-items:center;'>{svg_warn}Chưa kết nối được tới Google Colab Worker</h2>"
                f"<p style='margin:0 0 8px;color:#334155;'>URL: <code>{safe_url}</code></p>"
                f"<p style='margin:0 0 12px;color:#991b1b;font-size:13px;'>Chi tiết: {safe_err}</p>"
                "<p style='margin:0;color:#475569;font-size:13px;'>Kiểm tra xem Cell Colab còn đang chạy không, đợi 3 giây rồi tải lại trang này (F5).</p>"
                "</div></body></html>"
            ),
        )

    gpu_name = str(((remote_health or {}).get("hardware") or {}).get("gpu_name") or "Colab GPU FP16")
    source = "personal_colab" if (remote_health or {}).get("worker_mode") == "personal" else "local_pair"
    with _M31_SAM3_ROUTE_LOCK:
        _M31_SAM3_STATE.update(
            remote_url=clean_url, remote_gpu_name=gpu_name, enabled=True,
            active_mode="remote", connection_source=source, user_opted_out=False,
        )

    if want_json:
        return JSONResponse(
            status_code=200,
            content={
                "status": "connected",
                "gpu_name": gpu_name,
                "remote_url": clean_url,
                "enabled": True,
                "active_mode": "remote",
                "connection_source": source,
            },
        )

    safe_url = html_lib.escape(clean_url)
    safe_gpu = html_lib.escape(gpu_name)
    return HTMLResponse(
        status_code=200,
        content=(
            "<!doctype html><html lang='vi'><meta charset='utf-8'><title>AutoCVAT · Đã kết nối SAM 3 Colab</title>"
            "<body style='font-family:system-ui,sans-serif;padding:32px;background:#f8fafc;'>"
            "<div style='max-width:560px;margin:0 auto;border:3px solid #000;border-radius:10px;padding:22px;background:#ecfdf5;box-shadow:6px 6px 0 #000;'>"
            "<div style='display:inline-block;padding:3px 9px;background:#22c55e;border:2px solid #000;border-radius:4px;font-weight:900;font-size:12px;margin-bottom:10px;'>SAM 3 FP16 · CONNECTED</div>"
            f"<h2 style='margin:0 0 8px;color:#065f46;display:flex;align-items:center;'>{svg_ok}Đã kết nối Google Colab thành công!</h2>"
            f"<p style='margin:0 0 6px;color:#0f172a;font-weight:700;'>GPU: <code>{safe_gpu}</code></p>"
            f"<p style='margin:0 0 14px;color:#334155;font-size:13px;'>Tunnel: <code>{safe_url}</code></p>"
            "<p style='margin:0 0 16px;color:#0f172a;font-size:14px;'>Công tắc <strong>SAM 3 FP16</strong> trên CVAT Widget và M31 Hub đã tự động chuyển sang <strong>BẬT</strong>. Bạn có thể đóng tab này và quay lại gán nhãn ngay!</p>"
            "<div style='display:flex;gap:8px;flex-wrap:wrap;'>"
            "<a href='/hub' style='padding:9px 14px;background:#fbbf24;color:#000;text-decoration:none;font-weight:900;border:2px solid #000;border-radius:6px;box-shadow:2px 2px 0 #000;'>Mở M31 Hub</a>"
            "<button onclick='window.close()' style='padding:9px 14px;background:#fff;color:#000;font-weight:900;border:2px solid #000;border-radius:6px;box-shadow:2px 2px 0 #000;cursor:pointer;'>Đóng tab này</button>"
            "</div></div></body></html>"
        ),
    )


@app.post("/m31/sam3/toggle")
async def m31_sam3_toggle(request: Request):
    """Fast 1-click ON/OFF toggle for SAM 3 FP16 Concept Critic across Widget & Hub."""
    from m31_core.sam3_critic import assess_sam3_hardware_capability

    try:
        body = await request.json()
    except Exception:
        body = {}

    root = Path(__file__).resolve().parent
    hw = assess_sam3_hardware_capability(root=root)
    req_enabled = body.get("enabled")
    target_enabled = (not bool(_M31_SAM3_STATE.get("enabled"))) if req_enabled is None else bool(req_enabled)
    req_mode = str(body.get("active_mode") or "").strip().lower()

    if not target_enabled:
        with _M31_SAM3_ROUTE_LOCK:
            _M31_SAM3_STATE.update(enabled=False, active_mode="off", user_opted_out=True)
        return {
            "status": "success",
            "needs_setup": False,
            "sam3_status": _build_sam3_status_payload(root, check_local_8001=False),
        }

    # Resolve best active mode when toggling ON
    _M31_SAM3_STATE["user_opted_out"] = False
    resolved_mode = req_mode if req_mode in ("remote", "offline_cache", "local") else ""
    if not resolved_mode:
        if not _M31_SAM3_STATE.get("remote_url"):
            await run_in_threadpool(_discover_shared_sam3_worker, True)
        if _M31_SAM3_STATE.get("remote_url"):
            resolved_mode = "remote"
        elif _M31_SAM3_STATE["offline_cache"]:
            resolved_mode = "offline_cache"
        elif hw.get("can_run_local_fp16") and hw.get("local_weights_found"):
            resolved_mode = "local"

    if not resolved_mode:
        return {
            "status": "needs_setup",
            "needs_setup": True,
            "detail": "Chưa có Google Colab URL, Offline JSONL Cache hay GPU cục bộ ≥ 8GB VRAM. Hãy bấm Kết nối Google Colab.",
            "sam3_status": _build_sam3_status_payload(root, check_local_8001=True),
        }

    _M31_SAM3_STATE["enabled"] = True
    _M31_SAM3_STATE["active_mode"] = resolved_mode
    return {
        "status": "success",
        "needs_setup": False,
        "sam3_status": _build_sam3_status_payload(root, check_local_8001=False),
    }


@app.post("/m31/sam3/config")
async def m31_sam3_config(
    request: Request,
    jsonl_file: Optional[UploadFile] = File(None),
):
    """Configure SAM 3 FP16 Remote GPU Worker URL or load an m31.sam3_pred.v1 Offline JSONL cache."""
    from m31_core.sam3_critic import (
        assess_sam3_hardware_capability,
        check_sam3_remote_health,
        load_sam3_offline_jsonl,
        parse_sam3_offline_jsonl_text,
    )

    if jsonl_file is not None:
        raw_bytes = await jsonl_file.read()
        try:
            parsed = parse_sam3_offline_jsonl_text(raw_bytes.decode("utf-8"))
        except Exception as e:
            raise HTTPException(status_code=422, detail=f"Invalid SAM 3 JSONL file: {e}")
        _M31_SAM3_STATE["offline_cache"] = parsed
        _M31_SAM3_STATE["offline_source"] = jsonl_file.filename or "uploaded.jsonl"
        _M31_SAM3_STATE["enabled"] = bool(parsed)
        _M31_SAM3_STATE["active_mode"] = "offline_cache" if parsed else "off"
        return {
            "status": "success",
            "enabled": _M31_SAM3_STATE["enabled"],
            "active_mode": _M31_SAM3_STATE["active_mode"],
            "offline_cache_count": len(parsed),
            "offline_source": _M31_SAM3_STATE["offline_source"],
            "sample_image_ids": list(parsed.keys())[:10],
        }

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Provide multipart 'jsonl_file' or JSON config body.")

    remote_health = None
    if body.get("clear_cache"):
        _M31_SAM3_STATE["offline_cache"] = {}
        _M31_SAM3_STATE["offline_source"] = None
        if _M31_SAM3_STATE.get("active_mode") == "offline_cache":
            _M31_SAM3_STATE["enabled"] = False
            _M31_SAM3_STATE["active_mode"] = "off"
    if "remote_url" in body:
        url_val = str(body.get("remote_url") or "").strip().rstrip("/")
        if url_val and body.get("ping", True):
            team_key = str(_load_sam3_colab_config().get("team_api_key") or "").strip() or None
            try:
                remote_health = await run_in_threadpool(check_sam3_remote_health, url_val, api_key=team_key)
            except Exception as e:
                raise HTTPException(status_code=502, detail=f"Không kết nối được Remote SAM 3 Worker tại '{url_val}': {e}")
        with _M31_SAM3_ROUTE_LOCK:
            _M31_SAM3_STATE["remote_url"] = url_val
            if url_val:
                worker = remote_health or {}
                gpu_name = str((worker.get("hardware") or {}).get("gpu_name") or "Remote GPU")
                source = "personal_colab" if worker.get("worker_mode") == "personal" else "manual"
                _M31_SAM3_STATE.update(
                    remote_gpu_name=gpu_name, enabled=True, active_mode="remote",
                    connection_source=source, user_opted_out=False,
                )
            elif _M31_SAM3_STATE.get("active_mode") == "remote":
                _M31_SAM3_STATE.update(
                    remote_gpu_name="", enabled=False, active_mode="off", connection_source="none",
                )
    if body.get("offline_jsonl_path"):
        p = Path(str(body["offline_jsonl_path"]))
        if not p.is_absolute():
            p = Path(__file__).resolve().parent / p
        if not p.is_file():
            raise HTTPException(status_code=404, detail=f"SAM 3 JSONL file not found: {p}")
        try:
            parsed = load_sam3_offline_jsonl(p)
        except Exception as e:
            raise HTTPException(status_code=422, detail=f"Invalid SAM 3 JSONL: {e}")
        _M31_SAM3_STATE["offline_cache"] = parsed
        _M31_SAM3_STATE["offline_source"] = str(p.name)
        _M31_SAM3_STATE["enabled"] = bool(parsed)
        _M31_SAM3_STATE["active_mode"] = "offline_cache" if parsed else "off"
    if "enabled" in body:
        _M31_SAM3_STATE["enabled"] = bool(body["enabled"])
        if not _M31_SAM3_STATE["enabled"]:
            _M31_SAM3_STATE["active_mode"] = "off"

    return {
        "status": "success",
        "enabled": _M31_SAM3_STATE["enabled"],
        "active_mode": _M31_SAM3_STATE["active_mode"],
        "remote_url": _M31_SAM3_STATE["remote_url"],
        "remote_gpu_name": _M31_SAM3_STATE["remote_gpu_name"],
        "remote_health": remote_health,
        "offline_cache_count": len(_M31_SAM3_STATE["offline_cache"]),
        "offline_source": _M31_SAM3_STATE["offline_source"],
        "hardware": assess_sam3_hardware_capability(root=Path(__file__).resolve().parent),
    }


@app.post("/m31/critic/audit_frame")
async def m31_critic_audit_frame(
    request: Request,
    file: Optional[UploadFile] = File(None),
    image_id: Optional[str] = Form(None),
    existing_boxes_json: Optional[str] = Form(None),
    critic_models_json: Optional[str] = Form(None),
    source_model_name: Optional[str] = Form(None),
    use_mobilesam: bool = Form(False),
    conf: float = Form(0.25),
    iou: float = Form(0.65),
    imgsz: int = Form(640),
    qa_policy_json: Optional[str] = Form(None),
    sam3_mode: str = Form("off"),
    sam3_remote_url: Optional[str] = Form(None),
    text_prompts_json: Optional[str] = Form(None),
    exemplar_boxes_json: Optional[str] = Form(None),
    allow_cpu_fp32: bool = Form(False),
):
    """Online Heterogeneous Label Critic (+ SAM 3 FP16 Concept/Exemplar) audit for a single CVAT frame."""
    if file is None:
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Provide multipart 'file' or JSON with 'image_base64'.")
        try:
            reject_ground_truth(body)
        except GroundTruthForbiddenError as e:
            raise HTTPException(status_code=400, detail=str(e))
        raw_b64 = str(body.get("image_base64") or "")
        if "," in raw_b64 and raw_b64.strip().lower().startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]
        try:
            decoded_bytes = base64.b64decode(raw_b64, validate=True)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid image_base64: {e}")
        raw_critics = body.get("critic_models") if body.get("critic_models") is not None else body.get("critic_models_json")
        if isinstance(raw_critics, str):
            raw_critics = json.loads(raw_critics) if raw_critics.strip().startswith("[") else [x.strip() for x in raw_critics.split(",") if x.strip()]
        raw_boxes = body.get("existing_boxes") if body.get("existing_boxes") is not None else body.get("existing_boxes_json")
        raw_policy = body.get("qa_policy") if body.get("qa_policy") is not None else body.get("qa_policy_json")
        if isinstance(raw_policy, str):
            raw_policy = json.loads(raw_policy)
        raw_prompts = body.get("text_prompts") if body.get("text_prompts") is not None else body.get("text_prompts_json")
        if isinstance(raw_prompts, str):
            raw_prompts = json.loads(raw_prompts) if raw_prompts.strip().startswith("[") else [x.strip() for x in raw_prompts.split(",") if x.strip()]
        raw_exemplars = body.get("exemplar_boxes") if body.get("exemplar_boxes") is not None else body.get("exemplar_boxes_json")
        if isinstance(raw_exemplars, str):
            raw_exemplars = json.loads(raw_exemplars)
        return await run_in_threadpool(
            _execute_critic_frame_audit,
            file_bytes=decoded_bytes,
            filename=body.get("filename"),
            image_id=body.get("image_id"),
            existing_boxes=raw_boxes,
            critic_models=raw_critics or [],
            source_model_name=body.get("source_model_name"),
            use_mobilesam=bool(body.get("use_mobilesam", use_mobilesam)),
            conf=float(body.get("conf", conf)),
            iou=float(body.get("iou", iou)),
            imgsz=int(body.get("imgsz", imgsz)),
            qa_policy=raw_policy if isinstance(raw_policy, dict) else None,
            sam3_mode=str(body.get("sam3_mode") or sam3_mode),
            sam3_remote_url=body.get("sam3_remote_url") or sam3_remote_url,
            text_prompts=raw_prompts or [],
            exemplar_boxes=raw_exemplars or [],
            allow_cpu_fp32=bool(body.get("allow_cpu_fp32", allow_cpu_fp32)),
        )

    file_bytes = await file.read()
    critics_list: List[str] = []
    if critic_models_json:
        try:
            parsed = json.loads(critic_models_json)
            critics_list = parsed if isinstance(parsed, list) else [str(parsed)]
        except Exception:
            critics_list = [x.strip() for x in critic_models_json.split(",") if x.strip()]
    policy_obj = None
    if qa_policy_json:
        try:
            policy_obj = json.loads(qa_policy_json)
        except Exception as e:
            raise HTTPException(status_code=422, detail=f"Invalid qa_policy_json: {e}")
    prompts_list: List[str] = []
    if text_prompts_json:
        try:
            p_val = json.loads(text_prompts_json)
            prompts_list = p_val if isinstance(p_val, list) else [str(p_val)]
        except Exception:
            prompts_list = [x.strip() for x in text_prompts_json.split(",") if x.strip()]
    exemplar_list: List[Dict[str, Any]] = []
    if exemplar_boxes_json:
        try:
            e_val = json.loads(exemplar_boxes_json)
            exemplar_list = e_val if isinstance(e_val, list) else []
        except Exception:
            exemplar_list = []

    return await run_in_threadpool(
        _execute_critic_frame_audit,
        file_bytes=file_bytes,
        filename=file.filename,
        image_id=image_id,
        existing_boxes=existing_boxes_json,
        critic_models=critics_list,
        source_model_name=source_model_name,
        use_mobilesam=bool(use_mobilesam),
        conf=float(conf),
        iou=float(iou),
        imgsz=int(imgsz),
        qa_policy=policy_obj if isinstance(policy_obj, dict) else None,
        sam3_mode=sam3_mode,
        sam3_remote_url=sam3_remote_url,
        text_prompts=prompts_list,
        exemplar_boxes=exemplar_list,
        allow_cpu_fp32=bool(allow_cpu_fp32),
    )


@app.post("/m31/critic/audit_job")
async def m31_critic_audit_job(request: Request):
    """Whole-Job Temporal Inconsistency Mining + structural QA summary for CVAT video/image sequences."""
    from m31_core.temporal_mining import mine_temporal_inconsistencies

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")
    try:
        reject_ground_truth(body)
    except GroundTruthForbiddenError as e:
        raise HTTPException(status_code=400, detail=str(e))

    frames = body.get("frames")
    if not isinstance(frames, list) or not frames:
        raise HTTPException(status_code=422, detail="Field 'frames' must be a non-empty list.")

    temporal = mine_temporal_inconsistencies(
        frames,
        match_iou=float(body.get("match_iou", 0.35)),
        gap_iou=float(body.get("gap_iou", 0.35)),
        context_radius=int(body.get("context_radius", 2)),
    )
    zero_box_frames = [int(f.get("frame", 0)) for f in frames if not (f.get("boxes") or [])]
    total_boxes = sum(len(f.get("boxes") or []) for f in frames)
    return {
        "status": "success",
        "job_id": body.get("job_id"),
        "n_frames": len(frames),
        "total_boxes": total_boxes,
        "zero_box_frames": zero_box_frames,
        "temporal_mining": temporal,
    }


# ==============================================================================
# M31 v2 · DATA MINING ENGINE: DEDUP, SLICE MATRIX, QUEUE P(x) & ANTI-LEAKAGE
# ==============================================================================
@app.post("/m31/mining/analyze_batch")
async def m31_mining_analyze_batch(request: Request):
    """Run Embedding Dedup, Auto-Slice Matrix, and Value-per-Cost Mining Queue P(x) on an uploaded/audited batch."""
    from m31_core.embedding_mining import (
        compute_dhash64,
        deduplicate_and_score_novelty,
        extract_image_embedding,
        infer_session_group,
    )
    from m31_core.mining_queue import build_mining_queue, estimate_annotation_cost_units
    from m31_core.slice_eval import build_slice_matrix, tag_image_slices

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")

    batch_id = str(body.get("batch_id") or "")
    entry = _get_hub_batch_or_404(batch_id)
    bundle = entry["audit_bundle"]
    items = bundle.get("items") or []
    if not items:
        raise HTTPException(status_code=422, detail="Batch contains no images to mine.")

    embedder = str(body.get("embedder") or "fast_descriptor")
    cosine_thresh = float(body.get("cosine_thresh", 0.95))
    dhash_thresh = int(body.get("dhash_hamming_thresh", 4))
    budget_pct = float(body.get("budget_pct", 35.0))
    exploration_pct = float(body.get("exploration_pct", 15.0)) / 100.0
    temporal_spacing = int(body.get("temporal_spacing", 2))
    max_slice_share = float(body.get("max_slice_share", 0.50))
    w_raw = body.get("weights") or [1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0]
    weights = (float(w_raw[0]), float(w_raw[1]), float(w_raw[2])) if len(w_raw) == 3 else (1 / 3, 1 / 3, 1 / 3)

    img_bytes_map = entry.get("image_bytes_by_id") or {}
    batch_dir = entry.get("batch_dir")

    def _run_mining_sync() -> Dict[str, Any]:
        emb_inputs: List[Dict[str, Any]] = []
        slice_records: List[Dict[str, Any]] = []
        used_backend = embedder

        for idx, it in enumerate(items):
            iid = str(it.image_id)
            raw_b = img_bytes_map.get(iid)
            if raw_b is None and batch_dir is not None:
                cand_p = Path(batch_dir) / str(it.rel_path)
                if cand_p.is_file():
                    raw_b = cand_p.read_bytes()

            img_bgr = None
            if raw_b:
                try:
                    img_bgr = decode_image_bytes(raw_b)
                except Exception:
                    img_bgr = None

            boxes = (it.prediction or {}).get("boxes") or []
            w_img = int((it.prediction or {}).get("image_width") or 1280)
            h_img = int((it.prediction or {}).get("image_height") or 720)
            s_info = tag_image_slices(img_bgr, boxes, image_width=w_img, image_height=h_img)

            # Extract embedding & dHash (fallback deterministic geometry vector when image bytes absent e.g. widget job-only)
            if img_bgr is not None:
                emb, used_backend = extract_image_embedding(img_bgr, backend=embedder)
                dhash = compute_dhash64(img_bgr)
            else:
                vec = np.zeros(16, dtype=np.float32)
                vec[0] = min(1.0, len(boxes) / 20.0)
                vec[1] = float(s_info["stats"]["n_small"]) / max(1.0, len(boxes))
                vec[2] = float(s_info["stats"]["max_overlap_iou"])
                vec[3] = float(it.risk_score or 0.0)
                vec[4 + (idx % 12)] = 0.05
                nrm = float(np.linalg.norm(vec))
                emb = vec / nrm if nrm > 1e-8 else vec
                dhash = None

            emb_inputs.append({"image_id": iid, "embedding": emb, "dhash": dhash})

            q_score = it.audit.get("quality_score")
            u_est = min(1.0, max(0.0, float(it.risk_score or 0.0)))
            slice_records.append(
                {
                    "image_id": iid,
                    "file_name": it.file_name,
                    "slice_info": s_info,
                    "quality_score": float(q_score) if q_score is not None else None,
                    "uncertainty_u": u_est,
                    "n_tide_errors": len(it.risk_reasons or []),
                }
            )

        dedup = deduplicate_and_score_novelty(
            emb_inputs,
            cosine_thresh=cosine_thresh,
            dhash_hamming_thresh=dhash_thresh,
        )
        slice_mat = build_slice_matrix(slice_records)

        queue_candidates: List[Dict[str, Any]] = []
        total_cost_unique = 0.0
        for idx, (it, srec) in enumerate(zip(items, slice_records)):
            iid = str(it.image_id)
            d_info = dedup["per_image"].get(iid, {})
            s_info = srec["slice_info"]
            flags = s_info["flags"]
            cost_c = estimate_annotation_cost_units(
                n_boxes=len((it.prediction or {}).get("boxes") or []),
                expected_edit_burden=it.audit.get("expected_edit_burden"),
                is_crowded=bool(flags.get("crowded")),
                is_night_or_blur=bool(s_info["lighting"] in ("night", "dusk") or flags.get("blurry")),
            )
            if not d_info.get("is_duplicate"):
                total_cost_unique += cost_c
            weak_tags = slice_mat["per_image_weak_tags"].get(iid, [])
            primary_slice = weak_tags[0] if weak_tags else f"{s_info['lighting']}+normal"
            queue_candidates.append(
                {
                    "image_id": iid,
                    "file_name": it.file_name,
                    "session_id": infer_session_group(it.file_name),
                    "frame": idx,
                    "uncertainty_u": srec["uncertainty_u"],
                    "novelty_n": d_info.get("novelty_n", 0.5),
                    "relevance_r": slice_mat["per_image_relevance"].get(iid, 0.2),
                    "cost_c": cost_c,
                    "is_duplicate": bool(d_info.get("is_duplicate", False)),
                    "primary_slice": primary_slice,
                    "weak_tags": weak_tags,
                }
            )

        budget_cost = body.get("budget_cost")
        if budget_cost is None:
            budget_cost = max(0.5, round(total_cost_unique * (max(5.0, min(100.0, budget_pct)) / 100.0), 3))

        queue = build_mining_queue(
            queue_candidates,
            budget_cost=float(budget_cost),
            weights=weights,
            exploration_pct=exploration_pct,
            temporal_spacing=temporal_spacing,
            max_slice_share=max_slice_share,
            model_version=str(entry.get("scope_id") or "m31_v2"),
        )

        # Compact 2D concept map points for UI scatter plot
        sel_ids = {r["sample"] for r in queue["selected_batch"]}
        concept_points = []
        for it, srec in zip(items, slice_records):
            iid = str(it.image_id)
            di = dedup["per_image"].get(iid, {})
            concept_points.append(
                {
                    "image_id": iid,
                    "file_name": it.file_name,
                    "x": di.get("x_2d", 0.0),
                    "y": di.get("y_2d", 0.0),
                    "is_duplicate": bool(di.get("is_duplicate", False)),
                    "selected": iid in sel_ids,
                    "lighting": srec["slice_info"]["lighting"],
                    "novelty_n": di.get("novelty_n", 0.0),
                }
            )

        return {
            "status": "success",
            "batch_id": batch_id,
            "embedder_used": used_backend,
            "deduplication": {
                "n_total": dedup["n_total"],
                "n_unique": dedup["n_unique"],
                "n_duplicates": dedup["n_duplicates"],
                "duplicate_rate": dedup["duplicate_rate"],
                "top_duplicate_clusters": [c for c in dedup["clusters"] if c["size"] > 1][:20],
            },
            "slice_matrix": {
                "columns": slice_mat["columns"],
                "rows": slice_mat["rows"],
                "weak_slices": slice_mat["weak_slices"],
            },
            "mining_queue": queue,
            "concept_map_points": concept_points,
        }

    result = await run_in_threadpool(_run_mining_sync)
    entry["mining_analysis"] = result
    return result


@app.post("/m31/mining/check_split_leakage")
async def m31_mining_check_split_leakage(request: Request):
    """Verify Slide 17 Grouped Split & Cross-Split Near-Duplicate Anti-Leakage Gate."""
    from m31_core.embedding_mining import check_grouped_split_leakage

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")
    records = body.get("records")
    if not isinstance(records, list) or not records:
        raise HTTPException(status_code=422, detail="Field 'records' must be a non-empty list.")
    res = check_grouped_split_leakage(
        records,
        cosine_thresh=float(body.get("cosine_thresh", 0.93)),
        dhash_hamming_thresh=int(body.get("dhash_hamming_thresh", 4)),
    )
    return {"status": "success", **res}


def check_or_free_port(host: str, port: int, force_restart: bool = False) -> bool:
    """Kiểm tra xem cổng đã có tiến trình nào chiếm dụng chưa.
    Báo khi AutoCVAT đã chạy. Chỉ giải phóng cổng khi có yêu cầu --restart.
    """
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.6)
        if s.connect_ex((host, port)) == 0:
            if not force_restart:
                try:
                    import urllib.request, json
                    req = urllib.request.Request(f"http://{host}:{port}/health")
                    with urllib.request.urlopen(req, timeout=1.0) as resp:
                        data = json.loads(resp.read().decode())
                        if resp.status == 200 and str(data.get("service", "")).startswith("AutoCVAT Assistant API Server"):
                            print("\n" + "=" * 68)
                            print(f"[INFO] AutoCVAT Server HIEN DANG CHAY va san sang tai http://{host}:{port}!")
                            print(f"   Dich vu   : {data.get('service')} (v{data.get('version')})")
                            print(f"   Trang thai: Online ({data.get('device_name', 'OK')})")
                            print("   => Ban da co the mo trang CVAT va su dung ngay ma khong can bat lai!")
                            print("   (De khoi dong lai tu dau, hay them tham so --restart hoac tat tien trinh cu)")
                            print("=" * 68 + "\n")
                            return False
                except Exception:
                    pass
                raise SystemExit(f"[AutoCVAT Server] Cong {port} dang duoc su dung: {host}:{port}.")

            print(f"[AutoCVAT Server] Cong {port} dang bi chiem boi tien trinh cu. Dang tu dong giai phong...")
            try:
                out = subprocess.check_output(
                    f"netstat -ano | findstr :{port} | findstr LISTENING", shell=True,
                    creationflags=_NO_CONSOLE_WINDOW,
                ).decode()
                for line in out.strip().splitlines():
                    parts = line.strip().split()
                    if len(parts) >= 5:
                        old_pid = int(parts[-1])
                        if old_pid != os.getpid():
                            subprocess.run(
                                ["taskkill", "/F", "/PID", str(old_pid)], capture_output=True,
                                creationflags=_NO_CONSOLE_WINDOW,
                            )
                time.sleep(1)
            except Exception as e:
                print(f"[AutoCVAT Server] Canh bao giai phong cong: {e}")
    return True


def _ensure_local_sam3_worker_running(host: str = "127.0.0.1", port: int = 8001) -> Optional[Any]:
    """Auto-start lightweight local SAM 3 worker on port 8001 alongside AutoCVAT server."""
    import atexit
    import subprocess

    _M31_SAM3_STATE["local_worker_port"] = int(port)
    probe = _probe_local_sam3_worker(host=host, port=port, timeout=0.45)
    if probe.get("online"):
        print(f"[SAM 3 Worker] Cong {port} da san sang tai {probe['url']}")
        return None

    worker_script = Path(__file__).resolve().parent / "tools" / "sam3_gpu_worker.py"
    if not worker_script.is_file():
        return None

    try:
        kwargs: Dict[str, Any] = {
            "cwd": str(Path(__file__).resolve().parent),
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if sys.platform.startswith("win"):
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            [sys.executable, str(worker_script), "--host", str(host), "--port", str(port)],
            **kwargs,
        )
        _M31_SAM3_STATE["local_worker_pid"] = proc.pid

        def _cleanup_worker():
            try:
                if proc.poll() is None:
                    proc.terminate()
            except Exception:
                pass

        atexit.register(_cleanup_worker)
        for _ in range(12):
            if _probe_local_sam3_worker(host=host, port=port, timeout=0.35).get("online"):
                print(f"[SAM 3 Worker] Da tu dong khoi chay local worker tai http://{host}:{port}")
                return proc
            time.sleep(0.25)
        print(f"[SAM 3 Worker] Da kich hoat nen tren http://{host}:{port} (PID {proc.pid})")
        return proc
    except Exception as e:
        print(f"[SAM 3 Worker] Khong the tu dong khoi chay cong {port}: {e}")
        return None


def _start_background_server(args: argparse.Namespace) -> None:
    script = Path(__file__).resolve()
    log_path = script.parent / "scratch" / "autocvat_server.log"
    command = [
        sys.executable, "-u", str(script),
        "--host", args.host, "--port", str(args.port), "--sam3-port", str(args.sam3_port),
    ]
    if args.no_sam3_worker:
        command.append("--no-sam3-worker")
    if args.reload:
        command.append("--reload")

    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("ab") as log:
        process = subprocess.Popen(
            command, cwd=str(script.parent), stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT,
            creationflags=_BACKGROUND_SERVER_FLAGS, start_new_session=os.name != "nt",
        )
    print(f"[AutoCVAT Server] Dang khoi dong nen (PID {process.pid}) tai http://{args.host}:{args.port}")
    print(f"[AutoCVAT Server] Log: {log_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=f"{app.title} v{app.version}")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Host address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5000, help="Port (default: 5000)")
    parser.add_argument("--sam3-port", type=int, default=8001, help="Local SAM 3 worker port (default: 8001)")
    parser.add_argument("--no-sam3-worker", action="store_true", help="Disable auto-starting local SAM 3 worker on port 8001")
    parser.add_argument("-d", "--daemon", action="store_true", help="Start in the background and write logs to scratch/autocvat_server.log")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload on code change")
    parser.add_argument("--restart", action="store_true", help="Force restart if port is already in use")
    args = parser.parse_args()

    if not check_or_free_port(args.host, args.port, force_restart=args.restart):
        sys.exit(0)

    if args.daemon:
        try:
            _start_background_server(args)
        except OSError as exc:
            raise SystemExit(f"[AutoCVAT Server] Khong the khoi chay nen: {exc}") from exc
        sys.exit(0)

    if not args.no_sam3_worker:
        _ensure_local_sam3_worker_running(host=args.host, port=args.sam3_port)

    import threading
    threading.Thread(target=lambda: _discover_shared_sam3_worker(force=True), daemon=True).start()

    try:
        load_model(DEFAULT_MODEL_NAME)
    except Exception as e:
        print(f"[AutoCVAT Server] Notice: Could not pre-cache {DEFAULT_MODEL_NAME}: {e}")

    print("\n" + "=" * 68)
    print(f"🚀 AutoCVAT Local API Server v{app.version} starting on http://{args.host}:{args.port}")
    print(f"   API Docs & Health   : http://{args.host}:{args.port}/health")
    print(f"   SAM 3 Local Worker  : http://{args.host}:{args.sam3_port}/health")
    print(f"   Model Evaluation    : http://{args.host}:{args.port}/models/evaluate")
    print(f"   A/B Comparison API  : http://{args.host}:{args.port}/predict_ab")
    print(f"   In-Browser Script   : http://{args.host}:{args.port}/widget.js")
    print("   Ready to serve CVAT Localhost & app.cvat.ai")
    print("=" * 68 + "\n")

    uvicorn.run("server:app", host=args.host, port=args.port, reload=args.reload)
