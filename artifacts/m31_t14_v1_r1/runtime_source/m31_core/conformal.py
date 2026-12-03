"""T-14 fixed, absolute-residual split conformal for nonnegative B_full.

Calibration is offline. The inference function accepts only a point prediction
and a validated artifact, never GT. Nominal marginal coverage is not a box
probability, conditional guarantee, or OOD guarantee.
"""
from __future__ import annotations

import math
from numbers import Real


def nonnegative(value, name):
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value) or value < 0:
        raise ValueError('Invalid nonnegative finite number: ' + name)
    return float(value)


def conformal_rank(n):
    if isinstance(n, bool) or not isinstance(n, int) or n <= 0:
        raise ValueError('Calibration count must be a positive integer')
    # Exact ceil((n+1)*9/10); avoid interpolation and floating point rank drift.
    return (9 * (n + 1) + 9) // 10


def fit_calibration(targets, estimates, *, independent=True, min_samples=300):
    if type(independent) is not bool or type(min_samples) is not int or min_samples < 1:
        raise ValueError('Invalid calibration eligibility settings')
    targets, estimates = list(targets), list(estimates)
    if len(targets) != len(estimates):
        raise ValueError('Calibration target/prediction length mismatch')
    residuals = [abs(nonnegative(y, 'B_full') - nonnegative(p, 'Bhat'))
                 for y, p in zip(targets, estimates)]
    n = len(residuals)
    k = conformal_rank(n) if n else None
    reasons = []
    if not independent:
        reasons.append('calib_not_independent')
    if n < min_samples:
        reasons.append('insufficient_calib_under_declared_release_policy')
    if k is None or k > n:
        reasons.append('finite_order_statistic_unavailable')
    return {
        'schema_version': 'm31.calibration.v1',
        'method': 'split_conformal_absolute_residual_fixed_q',
        'alpha': 0.10,
        'coverage_level': 0.90 if not reasons else None,
        'status': 'calibrated' if not reasons else 'uncalibrated',
        'q': sorted(residuals)[k - 1] if not reasons else None,
        'n_cal': n, 'rank_1_based': k, 'min_samples_policy': min_samples,
        'independent': independent, 'reasons': reasons,
        'residual_definition': 'abs(B_full - Bhat)',
        'interval_definition': '[max(0,Bhat-q), Bhat+q]',
        'interpretation': 'Nominal marginal B_full interval; exchangeability required. No conditional/OOD guarantee.',
    }


def validate_calibration(calibration):
    c = calibration
    if not isinstance(c, dict) or c.get('schema_version') != 'm31.calibration.v1':
        raise ValueError('Unsupported calibration schema')
    if c.get('method') != 'split_conformal_absolute_residual_fixed_q' or c.get('alpha') != .10:
        raise ValueError('Unsupported conformal method/alpha')
    if type(c.get('n_cal')) is not int or c['n_cal'] < 0:
        raise ValueError('Invalid calibration n')
    if type(c.get('min_samples_policy')) is not int or c['min_samples_policy'] < 1:
        raise ValueError('Invalid minimum calibration policy')
    rank = conformal_rank(c['n_cal']) if c['n_cal'] else None
    if c.get('rank_1_based') != rank or type(c.get('independent')) is not bool:
        raise ValueError('Calibration rank/independence mismatch')
    if not isinstance(c.get('reasons'), list):
        raise ValueError('Missing calibration reasons')
    if c.get('status') == 'calibrated':
        nonnegative(c.get('q'), 'q')
        if (not c['independent'] or c['n_cal'] < c['min_samples_policy'] or
                rank > c['n_cal'] or c.get('coverage_level') != .90 or c['reasons']):
            raise ValueError('Ineligible calibrated artifact')
    elif c.get('status') == 'uncalibrated':
        if c.get('q') is not None or c.get('coverage_level') is not None or not c['reasons']:
            raise ValueError('Uncalibrated artifact must not claim a finite 90% interval')
    else:
        raise ValueError('Invalid calibration status')


def predict_interval(estimate, calibration):
    validate_calibration(calibration)
    if estimate is None or calibration['status'] != 'calibrated':
        return None
    point = nonnegative(estimate, 'Bhat')
    q = nonnegative(calibration['q'], 'q')
    upper = point + q
    if not math.isfinite(upper):
        raise ValueError('Non-finite interval endpoint')
    return [max(0.0, point - q), upper]
