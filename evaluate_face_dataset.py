"""Evaluate the 46 shared facial landmarks in a 68/70-point dataset.

Inputs are read-only: <stem>.png, <stem>_ldmks.txt, optional <stem>_seg.png.
The 17 jaw points, 5 lower-nose points and any extra pupil points are excluded.
No correspondence is invented for CVAT's 8-point eye contours.
"""
import argparse
import csv
import json
import time
from pathlib import Path

import cv2
import numpy as np

from server import FaceLandmarkDetector, box_iou
from nodes.FaceCalibration import LAYOUT


PARTS = LAYOUT
POINT_COUNT = sum(len(spec[0]) for spec in PARTS.values())


def shared_points(face, truth):
    ground_truth, predicted, part_errors = [], [], {}
    for name, (truth_indices, prediction_indices) in PARTS.items():
        expected = truth[truth_indices]
        estimated = np.asarray(face[name], dtype=float).reshape(-1, 2)[prediction_indices]
        ground_truth.extend(expected)
        predicted.extend(estimated)
        part_errors[name] = float(np.linalg.norm(expected-estimated, axis=1).mean())
    return np.asarray(ground_truth), np.asarray(predicted), part_errors


def evaluate_one(image, truth, detector, thorough, calibrate=True):
    started = time.perf_counter()
    faces = detector.extract_landmarks(image, high_recall=thorough, calibrate=calibrate)
    elapsed = time.perf_counter()-started
    bbox = [*truth[:68].min(axis=0), *truth[:68].max(axis=0)]
    matched = max(faces, key=lambda face: box_iou(face['box'], bbox)) if faces else None
    overlap = float(box_iou(matched['box'], bbox)) if matched else 0.0
    record = {'detected': bool(matched is not None and overlap >= 0.2), 'candidate_faces': len(faces),
              'match_iou': overlap, 'seconds': elapsed, 'needs_review': bool(matched and matched.get('needs_review'))}
    if record['detected']:
        expected, predicted, part_errors = shared_points(matched, truth)
        errors = np.linalg.norm(expected-predicted, axis=1)
        diagonal = max(1.0, float(np.linalg.norm(np.asarray(bbox[2:])-bbox[:2])))
        record.update({'mean_error_px':float(errors.mean()), 'nme_bbox_diagonal_pct':float(errors.mean()/diagonal*100),
                       'correct_at_5px':int((errors<=5).sum()), 'correct_at_10px':int((errors<=10).sum()),
                       'part_error_px':part_errors, 'prediction':predicted.tolist(), 'truth':expected.tolist()})
    else:
        record.update({'mean_error_px':None, 'nme_bbox_diagonal_pct':None, 'correct_at_5px':0, 'correct_at_10px':0})
    return record


def summarize(records):
    detected = [record for record in records if record['detected']]
    errors = [record['mean_error_px'] for record in detected]
    return {
        'images':len(records), 'detected':len(detected), 'missed':len(records)-len(detected),
        'detection_rate_pct':100*len(detected)/max(1,len(records)),
        'mean_error_px_detected':float(np.mean(errors)) if errors else None,
        'median_error_px_detected':float(np.median(errors)) if errors else None,
        'p95_image_error_px_detected':float(np.percentile(errors,95)) if errors else None,
        'mean_nme_bbox_diagonal_pct':float(np.mean([record['nme_bbox_diagonal_pct'] for record in detected])) if detected else None,
        'pck_5px_all_images_pct':100*sum(record['correct_at_5px'] for record in records)/max(1,len(records)*POINT_COUNT),
        'pck_10px_all_images_pct':100*sum(record['correct_at_10px'] for record in records)/max(1,len(records)*POINT_COUNT),
        'needs_review_images':sum(record['needs_review'] for record in records),
        'mean_seconds':float(np.mean([record['seconds'] for record in records])),
        'part_mean_error_px':{name:float(np.mean([record['part_error_px'][name] for record in detected])) if detected else None for name in PARTS}
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=Path('reports/dataset_100'))
    parser.add_argument('--limit', type=int)
    parser.add_argument('--no-calibration', action='store_true', help='Disable learned geometry for an uncalibrated reference')
    parser.add_argument('--modes', nargs='+', choices=['fast','thorough'], default=['fast','thorough'])
    args = parser.parse_args()
    pairs = [(path.with_name(path.name.replace('_ldmks.txt','.png')),path) for path in sorted(args.dataset.glob('*_ldmks.txt'))]
    if args.limit: pairs=pairs[:args.limit]
    if not pairs: raise ValueError('No landmark files found')
    for image_path, annotation_path in pairs:
        truth=np.loadtxt(annotation_path)
        if not image_path.is_file() or truth.ndim!=2 or truth.shape[0]<68 or truth.shape[1]!=2 or not np.isfinite(truth).all():
            raise ValueError(f'Invalid pair: {annotation_path.name}')
    args.output.mkdir(parents=True,exist_ok=True)
    detector=FaceLandmarkDetector.get_instance()
    if detector.detector is None: raise RuntimeError('MediaPipe is unavailable')
    records={mode:[] for mode in args.modes}
    for index,(image_path,annotation_path) in enumerate(pairs):
        image=cv2.imread(str(image_path))
        if image is None: raise ValueError(f'Cannot read {image_path}')
        truth=np.loadtxt(annotation_path)
        split='calibration' if index<20 else 'validation'
        for mode in args.modes:
            record=evaluate_one(image,truth,detector,mode=='thorough',calibrate=not args.no_calibration)
            record.update({'image':image_path.name,'split':split})
            records[mode].append(record)
        if index==0 or (index+1)%10==0 or index+1==len(pairs):
            print(f'PROGRESS {index+1}/{len(pairs)}',flush=True)
            (args.output/'predictions.json').write_text(json.dumps(records),encoding='utf-8')
    summaries={mode:{'all':summarize(rows), **{split:summarize([row for row in rows if row['split']==split]) for split in ['calibration','validation'] if any(row['split']==split for row in rows)}} for mode,rows in records.items()}
    paired=[index for index in range(len(pairs)) if all(records[mode][index]['detected'] for mode in args.modes)]
    report={'dataset':str(args.dataset.resolve()),'shared_points':POINT_COUNT,'normalization':'GT face bounding-box diagonal from points 0..67',
            'matching':'Highest bounding-box IoU, minimum 0.2; other unannotated faces are not counted as false positives',
            'notes':['The 70-point files contain 68 face landmarks plus two extra points; evaluation uses only the 46 mapped common landmarks.',
                     'First 20 file names are a calibration subset; remaining 80 are validation. Subject independence is not established.',
                     'PCK denominators include missed faces. Pixel errors are conditional on a matched detection.'],
            'modes':summaries,'paired_detected_images':len(paired),
            'paired_mean_error_px':{mode:float(np.mean([records[mode][index]['mean_error_px'] for index in paired])) if paired else None for mode in args.modes}}
    (args.output/'summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    fields=['mode','image','split','detected','candidate_faces','mean_error_px','nme_bbox_diagonal_pct','correct_at_5px','correct_at_10px','needs_review','seconds']
    with (args.output/'per_image.csv').open('w',encoding='utf-8-sig',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=fields)
        writer.writeheader()
        for mode,rows in records.items():
            writer.writerows({'mode':mode,**{field:row.get(field) for field in fields if field!='mode'}} for row in rows)
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)


if __name__=='__main__': main()
