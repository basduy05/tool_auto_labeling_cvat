"""Nghiem thu: tinh lai DOC LAP cac chi so ACE tren Calib (khong dung m31_core/ace, khong dung edit_targets).
Chi doc GT Calib (S3 split == calib). Khong doc GT Test hay Pool.
Dau vao: S1/S3 vong 5 (archive), runs/ace/scores.jsonl, runs/ace/effort_policy.json, runs/ace/calib_bfull.jsonl.
"""
import json, sys, hashlib
from pathlib import Path
import numpy as np
from scipy.optimize import linear_sum_assignment

A = Path('runs/pal_v223_archive/round5/p1'); GT = Path('runs/pal_v223_archive/final_round5/data_root')
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
jl = lambda p: [json.loads(l) for l in Path(p).read_text(encoding='utf-8').splitlines() if l.strip()]
man = json.loads((A/'contract_manifest.json').read_text(encoding='utf-8')); CLS = set(man['class_names'])
s3 = {r['image_id']: r for r in jl(A/'split_manifest.jsonl')}
s1 = {r['image_id']: r for r in jl(A/'predictions.jsonl')}
sc = {r['image_id']: r for r in jl('runs/ace/scores.jsonl')}
pol = json.loads(Path('runs/ace/effort_policy.json').read_text(encoding='utf-8'))
ref = {r['image_id']: r for r in jl('runs/ace/calib_bfull.jsonl')}
calib = sorted(i for i, r in s3.items() if r['split'] == 'calib')

def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - ix*iy
    return ix*iy/u if u > 0 else 0.0
def area(b): return (b[2]-b[0]) > 0 and (b[3]-b[1]) > 0

def my_ops(preds, gts, pair=0.5, keep=0.75):
    P = [p for p in preds if area(p['xyxy']) and p['class_name'] in CLS]
    G = [g for g in gts if area(g['xyxy']) and g['class_name'] in CLS and not g.get('ignore')]
    c = dict(TP=0, delete=0, add=0, relabel=0, resize=0, both=0)
    M = np.array([[iou(p['xyxy'], g['xyxy']) for g in G] for p in P]).reshape(len(P), len(G))
    S = np.where(M >= pair, M, 0.0); mp, mg = set(), set()
    if S.size:
        for r, k in zip(*linear_sum_assignment(S, maximize=True)):
            if S[r, k] <= 0: continue
            mp.add(r); mg.add(k); same = P[r]['class_name'] == G[k]['class_name']; good = S[r, k] >= keep
            c['TP' if same and good else 'resize' if same else 'relabel' if good else 'both'] += 1
    c['delete'] = len(P) - len(mp); c['add'] = len(G) - len(mg)
    c['B_full'] = c['delete'] + c['relabel'] + c['resize'] + 2*c['both'] + c['add']
    c['B_add'] = c['add']; c['B_visible'] = c['B_full'] - c['add']; c['n_gt'] = len(G)
    return c

def greedy_tp(preds, gts, thr=0.5):  # cung lop, 1-1, tham theo conf
    y = {}
    for cls in {p['class_name'] for p in preds}:
        ps = sorted([p for p in preds if p['class_name'] == cls], key=lambda p: -p['conf'])
        gs = [g for g in gts if g['class_name'] == cls and not g.get('ignore')]; used = [False]*len(gs)
        for p in ps:
            best, j = -1, -1
            for k, g in enumerate(gs):
                if not used[k]:
                    v = iou(p['xyxy'], g['xyxy'])
                    if v > best: best, j = v, k
            if j >= 0 and best >= thr: used[j] = True; y[p['box_id']] = 1
            else: y[p['box_id']] = 0
    return y

def rank(x):
    x = np.asarray(x, float); o = np.argsort(x, kind='mergesort'); r = np.empty(len(x)); r[o] = np.arange(len(x))
    for v in np.unique(x):
        m = x == v
        if m.sum() > 1: r[m] = r[m].mean()
    return r
def spearman(a, b): ra, rb = rank(a), rank(b); return float(np.corrcoef(ra, rb)[0, 1])

rows, bp, bc, by, mism = [], [], [], [], []
for iid in calib:
    r3 = s3[iid]; gp = GT/r3['gt_path']; raw = gp.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == r3['gt_sha256'], iid
    gts = json.loads(raw)['boxes']; preds = s1[iid]['boxes']
    c = my_ops(preds, gts)
    rf = ref[iid]
    if (c['B_full'], c['add'], c['delete'], c['relabel'], c['resize'], c['both']) != (rf['B_full'], rf['counts']['add'], rf['counts']['delete'], rf['counts']['relabel'], rf['counts']['resize'], rf['counts']['both']):
        mism.append(iid)
    a = sc[iid]['ace']
    rows.append(dict(image_id=iid, group=r3['group_id'], effort=a['effort_score'], route=a['route_proxy'],
                     proxy=a['effort_proxy'], n_pred=len(preds), mean_conf=float(np.mean([p['conf'] for p in preds])) if preds else None,
                     quality=sc[iid].get('quality_score'), **c))
    ptp = {b['box_id']: b['p_tp'] for b in sc[iid]['boxes']}
    for bid, yy in greedy_tp(preds, gts).items():
        if ptp.get(bid) is not None:
            bp.append(ptp[bid]); bc.append(next(p['conf'] for p in preds if p['box_id'] == bid)); by.append(yy)

eff = np.array([r['effort'] for r in rows]); bf = np.array([r['B_full'] for r in rows])
withbox = np.array([r['n_pred'] > 0 for r in rows])
t50, t85 = np.percentile(eff[withbox], 50), np.percentile(eff[withbox], 85)

def boot(a, b, groups, n=2000, seed=31):
    rng = np.random.default_rng(seed); g = np.array(groups); ug = np.unique(g); idx = {u: np.where(g == u)[0] for u in ug}; out = []
    for _ in range(n):
        s = np.concatenate([idx[u] for u in rng.choice(ug, len(ug))]); out.append(spearman(np.asarray(a)[s], np.asarray(b)[s]))
    return [float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))]

def ece(p, y, bins=10):
    p, y = np.asarray(p), np.asarray(y); e = 0; tab = []
    edges = np.linspace(0, 1, bins+1)
    for k in range(bins):
        m = (p >= edges[k]) & ((p < edges[k+1]) if k < bins-1 else (p <= edges[k+1]))
        if m.any(): e += m.mean()*abs(p[m].mean()-y[m].mean()); tab.append([float(edges[k]), int(m.sum()), float(p[m].mean()), float(y[m].mean())])
    return float(e), tab

groups = [r['group'] for r in rows]
res = {
  'n_calib': len(rows), 'bfull_mismatch_vs_ace_bfull': len(mism), 'mismatch_ids': mism[:10],
  'B_full_total': int(bf.sum()), 'B_add_total': int(sum(r['add'] for r in rows)),
  'counts_total': {k: int(sum(r[k] for r in rows)) for k in ('TP','delete','add','relabel','resize','both')},
  'thresholds_recomputed': [float(t50), float(t85)], 'thresholds_policy': [pol['effort']['thresholds']['t50'], pol['effort']['thresholds']['t85']],
  'spearman': {
     'effort_vs_B_full': spearman(eff, bf), 'effort_vs_B_full_ci': boot(eff, bf, groups),
     'effort_vs_B_visible': spearman(eff, [r['B_visible'] for r in rows]),
     'effort_vs_B_add': spearman(eff, [r['B_add'] for r in rows]),
     'n_pred_vs_B_full': spearman([r['n_pred'] for r in rows], bf),
     'n_pred_vs_B_full_ci': boot([r['n_pred'] for r in rows], bf, groups),
  },
  'brier': {'n_boxes': len(by), 'p_tp': float(np.mean((np.array(bp)-np.array(by))**2)), 'raw_conf': float(np.mean((np.array(bc)-np.array(by))**2)),
            'ece_p_tp': ece(bp, by)[0], 'ece_conf': ece(bc, by)[0], 'mean_p_tp': float(np.mean(bp)), 'tp_rate': float(np.mean(by))},
}
route = {}
for name in ('Full-assisted', 'Hybrid-assisted', 'Manual'):
    sel = [r for r in rows if r['route'] == name]
    route[name] = {'n': len(sel), 'B_full_mean': float(np.mean([r['B_full'] for r in sel])), 'B_full_median': float(np.median([r['B_full'] for r in sel])),
                   'B_add_mean': float(np.mean([r['B_add'] for r in sel])), 'redraw_mean': float(np.mean([r['n_gt'] for r in sel])),
                   'share_edit_cheaper': float(np.mean([r['B_full'] < r['n_gt'] for r in sel]))}
res['routing_calib'] = route
res['policy_totals'] = {'redraw_all': int(sum(r['n_gt'] for r in rows)), 'edit_all': int(bf.sum()),
    'route_manual_redraw': int(sum(r['n_gt'] if r['route']=='Manual' else r['B_full'] for r in rows)),
    'oracle': int(sum(min(r['n_gt'], r['B_full']) for r in rows))}
res['reliability_p_tp'] = ece(bp, by)[1]; res['reliability_conf'] = ece(bc, by)[1]
(OUT/'recompute_calib.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
(OUT/'calib_rows.json').write_text(json.dumps(rows), encoding='utf-8')
print(json.dumps({k: v for k, v in res.items() if not k.startswith('reliab')}, ensure_ascii=False, indent=1))
