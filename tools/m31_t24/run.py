"""Collect T-24 functional regression and release evidence without rewriting artifacts.

python -B -X utf8 -m tools.m31_t24.run --out reports/m31_t24
python -B -X utf8 -m tools.m31_t24.run --out reports/m31_t24 --run-tests

Exit 2 means preflight failed, tests failed/errored/skipped, or evidence incomplete.
Exit 0 means ready for human review; this command never marks the WBS Done.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import html
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import xml.etree.ElementTree as ET
from tools.m31_t24.release_diagnostics import diagnose_release


ROOT = Path(__file__).resolve().parents[2]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_command(args: list[str], root: Path, log: Path) -> dict:
    env = {**os.environ, 'PYTHONUTF8': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
    with log.open('w', encoding='utf-8') as stream:
        proc = subprocess.run(args, cwd=root, env=env, stdout=stream,
                              stderr=subprocess.STDOUT, check=False)
    return {'command': args, 'returncode': proc.returncode,
            'status': 'PASS' if proc.returncode == 0 else 'FAIL', 'log': log.name}


def junit_counts(path: Path) -> dict:
    """Read actual case outcomes; do not treat a missing report as zero failures."""
    cases = list(ET.parse(path).getroot().iter('testcase'))
    counts = dict(passed=0, failed=0, errors=0, skipped=0, total=len(cases))
    skipped = []
    failed = []
    for case in cases:
        name = case.get('classname', '') + '::' + case.get('name', '')
        if case.find('error') is not None:
            counts['errors'] += 1
            failed.append(name)
        elif case.find('failure') is not None:
            counts['failed'] += 1
            failed.append(name)
        elif case.find('skipped') is not None:
            counts['skipped'] += 1
            skipped.append(name)
        else:
            counts['passed'] += 1
    by_file = {}
    for case in cases:
        # pytest's classname can be tests.test_name.ClassName or test_name.ClassName.
        parts = case.get('classname', '').split('.')
        module = next((p for p in parts if p.startswith('test_')), 'unknown')
        row = by_file.setdefault('tests/' + module + '.py',
                                 dict(passed=0, failed=0, errors=0, skipped=0))
        key = ('errors' if case.find('error') is not None else
               'failed' if case.find('failure') is not None else
               'skipped' if case.find('skipped') is not None else 'passed')
        row[key] += 1
    return {**counts, 'failed_cases': failed, 'skipped_cases': skipped, 'by_file': by_file}


def render_report(plan: dict, result: dict) -> str:
    esc = lambda value: html.escape(str(value))
    rows = ''.join(
        '<tr><td>' + esc(req['id']) + '</td><td>' + esc(req['requirement'])
        + '<p class="note">' + esc(req['note']) + '</p></td><td>'
        + '<br>'.join(esc(p) for p in req['tests']) + '</td></tr>'
        for req in plan['requirements'])
    checks = ''.join('<li><b>' + esc(check['status']) + '</b> — '
                     + esc(' '.join(check['command'][1:])) + ' · <a href="'
                     + esc(check['log']) + '">log</a></li>' for check in result['preflight'])
    requests = ''.join('<li><b>' + esc(row['from']) + ':</b> ' + esc(row['need'])
                       + '</li>' for row in plan['input_requests'])
    steps = ''.join('<li>' + esc(text) + '</li>' for text in plan['execution_order'])
    done = ''.join('<li>' + esc(text) + '</li>' for text in plan['done_requires'])
    changes = ''.join('<li>' + esc(text) + '</li>' for text in plan.get('implementation_notes', []))
    repo = esc(result['repository'])
    tests = esc(json.dumps(result['tests'], ensure_ascii=False, indent=2))
    diagnostics = esc(json.dumps(result.get('release_diagnostics', []), ensure_ascii=False, indent=2))
    return f'''<!doctype html><html lang="vi"><meta charset="utf-8">
<title>Báo cáo kiểm thử T-24</title><style>
body{{font:16px/1.6 Segoe UI,Arial,sans-serif;background:#f1f5f9;color:#172033;margin:0}}
main{{max-width:1160px;margin:28px auto;background:white;padding:30px;border-radius:12px}}
h1,h2{{color:#17466c}}table{{border-collapse:collapse;width:100%;font-size:14px}}
td,th{{border:1px solid #cbd5e1;padding:12px;text-align:left;vertical-align:top}}
th{{background:#eaf2f8}}pre{{background:#f1f5f9;padding:16px;white-space:pre-wrap;overflow-wrap:anywhere}}
.note{{font-size:13px;color:#586474}}.status{{padding:14px;background:#fff3cd;border-left:5px solid #ca8a04}}
li{{margin:8px 0}}a{{color:#075985}}</style><main>
<h1>T-24 — {esc(plan['title'])}</h1>
<p>Người thực hiện: <b>{esc(plan['owner'])}</b> · Review: <b>{esc(plan['reviewer'])}</b>.</p>
<p>Theo WBS: 07/12 09:00–08/12 21:00/2026 (giờ Việt Nam), 3,25 giờ, P0; phụ thuộc chính thức T-14.</p>
<p>Nguồn: {esc(plan['source']['workbook'])}, {esc(plan['source']['sheet'])}!A28:T28.</p>
<p class="status">Trạng thái: <b>{esc(result['status'])}</b>. Evidence theo phạm vi dưới đây; chưa nghiệm thu T-24.
Review của Hùng: PENDING; không thay đổi trạng thái trong Excel.</p>
<p>Repo: {repo}<br>Commit: {esc(result['commit'])}<br>Thời điểm UTC: {esc(result['assessed_at_utc'])}</p>
<h2>Kiểm tra đầu vào</h2><ul>{checks}</ul>
<p>Chi tiết RC, split và bundle nằm trong log. Không tự tải weights khác, đổi targets, fit/calibrate lại hoặc khóa checksum để che lỗi.</p>
<details><summary>Chẩn đoán checksum (chỉ đọc, không bỏ qua xác minh)</summary><pre>{diagnostics}</pre></details>
<h2>Thực hiện trong T-24</h2><ul>{changes}</ul>
<h2>Đối chiếu yêu cầu với test hiện có</h2>
<table><tr><th>Mã</th><th>Tình huống cần đạt</th><th>Test đã có để kiểm tra</th></tr>{rows}</table>
<p class="note">Có file test chưa có nghĩa tình huống đã đạt. Phải xem kết quả của đúng lần chạy. Coverage không thay nghiệm thu.</p>
<h2>Các đầu vào cần lấy</h2><ul>{requests}</ul>
<h2>Thứ tự thực hiện</h2><ol>{steps}</ol>
<h2>Lệnh chạy lại</h2><pre>cd {repo}
python -B -X utf8 -m tools.m31_t24.run --out reports/m31_t24
python -B -X utf8 -m tools.m31_t24.run --out reports/m31_t24 --run-tests</pre>
<p>Mỗi lần chạy tạo thư mục mới; có test_results.json, log và JUnit khi chạy test. Mã thoát 2 nghĩa là còn lỗi hoặc chưa đủ evidence.</p>
<h2>Kết quả test của lần này</h2><pre>{tests}</pre>
<p>{esc(plan['test_scope_note'])}</p>
<h2>Điều kiện Done</h2><ul>{done}</ul>
<p><a href="test_results.json">Mở kết quả JSON</a> · <a href="t24_plan.json">Mở kế hoạch chi tiết</a></p>
</main></html>'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='Parent folder for a new evidence run')
    parser.add_argument('--run-tests', action='store_true', help='Run the existing M31 suite and save JUnit/log')
    args = parser.parse_args()
    plan_path = ROOT / 'm31/t24_plan.json'
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    out = args.out.resolve() / ('T24_' + stamp)
    out.mkdir(parents=True, exist_ok=False)
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    changes = subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT, text=True).splitlines()
    tracked = set(subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0'))
    protected = {p for p in tracked if p and (p.startswith(('configs/', 'artifacts/', 'releases/'))
                 or p in ('data/manifest.jsonl', 'data/pilot_manifest.jsonl',
                          'reports/m31_t13/estimator.pkl', 'reports/m31_t13/selection.json',
                          'reports/m31_t14/calibration.json', 'reports/m31_t14/policy.json',
                          'reports/m31_t14/release_manifest.json', plan['source']['workbook']))}
    rc = json.loads((ROOT / 'releases/rc_v1/release_candidate.json').read_text(encoding='utf-8'))
    protected.update(rc.get('frozen_artifacts', {}))
    protected.update(('reports/m31_t04/targets.jsonl', 'reports/targets_review.csv'))
    before = {p: sha256(ROOT / p) for p in sorted(protected) if (ROOT / p).is_file()}
    result = {'schema_version': 'm31.t24.test_results.v1', 'task_id': 'T-24',
              'status': 'PREPARATION_ONLY', 'task_done': False, 'review_status': 'PENDING',
              'assessed_at_utc': datetime.now(timezone.utc).isoformat(),
              'repository': str(ROOT), 'commit': commit, 'working_tree': changes,
              'python': sys.version, 'platform': platform.platform(),
              'source_workbook_sha256': sha256(ROOT / plan['source']['workbook']),
              'plan_sha256': sha256(plan_path), 'protected_inputs_sha256': before,
              'scope_note': plan['test_scope_note'], 'preflight': [],
              'tests': {'status': 'NOT_RUN', 'passed': None, 'failed': None,
                        'errors': None, 'skipped': None}}
    sources = list((ROOT / 'm31_core').glob('*.py')) + list((ROOT / 'tests').glob('*.py'))
    sources += list((ROOT / 'tools/m31_t24').glob('*.py')) + [ROOT / 'server.py', ROOT / 'detector_adapter.py']
    result['tested_source_sha256'] = {p.relative_to(ROOT).as_posix(): sha256(p) for p in sorted(sources)}
    result['release_diagnostics'] = diagnose_release(ROOT)
    for number, command in enumerate(plan['preflight_commands'], 1):
        result['preflight'].append(run_command([sys.executable, '-B', '-X', 'utf8', *command],
                                               ROOT, out / f'preflight_{number}.log'))
    missing_tests = sorted({p for req in plan['requirements'] for p in req['tests']
                            if not (ROOT / p).is_file()})
    result['missing_mapped_test_files'] = missing_tests
    if args.run_tests:
        junit = out / 'junit.xml'
        run = run_command([sys.executable, '-B', '-X', 'utf8', '-m', 'pytest',
                           *plan['pytest_args'], '--junitxml=' + str(junit)], ROOT, out / 'pytest.log')
        result['tests'] = run
        if junit.is_file():
            try:
                run.update(junit_counts(junit))
            except (ET.ParseError, ValueError) as error:
                run.update(status='ERROR', report_error=str(error))
        else:
            run.update(status='ERROR', report_error='JUnit report missing; counts unavailable')
    result['protected_input_changes'] = [p for p, digest in before.items()
                                         if not (ROOT / p).is_file() or sha256(ROOT / p) != digest]
    preflight_ok = all(check['status'] == 'PASS' for check in result['preflight'])
    tests = result['tests']
    tests_ok = tests.get('status') == 'PASS' and tests.get('total', 0) > 0 and not any(
        tests.get(key, 0) for key in ('failed', 'errors', 'skipped'))
    if not preflight_ok or missing_tests or result['protected_input_changes']:
        result['status'] = 'BLOCKED'
    elif tests_ok:
        result['status'] = 'READY_FOR_REVIEW'
    elif args.run_tests:
        result['status'] = 'TESTS_NOT_ACCEPTED'
    (out / 't24_plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (out / 'test_results.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (out / 'KE_HOACH_T24.html').write_text(render_report(plan, result), encoding='utf-8')
    (out / 'BAO_CAO_T24.html').write_text(render_report(plan, result), encoding='utf-8')
    print(json.dumps({'output': str(out), 'status': result['status'],
                      'tests': {k: tests.get(k) for k in ('status', 'passed', 'failed', 'errors', 'skipped')},
                      'protected_input_changes': result['protected_input_changes']}, ensure_ascii=False, indent=2))
    return 0 if result['status'] == 'READY_FOR_REVIEW' else 2


if __name__ == '__main__':
    raise SystemExit(main())
