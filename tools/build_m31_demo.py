"""T-08: dựng bộ 30 ảnh demo M31 (3 mức khó) từ ảnh có sẵn, bằng model thật chạy trên máy này.

Dựng:         venv\\Scripts\\python tools\\build_m31_demo.py --images THU_MUC_ANH
Kiểm tra:     venv\\Scripts\\python tools\\build_m31_demo.py --check
Dò Test/Pilot: venv\\Scripts\\python tools\\build_m31_demo.py --check --split data\\split_registry.json data\\pilot_manifest.jsonl data\\manifest.jsonl

Box và confidence là output thật của detector. Score, effort, route và zone chỉ là luật minh họa
(estimator "demo-b0"), KHÔNG phải output của M31 (T-09/T-13).
"""
import argparse
import hashlib
import json
import re
import shutil
import sys
import time
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'docs' / 'm31' / 'demo'
MANIFEST = OUT / 'demo_manifest.jsonl'
LEVELS = ['easy', 'medium', 'hard']
# COCO -> tên lớp BDD10 của nhóm. Rider, traffic sign, train không nằm trong scope COCO7.
COCO7 = {'person': 'person', 'car': 'car', 'bus': 'bus', 'truck': 'truck', 'motorcycle': 'motor', 'bicycle': 'bike', 'traffic light': 'traffic light'}
BDD10_CANON = {
    'person': 'pedestrian', 'pedestrian': 'pedestrian',
    'rider': 'rider',
    'car': 'car',
    'truck': 'truck',
    'bus': 'bus',
    'train': 'train',
    'motorcycle': 'motorcycle', 'motor': 'motorcycle',
    'bicycle': 'bicycle', 'bike': 'bicycle',
    'traffic light': 'traffic light',
    'traffic sign': 'traffic sign',
}
BDD10_SUPPORTED = ['pedestrian', 'rider', 'car', 'truck', 'bus', 'train', 'motorcycle', 'bicycle', 'traffic light', 'traffic sign']
UNSUPPORTED = ['traffic sign', 'rider', 'train']
BDD_ID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{8}')
KEEP_CONF = 0.7
COLORS = {'keep': (74, 163, 22), 'grey': (22, 115, 249)}  # BGR


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def estimate(frame, name, boxes, dataset, model, latency, scope_id='bdd10'):
    """Luật minh họa B0 trên confidence của detector; không dùng làm bằng chứng ML hay thay T-04/T-13."""
    mean = sum(b['conf'] for b in boxes) / len(boxes) if boxes else None
    route = 'MANUAL' if mean is None or mean < 0.5 else 'HYBRID_ASSISTED' if mean < KEEP_CONF else 'FULL_ASSISTED'
    in_scope = dataset == 'bdd100k'
    supported_list = BDD10_SUPPORTED if scope_id == 'bdd10' else list(COCO7.values())
    unsupported_list = [] if scope_id == 'bdd10' else UNSUPPORTED
    return {
        'schema_version': 'm31.t01.v0', 'frame': frame, 'image_name': name, 'model': model,
        'scope': {'dataset': dataset, 'scope_id': scope_id, 'in_scope': in_scope,
                  'reason': None if in_scope else 'Ảnh không thuộc BDD100K.',
                  'supported_classes': supported_list, 'unsupported_classes': unsupported_list},
        'quality_score': None if mean is None else round(mean, 3),
        'effort': {'b_full': round(sum(1 - b['conf'] for b in boxes), 1), 'n_gt_supported': None, 'interval': None, 'interval_status': 'uncalibrated'},
        'route': route, 'qc_flags': ['so_lieu_minh_hoa'] + sorted({b['label'] for b in boxes if b['zone'] == 'grey'}),
        'boxes': boxes, 'latency_ms': latency,
    }


def build(image_dir, weights, count, *, scope_id='bdd10', manifest_filter=None):
    import cv2
    from ultralytics import YOLO
    if not weights.is_file():  # ultralytics tự tải model khác nếu thiếu file: không cho phép
        sys.exit('Thiếu weights ' + str(weights) + '. Dừng, không tự đổi model.')
    images = sorted(p for p in image_dir.iterdir() if p.suffix.lower() in ('.jpg', '.jpeg', '.png'))
    if manifest_filter:
        allowed_ids = {
            json.loads(l)['image_id']
            for l in manifest_filter.read_text(encoding='utf-8').splitlines()
            if l.strip() and json.loads(l)['split'] in ('MetaTrain', 'Tune')
        }
        images = [p for p in images if p.stem in allowed_ids][:max(count * 3, 120)]
    if len(images) < count:
        sys.exit('Cần ít nhất %d ảnh, %s có %d.' % (count, image_dir, len(images)))
    weights_sha = sha(weights)
    yolo = YOLO(str(weights))
    label_map = BDD10_CANON if scope_id == 'bdd10' else COCO7
    model = {'requested': str(weights.relative_to(ROOT)).replace('\\', '/') if weights.is_relative_to(ROOT) else weights.name,
             'resolved': weights.name, 'sha256': weights_sha,
             'version': 'BDD10' if scope_id == 'bdd10' else 'COCO', 'estimator': 'demo-b0',
             'score_kind': 'heuristic', 'calibrated': False}
    rows = []
    for path in images:
        start = time.perf_counter()
        result = yolo.predict(str(path), conf=0.25, iou=0.65, imgsz=640, device='cpu', verbose=False)[0]
        latency = round((time.perf_counter() - start) * 1000)
        boxes = []
        for xyxy, conf, cls in zip(result.boxes.xyxy.tolist(), result.boxes.conf.tolist(), result.boxes.cls.tolist()):
            raw_name = str(result.names[int(cls)]).strip().lower()
            label = label_map.get(raw_name)
            if label:
                boxes.append({'box_id': 'b%d' % len(boxes), 'label': label, 'bbox': [round(v, 1) for v in xyxy], 'conf': round(conf, 3),
                              'score': round(conf, 3), 'zone': 'keep' if conf >= KEEP_CONF else 'grey'})
        # Không có box nào thì xếp khó nhất: model không cho biết gì về ảnh.
        difficulty = sum(1 - b['conf'] for b in boxes) if boxes else float('inf')
        rows.append({'path': path, 'boxes': boxes, 'latency': latency, 'difficulty': difficulty, 'size': result.orig_shape})
    rows.sort(key=lambda r: (r['difficulty'], r['path'].name))
    per, third = count // 3, len(rows) / 3
    for sub in ('images', 'overlays'):
        shutil.rmtree(OUT / sub, ignore_errors=True)
        (OUT / sub).mkdir(parents=True)
    frames, manifest = [], []
    xml = ET.Element('annotations')
    ET.SubElement(xml, 'version').text = '1.1'
    for level_no, level in enumerate(LEVELS):
        group = rows[round(third * level_no):round(third * (level_no + 1))]
        for k in range(per):
            row, frame = group[k * len(group) // per], len(frames)
            source = row['path']
            found = BDD_ID.search(source.name)
            image_id = found.group() if found else source.stem
            dataset = 'bdd100k' if found else 'loc1_dhaka' if source.name.startswith('loc1_') else 'unknown'
            name = '%02d_%s_%s%s' % (frame, level, image_id, source.suffix.lower())  # tiền tố giữ đúng thứ tự frame trong CVAT
            shutil.copyfile(source, OUT / 'images' / name)
            est = estimate(frame, name, row['boxes'], dataset, model, row['latency'], scope_id=scope_id)
            frames.append(est)
            height, width = row['size']
            canvas = cv2.imread(str(source))
            node = ET.SubElement(xml, 'image', id=str(frame), name=name, width=str(width), height=str(height))
            for box in row['boxes']:
                x1, y1, x2, y2 = box['bbox']
                ET.SubElement(node, 'box', label=box['label'], source='auto', occluded='0', xtl=str(x1), ytl=str(y1), xbr=str(x2), ybr=str(y2), z_order='0')
                cv2.rectangle(canvas, (int(x1), int(y1)), (int(x2), int(y2)), COLORS[box['zone']], 2)
                cv2.putText(canvas, '%s %.2f' % (box['label'], box['conf']), (int(x1), max(12, int(y1) - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, COLORS[box['zone']], 1, cv2.LINE_AA)
            cv2.rectangle(canvas, (0, 0), (width, 26), (0, 0, 0), -1)
            cv2.putText(canvas, '%s | %s | %s %s | %d box | route %s (MINH HOA)' % (name, dataset, model['resolved'], weights_sha[:8], len(row['boxes']), est['route']),
                        (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.imwrite(str(OUT / 'overlays' / (Path(name).stem + '.jpg')), canvas, [cv2.IMWRITE_JPEG_QUALITY, 88])
            manifest.append({'frame': frame, 'image_id': image_id, 'file': 'images/' + name, 'overlay': 'overlays/' + Path(name).stem + '.jpg',
                             'sha256': sha(source), 'dataset': dataset, 'difficulty': level,
                             'difficulty_value': None if row['difficulty'] == float('inf') else round(row['difficulty'], 2),
                             'width': width, 'height': height, 'boxes': len(row['boxes']), 'route_illustrative': est['route'],
                             'detector': model['resolved'], 'detector_sha256': weights_sha, 'numbers': 'illustrative',
                             'split_status': 'unverified' if found else 'outside_bdd'})
    label_entries = BDD10_SUPPORTED if scope_id == 'bdd10' else [*COCO7.values(), *UNSUPPORTED]
    MANIFEST.write_text(''.join(json.dumps(m, ensure_ascii=False) + '\n' for m in manifest), encoding='utf-8', newline='\n')
    (OUT / 'demo_fixture.json').write_text(json.dumps({'schema_version': 'm31.t01.v0', 'fixture': True, 'frames': frames}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    (OUT / 'cvat_labels.json').write_text(json.dumps([{'name': n, 'type': 'rectangle', 'attributes': []} for n in label_entries], indent=1) + '\n', encoding='utf-8', newline='\n')
    ET.indent(xml)
    ET.ElementTree(xml).write(OUT / 'cvat_prelabels.xml', encoding='utf-8', xml_declaration=True)


def split_hits(files, ids):
    """Tìm từng ảnh trong file split, không phụ thuộc schema: xét tên file, khóa cha và các trường cùng bản ghi."""
    seen = {i: set() for i in ids}

    def walk(value, context):
        if isinstance(value, dict):
            here = context + [v for v in value.values() if isinstance(v, str)]
            for key, child in value.items():
                walk(key, here)
                walk(child, here + [key])
        elif isinstance(value, list):
            for child in value:
                walk(child, context)
        elif isinstance(value, str):
            for image_id in ids:
                if image_id in value:
                    words = set(re.split(r'[^a-z]+', ' '.join(context).lower()))
                    seen[image_id].add('CẤM' if words & {'test', 'pilot'} else 'ok')

    for file in files:
        text = file.read_text(encoding='utf-8')
        rows = [json.loads(line) for line in text.splitlines() if line.strip()] if file.suffix == '.jsonl' else json.loads(text)
        walk(rows, [file.stem])
    return seen


def check(split_files):
    rows = [json.loads(line) for line in MANIFEST.read_text(encoding='utf-8').splitlines()]
    frames = json.loads((OUT / 'demo_fixture.json').read_text(encoding='utf-8'))['frames']
    xml = ET.parse(OUT / 'cvat_prelabels.xml').getroot().findall('image')
    bad = []
    for row in rows:
        path = OUT / row['file']
        if not path.is_file() or sha(path) != row['sha256']:
            bad.append('Thiếu hoặc sai hash: ' + row['file'])
        if not (OUT / row['overlay']).is_file():
            bad.append('Thiếu overlay: ' + row['overlay'])
    names = [Path(r['file']).name for r in rows]
    if not (names == [f['image_name'] for f in frames] == [i.get('name') for i in xml] == sorted(names)):
        bad.append('Thứ tự frame lệch giữa manifest, fixture, XML và tên file.')
    counts = {level: sum(r['difficulty'] == level for r in rows) for level in LEVELS}
    if len({r['sha256'] for r in rows}) != 30 or set(counts.values()) != {10}:
        bad.append('Không đủ 30 ảnh khác nhau, 10 ảnh mỗi mức: ' + str(counts))
    if split_files:
        ids = [r['image_id'] for r in rows if r['dataset'] == 'bdd100k']
        hits = split_hits(split_files, ids)
        bad += ['Thuộc Test/Pilot, phải thay: ' + i for i, marks in hits.items() if 'CẤM' in marks]
        print('Có trong file split: %d/%d ảnh BDD.' % (sum(bool(m) for m in hits.values()), len(ids)))
    else:
        print('CHƯA KIỂM Test/Pilot: cần --split với file của T-02.')
    print('\n'.join(bad) if bad else 'OK: 30/30 ảnh đọc được, đúng hash, %s' % counts)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--images', type=Path)
    parser.add_argument('--weights', type=Path, default=ROOT / 'weights' / 'bdd10_best.pt')
    parser.add_argument('--scope', choices=['bdd10', 'coco7_bdd10_fallback'], default='bdd10')
    parser.add_argument('--manifest-filter', type=Path, default=None, help='Chỉ lấy ảnh từ MetaTrain/Tune của manifest này')
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--split', type=Path, nargs='+', default=[])
    args = parser.parse_args()
    if args.images:
        build(args.images, args.weights, 30, scope_id=args.scope, manifest_filter=args.manifest_filter)
    elif not args.check:
        parser.error('cần --images hoặc --check')
    sys.exit(check(args.split))
