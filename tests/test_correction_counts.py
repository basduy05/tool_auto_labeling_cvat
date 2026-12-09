"""Synthetic, deterministic parameters only: no training, detector or live CVAT."""
import copy
import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from m31_core.correction.estimator import (CorrectionEstimator, CorrectionError, OUTCOMES, SCHEMA, MATCHER,
    FEATURE_VERSION, METRICS, aggregate, digest, feature_names, features, identity, summarize, unavailable)
from m31_core.correction.proposals import validate_cache
from m31_core.correction.training import softmax_objective, poisson_objective, error_metrics
from autocvat.services import ace_review as AR
from autocvat.services import correction_review as CR


def manifest():
    return {"weights_sha256": "ab" * 32, "round_id": 5, "class_mapping_id": "two_v1",
            "class_names": ["car", "truck"], "inference_config": {"conf": 0.3}}


def record(iid="one", boxes=True):
    m = manifest()
    return {"image_id": iid, "image_sha256": "cd" * 32, "image_width": 100, "image_height": 100,
            "weights_sha256": m["weights_sha256"], "round_id": 5, "run_id": "synthetic",
            "boxes": [{"box_id": "same:0", "class_name": "car", "conf": .8,
                       "pre_nms_count": 3, "xyxy": [10, 10, 30, 40]}] if boxes else []}


def artifact():
    names, image_names = feature_names(manifest()["class_names"])
    result = {"schema_version": SCHEMA, "feature_version": FEATURE_VERSION, "matcher": MATCHER,
              "identity": identity(manifest(), "ef" * 32), "box_features": names, "image_features": image_names,
              "box_model": {"kind": "softmax_t04", "outcomes": list(OUTCOMES), "mean": [0] * len(names),
                            "scale": [1] * len(names), "coef": [[0] * len(names) for _ in OUTCOMES],
                            "intercept": list(map(math.log, [.2, .1, .2, .1, .4]))},
              "add_model": {"kind": "poisson_log_link", "mean": [0] * len(image_names), "scale": [1] * len(image_names),
                            "coef": [[0] * len(image_names)], "intercept": [math.log(2)]},
              "training": {"scope": "L", "n_images": 10, "n_no_detection_images": 1},
              "validation": {"status": "development_calib_only"}}
    return seal(result)


def seal(a):
    a["artifact_id"] = digest({k: v for k, v in a.items() if k != "artifact_id"})
    return a


def test_overlap_has_one_edited_box_but_two_operations():
    counts = aggregate([[0, 0, 0, 0, 1]], 2)
    assert counts["edited_boxes"] == 1
    assert counts["relabel_operations"] == counts["resize_operations"] == 1
    assert counts["total_edit_units"] == 4
    est = CorrectionEstimator(artifact(), identity(manifest(), "ef" * 32))
    result = est.predict(record())
    c = result["estimates"]
    assert c["delete_boxes"] == pytest.approx(.1)
    assert c["edited_boxes"] == pytest.approx(.7)
    assert c["total_edit_units"] == pytest.approx(3.2)
    assert c["total_edit_units"] == pytest.approx(c["delete_boxes"] + c["add_boxes"] + c["relabel_operations"] + c["resize_operations"])
    assert result["interval"] is None


def test_empty_image_does_not_imply_zero_add_or_total():
    result = CorrectionEstimator(artifact(), identity(manifest(), "ef" * 32)).predict(record(boxes=False))
    assert result["estimates"]["add_boxes"] == pytest.approx(2)
    assert result["estimates"]["total_edit_units"] == pytest.approx(2)
    a = artifact(); a["add_model"] = None; seal(a)
    result = CorrectionEstimator(a, a["identity"]).predict(record(boxes=False))
    assert result["estimates"]["add_boxes"] is None
    assert result["estimates"]["total_edit_units"] is None
    assert result["estimates"]["visible_edit_units"] == 0
    a = artifact(); a["training"]["n_no_detection_images"] = 0; seal(a)
    result = CorrectionEstimator(a, a["identity"]).predict(record(boxes=False))
    assert result["estimates"]["add_boxes"] is None


@pytest.mark.parametrize("field,value", [("checkpoint_sha256", "00" * 32), ("round_id", 4),
    ("clc_params_sha256", "00" * 32), ("inference_config_sha256", "00" * 32)])
def test_wrong_identity_refused(field, value):
    expected = identity(manifest(), "ef" * 32); expected[field] = value
    with pytest.raises(CorrectionError):
        CorrectionEstimator(artifact(), expected)


def test_tampered_or_invalid_model_and_gt_input_refused():
    a = artifact(); a["box_model"]["intercept"][0] += .1
    with pytest.raises(CorrectionError): CorrectionEstimator(a, a["identity"])
    a = artifact(); a["add_model"]["scale"][0] = 0; seal(a)
    with pytest.raises(CorrectionError): CorrectionEstimator(a, a["identity"])
    estimator = CorrectionEstimator(artifact(), artifact()["identity"])
    r = record(); r["ground_truth"] = []
    with pytest.raises(ValueError): estimator.predict(r)
    with pytest.raises(CorrectionError): aggregate([[.5] * 5], 1)


def test_unsupported_prediction_does_not_produce_full_dataset_count():
    r = record(); r["boxes"].append({**r["boxes"][0], "box_id": "bad", "class_name": "outside_scope"})
    out = CorrectionEstimator(artifact(), artifact()["identity"]).predict(r)
    assert out["n_excluded_predictions"] == 1
    assert out["status"] == "partial" and out["estimates"]["total_edit_units"] is None
    s = summarize([("a", out), ("b", unavailable("missing"))], 3)
    assert s["dataset_totals"]["total_edit_units"] is None
    assert s["coverage"]["delete_boxes"] == 0
    assert s["n_images_partial_by_component"]["delete_boxes"] == 1
    stale = summarize([("a", out)], 1, stale_ids={"a"})
    assert stale["coverage"]["delete_boxes"] == 0


def test_missing_features_have_masks_and_no_nan():
    r = record(); r["boxes"][0]["pre_nms_count"] = None
    box, image, ids, excluded = features(r, manifest()["class_names"])
    assert box[0][2] == 0 and image[8] == 0
    assert np.isfinite(box).all() and np.isfinite(image).all()
    assert ids == ["same:0"] and excluded == []


@pytest.mark.parametrize("objective,dim", [(softmax_objective, 15), (poisson_objective, 3)])
def test_objective_gradient_without_optimization(objective, dim):
    x = np.array([[.2, -.1, 1], [.7, .4, 1], [-.1, .2, 1]])
    y = np.array([0, 1, 2])
    w = np.linspace(-.1, .2, dim)
    value, grad = objective(w, x, y, .02)
    numeric = []
    for i in range(dim):
        a, b = w.copy(), w.copy(); a[i] += 1e-6; b[i] -= 1e-6
        numeric.append((objective(a, x, y, .02)[0] - objective(b, x, y, .02)[0]) / 2e-6)
    assert math.isfinite(value)
    assert np.allclose(grad, numeric, atol=1e-6)


def cache():
    return {"schema_version": "m31.correction.proposals.v1", "identity": identity(manifest(), "ef" * 32),
            "source": {"name": "synthetic critic", "version": "1", "kind": "label_critic", "input_sha256": "01" * 32},
            "images": [{"image_id": "one", "image_sha256": "cd" * 32, "image_width": 100, "image_height": 100,
                        "candidates": [{"candidate_id": "miss:0", "class_name": "truck", "xyxy": [40, 10, 60, 50],
                                        "source_score": .6, "reason": "synthetic candidate"}]}]}


def test_proposal_is_not_a_count_or_gt_and_identity_is_checked():
    c = cache(); result = validate_cache(c, c["identity"], {"one": record()})
    proposal = result["images"][0]["candidates"][0]
    assert proposal["state"] == "pending" and "p_tp" not in proposal
    c["images"][0]["image_sha256"] = "wrong"
    with pytest.raises(CorrectionError): validate_cache(c, c["identity"], {"one": record()})
    c = cache(); c["images"][0]["candidates"][0]["xyxy"] = [-1, 0, 2, 3]
    with pytest.raises(CorrectionError): validate_cache(c, c["identity"], {"one": record()})


def write_session(tmp_path):
    store = AR.Store(tmp_path)
    eid = "synthetic-session"
    d = store.root / eid; d.mkdir(parents=True)
    AR._write_json(d / "request.json", {"items": [{"image_id": "one", "frame": 0}], "cvat": {"job_id": 7}})
    AR._write_json(d / "review.json", {"images": {}, "cursor": None})
    AR._write_json(d / "provenance.json", {"detector": {"class_names": ["car", "truck"]}})
    result = {"image_id": "one", "frame": 0, "image_width": 100, "image_height": 100,
              "correction": CorrectionEstimator(artifact(), artifact()["identity"]).predict(record())}
    AR._append_jsonl(d / "results.jsonl", result)
    return store, eid, d


def test_current_counts_go_stale_without_erasing_before_edit(tmp_path):
    store, eid, d = write_session(tmp_path)
    result = store.results(eid)[0]
    AR._append_jsonl(d / "cvat.jsonl", {"image_id": "one", "frame": 0, "version": 0,
                                       "mapping": {"same:0": {"state": "deleted"}}})
    s = CR.image_state(AR, store, eid, "one", result)
    assert s["current"]["estimates"]["total_edit_units"] is None
    assert s["before_edit"]["estimates"]["total_edit_units"] is not None
    assert AR.correction_summary(store, eid)["coverage"]["total_edit_units"] == 0


def test_candidate_accept_requires_matching_job_and_verified_shape_and_is_idempotent(tmp_path):
    store, eid, d = write_session(tmp_path)
    c = validate_cache(cache(), cache()["identity"], {"one": record()})["images"][0]
    AR._write_json(d / "proposals.json", {"images": {"one": {"cache_id": "fake", "candidates": c["candidates"]}}})
    body = {"state": "accepted", "op_id": "add-1", "verified": True, "confirmed_by_user": True, "job_id": 7,
            "labels": [{"id": 4, "name": "truck"}],
            "shape": {"id": 99, "type": "rectangle", "frame": 0, "label_id": 4, "points": [40, 10, 60, 50]}}
    with pytest.raises(AR.ReviewError): AR.proposal_decision(store, eid, "one", "miss:0", {**body, "job_id": 8})
    with pytest.raises(AR.ReviewError): AR.proposal_decision(store, eid, "one", "miss:0", {**body, "verified": False})
    first = AR.proposal_decision(store, eid, "one", "miss:0", body)
    assert first["state"] == "accepted"
    AR.proposal_decision(store, eid, "one", "miss:0", body)
    assert len(AR._read_jsonl(d / "events.jsonl")) == 1
    AR.proposal_decision(store, eid, "one", "miss:0", {**body, "state": "undone", "op_id": "undo-1"})
    assert CR.proposals(AR, store, eid, "one")["candidates"][0]["state"] == "undone"


def test_training_gt_scope_filters_before_access(tmp_path, monkeypatch):
    from tools.correction_estimator import prepare_rows
    from m31_core.ace import gt_io
    m = {**manifest(), "run_id": "synthetic", "files": {"s1": "s1.jsonl", "s3": "s3.jsonl"}}
    (tmp_path / "contract_manifest.json").write_text(json.dumps(m))
    rows = [dict(image_id=i, split=s, labeled_round=lr, group_id=i, sha256="cd" * 32, gt_sha256="ef" * 32, image_width=100, image_height=100)
            for i, s, lr in [("L", "pool", 1), ("C", "calib", None), ("T", "test", None), ("U", "pool", None)]]
    (tmp_path / "s1.jsonl").write_text(''.join(json.dumps(record(r["image_id"])) + '\n' for r in rows))
    (tmp_path / "s3.jsonl").write_text(''.join(json.dumps(r) + '\n' for r in rows))
    visited = []
    def fake_gt(row, root, scope, round_id):
        visited.append((row["image_id"], scope))
        return {"image_id": row["image_id"], "boxes": []}
    monkeypatch.setattr(gt_io, 'load_verified_gt', fake_gt)
    _, result, *_ = prepare_rows(tmp_path, tmp_path)
    assert visited == [("L", "L"), ("C", "calib")]
    assert set(result) == {"L", "calib"}


def test_versioned_output_contract_and_no_fake_fallback():
    from jsonschema import Draft202012Validator
    schema = json.loads((Path(__file__).parents[1] / 'm31/schema/correction_v1/estimate.schema.json').read_text())
    validator = Draft202012Validator(schema)
    result = CorrectionEstimator(artifact(), artifact()["identity"]).predict(record())
    validator.validate(result)
    validator.validate(unavailable('no model'))
    support = CR.Support(Path('.'), {}, manifest(), 'ef' * 32)
    assert support.estimator is None
    assert support.predict(record())["estimates"]["total_edit_units"] is None


def test_low_conf_proposals_are_spatial_evidence_not_fn_count():
    from m31_core.correction.proposals import low_conf_cache
    source = cache()['source']; source['kind'] = 'low_conf_candidates'
    detections = [{'xyxy': [10, 10, 30, 40], 'class_name': 'car', 'conf': .9},
                  {'xyxy': [70, 50, 90, 80], 'class_name': 'truck', 'conf': .12}]
    proposal = low_conf_cache(record(), artifact()['identity'], detections, source)
    result = validate_cache(proposal, artifact()['identity'], {'one': record()})
    assert len(result['images'][0]['candidates']) == 1
    assert result['images'][0]['candidates'][0]['source_score'] == .12
    assert 'add_boxes' not in result


def test_http_summary_and_proposal_routes_without_server_or_inference(tmp_path, monkeypatch):
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import Response
    from fastapi.testclient import TestClient
    from starlette.concurrency import run_in_threadpool
    from autocvat.api.routes.ace_review import bind
    store, eid, _ = write_session(tmp_path)
    app = FastAPI()
    bind(SimpleNamespace(ROOT=tmp_path, app=app, HTTPException=HTTPException, Request=Request,
                         Response=Response, run_in_threadpool=run_in_threadpool))
    with TestClient(app) as client:
        response = client.get(f'/m31/ace/evaluations/{eid}/correction')
        assert response.status_code == 200
        assert response.json()['dataset_totals']['total_edit_units'] == pytest.approx(3.2)
        calls = []
        def fake_generate(store, eid, iid, data):
            calls.append((eid, iid, data)); return {'cached': False, 'n_candidates': 1}
        monkeypatch.setattr(AR, 'generate_proposals', fake_generate)
        response = client.post(f'/m31/ace/evaluations/{eid}/images/one/proposal-pass',
                               files={'file': ('one.jpg', b'synthetic-image', 'image/jpeg')})
        assert response.status_code == 200 and calls == [(eid, 'one', b'synthetic-image')]
        response = client.post(f'/m31/ace/evaluations/{eid}/proposals/import', json={'gt': []})
        assert response.status_code == 422


def test_current_geometry_and_label_are_not_original_prediction(tmp_path):
    store, eid, d = write_session(tmp_path)
    res = store.results(eid)[0]
    res.update(status='ok', error=None, score={'boxes': [], 'ace': {'boxes': [
        {'box_id':'same:0', 'class_name':'car', 'xyxy':[10,10,30,40], 'p_tp':.8, 'review_hints': []}],
        'route_proxy':'Manual', 'effort_proxy':'high', 'effort_score':1, 'region_hints':[]}})
    (d/'results.jsonl').write_text(json.dumps(res)+'\n')
    AR._append_jsonl(d/'cvat.jsonl', {'image_id':'one', 'frame':0, 'version':0,
        'labels':{'4':'truck'}, 'shapes':[{'id':11,'type':'rectangle','frame':0,'label_id':4,'points':[20,20,40,50]}],
        'ops':[{'op':'relabel'}], 'mapping':{'same:0':{'state':'relabeled','shape_id':11}}})
    detail = AR.image_detail(store,eid,'one')
    b=detail['boxes'][0]
    assert b['class_name']=='truck' and b['xyxy']==[20,20,40,50]
    assert b['class_name_before_edit']=='car' and b['xyxy_before_edit']==[10,10,30,40]
    assert b['correction_probabilities'] is None
    assert detail['correction']['current']['status']=='stale'


def test_localization_evaluation_is_separate_and_counts_duplicates_as_fp():
    from m31_core.correction.evaluation import localization_report
    missed = [{'class_name': 'car', 'xyxy': [10,10,30,40]}]
    candidates = [{'class_name':'truck', 'xyxy':[10,10,30,40]},
                  {'class_name':'car', 'xyxy':[10,10,30,40]},
                  {'class_name':'car', 'xyxy':[70,70,90,90]}]
    report = localization_report([(candidates, missed), ([], [])])
    for mode in report['modes'].values():
        assert mode['tp'] == 1 and mode['fp'] == 2 and mode['fn'] == 0
        assert mode['precision'] == pytest.approx(1/3) and mode['recall'] == 1
    wrong_class = localization_report([(candidates[:1], missed)])
    assert wrong_class['modes']['class_aware']['recall'] == 0
    assert wrong_class['modes']['location_only']['recall'] == 1
    empty = localization_report([([], [])])
    assert empty['modes']['class_aware']['recall'] is None
    assert empty['modes']['class_aware']['precision'] is None


def test_malformed_proposal_json_and_hash_are_rejected():
    for value in ([], None, {'schema_version':'wrong'}):
        with pytest.raises(CorrectionError): validate_cache(value, artifact()['identity'], {'one':record()})
    value = cache(); value['source']['input_sha256'] = 'not-sha256'
    with pytest.raises(CorrectionError): validate_cache(value, value['identity'], {'one':record()})


def test_calib_only_gt_scope_never_opens_L_or_test(tmp_path, monkeypatch):
    from tools.correction_estimator import prepare_rows
    from m31_core.ace import gt_io
    m = {**manifest(), 'run_id':'synthetic', 'files':{'s1':'s1.jsonl','s3':'s3.jsonl'}}
    (tmp_path/'contract_manifest.json').write_text(json.dumps(m))
    s3 = [dict(image_id=i, split=s, labeled_round=lr, group_id=i, sha256='cd'*32,
               gt_sha256='ef'*32, image_width=100,image_height=100)
          for i,s,lr in [('L','pool',1),('C','calib',None),('T','test',None)]]
    (tmp_path/'s3.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in s3))
    (tmp_path/'s1.jsonl').write_text(''.join(json.dumps(record(r['image_id']))+'\n' for r in s3))
    visited=[]
    def fake_gt(row, root, scope, round_id):
        visited.append(row['image_id']); return {'image_id':row['image_id'],'boxes':[]}
    monkeypatch.setattr(gt_io,'load_verified_gt',fake_gt)
    _, rows, *_ = prepare_rows(tmp_path,tmp_path,scopes=('calib',))
    assert visited == ['C'] and not rows['L']
