"""Read-only diagnostics; formatting matches never override strict RC verification."""
import hashlib
import itertools
import json
from pathlib import Path


def diagnose_release(root: Path) -> list[dict]:
    manifest = json.loads((root / 'reports/m31_t14/release_manifest.json').read_text(encoding='utf-8'))
    rows = []
    for name, expected in manifest.get('artifact_sha256', {}).items():
        path = root / name
        row = {'path': name, 'expected_sha256': expected}
        if not path.is_file():
            rows.append({**row, 'status': 'MISSING'})
            continue
        raw = path.read_bytes()
        actual = hashlib.sha256(raw).hexdigest()
        row.update(actual_sha256=actual, status='MATCH' if actual == expected else 'MISMATCH')
        if actual != expected and path.suffix == '.json':
            obj = json.loads(raw)
            for indent, sort, ascii_, end, newline in itertools.product(
                    (None, 2, 4), (False, True), (False, True), ('', '\n'), ('\n', '\r\n')):
                value = (json.dumps(obj, indent=indent, sort_keys=sort, ensure_ascii=ascii_) + end)
                candidate = value.replace('\n', newline).encode('utf-8')
                if hashlib.sha256(candidate).hexdigest() == expected:
                    row.update(status='FORMATTING_MISMATCH',
                               matching_serialization={'indent': indent, 'sort_keys': sort,
                                                       'ensure_ascii': ascii_, 'ending': repr(end),
                                                       'newline': repr(newline)})
                    break
        rows.append(row)
    return rows
