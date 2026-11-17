import cv2
import numpy as np
from server import resolve_cvat_label_id, normalize_text_key, FaceLandmarkDetector, COCO_KEYPOINTS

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
        "motorcycle": 2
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

    print("✅ Phân giải nhãn chuẩn xác 100% cho toàn bộ Face Landmark và Pose VF17!")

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
    test_facelandmark_extraction()
    print("\n🎉 Toàn bộ test suite v2.8 đã vượt qua thành công!")
