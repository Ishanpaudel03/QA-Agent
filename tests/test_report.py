"""Bug log tests: bugs.md + bugs.csv from a run's results."""

import csv
import tempfile
import unittest
from pathlib import Path

from qa_agent.agent import CaseResult
from qa_agent.cases import TestCase
from qa_agent.report import write_bug_log


def result(slug, bugs, events=()):
    case = TestCase(path=Path(f"{slug}.md"), title=slug.title(), url="https://x", body="")
    return CaseResult(case=case, model="fake", bugs=list(bugs), events=list(events))


class BugLogTest(unittest.TestCase):
    def test_writes_md_and_csv_sorted_by_severity_with_auto_errors(self):
        results = [
            result("cart", [{"title": "Typo in footer", "severity": "trivial", "steps_to_reproduce": [],
                             "expected": "", "actual": ""}],
                   events=[{"kind": "network", "text": "GET /api -> HTTP 500"},
                           {"kind": "network", "text": "GET /api -> HTTP 500"},   # duplicate: logged once
                           {"kind": "dialog", "text": "alert: Saved"}]),          # normal UI: not logged
            result("checkout", [{"title": "Total wrong", "severity": "major", "steps_to_reproduce": ["a", "b"],
                                 "expected": "$29.50", "actual": "$17.50", "url": "https://x/cart",
                                 "evidence": "Total: $17.50", "screenshot": "bug_01.png"}]),
        ]
        out = Path(tempfile.mkdtemp())
        md_path, csv_path = write_bug_log(results, out)

        with csv_path.open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([r["title"] for r in rows],
                         ["Total wrong", "Typo in footer", "[network] GET /api -> HTTP 500"])
        self.assertEqual(rows[0]["steps_to_reproduce"], "1. a\n2. b")
        self.assertEqual(rows[0]["screenshot"], "checkout/bug_01.png")  # relative to the run folder
        self.assertEqual(rows[2]["source"], "auto-detected")

        md = md_path.read_text(encoding="utf-8")
        self.assertIn("2 bug(s) reported by the agent, 1 auto-detected error(s)", md)
        self.assertIn("## [major] Total wrong", md)
        self.assertIn("![screenshot](checkout/bug_01.png)", md)

    def test_empty_run_still_writes_both_files(self):
        md_path, csv_path = write_bug_log([], Path(tempfile.mkdtemp()))
        self.assertIn("0 bug(s)", md_path.read_text(encoding="utf-8"))
        self.assertEqual(csv_path.read_text(encoding="utf-8").splitlines()[0].split(",")[0], "severity")


if __name__ == "__main__":
    unittest.main()
