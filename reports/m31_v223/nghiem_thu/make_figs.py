"""Ve hinh cho bien ban nghiem thu tu cac file kiem lai (out/) va test_eval.json."""
import json, sys, shutil
from pathlib import Path
import numpy as np
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
D = Path('reports/m31_v223/nghiem_thu'); O = D/'out'; H = D/'hinh'; H.mkdir(exist_ok=True)
C1, C2, C3 = '#257de0', '#f47230', '#00b894'; INK, INK2, GRID = '#191919', '#666666', '#e7e7e7'
plt.rcParams.update({'font.size': 10, 'axes.edgecolor': INK2, 'axes.labelcolor': INK2, 'xtick.color': INK2, 'ytick.color': INK2,
                     'axes.spines.top': False, 'axes.spines.right': False, 'axes.grid': True, 'grid.color': GRID, 'grid.linewidth': .6,
                     'axes.axisbelow': True, 'figure.dpi': 140, 'savefig.bbox': 'tight', 'text.color': INK})
rows = json.loads((O/'calib_rows.json').read_text(encoding='utf-8'))
rc = json.loads((O/'recompute_calib.json').read_text(encoding='utf-8'))
vc = json.loads((O/'verify_correction.json').read_text(encoding='utf-8'))
ev = json.loads(Path('runs/ace_v2/test_eval.json').read_text(encoding='utf-8'))
ROUTES = [('Full-assisted', C1), ('Hybrid-assisted', C2), ('Manual', C3)]

# 1. scatter effort vs B_full Calib
fig, ax = plt.subplots(figsize=(6.4, 4.2))
for name, c in ROUTES:
    sel = [r for r in rows if r['route'] == name]
    ax.scatter([r['effort'] for r in sel], [r['B_full'] for r in sel], s=14, color=c, alpha=.75, edgecolors='white', linewidths=.6, label=f'{name} (n={len(sel)})')
t50, t85 = rc['thresholds_policy']
for t, lab in ((t50, 't50'), (t85, 't85')):
    ax.axvline(t, color=INK2, lw=1, ls='--'); ax.text(t, 0.5, f' {lab}={t:.2f}', color=INK2, fontsize=8, va='bottom')
ax.set_xlabel('effort_score (= expected_fp)'); ax.set_ylabel('B_full thật (matcher T-04)')
ax.set_title(f"Calib 500: effort_score so với B_full, ρ = {rc['spearman']['effort_vs_B_full']:.3f}", loc='left', fontsize=10)
ax.legend(frameon=False, fontsize=8, loc='upper right'); fig.savefig(H/'h1_calib_effort_vs_bfull.png'); plt.close(fig)

# 2. model vs manual by route
fig, ax = plt.subplots(figsize=(6.4, 3.6)); x = np.arange(3); w = .36
rt = rc['routing_calib']
e = [rt[n]['B_full_mean'] for n, _ in ROUTES]; m = [rt[n]['redraw_mean'] for n, _ in ROUTES]
ax.bar(x-w/2-.01, e, w, color=C1, label='Sửa pre-label (B_full TB)'); ax.bar(x+w/2+.01, m, w, color=C2, label='Vẽ lại toàn bộ (số box GT TB)')
for i in range(3):
    ax.text(x[i]-w/2, e[i]+.4, f'{e[i]:.1f}', ha='center', fontsize=8, color=INK); ax.text(x[i]+w/2, m[i]+.4, f'{m[i]:.1f}', ha='center', fontsize=8, color=INK)
ax.set_xticks(x, [f"{n}\n(n={rt[n]['n']})" for n, _ in ROUTES]); ax.set_ylabel('edit-unit / ảnh'); ax.grid(axis='x', visible=False)
ax.set_title('Calib 500: công sửa pre-label so với vẽ lại, theo route', loc='left', fontsize=10); ax.legend(frameon=False, fontsize=8)
fig.savefig(H/'h2_calib_model_vs_manual.png'); plt.close(fig)

# 3. reliability Calib (recompute)
fig, ax = plt.subplots(figsize=(4.6, 4.2))
ax.plot([0, 1], [0, 1], color=INK2, lw=1, ls='--', label='hoàn hảo')
for key, c, lab in (('reliability_p_tp', C1, f"p_tp (Brier {rc['brier']['p_tp']:.3f}, ECE {rc['brier']['ece_p_tp']:.3f})"),
                    ('reliability_conf', C2, f"conf thô (Brier {rc['brier']['raw_conf']:.3f}, ECE {rc['brier']['ece_conf']:.3f})")):
    t = rc[key]; ax.plot([b[2] for b in t], [b[3] for b in t], marker='o', ms=5, lw=2, color=c, label=lab)
ax.set_xlabel('xác suất dự đoán'); ax.set_ylabel('tỷ lệ TP thật'); ax.set_xlim(0, 1); ax.set_ylim(0, 1)
ax.set_title(f"Hiệu chuẩn trên Calib ({rc['brier']['n_boxes']:,} box)".replace(',', '.'), loc='left', fontsize=10); ax.legend(frameon=False, fontsize=7.5, loc='upper left')
fig.savefig(H/'h3_calib_reliability.png'); plt.close(fig)

# 4. rho comparison with CI (Test, from test_eval)
sp = ev['spearman']
items = [('effort_score (ACE)', sp['effort_score']['B_full']), ('baseline n_pred', sp['n_pred']['B_full']), ('baseline 1 − conf TB', sp['one_minus_mean_conf']['B_full'])]
fig, ax = plt.subplots(figsize=(6.4, 2.6))
for i, (lab, d) in enumerate(items):
    lo, hi = d['ci95_group'] if 'ci95_group' in d else d.get('ci', [d['rho'], d['rho']])
    ax.plot([lo, hi], [i, i], color=C1 if i == 0 else INK2, lw=2); ax.plot(d['rho'], i, 'o', ms=8, color=C1 if i == 0 else INK2, mec='white', mew=1.5)
    ax.text(hi + .01, i, f"{d['rho']:.3f}", va='center', fontsize=8)
ax.axvline(.5, color='#dc3c3d', lw=1, ls='--'); ax.text(.505, -.35, 'ngưỡng Q11 = 0,5', color=INK2, fontsize=8)
ax.set_yticks(range(3), [l for l, _ in items]); ax.invert_yaxis(); ax.set_xlim(.2, 1); ax.set_xlabel('ρ Spearman với B_full (CI 95% bootstrap theo nhóm)')
ax.set_title('Test 1.000 ảnh: ACE so với baseline', loc='left', fontsize=10); ax.grid(axis='y', visible=False)
fig.savefig(H/'h4_test_rho_ci.png'); plt.close(fig)

# 5. B_full by round
br = ev['B_full_by_round']; ks = sorted(br, key=int)
fig, ax = plt.subplots(figsize=(6.4, 3.2))
mu = [br[k]['B_full_mean'] for k in ks]; lo = [br[k]['ci95_group'][0] for k in ks]; hi = [br[k]['ci95_group'][1] for k in ks]
ax.errorbar([int(k) for k in ks], mu, yerr=[np.subtract(mu, lo), np.subtract(hi, mu)], fmt='o-', color=C1, lw=2, ms=7, capsize=4, mec='white', mew=1.5)
for k, v in zip(ks, mu): ax.text(int(k)+.08, v, f'{v:.2f}', fontsize=8, va='bottom')
ax.set_xticks([int(k) for k in ks], [f'vòng {k}\n(L={250*int(k)})' for k in ks]); ax.set_ylabel('B_full TB / ảnh Test')
ax.set_title('Công sửa pre-label trên Test theo vòng PAL (CI theo nhóm chồng nhau)', loc='left', fontsize=10)
fig.savefig(H/'h5_test_bfull_by_round.png'); plt.close(fig)

# 6. hints precision / recall
hv = ev['review_hints_vs_ops']; names = ['suspected_spurious', 'class_conflict', 'localization_mismatch']
fig, ax = plt.subplots(figsize=(6.4, 3.0)); y = np.arange(3); h = .36
pr = [hv[n]['precision'] for n in names]; re = [hv[n]['recall'] for n in names]
ax.barh(y-h/2-.01, pr, h, color=C1, label='precision'); ax.barh(y+h/2+.01, re, h, color=C2, label='recall')
for i in range(3):
    ax.text(pr[i]+.01, y[i]-h/2, f'{pr[i]:.2f}', va='center', fontsize=8); ax.text(re[i]+.01, y[i]+h/2, f'{re[i]:.2f}', va='center', fontsize=8)
ax.set_yticks(y, names); ax.invert_yaxis(); ax.set_xlim(0, .7); ax.grid(axis='y', visible=False)
ax.set_title('Test: gợi ý theo box so với thao tác thật của matcher', loc='left', fontsize=10); ax.legend(frameon=False, fontsize=8, loc='lower right')
fig.savefig(H/'h6_test_hints.png'); plt.close(fig)

# 7. correction_v1 vs effort (Calib) MAE
pred = json.loads((O/'calib_correction_pred.json').read_text(encoding='utf-8'))
fig, ax = plt.subplots(figsize=(4.6, 4.2))
bf = np.array([r['B_full'] for r in rows]); pt = np.array([pred[r['image_id']]['total'] for r in rows])
ax.scatter(pt, bf, s=12, color=C1, alpha=.6, edgecolors='white', linewidths=.5)
mx = max(bf.max(), pt.max()) + 2; ax.plot([0, mx], [0, mx], color=INK2, lw=1, ls='--')
ax.set_xlabel('correction_v1: tổng thao tác dự đoán'); ax.set_ylabel('B_full thật')
ax.set_title(f"Calib: correction_v1, MAE {vc['mae_total']:.2f}, bias {vc['bias_total']:+.2f}", loc='left', fontsize=10)
fig.savefig(H/'h7_calib_correction_v1.png'); plt.close(fig)
for f in ('fig_reliability.png', 'fig_effort_vs_bfull.png', 'fig_bfull_by_round.png'):
    shutil.copy(Path('runs/ace_v2')/f, H/('goc_test_' + f))
print(sorted(p.name for p in H.iterdir()))
