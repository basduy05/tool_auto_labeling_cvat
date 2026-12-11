"""Shared effort bands must be monotone, complete and independent of the scorer."""
import copy
import json
from types import SimpleNamespace

import pytest

from autocvat.services import effort_level as E
from tools.calibrate_effort_levels import calibrate


def policy(t50=5, t85=10):
    p={'schema_version':E.SCHEMA,'metric':'total_edit_units','validated':False,'thresholds':{'t50':t50,'t85':t85}}
    p['policy_id']=E.digest(p)
    return p


def correction(total, source='correction_estimator'):
    values={'delete_boxes':0,'relabel_operations':0,'resize_operations':0,'add_boxes':total,'total_edit_units':total}
    return {'status':'available','estimation_kind':source,'estimates':values,'component_status':dict.fromkeys(values,'available')}


@pytest.mark.parametrize('total,level', [(0,'low'),(4.999,'low'),(5,'medium'),(9.999,'medium'),(10,'high'),(100,'high')])
def test_same_total_same_level_across_sources_and_exact_boundaries(total, level):
    for source in ('correction_estimator','reference_edit_proxy'):
        label=E.classify(correction(total,source),policy=policy())
        assert label['level']==level and label['total_edit_units']==total
        assert label['metric']=='total_edit_units' and label['validated'] is False


def test_all_components_and_consistent_total_required():
    good=correction(8)
    for key in (*E.COMPONENTS,'total_edit_units'):
        for invalid in (None, True, -1, float('nan'), float('inf')):
            bad=copy.deepcopy(good);bad['estimates'][key]=invalid
            assert E.classify(bad,policy=policy())['level'] is None
        bad=copy.deepcopy(good);bad['component_status'][key]='partial'
        assert E.classify(bad,policy=policy())['level'] is None
    bad=copy.deepcopy(good);bad['estimates']['total_edit_units']=7
    assert E.classify(bad,policy=policy())['level'] is None
    assert E.classify(good,available=False,policy=policy())['level'] is None


def test_both_counts_twice_and_frozen_policy_is_monotone_for_user_examples():
    c=correction(0)
    c['estimates'].update(relabel_operations=1,resize_operations=1,total_edit_units=2)
    assert E.total_units(c)==2
    rank={'low':0,'medium':1,'high':2}
    labels=[E.classify(correction(v)) for v in (0,4,8,13,14,21,22,100)]
    assert all(x['status']=='available' for x in labels)
    assert all(rank[a['level']]<=rank[b['level']] for a,b in zip(labels,labels[1:]))
    assert labels[1]['policy_id']==labels[2]['policy_id']


@pytest.mark.parametrize('t50,t85', [(True,10),(5,float('nan')),(10,10),(-1,10)])
def test_invalid_policy_never_falls_back_to_clc(t50,t85):
    p=policy()
    p['thresholds'].update(t50=t50,t85=t85)
    assert E.classify(correction(8),policy=p)['level'] is None


def test_policy_hash_mismatch_is_unavailable():
    p=policy();p['thresholds']['t50']=6
    assert E.classify(correction(8),policy=p)['status']=='unavailable'


@pytest.mark.parametrize('kind',['p_tp_clc','reference_agreement'])
def test_saved_old_labels_are_upgraded_on_read_without_changing_evidence(tmp_path,kind):
    from autocvat.services import ace_dataset as DS
    from autocvat.services.annotation_review import ASSESSMENT_VERSION
    row={'scorer':{'score_kind':kind},'stages':{'scoring':{'status':'ok'}},'correction':correction(4),
         'decision':{'route':'Hybrid','repair_review_version':ASSESSMENT_VERSION,'effort_label':{'level':'high','metric':'old_ratio'}}}
    p=tmp_path/'saved.json';p.write_text(json.dumps(row),encoding='utf-8')
    before=p.read_bytes()
    loaded=DS._read_result(p)
    assert loaded['decision']['effort_label']['level']=='low'
    assert loaded['decision']['effort_label']['policy_id']==E.load_policy()['policy_id']
    assert p.read_bytes()==before, 'reading cannot overwrite annotations, results or drafts'


def test_calibration_only_scores_calib_predictions_without_opening_gt(tmp_path,monkeypatch):
    from tools import calibrate_effort_levels as C
    split=[{'image_id':str(i),'split':'calib' if i<3 else 'test','sha256':str(i),'gt_path':'MUST_NOT_OPEN.json'} for i in range(4)]
    records=[{'image_id':str(i),'image_sha256':str(i),'value':v} for i,v in enumerate((2,8,20,99999))]
    for name,rows in [('split_manifest.jsonl',split),('predictions.jsonl',records)]:
        (tmp_path/name).write_text(''.join(json.dumps(r)+'\n' for r in rows),encoding='utf-8')
    (tmp_path/'contract_manifest.json').write_text('{}')
    estimator=tmp_path/'estimator.json';estimator.write_text('{}')
    clc=tmp_path/'clc.json';clc.write_text('{}')
    calls=[]
    def predict(row):
        calls.append(row['image_id'])
        return correction(row['value'])
    fake=SimpleNamespace(data={'artifact_id':'fake'},predict=predict)
    monkeypatch.setattr(C,'identity',lambda *a:{})
    monkeypatch.setattr(C.CorrectionEstimator,'load',lambda *a:fake)
    p=calibrate(tmp_path,estimator,clc,expected_images=3)
    assert calls==['0','1','2'] and p['provenance']['gt_files_opened']==0
    assert p['provenance']['test_used'] is False
    assert p['thresholds']['t50']==8 and p['thresholds']['t85']==pytest.approx(16.4)
    assert p['validated'] is False
    assert calibrate(tmp_path,estimator,clc,expected_images=3)==p, 'reproducible frozen scale'
