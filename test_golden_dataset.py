import unittest
import io
import zipfile
import numpy as np
import cv2
from server import parse_and_evaluate_golden_dataset

class TestGoldenDatasetEvaluation(unittest.TestCase):
    def test_yolo_txt_golden_dataset_evaluation(self):
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, 'w') as zf:
            img = np.zeros((100, 100, 3), dtype=np.uint8)
            _, enc = cv2.imencode('.jpg', img)
            zf.writestr('images/test_001.jpg', enc.tobytes())
            zf.writestr('labels/test_001.txt', '0 0.5 0.5 0.3 0.3\n')
            zf.writestr('classes.txt', 'face\n')

        res = parse_and_evaluate_golden_dataset(
            zip_bytes=zip_buf.getvalue(),
            model_name='yolo11_face_dms.pt',
            task='detect',
            conf=0.25,
            iou_thresh=0.5,
            max_images=5
        )

        self.assertIn('metrics', res)
        self.assertIn('dataset_format', res)
        self.assertEqual(res['dataset_format'], 'YOLO TXT')
        self.assertIn('quality_gate', res)
        self.assertEqual(res['metrics']['total_images'], 1)

if __name__ == '__main__':
    unittest.main()
