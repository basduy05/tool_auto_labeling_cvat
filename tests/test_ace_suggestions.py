"""Accepting PAL5 suggestions is explicit, snapshot-bound and changes drafts only."""
import io
from zipfile import ZipFile

from PIL import Image
import pytest

from test_prelabel_roles import roles  # noqa: F401
from autocvat.services import ace_dataset as DS, ace_suggestions as S, annotation_reference as R


@pytest.fixture
def suggested(roles,monkeypatch):
    rt,data,_,_=roles
    refs=[{'class_name':'car','xyxy':xy,'conf':.9} for xy in
          ([10,10,40,50],[70,10,90,40],[130,10,170,40],[170,55,195,90])]
    calls=[]
    def infer(info,*a,**kw):
        calls.append(info['role'])
        return {'prediction':refs,'model':{'checkpoint_sha256':info['sha256'],'name':info['name']}}
    monkeypatch.setattr(R,'run',infer)
    boxes='<box label="car" xtl="10" ytl="10" xbr="40" ybr="50"/>'
    boxes+='<box label="truck" xtl="70" ytl="10" xbr="90" ybr="40"/>'
    boxes+='<box label="car" xtl="120" ytl="10" xbr="160" ybr="40"/>'
    boxes+='<box label="car" xtl="10" ytl="10" xbr="40" ybr="50"/>'
    xml=('<annotations>'+''.join(f'<image name="{n}.png" width="200" height="100">{boxes}</image>' for n in ('one','two'))+'</annotations>').encode()
    pixels=io.BytesIO();Image.new('RGB',(200,100),(50,60,70)).save(pixels,'PNG')
    created=DS.create_dataset(rt.root,'fake',[('one.png',data),('two.png',pixels.getvalue()),('a.xml',xml)])
    did=created['dataset']['dataset_id']
    for iid in ('one','two'):DS.process_item(rt.root,did,iid,'annotation',scoring_method='annotation')
    body={'source':'annotation','scoring_method':'annotation','image_ids':['one','two']}
    return rt.root,did,body,calls


def test_preview_then_approve_keeps_repairs_drops_duplicates_and_adds_without_touching_original(suggested):
    root,did,body,calls=suggested
    directory=DS.ds_dir(root,did);before=(directory/'annotations_original.json').read_bytes()
    p=S.create_plan(root,did,body)
    assert p['ready_images']==2 and p['blocked_images']==0
    assert p['counts']=={'original':8,'keep':2,'edit_boxes':4,'relabel':2,'resize':2,'exclude':2,'add':2,'sent':8}
    assert not (directory/'drafts').exists(),'Preview never approves drafts'
    for row in p['items']:
        assert row['body']['route']=='Hybrid' and len(row['boxes'])==4
    with pytest.raises(DS.AR.ReviewError) as error:S.approve(root,did,{'plan_id':p['plan_id']})
    assert error.value.code=='SUGGESTIONS_CONFIRM'
    done=S.approve(root,did,{'plan_id':p['plan_id'],'confirm':True})
    assert done['saved']==2 and done['CVAT_writes']==0
    for iid in ('one','two'):
        r=DS.get_item(root,did,iid)['results']['annotation']
        assert r['draft']['saved'] and r['draft']['n_sent']==4
        assert not r['draft']['pending_edit_box_ids']
        assert sum(b.get('added',False) for b in r['draft']['sent_boxes'])==1
        assert sum(b.get('edited',False) for b in r['draft']['sent_boxes'])==2
    assert (directory/'annotations_original.json').read_bytes()==before
    assert len(calls)==2,'Approving never runs inference'
    with pytest.raises(DS.AR.ReviewError) as error:S.approve(root,did,{'plan_id':p['plan_id'],'confirm':True})
    assert error.value.code=='SUGGESTIONS_ALREADY_APPROVED'


def test_bulk_preserves_previously_reviewed_drafts(suggested):
    root,did,body,_=suggested
    result=DS.get_item(root,did,'one')['results']['annotation']
    DS.save_draft(root,did,'one',{'source':'annotation','result_id':result['result_id'],'route':'Manual','override_reason':'My own decision'})
    path=DS._draft_path(DS.ds_dir(root,did),'one','annotation');before=path.read_bytes()
    p=S.create_plan(root,did,body)
    assert p['ready_images']==1 and p['preserved_images']==1
    S.approve(root,did,{'plan_id':p['plan_id'],'confirm':True})
    assert path.read_bytes()==before


def test_approve_selected_frames_and_reset_all(suggested):
    root, dataset, body, _ = suggested
    plan = S.create_plan(root, dataset, body)
    request = {'plan_id': plan['plan_id'], 'confirm': True}
    with pytest.raises(DS.AR.ReviewError) as error:
        S.approve(root, dataset, {**request, 'image_ids': ['outside']})
    assert error.value.code == 'SUGGESTIONS_SCOPE'
    approval = S.approve(root, dataset, {**request, 'image_ids': ['two']})
    assert approval['saved'] == approval['requested'] == 1
    assert not DS.get_item(root, dataset, 'one')['results']['annotation']['draft']['saved']
    assert DS.get_item(root, dataset, 'two')['results']['annotation']['draft']['saved']
    assert S.reset_all(root, dataset, {**body, 'confirm': True}) == {'reset': 1}
    item = DS.get_item(root, dataset, 'two')
    assert not item['results']['annotation']['draft']['saved']
    assert item['annotation_original']['boxes']


def test_stale_session_cannot_replace_or_reset_a_newer_draft(suggested):
    root, dataset, _, _ = suggested
    result = DS.get_item(root, dataset, "one")["results"]["annotation"]
    draft = {"source": "annotation", "result_id": result["result_id"], "route": "Manual",
             "override_reason": "Đã duyệt trên máy thứ nhất", "expected_draft_digest": None}
    saved = DS.save_draft(root, dataset, "one", draft)
    with pytest.raises(DS.AR.ReviewError) as error:
        DS.save_draft(root, dataset, "one", draft | {"override_reason": "Bản cũ của máy thứ hai"})
    assert error.value.code == "DS_DRAFT_CONFLICT"
    with pytest.raises(DS.AR.ReviewError) as error:
        DS.reset_draft(root, dataset, "one", "annotation", result["result_id"], "")
    assert error.value.code == "DS_DRAFT_CONFLICT"
    current = DS.get_item(root, dataset, "one")["results"]["annotation"]["draft"]
    assert current["draft_digest"] == saved["draft_digest"]
    assert DS.reset_draft(root, dataset, "one", "annotation", result["result_id"], saved["draft_digest"]) == {"reset": True}


def test_update_inputs_invalidates_only_affected_images(suggested):
    root, dataset, body, _ = suggested
    plan = S.create_plan(root, dataset, body)
    S.approve(root, dataset, {"plan_id": plan["plan_id"], "confirm": True})
    _, raw = DS.input_annotation(root, dataset, 0)
    old_one = DS.get_item(root, dataset, "one")["results"]["annotation"]
    old_two = DS.get_item(root, dataset, "two")["results"]["annotation"]
    revised_xml = raw.replace(b'xbr="40"', b'xbr="41"', 1)
    update = DS.update_inputs(root, dataset, "Tên mới", [("revised.xml", revised_xml)], ["one", "two"], [],
                              "original", owner=None, is_admin=False)
    assert update == {"changed_images": 1, "removed_images": 0}
    assert DS.input_annotation(root, dataset, 0) == ("revised.xml", revised_xml)
    assert DS.get_item(root, dataset, "one")["results"] == {}
    assert DS.get_item(root, dataset, "two")["results"]["annotation"] == old_two
    with pytest.raises(DS.AR.ReviewError) as error:
        DS.save_draft(root, dataset, "one", {"source": "annotation", "result_id": old_one["result_id"]})
    assert error.value.code == "DS_NOT_PROCESSED"
    with pytest.raises(DS.AR.ReviewError) as error:
        DS.update_inputs(root, dataset, "Tên cũ", [], ["one", "two"], [0], "original", owner=None, is_admin=False)
    assert error.value.code == "DS_STALE_INPUT"
    result = DS.process_item(root, dataset, "one", "annotation", scoring_method="annotation")
    assert result["result_id"] != old_one["result_id"] and not result["draft"]["saved"]
    assert DS.input_details(root, dataset)["name"] == "Tên mới"


def test_invalid_replacement_leaves_saved_labels_and_revision_intact(suggested):
    root, dataset, _, _ = suggested
    original = DS.input_details(root, dataset)
    raw = DS.input_annotation(root, dataset, 0)
    with pytest.raises(DS.AR.ReviewError) as error:
        DS.update_inputs(root, dataset, original["name"], [("empty.xml", b"<annotations/>")],
                         ["one", "two"], [], original["revision"], owner=None, is_admin=False)
    assert error.value.code == "DS_INVALID_LABEL"
    assert DS.input_details(root, dataset) == original
    assert DS.input_annotation(root, dataset, 0) == raw


def test_demo_inputs_are_reused_and_review_results_are_private(roles, monkeypatch):
    runtime, image, _, _ = roles
    root = runtime.root
    sample_dir = root / DS.SAMPLE_DIR
    sample_dir.mkdir(parents=True)
    monkeypatch.setattr(DS, "DEMO_WORK", root / "demo-work")
    labels = b'<annotations><image name="sample.png"><box label="car" xtl="10" ytl="10" xbr="40" ybr="50"/></image></annotations>'
    with ZipFile(sample_dir / DS.SAMPLES["a"][0], "w") as archive:
        archive.writestr("sample.png", image)
        archive.writestr("annotations.xml", labels)
    token = DS.demo_actor.set("user:first")
    try:
        first = DS.input_details(root, "demo_a", owner="user:first", is_admin=True)
        assert first["dataset_id"] == "demo_a" and not first["can_edit"]
        assert first == DS.input_details(root, "demo_a", owner="user:first", is_admin=True)
        assert DS.list_datasets(root, owner="user:first") == []
        assert not DS.ds_dir(root, "demo_a").exists()
        result = DS.process_item(root, "demo_a", "sample", "annotation", scoring_method="annotation")
        first_image = DS.image_file(root, "demo_a", "sample")
        assert result["result_id"]
    finally:
        DS.demo_actor.reset(token)
    token = DS.demo_actor.set("user:second")
    try:
        assert DS.get_item(root, "demo_a", "sample")["results"] == {}
        assert DS.image_file(root, "demo_a", "sample") == first_image
    finally:
        DS.demo_actor.reset(token)


def test_dataset_delete_checks_ownership_and_never_removes_demo(roles, monkeypatch):
    runtime, image, _, _ = roles
    monkeypatch.setattr(DS, "TRASH", runtime.root / "trash")
    result = DS.create_dataset(runtime.root, "bdd10_round5", [("sample.png", image)], owner="user:one")
    dataset = result["dataset"]["dataset_id"]
    assert DS.list_datasets(runtime.root, owner="user:one")[0]["can_delete"]
    assert not DS.list_datasets(runtime.root, owner="user:two")[0]["can_delete"]
    for dataset_id, actor in [(dataset, "user:two"), ("demo_a", "user:one")]:
        with pytest.raises(DS.AR.ReviewError) as error:
            DS.delete_owned(runtime.root, dataset_id, actor)
        assert error.value.code == "DS_DELETE_FORBIDDEN"
    DS.delete_owned(runtime.root, dataset, "user:one")
    DS.delete_owned(runtime.root, dataset, "user:one")
    assert DS.list_datasets(runtime.root, owner="user:one") == []
    assert (DS.TRASH / dataset / "images" / "sample.png").read_bytes() == image


def test_review_summary_exposes_approval_from_another_scoring_method(suggested):
    root, did, _, _ = suggested
    result = DS.get_item(root, did, "one")["results"]["annotation"]
    DS.save_draft(root, did, "one", {
        "source": "annotation",
        "result_id": result["result_id"],
        "route": "Manual",
        "override_reason": "Đã duyệt để vẽ lại",
    })

    items = DS.summary(root, did, scoring_method="clc")["items"]
    one, two = sorted(items, key=lambda item: item["image_id"])
    assert "annotation" not in one["sources"]
    assert one["other_approved_sources"] == ["annotation"]
    assert "other_approved_sources" not in two


@pytest.mark.parametrize('changed',['score','draft'])
def test_changed_snapshot_blocks_entire_approval_before_any_write(suggested,changed):
    root,did,body,_=suggested;p=S.create_plan(root,did,body)
    directory=DS.ds_dir(root,did)
    if changed=='score':
        path=DS._result_path(directory,'two','annotation');r=DS._read(path);r['result_id']='new-score';DS._write(path,r)
    else:
        r=DS.get_item(root,did,'two')['results']['annotation']
        DS.save_draft(root,did,'two',{'source':'annotation','result_id':r['result_id'],'route':'Manual','override_reason':'Changed after preview'})
    with pytest.raises(DS.AR.ReviewError) as error:S.approve(root,did,{'plan_id':p['plan_id'],'confirm':True})
    assert error.value.code=='SUGGESTIONS_STALE'
    assert not DS._draft_path(directory,'one','annotation').exists()


def test_manual_recommendation_does_not_prevent_human_accepting_useful_box_repairs(suggested):
    root,did,body,_=suggested;directory=DS.ds_dir(root,did)
    path=DS._result_path(directory,'one','annotation');r=DS._read(path);r['decision']['route']='Manual';DS._write(path,r)
    p=S.create_plan(root,did,{**body,'image_ids':['one']})
    assert p['ready_images']==1 and p['items'][0]['body']['route']=='Hybrid'
    assert p['items'][0]['body']['override_reason']
    assert S.approve(root,did,{'plan_id':p['plan_id'],'confirm':True})['saved']==1


@pytest.mark.parametrize('case',['unknown','unscored','old_version','wrong_method','wrong_pipeline'])
def test_unavailable_or_unresolved_suggestions_are_never_silently_accepted(suggested,case):
    root,did,body,_=suggested;directory=DS.ds_dir(root,did)
    body={**body,'image_ids':['one']};path=DS._result_path(directory,'one','annotation');r=DS._read(path)
    if case=='unknown':r['decision']['boxes'][0]['suggested_action']='unknown'
    if case=='unscored':r['stages']['scoring']['status']='unsupported'
    if case=='old_version':r['decision']['repair_review_version']=0
    if case=='wrong_method':body['scoring_method']='clc'
    if case=='wrong_pipeline':body['source']='detector';body['prelabel_pipeline']='pal5_prelabel'
    DS._write(path,r);p=S.create_plan(root,did,body)
    assert p['ready_images']==0 and p['blocked_images']==1
    with pytest.raises(DS.AR.ReviewError):S.approve(root,did,{'plan_id':p['plan_id'],'confirm':True})
    assert not (directory/'drafts').exists()


def test_partial_concurrent_failure_is_reported_as_partial_not_all_saved(suggested,monkeypatch):
    root,did,body,_=suggested;p=S.create_plan(root,did,body);save=DS.save_draft
    def save_one(root,did,iid,body):
        if iid=='two':raise DS._err(409,'DS_STALE_RESULT','A concurrent rescore changed this image')
        return save(root,did,iid,body)
    monkeypatch.setattr(DS,'save_draft',save_one)
    result=S.approve(root,did,{'plan_id':p['plan_id'],'confirm':True})
    assert result['saved']==1 and result['requested']==2 and result['items'][-1]['status']=='failed'


def test_manual_review_waiting_during_bulk_approval_is_not_lost(suggested,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    root,did,body,_=suggested
    p=S.create_plan(root,did,{**body,'image_ids':['one']})
    save=DS.save_draft;entered,release,manual_done=Event(),Event(),Event()
    def paused_save(root,did,iid,body):
        entered.set();assert release.wait(5)
        return save(root,did,iid,body)
    monkeypatch.setattr(DS,'save_draft',paused_save)
    r=DS.get_item(root,did,'one')['results']['annotation']
    def choose_manual():
        try:return save(root,did,'one',{'source':'annotation','result_id':r['result_id'],'route':'Manual','override_reason':'My later review'})
        finally:manual_done.set()
    with ThreadPoolExecutor(max_workers=2) as pool:
        approval=pool.submit(S.approve,root,did,{'plan_id':p['plan_id'],'confirm':True})
        assert entered.wait(5)
        manual=pool.submit(choose_manual)
        assert not manual_done.wait(.1),'Manual save must not interleave with an approval already in progress'
        release.set();assert approval.result(timeout=5)['saved']==1
        assert manual.result(timeout=5)['route']=='Manual'
    final=DS.get_item(root,did,'one')['results']['annotation']['draft']
    assert final['override_reason']=='My later review' and final['route']=='Manual'


def test_draft_history_survives_save_and_reset_without_mixing_images(suggested):
    root, dataset_id, body, _ = suggested
    plan = S.create_plan(root, dataset_id, {**body, 'image_ids': ['one']})
    assert S.approve(root, dataset_id, {'plan_id': plan['plan_id'], 'confirm': True})['saved'] == 1
    first = DS.get_item(root, dataset_id, 'one')['results']['annotation']
    second = DS.save_draft(root, dataset_id, 'one', {
        'source': 'annotation', 'result_id': first['result_id'], 'route': 'Manual',
        'override_reason': 'Kiểm tra lại toàn bộ ảnh', 'expected_draft_digest': first['draft']['draft_digest'],
    })
    assert '_history' not in second
    history = DS.draft_history(root, dataset_id, 'one')
    assert [entry['kind'] for entry in history['entries']] == ['saved', 'pal5']
    assert history['entries'][0]['compared_to'] == 'saved'
    assert history['entries'][0]['sent_after'] == 0
    assert history['entries'][0]['changes']
    assert DS.draft_history(root, dataset_id, 'two')['total'] == 0
    assert DS.reset_draft(root, dataset_id, 'one', 'annotation', first['result_id'], second['draft_digest'])['reset']
    assert not DS.get_item(root, dataset_id, 'one')['results']['annotation']['draft']['saved']
    assert not DS.reset_draft(root, dataset_id, 'one', 'annotation')['reset']
    history = DS.draft_history(root, dataset_id, 'one', offset=1, limit=1)
    assert history['total'] == 3 and history['entries'][0]['kind'] == 'saved'
    assert DS.draft_history(root, dataset_id, 'one')['entries'][0]['kind'] == 'reset'


def test_explicit_box_choices_roundtrip_without_marking_model_defaults(suggested):
    root, dataset_id, body, _ = suggested
    plan = S.create_plan(root, dataset_id, {**body, 'image_ids': ['one']})
    draft = plan['items'][0]['body']
    result = DS.get_item(root, dataset_id, 'one')['results']['annotation']
    assert 'reviewed_box_choices' not in result['draft']
    kept = draft['selected_box_ids'][0]
    removed = next(bid for bid in result['decision']['draft']['Full'] if bid not in draft['selected_box_ids'])
    choices = {kept: 'keep', removed: 'remove'}
    with pytest.raises(DS.AR.ReviewError) as failure:
        DS.save_draft(root, dataset_id, 'one', {**draft, 'reviewed_box_choices': {kept: 'remove'}})
    assert failure.value.code == 'DS_REVIEW_CHOICE'
    DS.save_draft(root, dataset_id, 'one', {**draft, 'reviewed_box_choices': choices})
    assert DS.get_item(root, dataset_id, 'one')['results']['annotation']['draft']['reviewed_box_choices'] == choices
