"""Annotation scores are IoU evidence, never borrowed detector/CLC probabilities.
All detections in this file are fixed fakes; no detector/GT/CVAT is run.
"""
import copy
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from autocvat.services import annotation_review as A
from autocvat.services import ace_dataset as DS
from autocvat.services import ace_pipeline as PIPE
from autocvat.services import ace_review as AR
from m31_core.ace import ops_route as OR

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT/'configs/annotation_review_v1.json').read_text())
IDENTITY = {'checkpoint_sha256':'ab'*32,'round_id':5,'image_sha256':'cd'*32}
IMAGE = {'image_id':'one','width':200,'height':100}


def box(i='a', xy=(10,10,40,50), cls='car', **kw):
    return {'box_id':i,'xyxy':list(xy),'class_name':cls,'label_raw':cls,'confidence':None,**kw}


def ref(xy=(10,10,40,50), cls='car'):
    return {'xyxy':list(xy),'class_name':cls,'conf':.35}


def assess(boxes, refs):
    return A.assess(IMAGE,{'boxes':boxes},refs,['car','truck'],CONFIG,IDENTITY)


def test_exact_match_preserves_original_and_has_no_tp_probability():
    boxes=[box()];before=copy.deepcopy(boxes)
    result=assess(boxes,[ref()]);b=result['decision']['boxes'][0]
    assert boxes==before and result['prediction'][0]['xyxy']==boxes[0]['xyxy']
    assert b['box_score']==1 and b['p_tp'] is None and b['conf'] is None
    assert result['decision']['scorer']['score_kind']=='reference_agreement'
    assert b['score_kind']=='reference_agreement' and result['decision']['route']=='Hybrid'
    assert any(r['code']=='QUALITY_UNVALIDATED' for r in result['decision']['reasons'])
    assert result['decision']['policy']['validated'] is False
    assert result['correction']['estimation_kind']=='reference_edit_proxy'


def test_duplicate_does_not_get_a_second_high_score():
    r=assess([box('a'),box('b')],[ref()]);d=r['decision']
    assert sorted(b['box_score'] for b in d['boxes'])==[0,1]
    assert len(d['draft']['Hybrid'])==1 and d['route']!='Full'
    # One delete vs one redraw is break-even under the conservative policy;
    # the duplicate never receives a second high score or a Full verdict.
    assert r['correction']['estimates']['delete_boxes']==1
    assert sum('reference_duplicate' in b['reason_codes'] for b in d['boxes'])==1


def test_wrong_class_and_geometry_are_separate_reference_operations():
    r=assess([box(cls='truck')],[ref()])
    assert r['decision']['route']=='Hybrid' and r['decision']['draft']['Hybrid']==['a']
    assert r['decision']['boxes'][0]['decision']=='review'
    assert r['decision']['boxes'][0]['suggested_action']=='relabel'
    assert r['decision']['boxes'][0]['suggested_edit']=={'class_name':'car','xyxy':[10,10,40,50]}
    assert r['decision']['boxes'][0]['box_score']==0
    assert r['decision']['boxes'][0]['reference_class_name']=='car'
    assert r['correction']['estimates']['relabel_operations']==1
    r=assess([box(xy=(15,10,50,50))],[ref()])
    assert 0.5 <= r['decision']['boxes'][0]['box_score'] < .75
    assert r['correction']['estimates']['resize_operations']==1
    assert r['decision']['route']=='Hybrid' and r['decision']['boxes'][0]['suggested_action']=='resize'
    r=assess([box(xy=(15,10,50,50),cls='truck')],[ref()])
    assert r['correction']['estimates']['both_boxes']==1
    assert r['correction']['estimates']['total_edit_units']==2
    assert r['decision']['route']=='Hybrid' and r['decision']['boxes'][0]['suggested_action']=='relabel_resize'


def test_manual_is_about_lack_of_reusable_geometry_not_label_score_alone():
    r=assess([box(xy=(150,70,180,95))],[ref()])
    assert r['decision']['route']=='Manual' and r['decision']['image']['n_reusable']==0


def test_missing_proposal_has_actual_coords_and_does_not_replace_annotation():
    r=assess([box()],[ref(),ref((100,20,130,60),'truck')])
    assert r['decision']['route']=='Hybrid'
    assert len(r['prediction'])==1 and len(r['reference_prediction'])==2
    assert r['correction']['estimates']['add_boxes']==1
    assert r['missing_candidates'][0]['xyxy']==[100,20,130,60]
    assert r['missing_candidates'][0]['state']=='unconfirmed'


def test_no_reference_is_unknown_not_low_quality_or_fake_zero():
    r=assess([box()],[])
    assert r['decision']['route'] is None
    assert r['decision']['boxes'][0]['box_score'] is None
    assert r['correction']['estimates']['total_edit_units'] is None
    assert not r['missing_candidates']


@pytest.mark.parametrize('b',[box(xy=(-.5,10,40,50)),box(xy=(10,10,210,50)),box(rotation=30),box(cls='elephant')])
def test_invalid_unsupported_and_rotated_are_not_sendable(b):
    r=assess([b],[ref()])
    assert not r['decision']['draft']['Full']
    assert r['decision']['boxes'][0]['box_score'] is None
    assert r['decision']['route']!='Full'


def test_empty_annotation_with_reference_has_add_instead_of_clean_full():
    r=assess([],[ref()])
    assert r['decision']['route']=='Manual'
    assert r['correction']['estimates']['add_boxes']==1
    assert r['score']['quality_score'] is None


def test_cannot_apply_clc_policy_to_reference_scores():
    r=assess([box()],[ref()]);policy=copy.deepcopy(r['decision']['policy'])
    # Reuse the actual policy shape, but a distinct scorer kind must be rejected.
    configured={'schema_version':OR.POLICY_SCHEMA,'status':'experimental_unvalidated','validated':False,
        'binds':dict.fromkeys(('estimator_id','clc_params_sha256','checkpoint_sha256','round_id','correction_artifact_id')),
        'box':{'keep_min_p_tp':.8,'drop_max_p_tp':.3,'review_hint_types':[]},
        'full':{'min_keep_fraction':1,'max_add_boxes':0,'max_total_edit_units':1},
        'manual':{'min_edit_to_redraw_ratio':1}}
    configured['policy_id']=OR.policy_id_of(configured)
    d=OR.decide(image_id='one',score_status='ok',score_row=r['score'],ace={'boxes':r['decision']['boxes']},
                correction=r['correction'],policy=configured,classes=['car'],width=200,height=100)
    assert d['route'] is None
    assert policy['validated'] is False


@pytest.fixture
def dataset(tmp_path,monkeypatch):
    rt=SimpleNamespace(root=ROOT,manifest={'class_names':['car','truck'],'weights_sha256':'ab'*32,'round_id':5,
        'inference_config':{'imgsz':640,'conf_threshold':.3},'extensions':{'p1':{'detector_class_mapping':{'0':'car','1':'truck'}}}},
        profile={'annotation_review':{'enabled':True,'policy':'configs/annotation_review_v1.json'}},
        model=SimpleNamespace(estimator_id='unused_clc'),clc_sha='ef'*32)
    monkeypatch.setattr(AR,'runtime_for',lambda *a:rt)
    monkeypatch.setattr(DS,'STORE',tmp_path/'datasets')
    monkeypatch.setattr(PIPE,'detector_status',lambda *a:{'status':'ok','sha256':'ab'*32})
    calls=[]
    def fake_reference(*a,**kw):
        calls.append(True)
        return {'stages':{'prelabel':{'status':'ok','message':'fake'}},'prediction':[ref()],
                'model':{'checkpoint_sha256':'ab'*32}}
    monkeypatch.setattr(PIPE,'prelabel_and_route',fake_reference)
    def forbidden(*a,**kw):raise AssertionError('Must not call CLC on XML without features')
    monkeypatch.setattr(AR,'_score_record',forbidden)
    buffer=io.BytesIO();Image.new('RGB',(200,100)).save(buffer,'PNG')
    xml=b'<annotations><version>1.1</version><image id="0" name="one.png" width="200" height="100"><box label="car" xtl="10" ytl="10" xbr="40" ybr="50" /></image></annotations>'
    created=DS.create_dataset(ROOT,'fake',[('one.png',buffer.getvalue()),('annotations.xml',xml)],'XML reference test')
    return rt,created['dataset']['dataset_id'],calls


def test_xml_pipeline_scores_original_without_clc_and_caches_reference(dataset):
    rt,did,calls=dataset;d=DS.ds_dir(ROOT,did)
    original=(d/'annotations_original.json').read_bytes()
    r=DS.process_item(ROOT,did,'one','annotation',scoring_method='reference')
    assert r['outcome']=='ANNOTATION_REVIEWED' and r['decision']['boxes'][0]['box_score']==1
    assert r['scorer']['score_kind']=='reference_agreement' and r['scorer']['clc_params_sha256'] is None
    assert r['prediction'][0]['conf'] is None
    assert len(calls)==1
    DS.process_item(ROOT,did,'one','annotation',scoring_method='reference');assert len(calls)==1
    rt.manifest['inference_config']['conf_threshold']=.4
    DS.process_item(ROOT,did,'one','annotation',scoring_method='reference');assert len(calls)==2
    assert (d/'annotations_original.json').read_bytes()==original


def test_xml_manual_and_reset_are_draft_only_and_original_stays(dataset):
    _,did,_=dataset;d=DS.ds_dir(ROOT,did)
    before=hashlib.sha256((d/'annotations_original.json').read_bytes()).hexdigest()
    result=DS.process_item(ROOT,did,'one','annotation',scoring_method='reference')
    draft=DS.save_draft(ROOT,did,'one',{'source':'annotation','result_id':result['result_id'],
        'route':'Manual','override_reason':'Manual review'})
    assert draft['n_sent']==0
    DS.reset_draft(ROOT,did,'one','annotation')
    assert DS.get_item(ROOT,did,'one')['results']['annotation']['draft']['route']=='Hybrid'
    assert hashlib.sha256((d/'annotations_original.json').read_bytes()).hexdigest()==before


def test_detector_failure_preserves_annotation_and_has_no_success(dataset,monkeypatch):
    _,did,_=dataset
    monkeypatch.setattr(PIPE,'prelabel_and_route',lambda *a,**k:{'stages':{'prelabel':{'status':'failed','message':'fake detector failure'}}})
    result=DS.process_item(ROOT,did,'one','annotation',scoring_method='reference')
    assert result['outcome']=='ANNOTATION_UNSCORED' and result['decision']['route'] is None
    assert result['decision']['boxes'][0]['p_tp'] is None
    assert DS.get_item(ROOT,did,'one')['annotation_original']['boxes'][0]['xyxy']==[10.,10.,40.,50.]
