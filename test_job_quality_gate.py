"""Exercise the quality gate as a command, with disposable test modules."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

GATE = Path(__file__).with_name('run_job_quality_gate.py')


class QualityGateTests(unittest.TestCase):
    def test_command_rejects_failed_or_empty_tests_and_validates_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report = root / 'report.json'
            def run(*args):
                return subprocess.run([sys.executable, str(GATE), *args], cwd=root,
                                      capture_output=True, text=True)
            (root / 'fixture.py').write_text(
                'import unittest\nclass Example(unittest.TestCase):\n'
                ' def test_example(self): self.assertTrue(True)\n')
            result = run('--report', str(report), 'fixture')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(report.read_text())['status'], 'TEST_PASS')
            self.assertEqual(run('--validate', str(report)).returncode, 0)
            valid = json.loads(report.read_text())
            for invalid in ({}, [], {**valid, 'tests': 0},
                            {**valid, 'tests': True}, {**valid, 'failures': 1},
                            {**valid, 'errors': 1}, {**valid, 'skipped': 1},
                            {**valid, 'modules': []}, {**valid, 'status': 'TEST_FAIL'}):
                with self.subTest(report=invalid):
                    report.write_text(json.dumps(invalid))
                    self.assertNotEqual(run('--validate', str(report)).returncode, 0)
            self.assertNotEqual(run('--report', str(root), 'fixture').returncode, 0)
            report.write_text('{invalid')
            self.assertNotEqual(run('--validate', str(report)).returncode, 0)
            report.unlink()
            self.assertNotEqual(run('--validate', str(report)).returncode, 0)
            (root / 'empty.py').write_text('')
            self.assertNotEqual(run('--report', str(report), 'empty').returncode, 0)
            self.assertEqual(json.loads(report.read_text())['status'], 'TEST_FAIL')
            (root / 'broken.py').write_text(
                'import unittest\nclass Example(unittest.TestCase):\n'
                ' def test_example(self): self.fail("expected failure")\n')
            self.assertNotEqual(run('--report', str(report), 'broken').returncode, 0)
            self.assertNotEqual(run('--validate', str(report)).returncode, 0)


class CommandEvidenceTests(unittest.TestCase):
    def test_external_command_exit_and_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / 'command.json'
            for code, expected in ((0, 0), (3, 1)):
                result = subprocess.run([
                    sys.executable, str(GATE), '--report', str(report),
                    '--command', sys.executable, '-c', f'raise SystemExit({code})'],
                    capture_output=True, text=True)
                self.assertEqual(result.returncode, expected, result.stderr)
                data = json.loads(report.read_text())
                self.assertEqual(data['command_exit_code'], code)
                self.assertEqual(data['evidence_kind'], 'command_exit')
                if code == 0:
                    data['timed_out'] = True
                    report.write_text(json.dumps(data))
                    validation = subprocess.run([
                        sys.executable, str(GATE), '--validate', str(report)],
                        capture_output=True, text=True)
                    self.assertEqual(validation.returncode, 1)


class OptimizationSafetyTests(unittest.TestCase):
    def test_optimized_gate_cannot_accept_disabled_assertions(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / 'report.json'
            result = subprocess.run([
                sys.executable, '-O', str(GATE), '--report', str(report),
                '--command', sys.executable, '-O', '-c', 'assert False'],
                capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            if report.exists():
                self.assertNotEqual(json.loads(report.read_text())['status'], 'TEST_PASS')


class TimeoutReportTests(unittest.TestCase):
    def test_timeout_preserves_failure_report(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / 'timeout.json'
            result = subprocess.run([
                sys.executable, str(GATE), '--report', str(report),
                '--timeout', '0.05', '--command', sys.executable,
                '-c', 'import time; time.sleep(2)'], capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 1)
            data = json.loads(report.read_text())
            self.assertEqual(data['status'], 'TEST_FAIL')
            self.assertTrue(data['timed_out'])
