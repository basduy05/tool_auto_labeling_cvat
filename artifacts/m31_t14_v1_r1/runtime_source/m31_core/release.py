"""Opt-in T-14 release consumer. API/CLI/widget integration remains T-15.

Preserves the pinned T13 predictor, raw boxes, QC, and box-score semantics.
Loading errors fail closed before inference; audit incompatibility yields Manual.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path

from m31_core.conformal import nonnegative, predict_interval, validate_calibration
from m31_core.features import canonical_digest
from m31_core.guards import reject_ground_truth
from m31_core.ml_estimator import file_sha, load_estimator, ROOT
from m31_core.router_rules import load_rules, rules_digest


def validate_policy(policy):
    if not isinstance(policy, dict) or policy.get('schema_version') != 'm31.policy.v1':
        raise ValueError('Unsupported policy schema')
    ratio = policy.get('max_upper_to_estimated_manual_ratio')
    if ratio is not None:
        nonnegative(ratio, 'max_upper_to_estimated_manual_ratio')
        if not 0 < ratio <= 1:
            raise ValueError('Invalid assisted cost ratio')
    if policy.get('qc_required') is not True or policy.get('fallback') != 'Manual':
        raise ValueError('Policy must preserve mandatory QC and Manual fallback')
    if policy.get('scope_id') != 'bdd10' or policy.get('routes') != ['Full-assisted', 'Hybrid-assisted', 'Manual']:
        raise ValueError('Unsupported policy scope/routes')
    if not policy.get('policy_id') or not isinstance(policy.get('thresholds'), dict):
        raise ValueError('Missing policy identity/thresholds')
    expected_id = 'policy_' + canonical_digest({k: v for k, v in policy.items() if k != 'policy_id'})[:20]
    if policy['policy_id'] != expected_id:
        raise ValueError('Policy content identity mismatch')


def apply_policy(base, calibration, policy):
    """Apply fixed interval and image-level guard; no GT and no box mutation."""
    reject_ground_truth(base)
    validate_calibration(calibration)
    validate_policy(policy)
    out = deepcopy(base)
    out['qc_flag'] = True
    versions = out['artifact_versions']
    versions.update(calibration_id=calibration['calibration_id'], policy_id=policy['policy_id'])
    # Replace obsolete draft/review assertions without changing historical files.
    obsolete = {'draft_policy_pending_tune_review', 'exploratory_t04_human_review_pending', 'uncalibrated_ml_mode'}
    out['reasons'] = [r for r in out['reasons'] if r not in obsolete]
    out['reasons'].append('t14_fixed_policy_candidate_pending_peer_review')
    if out['score_kind'] == 'ml_uncalibrated':
        out['reasons'].append('box_probability_not_calibrated_by_burden_conformal')
    out['interval'] = None
    out['interval_status'] = 'uncalibrated'
    compatible = (versions.get('estimator_id') == calibration['estimator_id'] == policy['estimator_id'] and
                  versions.get('estimator_sha256') == calibration['estimator_sha256'] == policy['estimator_sha256'] and
                  versions.get('feature_schema_sha256') == calibration['feature_schema_sha256'] and
                  versions.get('rules_sha256') == calibration['rules_sha256'] == policy['rules_sha256'] and
                  versions.get('scope_id') == policy['scope_id'])
    if not compatible:
        out['route'] = 'Manual'
        out['reasons'].append('calibration_predictor_or_scope_mismatch')
    elif out['score_kind'] != 'ml_uncalibrated':
        out['route'] = 'Manual'
        out['reasons'].append('no_calibration_for_heuristic_predictor')
    else:
        out['interval'] = predict_interval(out['expected_edit_burden'], calibration)
        out['interval_status'] = 'calibrated' if out['interval'] is not None else 'uncalibrated'
        count = out.get('estimated_n_gt_supported')
        ratio = policy['max_upper_to_estimated_manual_ratio']
        eligible = (out['interval'] is not None and count is not None and
                    nonnegative(count, 'Nhat') > 0 and ratio is not None and
                    out['interval'][1] <= ratio * count)
        if not eligible:
            out['route'] = 'Manual'
            out['reasons'].append('t14_upper_burden_guard_or_calibration_unavailable')
    if out['route'] == 'Manual':
        for box in out['box_decisions']:
            box['action'] = 'review'
    # Existing Manual safety decisions are never promoted to assisted.
    # Calibrating B_full does not calibrate P(TP): score_kind stays unchanged.
    out['reasons'] = list(dict.fromkeys(out['reasons']))
    return out


@dataclass
class T14Release:
    estimator: object
    calibration: dict
    policy: dict
    manifest: dict

    def audit(self, prediction, image_metadata=None, input_reasons=None, widget_bundle_sha256=None):
        reject_ground_truth(prediction)
        reject_ground_truth(image_metadata)
        base = self.estimator.audit(prediction, image_metadata=image_metadata,
                                    input_reasons=input_reasons,
                                    widget_bundle_sha256=widget_bundle_sha256)
        boxes = prediction.get('boxes') if isinstance(prediction, dict) else None
        if isinstance(boxes, list) and any(not b.get('in_supported_scope', False) for b in boxes if isinstance(b, dict)):
            base['route'] = 'Manual'
            base['expected_edit_burden'] = None
            base['reasons'].append('t14_out_of_scope_class_manual')
        out = apply_policy(base, self.calibration, self.policy)
        out['artifact_versions'].update(release_id=self.manifest['release_id'],
                                       release_status=self.manifest['status'])
        return out


def load_release(manifest_path, estimator_path):
    """Read only a trusted local, checksum-pinned candidate. Never auto-fit."""
    path = Path(manifest_path)
    manifest = json.loads(path.read_text(encoding='utf-8'))
    if manifest.get('schema_version') != 'm31.release_manifest.v1':
        raise ValueError('Unsupported release manifest')
    if manifest.get('status') != 'candidate_pending_T13_and_T14_peer_review':
        raise ValueError('Unsupported candidate review status')
    # Fixed local names avoid accepting a traversal path from a manifest.
    artifacts = {}
    for name in ('calibration.json', 'policy.json'):
        target = path.parent / name
        if file_sha(target) != manifest['artifacts'][name]['sha256']:
            raise ValueError('Release artifact checksum mismatch: ' + name)
        artifacts[name] = json.loads(target.read_text(encoding='utf-8'))
    c, p = artifacts['calibration.json'], artifacts['policy.json']
    validate_calibration(c)
    validate_policy(p)
    model = load_estimator(estimator_path)
    identity = manifest['estimator']
    if model.artifact_sha256 != identity['sha256'] or model.bundle['estimator_id'] != identity['id']:
        raise ValueError('Release estimator checksum/identity mismatch')
    for artifact in (c, p):
        if (artifact['estimator_id'] != identity['id'] or artifact['estimator_sha256'] != identity['sha256'] or
                artifact['rules_sha256'] != rules_digest(load_rules())):
            raise ValueError('Release predictor/rules mismatch')
    if c['feature_schema_sha256'] != model.bundle['feature_schema_sha256']:
        raise ValueError('Release feature schema mismatch')
    if c['detector_identity'] != model.bundle['detector_identity'] or manifest['detector'] != c['detector_identity']:
        raise ValueError('Release detector/config mismatch')
    if manifest['schema']['path'] != 'm31/schema/m31_core_output.schema.json' or manifest['schema']['version'] != 'm31.core_output.v1':
        raise ValueError('Unsupported output schema path/version')
    if manifest['schema']['sha256'] != file_sha(ROOT / manifest['schema']['path']):
        raise ValueError('Output schema version mismatch')
    if p['thresholds'] != load_rules() or c['rules_sha256'] != p['rules_sha256']:
        raise ValueError('Release thresholds/rules mismatch')
    if c['calibration_id'] != p['calibration_id'] or manifest['policy_id'] != p['policy_id']:
        raise ValueError('Release calibration/policy identity mismatch')
    if manifest['calibration_status'] != c['status'] or manifest['scope_id'] != p['scope_id']:
        raise ValueError('Release calibration status/scope mismatch')
    if c['calibration_id'] != 'cal_' + canonical_digest({k: v for k, v in c.items() if k != 'calibration_id'})[:20]:
        raise ValueError('Calibration content identity mismatch')
    if set(manifest['source_sha256']) != {'m31_core/conformal.py', 'm31_core/release.py'}:
        raise ValueError('Missing release runtime source pins')
    for relative, expected in manifest['source_sha256'].items():
        if relative not in ('m31_core/conformal.py', 'm31_core/release.py'):
            raise ValueError('Unexpected release runtime source path')
        if file_sha(ROOT / relative) != expected:
            raise ValueError('Release source version mismatch: ' + relative)
    return T14Release(model, c, p, manifest)
