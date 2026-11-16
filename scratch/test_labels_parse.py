import sys
sys.path.insert(0, r'c:\Users\basduy05\Downloads\VINAI\autotools\AutoCVAT')
from server import parse_label_mapping_data, SYNONYM_GROUPS
import json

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
name_to_id = parse_label_mapping_data(json.dumps(labels))
print("name_to_id:", name_to_id)

cyclo_cid = None
for target_name, cid in name_to_id.items():
    if any(a in target_name for a in SYNONYM_GROUPS.get("cyclo", [])):
        cyclo_cid = cid
        break
print("cyclo_cid:", cyclo_cid)
