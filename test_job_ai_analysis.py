"""Public analysis report behavior; model API is replaced at its boundary."""
import unittest
from unittest.mock import Mock

from job_ai_analysis import analyze_job_abnormalities


class AnalysisScopeTests(unittest.TestCase):
    def report(self, count, *, total=None, output='{"possible_causes":["待核实"],"next_steps":["查看日志"]}'):
        total = count if total is None else total
        client = Mock()
        client.with_options.return_value.responses.create.return_value.output_text = output
        return analyze_job_abnormalities(
            dict(schema_version="1.1", tool_name="get_recent_abnormal_jobs",
                 jobs=[{"status": "FAILED"} for _ in range(count)],
                 total_abnormal_count=total, returned_count=count,
                 abnormal_count=count, truncated=total > count),
            client=client, model="fake",
        )

    def test_report_discloses_evidence_window_omissions(self):
        report = self.report(21)
        self.assertEqual(report["facts"]["analysis_scope"], {
            "evidence_count": 20, "omitted_count": 1, "truncated": True,
        })
        self.assertIn("1条异常未纳入AI分析证据", report["facts"]["summary"])

    def test_window_boundaries_and_upstream_omissions(self):
        for count, total, expected in (
            (0, 0, {"evidence_count": 0, "omitted_count": 0, "truncated": False}),
            (1, 1, {"evidence_count": 1, "omitted_count": 0, "truncated": False}),
            (20, 20, {"evidence_count": 20, "omitted_count": 0, "truncated": False}),
            (21, 25, {"evidence_count": 20, "omitted_count": 5, "truncated": True}),
        ):
            with self.subTest(count=count, total=total):
                report = self.report(count, total=total)
                self.assertEqual(report["facts"]["analysis_scope"], expected)

    def test_model_failure_preserves_scope(self):
        report = self.report(21, output="not JSON")
        self.assertEqual(report["status"], "unavailable")
        self.assertEqual(report["facts"]["analysis_scope"], {
            "evidence_count": 20, "omitted_count": 1, "truncated": True,
        })
