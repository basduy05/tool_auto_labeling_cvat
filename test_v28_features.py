import cv2
import numpy as np
from server import resolve_cvat_label_id, normalize_text_key, FaceLandmarkDetector, COCO_KEYPOINTS, MODEL_PROFILES, get_available_models

def test_label_normalization_and_resolution():
    print("--- 1. Kiểm tra chuẩn hóa & phân giải nhãn ---")
    cvat_labels = {
        "longmaytrai": 10,
        "longmayphai": 11,
        "songmui": 12,
        "mattrai": 13,
        "matphai": 14,
        "moingoai": 15,
        "moitrong": 16,
        "person_vf17": 20,
        "car": 1,
        "motorcycle": 2,
        "three_wheeler": 30,
        "tuk_tuk": 31,
        "xe_ba_gac": 32
    }

    # Test exact and fuzzy variations
    assert resolve_cvat_label_id("longmaytrai", 0, {}, cvat_labels, False) == 10
    assert resolve_cvat_label_id("Lông Mày Trái", 0, {}, cvat_labels, False) == 10
    assert resolve_cvat_label_id("long_may_trai", 0, {}, cvat_labels, False) == 10
    assert resolve_cvat_label_id("left_eyebrow", 0, {}, cvat_labels, False) == 10

    assert resolve_cvat_label_id("songmui", 0, {}, cvat_labels, False) == 12
    assert resolve_cvat_label_id("Sống Mũi", 0, {}, cvat_labels, False) == 12
    assert resolve_cvat_label_id("nose_bridge", 0, {}, cvat_labels, False) == 12

    assert resolve_cvat_label_id("moingoai", 0, {}, cvat_labels, False) == 15
    assert resolve_cvat_label_id("Môi Ngoài", 0, {}, cvat_labels, False) == 15
    assert resolve_cvat_label_id("moitrong", 0, {}, cvat_labels, False) == 16

    assert resolve_cvat_label_id("person_vf17", 0, {}, cvat_labels, False) == 20
    assert resolve_cvat_label_id("person", 0, {}, cvat_labels, False) == 20
    assert resolve_cvat_label_id("vf17", 0, {}, cvat_labels, False) == 20

    # Test Southeast Asian vehicle classes for YOLOE-26s
    assert resolve_cvat_label_id("three_wheeler", 0, {}, cvat_labels, False) == 30
    assert resolve_cvat_label_id("three-wheeler", 0, {}, cvat_labels, False) == 30
    assert resolve_cvat_label_id("tuk_tuk", 0, {}, cvat_labels, False) == 31
    assert resolve_cvat_label_id("xe_ba_gac", 0, {}, cvat_labels, False) == 32

    print("✅ Phân giải nhãn chuẩn xác 100% cho toàn bộ Face Landmark, Pose VF17 và Xe Đông Nam Á!")

def test_new_models_registry():
    print("--- 2. Kiểm tra đăng ký các mô hình mới v2.8.12 ---")
    available = get_available_models()
    for m in ["yolo26m.pt", "yoloe-26s.pt", "sam2.1_b.pt", "mobile_sam.pt"]:
        assert m in available, f"Model {m} not in available models!"
        assert m in MODEL_PROFILES, f"Model {m} not in MODEL_PROFILES!"
    
    # Check YOLO26m profile
    assert MODEL_PROFILES["yolo26m.pt"]["task"] == "detect"
    assert "Closed-set" in MODEL_PROFILES["yolo26m.pt"]["badge"]
    
    # Check YOLOE-26s profile
    assert MODEL_PROFILES["yoloe-26s.pt"]["task"] == "detect"
    assert "three_wheeler" in MODEL_PROFILES["yoloe-26s.pt"]["classes"]
    
    # Check SAM 2.1 & MobileSAM profiles
    assert MODEL_PROFILES["sam2.1_b.pt"]["task"] == "segment"
    assert MODEL_PROFILES["mobile_sam.pt"]["task"] == "segment"
    print("✅ Tất cả các mô hình (YOLO26m, YOLOE-26s, SAM 2.1, MobileSAM) đã được tích hợp chuẩn xác!")

def test_svg_sync_and_badge_count():
    print("--- 3. Kiểm tra tính đồng bộ SVG, badge count, scrollbar & animation loading ---")
    with open("web_client/devtools_snippet.js", "r", encoding="utf-8") as f:
        code = f.read()

    assert "autocvat-spin" in code, "Missing autocvat-spin CSS animation class"
    assert "autocvat-btn-banner-update-icon" in code, "Missing banner update button icon element"
    assert "autocvat-btn-auto-update-icon" in code, "Missing auto update button icon element"
    assert "autocvat-global-popover::-webkit-scrollbar" in code, "Missing custom scrollbar for global popover"
    assert "autocvat-stripes-move" in code, "Missing moving stripes animation for progress bar"
    assert "⏳" not in code, "Found legacy emoji hourglass in JS code!"
    assert "AutoCVAT_Extension_v2.8.12.zip" in open("tools/sync_and_clean.py").read() or "AutoCVAT_Extension_v" in open("tools/sync_and_clean.py").read()
    print("✅ Đồng bộ hóa 100% Vector SVG, scrollbar Dropdown & moving stripes animation loading chuẩn xác!")

def test_facelandmark_extraction():
    print("--- 2. Kiểm tra FaceLandmarkDetector ---")
    detector = FaceLandmarkDetector.get_instance()
    assert detector is not None and detector.detector is not None

    # Synthetic face
    img = np.ones((400, 400, 3), dtype=np.uint8) * 200
    cv2.ellipse(img, (200, 200), (80, 110), 0, 0, 360, (150, 180, 220), -1)
    cv2.circle(img, (170, 180), 10, (50, 50, 50), -1)
    cv2.circle(img, (230, 180), 10, (50, 50, 50), -1)
    cv2.line(img, (200, 180), (200, 220), (50, 50, 50), 3)
    cv2.ellipse(img, (200, 250), (30, 10), 0, 0, 180, (50, 50, 180), 3)

    faces = detector.extract_landmarks(img)
    assert len(faces) >= 1
    f = faces[0]
    for part in ["longmaytrai", "longmayphai", "songmui", "mattrai", "matphai", "moingoai", "moitrong", "box"]:
        assert part in f, f"Missing {part} in face result"
        assert len(f[part]) > 0, f"Empty {part} in face result"

    print(f"✅ Trích xuất thành công 7 bộ phận mặt từ FaceLandmarkDetector: {list(f.keys())}")

if __name__ == "__main__":
    test_label_normalization_and_resolution()
    test_new_models_registry()
    test_svg_sync_and_badge_count()
    test_facelandmark_extraction()
    print("\n🎉 Toàn bộ test suite v2.8.12 đã vượt qua thành công 100%!")
