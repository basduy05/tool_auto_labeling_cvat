"""A separate, frozen detector for XML review. No training or GT access.
Different weights reduce self-confirmation; they do not prove statistical independence.
"""
from pathlib import Path
import threading

from autocvat.services import live_prelabel as LP
from autocvat.services.detector_execution import predict_rows, space_detector

MAPPING = {'person':'pedestrian', 'bicycle':'bicycle', 'car':'car', 'motorcycle':'motorcycle',
           'bus':'bus', 'train':'train', 'truck':'truck', 'traffic light':'traffic light'}
_MODELS = {}
_LOCK = threading.Lock()


def status(rt, *, role='reference_detector'):
    cfg = rt.profile.get('prelabel_detector') if role == 'prelabel_detector' else (rt.profile.get('annotation_review') or {}).get(role)
    if not cfg:
        return None
    raw = Path(cfg.get('weights') or '')
    path = raw if raw.is_absolute() else rt.root / raw
    if not path.is_file():
        raise ValueError('Thiếu model kiểm tra nhãn riêng; không dùng lại model tạo pre-label.')
    sha = LP._sha_file(path)
    if sha != cfg.get('sha256'):
        raise ValueError('Model kiểm tra khác hash đã cấu hình; không tự đổi model.')
    if role == 'reference_detector' and sha == rt.manifest.get('weights_sha256'):
        raise ValueError('Model kiểm tra trùng checkpoint tạo nhãn; chặn tự xác nhận nhãn.')
    if role == 'annotation_detector' and sha != rt.manifest.get('weights_sha256'):
        raise ValueError('Model đánh giá PAL5 không khớp checkpoint profile.')
    mapping = cfg.get('class_mapping') or MAPPING
    if not isinstance(mapping, dict) or not mapping or any(not isinstance(k,str) or not isinstance(v,str) or (cfg.get('class_mapping') and v not in rt.manifest['class_names']) for k,v in mapping.items()):
        raise ValueError('Class mapping của model không hợp lệ.')
    return {'path':str(path), 'sha256':sha, 'name':cfg.get('name','Model kiểm tra'),
            'class_mapping':mapping, 'role':role,
            'supported_classes':sorted(set(mapping.values())), 'config':{'imgsz':int(cfg.get('imgsz',960)),
                'conf':float(cfg.get('conf',.15)), 'iou':float(cfg.get('iou',.5))},
            'source_model':cfg.get('source_model'), 'source_identity_known':False,
            'different_profile_checkpoint':sha != rt.manifest.get('weights_sha256'), 'independent_accuracy_validated':False}


def run(info, image, *, loader=None):
    with _LOCK:
        key=info['sha256']
        model = space_detector(key) if loader is None else None
        if model is None and key not in _MODELS:
            if loader is None:
                from ultralytics import YOLO
                model=YOLO(info['path'])
            else:
                model=loader(info['path'])
            _MODELS[key]=model
        if model is None:
            model = _MODELS[key]
        mapping=info.get('class_mapping') or MAPPING
        if info.get('role') in ('prelabel_detector','annotation_detector'):
            names=set(model.names.values() if isinstance(model.names,dict) else model.names)
            if not names <= set(mapping):
                raise ValueError('Tên lớp trong checkpoint khác class mapping đã cấu hình; không tự remap.')
        config = {**info['config'], 'device':'cpu', 'verbose':False, 'save':False, 'max_det':1000, 'augment':False}
        labels_only = info.get('role') == 'annotation_detector'
        (boxes,), _ = predict_rows(model, image, [config], include_confidence=not labels_only)
    out=[]
    for xy, cls, conf in boxes:
        name=mapping.get(model.names[int(cls)])
        if name:
            row = {'class_name':name,'xyxy':[float(v) for v in xy]}
            if conf is not None:
                row['conf'] = float(conf)
            out.append(row)
    return {'prediction':out, 'model':{'checkpoint_sha256':key,'name':info['name']}}
