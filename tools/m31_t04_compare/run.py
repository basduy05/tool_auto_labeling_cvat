"""Compare retained primary and original R2 on the 20 reviewed Tune images only."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import html
import io
import json
from pathlib import Path
import zipfile

from tools.m31_t04_compare import Box, compare_edit_targets

ROOT = Path(__file__).resolve().parents[2]
ALIASES = {'person': 'pedestrian', 'bike': 'bicycle', 'motor': 'motorcycle'}
KINDS = ('TP', 'add', 'delete', 'resize', 'relabel', 'both')
NESTED_TUNE = 'outputT02/03_Kien/01_Tune200/M31_T02_R21_Tune200_Cho_Kien.zip'


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def selected_rows(path, ids):
    result = {}
    seen = set()
    with Path(path).open(encoding='utf-8-sig') as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            key = row['image_id']
            if key in seen:
                raise ValueError('Duplicate image ID: ' + str(path))
            seen.add(key)
            if key in ids:
                result[key] = row
    if set(result) != ids:
        raise ValueError('Missing reviewed image IDs: ' + str(path))
    return result


def ensure_tune_only(targets, manifest):
    if any(row['split'] != 'Tune' for row in [*targets.values(), *manifest.values()]):
        raise ValueError('Comparison restricted to Tune; no Calib/Test/Pilot')


def run(args):
    release = Path(args.t04_release)
    config = load(args.decision)
    if sha(ROOT / 'tools/m31_t04_compare/primary_snapshot.py') != config['primary']['matcher_snapshot_sha256']:
        raise ValueError('Frozen primary matcher changed')
    targets_file, manifest_file = release / 'targets.jsonl', release / 'manifest.jsonl'
    before = {str(p): sha(p) for p in [targets_file, manifest_file, Path(args.predictions)]}
    if sha(targets_file) != config['primary']['targets_sha256'] or sha(manifest_file) != config['primary']['manifest_sha256']:
        raise ValueError('Retained T04 v2 target/manifest hash mismatch')
    selection = load(ROOT / 'reports/m31_t13_v3/selection.json')
    if sha(args.predictions) != selection['provenance']['hashes']['prelabels']:
        raise ValueError('Frozen T03 cache hash mismatch')
    review = load(args.review)
    images = review['images']
    ids = {r['image_id'] for r in images}
    if len(images) != 20 or len(ids) != 20:
        raise ValueError('Expected exactly 20 distinct parent-review image IDs')
    if review['target_sha256'] != load(release / 'evaluator_regression.json')['parent_targets_sha256']:
        raise ValueError('Human parent review references another target version')
    targets = selected_rows(targets_file, ids)
    manifest = selected_rows(manifest_file, ids)
    preds = selected_rows(args.predictions, ids)
    ensure_tune_only(targets, manifest)
    frozen_paths = [ROOT / 'artifacts/m31_t13_v3/estimator.pkl',
                    ROOT / 'artifacts/m31_t14_v1_r1/calibration.json',
                    ROOT / 'artifacts/m31_t14_v1_r1/policy.json',
                    ROOT / 'artifacts/m31_t14_v1_r1/release_manifest.json']
    frozen_before = {str(p): sha(p) for p in frozen_paths}
    changes = {r['image_id']: r for r in config['retained_four_GT_changes']}
    if not set(changes) <= ids:
        raise ValueError('The 20-image comparison must include all four corrected GT cases')
    results, csv_rows, recount = [], [], []
    with zipfile.ZipFile(args.t02_archive) as outer:
        with zipfile.ZipFile(io.BytesIO(outer.read(NESTED_TUNE))) as archive:
            for number, item in enumerate(images, 1):
                key = item['image_id']
                target, meta, pred = targets[key], manifest[key], preds[key]
                if pred['image_hash'] != meta['image_sha256'] or target['gt_sha256'] != meta['gt_sha256']:
                    raise ValueError('Image/GT identity mismatch: ' + key)
                if key in changes:
                    raw = (release / 'gt' / (key + '.json')).read_bytes()
                    if hashlib.sha256(raw).hexdigest() != changes[key]['GT_sha256']:
                        raise ValueError('Corrected GT differs from retained decision')
                else:
                    raw = archive.read(meta['gt_json_path'])
                if hashlib.sha256(raw).hexdigest() != meta['gt_sha256']:
                    raise ValueError('Source GT hash mismatch: ' + key)
                document = json.loads(raw)
                if document['name'] != key:
                    raise ValueError('GT document image identity mismatch')
                objects = [o for frame in document['frames'] for o in frame.get('objects', []) if o.get('box2d') is not None]
                if key in changes:
                    change = changes[key]
                    if objects[change['gt_index']]['category'] != change['new_class']:
                        raise ValueError('Retained GT class does not match decision')
                gt = [Box(ALIASES.get(o['category'], o['category']), tuple(o['box2d'][k] for k in ('x1', 'y1', 'x2', 'y2')), ignored=o.get('ignore') is True) for o in objects]
                predictions = [Box(b['class_canonical'], tuple(b['xyxy']), b['confidence']) for b in pred['boxes']]
                comparison = compare_edit_targets(predictions, gt, set(target['supported_classes']))
                primary = comparison['primary']
                if any(target[k] != v for k, v in primary.items()):
                    raise ValueError('Primary does not reproduce retained T04 v2: ' + key)
                row = {'review_index': number, 'image_id': key, 'split': 'Tune',
                       'GT_sha256': meta['gt_sha256'], 'primary_matches_received_target': True,
                       'corrected_GT_case': key in changes, **comparison}
                results.append(row)
                csv_row = {'review_index': number, 'image_id': key,
                           'primary_B_full': primary['B_full'], 'r2_B_full': comparison['r2_reference']['B_full'],
                           'delta_r2_minus_primary': comparison['delta_B_full_r2_minus_primary'],
                           'post_change_human_recount_required': key in changes}
                for method, result in (('primary', primary), ('r2', comparison['r2_reference'])):
                    for kind in KINDS:
                        csv_row[method + '_' + kind] = result['counts'].get(kind, 0)
                csv_rows.append(csv_row)
                if key in changes:
                    recount.append({'image_id': key, 'GT_sha256': meta['gt_sha256'],
                                    'machine_B_full_primary': primary['B_full'],
                                    'human_count_v2_after_change': '', 'human_reviewer': '',
                                    'reviewed_at': '', 'human_confirmation': '', 'notes': ''})
    for p, digest in {**before, **frozen_before}.items():
        if sha(p) != digest:
            raise ValueError('Read-only input/frozen artifact changed: ' + p)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    def dump(name, value):
        (out / name).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    primary_total = sum(r['primary_B_full'] for r in csv_rows)
    r2_total = sum(r['r2_B_full'] for r in csv_rows)
    summary = {'schema_version': 'm31.t04.policy_comparison.v1', 'created_at_utc': datetime.now(timezone.utc).isoformat(),
               'decision': config, 'reviewed_parent_records_used_for_sampling_only': 20,
               'Tune_images_compared': 20, 'primary_matches_received_targets': 20,
               'primary_total_B_full': primary_total, 'r2_total_B_full': r2_total,
               'delta_total_r2_minus_primary': r2_total - primary_total,
               'images_with_different_B_full': sum(r['primary_B_full'] != r['r2_B_full'] for r in csv_rows),
               'images_with_different_edit_assignments': sum(sorted(json.dumps(o, sort_keys=True) for o in r['primary']['operations']) != sorted(json.dumps(o, sort_keys=True) for o in r['r2_reference']['operations']) for r in results),
               'human_post_change_recounts_submitted': 0,
               'pending_recount_image_ids': sorted(changes),
               'no_Calib_Test_Pilot_comparison': True, 'no_model_fit_or_policy_selection': True,
               'T13_T14_frozen_bytes_unchanged': True,
               'input_sha256': before, 'frozen_artifact_sha256': frozen_before,
               'parent_review_sha256': sha(args.review), 'decision_sha256': sha(args.decision),
               'comparison_source_sha256': {p.name: sha(p) for p in (ROOT / 'tools/m31_t04_compare').glob('*.py')},
               'interpretation': 'Same 20 Tune images, diagnostic cost-definition comparison only; not evidence to choose the better-looking metric or a human recount.'}
    dump('comparison_summary.json', summary)
    dump('comparison_20_tune.json', results)
    (out / 'decision_record.json').write_bytes(Path(args.decision).read_bytes())
    for name, data in [('comparison_20_tune.csv', csv_rows), ('four_GT_post_change_review.csv', recount)]:
        with (out / name).open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=list(data[0]))
            writer.writeheader(); writer.writerows(data)
    body = ''.join('<tr>' + ''.join('<td>' + html.escape(str(r[k])) + '</td>' for k in ('review_index', 'image_id', 'primary_B_full', 'r2_B_full', 'delta_r2_minus_primary')) + '</tr>' for r in csv_rows)
    doc = '''<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Chốt matcher T-04 và đối chiếu R2</title><style>body{font:16px/1.6 Segoe UI,Arial;background:#eef3f7;color:#24364b}main{max-width:1050px;margin:24px auto;padding:28px;background:white}table{border-collapse:collapse;width:100%}td,th{padding:9px;border-bottom:1px solid #dce5ed;text-align:left}code{font:14px Consolas,monospace}h2{font-size:21px;color:#155875}</style><main><h1>Quyết định T-04 và đối chiếu R2</h1><p>Hoàng Nhật Anh chốt giữ primary pair_iou=0.50, keep_iou=0.75 và bốn GT Tune đã sửa của Hùng. Tín hiệu người đi bộ thuộc lớp traffic light theo quy ước dự án.</p><p>Đối chiếu R2 bốn lượt 0.10/0.50 chỉ là chẩn đoán riêng, không thay targets, fit model, chọn policy hoặc tính lại calibration. Ignore IoA giữ 0.50 như primary; đây là quy ước đối chiếu vì đoạn R2 không định nghĩa ignore.</p><h2>Kết quả máy tính trên 20 ảnh Tune đã chọn từ phiếu cũ</h2><p>Primary tái lập đúng cả 20 targets nhận được. Tổng primary: ''' + str(primary_total) + '''; R2: ''' + str(r2_total) + '''; chênh R2−primary: ''' + str(r2_total - primary_total) + '''. Đây không phải số công đã được người đếm lại, không phải so sánh trên Test.</p><table><tr><th>STT</th><th>Ảnh</th><th>Primary 0.50/0.75</th><th>R2 4 lượt</th><th>R2−primary</th></tr>''' + body + '''</table><h2>Việc còn cần</h2><p>Bốn ảnh đổi GT vẫn cần rà lại và điền số công thực sự quan sát. File four_GT_post_change_review.csv để trống các ô người rà; không tự chép số máy vào ô human_count. Không bắt rà lại cả 20 chỉ vì bổ sung hàm đối chiếu: primary và 16 GT còn lại không đổi.</p><p>Targets, estimator T-13, calibration/policy/release T-14 giữ nguyên byte và hash. Việc chốt taxonomy/parameters không thay thế review estimator hoặc xác nhận đếm tay. Khi bổ sung các xác nhận, lưu thành evidence mới; chỉ sinh targets và chạy lại T-13/T-14 nếu nội dung targets/predictor thay đổi.</p></main></html>'''
    (out / 'BAO_CAO_CHOT_MATCHER.html').write_text(doc, encoding='utf-8')
    print(json.dumps({k: summary[k] for k in ('Tune_images_compared', 'primary_matches_received_targets', 'primary_total_B_full', 'r2_total_B_full', 'delta_total_r2_minus_primary', 'images_with_different_B_full', 'T13_T14_frozen_bytes_unchanged')}, ensure_ascii=False, indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--decision', default=str(ROOT / 'configs/t04_matching_decision_20261203.json'))
    p.add_argument('--predictions', default=str(ROOT / 'reports/m31_t03/prelabels.jsonl'))
    p.add_argument('--t04-release', required=True)
    p.add_argument('--review', required=True)
    p.add_argument('--t02-archive', required=True)
    p.add_argument('--out', required=True)
    run(p.parse_args())


if __name__ == '__main__':
    main()
