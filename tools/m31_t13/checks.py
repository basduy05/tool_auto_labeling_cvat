"""Run the relevant T-13/T-09/T-05 tests and validate a real selected artifact."""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime,timezone
import io,json
from pathlib import Path
import sys,unittest
import jsonschema
import numpy as np
from m31_core.estimator import estimate_and_route
from m31_core.ml_estimator import load_estimator
from m31_core.metadata import load_metadata_manifest,join_metadata
from tools.m31_t13.dataset import read_rows,sha

ROOT=Path(__file__).resolve().parents[2]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reports',default=str(ROOT/'reports/m31_t13'))
    p.add_argument('--artifact',default=str(ROOT/'artifacts/m31_t13/estimator.pkl'))
    p.add_argument('--predictions',default=str(ROOT/'reports/m31_t03/prelabels.jsonl'))
    p.add_argument('--manifest',default=str(ROOT/'data/manifest.jsonl'))
    args=p.parse_args();out=Path(args.reports);out.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(ROOT/'tests'))
    loader=unittest.TestLoader();suite=loader.discover(str(ROOT/'tests'),pattern='test_t09_*.py')
    import test_t13,test_t13_revision,test_m31_t05
    t13=loader.loadTestsFromModule(test_t13);t13_count=t13.countTestCases();suite.addTests(t13)
    revision=loader.loadTestsFromModule(test_t13_revision);revision_count=revision.countTestCases();suite.addTests(revision)
    for cls in (test_m31_t05.TestM31T05EvaluatorAndIdentity,test_m31_t05.TestM31T05AdapterCoreCLIRoundTrip):
        for name in loader.getTestCaseNames(cls):
            if name!='test_model_identity_fail_closed_and_health_catalog':suite.addTest(cls(name))
    log=io.StringIO();result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
    (out/'test_log.txt').write_text(log.getvalue(),encoding='utf-8',newline='\n')
    summary={'checked_at_utc':datetime.now(timezone.utc).isoformat(),'tests_run':result.testsRun,
             'failures':len(result.failures),'errors':len(result.errors),'success':result.wasSuccessful(),
             'included':f'{t13_count} T-13 tests + {revision_count} review revision tests + 23 T-09 tests + 6 relevant T-05 regressions',
             'not_run':[{'test':'test_model_identity_fail_closed_and_health_catalog','reason':'Requires absent yolo11n.pt. No live inference or CVAT claim.'}]}
    (out/'test_results.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    if not result.wasSuccessful():print(log.getvalue());raise SystemExit(1)
    selection=json.loads((out/'selection.json').read_text(encoding='utf-8'))
    for relative,expected in selection['source_sha256'].items():
        if sha(ROOT/relative)!=expected:raise ValueError('Training provenance differs from current code: '+relative)
    if sha(args.artifact)!=selection['artifact_sha256']:raise ValueError('Selection artifact hash differs')
    model=load_estimator(args.artifact)
    meta=load_metadata_manifest(args.manifest)
    validator=jsonschema.Draft202012Validator(json.loads((ROOT/'m31/schema/m31_core_output.schema.json').read_text(encoding='utf-8')))
    before=sha(args.predictions);routes=Counter();n=0;jsonl=[]
    expected_ids=set(json.loads((out/'data_checks.json').read_text(encoding='utf-8'))['tune_image_ids'])
    offline={r['image_id']:r for r in read_rows(out/'tune_predictions.jsonl') if r['candidate_id']==selection['selected_candidate']}
    ids=set()
    for pred in read_rows(args.predictions):
        if meta[pred['image_id']]['split']!='Tune':continue
        metadata,reasons=join_metadata(pred,meta)
        if reasons:raise ValueError('Metadata mismatch')
        raw=json.dumps(pred,sort_keys=True)
        output=estimate_and_route(pred,image_metadata=metadata,estimator=model)
        validator.validate(output)
        assert output['qc_flag'] and output['interval'] is None and output['interval_status']=='uncalibrated'
        assert json.dumps(pred,sort_keys=True)==raw
        if selection['model_mode']=='ml' and output['score_kind']=='ml_uncalibrated':
            reference=offline[pred['image_id']]
            if not np.allclose([output['expected_edit_burden'],output['estimated_n_gt_supported']],
                [reference['pred_B_full'],reference['pred_N_GT_supported']],rtol=0,atol=1e-9):raise AssertionError('Train/runtime feature drift')
        ids.add(pred['image_id']);n+=1;routes[output['route']]+=1;jsonl.append(output)
    assert ids==expected_ids and len(ids)==n
    assert sha(args.predictions)==before
    (out/'selected_tune_audit.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False,allow_nan=False)+'\n' for r in jsonl),encoding='utf-8',newline='\n')
    smoke={'checked_at_utc':datetime.now(timezone.utc).isoformat(),'images':n,'routes':dict(routes),
           'artifact_hash_verified':True,'schema_checks_passed':True,'raw_unchanged':True,
           'training_runtime_feature_parity_passed':True,'scope':'Tune functional audit only; no release or Pilot effectiveness claim.'}
    (out/'runtime_smoke.json').write_text(json.dumps(smoke,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'tests':summary,'runtime':smoke},indent=2))

if __name__=='__main__':main()
