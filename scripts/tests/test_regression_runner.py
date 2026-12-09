import json
import os
import sys
from unittest.mock import Mock

import pytest

from scripts import run_regression
from scripts.run_regression import commands


def test_release_runner_includes_browser_and_all_coverage_partitions(tmp_path):
    steps = dict(commands(tmp_path))
    assert list(steps)[:5] == ['migration-drift', 'application-1', 'application-2', 'migrations', 'browser']
    assert '--regression-group=browser' in steps['browser']
    for name in ('application-1', 'application-2', 'migrations', 'browser'):
        assert str(tmp_path / ('coverage-' + name)) in steps['coverage-combine']
        assert '--source=scheduling,core,testing' in steps[name]
        assert str(tmp_path / (name + '.json')) in steps['test-inventory']
        assert ('--create-db' in steps[name]) == (name == 'migrations')
    assert steps['module-floor'][-1] == str(tmp_path / 'coverage-established.json')
    assert '--test-coverage-branches=90' in steps['javascript']
    assert any(arg.endswith('tests/visual/comparison.test.cjs') for arg in steps['visual-javascript'])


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
    monkeypatch.setattr(run_regression, 'commands', lambda *args: [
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


def test_workers_really_overlap_and_use_different_databases(tmp_path):
    code = '''import os, pathlib, sys, time
root = pathlib.Path(sys.argv[1])
(root / sys.argv[2]).touch()
deadline = time.monotonic() + 4
while not ((root / 'one').exists() and (root / 'two').exists()):
    if time.monotonic() > deadline:
        raise SystemExit('Workers did not overlap')
    time.sleep(0.02)
print(os.environ['PONTORA_TEST_DATABASE_URL'])
'''
    status = {'steps': []}
    env = dict(os.environ, PONTORA_TEST_DATABASE_URL='postgresql://localhost/test_pontora_local')
    run_regression.run_steps([
        ('application-1', [sys.executable, '-c', code, str(tmp_path), 'one']),
        ('application-2', [sys.executable, '-c', code, str(tmp_path), 'two']),
    ], output=tmp_path, env=env, status=status, write=Mock())
    assert [step['exit_code'] for step in status['steps']] == [0, 0]
    assert {step['database'] for step in status['steps']} == {'test_pontora_local_app_1', 'test_pontora_local_app_2'}
    assert 'test_pontora_local_app_1' in (tmp_path / 'application-1.log').read_text()
    assert 'test_pontora_local_app_2' in (tmp_path / 'application-2.log').read_text()


@pytest.mark.parametrize('failure', ['launch', 'interrupt'])
def test_runner_stops_started_children_on_launch_error_or_interrupt(tmp_path, monkeypatch, failure):
    real_popen = run_regression.subprocess.Popen
    children = []

    def popen(*args, **kwargs):
        if children:
            raise OSError('Cannot launch second child')
        child = real_popen(*args, **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(run_regression.subprocess, 'Popen', popen)
    writer = Mock(side_effect=KeyboardInterrupt()) if failure == 'interrupt' else Mock()
    status = {'steps': []}
    with pytest.raises(KeyboardInterrupt if failure == 'interrupt' else OSError):
        run_regression.run_steps([
            ('one', [sys.executable, '-c', 'import time; time.sleep(60)']),
            ('two', [sys.executable, '-c', 'pass']),
        ], output=tmp_path, env=dict(os.environ), status=status, write=writer)
    assert children and children[0].poll() is not None
    assert status['steps'][0]['interrupted']


def test_worker_count_is_bounded_and_sequential_mode_keeps_same_commands(tmp_path):
    assert run_regression.partitions(1) == ['application-1', 'migrations', 'browser']
    with pytest.raises(ValueError):
        run_regression.partitions(10)
    for workers in (1, 2):
        steps = dict(commands(tmp_path, workers))
        assert len(steps['test-inventory'][3:]) == workers + 2
        assert '--regression-shards=' + str(workers) in steps['application-1']


def test_fingerprint_includes_untracked_files_and_ignores_directories(tmp_path, monkeypatch):
    monkeypatch.setattr(run_regression, 'ROOT', tmp_path)
    (tmp_path / 'a.py').write_text('original')
    (tmp_path / 'new.py').write_text('new')
    (tmp_path / 'nested').mkdir()
    monkeypatch.setattr(run_regression.subprocess, 'check_output', lambda *a, **kw: b'new.py\na.py\na.py\nnested\n')
    first = run_regression.fingerprint()
    (tmp_path / 'new.py').write_text('changed')
    assert run_regression.fingerprint() != first


def test_detached_runner_preserves_requested_mode_and_refuses_old_evidence(tmp_path, monkeypatch, capsys):
    popen = Mock(return_value=Mock(pid=1234))
    monkeypatch.setattr(run_regression.subprocess, 'Popen', popen)
    monkeypatch.setattr(sys, 'argv', ['runner', '--output', str(tmp_path), '--detach', '--workers', '1', '--serial'])
    run_regression.main()
    args, kwargs = popen.call_args
    assert args[0][-3:] == ['--workers', '1', '--serial']
    assert kwargs['start_new_session'] is True
    assert '1234' in capsys.readouterr().out
    (tmp_path / 'status.json').write_text('{}')
    with pytest.raises(SystemExit) as exc:
        run_regression.main()
    assert exc.value.code == 2 and popen.call_count == 1


def test_stop_children_cleans_orphan_groups_and_escalates_unresponsive_process(monkeypatch):
    import signal
    import subprocess
    completed = Mock(pid=123, poll=Mock(return_value=0))
    stuck = Mock(pid=456, poll=Mock(return_value=None),
                 wait=Mock(side_effect=[subprocess.TimeoutExpired('worker', 10), 0]))
    kill = Mock()
    monkeypatch.setattr(run_regression.os, 'killpg', kill)
    run_regression.stop_children([completed, stuck])
    assert kill.call_args_list[0].args == (123, signal.SIGTERM)
    assert kill.call_args_list[-1].args == (456, signal.SIGKILL)
    with pytest.raises(KeyboardInterrupt):
        run_regression.interrupted(signal.SIGTERM, None)
