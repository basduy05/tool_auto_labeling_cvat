"""Before-filter annotation estimates; never infer savings from discarded boxes."""
import math

KEYS = ('delete_boxes', 'relabel_operations', 'resize_operations', 'add_boxes', 'total_edit_units')


def finite(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)


def before_tool(result):
    decision = result.get('decision') or {}
    estimates = decision.get('estimates') or {}
    valid = result.get('stages', {}).get('scoring', {}).get('status') == 'ok' and not decision.get('auto_blocked')
    vlm = result.get('scoring_method') == 'vlm'
    values, states = estimates.get('values') or {}, estimates.get('component_status') or {}
    metrics = {}
    for key in KEYS:
        value = values.get(key)
        status = states.get(key, estimates.get('status', 'unavailable'))
        supported = valid and status in ('available', 'partial') and finite(value)
        metrics[key] = {'value': value if supported else None, 'status': status if supported else 'unavailable'}
    boxes = decision.get('boxes') or []
    reference = (result.get('scorer') or {}).get('score_kind') == 'reference_agreement'
    graded = (result.get('scorer') or {}).get('score_kind') == 'vlm_box_quality_v1'
    score_key='box_score' if reference or graded else 'p_tp'
    scores = [b.get(score_key) for b in boxes if finite(b.get(score_key))] if valid else []
    image = decision.get('image') or {}
    if vlm and result['assessment']['vlm']['partial']:
        valid = False
    return {'schema_version': 'm31.annotation.before_filter.v1', 'scope': 'original_annotation_before_filter',
            'n_boxes': len(boxes), 'n_scored_boxes': image.get('n_scored', 0) if vlm else len(scores),
            'quality_score': image.get('quality_score') if vlm else 100 * sum(scores) / len(scores) if scores else None,
            'metrics': metrics, 'score_kind':(result.get('scorer') or decision.get('scorer') or {}).get('score_kind'),
            'scoring_method':result.get('scoring_method','reference' if reference else 'clc'),
            'validated': False, 'unit': 'edit_unit',
            'note': ('Qwen chấm lớp và vị trí của nhãn gốc. Điểm chưa được kiểm chứng. ' if graded else
                     'Qwen thử nghiệm, chưa kiểm chứng. Tỷ lệ giữ trong số đã đánh giá. ' if vlm else 'Đối chiếu thử nghiệm: thao tác gợi ý theo model kiểm tra. ' if reference else 'CLC + correction estimator của profile. ') +
                    'Công sửa trước lọc chưa phải số phút hoặc công sửa đã đo. '
                    'Không tính lại sau khi lọc; chưa có phép đo công tiết kiệm.'}


def summarize(results, n_images):
    rows = [before_tool(r) for r in results]
    methods=sorted({r['scoring_method'] for r in rows})
    kinds = {r['score_kind'] for r in rows}
    if len(methods)>1 or (methods == ['vlm'] and len(kinds)>1):
        return {'scope':'original_annotation_before_filter','n_images':n_images,'n_processed':len(rows),
            'n_boxes_processed':sum(r['n_boxes'] for r in rows),'n_scored_boxes':0,'quality_score':None,
            'metrics':{k:{'value':None,'status':'unavailable','measured_images':0,'total_images':n_images} for k in KEYS},
            'validated':False,'scoring_methods':methods,'note':'Không cộng/trung bình kết quả từ hai bộ chấm; hãy chấm cùng một phương pháp.'}
    counts = {key: sum(row['metrics'][key]['value'] is not None for row in rows) for key in KEYS}
    metrics = {}
    for key in KEYS:
        measured = [row['metrics'][key] for row in rows if row['metrics'][key]['value'] is not None]
        complete = len(measured) == n_images and all(v['status'] == 'available' for v in measured)
        metrics[key] = {'value': sum(v['value'] for v in measured) if measured else None,
                        'measured_images': counts[key], 'total_images': n_images,
                        'status': 'available' if complete else 'partial' if measured else 'unavailable'}
    measured_rows = [row for row in rows if row['quality_score'] is not None]
    n_scored = sum(row['n_scored_boxes'] for row in measured_rows)
    quality = sum(row['quality_score'] * row['n_scored_boxes'] for row in measured_rows) / n_scored if n_scored else None
    return {'scope': 'original_annotation_before_filter', 'n_images': n_images, 'n_processed': len(rows),
            'n_boxes_processed': sum(row['n_boxes'] for row in rows), 'n_scored_boxes': n_scored,
            'quality_score': quality,
            **({'n_uncertain':sum(row['n_boxes'] for row in rows)-n_scored,
                'n_partial':sum(r['stages']['scoring']['status']=='partial' for r in results),
                'n_errors':sum(r['stages']['scoring']['status']=='failed' for r in results),
                'score_kind':rows[0]['score_kind']} if methods == ['vlm'] else {}),
            'metrics': metrics, 'validated': False,
            'note': 'Chỉ cộng ảnh/phần đã chấm được; không ngoại suy phần thiếu, không coi chưa chấm là 0.'}
