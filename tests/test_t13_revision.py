"""Review amendments change one category, without silently rewriting geometry."""
from copy import deepcopy
import unittest
from tools.m31_t13.review_revision import revise_document


class TestReviewRevision(unittest.TestCase):
    def setUp(self):
        self.doc = {'name': 'fixture', 'frames': [{'objects': [
            {'category': 'traffic sign', 'poly2d': []},
            {'category': 'car', 'id': 12, 'attributes': {'occluded': True}, 'box2d': {'x1': 1, 'y1': 2, 'x2': 20, 'y2': 30}},
            {'category': 'car', 'id': 17, 'box2d': {'x1': 40, 'y1': 2, 'x2': 60, 'y2': 30}}]}]}
        self.change = {'image_id': 'fixture', 'gt_index_zero_based': 0,
                       'old_class_from_review_context': 'car', 'requested_new_class': 'truck'}

    def test_one_category_only_and_original_immutable(self):
        original = deepcopy(self.doc)
        expected = deepcopy(self.doc); expected['frames'][0]['objects'][1]['category'] = 'truck'
        self.assertEqual(revise_document(self.doc, self.change), expected)
        self.assertEqual(self.doc, original)

    def test_wrong_old_label_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Old GT category'):
            revise_document(self.doc, {**self.change, 'old_class_from_review_context': 'bus'})

    def test_identity_and_out_of_range_rejected(self):
        with self.assertRaisesRegex(ValueError, 'identity'):
            revise_document(self.doc, {**self.change, 'image_id': 'other'})
        for index in (-1, 2, True):
            with self.assertRaisesRegex(ValueError, 'index'):
                revise_document(self.doc, {**self.change, 'gt_index_zero_based': index})

    def test_unsupported_amendment_rejected(self):
        with self.assertRaisesRegex(ValueError, 'category'):
            revise_document(self.doc, {**self.change, 'requested_new_class': 'unapproved'})


if __name__ == '__main__': unittest.main()
