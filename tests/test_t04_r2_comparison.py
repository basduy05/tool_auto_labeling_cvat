"""Primary preservation and R2 class-first four-pass matching boundaries."""
from copy import deepcopy
import unittest

from tools.m31_t04_compare import Box, compare_edit_targets, edit_targets_r2_four_pass
from tools.m31_t04_compare.primary_snapshot import edit_targets
from tools.m31_t04_compare.run import ensure_tune_only

SCOPE = {'car', 'pedestrian', 'traffic light'}
GT = Box('car', (0., 0., 10., 10.))


class TestR2Comparison(unittest.TestCase):
    def test_threshold_boundaries_and_semantic_categories(self):
        for width, label, primary, reference in [(10, 'car', 'TP', 'TP'),
                (7.5, 'car', 'TP', 'TP'), (5, 'car', 'resize', 'TP'),
                (1, 'car', None, 'resize'), (.99, 'car', None, None),
                (5, 'pedestrian', 'both', 'relabel'), (1, 'pedestrian', None, 'both'),
                (10, 'pedestrian', 'relabel', 'relabel')]:
            with self.subTest(width=width, label=label):
                p = Box(label, (0., 0., width, 10.))
                result = compare_edit_targets([p], [GT], SCOPE)
                for name, kind in [('primary', primary), ('r2_reference', reference)]:
                    self.assertEqual(result[name]['counts'], {kind: 1} if kind else {'delete': 1, 'add': 1})

    def test_class_priority_cannot_be_replaced_by_changing_two_thresholds(self):
        gt = [Box('car', (0, 0, 8, 10)), Box('pedestrian', (0, 0, 10, 10))]
        pred = [Box('car', (0, 0, 10, 10))]
        r2 = edit_targets_r2_four_pass(pred, gt, SCOPE)
        shortcut = edit_targets(pred, gt, SCOPE, pair_iou=.1, keep_iou=.5)
        self.assertEqual(r2['counts'], {'TP': 1, 'add': 1})
        self.assertEqual(shortcut['counts'], {'relabel': 1, 'add': 1})
        self.assertEqual(next(o['gt_index'] for o in r2['operations'] if o['kind'] == 'TP'), 0)

    def test_all_four_passes_consume_each_input_once(self):
        gt = [Box('car', (x, 0, x+10, 10)) for x in (0, 20, 40, 60, 120)]
        pred = [Box(label, (x, 0, x+w, 10)) for label, x, w in [('car', 0, 5), ('pedestrian', 20, 5), ('car', 40, 1), ('pedestrian', 60, 1), ('car', 100, 10)]]
        r = edit_targets_r2_four_pass(pred, gt, SCOPE)
        self.assertEqual(r['counts'], {'TP': 1, 'relabel': 1, 'resize': 1, 'both': 1, 'delete': 1, 'add': 1})
        self.assertEqual(r['B_full'], 6)
        for key, values in [('pred_index', pred), ('gt_index', gt)]:
            self.assertEqual(sorted(o[key] for o in r['operations'] if key in o), list(range(len(values))))

    def test_dummy_nodes_and_mask_prevent_invalid_assignments(self):
        gt = [GT, Box('traffic light', (100, 100, 110, 110))]
        pred = [Box('car', (0, 0, 5, 10)), Box('pedestrian', (300, 300, 310, 310))]
        r = edit_targets_r2_four_pass(pred, gt, SCOPE)
        self.assertEqual(r['counts'], {'TP': 1, 'delete': 1, 'add': 1})

    def test_same_class_stage_has_global_assignment_not_greedy(self):
        gt = [GT, Box('car', (-3, 0, 7, 10))]
        pred = [Box('car', (0, 0, 10, 10)), Box('car', (3, 0, 13, 10))]
        r = edit_targets_r2_four_pass(pred, gt, SCOPE)
        self.assertEqual(r['counts'], {'TP': 2})
        self.assertEqual({(o['pred_index'], o['gt_index']) for o in r['operations']}, {(0, 1), (1, 0)})

    def test_duplicates_empty_and_ignored_regular_priority(self):
        pred = [GT, GT]
        r = edit_targets_r2_four_pass(pred, [GT], SCOPE)
        self.assertEqual(r['counts'], {'TP': 1, 'delete': 1})
        self.assertTrue(r['needs_adjudication'])
        for p, g, counts in [([], [], {}), ([], [GT], {'add': 1}), ([GT], [], {'delete': 1})]:
            self.assertEqual(edit_targets_r2_four_pass(p, g, SCOPE)['counts'], counts)
        r = edit_targets_r2_four_pass([GT], [Box('car', (0, 0, 20, 20), ignored=True), GT], SCOPE)
        self.assertEqual(r['counts'], {'ignore': 1, 'TP': 1})

    def test_invalid_unsupported_and_ignore_do_not_disappear(self):
        gt = [Box('car', (0, 0, 20, 20), ignored=True), Box('train', (100, 100, 110, 110)), Box('car', (0, 0, 0, 1))]
        r = edit_targets_r2_four_pass([GT], gt, SCOPE)
        self.assertEqual(r['counts'], {'ignore': 2, 'unsupported': 1, 'invalid_geometry': 1})
        self.assertEqual(r['N_GT_unsupported_by_class'], {'train': 1})
        self.assertEqual(r['B_full'], 0)
        self.assertTrue(r['needs_adjudication'])

    def test_comparison_is_read_only_and_retains_primary(self):
        pred, gt = [Box('car', (0, 0, 5, 10))], [GT]
        original = deepcopy((pred, gt))
        r = compare_edit_targets(pred, gt, SCOPE)
        self.assertEqual(r['primary'], edit_targets(pred, gt, SCOPE, pair_iou=.5, keep_iou=.75))
        self.assertEqual(r['delta_B_full_r2_minus_primary'], -1)
        self.assertEqual((pred, gt), original)
        self.assertTrue(r['reference_is_diagnostic_only'])

    def test_holdout_refusal_and_ignore_threshold_validation(self):
        for split in ('MetaTrain', 'Calib', 'Test', 'Pilot'):
            with self.assertRaises(ValueError): ensure_tune_only({'a': {'split': split}}, {'a': {'split': split}})
        ensure_tune_only({'a': {'split': 'Tune'}}, {'a': {'split': 'Tune'}})
        for invalid in (True, 0, 2, float('nan')):
            with self.assertRaises(ValueError): edit_targets_r2_four_pass([], [], SCOPE, ignore_ioa=invalid)


if __name__ == '__main__':
    unittest.main()
