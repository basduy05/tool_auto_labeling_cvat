"""No-GT tests of CLC feature binding, explicit method selection, and original burden."""
import copy
import base64
import hashlib
import io
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from autocvat.services import annotation_clc as C, annotation_review as REF, ace_dataset as DS
from autocvat.services import ace_review as AR, ace_pipeline as PIPE, ops_route_service as OPS
from autocvat.services import ace_xml as XML
from autocvat.services.annotation_baseline import summarize
from m31_core.pal import lius as L, scoring as PS
from m31_core.guards import GroundTruthForbiddenError


@pytest.fixture
def env(tmp_path,monkeypatch):
    blob=io.BytesIO();Image.new('RGB',(200,100)).save(blob,'PNG');data=blob.getvalue()
    image={'image_id':'renamed','file_name':'renamed.png','width':200,'height':100,'sha256':hashlib.sha256(data).hexdigest()}
    features=[{'box_id':'source:0','class_name':'car','xyxy':[10.1234,10,40.5678,50],'conf':.9,'pre_nms_count':3},
              {'box_id':'source:1','class_name':'truck','xyxy':[100,20,140,60],'conf':.4,'pre_nms_count':1}]
    source={'schema_version':'m31.pal.prediction.v1','run_id':'fixed-s1','round_id':5,'weights_sha256':'ab'*32,
            'image_id':'original','image_sha256':image['sha256'],'image_width':200,'image_height':100,
            'pre_nms_method':'approximate_relaxed_nms','boxes':features}
    ann={'boxes':[{'box_id':'xml:'+str(i),'class_name':b['class_name'],'xyxy':list(b['xyxy']),
                   'confidence':.001,'issues':[]} for i,b in enumerate(features)]}
    classifier=L.ClassCLC(kind='logistic',source='per_class',coef=[.7,2.],intercept=-1.,mean=[0.,0.],scale=[1.,1.])
    model=L.CLCModel(feature_mode='count_conf',per_class={'car':classifier,'truck':classifier},pooled=classifier,round_id=5,classes=('car','truck'))
    rt=SimpleNamespace(root=tmp_path,manifest={'weights_sha256':'ab'*32,'round_id':5,'class_names':['car','truck']},
        model=model,clc_sha='ef'*32,record_for_hash=lambda sha:copy.deepcopy(source) if sha==image['sha256'] else None)
    monkeypatch.setattr(AR,'runtime_for',lambda *a:rt)
    monkeypatch.setattr(PIPE,'_policy',lambda rt:(OPS._manual_only_policy(),[]))
    def forbidden(*a,**k):raise AssertionError('No implicit reference detector, live detector, GT or refit allowed')
    monkeypatch.setattr(REF,'process',forbidden)
    monkeypatch.setattr(AR,'live_info',forbidden)
    calls=[]
    def score(runtime,rec,ident):
        calls.append(copy.deepcopy(rec));row=PS.score_record(runtime.model,rec)
        row['ace']={'boxes':[{**b,**s,'review_hints':[]} for b,s in zip(rec['boxes'],row['boxes'])],
                    'effort_proxy':'medium','effort_validated':False}
        values={'delete_boxes':1.25,'relabel_operations':1,'resize_operations':3,'add_boxes':2,'total_edit_units':7.25}
        return {'status':'ok','score':row,'correction':{'status':'available','estimates':values,
            'component_status':dict.fromkeys(values,'available')}}
    monkeypatch.setattr(AR,'_score_record',score)
    monkeypatch.setattr(DS,'STORE',tmp_path/'datasets')
    return rt,image,ann,source,data,calls


def test_uses_clc_of_actual_source_boxes_and_preserves_input_ids_geometry(env):
    rt,image,ann,source,data,calls=env
    ann['boxes'].reverse()
    result=C.process(rt,image,ann,data)
    expected=PS.score_record(rt.model,source)
    assert result['scorer']['score_kind']=='p_tp_clc'
    assert result['score']['quality_score']==pytest.approx(expected['quality_score'])
    assert result['score']['expected_fp']==pytest.approx(expected['expected_fp'])
    assert [b['box_id'] for b in calls[0]['boxes']]==[b['box_id'] for b in ann['boxes']]
    assert calls[0]['boxes'][0]['conf']==.4 and calls[0]['boxes'][1]['conf']==.9,'never trust annotation confidence'
    assert result['correction']['estimates']['total_edit_units']==7.25
    assert result['decision']['route_proxy']['effort_proxy']=='medium'
    assert result['decision']['route_proxy']['effort_validated'] is False
    assert result['decision']['effort_label']['metric']=='total_edit_units'
    assert result['decision']['effort_label']['total_edit_units']==7.25
    assert result['decision']['effort_label']['level']=='low', 'old CLC proxy stays technical, not the displayed level'
    assert result['feature_binding']['source']=='s1'
    assert ann['boxes'][0]['confidence']==.001


def test_xml_reopens_old_clc_result_with_effort_label(env):
    rt,_,ann,_,data,calls=env
    xml='<annotations><image id="0" name="renamed.png" width="200" height="100">'
    for b in ann['boxes']:
        x1,y1,x2,y2=b['xyxy']
        xml+=f'<box label="{b["class_name"]}" xtl="{x1}" ytl="{y1}" xbr="{x2}" ybr="{y2}" />'
    xml+='</image></annotations>'
    body={'profile':'p','job_id':'123','xml_text':xml,'filename':'mine.xml','scoring_method':'clc',
          'frames':[{'frame':0,'name':'renamed.png','width':200,'height':100}]}
    session=XML.create(rt.root,body)
    request={'job_id':'123','frame':0,'name':'renamed.png','image_base64':base64.b64encode(data).decode()}
    first=XML.process_frame(rt.root,session['session_id'],request)
    path=DS._result_path(DS.ds_dir(rt.root,first['dataset_id']),first['image_id'],'annotation')
    old=json.loads(path.read_text(encoding='utf-8'))
    old['decision']['route_proxy'].pop('effort_proxy')
    path.write_text(json.dumps(old),encoding='utf-8')
    second=XML.process_frame(rt.root,session['session_id'],request)
    assert second['decision']['route_proxy']['effort_proxy']=='medium'
    assert len(calls)==2 and second['decision']['estimates']==first['decision']['estimates']


@pytest.mark.parametrize('change',['label','geometry','duplicate','delete','add','rotation','hash','checkpoint','count'])
def test_no_clc_score_transfer_for_changed_or_invalid_annotation(env,change):
    rt,image,ann,source,data,calls=env
    if change=='label':ann['boxes'][0]['class_name']='truck'
    if change=='geometry':ann['boxes'][0]['xyxy'][0]+=1
    if change=='duplicate':ann['boxes'][1].update(class_name='car',xyxy=ann['boxes'][0]['xyxy'])
    if change=='delete':ann['boxes'].pop()
    if change=='add':ann['boxes'].append({**ann['boxes'][0],'box_id':'new'})
    if change=='rotation':ann['boxes'][0]['rotation']=15
    if change=='hash':source['image_sha256']='00'*32
    if change=='checkpoint':source['weights_sha256']='00'*32
    if change=='count':source['boxes'][0]['pre_nms_count']=None
    with pytest.raises(ValueError):C.process(rt,image,ann,data)
    assert not calls,'never call scorer/estimator on incompatible box features'


def test_only_documented_cvat_rounding_is_accepted(env):
    rt,image,ann,source,data,_=env
    ann['boxes'][0]['xyxy']=[round(x,2) for x in source['boxes'][0]['xyxy']]
    assert C.process(rt,image,ann,data)['feature_binding']['pairs'][0]['box_id']=='xml:0'
    ann['boxes'][0]['xyxy'][0]+=.02
    with pytest.raises(ValueError):C.process(rt,image,ann,data)


def test_default_dataset_method_is_clc_and_modified_annotation_stays_unscored(env):
    rt,image,ann,source,data,calls=env
    xml='<annotations><image id="0" name="renamed.png" width="200" height="100">'
    for b in ann['boxes']:
        xml+=f'<box label="{b["class_name"]}" xtl="{b["xyxy"][0]}" ytl="{b["xyxy"][1]}" xbr="{b["xyxy"][2]}" ybr="{b["xyxy"][3]}" />'
    xml+='</image></annotations>'
    d=DS.create_dataset(rt.root,'p',[('renamed.png',data),('annotations.xml',xml.encode())],'test')
    iid=d['items'][0]['image_id'];did=d['dataset']['dataset_id']
    result=DS.process_item(rt.root,did,iid,'annotation')
    assert result['scoring_method']=='clc' and result['score']['quality_score'] is not None
    assert result['before_tool']['n_scored_boxes']==2
    assert result['before_tool']['metrics']['total_edit_units']['value']==7.25
    source['boxes'][0]['xyxy'][0]+=2
    bad=DS.process_item(rt.root,did,iid,'annotation')
    assert bad['outcome']=='ANNOTATION_UNSCORED' and bad['score'] is None
    assert bad['decision']['allowed_routes']=={'Full':False,'Hybrid':False,'Manual':True}
    with pytest.raises(AR.ReviewError):DS.process_item(rt.root,did,iid,'annotation',scoring_method='automatic')


def test_unavailable_optional_reference_is_not_labeled_clc(env,monkeypatch):
    rt,_,_,_,data,_=env
    xml=b'<annotations><image id="0" name="renamed.png" width="200" height="100"><box label="car" xtl="10" ytl="10" xbr="40" ybr="50" /></image></annotations>'
    d=DS.create_dataset(rt.root,'p',[('renamed.png',data),('annotations.xml',xml)],'test')
    monkeypatch.setattr(REF,'process',lambda *a,**k:None)
    r=DS.process_item(rt.root,d['dataset']['dataset_id'],d['items'][0]['image_id'],'annotation',scoring_method='reference')
    assert r['scoring_method']=='reference' and r['score'] is None
    assert r['decision']['scorer']['score_kind']=='reference_agreement'
    assert 'đối chiếu' in r['stages']['scoring']['message']
    assert r['scorer']['clc_params_sha256'] is None


def test_no_gt_and_no_mixed_aggregate(env):
    rt,image,ann,_,data,_=env
    ann['gt_boxes']=[]
    with pytest.raises(GroundTruthForbiddenError):C.process(rt,image,ann,data)
    report=summarize([{'scoring_method':'clc'},{'scoring_method':'reference','scorer':{'score_kind':'reference_agreement'}}],2)
    assert report['quality_score'] is None and report['metrics']['total_edit_units']['value'] is None


def test_runtime_hash_lookup_is_unique_and_reads_s1_only(tmp_path):
    p=tmp_path/'predictions.jsonl'
    rows=[{'image_id':'first','image_sha256':'ab'*32},{'image_id':'second','image_sha256':'cd'*32},
          {'image_id':'duplicate','image_sha256':'cd'*32}]
    p.write_text(''.join(json.dumps(r)+'\n' for r in rows),encoding='utf-8')
    rt=AR.Runtime.__new__(AR.Runtime);rt.s1_path=p;rt._lock=threading.Lock();rt._hash_index=None
    assert rt.record_for_hash('ab'*32)['image_id']=='first'
    assert rt.record_for_hash('cd'*32) is None


def test_validated_live_extraction_is_cached_without_using_annotation_features(env,monkeypatch,tmp_path):
    rt,image,ann,source,data,calls=env
    rt.record_for_hash=lambda _:None
    rt.manifest['extensions']={'p1':{'detector_class_mapping':{'0':'car','1':'truck'}}}
    live={'status':'available','weights_path':str(tmp_path/'pal5.pt'),'variant':'all_overlaps','validation_report_sha256':'12'*32}
    monkeypatch.setattr(AR,'live_info',lambda _:live)
    passes=[]
    def run(detector,pixels,manifest):passes.append(pixels.shape);return {'fake':True}
    monkeypatch.setattr(C.LP,'run_passes',run)
    monkeypatch.setattr(C.LP,'with_counts',lambda *a:{'boxes':source['boxes'],'n_candidates':4})
    monkeypatch.setattr(C.LP,'extractor_identity',lambda *a:{'variant':'all_overlaps'})
    def loader(path,sha,mapping):assert sha==source['weights_sha256'];return object()
    cache=tmp_path/'cache/features.json'
    r=C.process(rt,image,ann,data,cache_path=cache,loader=loader)
    assert r['feature_binding']['source']=='validated_live' and len(passes)==1
    C.process(rt,image,ann,data,cache_path=cache,loader=loader)
    assert len(passes)==1
    stored=json.loads(cache.read_text());stored['extensions']['live']['validation_report_sha256']='old';cache.write_text(json.dumps(stored))
    C.process(rt,image,ann,data,cache_path=cache,loader=loader)
    assert len(passes)==2,'changing report identity must invalidate cached features'
    assert all(b['conf']!=.001 for rec in calls for b in rec['boxes'])


def test_missing_live_provenance_cannot_load_a_model_or_fallback(env,monkeypatch):
    rt,image,ann,_,data,calls=env;rt.record_for_hash=lambda _:None
    monkeypatch.setattr(AR,'live_info',lambda _: {'status':'unavailable'})
    def forbidden(*a):raise AssertionError('No detector without extractor validation')
    with pytest.raises(ValueError,match='không tự chuyển'):C.process(rt,image,ann,data,loader=forbidden)
    assert not calls
