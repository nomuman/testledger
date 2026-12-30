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
E2E_TOOLS = Path(__file__).parent.parent / "examples" / "e2e-tools"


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


class E2EToolsTest(unittest.TestCase):
    def setUp(self):
        self.inv = scan(E2E_TOOLS)

    def test_detects_e2e_tools(self):
        fws = {f.framework for f in self.inv.files}
        self.assertEqual(
            fws,
            {
                "appium", "detox", "selenium", "webdriverio", "patrol",
                "integration_test", "xcuitest", "espresso",
            },
        )
        summary = self.inv.summary()
        self.assertEqual(summary["files"], 8)
        self.assertEqual(summary["e2e_files"], 8)
        self.assertEqual(summary["e2e_cases"], 8)

    def test_extracts_cases_and_sleeps(self):
        names = {c.name for c in self.inv.cases}
        self.assertTrue(
            {
                "test_appium_login", "opens home", "test_selenium_checkout",
                "patrol login", "integration login", "testLogin",
                "espressoLogin",
            }.issubset(names)
        )
        kinds = [h.kind for f in self.inv.files for h in f.sleeps]
        self.assertIn("time.sleep", kinds)
        self.assertIn("Future.delayed", kinds)
        self.assertIn("sleep()", kinds)
        self.assertIn("Thread.sleep", kinds)

    def test_native_unit_tests_are_not_e2e(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "MathTests.swift").write_text(
                "import XCTest\nfinal class MathTests: XCTestCase {\n"
                "  func testAdds() { XCTAssertEqual(1 + 1, 2) }\n}\n"
            )
            (root / "MathTest.kt").write_text(
                "import org.junit.Test\nclass MathTest {\n"
                "  @Test fun adds() {}\n}\n"
            )
            self.assertEqual(scan(root).files, [])

    def test_detox_and_appium_win_over_generic_spec_name(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "login.spec.ts").write_text(
                "describe('login', () => { it('works', async () => {\n"
                "  await device.launchApp();\n"
                "  await element(by.id('home')).tap();\n}); });\n"
            )
            (root / "mobile.spec.ts").write_text(
                "const caps = { automationName: 'UiAutomator2' };\n"
                "describe('mobile', () => { it('works', async () => {}); });\n"
            )
            fws = {f.path: f.framework for f in scan(root).files}
            self.assertEqual(fws["login.spec.ts"], "detox")
            self.assertEqual(fws["mobile.spec.ts"], "appium")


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
