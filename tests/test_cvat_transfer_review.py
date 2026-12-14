"""Better CVAT transfer UX must keep approval, identity and undo guarantees. Fakes only."""
import copy
from types import SimpleNamespace

import pytest

from test_web_review_approval import web_plan  # noqa: F401
from autocvat.services import ace_dataset as DS, cvat_apply as C


def existing_shape():
    return {'id':99,**C._shape(0,{'id':3,'attributes':[]},[10,10,40,50])}


def test_skip_existing_only_after_explicit_choice_and_never_undo_old_shapes(web_plan):
    root,draft,body,client=web_plan;draft['draft_saved']=True
    get=client.get
    def read(path):
        if 'annotations' in path:return {'version':0,'shapes':[existing_shape()],'tracks':[],'tags':[]}
        return get(path)
    client.get=read
    assert not C.plan(root,'test',body,client)['ready'],'Strict mode still blocks overlaps'
    p=C.plan(root,'test',{**body,'skip_existing':True},client)
    assert p['ready'] and p['counts']['boxes_to_send']==0 and p['counts']['boxes_already_present']==1
    assert p['items'][0]['boxes'][0]['operation']=='skip_existing'
    j=C.apply(root,'test',{'plan_id':p['plan_id'],'confirm':True},client)
    assert j['phase']=='verified' and j['counts']=={'requested':0,'verified_new':0,'already_present':1}
    assert j['created']==[] and client.writes==[]
    with pytest.raises(DS.AR.ReviewError):C.undo(root,'test',p['plan_id'],client)


@pytest.mark.parametrize('change',['different_class','different_position','rotated'])
def test_overlap_is_not_silently_skipped_if_geometry_or_class_differs(web_plan,change):
    root,draft,body,client=web_plan;draft['draft_saved']=True
    s=existing_shape()
    if change=='different_class':s['label_id']=7
    if change=='different_position':s['points']=[10.1,10,40,50]
    if change=='rotated':s['rotation']=30
    get=client.get
    client.get=lambda p:{'version':0,'shapes':[s],'tracks':[],'tags':[]} if 'annotations' in p else get(p)
    p=C.plan(root,'test',{**body,'skip_existing':True},client)
    assert not p['ready'] and p['counts']['boxes_already_present']==0
    assert client.writes==[]


def test_duplicate_names_wrong_dimensions_and_duplicate_drafts_are_blocked(web_plan):
    root,draft,body,client=web_plan;draft['draft_saved']=True
    get=client.get
    for meta in ({'frames':[{'name':'a/one.png'},{'name':'b/one.png'}]},
                 {'frames':[{'name':'one.png','width':400,'height':200}]}):
        client.get=lambda p:meta if p.endswith('/data/meta') else get(p)
        assert not C.plan(root,'test',body,client)['ready']
    client.get=get;draft['boxes'].append({**draft['boxes'][0],'box_id':'other-id'})
    p=C.plan(root,'test',body,client)
    assert not p['ready'] and 'trùng lớp' in p['items'][0]['problems'][0]
    assert client.writes==[]


def test_included_frames_are_used_and_connection_check_is_read_only(web_plan):
    root,draft,body,client=web_plan;draft['draft_saved']=True
    get=client.get;client.get=lambda p:{'frames':[{'name':'one.png'}],'included_frames':[17]} if p.endswith('/data/meta') else get(p)
    p=C.plan(root,'test',body,client)
    assert p['ready'] and p['items'][0]['frame']==17
    status=C.inspect_target(body,client)
    assert status['job_id']==1 and status['labels']==['car'] and status['job_url'].endswith('/tasks/2/jobs/1')
    assert client.writes==[]
    with pytest.raises(DS.AR.ReviewError):C.job_frames({}, {'frames':[{'name':'one.png'}],'included_frames':[0,1]})


def test_missing_candidate_ids_repeated_across_images_verify_and_undo_by_image(tmp_path,monkeypatch):
    monkeypatch.setattr(DS,'ds_dir',lambda *a:tmp_path)
    req=[{'image_id':iid,'box_id':'reference:0','shape':C._shape(frame,{'id':3,'attributes':[]},[10,10,40,50])}
         for frame,iid in enumerate(('one','two'))]
    ann={'version':1,'shapes':[{'id':100+i,**r['shape']} for i,r in enumerate(req)],'tracks':[],'tags':[]}
    class Client:
        def get(self,path):return copy.deepcopy(ann)
        def req(self,*a,**k):
            assert 'action=delete' in a[1];ann['shapes']=[]
    client=Client();plan_id='abc123';jp=C._journal_path(tmp_path,'unused',plan_id)
    j={'events':[],'phase':'pending','ann_path':'/fake/annotations','requested':req,'before_ids':[],
       'before_digest':C.digest({'shapes':[],'tracks':[],'tags':[]})}
    C.reconcile_journal(jp,j,client)
    assert j['phase']=='verified' and len(j['box_to_shape'])==2 and len(j['created'])==2
    assert C.undo(tmp_path,'unused',plan_id,client)['phase']=='undone'
    assert C.reconcile(tmp_path,'unused',plan_id,client)['phase']=='undone','Reconcile must not turn a completed undo into failure'


def test_lost_undo_response_reconciles_deletion_without_deleting_again(tmp_path,monkeypatch):
    monkeypatch.setattr(DS,'ds_dir',lambda *a:tmp_path)
    shape=existing_shape();ann={'shapes':[shape],'tracks':[],'tags':[],'version':1};writes=[]
    class Client:
        def get(self,path):return copy.deepcopy(ann)
        def req(self,*a,**k):
            writes.append(a);ann['shapes']=[];raise C.CvatUnknown('Lost response after delete')
    client=Client();jp=C._journal_path(tmp_path,'unused','undo123')
    DS._write(jp,{'events':[],'phase':'verified','created':[shape],'ann_path':'/fake/annotations'})
    assert C.undo(tmp_path,'unused','undo123',client)['phase']=='undo_unknown'
    assert C.reconcile(tmp_path,'unused','undo123',client)['phase']=='undone'
    assert len(writes)==1


def test_new_task_uses_request_api_and_reports_processing_state(tmp_path,monkeypatch):
    d=tmp_path/'dataset';(d/'images').mkdir(parents=True);(d/'images/one.png').write_bytes(b'fixture')
    DS._write(d/'annotations_original.json', {})
    original = DS._sha((d/'annotations_original.json').read_bytes())
    DS._write(d/'dataset.json',{'profile':'fake','annotation':{'original_sha256':original},'images':[{'image_id':'one','file_name':'one.png','stored':'one.png'}]})
    monkeypatch.setattr(DS,'ds_dir',lambda *a:d)
    monkeypatch.setattr(C.AR,'runtime_for',lambda *a:SimpleNamespace(manifest={'class_names':['car']}))
    calls=[];annotation={'version':0,'shapes':[],'tracks':[],'tags':[]}
    class Client:
        def req(self,method,path,**kw):
            calls.append((method,path))
            if path=='/api/tasks':return {'id':42}
            if path.endswith('/data'):return {'rq_id':'create:42'}
            for i,s in enumerate(kw['json']['shapes']):annotation['shapes'].append({'id':100+i,**s})
            return {}
        def get(self,path):
            calls.append(('GET',path))
            if path.startswith('/api/requests/'):
                n=sum(p.startswith('/api/requests/') for _,p in calls)
                return {'status':'queued' if n==1 else 'finished'}
            if path.endswith('/data/meta'):return {'frames':[{'name':'one.png'}]}
            if '/annotations' in path:return copy.deepcopy(annotation)
            raise AssertionError('Deprecated status API must not be called')
        def all_pages(self,path,params):
            return [{'id':3,'name':'car','attributes':[]}] if path=='/api/labels' else [{'id':7}]
    plan={'dataset_id':'test','target':{'mode':'new_task','task_name':'demo'},'items':[
        {'image_id':'one','file_name':'one.png','boxes':[{'box_id':'reference:0','class_name':'car','xyxy':[10,10,40,50]}]}]}
    j={'events':[],'phase':'intent'};jp=d/'journal.json'
    r=C._apply_new_task(tmp_path,plan,j,jp,Client(),lambda *_:None)
    assert r['phase']=='verified' and r['job_ids']==[7]
    assert any(p=='/api/requests/create%3A42' for _,p in calls)
    assert any(e['phase']=='processing_images' for e in r['events'])
