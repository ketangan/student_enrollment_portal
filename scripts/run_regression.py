"""Isolated regression workers with complete inventory, coverage and run evidence."""
import argparse
from contextlib import ExitStack
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from testing.safety import regression_database_url, test_database


def fingerprint():
    names = subprocess.check_output(['git', 'ls-files', '-co', '--exclude-standard'], cwd=ROOT).decode().splitlines()
    digest = hashlib.sha256()
    for name in sorted(set(names)):
        path = ROOT / name
        if path.is_file():
            digest.update(name.encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def partitions(workers):
    if workers not in (1, 2):
        raise ValueError('Use one or two application workers')
    return [f'application-{i + 1}' for i in range(workers)] + ['migrations', 'browser']


def commands(output, workers=2):
    python = sys.executable
    names = partitions(workers)
    result = [('migration-drift', [python, 'manage.py', 'makemigrations', '--check', '--dry-run'])]
    for name in names:
        group = 'application' if name.startswith('application-') else name
        shard = int(name.rsplit('-', 1)[1]) - 1 if group == 'application' else 0
        result.append((name, [python, '-m', 'coverage', 'run', '--data-file=' + str(output / ('coverage-' + name)),
            '--source=scheduling,core,testing', '-m', 'pytest', '-p', 'testing.browser',
            '--regression-group=' + group, '--regression-shards=' + str(workers if group == 'application' else 1),
            '--regression-shard=' + str(shard), '--regression-manifest=' + str(output / (name + '.json')),
            '--junitxml=' + str(output / (name + '.xml')), '--reuse-db',
            # Repeated rollback/upgrade tests accumulate PostgreSQL dropped-column
            # slots. Rebuild only the fixed, disposable migration worker database.
            *(['--create-db'] if group == 'migrations' else []), '--maxfail=0']))
    result += [
        ('javascript', [shutil.which('node') or 'node', '--test', '--experimental-test-coverage',
            '--test-coverage-lines=90', '--test-coverage-branches=90', '--test-coverage-functions=90',
            *[str(path) for path in sorted((ROOT / 'scripts/tests').glob('*.test.cjs'))]]),
        # Visual-comparison contract. Its browser driver is exercised by real
        # captures, so it stays outside the unit-coverage thresholds above.
        ('visual-javascript', [shutil.which('node') or 'node', '--test',
            *[str(path) for path in sorted((ROOT / 'tests/visual').glob('*.test.cjs'))]]),
        ('test-inventory', [python, '-m', 'testing.partition_check',
            *[str(output / (name + '.json')) for name in names]]),
        ('coverage-combine', [python, '-m', 'coverage', 'combine', '--keep',
            *[str(output / ('coverage-' + name)) for name in names]]),
        ('coverage-report', [python, '-m', 'coverage', 'report']),
        ('coverage-json', [python, '-m', 'coverage', 'json', '-o', str(output / 'coverage.json')]),
        ('coverage-scope', [python, '-m', 'testing.coverage_scope', str(output / 'coverage.json'), str(output / 'coverage-established.json')]),
        ('module-floor', [python, '-m', 'testing.coverage_gate', str(output / 'coverage-established.json')]),
    ]
    return result


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def stop_children(processes):
    running = [process for process in processes if process.poll() is None]
    # A failed worker may have exited while leaving a browser child alive.
    for process in processes:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    for process in running:
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def run_steps(steps, *, output, env, status, write):
    """Launch a wave together; failures do not cancel other coverage partitions."""
    running = []
    with ExitStack() as stack:
        try:
            for name, command in steps:
                worker_env = dict(env)
                step = dict(name=name, command=command, started_at=now())
                if name.startswith('application-') or name in ('migrations', 'browser'):
                    database = regression_database_url(env['PONTORA_TEST_DATABASE_URL'], name)
                    worker_env['PONTORA_TEST_DATABASE_URL'] = database
                    worker_env['PONTORA_TEST_MEDIA_ROOT'] = str(output / 'media' / name)
                    step['database'] = test_database(database)['NAME']
                status['steps'].append(step)
                log = stack.enter_context((output / (name + '.log')).open('w'))
                try:
                    process = subprocess.Popen(command, cwd=ROOT, env=worker_env, stdin=subprocess.DEVNULL,
                        stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                except OSError as exc:
                    step.update(exit_code=1, finished_at=now(), error=str(exc))
                    raise
                running.append((process, step))
                step['pid'] = process.pid
                write()
            pending = list(running)
            while pending:
                for process, step in list(pending):
                    code = process.poll()
                    if code is not None:
                        step.update(exit_code=code, finished_at=now())
                        pending.remove((process, step))
                status['current_steps'] = [step['name'] for _, step in pending]
                write()
                if pending:
                    time.sleep(0.2)
        finally:
            stop_children([process for process, _ in running])
            for process, step in running:
                if 'exit_code' not in step:
                    step.update(exit_code=process.returncode, finished_at=now(), interrupted=True)


def interrupted(signum, frame):
    raise KeyboardInterrupt(f'Regression stopped by signal {signum}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--detach', action='store_true')
    parser.add_argument('--workers', type=int, choices=(1, 2), default=2)
    parser.add_argument('--serial', action='store_true', help='Run identical partitions sequentially for comparison')
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'status.json').exists():
        parser.error('Use a new output directory; never overwrite prior run evidence.')
    if args.detach:
        command = [sys.executable, __file__, '--output', str(output), '--workers', str(args.workers)]
        if args.serial:
            command.append('--serial')
        with (output / 'runner.log').open('w') as log:
            process = subprocess.Popen(command, cwd=ROOT,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        print(f'Regression runner PID {process.pid}; status: {output / "status.json"}')
        return
    import fcntl
    # One orchestrator owns the fixed disposable worker databases at a time.
    lock = (ROOT / 'test-results/regression.lock').open('w')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    status = dict(status='running', pid=os.getpid(), started_at=now(), steps=[], fingerprint=fingerprint(),
        revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip(),
        application_workers=args.workers, parallel=not args.serial)
    def write():
        temp = output / 'status.tmp'
        temp.write_text(json.dumps(status, indent=2))
        temp.replace(output / 'status.json')
    env = dict(os.environ, DJANGO_SETTINGS_MODULE='testing.settings', PONTORA_BROWSER_QA='1',
        PONTORA_BROWSER_OUTPUT=str(output / 'browser'), COVERAGE_FILE=str(output / '.coverage'))
    env.setdefault('PONTORA_TEST_DATABASE_URL', 'postgresql://localhost:5432/test_pontora_local')
    write()
    if sys.platform == 'darwin':
        subprocess.Popen(['/usr/bin/caffeinate', '-i', '-t', '7200', '-w', str(os.getpid())],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    old_term = signal.signal(signal.SIGTERM, interrupted)
    try:
        test_database(env['PONTORA_TEST_DATABASE_URL'])
        all_steps = commands(output, args.workers)
        run_steps(all_steps[:1], output=output, env=env, status=status, write=write)
        split = 1 + len(partitions(args.workers)) + 1
        waves = [[step] for step in all_steps[1:split]] if args.serial else [all_steps[1:split]]
        waves += [[step] for step in all_steps[split:]]
        for wave in waves:
            run_steps(wave, output=output, env=env, status=status, write=write)
        status['exit_code'] = int(any(step['exit_code'] for step in status['steps']))
    except BaseException as exc:
        status.update(exit_code=1, error=repr(exc))
    finally:
        signal.signal(signal.SIGTERM, old_term)
        status.update(finished_at=now(), final_fingerprint=fingerprint(), current_steps=[])
        status['source_unchanged'] = status['fingerprint'] == status['final_fingerprint']
        status['exit_code'] = status['exit_code'] or int(not status['source_unchanged'])
        status['status'] = 'failed' if status['exit_code'] else 'passed'
        write()
        lock.close()
    raise SystemExit(status['exit_code'])


if __name__ == '__main__':
    main()
