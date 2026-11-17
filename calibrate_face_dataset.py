"""Fit on the first-20 calibration subset, then score frozen coefficients."""
import argparse
import copy
import json
from pathlib import Path

import numpy as np

from evaluate_face_dataset import summarize
from nodes.FaceCalibration import calibrate_common_points,fit_calibration,part_slices


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline',type=Path,default=Path('reports/dataset_100_baseline'))
    parser.add_argument('--output',type=Path,default=Path('reports/dataset_100_calibrated'))
    args=parser.parse_args()
    source=json.loads((args.baseline/'predictions.json').read_text(encoding='utf-8'))
    reference=json.loads((args.baseline/'summary.json').read_text(encoding='utf-8'))
    calibration=[row for row in source['thorough'] if row['split']=='calibration']
    model=fit_calibration(calibration)
    model['dataset']=reference['dataset']
    model['fit_subset']='First 20 file names only; validation records excluded from fitting'
    args.output.mkdir(parents=True,exist_ok=True)
    # Freeze model before accessing validation predictions for scoring.
    (args.output/'face_landmark_calibration.json').write_text(json.dumps(model,indent=2),encoding='utf-8')
    corrected=copy.deepcopy(source['thorough'])
    for row in corrected:
        if not row['detected']: continue
        original=np.asarray(row['prediction'])
        adjusted=calibrate_common_points(original,model)
        expected=np.asarray(row['truth'])
        errors=np.linalg.norm(adjusted-expected,axis=1)
        diagonal=row['mean_error_px']/row['nme_bbox_diagonal_pct']*100
        row.update({'prediction':adjusted.tolist(),'mean_error_px':float(errors.mean()),
                    'nme_bbox_diagonal_pct':float(errors.mean()/diagonal*100),
                    'correct_at_5px':int((errors<=5).sum()),'correct_at_10px':int((errors<=10).sum()),
                    'part_error_px':{name:float(errors[selection].mean()) for name,selection in part_slices()}})
    results={split:summarize([row for row in corrected if split=='all' or row['split']==split]) for split in ['all','calibration','validation']}
    report={'baseline':reference['modes'],'calibrated_thorough':results,'model':model,
            'validation_error_reduction_pct':100*(1-results['validation']['mean_error_px_detected']/reference['modes']['thorough']['validation']['mean_error_px_detected'])}
    (args.output/'summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    (args.output/'predictions.json').write_text(json.dumps(corrected),encoding='utf-8')
    print(json.dumps({'fit_images':model['fit_images'],'enabled_parts':list(model['parts']),
                      'calibration_before':reference['modes']['thorough']['calibration']['mean_error_px_detected'],
                      'calibration_after':results['calibration']['mean_error_px_detected'],
                      'validation_before':reference['modes']['thorough']['validation']['mean_error_px_detected'],
                      'validation_after':results['validation']['mean_error_px_detected'],
                      'validation_reduction_pct':report['validation_error_reduction_pct']},indent=2),flush=True)


if __name__=='__main__': main()
