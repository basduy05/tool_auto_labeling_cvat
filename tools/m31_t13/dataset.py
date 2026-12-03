"""Offline target join. GT-derived labels never enter the feature extractor."""
from __future__ import annotations
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
from m31_core.features import extract_features, baseline_readout_features
from m31_core.metadata import load_metadata_manifest, join_metadata
from m31_core.router_rules import _strict_prediction


def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def read_rows(path):
    with Path(path).open(encoding='utf-8-sig') as f:
        for line in f:
            if line.strip():yield json.loads(line)


def index_rows(path):
    rows={}
    for row in read_rows(path):
        key=row.get('image_id')
        if not isinstance(key,str) or not key or key in rows:raise ValueError('Missing/duplicate image_id: '+str(path))
        rows[key]=row
    return rows


def load_development(predictions, manifest, targets, selection, regression, rules):
    selected=json.loads(Path(selection).read_text(encoding='utf-8-sig'))
    reg=json.loads(Path(regression).read_text(encoding='utf-8-sig'))
    hashes={'prelabels':sha(predictions),'manifest':sha(manifest),'targets':sha(targets),'selection':sha(selection)}
    for key in hashes:
        expected=reg.get(key+'_sha256',reg.get('ground_truth_input_check',{}).get(key+'_sha256'))
        if hashes[key]!=expected:raise ValueError('T-04 source hash mismatch: '+key)
    if reg['matching_policy']['pair_iou']!=.5 or reg['matching_policy']['keep_iou']!=.75:
        raise ValueError('T-04 target policy changed; version/review required')
    meta=index_rows(manifest)
    safe_meta=load_metadata_manifest(manifest)
    preds=index_rows(predictions)
    if set(meta)!=set(preds):raise ValueError('T-02/T-03 coverage differs')
    # Select split before any target label or feature is inspected.
    labels={};skipped=Counter();seen=set()
    for row in read_rows(targets):
        key=row.get('image_id')
        if key not in meta or key in seen:raise ValueError('Unknown/duplicate target image')
        seen.add(key)
        if row.get('split')!=meta[key]['split']:raise ValueError('Target split mismatch')
        if row['split'] not in {'MetaTrain','Tune'}:
            skipped[row['split']]+=1
            continue
        labels[key]=row
    expected={key for key,r in meta.items() if r['split'] in {'MetaTrain','Tune'}}
    if set(labels)!=expected or seen!=set(meta):raise ValueError('Target coverage mismatch')
    by_split={name:[] for name in ('MetaTrain','Tune')}
    excluded=[]
    identity=selected['selected_detector']
    for key,target in labels.items():
        pred=preds[key];record=meta[key]
        if target['scene_id']!=record['scene_id']:raise ValueError('Scene mismatch')
        if target['gt_sha256']!=record['gt_sha256']:raise ValueError('GT provenance mismatch')
        if target['detector_id']!=identity['model_resolved'] or target['checkpoint_sha256']!=identity['weights_sha256']:
            raise ValueError('Target detector mismatch')
        if target['supported_classes']!=sorted(selected['supported_classes']):raise ValueError('Target scope mismatch')
        if target['matching_policy']!={'pair_iou':.5,'keep_iou':.75}:raise ValueError('Mixed matching policy')
        if target['split']=='MetaTrain' and (not target['eligible_for_fit'] or target['needs_adjudication']):
            excluded.append({'image_id':key,'split':'MetaTrain','reasons':target['review_reasons']})
            continue
        # eligible_for_fit is deliberately NOT used to exclude Tune.
        _strict_prediction(pred)
        for field in ('model_resolved','weights_sha256','scope_id','inference_config'):
            if pred[field]!=identity[field]:raise ValueError('Prediction detector/config mismatch: '+field)
        metadata,reasons=join_metadata(pred,safe_meta)
        if reasons:raise ValueError('Metadata ID/hash mismatch')
        ybox=target['detection_iou50']['prediction_outcomes']
        if len(ybox)!=len(pred['boxes']) or any(v not in {'TP','FP','ignore',None} for v in ybox):
            raise ValueError('Prediction label order/length mismatch')
        detection=target['detection_iou50']
        if detection['TP']!=ybox.count('TP') or detection['FP']!=ybox.count('FP'):
            raise ValueError('Detection TP/FP counts mismatch')
        indices=[op['pred_index'] for op in target['operations'] if 'pred_index' in op]
        if sorted(indices)!=list(range(len(pred['boxes']))):raise ValueError('Prediction index disposition mismatch')
        counts=Counter(op['kind'] for op in target['operations'])
        if counts!=Counter(target['counts']):raise ValueError('Target operation counts mismatch')
        burden=sum(counts[k] for k in ('delete','add','resize','relabel'))+2*counts['both']
        if burden!=target['B_full']:raise ValueError('Target edit formula mismatch')
        for field in ('B_full','N_GT_supported'):
            value=target[field]
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0:
                raise ValueError('Invalid image target: '+field)
        if detection['FN']!=target['N_GT_supported']-detection['TP']:raise ValueError('Detection FN count mismatch')
        features=extract_features(pred,metadata,rules)
        by_split[target['split']].append({'image_id':key,'scene_id':record['scene_id'],'image_hash':pred['image_hash'],
            'prediction':pred,'metadata':metadata,'features':features,
            'box_labels':ybox,'y_image':[float(target['B_full']),float(target['N_GT_supported'])],
            'readouts':{b:baseline_readout_features(pred,metadata,rules,b) for b in ('B0','B1')}})
    for field in ('scene_id','image_hash'):
        if {r[field] for r in by_split['MetaTrain']} & {r[field] for r in by_split['Tune']}:
            raise ValueError('Train/Tune leakage: '+field)
    return by_split,{'hashes':hashes,'excluded':excluded,'skipped_holdouts':dict(skipped),
                     'detector_identity':identity,'scope_id':selected['scope_id'],
                     'target_policy':target['matching_policy'],
                     'human_review_status':reg.get('human_review_status','unknown'),
                     'target_policy_peer_approval':reg['matching_policy']['approval']}
