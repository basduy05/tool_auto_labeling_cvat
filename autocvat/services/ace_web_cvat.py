"""Read-only CVAT input adapter. Scoring still goes through ace_dataset.

No CVAT annotations are imported, changed or deleted. A local snapshot preserves
the original server annotations; uploaded XML takes priority when supplied.
"""
import io
from pathlib import PurePosixPath
import xml.etree.ElementTree as ET

from PIL import Image

from autocvat.services import ace_dataset as DS, ace_xml as XML, cvat_apply as CV


def create(root, body, client):
    try:
        job_id = int(body.get('job_id'))
        if job_id <= 0 or isinstance(body.get('job_id'), bool):
            raise ValueError()
    except (ValueError, TypeError):
        raise DS._err(400, 'CVAT_BAD_JOB', 'Nhập Job ID hợp lệ.')
    # Validate runtime and XML before accessing any remote data.
    from autocvat.services.ace_review import input_profile
    input_profile(root, body.get('profile'))
    text = body.get('xml_text')
    xml_images = XML._parse(text) if text else None
    job = client.get(f'/api/jobs/{job_id}')
    meta = client.get(f'/api/jobs/{job_id}/data/meta')
    frames = meta.get('frames') or []
    if not frames or len(frames) > 20000:
        raise DS._err(400, 'CVAT_FRAMES', 'Job cần có từ 1 đến 20.000 ảnh.')
    deleted = set(meta.get('deleted_frames') or [])
    start = int(job.get('start_frame', 0))
    # Job REST frames are addressed by task frame index; start_frame offsets the job.
    included = meta.get('included_frames')
    if included is not None and (len(included) != len(frames) or len(set(included)) != len(included)):
        raise DS._err(400, 'CVAT_FRAME_MAPPING', 'Không xác minh được ánh xạ frame của Job.')
    indexed = [{**f, 'frame':int(included[k]) if included is not None else start + k} for k, f in enumerate(frames)]
    indexed = [f for f in indexed if f['frame'] not in deleted]
    annotation = client.get(f'/api/jobs/{job_id}/annotations/')
    if xml_images:
        wanted = []
        for im in xml_images:
            name = str(im.get('name')).replace('\\', '/')
            matches = [f for f in indexed if str(f.get('name')).replace('\\', '/') == name]
            if not matches:
                matches = [f for f in indexed if PurePosixPath(str(f.get('name')).replace('\\', '/')).name == PurePosixPath(name).name]
            if len(matches) != 1:
                raise DS._err(400, 'CVAT_XML_MAPPING', f'Ảnh {name} không khớp duy nhất trong Job.')
            f = matches[0]
            if (int(im.get('width')), int(im.get('height'))) != (f['width'], f['height']):
                raise DS._err(400, 'CVAT_XML_DIMENSIONS', f'XML và ảnh CVAT khác kích thước: {name}')
            wanted.append(f)
        if len({f['frame'] for f in wanted}) != len(wanted):
            raise DS._err(400, 'CVAT_XML_MAPPING', 'Nhiều mục XML trỏ tới cùng frame.')
    else:
        wanted = indexed
        if annotation.get('tracks'):
            raise DS._err(400, 'CVAT_TRACKS', 'Chỉ hỗ trợ Job ảnh với box 2D; chưa hỗ trợ track/video.')
        valid_frames = {f['frame'] for f in wanted}
        shapes = [s for s in annotation.get('shapes') or [] if s.get('frame') in valid_frames]
        if any(s.get('type') != 'rectangle' or s.get('rotation', 0) or s.get('outside') or len(s.get('points') or []) != 4 for s in shapes):
            raise DS._err(400, 'CVAT_SHAPES', 'Job có shape ngoài box 2D không xoay. Dùng XML box 2D riêng để chấm.')
        labels = {l['id']:l['name'] for l in client.all_pages('/api/labels', {'job_id':job_id})}
        tree = ET.Element('annotations')
        ET.SubElement(tree, 'version').text = '1.1'
        for f in wanted:
            im = ET.SubElement(tree, 'image', id=str(f['frame']), name=f['name'], width=str(f['width']), height=str(f['height']))
            for s in shapes:
                if s.get('frame') != f['frame']:
                    continue
                if s.get('label_id') not in labels:
                    raise DS._err(400, 'CVAT_LABEL', 'Không xác định được lớp của box CVAT.')
                ET.SubElement(im, 'box', label=labels[s['label_id']], **dict(zip(('xtl','ytl','xbr','ybr'), map(str,s['points']))))
        text = ET.tostring(tree, encoding='unicode')
    names = [PurePosixPath(f['name'].replace('\\', '/')).name for f in wanted]
    if len(set(names)) != len(names):
        raise DS._err(400, 'CVAT_DUPLICATE_NAMES', 'Tên ảnh trùng nhau ở nhiều thư mục; không tự đoán ánh xạ.')
    files = [('annotations.xml', text.encode('utf-8'))]
    size = len(files[0][1])
    for f, name in zip(wanted, names):
        data = client.req('GET', f'/api/jobs/{job_id}/data', params={'type':'frame','quality':'original','number':f['frame']}, raw=True)
        with Image.open(io.BytesIO(data)) as image:
            if image.size != (f['width'], f['height']):
                raise DS._err(400, 'CVAT_IMAGE_DIMENSIONS', f'Ảnh trả về khác metadata: {name}')
        size += len(data)
        if size > DS.MAX_UPLOAD_BYTES:
            raise DS._err(413, 'CVAT_IMPORT_SIZE', 'Bộ ảnh vượt giới hạn 1 GB; tách Job nhỏ hơn.')
        files.append((name, data))
    if CV.digest(client.get(f'/api/jobs/{job_id}/annotations/')) != CV.digest(annotation):
        raise DS._err(409, 'CVAT_IMPORT_STALE', 'Annotation CVAT đã đổi trong lúc tải. Đọc lại để có snapshot nhất quán.')
    result = DS.create_dataset(root, body.get('profile'), files, str(body.get('name') or f'CVAT Job {job_id}'))
    d = DS.ds_dir(root, result['dataset']['dataset_id'])
    DS._write(d / 'cvat_source.json', {'cvat_url':client.base,'job_id':job_id, 'task_id':job.get('task_id'),
        'annotation_source':'xml' if xml_images else 'cvat', 'annotations':annotation,'metadata':meta,
        'frames':wanted,'note':'Snapshot chỉ đọc; không sửa hoặc xóa annotation đang có trên CVAT.'})
    return result


def transfer(operation, root, dataset_id, body, client):
    """Bind selection to the saved plan on apply. Keep the CVAT writer unchanged."""
    run = None
    if operation is CV.plan and body.get("scoring_method") == "vlm":
        run = body.get("vlm_run")
        d = DS.ds_dir(root,dataset_id)
        if not run or not body.get("vlm_profile"):
            raise DS._err(409,"VLM_SELECT_SESSION","Chọn một phiên Qwen3-VL đã duyệt.")
        DS._view_dir(d,"vlm",body["vlm_profile"],run)
    elif operation is CV.apply:
        plan_id = str(body.get("plan_id") or "")
        if plan_id.isalnum():
            path = CV._dir(root,dataset_id) / f"plan_{plan_id}.json"
            if path.is_file():
                plan = DS._read(path)
                if plan.get("scoring_method")=="vlm" and plan.get("ready"):
                    runs = {item["result_id"][1:17] for item in plan["items"]}
                    if len(runs)!=1:
                        raise DS._err(409,"VLM_SELECT_SESSION","Bản gửi chứa nhiều phiên.")
                    run = runs.pop()
    token = DS.review_run.set(run)
    try:
        result = operation(root,dataset_id,body,client)
        if run:
            result["vlm_run"] = run
        return result
    finally:
        DS.review_run.reset(token)
