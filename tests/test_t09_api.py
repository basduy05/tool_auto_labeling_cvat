"""Local TestClient integration; no live CVAT/Discord or detector inference."""
from copy import deepcopy
import unittest
from fastapi.testclient import TestClient
import server
from m31_core.autoqc import geometry_features
from m31_core.estimator import estimate_and_route
from m31_core.router_rules import load_rules
from test_t09_rules import prediction, META


class TestT09API(unittest.TestCase):
    def request_body(self):
        pred = prediction()
        return {'schema_version': 'm31.inference_request.v1', 'image_id': pred['image_id'],
                'image_width': pred['image_width'], 'image_height': pred['image_height'],
                'prediction': pred, 'image_metadata': deepcopy(META)}

    def test_api_uses_same_core_and_forwards_metadata(self):
        body = self.request_body()
        reply = TestClient(server.app).post('/m31/audit', json=body)
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(reply.json()['m31_audit'], estimate_and_route(body['prediction'], image_metadata=META))
        body['image_metadata']['timeofday'] = 'night'
        reply = TestClient(server.app).post('/m31/audit', json=body)
        self.assertEqual(reply.json()['m31_audit']['route'], 'Hybrid-assisted')

    def test_api_missing_metadata_manual_and_gt_rejected(self):
        body = self.request_body(); del body['image_metadata']
        reply = TestClient(server.app).post('/m31/audit', json=body)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()['m31_audit']['route'], 'Manual')
        body['image_metadata'] = {'nested': {'gt': None}}
        self.assertEqual(TestClient(server.app).post('/m31/audit', json=body).status_code, 400)

    def test_api_rejects_mismatched_envelope_and_unknown_baseline(self):
        body = self.request_body(); body['image_id'] = 'different-image'
        self.assertEqual(TestClient(server.app).post('/m31/audit', json=body).status_code, 422)
        body = self.request_body(); body['baseline'] = 'invented'
        self.assertEqual(TestClient(server.app).post('/m31/audit', json=body).status_code, 422)

    def test_geometry_health_matches_existing_autocvat_rectangle_audit(self):
        pred = prediction((0.99, 0.99, 0.2))
        pred['boxes'][1]['xyxy'] = list(pred['boxes'][0]['xyxy'])
        shapes = [{'id': i+1, 'type': 'rectangle', 'points': box['xyxy'],
                   'confidence': box['confidence']*100, 'label_name': box['class_canonical']}
                  for i, box in enumerate(pred['boxes'])]
        before = deepcopy(pred)
        self.assertEqual(geometry_features(pred, load_rules())['health_score'],
                         server.audit_annotations(shapes, 640, 480)['health_score'])
        self.assertEqual(pred, before)


if __name__ == '__main__': unittest.main()
