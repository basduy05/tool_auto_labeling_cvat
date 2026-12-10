"""Nghiem thu correction_v1 tren Calib: tinh lai rho/MAE, bootstrap cap theo nhom cho chenh lech voi effort_score,
kiem pham vi GT da mo khi fit (chi L vong 5 + Calib)."""
import json, sys
from pathlib import Path
from collections import Counter
import numpy as np
sys.path.insert(0, '.')
from m31_core.correction import CorrectionEstimator
from m31_core.correction.estimator import identity, file_sha
OUT = Path(sys.argv[1]); B = Path('runs/pal_v223_archive/round5/p1')
man = json.loads((B/'contract_manifest.json').read_text(encoding='utf-8'))
est = CorrectionEstimator.load(Path('runs/correction_v1/estimator.json'), identity(man, file_sha('runs/ace/clc_params.json')))
rows = {r['image_id']: r for r in json.loads((OUT/'calib_rows.json').read_text(encoding='utf-8'))}
s1 = {}
for l in open(B/'predictions.jsonl', encoding='utf-8'):
    r = json.loads(l)
    if r['image_id'] in rows: s1[r['image_id']] = r
ids = sorted(rows)
P = {i: est.predict(s1[i])['estimates'] for i in ids}
def rank(x):
    x = np.asarray(x, float); o = np.argsort(x, kind='mergesort'); r = np.empty(len(x)); r[o] = np.arange(len(x))
    for v in np.unique(x):
        m = x == v
        if m.sum() > 1: r[m] = r[m].mean()
    return r
sp = lambda a, b: float(np.corrcoef(rank(a), rank(b))[0, 1])
tot = np.array([P[i]['total_edit_units'] for i in ids]); add = np.array([P[i]['add_boxes'] for i in ids])
bf = np.array([rows[i]['B_full'] for i in ids]); ba = np.array([rows[i]['B_add'] for i in ids]); ef = np.array([rows[i]['effort'] for i in ids])
g = np.array([rows[i]['group'] for i in ids]); ug = np.unique(g); idx = {u: np.where(g == u)[0] for u in ug}
rng = np.random.default_rng(31); d_full, d_add = [], []
for _ in range(2000):
    s = np.concatenate([idx[u] for u in rng.choice(ug, len(ug))])
    d_full.append(sp(tot[s], bf[s]) - sp(ef[s], bf[s])); d_add.append(sp(add[s], ba[s]) - sp(ef[s], ba[s]))
pc = lambda v: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]
S3 = {json.loads(l)['image_id']: json.loads(l) for l in open(B/'split_manifest.jsonl', encoding='utf-8') if l.strip()}
log = json.loads(Path('runs/correction_v1/gt_access_log.json').read_text(encoding='utf-8'))
def scope_ok(e):
    r = S3[e['image_id']]
    if e['scope'] == 'calib': return r['split'] == 'calib'
    return r['split'] == 'pool' and r.get('labeled_round') is not None and r['labeled_round'] <= 5
res = {'n': len(ids),
  'rho_total_vs_B_full': sp(tot, bf), 'rho_effort_vs_B_full': sp(ef, bf), 'diff_ci95': pc(d_full),
  'rho_add_vs_B_add': sp(add, ba), 'rho_effort_vs_B_add': sp(ef, ba), 'diff_add_ci95': pc(d_add),
  'mae_total': float(np.mean(np.abs(tot - bf))), 'bias_total': float(np.mean(tot - bf)), 'mae_add': float(np.mean(np.abs(add - ba))),
  'mae_total_median_L_19': float(np.mean(np.abs(19 - bf))),
  'gt_log_scopes': dict(Counter(e['scope'] for e in log)), 'gt_log_all_in_scope': all(scope_ok(e) for e in log),
  'gt_log_sha_eq_s3': all(S3[e['image_id']]['gt_sha256'] == e['gt_sha256'] for e in log),
  'gt_log_has_test_or_unlabeled': any(not scope_ok(e) for e in log)}
pred = {i: {'total': float(P[i]['total_edit_units']), 'add': float(P[i]['add_boxes'])} for i in ids}
(OUT/'calib_correction_pred.json').write_text(json.dumps(pred), encoding='utf-8')
(OUT/'verify_correction.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
print(json.dumps(res, ensure_ascii=False, indent=1))
