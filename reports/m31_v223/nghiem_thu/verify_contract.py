"""Nghiem thu: scores co --policy bo khoa 'ace' == baseline tung dong; khoi ace hop le schema; route khop nguong; checkpoint sha."""
import json, hashlib, sys
from pathlib import Path
import jsonschema
OUT = Path(sys.argv[1])
pol = json.loads(Path('runs/ace/effort_policy.json').read_text(encoding='utf-8'))
t50, t85 = pol['effort']['thresholds']['t50'], pol['effort']['thresholds']['t85']
schema = json.loads(Path('m31/schema/ace_v1/score.schema.json').read_text(encoding='utf-8'))
V = jsonschema.Draft202012Validator(schema) if '2020' in schema.get('$schema', '') else jsonschema.Draft7Validator(schema)
base = Path('runs/ace/baseline_scores.jsonl').read_text(encoding='utf-8').splitlines()
pal = Path('runs/ace/scores.jsonl').read_text(encoding='utf-8').splitlines()
n = same = valid = route_ok = 0; dec_ok = True
for b, s in zip(base, pal):
    r = json.loads(s); a = r.pop('ace'); n += 1
    same += json.dumps(r, ensure_ascii=False) == json.dumps(json.loads(b), ensure_ascii=False)
    try:
        V.validate(a); valid += 1
    except Exception as e:
        pass
    e = a['effort_score']
    exp = 'Manual' if not a['boxes'] else ('Full-assisted' if e < t50 else 'Hybrid-assisted' if e < t85 else 'Manual')
    route_ok += a['route_proxy'] == exp
    dec_ok &= a['decision'] == ['review'] and a['effort_validated'] is False
res = {'n_lines': n, 'n_base': len(base), 'records_equal_after_removing_ace': same, 'ace_schema_valid': valid,
       'route_consistent_with_thresholds': route_ok, 'all_decision_review_and_not_validated': bool(dec_ok),
       'checkpoint_sha256': hashlib.sha256(Path('runs/pal_v223_archive/round5/checkpoint/last.pt').read_bytes()).hexdigest()}
(OUT/'verify_contract.json').write_text(json.dumps(res, indent=1), encoding='utf-8'); print(json.dumps(res, indent=1))
