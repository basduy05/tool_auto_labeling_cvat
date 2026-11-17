import unittest

import numpy as np

from nodes.FaceCalibration import LAYOUT,apply_face_calibration,calibrate_common_points,fit_calibration,validate_calibration


def sample_points():
    points=np.asarray([[index%8*3.0,index//8*3.0] for index in range(46)])
    points[14:20]=[20,20]
    points[20:26]=[60,20]
    return points


def model():
    return {'schema_version':1,'parts':{'longmaytrai':{'x_scale':1.0,'y_scale':1.0,'x_offset':0.05,'y_offset':0.0}}}


class FaceCalibrationTests(unittest.TestCase):
    def test_position_correction_tracks_rotation_translation_and_scale(self):
        points=sample_points()
        corrected=calibrate_common_points(points,model())
        np.testing.assert_allclose(corrected[:5],points[:5]+[2,0])
        np.testing.assert_allclose(corrected[5:],points[5:])
        rotation=np.asarray([[0,-1],[1,0]])
        transformed=points @ rotation.T*2+[100,200]
        actual=calibrate_common_points(transformed,model())
        np.testing.assert_allclose(actual,corrected @ rotation.T*2+[100,200],atol=1e-9)

    def test_invalid_or_extreme_coefficients_are_rejected(self):
        parameters=model()
        self.assertTrue(validate_calibration(parameters))
        parameters['parts']['longmaytrai']['x_offset']=0.5
        self.assertFalse(validate_calibration(parameters))
        parameters['parts']['longmaytrai']['x_offset']=float('nan')
        self.assertFalse(validate_calibration(parameters))

    def test_native_contours_and_benchmark_points_receive_same_transform(self):
        face={name:np.asarray([[index*2.0+offset*20,index*0.5+10] for index in range(21)]).reshape(-1).tolist() for offset,name in enumerate(LAYOUT)}
        original=np.concatenate([np.asarray(face[name]).reshape(-1,2)[indices] for name,(_,indices) in LAYOUT.items()])
        expected=calibrate_common_points(original,model())
        corrected=apply_face_calibration(face,model())
        actual=np.concatenate([np.asarray(corrected[name]).reshape(-1,2)[indices] for name,(_,indices) in LAYOUT.items()])
        np.testing.assert_allclose(actual,expected,atol=0.051)
        self.assertNotEqual(face['longmaytrai'],corrected['longmaytrai'])

    def test_validation_annotations_never_enter_fitting(self):
        points=sample_points()
        calibration=[{'image':str(index),'split':'calibration','detected':True,'prediction':points.tolist(),'truth':(points+[2,0]).tolist()} for index in range(10)]
        validation=[{'image':'validation','split':'validation','detected':True,'prediction':points.tolist(),'truth':(points+1000).tolist()} for _ in range(50)]
        fitted=fit_calibration(calibration+validation)
        self.assertEqual(fitted['fit_images'],10)
        self.assertNotIn('validation',fitted['fit_image_names'])
        error=np.linalg.norm(calibrate_common_points(points,fitted)-(points+[2,0]),axis=1).mean()
        self.assertLess(error,2.0)


if __name__=='__main__': unittest.main()
