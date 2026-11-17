import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from fastapi import HTTPException

import server


class InferenceRegressions(unittest.TestCase):
    def test_face_crop_fallback_translates_landmarks_to_original_image(self):
        landmarks = [SimpleNamespace(x=0.25 + (index % 2) * 0.5, y=0.25 + (index % 3) * 0.2) for index in range(478)]
        detector = server.FaceLandmarkDetector.__new__(server.FaceLandmarkDetector)
        cascade = SimpleNamespace(empty=lambda: False, detectMultiScale=lambda *args, **kwargs: [(100, 100, 40, 40)])
        detector._face_cascade = cascade
        results = iter([SimpleNamespace(face_landmarks=[]), SimpleNamespace(face_landmarks=[landmarks])])
        detector.detector = SimpleNamespace(detect=lambda image: next(results))
        faces = detector.extract_landmarks(np.zeros((240, 320, 3), dtype=np.uint8), high_recall=False)
        self.assertEqual(len(faces), 1)
        # Padded crop starts at (80, 80), is 80 x 80. Coordinates must stay in the original frame.
        self.assertEqual(faces[0]['longmaytrai'][:2], [100.0, 100.0])
        self.assertEqual(faces[0]['box'], [100.0, 100.0, 140.0, 132.0])

    def test_face_only_job_uses_face_model_without_yolo_or_extra_face_boxes(self):
        parts = server.FACE_PART_NAMES[:-1]
        labels = {part: index + 1 for index, part in enumerate(parts)}
        face = {part: [1.0, 2.0, 3.0, 4.0, 5.0, 6.0] for part in parts}
        face['box'] = [0.0, 0.0, 20.0, 20.0]
        detector = SimpleNamespace(detector=object(), extract_landmarks=lambda image, **kwargs: [face])
        with patch.object(server, 'load_model', side_effect=AssertionError('Face-only jobs do not use YOLO')), \
                patch.object(server.FaceLandmarkDetector, 'get_instance', return_value=detector):
            result = server.execute_model_inference(
                np.zeros((32, 32, 3), dtype=np.uint8), model_name='yolo11n-pose.pt',
                task='pose', frame_number=30, name_to_cvat_id=labels
            )
        self.assertEqual(result['model_used'], 'MediaPipe Face Landmarker')
        self.assertEqual(result['detected_count'], 7)
        self.assertEqual({shape['label_id'] for shape in result['shapes']}, set(labels.values()))
        self.assertTrue(all(shape['frame'] == 30 for shape in result['shapes']))
        self.assertNotIn('face', server.resolve_face_labels(labels))
        self.assertTrue(all(shape['confidence'] is None for shape in result['shapes']))

    def test_additional_face_search_runs_even_if_full_frame_detects_one(self):
        full = [SimpleNamespace(x=0.4+(index % 2)*0.2, y=0.4+(index % 3)*0.1) for index in range(478)]
        crop = [SimpleNamespace(x=0.25+(index % 2)*0.5, y=0.25+(index % 3)*0.2) for index in range(478)]
        detector = server.FaceLandmarkDetector.__new__(server.FaceLandmarkDetector)
        detector._face_cascade = SimpleNamespace(empty=lambda: False, detectMultiScale=lambda *args, **kwargs: [(240, 100, 40, 40)])
        detector._refine_points = lambda image, points: (points, False, None)
        detector.detector = SimpleNamespace(detect=lambda image: SimpleNamespace(face_landmarks=[full if image.width == 320 else crop]))
        image = np.zeros((240, 320, 3), dtype=np.uint8)
        self.assertEqual(len(detector.extract_landmarks(image, high_recall=False)), 1)
        self.assertEqual(len(detector.extract_landmarks(image, high_recall=True)), 2)

    def test_duplicate_filter_preserves_neighbouring_and_overlapping_objects(self):
        detections = [
            {'box':[0,0,100,100], 'cls_id':2, 'conf':0.8},
            {'box':[1,1,99,99], 'cls_id':2, 'conf':0.9},
            {'box':[60,0,160,100], 'cls_id':2, 'conf':0.7},
            {'box':[0,0,100,100], 'cls_id':7, 'conf':0.6}
        ]
        result = server.suppress_duplicate_detections(detections)
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0]['conf'], 0.9)
        self.assertIn(detections[2], result)
        self.assertIn(detections[3], result)

    def test_low_score_supplementary_objects_need_confirmation_until_supported(self):
        candidate = {'box':[10,10,50,50], 'cls_id':1, 'conf':0.3, 'view_id':1}
        server.flag_uncorroborated_detections([candidate])
        self.assertTrue(candidate['requires_confirmation'])
        supporting = {**candidate, 'view_id':2}
        server.flag_uncorroborated_detections([candidate, supporting])
        self.assertFalse(candidate['requires_confirmation'])
        primary = {**candidate, 'view_id':0}
        server.flag_uncorroborated_detections([primary])
        self.assertFalse(primary['requires_confirmation'])

    def test_tile_offsets_are_applied_once_and_cut_boxes_are_excluded(self):
        class Tensor:
            def __init__(self, values): self.values = np.asarray(values)
            def cpu(self): return self
            def numpy(self): return self.values
        predictions = SimpleNamespace(boxes=SimpleNamespace(
            xyxy=Tensor([[10,20,50,60], [0,10,30,40]]), conf=Tensor([0.8,0.7]), cls=Tensor([0,0])))
        detections = server.collect_yolo_boxes(predictions, {0:'person'}, {}, {'person':1}, 'yolo11m.pt',
                                               1000, 800, 20, offset_x=100, offset_y=200, view_width=500, view_height=400)
        self.assertEqual(len(detections), 1)
        self.assertEqual(detections[0]['box'], [110,220,150,260])

    def test_refinement_retains_original_when_localization_is_unstable(self):
        detector = server.FaceLandmarkDetector.__new__(server.FaceLandmarkDetector)
        points = [[100.0,100.0], [140.0,140.0]] * 239
        # Refinement crop is [82:159], so translate its normalized points back
        # to a shifted box that still overlaps the original face.
        refined = [SimpleNamespace(x=(x+8-82)/77, y=(y-82)/77) for x,y in points]
        detector.detector = SimpleNamespace(detect=lambda image: SimpleNamespace(face_landmarks=[refined]))
        result, review, displacement = detector._refine_points(np.zeros((240,320,3), dtype=np.uint8), points)
        self.assertTrue(review)
        self.assertEqual(result, points)
        self.assertGreater(displacement, 2)

    def test_missing_weights_return_clear_error_without_network_download(self):
        with patch.object(server, 'YOLO') as model:
            with self.assertRaises(HTTPException) as caught:
                server.load_model('__missing_model_regression__.pt')
        self.assertEqual(caught.exception.status_code, 503)
        self.assertIn('weights', caught.exception.detail)
        model.assert_not_called()

    def test_unavailable_face_detector_returns_actionable_error(self):
        detector = SimpleNamespace(detector=None)
        with patch.object(server.FaceLandmarkDetector, 'get_instance', return_value=detector):
            with self.assertRaises(HTTPException) as caught:
                server.execute_model_inference(
                    np.zeros((32, 32, 3), dtype=np.uint8), model_name='mediapipe-face',
                    name_to_cvat_id={'mattrai': 1}
                )
        self.assertEqual(caught.exception.status_code, 503)
        self.assertIn('MediaPipe', caught.exception.detail)

    def test_unstable_face_positions_require_manual_confirmation(self):
        face = {'songmui':[1.0,2.0,3.0,4.0], 'needs_review':True, 'localization_disagreement_px':8.0}
        detector = SimpleNamespace(detector=object(), extract_landmarks=lambda image, **kwargs: [face])
        with patch.object(server.FaceLandmarkDetector, 'get_instance', return_value=detector):
            result = server.execute_model_inference(np.zeros((32,32,3),dtype=np.uint8), model_name='mediapipe-face', name_to_cvat_id={'songmui':1})
        self.assertEqual(len(result['shapes']), 1)
        self.assertTrue(result['shapes'][0]['requires_confirmation'])
        self.assertEqual(result['shapes'][0]['localization_disagreement_px'], 8.0)


if __name__ == '__main__':
    unittest.main()
