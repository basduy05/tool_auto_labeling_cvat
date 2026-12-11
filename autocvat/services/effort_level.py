"""One display scale for total edit units. No GT access, fitting or route changes."""
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path

POLICY_PATH = Path(__file__).resolve().parents[2] / 'configs' / 'effort_levels.json'
SCHEMA = 'm31.effort.total_units_policy.v1'
COMPONENTS = ('delete_boxes', 'relabel_operations', 'resize_operations', 'add_boxes')


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def verify(policy):
    if (policy.get('schema_version') != SCHEMA or policy.get('metric') != 'total_edit_units' or
            policy.get('validated') is not False):
        raise ValueError('Policy mức công sửa không hợp lệ')
    t = policy.get('thresholds') or {}
    if not all(number(t.get(k)) for k in ('t50', 't85')) or not t['t50'] < t['t85']:
        raise ValueError('Ngưỡng mức công sửa không hợp lệ')
    if policy.get('policy_id') != digest({k:v for k,v in policy.items() if k != 'policy_id'}):
        raise ValueError('Hash policy mức công sửa không khớp')
    return policy


@lru_cache(maxsize=4)
def _read_policy(path, modified_ns, size):
    return verify(json.loads(Path(path).read_text(encoding='utf-8')))


def load_policy():
    stat = POLICY_PATH.stat()
    return _read_policy(str(POLICY_PATH), stat.st_mtime_ns, stat.st_size)


def total_units(correction):
    """Require every component; relabel+resize already counts a both-box twice."""
    c = correction or {}
    values, states = c.get('estimates') or {}, c.get('component_status') or {}
    keys = (*COMPONENTS, 'total_edit_units')
    if (c.get('status') != 'available' or any(states.get(k) != 'available' or not number(values.get(k)) for k in keys)):
        return None
    total = sum(values[k] for k in COMPONENTS)
    if not math.isclose(total, values['total_edit_units'], rel_tol=1e-8, abs_tol=1e-8):
        return None
    return values['total_edit_units']


def classify(correction, *, available=True, policy=None):
    out = {'schema_version':'m31.effort.total_units_label.v1', 'status':'unavailable', 'level':None,
           'metric':'total_edit_units', 'total_edit_units':None, 'validated':False,
           'basis':'original_annotations_before_filter', 'source_kind':(correction or {}).get('estimation_kind', 'correction_estimator'),
           'policy_id':None, 'thresholds':None, 'reason':'Chưa đủ bốn thành phần công sửa hoặc kết quả đã hết hiệu lực; cần chấm lại.'}
    try:
        pol = verify(policy) if policy is not None else load_policy()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        out['reason'] = 'Chưa có policy mức công sửa hợp lệ: ' + str(exc)
        return out
    out.update(policy_id=pol['policy_id'], thresholds=pol['thresholds'])
    total = total_units(correction) if available else None
    if total is None:
        return out
    t = pol['thresholds']
    level = 'low' if total < t['t50'] else 'medium' if total < t['t85'] else 'high'
    out.update(status='available', level=level, total_edit_units=total, reason=None)
    return out
