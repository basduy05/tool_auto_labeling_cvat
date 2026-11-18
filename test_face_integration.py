import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from fastapi import HTTPException

import server
from nodes.FaceCalibration import validate_calibration


class FaceIntegrationTests(unittest.TestCase):
    def test_face_calibration_validation_and_loading(self):
        detector = server.FaceLandmarkDetector.get_instance()
        self.assertIsNotNone(detector.calibration)
        self.assertTrue(validate_calibration(detector.calibration))
        self.assertEqual(detector.calibration.get('schema_version'), 1)
        self.assertIn('longmaytrai', detector.calibration.get('parts', {}))

    def test_face_crop_fallback_translates_landmarks_to_original_image(self):
        landmarks = [SimpleNamespace(x=0.25 + (index % 2) * 0.5, y=0.25 + (index % 3) * 0.2) for index in range(478)]
        detector = server.FaceLandmarkDetector.__new__(server.FaceLandmarkDetector)
        cascade = SimpleNamespace(empty=lambda: False, detectMultiScale=lambda *args, **kwargs: [(100, 100, 40, 40)])
        detector._face_cascade = cascade
        results = iter([SimpleNamespace(face_landmarks=[]), SimpleNamespace(face_landmarks=[landmarks])])
        detector.detector = SimpleNamespace(detect=lambda image: next(results))
        faces = detector.extract_landmarks(np.zeros((240, 320, 3), dtype=np.uint8), high_recall=False, calibrate=False)
        self.assertEqual(len(faces), 1)
        # Padded crop starts at (80, 80), size 80x80. Coordinates must stay in the original frame.
        self.assertEqual(faces[0]['longmaytrai'][:2], [100.0, 100.0])
        self.assertEqual(faces[0]['box'], [100.0, 100.0, 140.0, 132.0])

    def test_face_only_job_uses_face_model_without_yolo_or_extra_boxes(self):
        parts = server.FACE_PART_NAMES[:-1]
        labels = {part: index + 1 for index, part in enumerate(parts)}
        face = {part: [1.0, 2.0, 3.0, 4.0, 5.0, 6.0] for part in parts}
        face['box'] = [0.0, 0.0, 20.0, 20.0]
        detector = SimpleNamespace(detector=object(), extract_landmarks=lambda image, **kwargs: [face])
        with patch.object(server, 'load_model', side_effect=AssertionError('Face-only jobs must not load YOLO')), \
             patch.object(server.FaceLandmarkDetector, 'get_instance', return_value=detector):
            result = server.execute_model_inference(
                np.zeros((32, 32, 3), dtype=np.uint8),
                model_name='yolo11n-pose.pt',
                task='pose',
                frame_number=15,
                name_to_cvat_id=labels
            )
        self.assertEqual(result['model_used'], 'MediaPipe Face Landmarker')
        self.assertEqual(result['detected_count'], 7)
        self.assertEqual({shape['label_id'] for shape in result['shapes']}, set(labels.values()))
        self.assertTrue(all(shape['frame'] == 15 for shape in result['shapes']))
        self.assertNotIn('face', server.resolve_face_labels(labels))
        self.assertTrue(all(shape['confidence'] is None for shape in result['shapes']))

    def test_refinement_retains_original_when_localization_is_unstable(self):
        detector = server.FaceLandmarkDetector.__new__(server.FaceLandmarkDetector)
        points = [[100.0, 100.0], [140.0, 140.0]] * 239
        refined = [SimpleNamespace(x=(x + 8 - 82) / 77, y=(y - 82) / 77) for x, y in points]
        detector.detector = SimpleNamespace(detect=lambda image: SimpleNamespace(face_landmarks=[refined]))
        result, review, displacement = detector._refine_points(np.zeros((240, 320, 3), dtype=np.uint8), points)
        self.assertTrue(review)
        self.assertEqual(result, points)
        self.assertGreater(displacement, 2)

    def test_unavailable_face_detector_returns_actionable_error(self):
        detector = SimpleNamespace(detector=None)
        with patch.object(server.FaceLandmarkDetector, 'get_instance', return_value=detector):
            with self.assertRaises(HTTPException) as caught:
                server.execute_model_inference(
                    np.zeros((32, 32, 3), dtype=np.uint8),
                    model_name='mediapipe-face',
                    name_to_cvat_id={'mattrai': 1}
                )
        self.assertEqual(caught.exception.status_code, 503)
        self.assertIn('MediaPipe', caught.exception.detail)

    def test_unstable_face_positions_require_manual_confirmation(self):
        face = {'songmui': [1.0, 2.0, 3.0, 4.0], 'needs_review': True, 'localization_disagreement_px': 8.5}
        detector = SimpleNamespace(detector=object(), extract_landmarks=lambda image, **kwargs: [face])
        with patch.object(server.FaceLandmarkDetector, 'get_instance', return_value=detector):
            result = server.execute_model_inference(
                np.zeros((32, 32, 3), dtype=np.uint8),
                model_name='mediapipe-face',
                name_to_cvat_id={'songmui': 1}
            )
        self.assertEqual(len(result['shapes']), 1)
        self.assertTrue(result['shapes'][0]['requires_confirmation'])
        self.assertEqual(result['shapes'][0]['can_review'], 'true')
        self.assertEqual(result['shapes'][0]['localization_disagreement_px'], 8.5)

    def test_reconstruct_face_from_yolo_keypoints_generates_all_seven_parts(self):
        kpts = np.array([
            [225.0, 270.0],  # nose
            [235.0, 250.0],  # leye
            [205.0, 275.0],  # reye
            [250.0, 230.0],  # lear
            [190.0, 280.0]   # rear
        ])
        face = server.reconstruct_face_from_yolo_keypoints(kpts, (600, 800))
        for key in ('songmui', 'mattrai', 'matphai', 'longmaytrai', 'longmayphai', 'moingoai', 'moitrong'):
            self.assertIn(key, face)
            self.assertGreater(len(face[key]), 0)
        self.assertTrue(face.get('reconstructed_from_pose'))
        self.assertEqual(len(face['box']), 4)


if __name__ == '__main__':
    unittest.main()
