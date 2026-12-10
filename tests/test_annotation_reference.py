"""No-GT, no same-checkpoint fallback, partial ontology, and stale-score contracts."""
import copy
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from autocvat.services import ace_dataset as DS, ace_pipeline as PIPE, annotation_review as A
from autocvat.services import annotation_reference as R

ROOT=Path(__file__).resolve().parents[1]
CONFIG=json.loads((ROOT/'configs/annotation_review_v1.json').read_text(encoding='utf-8'))


def runtime(tmp_path):
    p=tmp_path/'critic.pt';p.write_bytes(b'fixed different checkpoint')
    (tmp_path/'policy.json').write_text(json.dumps(CONFIG),encoding='utf-8')
    return SimpleNamespace(root=tmp_path,profile={'annotation_review':{'enabled':True,'policy':'policy.json',
        'reference_detector':{'weights':'critic.pt','sha256':hashlib.sha256(p.read_bytes()).hexdigest()}}},
        manifest={'weights_sha256':'ab'*32,'round_id':5,'class_names':['car','traffic sign'],
                  'inference_config':{},'extensions':{}},model=SimpleNamespace(estimator_id='unused'),clc_sha='cd'*32)


def test_refuses_same_checkpoint_missing_or_changed_weights(tmp_path):
    rt=runtime(tmp_path);info=R.status(rt)
    assert info['different_profile_checkpoint'] and not info['independent_accuracy_validated']
    rt.manifest['weights_sha256']=info['sha256']
    with pytest.raises(ValueError,match='trùng'):R.status(rt)
    rt.manifest['weights_sha256']='ab'*32
    (tmp_path/'critic.pt').write_bytes(b'changed')
    with pytest.raises(ValueError,match='hash'):R.status(rt)
    (tmp_path/'critic.pt').unlink()
    with pytest.raises(ValueError,match='Thiếu'):R.status(rt)


def test_partial_classes_are_unknown_not_false_errors_or_perfect_scores():
    original={'boxes':[{'box_id':'sign','class_name':'traffic sign','xyxy':[10,10,40,50]}]}
    r=A.assess({'image_id':'a','width':200,'height':100},original,
        [{'class_name':'car','xyxy':[10,10,40,50],'conf':.9}],['car','traffic sign'],CONFIG,
        {'checkpoint_sha256':'ab'*32,'supported_classes':['car'],'full_auto_allowed':False})
    assert r['decision']['route'] is None
    assert r['decision']['boxes'][0]['box_score'] is None
    assert r['decision']['boxes'][0]['suggested_action']=='unknown'
    assert 'critic_class_uncovered' in r['decision']['boxes'][0]['reason_codes']
    assert not r['missing_candidates'], 'unsupported label already occupies the proposed region'


def test_process_reads_pixels_and_frozen_critic_not_gt_or_profile_detector(tmp_path,monkeypatch):
    rt=runtime(tmp_path);seen=[]
    original_open=Path.open
    def audited(path,*args,**kw):
        name=str(path).replace('\\','/').lower();seen.append(name)
        if '/gt/' in name or name.endswith(('/gt.json','/gt.jsonl','/s3.jsonl')):
            raise AssertionError('GT must never be opened at runtime')
        return original_open(path,*args,**kw)
    monkeypatch.setattr(Path,'open',audited)
    def forbidden(*a,**k):raise AssertionError('Must not use the profile detector/S1 to judge its own annotation')
    monkeypatch.setattr(PIPE,'prelabel_and_route',forbidden)
    monkeypatch.setattr(PIPE,'detector_status',forbidden)
    calls=[]
    def run(info,image,**kw):
        calls.append(info['sha256'])
        return {'model':{'checkpoint_sha256':info['sha256']},'prediction':
            [{'class_name':'car','xyxy':[10,10,40,50],'conf':.8}] if image.mean()==0 else []}
    monkeypatch.setattr(R,'run',run)
    ann={'boxes':[{'box_id':'original','class_name':'car','xyxy':[10,10,40,50],'confidence':None}]}
    before=copy.deepcopy(ann)
    for color,expected in [('black','Hybrid'),('white',None)]:
        b=io.BytesIO();Image.new('RGB',(200,100),color).save(b,'PNG')
        result=A.process(rt,{'image_id':'same-id','width':200,'height':100},ann,b.getvalue(),cache_path=tmp_path/'cache.json')
        assert result['decision']['route']==expected
    assert len(calls)==2 and ann==before
    assert not any('/gt/' in p or p.endswith(('/gt.json','/gt.jsonl','/s3.jsonl')) for p in seen)


def test_old_self_comparison_cannot_keep_a_full_verdict(tmp_path):
    p=tmp_path/'old.json'
    r={'result_id':'old','outcome':'ANNOTATION_REVIEWED','scorer':{'score_kind':'reference_agreement'},
       'stages':{'scoring':{'status':'ok'}},'decision':{'route':'Full','auto_blocked':False,
       'boxes':[{'box_id':'a','box_score':1,'p_tp':None}]}}
    p.write_text(json.dumps(r),encoding='utf-8')
    loaded=DS._read_result(p)
    assert loaded['outcome']=='ANNOTATION_STALE' and loaded['decision']['route'] is None
    assert not loaded['decision']['allowed_routes']['Full']
    assert loaded['decision']['boxes'][0]['box_score'] is None
    assert json.loads(p.read_text(encoding='utf-8'))==r, 'read does not silently overwrite source evidence'
