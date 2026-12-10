"""Nghiem thu: chuoi PAL vong 1-5, va cac so Test suy ra duoc ma KHONG can GT Test."""
import json, hashlib, sys
from pathlib import Path
from collections import Counter
AR = Path('runs/pal_v223_archive'); OUT = Path(sys.argv[1])
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
jl = lambda p: [json.loads(l) for l in Path(p).read_text(encoding='utf-8').splitlines() if l.strip()]
res = {'rounds': {}}
S3 = {k: {r['image_id']: r for r in jl(AR/f'round{k}/p1/split_manifest.jsonl')} for k in range(1, 6)}
orig = {r['image_id']: r for r in jl(AR/'s3_original/split_manifest.jsonl')}
seen = set()
for k in range(1, 6):
    m = json.loads((AR/f'round{k}/p1/contract_manifest.json').read_text(encoding='utf-8'))
    s3 = S3[k]; cnt = Counter(r['split'] for r in s3.values())
    L = {i for i, r in s3.items() if r['split'] == 'pool' and r.get('labeled_round') is not None and r['labeled_round'] <= k}
    info = {'weights_sha256': m['weights_sha256'], 'S1_sha256': sha(AR/f'round{k}/p1/predictions.jsonl'),
            'S3_sha256': sha(AR/f'round{k}/p1/split_manifest.jsonl'), 'splits': dict(cnt), 'n_L': len(L),
            'n_S1': len(jl(AR/f'round{k}/p1/predictions.jsonl')),
            'S3_same_ids_as_original': set(s3) == set(orig),
            'split_unchanged_vs_original': all(orig[i]['split'] == r['split'] and orig[i]['group_id'] == r['group_id'] for i, r in s3.items())}
    sp = AR/f'round{k}/p3/selection.json'
    if sp.exists():
        sel = json.loads(sp.read_text(encoding='utf-8')); ids = sel['selected_ids']
        info.update({'selection_sha256': sha(sp), 'n_selected': len(ids), 'unique': len(set(ids)) == len(ids),
                     'all_unlabeled_pool': all(s3[i]['split'] == 'pool' and s3[i].get('labeled_round') is None for i in ids),
                     'disjoint_previous': not (set(ids) & seen),
                     'evidence_S1_matches': sel['evidence_sha256'].get('predictions.jsonl') == info['S1_sha256'],
                     'evidence_S3_matches': sel['split_manifest_sha256'] == info['S3_sha256'],
                     'source_model_matches': sel.get('source_model_sha256') == m['weights_sha256']})
        if k < 5:
            nxt = S3[k+1]
            newly = {i for i, r in nxt.items() if r.get('labeled_round') == k+1}
            info['next_round_labels_exactly_selection'] = newly == set(ids)
            info['next_round_only_labeled_round_changed'] = all(
                {a: b for a, b in nxt[i].items() if a != 'labeled_round'} == {a: b for a, b in s3[i].items() if a != 'labeled_round'} and
                (nxt[i].get('labeled_round') == s3[i].get('labeled_round') or i in ids) for i in s3)
        seen |= set(ids)
    else:
        fi = json.loads((AR/f'round{k}/p3/fit_ids.json').read_text(encoding='utf-8'))
        calib = {i for i, r in s3.items() if r['split'] == 'calib'}
        info.update({'final_fit_ids_eq_L': set(fi['clc_fit_ids']) == L, 'final_calib_eq_calib': set(fi['calib_holdout_ids']) == calib,
                     'fit_calib_test_disjoint': not (set(fi['clc_fit_ids']) & calib) and not (L & {i for i, r in s3.items() if r['split'] == 'test'})})
    for f in ('clc_params.json', 'pal_report.json', 'run_config.json'):
        if (AR/f'round{k}/p3/{f}').exists(): info[f + '_sha256'] = sha(AR/f'round{k}/p3/{f}')
    res['rounds'][k] = info
# Test: tu scores (khong GT)
ev = json.loads(Path('runs/ace_v2/test_eval.json').read_text(encoding='utf-8'))
sc = {r['image_id']: r for r in jl('runs/ace/scores.jsonl')}
test = [i for i, r in S3[5].items() if r['split'] == 'test']
rc = Counter(sc[i]['ace']['route_proxy'] if sc[i]['ace']['boxes'] else 'no_boxes' for i in test)
rt = ev['routing_table']
res['test_side'] = {
  'route_counts_from_scores': dict(rc), 'route_counts_in_test_eval': {k: v['n'] for k, v in rt.items()},
  'B_full_mean_overall_from_routes': sum(v['n']*v['B_full_mean'] for v in rt.values())/1000,
  'B_full_mean_round5_in_eval': ev['B_full_by_round']['5']['B_full_mean'],
  'round_S1_sha_match_archive': {k: ev['B_full_by_round'][str(k)]['s1_sha256'] == res['rounds'][k]['S1_sha256'] for k in range(1, 6)},
  'B_add_share_check': sum(v['n']*v['B_add_mean'] for v in rt.values()) / sum(v['n']*v['B_full_mean'] for v in rt.values()),
  'B_add_share_eval': ev['B_add_share'],
  'hint_counts_consistent': {t: (v['tp'] + v['fn']) for t, v in ev['review_hints_vs_ops'].items() if 'tp' in v},
  'q11_recheck': ev['q11']['rho'] >= 0.5 and ev['q11']['p'] < 0.01 and ev['q11']['rho_ci'][0] >= 0.5,
}
(OUT/'verify_pal_test.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
print(json.dumps(res, ensure_ascii=False, indent=1))
