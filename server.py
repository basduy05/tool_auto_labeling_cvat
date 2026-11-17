import os
import sys
import glob
import time
import json
import base64
import argparse
import unicodedata
from typing import Optional, List, Dict, Any

import cv2
import numpy as np
import torch
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
import uvicorn
from ultralytics import YOLO
from nodes.FaceCalibration import apply_face_calibration, validate_calibration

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
    "tut_kuk": ["tut_kuk", "tut-kuk", "tut kuk", "tuk_tuk", "tuk-tuk", "tuk tuk", "tuktuk", "xe lam", "ba gac", "ba gác", "xe ba gac", "xe ba gác", "auto rickshaw", "autorickshaw", "tricycle", "xe 3 banh", "xe ba bánh"],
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
    }
}

def overlapping_regions(width: int, height: int) -> List[tuple]:
    """Four overlapping views, in original-image coordinates."""
    if max(width, height) < 640 or min(width, height) < 320:
        return []
    tile_w, tile_h = int(width * 0.65), int(height * 0.65)
    return [(x, y, x + tile_w, y + tile_h)
            for y in (0, height - tile_h) for x in (0, width - tile_w)]


def box_iou(first, second) -> float:
    intersection = max(0.0, min(first[2], second[2]) - max(first[0], second[0])) * max(0.0, min(first[3], second[3]) - max(first[1], second[1]))
    first_area = max(0.0, first[2]-first[0]) * max(0.0, first[3]-first[1])
    second_area = max(0.0, second[2]-second[0]) * max(0.0, second[3]-second[1])
    union = first_area + second_area - intersection
    return intersection / union if union > 0 else 0.0


def suppress_duplicate_detections(detections, threshold=0.7):
    """Keep overlapping distinct objects and never merge or relabel neighbours."""
    kept = []
    for detection in sorted(detections, key=lambda item: item['conf'], reverse=True):
        if any(detection['cls_id'] == previous['cls_id'] and box_iou(detection['box'], previous['box']) >= threshold for previous in kept):
            continue
        kept.append(detection)
    return kept


def flag_uncorroborated_detections(detections):
    """Low-score objects seen only in a supplementary view need human approval."""
    for detection in detections:
        detection['requires_confirmation'] = detection.get('view_id', 0) != 0 and detection['conf'] < 0.45 and not any(
            other is not detection and other.get('view_id', 0) != detection.get('view_id', 0) and
            other['cls_id'] == detection['cls_id'] and box_iou(other['box'], detection['box']) >= 0.5
            for other in detections
        )
    return detections


class FaceLandmarkDetector:
    _instance = None

    def __init__(self):
        self.detector = None
        self.calibration = None
        calibration_path=os.path.join(os.path.dirname(__file__),'weights','face_landmark_calibration.json')
        if os.path.isfile(calibration_path):
            try:
                with open(calibration_path,encoding='utf-8') as file:
                    calibration=json.load(file)
                if not validate_calibration(calibration): raise ValueError('Invalid or unbounded calibration coefficients')
                self.calibration=calibration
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
        size = float(max(high-low))
        if size < 8 or size > min(w, h) * 0.5:
            return points, False, None
        padding = int(size * 0.45)
        x0, y0 = max(0, int(low[0])-padding), max(0, int(low[1])-padding)
        x1, y1 = min(w, int(high[0])+padding+1), min(h, int(high[1])+padding+1)
        import mediapipe as mp
        crop = rgb[y0:y1, x0:x1].copy()
        if not crop.size:
            return points, True, None
        result = self.detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop))
        candidates = []
        for landmarks in result.face_landmarks:
            refined = np.asarray([(landmark.x * (x1-x0)+x0, landmark.y * (y1-y0)+y0) for landmark in landmarks])
            if refined.shape != values.shape or not np.isfinite(refined).all():
                continue
            bbox = [*refined.min(axis=0), *refined.max(axis=0)]
            overlap = box_iou([*low, *high], bbox)
            if overlap >= 0.5:
                candidates.append((overlap, refined))
        if not candidates:
            return points, True, None
        refined = max(candidates, key=lambda candidate: candidate[0])[1]
        displacement = float(np.mean(np.linalg.norm(values-refined, axis=1)))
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
            if high_recall or not detected_faces:
                # Full-frame face detection can miss small faces in driving scenes.
                # Haar proposes crops; MediaPipe still validates each face and landmarks.
                cascade = getattr(self, '_face_cascade', None)
                if cascade is None:
                    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
                    self._face_cascade = cascade
                if not cascade.empty():
                    candidates = cascade.detectMultiScale(
                        cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY),
                        scaleFactor=1.1, minNeighbors=3, minSize=(30, 30)
                    )
                    for x, y, box_w, box_h in candidates:
                        padding = int(max(box_w, box_h) * 0.5)
                        x0, y0 = max(0, int(x) - padding), max(0, int(y) - padding)
                        x1, y1 = min(w, int(x + box_w) + padding), min(h, int(y + box_h) + padding)
                        crop = rgb[y0:y1, x0:x1].copy()
                        if not crop.size:
                            continue
                        crop_result = self.detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop))
                        detected_faces.extend((landmarks, x0, y0, x1-x0, y1-y0) for landmarks in crop_result.face_landmarks)

            if high_recall:
                for x0, y0, x1, y1 in overlapping_regions(w, h):
                    tile_result = self.detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb[y0:y1, x0:x1].copy()))
                    detected_faces.extend((landmarks, x0, y0, x1-x0, y1-y0) for landmarks in tile_result.face_landmarks)
                gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
                if float(gray.mean()) < 65 or float(gray.std()) < 30:
                    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
                    lab[:, :, 0] = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(lab[:, :, 0])
                    enhanced = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
                    enhanced_result = self.detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=enhanced))
                    detected_faces.extend((landmarks, 0, 0, w, h) for landmarks in enhanced_result.face_landmarks)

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
                duplicate = False
                for existing_face in faces_data:
                    ex1, ey1, ex2, ey2 = existing_face['box']
                    intersection = max(0, min(max_x, ex2) - max(min_x, ex1)) * max(0, min(max_y, ey2) - max(min_y, ey1))
                    union = (max_x-min_x) * (max_y-min_y) + (ex2-ex1) * (ey2-ey1) - intersection
                    if union > 0 and intersection / union > 0.5:
                        duplicate = True
                        break
                if duplicate:
                    continue

                needs_review, disagreement = False, None
                if high_recall:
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
                # x nhỏ hơn = bên trái ảnh (longmaytrai, mattrai)
                # x lớn hơn = bên phải ảnh (longmayphai, matphai)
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
                if calibrate and getattr(self,'calibration',None):
                    face_dict=apply_face_calibration(face_dict,self.calibration)
                faces_data.append(face_dict)

            return faces_data
        except Exception as e:
            print(f"[AutoCVAT AI Server] FaceLandmark extract error: {e}")
            return []

app = FastAPI(
    title="AutoCVAT Assistant API Server",
    description="Real-time in-browser auto-annotation engine with smart model evaluation, A/B testing & skeleton/mask/face support",
    version="2.8.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r".*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

MODEL_CACHE: Dict[str, YOLO] = {}
DEFAULT_MODEL_NAME = "yolo11m.pt"


def get_available_models() -> List[str]:
    """Finds all .pt model weights in current dir, weights/ subdir, and parent."""
    base_dir = os.path.dirname(__file__)
    found = []
    search_dirs = [
        base_dir,
        os.path.join(base_dir, "weights"),
        os.path.join(base_dir, "..")
    ]
    for d in search_dirs:
        if os.path.exists(d):
            found.extend(glob.glob(os.path.join(d, "*.pt")))

    models = [os.path.basename(m) for m in found if os.path.isfile(m)]
    return sorted(list(set(models)))


def load_model(model_name: str) -> YOLO:
    """Loads a YOLO model, searching local paths first, caching it in memory."""
    global MODEL_CACHE
    if model_name not in MODEL_CACHE:
        base_dir = os.path.dirname(__file__)
        candidate_paths = [
            os.path.join(base_dir, "weights", model_name),
            os.path.join(base_dir, model_name),
            os.path.join(base_dir, "..", model_name),
            model_name,
            os.path.join(os.getcwd(), model_name),
        ]
        target_path = None
        for p in candidate_paths:
            if os.path.isfile(p):
                target_path = p
                break

        if target_path is None:
            raise HTTPException(status_code=503, detail=(
                f"Không tìm thấy model '{model_name}'. "
                "Hãy đặt file model vào thư mục weights rồi thử lại."
            ))

        print(f"[AutoCVAT Server] Loading model: {target_path} ...")
        try:
            MODEL_CACHE[model_name] = YOLO(target_path)
        except Exception as error:
            raise HTTPException(status_code=503, detail=f"Không nạp được model '{model_name}': {error}") from error
        print(f"[AutoCVAT Server] Model '{model_name}' loaded successfully.")
    return MODEL_CACHE[model_name]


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
    mask_uint8 = (mask_np * 255).astype(np.uint8)
    if mask_uint8.shape[:2] != (img_h, img_w):
        mask_uint8 = cv2.resize(mask_uint8, (img_w, img_h), interpolation=cv2.INTER_NEAREST)

    contours, _ = cv2.findContours(mask_uint8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return []

    max_contour = max(contours, key=cv2.contourArea)
    if cv2.contourArea(max_contour) < 10:
        return []

    if epsilon_factor > 0:
        epsilon = epsilon_factor * cv2.arcLength(max_contour, True)
        approx = cv2.approxPolyDP(max_contour, epsilon, True)
    else:
        approx = max_contour

    flat_points = approx.reshape(-1).tolist()
    if len(flat_points) < 6:
        return []
    return [round(float(p), 1) for p in flat_points]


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
    """Health check endpoint with hardware details and available models."""
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    device_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
    return {
        "status": "online",
        "service": "AutoCVAT Assistant API Server v2.8",
        "version": "2.8.0",
        "device": device,
        "device_name": device_name,
        "available_models": get_available_models(),
        "loaded_models": list(MODEL_CACHE.keys())
    }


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
        return FileResponse(snippet_path, media_type="application/javascript")
    raise HTTPException(status_code=404, detail="Widget script not found on server")


@app.get("/autocvat.user.js")
@app.get("/widget.user.js")
def get_userscript():
    user_script_path = os.path.join(os.path.dirname(__file__), "web_client", "autocvat_widget.user.js")
    if os.path.exists(user_script_path):
        return FileResponse(user_script_path, media_type="application/javascript")
    raise HTTPException(status_code=404, detail="Userscript not found on server")


@app.post("/load_model")
def preload_model(model_name: str = Form(DEFAULT_MODEL_NAME)):
    try:
        load_model(model_name)
        return {"status": "success", "message": f"Model '{model_name}' loaded successfully."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==============================================================================
# Lõi Suy Luận Nội Bộ (Internal Inference Engine)
# ==============================================================================
def collect_yolo_boxes(predictions, model_names, parsed_mapping, label_names, model_name,
                       image_width, image_height, min_area, *, offset_x=0, offset_y=0,
                       view_width=None, view_height=None, with_masks=False, with_keypoints=False, view_id=0):
    if not hasattr(predictions, 'boxes') or predictions.boxes is None:
        return []
    view_width = image_width if view_width is None else view_width
    view_height = image_height if view_height is None else view_height
    boxes = predictions.boxes.xyxy.cpu().numpy()
    scores = predictions.boxes.conf.cpu().numpy()
    classes = predictions.boxes.cls.cpu().numpy().astype(int)
    detections = []
    for index, (coordinates, score, cls_id) in enumerate(zip(boxes, scores, classes)):
        cls_id = int(cls_id)
        detected_name = str(model_names.get(cls_id, '')).lower()
        label_id = resolve_cvat_label_id(detected_name, cls_id, parsed_mapping, label_names, is_coco='vinai' not in model_name)
        if label_id is None or not np.isfinite(coordinates).all():
            continue
        x1, y1, x2, y2 = map(float, coordinates)
        # A box cut by an internal tile edge is incomplete; another overlapping
        # tile or the full-image pass supplies the complete object.
        if ((offset_x > 0 and x1 <= 2) or (offset_y > 0 and y1 <= 2) or
            (offset_x + view_width < image_width and x2 >= view_width-2) or
            (offset_y + view_height < image_height and y2 >= view_height-2)):
            continue
        x1, x2 = np.clip([x1+offset_x, x2+offset_x], 0, image_width)
        y1, y2 = np.clip([y1+offset_y, y2+offset_y], 0, image_height)
        if (x2-x1) * (y2-y1) < min_area or min(x2-x1, y2-y1) < 3:
            continue
        detections.append({
            'box': [round(float(value), 1) for value in (x1, y1, x2, y2)],
            'conf': round(float(score), 3), 'cls_id': cls_id,
            'detected_name': detected_name, 'label_name': detected_name or f'class_{cls_id}',
            'cvat_label_id': label_id,
            'mask_index': index if with_masks else None,
            'kp_index': index if with_keypoints else None,
            'view_id': view_id
        })
    return detections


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
    min_box_area = guideline_rules.get("min_box_area", 64)
    border_margin = guideline_rules.get("border_margin", 3.0)
    high_recall = guideline_rules.get('high_recall', True) is not False

    matched_face_labels = resolve_face_labels(name_to_cvat_id)
    face_label_ids = set(matched_face_labels.values())
    face_only = task == 'face' or model_name == 'mediapipe-face' or (
        bool(name_to_cvat_id) and all(label_id in face_label_ids for label_id in name_to_cvat_id.values())
    )
    is_segmentation = not face_only and task == "segment"
    is_pose = not face_only and (task in ("pose", "skeleton") or "pose" in model_name)
    model_names_map = {}
    predictions = None
    t_before = time.time()
    if not face_only:
        model = load_model(model_name)
        model_names_map = model.names if hasattr(model, "names") else {}
        try:
            results = model.predict(
                source=img,
                conf=conf,
                iou=iou,
                imgsz=imgsz,
                retina_masks=is_segmentation,
                max_det=1000,
                verbose=False
            )
            predictions = results[0]
        except Exception as error:
            raise HTTPException(status_code=500, detail=f"Suy luận model '{model_name}' thất bại: {error}") from error
    t_after = time.time()

    raw_detections = []

    has_masks = (is_segmentation and hasattr(predictions, "masks") and predictions.masks is not None)
    masks_data = predictions.masks.data.cpu().numpy() if has_masks else None

    has_keypoints = (is_pose and hasattr(predictions, "keypoints") and predictions.keypoints is not None)
    keypoints_xy = predictions.keypoints.xy.cpu().numpy() if has_keypoints else None
    keypoints_conf = predictions.keypoints.conf.cpu().numpy() if has_keypoints else None

    raw_detections = collect_yolo_boxes(
        predictions, model_names_map, parsed_mapping, name_to_cvat_id, model_name,
        img_w, img_h, min_box_area, with_masks=has_masks, with_keypoints=has_keypoints
    )
    if high_recall and not face_only and not is_pose and not is_segmentation:
        for view_id, (x0, y0, x1, y1) in enumerate(overlapping_regions(img_w, img_h), start=1):
            try:
                tile_predictions = model.predict(source=img[y0:y1, x0:x1].copy(), conf=conf, iou=iou,
                                                 imgsz=min(imgsz, 960), max_det=1000, verbose=False)[0]
            except Exception as error:
                raise HTTPException(status_code=500, detail=f"Quét vùng ảnh bằng '{model_name}' thất bại: {error}") from error
            raw_detections.extend(collect_yolo_boxes(
                tile_predictions, model_names_map, parsed_mapping, name_to_cvat_id, model_name,
                img_w, img_h, min_box_area, offset_x=x0, offset_y=y0, view_width=x1-x0, view_height=y1-y0, view_id=view_id
            ))
        t_after = time.time()

    # Khử trùng lặp box & lồng khối xe tải
    cleaned_detections = suppress_duplicate_detections(flag_uncorroborated_detections(raw_detections)) if high_recall else suppress_contained_and_duplicate_vehicles(raw_detections, iou_thresh=iou)

    # Tính toán thuộc tính tự động (truncated, occluded_level, can_review)
    enriched_detections = calculate_attributes(cleaned_detections, img_w, img_h, border_margin=border_margin)

    # Chuyển đổi thành cấu trúc Shapes CVAT
    shapes = []
    for d in enriched_detections:
        cvat_id = d["cvat_label_id"]
        box = d["box"]
        conf_pct = int(d["conf"] * 100)

        # Polygon mask
        if is_segmentation and masks_data is not None and d["mask_index"] is not None:
            idx = d["mask_index"]
            if idx < len(masks_data):
                epsilon = 0.0015 if minimize_points else 0.0005
                poly = simplify_mask_to_polygon(masks_data[idx], img_w, img_h, epsilon_factor=epsilon)
                if len(poly) >= 6:
                    shapes.append({
                        "type": "polygon",
                        "frame": frame_number,
                        "label_id": cvat_id,
                        "label_name": d["label_name"],
                        "confidence": conf_pct,
                        "points": poly,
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
            "can_review": "true" if d.get('requires_confirmation') else d["can_review"],
            "requires_confirmation": d.get('requires_confirmation', False),
            "attributes": [],
            "source": "manual"
        })

    # Trích xuất Face Landmarks & Face Skeletons chi tiết (MediaPipe FaceMesh)
    # Tự động kích hoạt khi project có bất kỳ nhãn giải phẫu mặt nào (longmaytrai, songmui, moingoai,...)
    should_run_face = face_only or bool(matched_face_labels) or (task in ("pose", "skeleton", "all")) or ("pose" in model_name)
    if should_run_face and img is not None:
        fl_detector = FaceLandmarkDetector.get_instance()
        if matched_face_labels and fl_detector.detector is None:
            raise HTTPException(status_code=503, detail=(
                "Chưa khởi tạo được MediaPipe Face Landmarker. "
                "Kiểm tra thư viện mediapipe và weights/face_landmarker.task, rồi khởi động lại AI server."
            ))
        face_results = fl_detector.extract_landmarks(img, high_recall=high_recall,
                                                     calibrate=guideline_rules.get('calibrate_landmarks',True) is not False)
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
                        shapes.append({
                            "type": shape_type,
                            "frame": frame_number,
                            "label_id": matched_face_labels[part_key],
                            "label_name": part_key,
                            "confidence": None,
                            "points": pts,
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
        "model_used": "MediaPipe Face Landmarker" if face_only else model_name,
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
    guideline: Optional[str] = Form(None)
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

    # Auto model resolution & Hybrid Dual-Head Execution
    available = get_available_models()
    if model_name in ("auto", "hybrid", "hybrid_dual_head", "hybrid-dual-head", "hybrid_ensemble", "") or not model_name:
        if task in ("pose", "skeleton"):
            model_name = "yolo11n-pose.pt" if "yolo11n-pose.pt" in available else "yolo11m-pose.pt"
        elif task == "segment":
            model_name = "yolov8m-seg.pt" if "yolov8m-seg.pt" in available else "yolo11n-seg.pt"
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

    res = execute_model_inference(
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AutoCVAT Assistant Backend Server v2.7")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Host address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5000, help="Port (default: 5000)")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload on code change")
    args = parser.parse_args()

    try:
        load_model(DEFAULT_MODEL_NAME)
    except Exception as e:
        print(f"[AutoCVAT Server] Notice: Could not pre-cache {DEFAULT_MODEL_NAME}: {e}")

    print("\n" + "=" * 68)
    print(f"🚀 AutoCVAT Local API Server v2.0 starting on http://{args.host}:{args.port}")
    print(f"   API Docs & Health   : http://{args.host}:{args.port}/health")
    print(f"   Model Evaluation    : http://{args.host}:{args.port}/models/evaluate")
    print(f"   A/B Comparison API  : http://{args.host}:{args.port}/predict_ab")
    print(f"   In-Browser Script   : http://{args.host}:{args.port}/widget.js")
    print("   Ready to serve CVAT Localhost & app.cvat.ai")
    print("=" * 68 + "\n")

    uvicorn.run("server:app", host=args.host, port=args.port, reload=args.reload)
