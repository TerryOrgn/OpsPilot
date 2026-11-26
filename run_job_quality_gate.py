"""Explicit JOB unit suite with fail-closed JSON evidence. No live discovery."""
import argparse
import json
import math
import os
from pathlib import Path
import socket
import subprocess
import sys
import unittest

DEFAULT_MODULES = ('test_job_runtime', 'test_job_cron', 'test_job_ui',
                   'test_job_ai_analysis', 'test_job_quality_gate', 'test_db_proxy')


def validate(path):
    try:
        report = json.loads(Path(path).read_text())
        if not isinstance(report, dict) or report.get('schema_version') != 1:
            return False
        if report.get('evidence_kind') == 'command_exit':
            return (type(report.get('command_exit_code')) is int
                    and report['command_exit_code'] == 0
                    and report.get('timed_out') is False
                    and report.get('status') == 'TEST_PASS'
                    and isinstance(report.get('command'), list)
                    and bool(report['command'])
                    and all(isinstance(arg, str) for arg in report['command']))
        counts = [report.get(key) for key in ('tests', 'failures', 'errors', 'skipped')]
        if any(type(value) is not int or value < 0 for value in counts):
            return False
        tests, failures, errors, skipped = counts
        return (tests > 0 and failures == errors == skipped == 0
                and report.get('status') == 'TEST_PASS'
                and isinstance(report.get('modules'), list)
                and bool(report['modules'])
                and all(isinstance(name, str) and name for name in report['modules']))
    except (OSError, ValueError, TypeError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--report')
    mode.add_argument('--validate')
    parser.add_argument('--timeout', type=float, default=540)
    parser.add_argument('--command', nargs=argparse.REMAINDER)
    parser.add_argument('modules', nargs='*')
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or not 0 < args.timeout <= 540:
        parser.error('--timeout must be finite, positive and <= 540')
    if sys.flags.optimize:
        print('REPORT_INVALID: Python optimization disables test assertions', file=sys.stderr)
        return 1
    if args.validate:
        return 0 if validate(args.validate) else 1
    if args.command is not None:
        if not args.command:
            return 1
        path = Path(args.report)
        # Remove stale evidence before execution; a crash cannot reuse a prior pass.
        path.unlink(missing_ok=True)
        timed_out = False
        try:
            child_env = dict(os.environ, PYTHONUNBUFFERED='1')
            code = subprocess.run(args.command, timeout=args.timeout, env=child_env).returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            code = -1
        except OSError:
            code = -1
        report = dict(schema_version=1, evidence_kind='command_exit',
                      command=args.command, command_exit_code=code, timed_out=timed_out,
                      status='TEST_PASS' if code == 0 else 'TEST_FAIL')
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report, indent=2) + '\n')
        except OSError:
            return 1
        return 0 if validate(path) else 1
    os.environ['VERCEL'] = '1'   # Suppress dotenv loading before importing tests.
    def denied(*args, **kwargs):
        raise RuntimeError('JOB unit gate: network access denied')
    socket.socket.connect = denied
    socket.create_connection = denied
    # Permit disposable public-interface fixtures from the caller's directory.
    sys.path.insert(0, str(Path.cwd()))
    modules = args.modules or list(DEFAULT_MODULES)
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromNames(modules))
    passed = result.wasSuccessful() and result.testsRun > 0 and not result.skipped
    report = dict(schema_version=1, modules=modules, tests=result.testsRun,
                  failures=len(result.failures), errors=len(result.errors),
                  skipped=len(result.skipped), status='TEST_PASS' if passed else 'TEST_FAIL')
    path = Path(args.report)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, indent=2) + '\n')
    except OSError as exc:
        print(f'REPORT_INVALID: {type(exc).__name__}', file=sys.stderr)
        return 1
    return 0 if passed and validate(path) else 1


if __name__ == '__main__':
    raise SystemExit(main())
