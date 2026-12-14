"""Web exports use the same stored originals, scores and approved drafts as review."""
import json
import xml.etree.ElementTree as ET

from autocvat.services import ace_dataset as DS


def export(root, dataset_id, *, source='annotation', scoring_method='annotation', part='scores', prelabel_pipeline=None, vlm_profile=None, vlm_run=None):
    if source not in DS.SOURCES or part not in ('original', 'draft', 'scores', 'report'):
        raise DS._err(400, 'DS_BAD_EXPORT', 'Chọn nguồn nhãn và loại xuất hợp lệ.')
    from autocvat.services.annotation_clc import method
    method(scoring_method)
    view = dict(scoring_method=scoring_method, vlm_profile=vlm_profile, vlm_run=vlm_run)
    if source == 'annotation':
        prelabel_pipeline = None
    _, ds, anns = DS._dataset(root, dataset_id)
    if part == 'report':
        payload = DS.summary(root, dataset_id, source=source, **view, prelabel_pipeline=prelabel_pipeline)
        return f'{dataset_id}_report.json', 'application/json', json.dumps(payload, ensure_ascii=False, indent=2)
    rows = []
    suffix = ''
    for im in ds['images']:
        item = DS.get_item(root, dataset_id, im['image_id'], **view)
        result = item['results'].get(source)
        if result and result.get('scoring_method', 'clc') != scoring_method:
            result = None
        if source == 'detector' and result and prelabel_pipeline is not None and result.get('prelabel_pipeline') != prelabel_pipeline:
            result = None
        if result and scoring_method=='vlm':
            suffix = '_vlm_'+result['vlm_run']
        if part == 'scores':
            if result:
                rows.append(json.dumps(result, ensure_ascii=False))
            continue
        if part == 'original' and source == 'annotation':
            ann = anns.get(im['image_id'])
            if ann is None:
                continue
            boxes = [{**b, 'class_name':b.get('label_raw') or b.get('class_name')} for b in ann['boxes']]
        elif part == 'original':
            if not result:
                continue
            boxes = result.get('prediction') or []
        else:
            if not result or not result.get('draft', {}).get('saved'):
                continue
            dr = DS.drafts_for_apply(root, dataset_id, [im['image_id']], source, **view,
                                     prelabel_pipeline=prelabel_pipeline if source == 'detector' else None)[0]
            if dr['status'] != 'ok':
                raise DS._err(409, 'DS_EXPORT_UNAPPROVED', 'Bản nháp hết hiệu lực; duyệt lại trước khi xuất.')
            boxes = dr['boxes']
        rows.append((im, boxes))
    if not rows:
        raise DS._err(409, 'DS_EXPORT_EMPTY', 'Chưa có dữ liệu hợp lệ cho loại xuất này. Chấm hoặc duyệt nhãn trước.')
    if part == 'scores':
        return f'{dataset_id}{suffix}_scores.jsonl', 'application/x-ndjson', '\n'.join(rows) + '\n'
    tree = ET.Element('annotations')
    ET.SubElement(tree, 'version').text = '1.1'
    for index, (im, boxes) in enumerate(rows):
        node = ET.SubElement(tree, 'image', id=str(index), name=im['file_name'], width=str(im['width']), height=str(im['height']))
        for b in boxes:
            xy = b.get('xyxy')
            if not xy or len(xy) != 4:
                raise DS._err(409, 'DS_EXPORT_GEOMETRY', 'Box có tọa độ không hợp lệ, không tự bỏ box khi xuất.')
            attrs = dict(zip(('xtl','ytl','xbr','ybr'), map(str, xy)))
            box = ET.SubElement(node, 'box', label=str(b['class_name']), occluded='0', **attrs)
            conf = b.get('confidence', b.get('conf'))
            if conf is not None:
                ET.SubElement(box, 'attribute', name='confidence').text = str(conf)
    return f'{dataset_id}{suffix}_{part}.xml', 'application/xml', ET.tostring(tree, encoding='unicode', xml_declaration=True)
