"""Nghiem thu: kiem lai lock ACE, code, file, GT Test access log (khong mo noi dung GT)."""
import json, hashlib, subprocess, sys
from pathlib import Path
R = Path('.')
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
out = {}
for tag, d in (('v1','runs/ace'),('v2','runs/ace_v2')):
    L = json.loads((R/d/'ace_lock.json').read_text(encoding='utf-8'))
    res = {'lock_sha256': sha(R/d/'ace_lock.json'), 'locked_at_utc': L['locked_at_utc'], 'git_head': L['git_head'], 'git_dirty': L['git_dirty']}
    res['files_ok'] = {k: sha(v['path']) == v['sha256'] for k, v in L['files'].items()}
    code = {}
    for p, h in L['code'].items():
        head = hashlib.sha256(subprocess.run(['git','show',f'HEAD:{p}'],capture_output=True).stdout).hexdigest()
        work = sha(p)
        code[p] = {'lock_eq_HEAD': head == h, 'lock_eq_worktree': work == h}
    res['code_all_eq_HEAD'] = all(c['lock_eq_HEAD'] for c in code.values())
    res['code_all_eq_worktree'] = all(c['lock_eq_worktree'] for c in code.values())
    res['code_mismatch'] = [p for p, c in code.items() if not (c['lock_eq_HEAD'] and c['lock_eq_worktree'])]
    log = (R/d/'test_gt_access.log').read_text(encoding='utf-8').splitlines()
    hdr = log[0]; rows = [l.split('\t') for l in log[1:] if l.strip()]
    res['log_header'] = hdr
    res['log_lock_matches'] = ('lock=' + res['lock_sha256']) in hdr
    s3 = {}
    for l in Path(L['files']['split_manifest']['path']).read_text(encoding='utf-8').splitlines():
        if l.strip():
            r = json.loads(l); s3[r['image_id']] = r
    ids = [r[0] for r in rows]
    res['log_n'] = len(rows)
    res['log_all_test'] = all(s3[i]['split'] == 'test' for i in ids)
    res['log_gt_sha_eq_s3'] = sum(s3[i].get('gt_sha256') == r[2] for i, r in zip(ids, rows))
    res['n_test_in_s3'] = sum(1 for r in s3.values() if r['split'] == 'test')
    ev = json.loads((R/d/'test_eval.json').read_text(encoding='utf-8'))
    res['test_eval_sha256'] = sha(R/d/'test_eval.json')
    res['test_eval_lock_field'] = ev.get('lock_sha256')
    out[tag] = res
json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
