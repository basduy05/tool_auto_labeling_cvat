"""Fit on MetaTrain, compare once on Tune; persist explicit exploratory selection."""
from __future__ import annotations
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import importlib.metadata
import json
from pathlib import Path
import platform
import sys
import time
import warnings
import joblib
import numpy as np
from scipy.stats import spearmanr
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import roc_auc_score, average_precision_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from m31_core.baselines import baseline_signals
from m31_core.features import feature_schema, canonical_digest
from m31_core.router_rules import load_rules, rules_digest
from tools.m31_t13.dataset import load_development, sha

ROOT=Path(__file__).resolve().parents[2]


def dump(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def positive_probability(model,x):
    if len(x)==0:return np.empty(0)
    values=model.predict_proba(x)
    classes=list(model.classes_)
    return values[:,classes.index(1)] if 1 in classes else np.zeros(len(x))


def matrices(rows):
    x=np.asarray([r['features']['image'] for r in rows],dtype=float)
    y=np.asarray([r['y_image'] for r in rows],dtype=float)
    box_x=[];box_y=[];box_trace=[]
    for row in rows:
        for box,vector,label in zip(row['prediction']['boxes'],row['features']['boxes'],row['box_labels']):
            if label in {'TP','FP'} and box['in_supported_scope']:
                box_x.append(vector);box_y.append(int(label=='TP'))
                box_trace.append((row['image_id'],box['box_id'],box['class_canonical']))
    return x,y,np.asarray(box_x,dtype=float),np.asarray(box_y,dtype=int),box_trace


def rank_correlation(y,p):
    if len(y)<2 or np.ptp(y)==0 or np.ptp(p)==0:return None
    result=float(spearmanr(y,p).statistic)
    return result if np.isfinite(result) else None


def metrics(name,kind,y_image,p_image,y_box,p_box):
    result={'candidate_id':name,'kind':kind,'n_images':len(y_image),'n_boxes':len(y_box),
            'TP_labels':int((y_box==1).sum()),'FP_labels':int((y_box==0).sum())}
    for i,key in enumerate(('B_full','N_GT_supported')):
        result['MAE_'+key]=float(np.mean(np.abs(y_image[:,i]-p_image[:,i]))) if p_image is not None else None
        result['Spearman_'+key]=rank_correlation(y_image[:,i],p_image[:,i]) if p_image is not None else None
    result.update(box_metrics(y_box,p_box))
    return result


def box_metrics(y,p):
    two_classes=len(np.unique(y))==2
    return {'box_Brier':float(np.mean((y-p)**2)) if len(y) else None,
            'box_AUROC':float(roc_auc_score(y,p)) if two_classes else None,
            'box_AP':float(average_precision_score(y,p)) if two_classes else None,
            'box_accuracy_at_0_5':float(np.mean((p>=.5)==y)) if len(y) else None,
            'box_metric_status':'available' if two_classes else 'N/A: no boxes or only one label class'}


def select_candidate(rows,config):
    readouts=[r for r in rows if r['kind']=='supervised_baseline_readout']
    raw=[r for r in rows if r['kind']=='original_heuristic']
    candidates=[r for r in rows if r['kind']=='learned_estimator']
    best_burden=min(r['MAE_B_full'] for r in readouts)
    best_count=min(r['MAE_N_GT_supported'] for r in readouts)
    best_brier=min(r['box_Brier'] for r in raw if r['box_Brier'] is not None)
    eps=config['selection']['epsilon']
    eligible=[r for r in candidates if r['MAE_B_full'] < best_burden-eps and
              r['MAE_N_GT_supported']<=best_count+eps and r['box_Brier'] is not None and r['box_Brier']<=best_brier+eps]
    eligible.sort(key=lambda r:(r['MAE_B_full'],r['MAE_N_GT_supported'],r['box_Brier'],r['candidate_id']))
    return {'model_mode':'ml' if eligible else 'rules','selected_candidate':eligible[0]['candidate_id'] if eligible else 'B1',
            'eligible_candidates':[r['candidate_id'] for r in eligible],
            'reference_limits':{'MAE_B_full_strictly_below':best_burden,'MAE_N_GT_supported_at_most':best_count,'box_Brier_at_most':best_brier},
            'reason':'Meets all preregistered Tune gates; exploratory only.' if eligible else 'No candidate meets all preregistered Tune gates; keep B1 rules.'}


def run(args):
    start=time.perf_counter()
    config=json.loads(Path(args.config).read_text(encoding='utf-8'))
    rules=load_rules(args.rules)
    out=Path(args.out_dir);art=Path(args.artifact_dir)
    out.mkdir(parents=True,exist_ok=True);art.mkdir(parents=True,exist_ok=True)
    input_paths={'predictions':args.predictions,'manifest':args.manifest,'targets':args.targets,
                 'selection':args.selection,'regression':args.regression}
    plan={'experiment':config,'config_sha256':canonical_digest(config),'inputs_sha256':{k:sha(v) for k,v in input_paths.items()},
          'rules_sha256':rules_digest(rules),'status':'Recorded before fitting or computing Tune metrics.'}
    plan_path=out/'experiment_plan.json'
    if plan_path.exists() and json.loads(plan_path.read_text(encoding='utf-8'))!=plan:
        raise ValueError('Existing experiment plan differs. Use a new output directory/version; no silent retuning.')
    if not plan_path.exists():dump(plan_path,plan)
    dataset,provenance=load_development(**input_paths,rules=rules)
    train,tune=dataset['MetaTrain'],dataset['Tune']
    if not train or not tune:raise ValueError('Empty MetaTrain or Tune')
    tx,ty,tbx,tby,ttrace=matrices(train);vx,vy,vbx,vby,vtrace=matrices(tune)
    if not len(tby) or not len(vby):raise ValueError('No usable TP/FP box labels')
    schema=feature_schema(rules)
    schema_sha=canonical_digest(schema)
    dump(art/'feature_schema.json',schema)
    dump(out/'data_checks.json',{'fit_images':len(train),'tune_images':len(tune),'fit_box_labels':len(tby),
         'fit_TP':int((tby==1).sum()),'fit_FP':int((tby==0).sum()),'tune_box_labels':len(vby),
         'tune_TP':int((vby==1).sum()),'tune_FP':int((vby==0).sum()),**provenance,
         'fit_image_ids':[r['image_id'] for r in train],'tune_image_ids':[r['image_id'] for r in tune],
         'fit_scene_ids':[r['scene_id'] for r in train],'tune_scene_ids':[r['scene_id'] for r in tune],
         'feature_inputs_exclude_targets':True,'holdout_labels_used_for_fit_or_selection':False})
    all_metrics=[];fitted={};predictions={};fit_seconds={}
    for baseline in ('B0','B1'):
        raw_scores={}
        for row in tune:
            scores=baseline_signals(row['prediction'],row['metadata'],rules,baseline)['box_scores']
            raw_scores.update({(row['image_id'],key):value for key,value in scores.items()})
        bp=np.asarray([raw_scores[(image,box)] for image,box,_ in vtrace])
        all_metrics.append(metrics(baseline,'original_heuristic',vy,None,vby,bp))
        readout=make_pipeline(StandardScaler(),Ridge(alpha=config['baseline_readout']['alpha']))
        readout.fit(np.asarray([r['readouts'][baseline] for r in train]),ty)
        ip=np.maximum(0,readout.predict(np.asarray([r['readouts'][baseline] for r in tune])))
        name=baseline+'_readout'
        all_metrics.append(metrics(name,'supervised_baseline_readout',vy,ip,vby,bp))
        fitted[name]={'regressor':readout};predictions[name]=(ip,bp)
    for name,cfg in config['candidates'].items():
        before=time.perf_counter()
        if name=='linear_cpu':
            classifier=make_pipeline(StandardScaler(),LogisticRegression(C=cfg['C'],max_iter=cfg['max_iter'],random_state=config['seed']))
            regressor=make_pipeline(StandardScaler(),Ridge(alpha=cfg['alpha']))
        elif name=='extra_trees_cpu':
            classifier=ExtraTreesClassifier(n_estimators=cfg['classifier_trees'],max_depth=cfg['classifier_max_depth'],
                min_samples_leaf=cfg['classifier_min_samples_leaf'],n_jobs=config['n_jobs'],random_state=config['seed'])
            regressor=ExtraTreesRegressor(n_estimators=cfg['regressor_trees'],max_depth=cfg['regressor_max_depth'],
                min_samples_leaf=cfg['regressor_min_samples_leaf'],n_jobs=config['n_jobs'],random_state=config['seed'])
        else:raise ValueError('Unknown candidate '+name)
        if len(np.unique(tby))<2:classifier=DummyClassifier(strategy='prior')
        classifier.fit(tbx,tby);regressor.fit(tx,ty)
        fit_seconds[name]=time.perf_counter()-before
        ip=np.maximum(0,regressor.predict(vx));bp=positive_probability(classifier,vbx)
        all_metrics.append(metrics(name,'learned_estimator',vy,ip,vby,bp))
        fitted[name]={'classifier':classifier,'regressor':regressor};predictions[name]=(ip,bp)
    decision=select_candidate(all_metrics,config)
    versions={k:importlib.metadata.version(k) for k in ('scikit-learn','numpy','scipy','joblib')}
    candidate=decision['selected_candidate']
    estimator_id=config['experiment_id']+'_'+canonical_digest({'config':config,'inputs':provenance['hashes']})[:12]
    bundle={'schema_version':'m31.estimator.v1','model_mode':decision['model_mode'],'candidate_id':candidate,
            'estimator_id':estimator_id,'feature_schema':schema,'feature_schema_sha256':schema_sha,
            'detector_identity':provenance['detector_identity'],'rules_sha256':rules_digest(rules),
            'versions':versions,'python_minor':list(sys.version_info[:2]),'seed':config['seed'],
            'review_status':'exploratory_pending_t04_human_review_and_GT_adjudication',
            'models':fitted[candidate] if decision['model_mode']=='ml' else {},
            'baseline_readouts':{b:fitted[b+'_readout']['regressor'] for b in ('B0','B1')}}
    artifact=art/'estimator.pkl';joblib.dump(bundle,artifact,compress=3)
    source_files=['m31_core/features.py','m31_core/autoqc.py','m31_core/baselines.py','m31_core/guards.py','m31_core/router_rules.py','m31_core/estimator.py','m31_core/ml_estimator.py','tools/m31_t13/dataset.py','tools/m31_t13/train.py']
    source_hashes={p:sha(ROOT/p) for p in source_files}
    artifact_manifest={'schema_version':'m31.estimator_manifest.v1','estimator_sha256':sha(artifact),
       'feature_schema_sha256':schema_sha,'versions':versions,'python_minor':list(sys.version_info[:2]),
       'source_sha256':source_hashes,'trusted_local_artifact_only':True}
    dump(art/'artifact_manifest.json',artifact_manifest)
    # Round-trip predictions must be identical before the artifact is handed over.
    loaded=joblib.load(artifact)
    if decision['model_mode']=='ml':
        old_i,old_b=predictions[candidate]
        if not np.allclose(old_i,np.maximum(0,loaded['models']['regressor'].predict(vx)),rtol=0,atol=1e-12):raise AssertionError('Regressor roundtrip differs')
        if not np.allclose(old_b,positive_probability(loaded['models']['classifier'],vbx),rtol=0,atol=1e-12):raise AssertionError('Classifier roundtrip differs')
    with (out/'tune_comparison.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(all_metrics[0]));writer.writeheader();writer.writerows(all_metrics)
    # Labels and predictions are offline evidence, never sent to runtime feature extraction.
    with (out/'tune_predictions.jsonl').open('w',encoding='utf-8',newline='\n') as f:
        for name,(ip,bp) in predictions.items():
            for row,p in zip(tune,ip):
                f.write(json.dumps({'candidate_id':name,'image_id':row['image_id'],'split':'Tune',
                                    'target_B_full':row['y_image'][0],'target_N_GT_supported':row['y_image'][1],
                                    'pred_B_full':float(p[0]),'pred_N_GT_supported':float(p[1])},allow_nan=False)+'\n')
    per_class=[]
    for label in schema['classes']:
        indices=np.asarray([i for i,(_,_,c) in enumerate(vtrace) if c==label],dtype=int)
        for name,(_,bp) in predictions.items():
            by=vby[indices];pp=bp[indices]
            per_class.append({'class':label,'candidate_id':name,'n':len(indices),'TP_labels':int((by==1).sum()),'FP_labels':int((by==0).sum()),**box_metrics(by,pp)})
    with (out/'class_metrics.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(per_class[0]));writer.writeheader();writer.writerows(per_class)
    if any(sha(input_paths[k])!=value for k,value in plan['inputs_sha256'].items()):raise AssertionError('Input mutated')
    decision.update({'schema_version':'m31.t13.selection.v1','recorded_at_utc':datetime.now(timezone.utc).isoformat(),
        'release_status':'exploratory_pending_t04_human_review_and_GT_adjudication','estimator_id':estimator_id,
        'artifact_path':str(artifact),'artifact_sha256':sha(artifact),'feature_schema_sha256':schema_sha,
        'config_sha256':canonical_digest(config),'source_sha256':source_hashes,'rules_sha256':rules_digest(rules),
        'versions':versions,'python':sys.version,'hardware':{'platform':platform.platform(),'processor':platform.processor(),'n_jobs':config['n_jobs']},
        'seed':config['seed'],'fit_seconds':fit_seconds,'elapsed_seconds':time.perf_counter()-start,
        'fit_images':len(train),'tune_images':len(tune),'provenance':provenance,
        'selection_policy':config['selection'],'roundtrip_passed':True,'raw_inputs_unchanged':True,
        'calibration_status':'uncalibrated','interval':None,
        'limitations':['Pending human review of T-04 and four Tune class/taxonomy issues; no GT edits or Tune row deletion.',
                       'Results are model-only Tune predictions, including zero-box images. Runtime still routes zero-box/missing metadata/errors to Manual.',
                       'Readout baseline derivatives are supervised fits on MetaTrain; original heuristic scores remain unchanged.',
                       'No Calib/Test/Pilot evaluation, live detector inference, live CVAT or time-saved claim.']})
    dump(out/'selection.json',decision)
    print(json.dumps({'model_mode':decision['model_mode'],'selected_candidate':candidate,'fit_images':len(train),'tune_images':len(tune),
                      'metrics':all_metrics,'artifact':str(artifact)},ensure_ascii=False,indent=2))
    return decision


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('predictions','manifest','targets','selection','regression'):p.add_argument('--'+name,required=True)
    p.add_argument('--config',default=str(ROOT/'configs/t13_v1.json'));p.add_argument('--rules')
    p.add_argument('--out-dir',default=str(ROOT/'reports/m31_t13'))
    p.add_argument('--artifact-dir',default=str(ROOT/'artifacts/m31_t13'))
    run(p.parse_args())

if __name__=='__main__':main()
