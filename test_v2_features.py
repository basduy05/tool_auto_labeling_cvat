import os
import sys
import json
import urllib.request
import numpy as np
import cv2

SERVER_URL = "http://127.0.0.1:5000"

def test_health():
    url = f"{SERVER_URL}/health"
    with urllib.request.urlopen(url) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        print("[TEST 1: Health] Status:", data.get("status"), "Version:", data.get("version"))
        assert data.get("version") == "2.0.0"

def test_inference_and_attributes():
    # Create a synthetic test image with a mock truck and car
    img = np.zeros((1080, 1920, 3), dtype=np.uint8)
    # Draw some shapes
    cv2.rectangle(img, (100, 200), (800, 800), (200, 200, 200), -1) # large box
    cv2.rectangle(img, (0, 300), (300, 700), (100, 255, 100), -1)  # touching edge
    _, img_encoded = cv2.imencode(".jpg", img)
    img_bytes = img_encoded.tobytes()

    # Post multipart request
    boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
    body = bytearray()
    
    def add_field(name, value):
        nonlocal body
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        body.extend(f"{value}\r\n".encode("utf-8"))

    add_field("model_name", "yolo11m.pt")
    add_field("task", "detect")
    add_field("conf", "0.20")
    add_field("imgsz", "640")
    
    # File
    body.extend(f"--{boundary}\r\n".encode("utf-8"))
    body.extend(f'Content-Disposition: form-data; name="file"; filename="test.jpg"\r\n'.encode("utf-8"))
    body.extend(b"Content-Type: image/jpeg\r\n\r\n")
    body.extend(img_bytes)
    body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode("utf-8"))

    req = urllib.request.Request(
        f"{SERVER_URL}/predict",
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
    )
    with urllib.request.urlopen(req) as resp:
        res = json.loads(resp.read().decode("utf-8"))
        print("[TEST 2: Predict] Status:", res.get("status"), "Detections:", res.get("detected_count"), "Timing:", res.get("timing"))
        assert res.get("status") == "success"

def test_pose_skeleton():
    # Test pose model execution
    boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
    body = bytearray()
    
    def add_field(name, value):
        nonlocal body
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        body.extend(f"{value}\r\n".encode("utf-8"))

    add_field("model_name", "yolo11n-pose.pt")
    add_field("task", "pose")
    add_field("conf", "0.20")
    add_field("imgsz", "640")
    
    img = np.zeros((640, 640, 3), dtype=np.uint8)
    _, img_encoded = cv2.imencode(".jpg", img)
    img_bytes = img_encoded.tobytes()

    body.extend(f"--{boundary}\r\n".encode("utf-8"))
    body.extend(f'Content-Disposition: form-data; name="file"; filename="pose.jpg"\r\n'.encode("utf-8"))
    body.extend(b"Content-Type: image/jpeg\r\n\r\n")
    body.extend(img_bytes)
    body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode("utf-8"))

    req = urllib.request.Request(
        f"{SERVER_URL}/predict",
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
    )
    with urllib.request.urlopen(req) as resp:
        res = json.loads(resp.read().decode("utf-8"))
        print("[TEST 3: Pose/Skeleton] Status:", res.get("status"), "Model:", res.get("model_used"))
        assert res.get("status") == "success"

def test_ab_comparison():
    boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
    body = bytearray()
    
    def add_field(name, value):
        nonlocal body
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        body.extend(f"{value}\r\n".encode("utf-8"))

    add_field("model_a", "yolo11m.pt")
    add_field("model_b", "vinai_vehicle_best.pt")
    add_field("conf", "0.20")
    add_field("imgsz", "640")
    
    img = np.zeros((640, 640, 3), dtype=np.uint8)
    _, img_encoded = cv2.imencode(".jpg", img)
    img_bytes = img_encoded.tobytes()

    body.extend(f"--{boundary}\r\n".encode("utf-8"))
    body.extend(f'Content-Disposition: form-data; name="file"; filename="ab.jpg"\r\n'.encode("utf-8"))
    body.extend(b"Content-Type: image/jpeg\r\n\r\n")
    body.extend(img_bytes)
    body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode("utf-8"))

    req = urllib.request.Request(
        f"{SERVER_URL}/predict_ab",
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
    )
    with urllib.request.urlopen(req) as resp:
        res = json.loads(resp.read().decode("utf-8"))
        print("[TEST 4: A/B Comparison] Status:", res.get("status"), "Total ms:", res.get("total_ms"))
        print("   Model A count:", res["model_a"]["detected_count"])
        print("   Model B count:", res["model_b"]["detected_count"])
        print("   Ensemble count:", res["ensemble"]["detected_count"])
        assert "model_a" in res and "model_b" in res and "ensemble" in res

if __name__ == "__main__":
    print("Running AutoCVAT v2.0 Test Suite...")
    test_health()
    test_inference_and_attributes()
    test_pose_skeleton()
    test_ab_comparison()
    print("\nALL TESTS PASSED SUCCESSFULLY! ✅")
