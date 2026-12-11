"""Two roles, original boxes and fail-closed behavior; synthetic inference only."""
import copy
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from autocvat.services import prelabel_roles as P, annotation_reference as R, annotation_review as A
from autocvat.services import ace_pipeline as PIPE, ace_review as AR, ace_dataset as DS, ace_xml as XML

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture
def roles(tmp_path,monkeypatch):
    image=io.BytesIO();Image.new('RGB',(200,100)).save(image,'PNG');data=image.getvalue()
    g=tmp_path/'public.pt';g.write_bytes(b'public YOLO11s')
    e=tmp_path/'pal5.pt';e.write_bytes(b'PAL5 evaluator')
    sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    base={'class_mapping':{'car':'car','truck':'truck'},'imgsz':640,'conf':.25,'iou':.5}
    generator={**base,'name':'Public YOLO11s','weights':str(g),'sha256':sha(g)}
    evaluator={**base,'name':'PAL5 evaluator','weights':str(e),'sha256':sha(e)}
    profile={'prelabel_pipeline':'yolo11s_pal5','prelabel_detector':generator,
             'annotation_review':{'enabled':True,'policy':str(ROOT/'configs/annotation_review_v1.json'),
                                  'annotation_detector':evaluator}}
    rt=SimpleNamespace(root=tmp_path,profile=profile,
        manifest={'class_names':['car','truck'],'weights_sha256':sha(e),'round_id':5,'inference_config':{}},
        model=SimpleNamespace(estimator_id='unused'),clc_sha='ab'*32)
    calls=[]
    def infer(info,pixels,**kw):
        calls.append(info['role'])
        return {'prediction':[{'class_name':'car','xyxy':[10,10,40,50],'conf':.9}],
                'model':{'checkpoint_sha256':info['sha256'],'name':info['name']}}
    monkeypatch.setattr(R,'run',infer)
    monkeypatch.setattr(AR,'runtime_for',lambda *args:rt)
    monkeypatch.setattr(DS,'STORE',tmp_path/'datasets')
    monkeypatch.setattr(XML,'STORE',tmp_path/'xml')
    from autocvat.services import ops_route_service as OPS
    monkeypatch.setattr(OPS,'STORE',tmp_path/'ops')
    def forbidden(*a,**kw):raise AssertionError('Do not use CLC/GT/S1 or profile prelabel in image audit')
    monkeypatch.setattr(AR,'_score_record',forbidden)
    monkeypatch.setattr(PIPE,'prelabel_and_route',forbidden)
    return rt,data,np.zeros((100,200,3),dtype=np.uint8),calls


def test_roles_use_public_generator_and_pal5_evaluator_without_source_features(roles):
    rt,data,pixels,calls=roles
    r=P.generate_and_audit(rt,data,pixels,'one')
    assert calls==['prelabel_detector','annotation_detector']
    assert r['model']['name']=='Public YOLO11s'
    assert r['assessment']['reference']['detector_name']=='PAL5 evaluator'
    assert r['assessment']['reference']['source_identity_known']
    assert r['assessment']['reference']['different_profile_checkpoint'] is False
    assert r['prediction'][0]['xyxy']==[10,10,40,50]
    assert not {'conf','confidence','pre_nms_count'} & r['prediction'][0].keys()
    assert r['decision']['boxes'][0]['p_tp'] is None
    assert r['scorer']['clc_params_sha256'] is None and r['scoring_method']=='annotation'


def test_audit_xml_requires_no_confidence_and_persists_class_report(roles):
    rt,data,_,calls=roles
    xml='<annotations><image id="0" name="one.png" width="200" height="100"><box label="truck" xtl="10" ytl="10" xbr="40" ybr="50" /></image></annotations>'
    import base64
    session=XML.create(rt.root,{'profile':'fake','job_id':'123','xml_text':xml,'scoring_method':'annotation',
                              'frames':[{'frame':0,'name':'one.png','width':200,'height':100}]})
    r=XML.process_frame(rt.root,session['session_id'],{'job_id':'123','frame':0,'name':'one.png',
                           'image_base64':base64.b64encode(data).decode()})
    assert calls==['annotation_detector']
    assert 'conf' not in r['decision']['boxes'][0] and r['decision']['boxes'][0]['suggested_action']=='relabel'
    summary=XML.summary(rt.root,session['session_id'],'123')
    truck=next(c for c in summary['class_report']['classes'] if c['class_name']=='truck')
    assert truck['n_relabel']==1 and truck['examples'][0]['frame']==0
    assert truck['suggested_labels']=={'car':1}
    assert DS.summary(rt.root,r['dataset_id'],scoring_method='clc')['class_report']['status']=='not_applicable'
    assert DS.drafts_for_apply(rt.root,r['dataset_id'],['one'],'annotation',scoring_method='reference')[0]['status']=='wrong_scoring_method'
    summary=DS.summary(rt.root,r['dataset_id'],scoring_method='annotation')
    assert summary['class_report']['n_processed']==1
    # A mode cannot be changed underneath a saved session or old snapshot.
    with pytest.raises(AR.ReviewError,match='Bộ chấm đã đổi'):
        XML.process_frame(rt.root,session['session_id'],{'job_id':'123','scoring_method':'clc'})


def test_same_generator_evaluator_and_missing_generator_do_not_fallback(roles):
    rt,data,pixels,calls=roles
    rt.profile['prelabel_detector']=copy.deepcopy(rt.profile['annotation_review']['annotation_detector'])
    assert P.status(rt)['evaluator']['status']=='incompatible'
    r=P.generate_and_audit(rt,data,pixels,'one')
    assert r['decision']['auto_blocked'] and r['decision']['allowed_routes']['Hybrid'] is False
    assert r['prediction'], 'Preserve generated boxes for inspection when scoring blocked'
    assert calls==['prelabel_detector']
    calls.clear();rt.profile['prelabel_detector']['weights']='not-found.pt'
    assert P.generate_and_audit(rt,data,pixels,'one')['decision']['auto_blocked']
    assert not calls


def test_source_confidence_does_not_change_audit_score_and_no_model_self_confirmation(roles):
    rt,data,_,_=roles
    ann={'boxes':[{'box_id':'a','class_name':'car','xyxy':[10,10,40,50]}]}
    image={'image_id':'one','width':200,'height':100}
    r=A.audit(rt,image,ann,data)
    ann['boxes'][0]['confidence']=.001
    assert A.audit(rt,image,ann,data)['score']==r['score']
    ann['source_model']={'checkpoint_sha256':rt.manifest['weights_sha256']}
    with pytest.raises(ValueError,match='trùng nhau'):A.audit(rt,image,ann,data)


def assert_labels_only(result):
    forbidden={'conf','confidence','pre_nms_count','re_nms_count','source_score'}
    def check(value):
        if isinstance(value,dict):
            assert not forbidden & value.keys()
            for key,v in value.items():
                if key not in ('config','inference_config'):check(v)
        elif isinstance(value,list):
            for v in value:check(v)
    for key in ('prediction','reference_prediction','missing_candidates','draft','annotation_original'):
        check(result.get(key))
    check(result.get('decision',{}).get('boxes',[]))


def test_pal5_audit_ignores_and_removes_source_features_without_mutating_labels(roles):
    rt,data,_,_=roles
    ann={'boxes':[{'box_id':'a','class_name':'truck','xyxy':[10,10,40,50]}]}
    image={'image_id':'one','width':200,'height':100}
    clean=A.audit(rt,image,ann,data)
    ann['boxes'][0].update(confidence='unused',conf=float('nan'),pre_nms_count=-1,re_nms_count='unused')
    original=json.dumps(ann,sort_keys=True)
    result=A.audit(rt,image,ann,data)
    assert_labels_only(result)
    assert result['score']==clean['score'] and result['correction']['estimates']==clean['correction']['estimates']
    assert result['decision']['boxes'][0]['suggested_action']=='relabel'
    assert json.dumps(ann,sort_keys=True)==original


def test_old_pal5_results_are_projected_without_overwriting_original_files(roles):
    rt,data,_,_=roles
    xml='<annotations><image id="0" name="one.png" width="200" height="100"><box label="car" xtl="10" ytl="10" xbr="40" ybr="50" /></image></annotations>'
    created=DS.create_dataset(rt.root,'fake',[('one.png',data),('annotations.xml',xml.encode())],'labels only')
    did=created['dataset']['dataset_id'];iid=created['items'][0]['image_id']
    fresh=DS.process_item(rt.root,did,iid,'annotation',scoring_method='annotation')
    assert_labels_only(fresh)
    d=DS.ds_dir(rt.root,did);path=DS._result_path(d,iid,'annotation')
    stored=json.loads(path.read_text(encoding='utf-8'))
    stored['prediction'][0].update(conf=.99,pre_nms_count=20)
    stored['decision']['boxes'][0]['conf']=.99
    path.write_text(json.dumps(stored),encoding='utf-8')
    original=(d/'annotations_original.json').read_bytes();evidence=path.read_bytes()
    view=DS.get_item(rt.root,did,iid)
    assert_labels_only(view['results']['annotation'])
    assert_labels_only({'annotation_original':view['annotation_original']})
    assert path.read_bytes()==evidence and (d/'annotations_original.json').read_bytes()==original


def test_pal5_detector_output_does_not_read_box_confidence(tmp_path,monkeypatch):
    class Array:
        def __init__(self,value):self.value=value
        def cpu(self):return self
        def tolist(self):return self.value
    boxes=SimpleNamespace(xyxy=Array([[10,10,40,50]]),cls=Array([0]))  # No conf property at all.
    calls=[]
    def predict(**kw):
        calls.append(kw)
        return [SimpleNamespace(boxes=boxes)]
    model=SimpleNamespace(names={0:'car'},predict=predict)
    monkeypatch.setattr(R,'_MODELS',{})
    info={'sha256':'fe'*32,'path':str(tmp_path/'unused.pt'),'name':'PAL5','role':'annotation_detector',
          'class_mapping':{'car':'car'},'config':{'imgsz':640,'conf':.3,'iou':.5}}
    result=R.run(info,np.zeros((100,200,3),dtype=np.uint8),loader=lambda _:model)
    assert result['prediction']==[{'class_name':'car','xyxy':[10.,10.,40.,50.]}]
    assert calls[0]['conf']==.3, 'internal detector filtering is separate from source label features'


def test_legacy_mode_retained_and_invalid_pipeline_rejected(roles):
    rt,*_=roles
    assert P.mode(rt)=='yolo11s_pal5' and P.mode(rt,'pal5_clc')=='pal5_clc'
    with pytest.raises(ValueError):P.mode(rt,'unknown')


def test_pal5_only_generates_without_clc_or_self_audit(roles,monkeypatch):
    rt,data,pixels,calls=roles
    def forbidden(*args,**kwargs):raise AssertionError('PAL5 must not self-audit its predictions')
    monkeypatch.setattr(A,'audit',forbidden)
    result=P.generate(rt,data,pixels,'one','pal5_prelabel')
    assert calls==['annotation_detector']
    assert result['outcome']=='PAL5_PRELABEL_READY' and result['score'] is None and result['correction'] is None
    assert result['stages']['scoring']['status']=='not_applicable'
    assert result['decision']['route'] is None and result['decision']['auto_blocked']
    assert result['decision']['unscored_send_allowed']
    assert result['decision']['allowed_routes']=={'Full':True,'Hybrid':True,'Manual':True}
    assert result['prediction'][0]=={'box_id':'one:pal5:0000','class_name':'car','xyxy':[10,10,40,50]}
    assert_labels_only(result)


def test_pal5_empty_or_failed_predictions_do_not_allow_sending(roles,monkeypatch):
    rt,data,pixels,_=roles
    monkeypatch.setattr(R,'run',lambda *a,**kw:{'prediction':[],'model':{'checkpoint_sha256':rt.manifest['weights_sha256']}})
    result=P.generate(rt,data,pixels,'one','pal5_prelabel')
    assert result['outcome']=='NO_DETECTION' and not result['decision']['allowed_routes']['Full']
    def crash(*a,**kw):raise RuntimeError('mock detector failure')
    monkeypatch.setattr(R,'run',crash)
    failed=P.generate(rt,data,pixels,'one','pal5_prelabel')
    assert failed['outcome']=='TECHNICAL_ERROR' and not failed['decision']['unscored_send_allowed']


def test_pal5_dataset_can_save_selected_prelabel_draft_without_scoring(roles):
    rt,data,_,calls=roles
    ds=DS.create_dataset(rt.root,'fake',[('one.png',data)],'PAL5 generated draft')
    did=ds['dataset']['dataset_id'];iid=ds['items'][0]['image_id']
    result=DS.process_item(rt.root,did,iid,'detector',scoring_method='annotation',prelabel_pipeline='pal5_prelabel')
    assert result['prelabel_pipeline']=='pal5_prelabel' and calls==['annotation_detector']
    with pytest.raises(AR.ReviewError,match='lý do'):
        DS.save_draft(rt.root,did,iid,{'source':'detector','route':'Full','result_id':result['result_id']})
    saved=DS.save_draft(rt.root,did,iid,{'source':'detector','route':'Full','result_id':result['result_id'],
                                      'override_reason':'Đã kiểm tra box PAL5; chọn áp dụng bản nháp chưa chấm.'})
    assert saved['n_sent']==1 and saved['sent_boxes'][0]['score_valid'] is False
    assert_labels_only(DS.get_item(rt.root,did,iid)['results']['detector'])


def test_pal5_widget_snapshot_requires_confirmation_before_any_send(roles,monkeypatch):
    import base64
    from autocvat.services import ops_route_service as OPS
    rt,data,_,calls=roles
    monkeypatch.setattr(OPS,'ops_policy',lambda _:{'status':'unavailable','policy':None,'errors':[]})
    result=OPS.route_live_frame(rt,{'job_id':'123','frame':2,'name':'one.png',
        'prelabel_pipeline':'pal5_prelabel','image_base64':base64.b64encode(data).decode()},repo_root=rt.root)
    snapshot=OPS.load_snapshot(rt.root,'123',result['snapshot_id'])
    assert result['prelabel_pipeline']=='pal5_prelabel' and calls==['annotation_detector']
    assert snapshot['scorer']['score_kind']=='not_scored' and snapshot['score'] is None
    assert snapshot['decision']['allowed_routes']['Full']
    assert not list((rt.root/OPS.STORE).rglob('log.jsonl')), 'generating is never consent to apply'


def test_generated_snapshots_have_class_report_and_reopen_metadata(roles,monkeypatch):
    rt,data,_,_=roles
    import base64
    from autocvat.services import ops_route_service as OPS
    monkeypatch.setattr(OPS,'ops_policy',lambda _:{'status':'unavailable','policy':None,'errors':[]})
    r=OPS.route_live_frame(rt,{'job_id':'123','frame':2,'name':'one.png',
        'image_base64':base64.b64encode(data).decode()},repo_root=rt.root)
    snap=OPS.load_snapshot(rt.root,'123',r['snapshot_id'])
    assert r['prelabel_pipeline']=='yolo11s_pal5' and r['scoring_method']=='annotation'
    assert snap['scorer']['clc_params_sha256'] is None
    report=OPS.job_summary(rt.root,'123',n_frames=4)['class_report']
    car=next(c for c in report['classes'] if c['class_name']=='car')
    assert report['n_processed']==1 and report['n_images']==4 and car['n_keep']==1
    assert report['detector_names']==['PAL5 evaluator']
