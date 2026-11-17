import json
import unittest

from evaluate_face_dataset import summarize


class FaceEvaluationTests(unittest.TestCase):
    def test_missed_faces_count_against_point_accuracy(self):
        detected={'detected':True,'mean_error_px':4.0,'nme_bbox_diagonal_pct':2.0,
                  'correct_at_5px':46,'correct_at_10px':46,'needs_review':False,'seconds':1.0,
                  'part_error_px':{name:4.0 for name in ['longmaytrai','longmayphai','songmui','mattrai','matphai','moingoai','moitrong']}}
        missed={'detected':False,'correct_at_5px':0,'correct_at_10px':0,'needs_review':False,'seconds':1.0}
        result=summarize([detected,missed])
        self.assertEqual(result['detection_rate_pct'],50.0)
        self.assertEqual(result['pck_5px_all_images_pct'],50.0)
        self.assertEqual(result['mean_error_px_detected'],4.0)
        json.dumps(result,allow_nan=False)


if __name__=='__main__': unittest.main()
