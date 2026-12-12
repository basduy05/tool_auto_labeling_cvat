"""Web/extension parity: read-only CVAT input, isolated pipelines, real export rules.

All inference and CVAT access are synthetic; no remote service is contacted.
"""
import copy
import json
import xml.etree.ElementTree as ET

import pytest

from test_prelabel_roles import roles  # noqa: F401 (pytest fixture)
from autocvat.services import ace_dataset as DS, ace_review as AR
from autocvat.services import ace_web_cvat as IMPORT, ace_web_export as EXPORT
from autocvat.services import ace_pipeline as PIPE


class ReadClient:
    base = 'http://fake-cvat.invalid'

    def __init__(self, data):
        self.data = data
        self.calls = []
        self.annotation = {'version':0,'shapes':[{'id':8,'frame':7,'type':'rectangle','label_id':3,
            'points':[10,10,40,50],'rotation':0,'attributes':[]}],'tracks':[],'tags':[]}
        self.meta = {'frames':[{'name':'folder/one.png','width':200,'height':100}],'deleted_frames':[]}

    def get(self, path):
        self.calls.append(('GET',path))
        if path.endswith('annotations/'):
            return copy.deepcopy(self.annotation)
        if path.endswith('/data/meta'):
            return copy.deepcopy(self.meta)
        return {'id':42,'task_id':1,'start_frame':7}

    def all_pages(self, path, params):
        self.calls.append(('GET',path))
        return [{'id':3,'name':'car'}]

    def req(self, method, path, **kw):
        assert method == 'GET', 'No CVAT write allowed'
        assert kw['params']['quality'] == 'original'
        assert kw['params']['number'] == 7
        self.calls.append((method,path))
        return self.data


def test_cvat_snapshot_reads_original_pixels_and_never_writes_or_stores_token(roles):
    rt,data,_,_=roles
    client=ReadClient(data)
    r=IMPORT.create(rt.root,{'profile':'fake','job_id':42},client)
    iid=r['items'][0]['image_id']
    item=DS.get_item(rt.root,r['dataset']['dataset_id'],iid)
    assert item['annotation_original']['boxes'][0]['xyxy']==[10,10,40,50]
    assert item['annotation_original']['boxes'][0]['confidence'] is None
    assert item['results']=={}
    assert all(m=='GET' for m,_ in client.calls)
    stored=(DS.ds_dir(rt.root,r['dataset']['dataset_id'])/'cvat_source.json').read_text(encoding='utf-8')
    assert 'Authorization' not in stored and 'token' not in stored.lower()
    assert json.loads(stored)['annotations']['shapes'][0]['id']==8


def test_cvat_images_with_uploaded_xml_scores_uploaded_class_not_cvat_class(roles):
    rt,data,_,_=roles
    xml='<annotations><image name="one.png" width="200" height="100"><box label="truck" xtl="10" ytl="10" xbr="40" ybr="50"/></image></annotations>'
    r=IMPORT.create(rt.root,{'profile':'fake','job_id':42,'xml_text':xml},ReadClient(data))
    ds=r['dataset']['dataset_id'];iid=r['items'][0]['image_id']
    result=DS.process_item(rt.root,ds,iid,'annotation',scoring_method='annotation')
    assert result['decision']['boxes'][0]['class_name']=='truck'
    assert result['decision']['boxes'][0]['suggested_action']=='relabel'
    assert result['decision']['boxes'][0]['suggested_edit']['class_name']=='car'


@pytest.mark.parametrize('change,code', [('track','CVAT_TRACKS'),('polygon','CVAT_SHAPES'),('duplicate','CVAT_DUPLICATE_NAMES')])
def test_cvat_unsupported_or_ambiguous_inputs_fail_before_download(roles,change,code):
    rt,data,_,_=roles;client=ReadClient(data)
    if change=='track':client.annotation['tracks']=[{'id':1}]
    if change=='polygon':client.annotation['shapes'][0]['type']='polygon'
    if change=='duplicate':client.meta['frames']*=2
    with pytest.raises(AR.ReviewError) as err:
        IMPORT.create(rt.root,{'profile':'fake','job_id':42},client)
    assert err.value.code==code
    assert not any(p.endswith('/data') for _,p in client.calls)


def test_cvat_detects_annotation_change_during_download(roles):
    rt,data,_,_=roles;client=ReadClient(data)
    get=client.get;read_count=0
    def moving(path):
        nonlocal read_count
        r=get(path)
        if path.endswith('annotations/'):
            read_count+=1
            if read_count>1:r['shapes'][0]['points'][0]+=1
        return r
    client.get=moving
    with pytest.raises(AR.ReviewError,match='Snapshot|snapshot'):
        IMPORT.create(rt.root,{'profile':'fake','job_id':42},client)
    assert DS.list_datasets(rt.root)==[]


def test_two_detector_pipelines_are_explicit_and_do_not_mutate_profile(roles,monkeypatch):
    rt,data,_,calls=roles
    created=DS.create_dataset(rt.root,'fake',[('one.png',data)])
    ds=created['dataset']['dataset_id'];iid=created['items'][0]['image_id']
    original=copy.deepcopy(rt.profile)
    r=DS.process_item(rt.root,ds,iid,'detector',scoring_method='annotation',prelabel_pipeline='yolo11s_pal5')
    assert calls==['prelabel_detector','annotation_detector']
    assert r['prelabel_pipeline']=='yolo11s_pal5'
    expected=copy.deepcopy(r);expected['scoring_method']='clc'
    monkeypatch.setattr(PIPE,'prelabel_and_route',lambda *a,**kw:copy.deepcopy(expected))
    legacy=DS.process_item(rt.root,ds,iid,'detector',scoring_method='clc',prelabel_pipeline='pal5_clc')
    assert legacy['prelabel_pipeline']=='pal5_clc'
    assert rt.profile==original
    assert DS.summary(rt.root,ds,prelabel_pipeline='yolo11s_pal5')['items'][0]['sources']=={}
    assert DS.drafts_for_apply(rt.root,ds,[iid],'detector',prelabel_pipeline='yolo11s_pal5')[0]['status']=='wrong_scoring_method'
    with pytest.raises(AR.ReviewError) as err:
        DS.process_item(rt.root,ds,iid,'detector',prelabel_pipeline='invented')
    assert err.value.code=='DS_BAD_PIPELINE'


def test_summary_and_exports_preserve_original_and_require_saved_drafts(roles):
    rt,data,_,_=roles
    created=IMPORT.create(rt.root,{'profile':'fake','job_id':42},ReadClient(data))
    ds=created['dataset']['dataset_id'];iid=created['items'][0]['image_id']
    original=(DS.ds_dir(rt.root,ds)/'annotations_original.json').read_bytes()
    _,_,xml=EXPORT.export(rt.root,ds,part='original')
    assert ET.fromstring(xml).find('image/box').get('label')=='car'
    with pytest.raises(AR.ReviewError) as err:EXPORT.export(rt.root,ds,part='draft')
    assert err.value.code=='DS_EXPORT_EMPTY'
    r=DS.process_item(rt.root,ds,iid,'annotation',scoring_method='annotation')
    summary=DS.summary(rt.root,ds,scoring_method='annotation')
    src=summary['items'][0]['sources']['annotation']
    assert src['before_tool']['metrics']['total_edit_units']['value']==0
    assert src['effort_label']['level']=='low'
    assert summary['before_tool']['metrics']['total_edit_units']['status']=='available'
    DS.save_draft(rt.root,ds,iid,{'source':'annotation','result_id':r['result_id'],
        'route':'Manual','override_reason':'Synthetic review'})
    _,_,draft_xml=EXPORT.export(rt.root,ds,part='draft')
    assert len(ET.fromstring(draft_xml).findall('image'))==1
    assert len(ET.fromstring(draft_xml).findall('image/box'))==0
    _,_,scores=EXPORT.export(rt.root,ds,part='scores')
    assert json.loads(scores)['scoring_method']=='annotation'
    with pytest.raises(AR.ReviewError):EXPORT.export(rt.root,ds,part='scores',scoring_method='clc')
    assert (DS.ds_dir(rt.root,ds)/'annotations_original.json').read_bytes()==original


def test_pending_intake_is_private_until_continued_and_cancellation_cannot_remove_published_data(roles, monkeypatch):
    runtime, image, _, _ = roles
    monkeypatch.setattr(DS, "INTAKE_STORE", runtime.root / "intake")
    xml = b'<annotations><image name="one.png"/></annotations>'
    files = [("one.png", image), ("labels.xml", xml)]

    token = DS.intake_owner.set("user:creator")
    try:
        first = DS.create_dataset(runtime.root, "fake", files, "To cancel", owner="user:creator", pending_intake=True)
        second = DS.create_dataset(runtime.root, "fake", files, "To publish", owner="user:creator", pending_intake=True)
        cancel_id = first["dataset"]["dataset_id"]
        publish_id = second["dataset"]["dataset_id"]
        assert DS.input_details(runtime.root, cancel_id, owner="user:creator")["can_edit"]
        assert DS.list_datasets(runtime.root, owner="user:creator") == []
    finally:
        DS.intake_owner.reset(token)

    with pytest.raises(AR.ReviewError) as denied:
        DS.summary(runtime.root, cancel_id)
    assert denied.value.status == 404
    with pytest.raises(AR.ReviewError):
        DS.cancel_intake(runtime.root, cancel_id, "user:someone-else")
    DS.cancel_intake(runtime.root, cancel_id, "user:creator")
    assert not (DS.INTAKE_STORE / cancel_id).exists()

    DS.finish_intake(runtime.root, publish_id, "user:creator")
    DS.finish_intake(runtime.root, publish_id, "user:creator")
    assert DS.summary(runtime.root, publish_id)["n_images"] == 1
    with pytest.raises(AR.ReviewError):
        DS.cancel_intake(runtime.root, publish_id, "user:creator")
    assert DS.input_annotation(runtime.root, publish_id, 0) == ("labels.xml", xml)
