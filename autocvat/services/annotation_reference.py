"""A separate, frozen detector for XML review. No training or GT access.
Different weights reduce self-confirmation; they do not prove statistical independence.
"""
from pathlib import Path
import threading

from autocvat.services import live_prelabel as LP

MAPPING = {'person':'pedestrian', 'bicycle':'bicycle', 'car':'car', 'motorcycle':'motorcycle',
           'bus':'bus', 'train':'train', 'truck':'truck', 'traffic light':'traffic light'}
_MODELS = {}
_LOCK = threading.Lock()


def status(rt):
    cfg = (rt.profile.get('annotation_review') or {}).get('reference_detector')
    if not cfg:
        return None
    raw = Path(cfg.get('weights') or '')
    path = raw if raw.is_absolute() else rt.root / raw
    if not path.is_file():
        raise ValueError('Thiếu model kiểm tra nhãn riêng; không dùng lại model tạo pre-label.')
    sha = LP._sha_file(path)
    if sha != cfg.get('sha256'):
        raise ValueError('Model kiểm tra khác hash đã cấu hình; không tự đổi model.')
    if sha == rt.manifest.get('weights_sha256'):
        raise ValueError('Model kiểm tra trùng checkpoint tạo nhãn; chặn tự xác nhận nhãn.')
    return {'path':str(path), 'sha256':sha, 'name':cfg.get('name','Model kiểm tra'),
            'supported_classes':sorted(MAPPING.values()), 'config':{'imgsz':int(cfg.get('imgsz',960)),
                'conf':float(cfg.get('conf',.15)), 'iou':float(cfg.get('iou',.5))},
            'source_model':cfg.get('source_model'), 'source_identity_known':False,
            'different_profile_checkpoint':True, 'independent_accuracy_validated':False}


def run(info, image, *, loader=None):
    with _LOCK:
        key=info['sha256']
        if key not in _MODELS:
            if loader is None:
                from ultralytics import YOLO
                model=YOLO(info['path'])
            else:
                model=loader(info['path'])
            _MODELS[key]=model
        model=_MODELS[key]
        result=model.predict(source=image, **info['config'], device='cpu', verbose=False,
                             save=False, max_det=1000, augment=False)[0]
    out=[]
    if result.boxes is not None:
        for xy,cls,conf in zip(result.boxes.xyxy.cpu().tolist(),result.boxes.cls.cpu().tolist(),result.boxes.conf.cpu().tolist()):
            name=MAPPING.get(model.names[int(cls)])
            if name:
                out.append({'class_name':name,'xyxy':[float(v) for v in xy], 'conf':float(conf)})
    return {'prediction':out, 'model':{'checkpoint_sha256':key,'name':info['name']}}
