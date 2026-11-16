import requests, json

img_path = r'C:\Users\basduy05\.gemini\antigravity\brain\c2d10617-42b9-4e85-bc35-e3ad34f4cb5a\.user_uploaded\media_1794816951542_c9f13c2b.jpg'
labels = [
    {'cvat_id': 25, 'name': 'MOTORCYCLE', 'yolo_cls': 3, 'enabled': True},
    {'cvat_id': 8, 'name': 'truck', 'yolo_cls': 7, 'enabled': True},
    {'cvat_id': 2, 'name': 'car', 'yolo_cls': 2, 'enabled': True},
    {'cvat_id': 5, 'name': 'bus', 'yolo_cls': 5, 'enabled': True},
    {'cvat_id': 7, 'name': 'van', 'yolo_cls': 7, 'enabled': True},
    {'cvat_id': 3, 'name': 'bicycle', 'yolo_cls': 1, 'enabled': True},
    {'cvat_id': 9, 'name': 'cyclo', 'yolo_cls': 1, 'enabled': True},
    {'cvat_id': 10, 'name': 'tut_kuk', 'yolo_cls': 3, 'enabled': True},
    {'cvat_id': 1, 'name': 'person', 'yolo_cls': 0, 'enabled': True}
]

with open(img_path, 'rb') as f:
    files = {'file': ('test.jpg', f, 'image/jpeg')}
    data = {
        'model_name': 'hybrid_dual_head',
        'conf': 0.15,
        'iou': 0.65,
        'imgsz': 1280,
        'label_mapping': json.dumps(labels),
        'frame_number': 0
    }
    resp = requests.post('http://127.0.0.1:5000/predict', files=files, data=data)

res = resp.json()
vans = [s for s in res.get('shapes', []) if s['label_name'] == 'van']
persons = [s for s in res.get('shapes', []) if s['label_name'] == 'person']

def box_iou(b1, b2):
    x1 = max(b1[0], b2[0])
    y1 = max(b1[1], b2[1])
    x2 = min(b1[2], b2[2])
    y2 = min(b1[3], b2[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    a1 = (b1[2] - b1[0]) * (b1[3] - b1[1])
    a2 = (b2[2] - b2[0]) * (b2[3] - b2[1])
    return inter / max(1.0, min(a1, a2))

for v in vans:
    p_v = v['points']
    w = p_v[2] - p_v[0]
    h = p_v[3] - p_v[1]
    overlaps = []
    for p in persons:
        overlap = box_iou(p_v, p['points'])
        if overlap > 0.3:
            overlaps.append(f"{overlap:.2f}")
    print(f"Van pts={p_v}, ratio={w/h:.2f}, overlaps with person: {overlaps}")
