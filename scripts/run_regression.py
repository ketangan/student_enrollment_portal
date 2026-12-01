"""Sequential release regression with durable evidence and an unchanged-source check."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def fingerprint():
    names = subprocess.check_output(['git', 'ls-files', '-co', '--exclude-standard'], cwd=ROOT).decode().splitlines()
    digest = hashlib.sha256()
    for name in sorted(set(names)):
        path = ROOT / name
        if path.is_file():
            digest.update(name.encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def commands(output):
    python = sys.executable
    result = [('migration-drift', [python, 'manage.py', 'makemigrations', '--check', '--dry-run'])]
    for name, selection, marker in [('application', 'not migration', 'not browser'),
                                    ('migrations', 'migration', 'not browser'),
                                    ('browser', 'not migration', 'browser')]:
        result.append((name, [python, '-m', 'coverage', 'run', '--data-file=' + str(output / ('coverage-' + name)),
            '--source=scheduling,core,testing', '-m', 'pytest', '-p', 'testing.browser', '-k', selection,
            '-m', marker, '--reuse-db', '--maxfail=0']))
    result += [
        ('javascript', [shutil.which('node') or 'node', '--test', '--experimental-test-coverage',
            '--test-coverage-lines=90', '--test-coverage-branches=90', '--test-coverage-functions=90',
            *[str(path) for path in sorted((ROOT / 'scripts/tests').glob('*.test.cjs'))]]),
        ('coverage-combine', [python, '-m', 'coverage', 'combine', '--keep',
            *[str(output / ('coverage-' + name)) for name in ('application', 'migrations', 'browser')]]),
        ('coverage-report', [python, '-m', 'coverage', 'report']),
        ('coverage-json', [python, '-m', 'coverage', 'json', '-o', str(output / 'coverage.json')]),
        ('coverage-scope', [python, '-m', 'testing.coverage_scope', str(output / 'coverage.json'), str(output / 'coverage-established.json')]),
        ('module-floor', [python, '-m', 'testing.coverage_gate', str(output / 'coverage-established.json')]),
    ]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--detach', action='store_true')
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if args.detach:
        if (output / 'status.json').exists():
            parser.error('Use a new output directory; never overwrite prior run evidence.')
        with (output / 'runner.log').open('w') as log:
            process = subprocess.Popen([sys.executable, __file__, '--output', str(output)], cwd=ROOT,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        print(f'Regression runner PID {process.pid}; status: {output / "status.json"}')
        return
    import fcntl
    # All stages use the same disposable database, never concurrently.
    lock = (ROOT / 'test-results/regression.lock').open('w')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    now = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    status = dict(status='running', pid=os.getpid(), started_at=now(), steps=[], fingerprint=fingerprint(),
        revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip())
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
    try:
        for name, command in commands(output):
            step = dict(name=name, command=command, started_at=now())
            status['steps'].append(step)
            status['current_step'] = name
            write()
            with (output / (name + '.log')).open('w') as log:
                result = subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
            step.update(exit_code=result.returncode, finished_at=now())
            write()
        status['exit_code'] = int(any(step['exit_code'] for step in status['steps']))
    except BaseException as exc:
        status.update(exit_code=1, error=repr(exc))
    finally:
        status.update(finished_at=now(), final_fingerprint=fingerprint())
        status['source_unchanged'] = status['fingerprint'] == status['final_fingerprint']
        status['exit_code'] = status['exit_code'] or int(not status['source_unchanged'])
        status['status'] = 'failed' if status['exit_code'] else 'passed'
        write()
        lock.close()
    raise SystemExit(status['exit_code'])


if __name__ == '__main__':
    main()
