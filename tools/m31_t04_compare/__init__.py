"""Offline T04 primary-vs-R2 diagnostic comparison; never an inference feature."""
from tools.m31_t04_compare.primary_snapshot import Box
from tools.m31_t04_compare.r2 import compare_edit_targets, edit_targets_r2_four_pass

__all__ = ['Box', 'compare_edit_targets', 'edit_targets_r2_four_pass']
