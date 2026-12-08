"""Shared label/model metadata and stable project paths."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINT_PATH = str(ROOT / "server.py")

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


SYNONYM_GROUPS = {'motorcycle': ['motorcycle', 'moto', 'motorbike', 'scooter', 'may', 'xemay', 'xe máy'],
 'car': ['car', 'oto', 'ô tô', 'automobile', 'sedan', 'suv', 'xe con', 'vehicle'],
 'truck': ['truck', 'tai', 'xe tải', 'xe tai', 'lorry', 'camion', 'container', 'daukeo'],
 'bus': ['bus',
         'buyt',
         'xe buýt',
         'xe buyt',
         'coach',
         'xe khach',
         'xe khách',
         'minibus',
         'xe do',
         'xe đò',
         'transit'],
 'van': ['van', 'minivan', 'xe van', 'xe_van', 'ban tai', 'bán tải', 'pickup', 'mpv', 'tai nho', 'tải nhỏ'],
 'bicycle': ['bicycle', 'dap', 'xe đạp', 'xe dap', 'bike', 'cycle'],
 'cyclo': ['cyclo', 'xich lo', 'xích lô', 'rickshaw', 'pedicab', 'xe loi', 'xe lôi', 'ba gac dap', 'ba gác đạp'],
 'three_wheeler': ['three_wheeler',
                   'three-wheeler',
                   'three wheeler',
                   'threewheeler',
                   'tut_kuk',
                   'tut-kuk',
                   'tut kuk',
                   'tuk_tuk',
                   'tuk-tuk',
                   'tuk tuk',
                   'tuktuk',
                   'xe lam',
                   'ba gac',
                   'ba gác',
                   'xe ba gac',
                   'xe ba gác',
                   'auto rickshaw',
                   'autorickshaw',
                   'tricycle',
                   'xe 3 banh',
                   'xe ba bánh',
                   '3_wheeler'],
 'tut_kuk': ['tut_kuk',
             'tut-kuk',
             'tut kuk',
             'tuk_tuk',
             'tuk-tuk',
             'tuk tuk',
             'tuktuk',
             'xe lam',
             'ba gac',
             'ba gác',
             'xe ba gac',
             'xe ba gác',
             'auto rickshaw',
             'autorickshaw',
             'tricycle',
             'xe 3 banh',
             'xe ba bánh',
             'three_wheeler'],
 'person': ['person', 'nguoi', 'người']}




def get_current_version():
    try:
        return (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "0.0.0"
