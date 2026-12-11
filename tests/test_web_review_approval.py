"""CVAT cannot receive an unreviewed or changed draft. Synthetic clients only."""
import copy
from pathlib import Path

import pytest

from autocvat.services import ace_dataset as DS, ace_review as AR, cvat_apply as C


@pytest.fixture
def web_plan(tmp_path,monkeypatch):
    d=tmp_path/'dataset';d.mkdir()
    monkeypatch.setattr(DS,'ds_dir',lambda *a:d)
    monkeypatch.setattr(DS,'_dataset',lambda *a:(d,{'images':[{'image_id':'one'}]},{}))
    draft={'image_id':'one','file_name':'one.png','status':'ok','route':'Hybrid','draft_saved':False,
           'result_id':'score-a','draft_digest':'review-a','width':200,'height':100,
           'boxes':[{'box_id':'box-a','class_name':'car','xyxy':[10,10,40,50]}]}
    monkeypatch.setattr(DS,'drafts_for_apply',lambda *a,**k:[copy.deepcopy(draft)])
    class Client:
        base='http://fake-cvat.invalid'
        writes=[]
        def get(self,path):
            if path.endswith('/data/meta'):return {'frames':[{'name':'one.png'}]}
            if 'annotations' in path:return {'version':0,'shapes':[],'tracks':[],'tags':[]}
            return {'id':1,'task_id':2,'start_frame':0,'stage':'annotation','state':'new'}
        def all_pages(self,*a):return [{'id':3,'name':'car','type':'rectangle','attributes':[]}]
        def req(self,*a,**k):self.writes.append((a,k));raise AssertionError('No CVAT write permitted in these cases')
    client=Client()
    body={'source':'annotation','scoring_method':'annotation','image_ids':['one'],
          'target':{'mode':'existing_job','job_id':1}}
    return tmp_path,draft,body,client


def test_plan_blocks_unreviewed_default_suggestion(web_plan):
    root,draft,body,client=web_plan
    p=C.plan(root,'test',body,client)
    assert not p['ready'] and p['counts']['images_blocked']==1
    assert 'chưa được người dùng duyệt' in p['items'][0]['problems'][0]
    assert not client.writes
    draft['draft_saved']=True
    assert C.plan(root,'test',body,client)['ready']


@pytest.mark.parametrize('change',['result','digest','unsave','pending','method'])
def test_same_geometry_cannot_bypass_changed_approval(web_plan,change):
    root,draft,body,client=web_plan;draft['draft_saved']=True
    p=C.plan(root,'test',body,client);assert p['ready']
    if change=='result':draft['result_id']='score-b'
    if change=='digest':draft['draft_digest']='review-b'
    if change=='unsave':draft['draft_saved']=False
    if change=='pending':draft['status']='pending_repairs'
    if change=='method':draft['status']='wrong_scoring_method'
    with pytest.raises(AR.ReviewError,match='xác nhận review đã đổi'):
        C.apply(root,'test',{'plan_id':p['plan_id'],'confirm':True},client)
    assert not client.writes


def test_empty_scope_and_missing_confirmation_cannot_write(web_plan):
    root,draft,body,client=web_plan
    with pytest.raises(AR.ReviewError,match='ít nhất một ảnh'):
        C.plan(root,'test',{**body,'image_ids':[]},client)
    draft['draft_saved']=True;p=C.plan(root,'test',body,client)
    with pytest.raises(AR.ReviewError,match='confirm=true'):
        C.apply(root,'test',{'plan_id':p['plan_id']},client)
    assert not client.writes
