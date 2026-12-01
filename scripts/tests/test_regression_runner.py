import json
import sys

import pytest

from scripts import run_regression
from scripts.run_regression import commands


def test_release_runner_includes_browser_and_all_coverage_partitions(tmp_path):
    steps = dict(commands(tmp_path))
    assert list(steps)[:4] == ['migration-drift', 'application', 'migrations', 'browser']
    assert steps['browser'][-3:] == ['browser', '--reuse-db', '--maxfail=0']
    for name in ('application', 'migrations', 'browser'):
        assert str(tmp_path / ('coverage-' + name)) in steps['coverage-combine']
        assert '--source=scheduling,core,testing' in steps[name]
    assert steps['module-floor'][-1] == str(tmp_path / 'coverage-established.json')
    assert '--test-coverage-branches=90' in steps['javascript']


@pytest.mark.parametrize('step_exit,changed,expected', [(0, False, 0), (1, False, 1), (0, True, 1)])
def test_runner_records_actual_exit_and_rejects_changed_source(tmp_path, monkeypatch, step_exit, changed, expected):
    (tmp_path / 'test-results').mkdir()
    output = tmp_path / 'evidence'
    monkeypatch.setattr(run_regression, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['run_regression', '--output', str(output)])
    monkeypatch.setattr(sys, 'platform', 'linux')
    fingerprints = iter(['before', 'after' if changed else 'before'])
    monkeypatch.setattr(run_regression, 'fingerprint', lambda: next(fingerprints))
    monkeypatch.setattr(run_regression.subprocess, 'check_output', lambda *a, **kw: b'test-revision\n')
    monkeypatch.setattr(run_regression, 'commands', lambda _: [
        ('first', [sys.executable, '-c', f'print("evidence"); raise SystemExit({step_exit})']),
        ('second', [sys.executable, '-c', 'print("still checked")']),
    ])
    with pytest.raises(SystemExit) as exit_info:
        run_regression.main()
    assert exit_info.value.code == expected
    status = json.loads((output / 'status.json').read_text())
    assert status['status'] == ('failed' if expected else 'passed')
    assert status['exit_code'] == expected
    assert status['source_unchanged'] is (not changed)
    assert [step['exit_code'] for step in status['steps']] == [step_exit, 0]
    assert status['revision'] == 'test-revision' and status['finished_at']
    assert (output / 'first.log').read_text().strip() == 'evidence'
    assert (output / 'second.log').read_text().strip() == 'still checked'
