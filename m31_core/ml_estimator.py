"""Opt-in, pinned T-13 artifact runtime. Loading is restricted to trusted local artifacts."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sys
import joblib
import numpy as np
from m31_core.features import canonical_digest, extract_features, feature_schema
from m31_core.router_rules import load_rules, route_prediction, rules_digest

ROOT=Path(__file__).resolve().parents[1]


def file_sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


@dataclass
class T13Estimator:
    bundle: dict
    artifact_sha256: str

    def audit(self,prediction,image_metadata=None,rules=None,input_reasons=None,widget_bundle_sha256=None):
        rules=rules or load_rules()
        base=route_prediction(prediction,image_metadata=image_metadata,rules=rules,baseline='B1',
                              input_reasons=input_reasons,widget_bundle_sha256=widget_bundle_sha256)
        def manual(reason):
            base.update(route='Manual',quality_score=None,expected_edit_burden=None,estimated_n_gt_supported=None)
            for box in base['box_decisions']:box.update(action='review',p_tp_or_score=None)
            base['reasons'].append(reason)
            return base
        if 'invalid_input' in base['reasons']:return base
        expected=self.bundle['detector_identity']
        if any(prediction.get(k)!=expected[k] for k in ('model_resolved','weights_sha256','scope_id','inference_config')):
            return manual('estimator_detector_or_config_mismatch')
        if rules_digest(rules)!=self.bundle['rules_sha256']:
            return manual('estimator_rules_version_mismatch')
        base['artifact_versions'].update(estimator_id=self.bundle['estimator_id'],estimator_sha256=self.artifact_sha256,
            feature_schema_sha256=self.bundle['feature_schema_sha256'])
        if self.bundle['model_mode']=='rules':
            base['reasons'].append('t13_selected_rules_fallback')
            return base
        if base['quality_score'] is None:return base  # Zero-box remains Manual without invented zero effort.
        values=extract_features(prediction,image_metadata,rules)
        if values['schema_sha256']!=self.bundle['feature_schema_sha256']:
            return manual('estimator_feature_schema_mismatch')
        classifier=self.bundle['models']['classifier']
        probabilities=classifier.predict_proba(np.asarray(values['boxes'],dtype=float))
        classes=list(classifier.classes_)
        scores=probabilities[:,classes.index(1)] if 1 in classes else np.zeros(len(values['boxes']))
        image_values=np.maximum(0,self.bundle['models']['regressor'].predict([values['image']])[0]).tolist()
        out=route_prediction(prediction,image_metadata=image_metadata,rules=rules,baseline='B1',
            input_reasons=input_reasons,widget_bundle_sha256=widget_bundle_sha256,
            model_box_scores=dict(zip(values['box_ids'],map(float,scores))),model_image_targets=image_values,
            model_estimator_id=self.bundle['estimator_id'])
        out['artifact_versions'].update(estimator_sha256=self.artifact_sha256,feature_schema_sha256=values['schema_sha256'])
        return out


def load_estimator(path,rules=None):
    path=Path(path)
    manifest=json.loads((path.parent/'artifact_manifest.json').read_text(encoding='utf-8'))
    if manifest.get('schema_version')!='m31.estimator_manifest.v1':raise ValueError('Unknown artifact manifest')
    actual=file_sha(path)
    if actual!=manifest['estimator_sha256']:raise ValueError('Estimator SHA-256 mismatch')
    schema=json.loads((path.parent/'feature_schema.json').read_text(encoding='utf-8'))
    if canonical_digest(schema)!=manifest['feature_schema_sha256']:raise ValueError('Feature schema SHA-256 mismatch')
    if list(sys.version_info[:2])!=manifest['python_minor']:raise ValueError('Python artifact version mismatch')
    for name,version in manifest['versions'].items():
        if importlib.metadata.version(name)!=version:raise ValueError('Dependency artifact version mismatch: '+name)
    for relative,expected in manifest['source_sha256'].items():
        if relative.startswith('m31_core/') and file_sha(ROOT/relative)!=expected:
            raise ValueError('Runtime feature/source version mismatch: '+relative)
    rules=rules or load_rules()
    if canonical_digest(feature_schema(rules))!=manifest['feature_schema_sha256']:raise ValueError('Runtime feature schema mismatch')
    # SHA/version checks ensure consistency, not safety of an untrusted pickle. Only load files created by the trusted local training command.
    bundle=joblib.load(path)
    if bundle.get('schema_version')!='m31.estimator.v1' or bundle.get('model_mode') not in ('rules','ml'):
        raise ValueError('Unknown estimator artifact')
    if bundle['feature_schema_sha256']!=manifest['feature_schema_sha256'] or bundle['feature_schema']!=schema:
        raise ValueError('Estimator embedded schema mismatch')
    if bundle['rules_sha256']!=rules_digest(rules):raise ValueError('Artifact rules hash mismatch')
    return T13Estimator(bundle,actual)
