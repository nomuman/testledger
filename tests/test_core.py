import json
import tempfile
import unittest
from pathlib import Path

from testledger.cli import main
from testledger.core import (
    attach_timings, build_report, check_budget, downgrade_candidates,
    duplicates, parse_timings, render_markdown, scan,
)

DEMO = Path(__file__).parent.parent / "examples" / "demo"


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.inv = scan(DEMO)

    def test_detects_frameworks(self):
        fws = {f.framework for f in self.inv.files}
        self.assertEqual(fws, {"maestro", "playwright", "flutter"})

    def test_counts(self):
        s = self.inv.summary()
        self.assertEqual(s["files"], 4)
        self.assertEqual(s["e2e_files"], 3)
        self.assertEqual(s["e2e_cases"], 4)
        self.assertEqual(s["cases"], 5)

    def test_sleeps_found(self):
        kinds = [h.kind for f in self.inv.files for h in f.sleeps]
        self.assertIn("waitForTimeout", kinds)
        self.assertIn("maestro-wait", kinds)

    def test_duplicates(self):
        dups = duplicates(self.inv)
        self.assertTrue(any(d["name"] == "login flow" for d in dups))

    def test_downgrade_candidate(self):
        names = [c["name"] for c in downgrade_candidates(self.inv)]
        self.assertIn("price format validation", names)

    def test_junit_timings_ranked(self):
        ranked = attach_timings(self.inv, parse_timings(DEMO / "junit.xml"))
        self.assertEqual(ranked[0].name, "checkout completes")
        self.assertEqual(ranked[0].duration_s, 42.5)
        self.assertEqual(self.inv.timings_matched, 2)

    def test_budget_failures(self):
        ranked = attach_timings(self.inv, parse_timings(DEMO / "junit.xml"))
        budget = {"total_seconds": 30, "per_test_seconds": 20,
                  "max_sleeps": 0, "max_e2e_cases": 3, "max_e2e_files": None}
        failures = check_budget(self.inv, ranked, budget)
        self.assertGreaterEqual(len(failures), 4)

    def test_budget_pass(self):
        budget = {"total_seconds": None, "per_test_seconds": None,
                  "max_sleeps": 99, "max_e2e_cases": 99, "max_e2e_files": 99}
        self.assertEqual(check_budget(self.inv, [], budget), [])

    def test_report_renders(self):
        ranked = attach_timings(self.inv, parse_timings(DEMO / "junit.xml"))
        md = render_markdown(build_report(self.inv, ranked))
        self.assertIn("Slowest tests", md)
        self.assertIn("checkout completes", md)
        json.dumps(build_report(self.inv, ranked))


class TimingFormatsTest(unittest.TestCase):
    def _parse(self, name, text):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / name
            p.write_text(text)
            return parse_timings(p)

    def test_csv(self):
        rows = self._parse("t.csv", "name,duration_ms\nlogin,1500\n")
        self.assertEqual(rows, [("login", 1.5)])

    def test_playwright_json(self):
        data = {"suites": [{"specs": [{"title": "pay", "tests": [
            {"results": [{"duration": 2000}]}]}]}]}
        rows = self._parse("t.json", json.dumps(data))
        self.assertIn(("pay", 2.0), rows)

    def test_generic_json(self):
        rows = self._parse("t.json", json.dumps([{"name": "a", "duration_s": 3}]))
        self.assertEqual(rows, [("a", 3.0)])


class CliTest(unittest.TestCase):
    def test_scan_exit0(self):
        self.assertEqual(main(["scan", str(DEMO)]), 0)

    def test_check_fails_on_demo_budget(self):
        code = main(["check", str(DEMO), "--timings", str(DEMO / "junit.xml")])
        self.assertEqual(code, 1)

    def test_init_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(main(["init", d]), 0)
            self.assertEqual(main(["init", d]), 1)


if __name__ == "__main__":
    unittest.main()


class ReviewFixTest(unittest.TestCase):
    def test_comment_sleep_not_counted(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.spec.ts"
            p.write_text("import {test} from '@playwright/test';\n"
                         "// removed page.waitForTimeout(1000)\n"
                         "test('x', async () => {});\n")
            inv = scan(Path(d))
            self.assertEqual(inv.summary()["sleeps"], 0)

    def test_timing_stats_junit(self):
        from testledger.core import parse_timing_stats
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "j.xml"
            p.write_text('<testsuite><testcase name="a" time="1"><failure/></testcase>'
                         '<testcase name="b" time="1"><skipped/></testcase></testsuite>')
            stats = parse_timing_stats(p)
            self.assertEqual((stats["failures"], stats["skipped"]), (1, 1))
