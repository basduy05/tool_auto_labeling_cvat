"""Image-evidence warnings are neither measured error rates nor CLC scores."""
import copy
import json
from pathlib import Path

import pytest

from autocvat.services import annotation_review as A
from autocvat.services.annotation_classes import report

CONFIG = json.loads((Path(__file__).resolve().parents[1] / 'configs/annotation_review_v1.json').read_text('utf8'))
CLASSES = ['car', 'truck', 'traffic sign', 'rider']


def result(boxes=None, refs=None, *, image='one', covered=None):
    if boxes is None:
        boxes = [{'box_id':'a', 'class_name':'car','xyxy':[10,10,40,50]}]
    if refs is None:
        refs = [{'class_name':'car','xyxy':[10,10,40,50],'conf':.8}]
    assessed = A.assess({'image_id':image,'width':200,'height':100},{'boxes':boxes},refs,CLASSES,CONFIG,
        {'checkpoint_sha256':'ab'*32,'supported_classes':covered or ['car','truck']})
    return {**assessed,'image_id':image,'frame':7,'scoring_method':'annotation',
            'scorer':{'score_kind':'reference_agreement'},
            'stages':{'scoring':{'status':'ok' if refs else 'unsupported'}}}


def by_class(r):
    return {c['class_name']:c for c in r['classes']}


def test_uncovered_empty_or_unknown_are_not_counted_as_errors():
    r=result([{'box_id':'sign','class_name':'traffic sign','xyxy':[10,10,40,50]}])
    rows=by_class(report([r],CLASSES,1,'annotation'))
    sign=rows['traffic sign']
    assert sign['n_original']==sign['n_unknown']==1
    assert sign['status']=='not_covered' and sign['flagged_fraction'] is None and not sign['rank_eligible']
    r=result(refs=[])
    car=by_class(report([r],CLASSES,1,'annotation'))['car']
    assert car['n_unknown']==1 and car['n_assessed']==car['n_flagged']==0 and car['mean_agreement'] is None


def test_both_edit_counts_twice_but_only_one_flagged_box_and_suggested_label():
    r=result([{'box_id':'a','class_name':'truck','xyxy':[15,10,50,50]}])
    before=copy.deepcopy(r)
    truck=by_class(report([r],CLASSES,1,'annotation'))['truck']
    assert truck['n_assessed']==truck['n_flagged']==truck['n_resize']==truck['n_relabel']==1
    assert truck['flagged_fraction']==1 and truck['suggested_labels']=={'car':1}
    assert truck['examples'][0]['frame']==7 and truck['examples'][0]['box_id']=='a'
    assert truck['status']=='insufficient_sample' and not truck['rank_eligible']
    assert r==before


def test_missing_is_attributed_to_proposed_class_without_fake_error_denominator():
    r=result(refs=[{'class_name':'car','xyxy':[10,10,40,50]},
                   {'class_name':'truck','xyxy':[100,20,130,50]}])
    rows=by_class(report([r],CLASSES,4,'annotation'))
    assert rows['truck']['n_original']==rows['truck']['n_assessed']==0
    assert rows['truck']['n_missing_candidates']==1 and rows['truck']['flagged_fraction'] is None
    assert rows['truck']['examples'][0]['signal']=='suspected_missing'
    assert report([r],CLASSES,4,'annotation')['status']=='partial'


def test_ranking_requires_samples_counts_original_before_any_draft_filter():
    results=[]
    for i in range(5):
        r=result([{'box_id':'a','class_name':'truck','xyxy':[10,10,40,50]}],image=str(i))
        r['draft']={'route':'Manual','n_sent':0}  # cannot erase original warnings
        results.append(r)
    rows=by_class(report(results,CLASSES,5,'annotation'))
    assert rows['truck']['rank_eligible'] and rows['truck']['n_original']==5
    assert rows['truck']['status']=='needs_review' and rows['truck']['n_relabel']==5


def test_modes_and_changed_reference_configuration_are_not_pooled():
    a=result();b=copy.deepcopy(a);b['scoring_method']='reference'
    r=report([a,b],CLASSES,2,'annotation')
    assert r['n_processed']==1 and by_class(r)['car']['n_original']==1
    b['scoring_method']='annotation'
    b['assessment']['reference']['checkpoint_sha256']='cd'*32
    mixed=report([a,b],CLASSES,2,'annotation')
    assert mixed['status']=='mixed_checkpoints'
    assert all(not c['rank_eligible'] and c['flagged_fraction'] is None for c in mixed['classes'])
    b['assessment']['reference']['checkpoint_sha256']='ab'*32
    b['assessment']['reference']['inference_config']={'conf':.9}
    assert report([a,b],CLASSES,2,'annotation')['status']=='mixed_checkpoints'
    assert report([a],CLASSES,1,'clc')['status']=='not_applicable'


def test_failed_run_without_identity_does_not_claim_model_unsupported():
    r={'scoring_method':'annotation','image_id':'x','stages':{'scoring':{'status':'unsupported'}},
       'decision':{'boxes':[{'class_name':'car','box_id':'a'}]}}
    c=by_class(report([r],CLASSES,1,'annotation'))['car']
    assert c['status']=='not_assessed' and c['n_unknown']==1 and c['flagged_fraction'] is None


def test_audit_refuses_same_profile_fallback_and_ground_truth(monkeypatch):
    monkeypatch.setattr(A.REF,'status',lambda _,**kw:None)
    with pytest.raises(ValueError,match='model kiểm tra riêng'):
        A.audit(None,{}, {'boxes':[]}, b'')
    def forbidden(*args,**kwargs):raise AssertionError('Do not infer when GT is supplied')
    monkeypatch.setattr(A.REF,'status',forbidden)
    with pytest.raises(ValueError):
        A.audit(None,{}, {'boxes':[],'gt_boxes':[]}, b'')
