"""Extension XML -> image-conditioned review -> saved draft -> ops log.
Fake reference detections; no CVAT writes and no real checkpoint required.
"""
import base64
import copy
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from autocvat.services import ace_dataset as DS
from autocvat.services import ace_pipeline as PIPE
from autocvat.services import ace_review as AR
from autocvat.services import ace_xml as X
from autocvat.services import ops_route_service as OPS

ROOT = Path(__file__).resolve().parents[1]
XML = '<annotations><image id="999" name="one.png" width="200" height="100"><box label="car" xtl="10" ytl="10" xbr="40" ybr="50" /></image></annotations>'


@pytest.fixture
def env(tmp_path, monkeypatch):
    rt = SimpleNamespace(root=ROOT, manifest={"class_names": ["car", "truck"], "weights_sha256": "ab" * 32, "round_id": 5,
        "inference_config": {"imgsz": 640, "conf_threshold": .3},
        "extensions": {"p1": {"detector_class_mapping": {"0": "car", "1": "truck"}}}},
        profile={"annotation_review": {"enabled": True, "policy": "configs/annotation_review_v1.json"}},
        model=SimpleNamespace(estimator_id="unused"), clc_sha="ef" * 32)
    monkeypatch.setattr(AR, "runtime_for", lambda *a: rt)
    monkeypatch.setattr(PIPE, "detector_status", lambda *a: {"status": "ok", "sha256": "ab" * 32})
    calls = []

    def reference(*a, **kw):
        calls.append(True)
        return {"stages": {"prelabel": {"status": "ok", "message": "fake"}}, "model": {"checkpoint_sha256": "ab" * 32},
                "prediction": [{"class_name": "car", "xyxy": [10, 10, 40, 50], "conf": .9}]}

    monkeypatch.setattr(PIPE, "prelabel_and_route", reference)
    monkeypatch.setattr(DS, "STORE", tmp_path / "datasets")
    monkeypatch.setattr(X, "STORE", tmp_path / "xml")
    monkeypatch.setattr(OPS, "STORE", tmp_path / "ops")
    data = io.BytesIO(); Image.new("RGB", (200, 100)).save(data, "PNG")
    b64 = base64.b64encode(data.getvalue()).decode()
    body = {"profile": "fake", "job_id": "123", "xml_text": XML, "filename": "mine.xml",'scoring_method':'reference',
            "frames": [{"frame": 7, "name": "one.png", "width": 200, "height": 100}]}
    return tmp_path, body, b64, calls


def process(env):
    root, body, b64, _ = env
    s = X.create(root, body)
    r = X.process_frame(root, s["session_id"], {"job_id": "123", "frame": 7, "name": "one.png", "image_base64": b64})
    return s, r


def test_original_xml_frame_mapping_not_xml_id_no_cvat(env):
    root, body, _, calls = env
    s, r = process(env)
    assert s["frames"][0]["frame"] == 7  # XML id=999 must not be used
    assert r["frame"] == 7 and r["source"] == "uploaded_xml"
    assert r["outcome"] == "ANNOTATION_REVIEWED" and r["decision"]["route"] == "Hybrid"
    b = r["decision"]["boxes"][0]
    assert b["class_name"] == "car" and b["xyxy"] == [10, 10, 40, 50]
    assert b["p_tp"] is None and b["box_score"] == 1 and b["conf"] is None
    assert len(calls) == 1
    assert (root / X.STORE / s["session_id"] / "original.xml").read_bytes() == body["xml_text"].encode()
    assert not list((root / OPS.STORE).rglob("log.jsonl")), "scoring does not confirm/apply"


def test_reopening_old_reference_result_updates_effort_without_rerunning_detector(env):
    root,_,b64,calls=env
    session,result=process(env)
    path=DS._result_path(DS.ds_dir(root,result['dataset_id']),result['image_id'],'annotation')
    stored=json.loads(path.read_text(encoding='utf-8'))
    stored['decision']['repair_review_version']=3
    stored['decision'].pop('effort_label')
    path.write_text(json.dumps(stored),encoding='utf-8')
    reopened=X.process_frame(root,session['session_id'],{'job_id':'123','frame':7,'name':'one.png','image_base64':b64})
    assert reopened['decision']['effort_label']['level']=='low'
    assert len(calls)==1, 'cached reference detections suffice; no extra inference or CVAT write'


def cvat_body(body):
    return {k: v for k, v in body.items() if k not in ('xml_text','filename')} | {
        'labels':[{'id':9,'name':'car'},{'id':10,'name':'truck'}],
        'annotations':{'version':0,'shapes':[{'id':90,'type':'rectangle','frame':7,'label_id':9,
            'points':[10,10,40,50],'attributes':[{'spec_id':1,'value':'untouched'}]}], 'tracks':[],'tags':[]},
        'annotation_digest':'a'*16+':100'}


def test_cvat_and_xml_annotations_share_scores_and_before_filter_effort(env):
    root,body,b64,_=env
    sx,rx=process(env)
    source=cvat_body(body)
    sc=X.create_cvat(root,source)
    frame={'job_id':'123','frame':7,'name':'one.png','image_base64':b64,'annotation_digest':source['annotation_digest']}
    rc=X.process_frame(root,sc['session_id'],frame)
    assert rc['annotation_source']=='cvat'
    assert rc['decision']['boxes']==rx['decision']['boxes']
    assert rc['decision']['estimates']==rx['decision']['estimates']
    assert rc['before_tool']==rx['before_tool']
    assert rc['before_tool']['scope']=='original_annotation_before_filter'
    assert AR._read_json(root/X.STORE/sc['session_id']/'original_annotations.json')==source['annotations']
    before=X.summary(root,sc['session_id'],'123')['before_tool']
    X.save_draft(root,sc['session_id'],{'job_id':'123','snapshot_id':rc['snapshot_id'],'route':'Manual','override_reason':'demo'})
    assert X.summary(root,sc['session_id'],'123')['before_tool']==before,'filtering must not fabricate a lower original correction burden'
    with pytest.raises(AR.ReviewError,match='đã đổi'):
        X.process_frame(root,sc['session_id'],{**frame,'annotation_digest':'b'*16+':100'})
    with pytest.raises(AR.ReviewError,match='đã có'):
        OPS.log_event(root,{'job_id':'123','snapshot_id':rc['snapshot_id'],'frame':7,'event':'intent'})
    assert not list((root/OPS.STORE).rglob('log.jsonl'))


def test_dataset_totals_keep_unprocessed_images_unknown(env):
    root,body,b64,_=env
    source=cvat_body(body)
    source['frames'].append({'frame':8,'name':'two.png','width':200,'height':100})
    s=X.create_cvat(root,source)
    initial=s['before_tool']
    assert initial['n_images']==2 and initial['n_processed']==0
    assert initial['metrics']['total_edit_units']['value'] is None
    X.process_frame(root,s['session_id'],{'job_id':'123','frame':7,'name':'one.png','image_base64':b64,
        'annotation_digest':source['annotation_digest']})
    report=X.summary(root,s['session_id'],'123')['before_tool']
    assert report['n_processed']==1 and report['n_images']==2
    total=report['metrics']['total_edit_units']
    assert total['value']==0 and total['measured_images']==1 and total['status']=='partial'
    from autocvat.services.annotation_baseline import before_tool
    assert before_tool({'stages':{'scoring':{'status':'ok'}},'decision':{'auto_blocked':True,
        'estimates':{'values':{'total_edit_units':0},'status':'partial'}}})['metrics']['total_edit_units']['value'] is None


def test_original_burden_is_two_units_for_relabel_and_resize_before_filtering(env):
    root,body,b64,_=env
    request=cvat_body(body)
    request['annotations']['shapes'][0].update(label_id=10,points=[15,10,50,50])
    s=X.create_cvat(root,request)
    r=X.process_frame(root,s['session_id'],{'job_id':'123','frame':7,'name':'one.png','image_base64':b64,
        'annotation_digest':request['annotation_digest']})
    metrics=r['before_tool']['metrics']
    assert metrics['relabel_operations']['value']==1
    assert metrics['resize_operations']['value']==1
    assert metrics['total_edit_units']['value']==2
    assert r['decision']['boxes'][0]['class_name']=='truck'
    assert r['decision']['boxes'][0]['xyxy']==[15,10,50,50]
    X.save_draft(root,s['session_id'],{'job_id':'123','snapshot_id':r['snapshot_id'],'route':'Manual','override_reason':'demo'})
    assert X.summary(root,s['session_id'],'123')['before_tool']['metrics']['total_edit_units']['value']==2


@pytest.mark.parametrize('bad', ['polygon','track','missing_label','nan','missing_digest'])
def test_cvat_adapter_refuses_unsupported_or_ambiguous_input(env,bad):
    root,body,_,_=env
    request=cvat_body(body)
    if bad=='polygon':request['annotations']['shapes'][0]['type']='polygon'
    if bad=='track':request['annotations']['tracks']=[{'id':3}]
    if bad=='missing_label':request['annotations']['shapes'][0]['label_id']=99
    if bad=='nan':request['annotations']['shapes'][0]['points'][0]=float('nan')
    if bad=='missing_digest':request.pop('annotation_digest')
    with pytest.raises(AR.ReviewError):X.create_cvat(root,request)


def test_clc_is_default_no_reference_fallback_and_mode_is_immutable(env):
    root,body,b64,calls=env
    request={k:v for k,v in body.items() if k!='scoring_method'}
    s=X.create(root,request)
    assert s['scoring_method']=='clc'
    frame={'job_id':'123','frame':7,'name':'one.png','image_base64':b64,'scoring_method':'clc'}
    r=X.process_frame(root,s['session_id'],frame)
    assert r['scoring_method']=='clc' and r['score'] is None and r['outcome']=='ANNOTATION_UNSCORED'
    assert not calls,'CLC missing features must never invoke the reference scorer'
    with pytest.raises(AR.ReviewError,match='đã đổi'):
        X.process_frame(root,s['session_id'],{**frame,'scoring_method':'reference'})
    with pytest.raises(AR.ReviewError):X.create(root,{**request,'scoring_method':'auto'})
    d,meta=X._load(root,s['session_id'],'123');meta.pop('scoring_method');AR._write_json(d/'session.json',meta)
    legacy=X.summary(root,s['session_id'],'123')
    assert legacy['requires_method_selection'] and legacy['before_tool']['n_processed']==0
    with pytest.raises(AR.ReviewError,match='Phiên cũ'):
        X.process_frame(root,s['session_id'],frame)


def test_full_hybrid_manual_drafts_restore_and_log_bind_to_exact_snapshot(env):
    root, _, b64, calls = env
    s, r = process(env)
    sid = s["session_id"]
    for route, selected in [("Full", None), ("Hybrid", [r["decision"]["boxes"][0]["box_id"]]), ("Manual", None)]:
        draft = X.save_draft(root, sid, {"job_id": "123", "snapshot_id": r["snapshot_id"], "route": route,
                            "selected_box_ids": selected, "override_reason": "demo"})
        assert draft["n_sent"] == (0 if route == "Manual" else 1)
    reopened = X.process_frame(root, sid, {"job_id": "123", "frame": 7, "name": "one.png", "image_base64": b64})
    assert len(calls) == 1 and reopened["draft"]["saved"] and reopened["draft"]["route"] == "Manual"
    row = X.summary(root, sid, "123")["frames"][0]
    assert row["processed"] and row["draft"]["n_sent"] == 0
    dr = X.save_draft(root, sid, {"job_id":"123", "snapshot_id":r["snapshot_id"], "route":"Full", "override_reason":"đã duyệt"})
    event = OPS.log_event(root, {"job_id": "123", "snapshot_id": r["snapshot_id"], "frame": 7,
                                "event": "intent", "route": "Full", "sent_box_ids": r["decision"]["draft"]["Full"],
                                "override_reason":"đã duyệt",
                                "draft_digest":dr["draft_digest"]})
    assert event["logged"]["source"] == "uploaded_xml"
    assert event["logged"]["xml_sha256"] == s["xml_sha256"]


@pytest.mark.parametrize("text", ["<bad>", "<annotations/>", '<!DOCTYPE x [<!ENTITY x "a">]><annotations/>',
    '<annotations><track id="0"/></annotations>',
    XML.replace("<box ", "<polygon "), XML.replace('</annotations>', XML[13:])])
def test_invalid_or_unsupported_xml_is_explicitly_rejected(env, text):
    root, body, _, _ = env
    with pytest.raises(AR.ReviewError):
        X.create(root, {**body, "xml_text": text})


def test_unmatched_duplicate_basename_and_dimension_mismatch_rejected(env):
    root, body, _, _ = env
    for frames in [[{"frame": 7, "name": "other.png"}],
                   [{"frame": 1, "name": "a/one.png"}, {"frame": 2, "name": "b/one.png"}],
                   [{"frame": 7, "name": "one.png", "width": 100, "height": 100}]]:
        with pytest.raises(AR.ReviewError):
            X.create(root, {**body, "frames": frames})
    s = X.create(root, {**body, "frames": [{"frame": 7, "name": "folder/one.png"}]})
    assert s["frames"][0]["name"] == "folder/one.png"


def test_wrong_job_frame_name_pixels_xml_and_snapshot_rejected(env):
    root, body, b64, _ = env
    s, r = process(env)
    sid = s["session_id"]
    valid = {"job_id": "123", "frame": 7, "name": "one.png", "image_base64": b64}
    image = io.BytesIO(); Image.new("RGB", (200, 100), "red").save(image, "PNG")
    for change in [{"job_id": "321"}, {"frame": 999}, {"name": "other.png"},
                   {"image_base64": base64.b64encode(image.getvalue()).decode()}]:
        with pytest.raises(AR.ReviewError): X.process_frame(root, sid, {**valid, **change})
    other = X.create(root, copy.deepcopy(body))
    with pytest.raises(AR.ReviewError):
        X.save_draft(root, other["session_id"], {"job_id": "123", "snapshot_id": r["snapshot_id"], "route": "Full"})
    (root / X.STORE / sid / "original.xml").write_text(XML + " ", encoding="utf-8")
    with pytest.raises(AR.ReviewError): X.summary(root, sid, "123")


def test_hybrid_empty_and_override_without_reason_rejected(env):
    root, _, _, _ = env
    s, r = process(env)
    for change in [{"route": "Hybrid", "selected_box_ids": []}, {"route": "Manual"}]:
        with pytest.raises(AR.ReviewError):
            X.save_draft(root, s["session_id"], {"job_id": "123", "snapshot_id": r["snapshot_id"], **change})


def test_scoring_failure_keeps_original_and_blocks_send(env, monkeypatch):
    root, body, b64, _ = env
    monkeypatch.setattr(PIPE, "prelabel_and_route", lambda *a, **k: {"stages": {"prelabel": {"status": "failed", "message": "fake failure"}}})
    monkeypatch.setattr(PIPE, "_policy", lambda rt: (OPS._manual_only_policy(), []))
    s, r = process(env)
    assert r["outcome"] == "ANNOTATION_UNSCORED" and r["decision"]["route"] is None
    assert r["decision"]["boxes"][0]["xyxy"] == [10, 10, 40, 50]
    with pytest.raises(AR.ReviewError):
        X.save_draft(root, s["session_id"], {"job_id": "123", "snapshot_id": r["snapshot_id"], "route": "Full"})
    with pytest.raises(AR.ReviewError):
        OPS.log_event(root, {"job_id": "123", "snapshot_id": r["snapshot_id"], "frame": 7, "route": "Full", "event": "intent"})


def test_http_xml_upload_process_draft_and_resume(env):
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import FileResponse
    from fastapi.testclient import TestClient
    from starlette.concurrency import run_in_threadpool
    from autocvat.api.routes import ace_app
    root, body, b64, _ = env
    app = FastAPI()
    ace_app.bind(SimpleNamespace(ROOT=root, app=app, Request=Request, HTTPException=HTTPException,
                                 FileResponse=FileResponse, run_in_threadpool=run_in_threadpool))
    with TestClient(app) as client:
        cvat=cvat_body(body)
        cs=client.post('/m31/ace/review/cvat',json=cvat)
        assert cs.status_code==200 and cs.json()['annotation_source']=='cvat'
        cr=client.post('/m31/ace/xml/'+cs.json()['session_id']+'/frame',json={
            'job_id':'123','frame':7,'name':'one.png','image_base64':b64,'annotation_digest':cvat['annotation_digest']})
        assert cr.status_code==200 and cr.json()['before_tool']['metrics']['total_edit_units']['value']==0
        s = client.post('/m31/ace/xml', json=body)
        assert s.status_code == 200
        sid = s.json()['session_id']
        r = client.post(f'/m31/ace/xml/{sid}/frame', json={
            'job_id':'123', 'frame':7, 'name':'one.png', 'image_base64':b64})
        assert r.status_code == 200 and r.json()['outcome'] == 'ANNOTATION_REVIEWED'
        dr = client.put(f'/m31/ace/xml/{sid}/draft', json={
            'job_id':'123', 'snapshot_id':r.json()['snapshot_id'], 'route':'Manual', 'override_reason':'demo'})
        assert dr.status_code == 200 and dr.json()['n_sent'] == 0
        reopened = client.get(f'/m31/ace/xml/{sid}', params={'job_id':'123'})
        assert reopened.status_code == 200 and reopened.json()['frames'][0]['draft']['saved']
        assert client.get(f'/m31/ace/xml/{sid}', params={'job_id':'321'}).status_code == 409
        assert client.post('/m31/ace/xml', json={**body,'xml_text':'broken'}).status_code == 400


@pytest.mark.parametrize('change,action', [('label="truck"','relabel'), ('xtl="15"','resize')])
def test_repairable_boxes_require_review_then_use_edits_not_original(env, change, action):
    root, body, _, _ = env
    if action=='relabel': body['xml_text']=XML.replace('label="car"',change)
    else: body['xml_text']=XML.replace('xtl="10"',change).replace('xbr="40"','xbr="50"')
    s,r=process(env);b=r['decision']['boxes'][0];sid=s['session_id']
    assert r['decision']['route']=='Hybrid' and b['suggested_action']==action
    request={'job_id':'123','snapshot_id':r['snapshot_id'],'route':'Hybrid','selected_box_ids':[b['box_id']]}
    dr=X.save_draft(root,sid,request)
    assert dr['pending_edit_box_ids']==[b['box_id']]
    assert DS.drafts_for_apply(root,r['dataset_id'],[r['image_id']],'annotation')[0]['status']=='pending_repairs'
    event={'job_id':'123','frame':7,'snapshot_id':r['snapshot_id'],'route':'Hybrid','event':'intent',
           'selected_box_ids':[b['box_id']],'sent_box_ids':[b['box_id']],'draft_digest':dr['draft_digest']}
    with pytest.raises(AR.ReviewError,match='duyệt'):OPS.log_event(root,event)
    dr=X.save_draft(root,sid,{**request,'edits':{b['box_id']:b['suggested_edit']}})
    assert not dr['pending_edit_box_ids']
    actual=dr['sent_boxes'][0]
    assert actual['class_name']=='car' and actual['xyxy']==[10,10,40,50]
    assert not actual['score_valid'] and actual['score_before_edit']==b['box_score']
    OPS.log_event(root,{**event,'draft_digest':dr['draft_digest']})
    with pytest.raises(AR.ReviewError,match='đã đổi'):OPS.log_event(root,event)
    reopened=DS.get_item(root,r['dataset_id'],r['image_id'])
    assert reopened['annotation_original']['boxes'][0]['class_name']==('truck' if action=='relabel' else 'car')
    assert (root/X.STORE/sid/'original.xml').read_text(encoding='utf-8')==body['xml_text']


def test_keep_original_needs_reason_and_missing_candidates_are_explicit(env,monkeypatch):
    root,body,_,_=env;body['xml_text']=XML.replace('label="car"','label="truck"')
    s,r=process(env);b=r['decision']['boxes'][0]
    request={'job_id':'123','snapshot_id':r['snapshot_id'],'route':'Hybrid','reviewed_original_ids':[b['box_id']]}
    with pytest.raises(AR.ReviewError):X.save_draft(root,s['session_id'],request)
    dr=X.save_draft(root,s['session_id'],{**request,'override_reason':'đã kiểm tra model đề xuất sai'})
    assert not dr['pending_edit_box_ids'] and dr['sent_boxes'][0]['class_name']=='truck'
    body['xml_text']=XML
    monkeypatch.setattr(PIPE,'prelabel_and_route',lambda *a,**k:{'stages':{'prelabel':{'status':'ok'}},'model':{},
        'prediction':[{'class_name':'car','xyxy':[10,10,40,50],'conf':.9},{'class_name':'truck','xyxy':[100,20,130,60],'conf':.8}]})
    s,r=process(env);c=r['missing_candidates'][0]
    request={'job_id':'123','snapshot_id':r['snapshot_id'],'route':'Hybrid','added_candidate_ids':[c['candidate_id']]}
    dr=X.save_draft(root,s['session_id'],request)
    assert dr['n_sent']==2 and dr['n_added']==1 and dr['n_not_sent']==0
    assert dr['sent_boxes'][-1]['xyxy']==c['xyxy'] and not dr['sent_boxes'][-1]['score_valid']
    with pytest.raises(AR.ReviewError):X.save_draft(root,s['session_id'],{**request,'added_candidate_ids':['fake']})


def test_candidate_only_draft_and_log_require_a_saved_valid_approval(env,monkeypatch):
    root,body,_,_=env
    monkeypatch.setattr(PIPE,'prelabel_and_route',lambda *a,**k:{'stages':{'prelabel':{'status':'ok'}},'model':{},
        'prediction':[{'class_name':'car','xyxy':[10,10,40,50],'conf':.9},{'class_name':'truck','xyxy':[100,20,130,60],'conf':.8}]})
    s,r=process(env);c=r['missing_candidates'][0]
    base={'job_id':'123','snapshot_id':r['snapshot_id'],'route':'Hybrid','selected_box_ids':[],
          'override_reason':'Reviewed missing region'}
    with pytest.raises(AR.ReviewError):X.save_draft(root,s['session_id'],base)
    with pytest.raises(AR.ReviewError):X.save_draft(root,s['session_id'],{**base,'added_candidate_ids':['fake']})
    dr=X.save_draft(root,s['session_id'],{**base,'added_candidate_ids':[c['candidate_id']]})
    assert dr['n_sent']==dr['n_added']==1 and not dr['selected_box_ids']
    assert dr['sent_boxes'][0]['xyxy']==c['xyxy']
    event={**base,'frame':7,'event':'intent','sent_box_ids':[],'draft_digest':dr['draft_digest']}
    with pytest.raises(AR.ReviewError):OPS.log_event(root,{**event,'draft_digest':'wrong'})
    assert OPS.log_event(root,event)['ok']
    assert DS.get_item(root,r['dataset_id'],r['image_id'])['results']['annotation']['draft']['n_added']==1
