"""Explicit human approval of a snapshot of scorer suggestions. No inference/CVAT writes."""
import uuid

from autocvat.services import ace_dataset as DS
from autocvat.services.annotation_draft import REPAIRS
from m31_core.ace import ops_route as OR


def _view(body):
    return {k:body.get(k) for k in ('scoring_method','vlm_profile','vlm_run')}


def _draft_hash(directory, iid, source, ds, result):
    path = DS._draft_path(DS._result_dir(directory,(result or {}).get('result_id')), iid, source, ds)
    return DS._sha(path.read_bytes()) if path.is_file() else None


def proposal(result, image, classes):
    """Preview edits from this scored result only, without calling another model."""
    d = result['decision']
    vlm = result.get('scoring_method') == 'vlm'
    kind = result.get('scorer', {}).get('score_kind')
    graded = vlm and kind == 'vlm_box_quality_v1'
    if graded and (any(b.get('box_score') is None for b in d['boxes']) or
                   any(c.get('certain') is not True for c in result.get('missing_candidates', []))):
        raise DS._err(409,'SUGGESTIONS_NEED_REVIEW','Duyệt riêng các box chưa có điểm và vùng Qwen chưa chắc chắn.')
    if vlm and not graded and (any(b.get('suggested_action') in ('resize','relabel_resize','unknown') for b in d['boxes'])
                or result.get('missing_candidates')):
        raise DS._err(409,'SUGGESTIONS_NEED_REVIEW','Duyệt riêng vị trí, box chưa chắc và vùng nghi thiếu của Qwen.')
    if (result.get('scoring_method') not in ('annotation','vlm') or
            result.get('stages', {}).get('scoring', {}).get('status') != 'ok' or
            d.get('auto_blocked') or (not graded and kind != ('vlm_verdict_v1' if vlm else 'reference_agreement'))):
        raise DS._err(409, 'SUGGESTIONS_UNAVAILABLE', 'Cần kết quả chấm còn hiệu lực; ảnh chưa chấm hoặc chỉ tạo pre-label chưa có gợi ý để duyệt.')
    selected, edits, added, unresolved = [], {}, [], []
    stats = dict(keep=0, edit_boxes=0, relabel=0, resize=0, exclude=0, add=0)
    valid_ids = set(d['draft']['Full'])
    for b in d['boxes']:
        action, bid = b.get('suggested_action'), b['box_id']
        if action in ('review_duplicate', 'review_delete'):
            stats['exclude'] += 1
        elif action == 'keep' or action in REPAIRS:
            if bid not in valid_ids:
                unresolved.append(bid)
                continue
            selected.append(bid)
            if action == 'keep':
                stats['keep'] += 1
                continue
            target = b.get('suggested_edit') or {}
            if target.get('class_name') not in classes or not OR.valid_geometry(target.get('xyxy'), image['width'], image['height']):
                unresolved.append(bid)
                continue
            patch = {}
            if action in ('relabel', 'relabel_resize'):
                patch['class_name'] = target['class_name']
                stats['relabel'] += 1
            if action in ('resize', 'relabel_resize'):
                patch['xyxy'] = target['xyxy']
                stats['resize'] += 1
            edits[bid] = patch
            stats['edit_boxes'] += 1
        else:
            unresolved.append(bid)
    for c in result.get('missing_candidates') or []:
        if c.get('class_name') not in classes or not OR.valid_geometry(c.get('xyxy'), image['width'], image['height']):
            unresolved.append(c.get('candidate_id', 'missing'))
        else:
            added.append(c['candidate_id'])
    if unresolved:
        raise DS._err(409, 'SUGGESTIONS_NEED_REVIEW', f'{len(unresolved)} box/vùng chưa có gợi ý hợp lệ. Duyệt riêng, không tự giữ hoặc loại phần chưa rõ.')
    stats['add'] = len(added)
    stats['sent'] = len(selected) + len(added)
    stats['original'] = len(d['boxes'])
    route = 'Manual' if not stats['sent'] else 'Full' if not edits and not added and not stats['exclude'] and d['allowed_routes'].get('Full') else 'Hybrid'
    if not d['allowed_routes'].get(route):
        raise DS._err(409, 'SUGGESTIONS_ROUTE_BLOCKED', 'Bộ chấm chưa cho phép lưu bản nháp theo các gợi ý này.')
    body = {'source':result['source'], 'result_id':result['result_id'], 'route':route,
        'selected_box_ids':selected if route == 'Hybrid' else None, 'edits':edits,
        'added_candidate_ids':added, 'reviewed_original_ids':[],
        'override_reason':'Đã duyệt Qwen theo bản xem trước.' if vlm else 'Người dùng đồng ý toàn bộ gợi ý PAL5: giữ, sửa, loại và thêm theo bản xem trước.'}
    preview = DS._draft_boxes(d, {**body, 'added_boxes':[
        {'box_id':c['candidate_id'],'class_name':c['class_name'],'xyxy':c['xyxy'],'added':True,'score_valid':False}
        for c in result.get('missing_candidates') or [] if c['candidate_id'] in added]})
    if preview.get('pending_edit_box_ids'):
        raise DS._err(409, 'SUGGESTIONS_NEED_REVIEW', 'Gợi ý sửa chưa giải quyết đủ thay đổi lớp/vị trí. Duyệt riêng box này.')
    return {'body':body, 'counts':stats, 'boxes':preview['sent_boxes']}


def create_plan(root, dataset_id, body):
    directory, ds, _ = DS._dataset(root, dataset_id)
    source = body.get('source')
    ids = body.get('image_ids')
    if (source not in DS.SOURCES or not isinstance(ids, list) or not ids or len(ids) > 2000 or
            any(not isinstance(i,str) for i in ids) or len(set(ids)) != len(ids)):
        raise DS._err(400, 'SUGGESTIONS_SCOPE', 'Chọn từ 1 đến 2.000 ảnh không trùng, đúng nguồn nhãn.')
    images = {im['image_id']:im for im in ds['images']}
    if any(i not in images for i in ids):
        raise DS._err(404, 'SUGGESTIONS_IMAGE', 'Có ảnh không thuộc dataset này.')
    classes = set(ds['validation']['model_classes'])
    items = []
    totals = dict.fromkeys(('original','keep','edit_boxes','relabel','resize','exclude','add','sent'),0)
    for iid in ids:
        result = DS.get_item(root,dataset_id,iid,**_view(body))['results'].get(source)
        row = {'image_id':iid, 'file_name':images[iid]['file_name'], 'status':'blocked', 'reason':None,
               'draft_sha256':_draft_hash(directory,iid,source,ds,result)}
        try:
            if not result or result.get('scoring_method') != body.get('scoring_method') or (source == 'detector' and result.get('prelabel_pipeline') != body.get('prelabel_pipeline')):
                raise DS._err(409, 'SUGGESTIONS_CONTEXT', 'Ảnh chưa chấm bằng luồng đang chọn.')
            if body.get('preserve_reviewed', True) and result.get('draft', {}).get('saved'):
                row.update(status='preserved', reason='Đã duyệt trước đó; giữ nguyên bản nháp của bạn.')
            else:
                row.update(proposal(result, images[iid], classes), status='ready')
                for k in totals:
                    totals[k] += row['counts'][k]
        except DS.AR.ReviewError as exc:
            row['reason'] = exc.message
        items.append(row)
    plan_id = uuid.uuid4().hex
    plan = {'plan_id':plan_id, 'dataset_id':dataset_id, 'source':source, 'created_at':DS._now(),
        **_view(body),'prelabel_pipeline':body.get('prelabel_pipeline'),
        'items':items, 'counts':totals, 'ready_images':sum(i['status']=='ready' for i in items),
        'preserved_images':sum(i['status']=='preserved' for i in items),
        'blocked_images':sum(i['status']=='blocked' for i in items),
        'note':'Chỉ lưu các ảnh sẵn sàng sau khi bạn xác nhận. Gợi ý là của model, không phải đáp án đúng; chưa ghi CVAT.'}
    DS._write(directory/'suggestions'/f'{plan_id}.json', plan)
    return plan


def approve(root, dataset_id, body):
    if body.get('confirm') is not True:
        raise DS._err(400,'SUGGESTIONS_CONFIRM','Cần đồng ý bản xem trước trước khi lưu các gợi ý.')
    plan_id = str(body.get('plan_id') or '')
    if len(plan_id) != 32 or any(c not in '0123456789abcdef' for c in plan_id):
        raise DS._err(400,'SUGGESTIONS_PLAN','Mã bản xem trước không hợp lệ.')
    directory, ds, _ = DS._dataset(root,dataset_id)
    path = directory/'suggestions'/f'{plan_id}.json'
    if not path.is_file():
        raise DS._err(404,'SUGGESTIONS_PLAN','Không tìm thấy bản xem trước.')
    plan = DS._read(path)
    ready = [i for i in plan['items'] if i['status']=='ready']
    selected = body.get('image_ids')
    if selected is not None:
        if (not isinstance(selected, list) or any(not isinstance(i, str) for i in selected)
                or len(set(selected)) != len(selected)
                or not set(selected) <= {item['image_id'] for item in ready}):
            raise DS._err(400, 'SUGGESTIONS_SCOPE', 'Chỉ chọn các ảnh sẵn sàng trong bản xem trước.')
        ready = [item for item in ready if item['image_id'] in selected]
    if not ready:
        raise DS._err(409,'SUGGESTIONS_EMPTY','Không có ảnh sẵn sàng để duyệt.')
    output = []
    with DS._lock(dataset_id):
        if DS._read(path).get('approval'):
            raise DS._err(409,'SUGGESTIONS_ALREADY_APPROVED','Bản xem trước này đã được xử lý; không lưu lại.')
        images = {im['image_id']:im for im in ds['images']}
        for item in ready:
            result = DS.get_item(root,dataset_id,item['image_id'],**_view(plan))['results'].get(plan['source'])
            if (not result or result['result_id'] != item['body']['result_id'] or
                    _draft_hash(directory,item['image_id'],plan['source'],ds,result) != item['draft_sha256']):
                raise DS._err(409,'SUGGESTIONS_STALE','Kết quả hoặc bản nháp đã đổi sau khi xem trước. Mở bản xem trước mới, chưa lưu thay đổi.')
            current = proposal(result,images[item['image_id']],set(ds['validation']['model_classes']))
            if current['body'] != item['body']:
                raise DS._err(409,'SUGGESTIONS_STALE','Gợi ý đã đổi; mở bản xem trước mới.')
        for item in ready:
            try:
                DS.save_draft(root,dataset_id,item['image_id'],{**item['body'], '_history_origin':plan['scoring_method'] if plan['scoring_method']=='vlm' else 'pal5'})
                output.append({'image_id':item['image_id'],'status':'saved'})
            except DS.AR.ReviewError as exc:
                output.append({'image_id':item['image_id'],'status':'failed','reason':exc.message})
                break
        approval = {'saved':sum(i['status']=='saved' for i in output),'requested':len(ready),'items':output,
                    'created_at':DS._now(),'CVAT_writes':0}
        plan['approval'] = approval
        DS._write(path,plan)
    return approval


def reset_all(root, dataset_id, body):
    source = body.get('source')
    if body.get('confirm') is not True or source not in DS.SOURCES:
        raise DS._err(400, 'DS_RESET_CONFIRM', 'Xác nhận khôi phục bản nháp cho nguồn nhãn đang dùng.')
    with DS._lock(dataset_id):
        directory, dataset, _ = DS._dataset(root, dataset_id)
        count = 0
        for image in dataset['images']:
            iid = image['image_id']
            view = DS._view_dir(directory,body.get('scoring_method'),body.get('vlm_profile'),body.get('vlm_run'))
            result_path = DS._result_path(view, iid, source, dataset)
            if not result_path.is_file():
                continue
            result = DS._read_result(result_path)
            if result.get('scoring_method') != body.get('scoring_method') or (
                    source == 'detector' and result.get('prelabel_pipeline') != body.get('prelabel_pipeline')):
                continue
            draft = DS._draft_state(directory,iid,source,result,dataset)
            if draft.get('saved'):
                count += DS.reset_draft(root, dataset_id, iid, source, result['result_id'],draft['draft_digest'])['reset']
    return {'reset': count}
