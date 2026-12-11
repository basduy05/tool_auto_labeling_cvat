"""Local legacy tokens and CVAT Online PATs. Fake HTTP only; no live credentials or CVAT writes."""
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from starlette.concurrency import run_in_threadpool

from autocvat.services import cvat_apply as C, ace_review as AR
from autocvat.api.routes import ace_app
from test_web_review_approval import web_plan  # noqa: F401


class Response:
    def __init__(self, status=200, data=None):
        self.status_code=status;self.data=data
        self.text=json.dumps(data) if data is not None else ''
    def json(self):
        if self.data == 'HTML':raise ValueError('not JSON')
        return self.data


class AuthHTTP:
    def __init__(self, scheme='Bearer', status=200, read_only=False):
        self.scheme=scheme;self.status=status;self.read_only=read_only;self.calls=[]
    def request(self, method, url, headers, timeout, **kwargs):
        self.calls.append((method,url,dict(headers),kwargs))
        if headers['Authorization'] != self.scheme+' private-value':return Response(401,{'detail':'Invalid token.'})
        if self.status != 200:return Response(self.status,{'detail':'fake rejection'})
        if url.endswith('/api/users/self'):return Response(data={'id':7,'username':'demo-user'})
        if url.endswith('/api/auth/access_tokens/self'):
            return Response(data={'read_only':self.read_only,'value':'MUST_NOT_LEAK'})
        if method=='POST':return Response(201,{'id':50})
        return Response(data={'id':21,'name':'demo-project'})


@pytest.mark.parametrize('url,scheme', [('http://localhost:8080','Token'),('https://app.cvat.ai','Bearer')])
def test_auto_uses_correct_local_online_scheme_without_exposing_credentials(url,scheme):
    http=AuthHTTP(scheme)
    client=C.Client(url,'private-value',http=http,auth_type='auto')
    out=C.connect({'target':{'mode':'new_task'}},client)
    assert out['username']=='demo-user' and out['auth_scheme']==scheme
    assert http.calls[0][2]['Authorization']==scheme+' private-value'
    assert all(m=='GET' for m,*_ in http.calls)
    assert 'private-value' not in json.dumps(out) and 'MUST_NOT_LEAK' not in json.dumps(out)


def test_auto_only_retries_get_and_resolves_before_first_write():
    http=AuthHTTP('Bearer');client=C.Client('http://localhost:8080','private-value',http=http,auth_type='auto')
    assert client.req('POST','/api/tasks',write=True,json={'name':'demo'})['id']==50
    assert [m for m,*_ in http.calls]==['GET','GET','POST']
    assert [h['Authorization'].split()[0] for _,_,h,_ in http.calls]==['Token','Bearer','Bearer']


@pytest.mark.parametrize('token,auth_type', [('Bearer private-value','auto'),('Bearer private-value','token'),('private-value','bearer')])
def test_bearer_prefix_is_not_wrapped_in_legacy_token(token,auth_type):
    http=AuthHTTP();c=C.Client('https://custom-cvat.example',token,http=http,auth_type=auth_type)
    assert c.connection()['auth_scheme']=='Bearer'
    assert http.calls[0][2]['Authorization']=='Bearer private-value'


def test_bad_token_and_forbidden_do_not_trigger_any_write_or_unsafe_retry():
    for scheme,status in [('Neither',200),('Token',403)]:
        http=AuthHTTP(scheme,status=status);c=C.Client('http://localhost:8080','private-value',http=http,auth_type='auto')
        with pytest.raises(AR.ReviewError) as exc:c.req('POST','/api/tasks',write=True,json={})
        assert exc.value.status in (401,403)
        assert all(m=='GET' for m,*_ in http.calls)
        assert len(http.calls)==(2 if status==200 else 1)
        assert 'private-value' not in str(exc.value)


def test_write_is_not_replayed_after_401_or_timeout():
    for failure in ('401','timeout'):
        http=AuthHTTP('Bearer');request=http.request
        def call(method,*args,**kwargs):
            if method!='POST':return request(method,*args,**kwargs)
            http.calls.append((method,args[0],dict(kwargs['headers']),{}))
            if failure=='timeout':raise TimeoutError('do not leak private-value')
            return Response(401,{'detail':'private-value'})
        http.request=call;c=C.Client('https://app.cvat.ai','private-value',http=http,auth_type='auto')
        with pytest.raises((C.CvatRejected,C.CvatUnknown)) as exc:c.req('POST','/api/tasks',write=True,json={})
        assert sum(m=='POST' for m,*_ in http.calls)==1
        assert 'private-value' not in str(exc.value)


def test_read_only_pat_blocks_new_task_plan_before_creation(web_plan):
    root,draft,body,_=web_plan;draft['draft_saved']=True
    http=AuthHTTP(read_only=True);c=C.Client('https://app.cvat.ai','private-value',http=http,auth_type='auto')
    with pytest.raises(AR.ReviewError) as exc:C.plan(root,'test',{**body,'target':{'mode':'new_task'}},c)
    assert exc.value.code=='CVAT_READ_ONLY_TOKEN'
    assert all(m=='GET' for m,*_ in http.calls)


def test_invalid_token_cannot_pass_new_task_plan(web_plan):
    root,draft,body,_=web_plan;draft['draft_saved']=True
    http=AuthHTTP('Neither');c=C.Client('https://app.cvat.ai','private-value',http=http,auth_type='auto')
    with pytest.raises(AR.ReviewError) as exc:C.plan(root,'test',{**body,'target':{'mode':'new_task'}},c)
    assert exc.value.status==401 and all(m=='GET' for m,*_ in http.calls)
    assert not list((root/'dataset').glob('cvat/plan_*.json'))


def test_organization_sent_to_cvat_and_cannot_change_after_plan(web_plan,monkeypatch):
    root,draft,body,_=web_plan;draft['draft_saved']=True
    dataset=C.DS._dataset
    monkeypatch.setattr(C.DS,'_dataset',lambda *a:(dataset(*a)[0],{**dataset(*a)[1],'profile':'fake'},{}))
    monkeypatch.setattr(C.AR,'runtime_for',lambda *a:SimpleNamespace(manifest={'class_names':['car']}))
    http=AuthHTTP();c=C.Client('https://app.cvat.ai','private-value',http=http,auth_type='auto',organization='team-a')
    p=C.plan(root,'test',{**body,'target':{'mode':'new_task','task_name':'demo'}},c)
    assert p['ready'] and p['organization']=='team-a' and p['connection']['username']=='demo-user'
    assert all(h['X-Organization']=='team-a' for _,_,h,_ in http.calls)
    assert 'private-value' not in json.dumps(p) and 'MUST_NOT_LEAK' not in json.dumps(p)
    other=C.Client('https://app.cvat.ai','private-value',http=http,organization='team-b')
    with pytest.raises(AR.ReviewError) as exc:C.apply(root,'test',{'plan_id':p['plan_id'],'confirm':True},other)
    assert exc.value.code=='CVAT_ORG_CHANGED'
    monkeypatch.setattr(c,'connection',lambda **kw:{**p['connection'],'user_id':8})
    with pytest.raises(AR.ReviewError) as exc:C.apply(root,'test',{'plan_id':p['plan_id'],'confirm':True},c)
    assert exc.value.code=='CVAT_ACCOUNT_CHANGED'
    assert all(m=='GET' for m,*_ in http.calls)


def test_reverse_proxy_prefix_supported_and_error_body_redacted():
    http=AuthHTTP('Token');c=C.Client('https://custom.example/cvat/','private-value',http=http)
    assert c.connection()['username']=='demo-user'
    assert http.calls[0][1]=='https://custom.example/cvat/api/users/self'
    http.request=lambda *a,**k:Response(400,{'detail':'rejected private-value'})
    with pytest.raises(C.CvatRejected) as exc:c.req('POST','/api/tasks',write=True,json={})
    assert 'private-value' not in str(exc.value)


def test_reconcile_and_undo_refuse_a_different_server_before_reading_remote(tmp_path,monkeypatch):
    monkeypatch.setattr(C.DS,'ds_dir',lambda *a:tmp_path)
    jp=C._journal_path(tmp_path,'test','oldplan')
    C.DS._write(jp,{'phase':'verified','cvat_url':'https://app.cvat.ai','organization':'team-a','created':[{'id':1}]})
    http=AuthHTTP('Token');c=C.Client('http://localhost:8080','private-value',http=http,organization='team-a')
    for fn in (C.reconcile,C.undo):
        with pytest.raises(AR.ReviewError) as exc:fn(tmp_path,'test','oldplan',c)
        assert exc.value.code=='CVAT_URL_CHANGED'
    assert http.calls==[]


@pytest.mark.parametrize('url', ['cvat.local','https://user:pw@app.cvat.ai','https://app.cvat.ai/api',
                               'https://app.cvat.ai/tasks/1/jobs/2','https://app.cvat.ai?token=x','https://app.cvat.ai:bad'])
def test_wrong_server_urls_rejected_without_network(url):
    with pytest.raises(AR.ReviewError) as exc:C.Client(url,'private-value')
    assert exc.value.code=='CVAT_BAD_URL'


def test_html_login_page_is_not_a_successful_connection():
    http=AuthHTTP();http.request=lambda *a,**k:Response(data='HTML')
    with pytest.raises(AR.ReviewError) as exc:C.Client('https://app.cvat.ai','private-value',http=http).connection()
    assert exc.value.code=='CVAT_BAD_RESPONSE'


def test_connection_route_accepts_auth_type_and_returns_structured_errors(tmp_path,monkeypatch):
    app=FastAPI();ace_app.bind(SimpleNamespace(app=app,ROOT=tmp_path,Request=Request,HTTPException=HTTPException,run_in_threadpool=run_in_threadpool))
    actual=C.Client;http=AuthHTTP()
    monkeypatch.setattr(C,'Client',lambda *a,**kw:actual(*a,http=http,**kw))
    with TestClient(app) as api:
        headers={'X-CVAT-Token':'private-value','X-CVAT-Auth-Type':'auto'}
        r=api.post('/m31/ace/cvat/connect',json={'cvat_url':'https://app.cvat.ai','target':{'mode':'new_task'}},headers=headers)
        assert r.status_code==200 and r.json()['auth_scheme']=='Bearer'
        r=api.post('/m31/ace/cvat/connect',json={'cvat_url':'not-a-url'},headers=headers)
        assert r.status_code==400 and r.json()['detail']['error_code']=='CVAT_BAD_URL'
        http.scheme='Neither'
        r=api.post('/m31/ace/cvat/connect',json={'cvat_url':'https://app.cvat.ai'},headers=headers)
        assert r.status_code==401 and 'private-value' not in r.text
