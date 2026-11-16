import requests, json

labels = [
    {"cvat_id": 25, "name": "MOTORCYCLE", "yolo_cls": 3, "enabled": True},
    {"cvat_id": 8, "name": "truck", "yolo_cls": 7, "enabled": True},
    {"cvat_id": 2, "name": "car", "yolo_cls": 2, "enabled": True},
    {"cvat_id": 5, "name": "bus", "yolo_cls": 5, "enabled": True},
    {"cvat_id": 7, "name": "van", "yolo_cls": 7, "enabled": True},
    {"cvat_id": 3, "name": "bicycle", "yolo_cls": 1, "enabled": True},
    {"cvat_id": 9, "name": "cyclo", "yolo_cls": 1, "enabled": True},
    {"cvat_id": 10, "name": "tut_kuk", "yolo_cls": 3, "enabled": True},
    {"cvat_id": 1, "name": "person", "yolo_cls": 0, "enabled": True}
]

img_path = r"C:\Users\basduy05\.gemini\antigravity\brain\c2d10617-42b9-4e85-bc35-e3ad34f4cb5a\.user_uploaded\media_1794816951542_c9f13c2b.jpg"
with open(img_path, "rb") as f:
    files = {"file": ("test.jpg", f, "image/jpeg")}
    data = {
        "model_name": "hybrid_dual_head",
        "conf": 0.15,
        "iou": 0.65,
        "imgsz": 1280,
        "label_mapping": json.dumps(labels),
        "frame_number": 0
    }
    resp = requests.post("http://127.0.0.1:5000/predict", files=files, data=data)

print("status:", resp.status_code)
res = resp.json()
print("Model used:", res.get("model"))
print("Timing:", res.get("timing"))
for s in res.get("shapes", []):
    print(s["label_name"], s["label_id"], s["points"][:4])
