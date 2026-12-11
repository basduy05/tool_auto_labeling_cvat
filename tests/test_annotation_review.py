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
from autocvat.services import effort_level as EL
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


@pytest.mark.parametrize('reverse', [False, True])
def test_pal5_cross_class_duplicate_prefers_existing_truck_without_false_missing(reverse):
    image = {'image_id':'pal5-truck', 'width':1280, 'height':720}
    original = {'boxes':[box(xy=(282,338,417,435), cls='truck')]}
    references = [
        ref((284.33868408203125,336.8309326171875,415.38458251953125,434.443359375),'truck'),
        ref((282.5269775390625,337.67877197265625,417.2872314453125,433.36834716796875),'car'),
    ]
    if reverse:
        references.reverse()
    before = copy.deepcopy((original, references))
    r = A.assess(image,original,references,['car','truck'],CONFIG,IDENTITY)
    b = r['decision']['boxes'][0]
    assert b['reference_class_name'] == 'truck'
    assert b['box_score'] == pytest.approx(.9539790507750273)
    assert b['suggested_action'] == 'keep' and b['suggested_edit']['class_name'] == 'truck'
    assert b['decision'] == 'review'  # the model's competing classes still need a human check
    assert 'reference_class_ambiguous' in b['assessment_reasons']
    assert not r['missing_candidates']
    assert r['correction']['estimates']['add_boxes'] == 0
    assert r['correction']['estimates']['relabel_operations'] == 0
    duplicate = r['assessment']['reference_duplicates'][0]
    assert duplicate['box_id'] == 'a' and duplicate['class_conflict'] is True
    assert duplicate['iou'] == pytest.approx(.95379928875114)
    assert len(r['reference_prediction']) == 2
    assert (original, references) == before


def test_matching_maximizes_object_count_before_same_class_preference():
    # Greedily reserving the truck reference for a would strand b. Both objects
    # have valid geometry, so the global solution must still match both.
    r = assess([box('a',(10,10,50,50),'truck'),box('b',(30,10,70,50),'car')],
               [ref((20,10,60,50),'truck'),ref((10,10,50,50),'car')])
    assert len(r['assessment']['matches']) == 2
    assert {b['reference_index'] for b in r['decision']['boxes']} == {0,1}
    assert not r['missing_candidates']


@pytest.mark.parametrize('cls', ['car', 'truck'])
def test_near_identical_extra_reference_is_not_a_second_missing_object(cls):
    r = assess([box()],[ref(),ref((10.5,10,40.5,50),cls)])
    assert not r['missing_candidates']
    assert len(r['assessment']['reference_duplicates']) == 1
    assert r['assessment']['n_effective_reference_boxes'] == 1
    assert r['decision']['image']['reusable_fraction'] == 1


def test_overlapping_unannotated_neighbor_is_still_a_missing_candidate():
    # IoU is above the matching threshold, but these shifted boxes are not
    # near-identical. Suppressing every reference overlapping an annotation
    # would erase the neighboring car.
    r = assess([box(xy=(10,10,60,50))],
               [ref((10,10,60,50)),ref((20,10,70,50))])
    assert len(r['missing_candidates']) == 1
    assert r['missing_candidates'][0]['xyxy'] == [20,10,70,50]
    assert not r['assessment']['reference_duplicates']


def test_same_class_neighbor_cannot_override_a_tighter_class_conflict():
    # A nearby truck is a different object, not an alternative class hypothesis
    # for the annotated car. Class preference must only resolve near-duplicates.
    r = assess([box(xy=(10,10,60,50),cls='truck')],
               [ref((10,10,60,50),'car'),ref((20,10,70,50),'truck')])
    b = r['decision']['boxes'][0]
    assert b['reference_class_name']=='car' and b['suggested_action']=='relabel'
    assert len(r['missing_candidates'])==1 and r['missing_candidates'][0]['class_name']=='truck'
    assert r['missing_candidates'][0]['xyxy']==[20,10,70,50]
    assert not r['assessment']['reference_duplicates']


def test_two_annotated_objects_with_high_overlap_keep_distinct_matches():
    r = assess([box('a',(10,10,60,50)),box('b',(12,10,62,50))],
               [ref((10,10,60,50)),ref((12,10,62,50))])
    assert len(r['assessment']['matches']) == 2
    assert len({b['reference_index'] for b in r['decision']['boxes']}) == 2
    assert all(b['box_score'] == 1 for b in r['decision']['boxes'])
    assert not r['missing_candidates'] and not r['assessment']['reference_duplicates']


def test_pal5_contained_car_fragment_does_not_propose_another_car():
    original=[box(xy=(628,358,688,389))]
    refs=[ref((626.0628662109375,358.02783203125,686.0501708984375,388.5992431640625)),
          ref((659.8056030273438,358.1437072753906,687.1842651367188,386.9822082519531))]
    before=copy.deepcopy((original,refs))
    r=A.assess({'image_id':'car-fragment','width':1280,'height':720},
               {'boxes':original},refs,['car','truck'],CONFIG,IDENTITY)
    assert not r['missing_candidates'] and r['correction']['estimates']['add_boxes']==0
    fragment=r['assessment']['reference_duplicates'][0]
    assert fragment['kind']=='contained_fragment' and fragment['reference_index']==1
    b=r['decision']['boxes'][0]
    assert b['decision']=='review' and b['suggested_edit']['class_name']=='car'
    assert 'reference_contained_fragment' in b['assessment_reasons']
    assert len(r['reference_prediction'])==2 and (original,refs)==before


@pytest.mark.parametrize('xy,cls', [((20,15,30,25),'car'), ((30,10,60,50),'truck')])
def test_small_or_different_class_nested_object_remains_missing(xy,cls):
    # A tiny object, or a different class inside another box, is not evidence
    # that the detector has merely split the outer object into fragments.
    r=assess([box(xy=(10,10,70,50))], [ref((10,10,70,50)),ref(xy,cls)])
    assert len(r['missing_candidates'])==1 and r['missing_candidates'][0]['xyxy']==list(xy)
    assert not r['assessment']['reference_duplicates']


def test_two_nested_annotated_cars_keep_both_matches():
    r=assess([box('outer',(10,10,70,50)),box('inner',(30,10,60,50))],
             [ref((10,10,70,50)),ref((30,10,60,50))])
    assert len(r['assessment']['matches'])==2
    assert len({b['reference_index'] for b in r['decision']['boxes']})==2
    assert not r['assessment']['reference_duplicates']


@pytest.mark.parametrize('cls', ['car','truck'])
@pytest.mark.parametrize('scale,flip,reverse', [(0.5,False,False),(1.0,True,True),(3.0,False,True)])
@pytest.mark.parametrize('case', ['fragment','neighbor','tiny_nested','two_nested_labels','weak_outer_match','different_nested_class'])
def test_general_box_relations_across_classes_sizes_and_order(cls,scale,flip,reverse,case):
    # These scenes are independent of the reported image. Translation, scaling,
    # reflection, label class and detector order must not change the outcome.
    other='truck' if cls=='car' else 'car'
    outer=(20,20,100,80)
    fragment=(60,20,100,80)
    labels=[box('outer',outer,cls)]
    refs=[ref(outer,cls)]
    extra=ref(fragment,cls)
    expected_missing=0
    expected_deferred=1
    if case=='neighbor':
        extra=ref((60,20,140,80),cls)
        expected_missing,expected_deferred=1,0
    elif case=='tiny_nested':
        extra=ref((60,40,70,50),cls)
        expected_missing,expected_deferred=1,0
    elif case=='two_nested_labels':
        labels.append(box('inner',fragment,cls))
        expected_deferred=0
    elif case=='weak_outer_match':
        refs=[ref((20,20,150,80),cls)]
        expected_missing,expected_deferred=1,0
    elif case=='different_nested_class':
        extra=ref(fragment,other)
        expected_missing,expected_deferred=1,0
    refs.append(extra)
    def transform(xy):
        x1,y1,x2,y2=xy
        if flip:
            x1,x2=200-x2,200-x1
        return [(x1+30)*scale,(y1+15)*scale,(x2+30)*scale,(y2+15)*scale]
    for b in labels+refs:
        b['xyxy']=transform(b['xyxy'])
    if reverse:
        labels.reverse();refs.reverse()
    original,reference_before=copy.deepcopy(labels),copy.deepcopy(refs)
    image={'image_id':'unseen-scene','width':int(300*scale),'height':int(200*scale)}
    r=A.assess(image,{'boxes':labels},refs,['car','truck'],CONFIG,IDENTITY)
    assert len(r['missing_candidates'])==expected_missing
    assert len(r['assessment']['reference_duplicates'])==expected_deferred
    assert len(r['assessment']['matches'])==len(labels)
    assert len({m['reference_index'] for m in r['assessment']['matches']})==len(labels)
    if expected_missing:
        assert r['missing_candidates'][0]['xyxy']==extra['xyxy']
    if expected_deferred:
        assert r['assessment']['reference_duplicates'][0]['kind']=='contained_fragment'
        assert r['decision']['boxes'][0]['decision']=='review'
    assert labels==original and refs==reference_before


def test_no_reference_is_unknown_not_low_quality_or_fake_zero():
    r=assess([box()],[])
    assert r['decision']['route'] is None
    assert r['decision']['boxes'][0]['box_score'] is None
    assert r['correction']['estimates']['total_edit_units'] is None
    assert not r['missing_candidates']
    assert r['decision']['effort_label']['status'] == 'unavailable'
    assert r['decision']['effort_label']['level'] is None


@pytest.mark.parametrize('edited,expected', [(0,'low'), (1,'low'), (2,'medium'), (3,'medium'), (4,'high')])
def test_effort_uses_shared_absolute_units_independent_of_reference_count(edited, expected, monkeypatch):
    policy={'schema_version':EL.SCHEMA,'metric':'total_edit_units','validated':False,'thresholds':{'t50':1.5,'t85':3.5}}
    policy['policy_id']=EL.digest(policy)
    monkeypatch.setattr(EL,'load_policy',lambda:policy)
    coords = [(10+45*i,10,40+45*i,50) for i in range(4)]
    originals = [box(str(i),xy=xy,cls='truck' if i < edited else 'car') for i,xy in enumerate(coords)]
    r = assess(originals, [ref(xy) for xy in coords])
    label = r['decision']['effort_label']
    assert label['status'] == 'available' and label['level'] == expected
    assert label['total_edit_units'] == edited and label['metric'] == 'total_edit_units'
    assert 'ratio' not in label and label['validated'] is False
    assert label['basis'] == 'original_annotations_before_filter'
    # Even high relabel effort can reuse geometry: never translate the route into a label.
    assert r['decision']['route'] == 'Hybrid'


def test_effort_includes_both_and_add_and_withholds_partial_coverage():
    both = assess([box(xy=(15,10,50,50),cls='truck')],[ref()])['decision']['effort_label']
    assert both['total_edit_units'] == 2 and both['level'] == 'low'
    missing = assess([],[ref()])['decision']['effort_label']
    assert missing['total_edit_units'] == 1 and missing['level'] == 'low'
    partial = assess([box(),box('unknown',cls='elephant')],[ref()])['decision']['effort_label']
    assert partial['level'] is None and partial['status'] == 'unavailable'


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


@pytest.mark.parametrize('version', [4,5])
def test_old_matching_result_requires_rescore_and_reuses_detector_cache(dataset,version):
    _,did,calls=dataset
    d=DS.ds_dir(ROOT,did)
    original=(d/'annotations_original.json').read_bytes()
    fresh=DS.process_item(ROOT,did,'one','annotation',scoring_method='reference')
    path=DS._result_path(d,'one','annotation')
    saved=json.loads(path.read_text(encoding='utf-8'))
    saved['decision']['repair_review_version']=version
    saved['result_id']='old-v4-matching'
    saved['missing_candidates']=[{'candidate_id':'old-proposal','class_name':'truck','xyxy':[100,20,130,60]}]
    path.write_text(json.dumps(saved),encoding='utf-8')
    before=path.read_bytes()
    stale=DS.get_item(ROOT,did,'one')['results']['annotation']
    assert stale['outcome']=='ANNOTATION_STALE' and stale['stages']['scoring']['status']=='stale'
    assert stale['decision']['route'] is None and stale['decision']['auto_blocked']
    assert stale['decision']['boxes'][0]['box_score'] is None
    assert not stale['missing_candidates'], 'stale proposals must not be displayed as current suggestions'
    assert path.read_bytes()==before
    rescored=DS.process_item(ROOT,did,'one','annotation',scoring_method='reference')
    assert rescored['decision']['repair_review_version']==A.ASSESSMENT_VERSION
    assert rescored['stages']['scoring']['status']=='ok'
    assert rescored['decision']['boxes'][0]['box_score']==fresh['decision']['boxes'][0]['box_score']
    assert rescored['result_id'] != 'old-v4-matching' and len(calls)==1
    assert (d/'annotations_original.json').read_bytes()==original


@pytest.mark.parametrize('threshold', [True, float('nan'), .6, 1.1])
def test_duplicate_reference_threshold_is_validated(tmp_path,threshold):
    policy={**CONFIG,'reference_duplicate_iou':threshold}
    path=tmp_path/'policy.json';path.write_text(json.dumps(policy),encoding='utf-8')
    rt=SimpleNamespace(root=tmp_path,profile={'annotation_review':{'enabled':True,'policy':str(path)}})
    with pytest.raises(ValueError):
        A.settings(rt)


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
