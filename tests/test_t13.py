"""T-13 leakage, target alignment, persistence, runtime and fallback contracts."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest
import importlib.metadata
import joblib
import numpy as np
from sklearn.dummy import DummyClassifier, DummyRegressor
from test_t09_rules import prediction, META, fixture_directory
from m31_core.estimator import estimate_and_route
from m31_core.features import extract_features, feature_schema, canonical_digest
from m31_core.guards import GroundTruthForbiddenError
from m31_core.ml_estimator import T13Estimator, load_estimator, file_sha
from m31_core.router_rules import load_rules, rules_digest, route_prediction
from detector_adapter import BDD10_CLASSES
from tools.m31_t13.dataset import load_development, sha
from tools.m31_t13.train import metrics, select_candidate, matrices
from m31_core.cli import build_parser

ROOT=Path(__file__).resolve().parents[1]


def write_json(path,value):path.write_text(json.dumps(value),encoding='utf-8')
def write_rows(path,values):path.write_text(''.join(json.dumps(v)+'\n' for v in values),encoding='utf-8')


def fixture_bundle(mode='ml'):
    rules=load_rules();pred=prediction();values=extract_features(pred,META,rules)
    bx=np.tile(values['boxes'],(20,1));ix=np.tile([values['image']],(20,1))
    classifier=DummyClassifier(strategy='prior').fit(bx,np.array([1]*19+[0]))
    regressor=DummyRegressor(strategy='constant',constant=[4.,3.]).fit(ix,np.tile([4.,3.],(20,1)))
    return {'schema_version':'m31.estimator.v1','model_mode':mode,'candidate_id':'synthetic_fixture',
        'estimator_id':'fixture_t13','feature_schema':feature_schema(rules),'feature_schema_sha256':values['schema_sha256'],
        'detector_identity':{k:deepcopy(pred[k]) for k in ('model_resolved','weights_sha256','scope_id','inference_config')},
        'rules_sha256':rules_digest(rules),'models':{'classifier':classifier,'regressor':regressor}}


def save_fixture_artifact(root,bundle):
    artifact=root/'estimator.pkl';joblib.dump(bundle,artifact)
    write_json(root/'feature_schema.json',bundle['feature_schema'])
    manifest={'schema_version':'m31.estimator_manifest.v1','estimator_sha256':file_sha(artifact),
        'feature_schema_sha256':bundle['feature_schema_sha256'],'python_minor':list(sys.version_info[:2]),
        'versions':{'scikit-learn':importlib.metadata.version('scikit-learn')},'source_sha256':{}}
    write_json(root/'artifact_manifest.json',manifest)
    return artifact


def dataset_fixture(root):
    predrows=[];metarows=[];targets=[]
    for split,suffix in [('MetaTrain','fit'),('MetaTrain','excluded'),('Tune','tune'),('Calib','calib'),('Test','test')]:
        pred=prediction();pred['image_id']=suffix;pred['image_hash']=str(len(predrows)+1)*64
        predrows.append(pred)
        metarows.append({'image_id':suffix,'image_sha256':pred['image_hash'],'split':split,
            'scene_id':'scene_'+suffix,'gt_sha256':'c'*64,'usage_status':'exploratory','attributes':META})
        target={'image_id':suffix,'split':split,'scene_id':'scene_'+suffix,'gt_sha256':'c'*64,
            'detector_id':pred['model_resolved'],'checkpoint_sha256':pred['weights_sha256'],
            'supported_classes':sorted(BDD10_CLASSES),'matching_policy':{'pair_iou':.5,'keep_iou':.75},
            'eligible_for_fit':split=='MetaTrain','needs_adjudication':False,'review_reasons':[],
            'B_full':0,'N_GT_supported':1,'counts':{'TP':1},'operations':[{'kind':'TP','pred_index':0,'gt_index':0}],
            'detection_iou50':{'TP':1,'FP':0,'FN':0,'prediction_outcomes':['TP']}}
        if suffix=='excluded':target.update(eligible_for_fit=False,needs_adjudication=True,review_reasons=['invalid_geometry'])
        if split in {'Calib','Test'}:target['detection_iou50']='DO NOT ACCESS THIS HOLDOUT LABEL'
        targets.append(target)
    paths={name:root/(name+'.jsonl' if name in {'predictions','manifest','targets'} else name+'.json') for name in ('predictions','manifest','targets','selection','regression')}
    write_rows(paths['predictions'],predrows);write_rows(paths['manifest'],metarows);write_rows(paths['targets'],targets)
    selected={'selected_detector':{k:deepcopy(predrows[0][k]) for k in ('model_resolved','weights_sha256','scope_id','inference_config')},'scope_id':'bdd10','supported_classes':sorted(BDD10_CLASSES)}
    write_json(paths['selection'],selected)
    def update_regression():
        write_json(paths['regression'],{'prelabels_sha256':sha(paths['predictions']),'targets_sha256':sha(paths['targets']),
            'selection_sha256':sha(paths['selection']),'ground_truth_input_check':{'manifest_sha256':sha(paths['manifest'])},
            'matching_policy':{'pair_iou':.5,'keep_iou':.75,'approval':'pending'},'human_review_status':'pending'})
    update_regression()
    return paths,predrows,metarows,targets,update_regression


class TestT13(unittest.TestCase):
    def test_cli_rejects_conflicting_baseline_and_estimator(self):
        import contextlib,io
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                build_parser().parse_args(['audit-cache','--predictions','x','--out','y','--baseline','B0','--estimator','z'])

    def test_features_no_gt_and_identity_not_feature(self):
        pred=prediction();original=deepcopy(pred)
        a=extract_features(pred,META)
        other=deepcopy(pred);other['image_id']='unrelated';other['image_hash']='d'*64
        self.assertEqual(a,extract_features(other,META))
        self.assertEqual(pred,original)
        for label in ('gt','B_full','N_GT_supported','detection_iou50','operations','gt_json_path'):
            with self.assertRaises(GroundTruthForbiddenError):extract_features(pred,{**META,label:None})

    def test_feature_schema_order_missing_zero_and_unsupported(self):
        schema=feature_schema();values=extract_features(prediction(),None)
        self.assertEqual(len(values['image']),len(schema['image_features']))
        self.assertEqual(values['schema_sha256'],canonical_digest(schema))
        for field in ('weather','scene','timeofday'):
            self.assertEqual(values['image'][schema['image_features'].index(field+'=missing_or_unknown')],1)
        empty=extract_features(prediction(()),META)
        self.assertEqual(empty['boxes'],[]);self.assertTrue(np.isfinite(empty['image']).all())
        altered=deepcopy(schema);altered['box_features'].reverse()
        self.assertNotEqual(canonical_digest(schema),canonical_digest(altered))

    def test_loader_splits_exclusions_and_tune_flag(self):
        with fixture_directory() as temp:
            paths,*_=dataset_fixture(temp)
            ds,info=load_development(**paths,rules=load_rules())
            self.assertEqual([r['image_id'] for r in ds['MetaTrain']],['fit'])
            self.assertEqual([r['image_id'] for r in ds['Tune']],['tune'])
            self.assertEqual(info['skipped_holdouts'],{'Calib':1,'Test':1})
            self.assertEqual(info['excluded'][0]['image_id'],'excluded')
            self.assertEqual(matrices(ds['MetaTrain'])[3].tolist(),[1])

    def test_loader_rejects_hash_label_order_and_scene_leakage(self):
        with fixture_directory() as temp:
            paths,preds,meta,targets,update=dataset_fixture(temp)
            targets[2]['detection_iou50']['prediction_outcomes']=['TP','FP'];write_rows(paths['targets'],targets)
            with self.assertRaisesRegex(ValueError,'hash mismatch'):load_development(**paths,rules=load_rules())
            update()
            with self.assertRaisesRegex(ValueError,'order/length'):load_development(**paths,rules=load_rules())
            targets[2]['detection_iou50']['prediction_outcomes']=['TP']
            meta[2]['scene_id']=meta[0]['scene_id'];targets[2]['scene_id']=meta[0]['scene_id']
            write_rows(paths['targets'],targets);write_rows(paths['manifest'],meta);update()
            with self.assertRaisesRegex(ValueError,'leakage'):load_development(**paths,rules=load_rules())

    def test_metrics_one_class_and_constant_spearman_are_na(self):
        out=metrics('fixture','learned_estimator',np.array([[0.,1.],[0.,1.]]),np.array([[0.,1.],[0.,1.]]),np.array([1,1]),np.array([.9,.8]))
        self.assertIsNone(out['box_AUROC']);self.assertIsNone(out['box_AP'])
        self.assertIsNone(out['Spearman_B_full']);self.assertEqual(out['MAE_B_full'],0)

    def test_selection_uses_all_preregistered_gates_and_fallback(self):
        rows=[{'candidate_id':'B0','kind':'original_heuristic','box_Brier':.2},
              {'candidate_id':'B1','kind':'original_heuristic','box_Brier':.21},
              {'candidate_id':'B0_readout','kind':'supervised_baseline_readout','MAE_B_full':4,'MAE_N_GT_supported':3},
              {'candidate_id':'B1_readout','kind':'supervised_baseline_readout','MAE_B_full':3.5,'MAE_N_GT_supported':3},
              {'candidate_id':'ml','kind':'learned_estimator','MAE_B_full':3,'MAE_N_GT_supported':4,'box_Brier':.1}]
        cfg={'selection':{'epsilon':1e-9}}
        self.assertEqual(select_candidate(rows,cfg)['selected_candidate'],'B1')
        rows[-1]['MAE_N_GT_supported']=2
        self.assertEqual(select_candidate(rows,cfg)['selected_candidate'],'ml')

    def test_runtime_ml_raw_qc_and_missing_metadata(self):
        model=T13Estimator(fixture_bundle(),'d'*64);pred=prediction();before=deepcopy(pred)
        out=estimate_and_route(pred,image_metadata=META,estimator=model)
        self.assertEqual(out['score_kind'],'ml_uncalibrated');self.assertEqual(out['route'],'Full-assisted')
        self.assertEqual(out['expected_edit_burden'],4);self.assertEqual(out['estimated_n_gt_supported'],3)
        self.assertTrue(out['qc_flag']);self.assertIsNone(out['interval']);self.assertEqual(pred,before)
        manual=estimate_and_route(pred,estimator=model)
        self.assertEqual(manual['route'],'Manual');self.assertEqual(manual['box_decisions'][0]['action'],'review')
        night=estimate_and_route(pred,image_metadata={**META,'timeofday':'night'},estimator=model)
        self.assertEqual(night['route'],'Hybrid-assisted')
        self.assertEqual(estimate_and_route(prediction(()),image_metadata=META,estimator=model)['route'],'Manual')

    def test_runtime_model_identity_rules_and_score_guards(self):
        model=T13Estimator(fixture_bundle(),'d'*64);pred=prediction();pred['weights_sha256']='c'*64
        out=estimate_and_route(pred,image_metadata=META,estimator=model)
        self.assertEqual(out['route'],'Manual');self.assertIn('estimator_detector_or_config_mismatch',out['reasons'])
        rules=load_rules();rules['confidence']['keep_min']=.71
        out=estimate_and_route(prediction(),image_metadata=META,estimator=model,rules=rules)
        self.assertEqual(out['route'],'Manual');self.assertIn('estimator_rules_version_mismatch',out['reasons'])
        with self.assertRaises(ValueError):estimate_and_route(prediction(),baseline='B0',estimator=model)
        with self.assertRaises(ValueError):route_prediction(prediction(),image_metadata=META,model_box_scores={'b0':float('nan')},model_image_targets=[1.,1.],model_estimator_id='bad')

    def test_rules_fallback_is_explicit_and_heuristic(self):
        out=estimate_and_route(prediction(),image_metadata=META,estimator=T13Estimator(fixture_bundle('rules'),'d'*64))
        self.assertEqual(out['score_kind'],'heuristic');self.assertIn('t13_selected_rules_fallback',out['reasons'])

    def test_artifact_roundtrip_corruption_schema_and_versions(self):
        with fixture_directory() as temp:
            artifact=save_fixture_artifact(temp,fixture_bundle());model=load_estimator(artifact)
            out=model.audit(prediction(),META)
            self.assertEqual(out['expected_edit_burden'],4)
            original=artifact.read_bytes();artifact.write_bytes(original+b'x')
            with self.assertRaisesRegex(ValueError,'SHA-256'):load_estimator(artifact)
            artifact.write_bytes(original)
            schema=json.loads((temp/'feature_schema.json').read_text());schema['box_features'].reverse()
            write_json(temp/'feature_schema.json',schema)
            with self.assertRaisesRegex(ValueError,'schema SHA-256'):load_estimator(artifact)
            save_fixture_artifact(temp,fixture_bundle())
            manifest=json.loads((temp/'artifact_manifest.json').read_text());manifest['versions']['scikit-learn']='0'
            write_json(temp/'artifact_manifest.json',manifest)
            with self.assertRaisesRegex(ValueError,'Dependency'):load_estimator(artifact)

    def test_cli_opt_in_artifact_calls_same_core(self):
        with fixture_directory() as temp:
            artifact=save_fixture_artifact(temp,fixture_bundle());pred=prediction()
            cache=temp/'cache.jsonl';manifest=temp/'meta.jsonl';out=temp/'out.jsonl'
            write_rows(cache,[pred]);write_rows(manifest,[{'image_id':'fixture','image_sha256':pred['image_hash'],'split':'Tune','attributes':META}])
            result=subprocess.run([sys.executable,'-B','-m','m31_core.cli','audit-cache','--predictions',str(cache),
                '--manifest',str(manifest),'--estimator',str(artifact),'--out',str(out)],cwd=ROOT,capture_output=True,text=True,timeout=60)
            self.assertEqual(result.returncode,0,result.stderr)
            actual=json.loads(out.read_text())
            self.assertEqual(actual,estimate_and_route(pred,image_metadata=META,estimator=load_estimator(artifact)))

if __name__=='__main__':unittest.main()
