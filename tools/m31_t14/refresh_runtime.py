"""Version a runtime guard fix without refitting/recalibrating or reselecting policy."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path

from m31_core.ml_estimator import file_sha
from m31_core.release import load_release
from m31_core.metadata import load_metadata_manifest, join_metadata
from tools.m31_t13.dataset import read_rows
from tools.m31_t14.run import dump, dump_rows, ROOT


def refresh(source, out, estimator, metadata_manifest, predictions):
    source, out = Path(source), Path(out)
    old = json.loads((source / 'release_manifest.json').read_text(encoding='utf-8'))
    # Verify original artifact evidence, including exact original runtime snapshot.
    for name, value in old['artifacts'].items():
        if name not in ('calibration.json', 'policy.json') or file_sha(source / name) != value['sha256']:
            raise ValueError('Original calibration/policy checksum mismatch')
    for relative, digest in old['source_sha256'].items():
        if relative not in ('m31_core/conformal.py', 'm31_core/release.py') or file_sha(source / 'runtime_source' / relative) != digest:
            raise ValueError('Original runtime source snapshot mismatch')
    if file_sha(estimator) != old['estimator']['sha256']:
        raise ValueError('Estimator changed: must recalibrate a new experiment')
    out.mkdir(parents=True, exist_ok=False)
    for p in source.iterdir():
        if p.is_file():
            (out / p.name).write_bytes(p.read_bytes())
    current = {p: file_sha(ROOT / p) for p in old['source_sha256']}
    if current['m31_core/conformal.py'] != old['source_sha256']['m31_core/conformal.py']:
        raise ValueError('Conformal algorithm changed; runtime-only refresh refused')
    manifest = {**old, 'release_id': old['release_id'] + '_runtime_r1', 'source_sha256': current,
                'runtime_revision': {'version': 'r1', 'created_at_utc': datetime.now(timezone.utc).isoformat(),
                                     'parent_manifest_sha256': file_sha(source / 'release_manifest.json'),
                                     'reason': 'Handle malformed boxes=None through Manual instead of raising in the post-audit scope guard.',
                                     'predictor_unchanged': True, 'calibration_bytes_unchanged': True,
                                     'policy_bytes_unchanged': True, 'calibration_or_policy_selection_rerun': False,
                                     'revision_tool_sha256': file_sha(Path(__file__))}}
    dump(out / 'release_manifest.json', manifest)
    for relative in current:
        target = out / 'runtime_source' / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / relative).read_bytes())
    consumer = load_release(out / 'release_manifest.json', estimator)
    if file_sha(metadata_manifest) != old['target_inputs']['manifest'] or file_sha(predictions) != old['target_inputs']['prelabels']:
        raise ValueError('Runtime replay input hash mismatch')
    meta = load_metadata_manifest(metadata_manifest)
    previous = {r['image_id']: r for r in read_rows(source / 'tune_runtime_audit.jsonl')}
    replay = []
    import jsonschema
    validator = jsonschema.Draft202012Validator(json.loads((ROOT / old['schema']['path']).read_text(encoding='utf-8')))
    for pred in read_rows(predictions):
        if meta[pred['image_id']]['split'] != 'Tune':
            continue
        metadata, reasons = join_metadata(pred, meta)
        if reasons:
            raise ValueError('Runtime replay metadata mismatch')
        row = consumer.audit(pred, metadata)
        validator.validate(row)
        parent = previous[row['image_id']]
        comparable = {**row, 'artifact_versions': {**row['artifact_versions'], 'release_id': old['release_id']}}
        if comparable != parent:
            raise ValueError('Runtime-only fix changed a valid Tune prediction; requires a different revision protocol')
        replay.append(row)
    if len(replay) != len(previous):
        raise ValueError('Runtime replay coverage mismatch')
    dump_rows(out / 'tune_runtime_audit.jsonl', replay)
    runtime = json.loads((out / 'runtime_checks.json').read_text(encoding='utf-8'))
    runtime.update(runtime_revision='r1', replay_matches_parent_except_release_id=True,
                   routes=dict(Counter(r['route'] for r in replay)))
    dump(out / 'runtime_checks.json', runtime)
    print(json.dumps({'out': str(out), 'release_id': manifest['release_id'], 'calibration_and_policy_unchanged': True}, indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--estimator', default=str(ROOT / 'artifacts/m31_t13_v3/estimator.pkl'))
    p.add_argument('--manifest', required=True)
    p.add_argument('--predictions', default=str(ROOT / 'reports/m31_t03/prelabels.jsonl'))
    args = p.parse_args()
    refresh(args.source, args.out, args.estimator, args.manifest, args.predictions)


if __name__ == '__main__':
    main()
