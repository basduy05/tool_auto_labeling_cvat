"""Class-level annotation warnings from image evidence, never GT error rates.

All counts describe the ORIGINAL annotation before draft filtering. Unknown or
uncovered boxes never become zero-score observations. No training or inference.
"""
from collections import Counter
import math
import json

SCHEMA = 'm31.annotation.class_warnings.v1'
MIN_SAMPLES = 5
NOTE = ('Cảnh báo theo model kiểm tra, chưa phải tỷ lệ lỗi hay độ chính xác thực tế. '
        'Chỉ tính nhãn gốc trước lọc; cần review hoặc GT độc lập để xác nhận lớp yếu.')


def report(results, classes, n_images, scoring_method):
    if scoring_method not in ('annotation', 'reference','vlm'):
        return {'schema_version': SCHEMA, 'status': 'not_applicable', 'classes': [],
                'scoring_method': scoring_method, 'note': 'Báo cáo này dành cho đánh giá ảnh + nhãn, không diễn giải điểm CLC thành lỗi theo lớp.'}
    rows = {}
    def row(name):
        if name not in rows:
            rows[name] = {'class_name': name, 'n_original': 0, 'n_assessed': 0, 'n_unknown': 0,
                          'n_keep': 0, 'n_flagged': 0, 'n_suspected_extra': 0, 'n_suspected_duplicate': 0,
                          'n_relabel': 0, 'n_resize': 0, 'n_missing_candidates': 0,
                          'n_reference': 0, 'suggested_labels': Counter(), 'examples': [],
                          '_scores': [], '_images': set(), '_covered': set()}
        return rows[name]
    for name in classes:
        row(name)
    processed = scored_images = 0
    identities = set()
    configurations = set()
    detector_names = set()
    support_known = False
    for result in results:
        # Explicit mode isolation: old comparison/CLC results are not pooled.
        if result.get('scoring_method') != scoring_method:
            continue
        processed += 1
        assessment = result.get('assessment') or {}
        vlm = scoring_method == 'vlm'
        identity = assessment.get('vlm' if vlm else 'reference') or {}
        if vlm:
            configurations.add(identity.get('run'))
            detector_names.add(identity.get('model','Qwen3-VL'))
        digest = identity.get('checkpoint_sha256')
        if digest:
            identities.add(digest)
            configurations.add(json.dumps([digest, identity.get('inference_config'), assessment.get('reference_policy_sha256')], sort_keys=True))
        if identity.get('detector_name'):
            detector_names.add(identity['detector_name'])
        support_known |= 'supported_classes' in identity
        supported_classes = set(identity.get('supported_classes', []))
        image_id = result.get('image_id')
        for name in supported_classes:
            if name in rows:
                row(name)['_covered'].add(image_id)
        evidence = (result.get('scorer', {}).get('score_kind') in ('reference_agreement','vlm_verdict_v1','vlm_box_quality_v1') and
                    result.get('stages', {}).get('scoring', {}).get('status') == 'ok')
        scored_images += int(evidence)
        def example(target, signal, box_id=None, xyxy=None):
            if len(target['examples']) < 10:
                target['examples'].append({'image_id': image_id, 'frame': result.get('frame'),
                    'image_name': result.get('image_name') or image_id, 'box_id': box_id,
                    'xyxy': xyxy, 'signal': signal})
        for box in (result.get('decision') or {}).get('boxes', []):
            target = row(box.get('class_name') or 'unknown')
            target['n_original'] += 1
            target['_images'].add(image_id)
            score = box.get('box_score')
            action = box.get('suggested_action')
            valid_score = isinstance(score, (float, int)) and not isinstance(score, bool) and math.isfinite(score) and 0 <= score <= 1
            if (not evidence or box.get('assessment_supported') is not True or (not vlm and not valid_score) or
                    action not in ('keep', 'relabel', 'resize', 'relabel_resize', 'review_delete', 'review_duplicate')):
                target['n_unknown'] += 1
                continue
            target['n_assessed'] += 1
            if valid_score:
                target['_scores'].append(score)
            if action == 'keep':
                target['n_keep'] += 1
                continue
            target['n_flagged'] += 1
            target['n_relabel'] += int(action in ('relabel', 'relabel_resize'))
            target['n_resize'] += int(action in ('resize', 'relabel_resize'))
            target['n_suspected_extra'] += int(action == 'review_delete')
            target['n_suspected_duplicate'] += int(action == 'review_duplicate')
            label = (box.get('suggested_edit') or {}).get('class_name')
            if action in ('relabel', 'relabel_resize') and label:
                target['suggested_labels'][label] += 1
            example(target, action, box.get('box_id'), box.get('xyxy'))
        if evidence:
            for reference in result.get('reference_prediction', []):
                if reference.get('class_name') in supported_classes:
                    row(reference['class_name'])['n_reference'] += 1
            for candidate in result.get('missing_candidates', []):
                name = candidate.get('class_name')
                if name not in supported_classes:
                    continue
                target = row(name)
                if vlm and not candidate.get("certain"):
                    target["n_uncertain_missing"] = target.get("n_uncertain_missing",0)+1
                target['n_missing_candidates'] += 1
                target['_images'].add(image_id)
                example(target, 'suspected_missing', candidate.get('candidate_id'), candidate.get('xyxy'))
    output = []
    mixed = len(configurations) > 1
    for target in rows.values():
        n = target['n_assessed']
        target['flagged_fraction'] = target['n_flagged'] / n if n and not mixed else None
        scores = target.pop('_scores')
        target['mean_agreement'] = 100 * sum(scores) / len(scores) if scores and not mixed else None
        target['n_images'] = len(target.pop('_images'))
        target['n_covered_images'] = len(target.pop('_covered'))
        target['suggested_labels'] = dict(target['suggested_labels'])
        target['sample_size'] = max(n, target['n_reference'])
        target['rank_eligible'] = not mixed and target['sample_size'] >= MIN_SAMPLES
        target['status'] = ('mixed_checkpoints' if mixed else
                            'not_covered' if support_known and not target['n_covered_images'] else
                            'not_assessed' if not n and not target['n_missing_candidates'] else
                            'insufficient_sample' if not target['rank_eligible'] else
                            'needs_review' if target['n_flagged'] or target['n_missing_candidates'] else 'few_warnings')
        output.append(target)
    output.sort(key=lambda r: (not r['rank_eligible'], -(r['flagged_fraction'] or 0),
                               -r['n_missing_candidates'], -r['n_flagged'], r['class_name']))
    return {'schema_version': SCHEMA, 'status': 'mixed_checkpoints' if mixed else 'partial' if processed < n_images else 'available',
            'scoring_method': scoring_method, 'scope': 'original_annotation_before_filter',
            'n_images': n_images, 'n_processed': processed, 'n_scored_images': scored_images,
            'min_samples_for_ranking': MIN_SAMPLES, 'validated': False,
            'reference_checkpoints': sorted(identities), 'detector_names': sorted(detector_names), 'classes': output,
            'note': NOTE + (' Cột nghi thiếu gồm cả vùng chưa xác nhận. Duyệt từng vùng trước khi thêm.'
                            if scoring_method == 'vlm' else '')}
