"""Deterministic test-suite inventory: scan, rank, and budget-gate tests.

No network, no dependencies, no code leaves the machine. The tool only
reads files under the path you point it at.
"""
from __future__ import annotations

import csv
import io
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path

SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", "build",
    "dist", ".dart_tool", "Pods", "DerivedData", ".next", "coverage",
    "vendor", "target", ".gradle", ".build", ".cxx", "test-results",
}
MAX_FILE_BYTES = 2_000_000

# (framework, is_e2e) detection is by path/name first, content sniff second.
E2E_FRAMEWORKS = {
    "maestro", "playwright", "cypress", "detox", "appium", "xcuitest",
    "espresso", "android-instrumented", "patrol", "integration_test",
    "selenium", "webdriverio",
}

SLEEP_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("waitForTimeout", re.compile(r"waitForTimeout\s*\(")),
    ("cy.wait(ms)", re.compile(r"cy\.wait\s*\(\s*\d")),
    ("time.sleep", re.compile(r"\btime\.sleep\s*\(")),
    ("Thread.sleep", re.compile(r"Thread\.sleep\s*\(")),
    ("sleep()", re.compile(r"(?<![\w.])sleep\s*\(\s*\d")),
    ("Future.delayed", re.compile(r"Future(?:<[^>]+>)?\.delayed\s*\(")),
    ("delay()", re.compile(r"(?<![\w.])delay\s*\(\s*\d")),
    ("setTimeout-await", re.compile(r"await\s+new\s+Promise[^;]*setTimeout")),
    ("maestro-wait", re.compile(r"^\s*-\s*wait\s*:", re.M)),
    ("pause()", re.compile(r"\.pause\s*\(\s*\d")),
    ("SystemClock.sleep", re.compile(r"SystemClock\.sleep\s*\(")),
    ("TimeUnit.sleep", re.compile(r"TimeUnit\.\w+\.sleep\s*\(")),
    ("usleep", re.compile(r"\busleep\s*\(")),
    ("delay(duration)", re.compile(r"(?<![\w.])delay\s*\(\s*\d+(?:\.\d+)?\s*\.\s*(?:seconds|milliseconds)\b")),
]

GOOD_WAIT = re.compile(
    r"waitForSelector|waitForLoadState|expect\.poll|extendedWaitUntil|"
    r"waitUntil|pumpAndSettle|toBeVisible|waitFor\(|waitForExistence|"
    r"XCTWaiter|waitForDisplayed|waitForExist|WebDriverWait|"
    r"ExpectedConditions|until\(|onView\(|withId\("
)

CASE_PATTERNS: dict[str, re.Pattern[str]] = {
    "python": re.compile(r"^\s*(?:async\s+)?def\s+(test_\w+)\s*\(", re.M),
    "js": re.compile(r"""(?:^|\s)(?:test|it)(?:\.\w+)?\s*\(\s*['"`]([^'"`]+)['"`]"""),
    "dart": re.compile(r"""(?:patrolTest|testWidgets|test)\s*\(\s*['"]([^'"]+)['"]"""),
    "go": re.compile(r"^func\s+(Test\w+)\s*\(", re.M),
    "ruby": re.compile(r"""^\s*(?:it|specify)\s+['"]([^'"]+)['"]""", re.M),
    "swift": re.compile(r"^\s*func\s+(test\w*)\s*\(", re.M),
    # JUnit/TestNG-style JVM tests: @Test (possibly with arguments or other
    # annotations between it and the method), then a Kotlin/Java method.
    "jvm": re.compile(
        r"@Test\b(?:\s*\([^)]*\))?(?:\s+@\w+(?:\s*\([^)]*\))?)*\s+"
        r"(?:(?:public|private|protected|internal|open|override|suspend|fun|void|static|final)\s+)*"
        r"(?:fun\s+)?`?([^`\s(]+)`?\s*\("
    ),
    "jvm_named": re.compile(
        r"^\s*(?:(?:public|private|protected|internal|open|override|suspend|static|final)\s+)*"
        r"(?:fun\s+|void\s+)(test\w*)\s*\(",
        re.M,
    ),
    "csharp": re.compile(
        r"\[(?:Test|Fact|Theory|TestMethod)\](?:\s*\[[^\]]+\])*\s+"
        r"(?:(?:public|private|protected|internal|static|async|Task|void)\s+)+(\w+)\s*\("
    ),
}

DOWNGRADE_KEYWORDS = re.compile(
    r"validat|format|pars|calculat|sort|filter logic|convert|encode|decode|"
    r"バリデーション|整形|計算|変換|並び替え",
    re.I,
)
INTERACTION = re.compile(
    r"goto|visit|launchApp|tapOn|click|fill|type|press|swipe|scroll|"
    r"enterText|tap\(|drag|typeText|perform\(|findElement|find_element|sendKeys|"
    r"\$\([^)]*\)\.(?:tap|click)|native\.tap|device\.launchApp|element\(by\.|"
    r"browser\.url|driver\.get",
    re.I,
)
ASSERTION = re.compile(
    r"expect\(|assert|should\(|verify|toBe|toEqual|findsOneWidget|"
    r"XCTAssert|check\(matches|waitForExistence",
    re.I,
)


@dataclass
class SleepHit:
    file: str
    line: int
    kind: str
    text: str


@dataclass
class TestCase:
    name: str
    file: str
    framework: str
    is_e2e: bool
    duration_s: float | None = None


@dataclass
class TestFile:
    path: str
    framework: str
    is_e2e: bool
    cases: list[str] = field(default_factory=list)
    sleeps: list[SleepHit] = field(default_factory=list)
    good_waits: int = 0
    interactions: int = 0
    assertions: int = 0
    lines: int = 0


@dataclass
class Inventory:
    root: str
    files: list[TestFile] = field(default_factory=list)
    timings_matched: int = 0
    timings_total: int = 0

    @property
    def cases(self) -> list[TestCase]:
        out: list[TestCase] = []
        for f in self.files:
            for name in f.cases:
                out.append(TestCase(name, f.path, f.framework, f.is_e2e))
        return out

    def summary(self) -> dict:
        by_fw: dict[str, dict] = {}
        for f in self.files:
            d = by_fw.setdefault(f.framework, {"files": 0, "cases": 0, "sleeps": 0, "e2e": f.is_e2e})
            d["files"] += 1
            d["cases"] += len(f.cases)
            d["sleeps"] += len(f.sleeps)
        return {
            "root": self.root,
            "files": len(self.files),
            "cases": sum(len(f.cases) for f in self.files),
            "e2e_files": sum(1 for f in self.files if f.is_e2e),
            "e2e_cases": sum(len(f.cases) for f in self.files if f.is_e2e),
            "sleeps": sum(len(f.sleeps) for f in self.files),
            "good_waits": sum(f.good_waits for f in self.files),
            "by_framework": dict(sorted(by_fw.items())),
            "timings_matched": self.timings_matched,
            "timings_total": self.timings_total,
        }


def detect_framework(path: Path, text: str) -> str | None:
    name = path.name
    lower_name = name.lower()
    parts = set(path.parts)
    lower_parts = {part.lower() for part in path.parts}
    suffix = path.suffix.lower()
    head = text[:8000]

    if suffix in {".yaml", ".yml"}:
        if ".maestro" in parts or "appId:" in head or "launchApp" in head:
            return "maestro"
        return None

    if suffix == ".dart":
        if (
            "patrol_test" in lower_parts
            or "package:patrol/" in head
            or re.search(r"\bpatrolTest\s*\(", head)
        ):
            return "patrol"
        if (
            "integration_test" in lower_parts
            or "package:integration_test/" in head
            or "IntegrationTestWidgetsFlutterBinding" in head
        ):
            return "integration_test"
        if name.endswith("_test.dart"):
            return "flutter"
        return None

    if suffix == ".swift":
        if (
            "xcuiapplication" in head.lower()
            or "xcuielement" in head.lower()
            or any(part.endswith("uitests") for part in lower_parts)
            or "xcuitest" in lower_parts
        ):
            return "xcuitest"
        return None

    if suffix in {".kt", ".kts", ".java"}:
        has_test = bool(
            re.search(r"@Test\b", text) or CASE_PATTERNS["jvm_named"].search(text)
        )
        if re.search(r"io\.appium|AppiumDriver|AndroidDriver|IOSDriver", head) and (
            has_test or "androidtest" in lower_parts or "e2e" in lower_parts
        ):
            return "appium"
        if re.search(r"org\.openqa\.selenium|WebDriver|ChromeDriver|RemoteWebDriver", head) and (
            has_test or "e2e" in lower_parts
        ):
            return "selenium"
        if re.search(
            r"androidx\.test\.espresso|Espresso\.onView|onView\(|ActivityScenarioRule|"
            r"ActivityTestRule",
            head,
        ) and (has_test or "androidtest" in lower_parts):
            return "espresso"
        if "androidtest" in lower_parts and (
            has_test or "AndroidJUnit4" in head or "androidx.test" in head
        ):
            return "android-instrumented"
        return None

    if suffix == ".cs":
        has_test = bool(re.search(r"\[(?:Test|Fact|Theory|TestMethod)\]", text))
        if "OpenQA.Selenium.Appium" in head and has_test:
            return "appium"
        if "OpenQA.Selenium" in head and has_test:
            return "selenium"
        return None

    if suffix == ".py":
        test_like = bool(
            re.match(r"test_.*\.py$|.*_test\.py$", name)
            or lower_parts & {"e2e", "test", "tests", "integration_test"}
            or re.search(r"^\s*(?:async\s+)?def\s+test_\w+\s*\(", head, re.M)
        )
        if test_like and re.search(r"^\s*(?:from|import)\s+appium\b", head, re.M):
            return "appium"
        if test_like and re.search(r"^\s*(?:from|import)\s+selenium\b", head, re.M):
            return "selenium"
        if re.match(r"test_.*\.py$|.*_test\.py$", name):
            return "pytest"
        return None

    if suffix == ".rb":
        test_like = name.endswith("_spec.rb") or bool(
            lower_parts & {"e2e", "spec", "test", "tests"}
        )
        if test_like and re.search(r"appium_lib|Appium::", head):
            return "appium"
        if test_like and re.search(r"selenium-webdriver|Selenium::WebDriver", head):
            return "selenium"
        if name.endswith("_spec.rb"):
            return "rspec"
        return None

    if name.endswith("_test.go"):
        return "go"

    if suffix in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}:
        test_like = bool(
            re.search(r"\.(spec|test|e2e)\.(ts|tsx|js|jsx|mjs|cjs)$", lower_name)
            or ".cy." in lower_name
            or lower_parts & {"e2e", "cypress", "playwright", "detox", "tests"}
            or re.search(r"(?:^|\s)(?:describe|test|it)(?:\.\w+)?\s*\(", head)
        )
        if not test_like:
            return None
        if "cypress" in lower_parts or ".cy." in lower_name or re.search(r"\bcy\.", head):
            return "cypress"
        if "@playwright/test" in head or "playwright" in lower_parts:
            return "playwright"
        if re.search(
            r"from\s+['\"]detox['\"]|require\(['\"]detox['\"]\)|"
            r"device\.launchApp|element\(by\.",
            head,
        ) or "detox" in lower_parts:
            return "detox"
        if re.search(
            r"appium|automationName|UiAutomator2|appium:|wdio:appium",
            head,
            re.I,
        ):
            return "appium"
        if re.search(r"selenium-webdriver|Builder\(\)\s*\.forBrowser", head):
            return "selenium"
        if re.search(r"@wdio/|from\s+['\"]webdriverio['\"]|browser\.url\s*\(", head):
            return "webdriverio"
        if lower_name.endswith(".spec.ts") or lower_name.endswith(".spec.tsx"):
            return "playwright"
        if re.search(r"\.(spec|test)\.(ts|tsx|js|jsx|mjs|cjs)$", lower_name):
            return "jest/vitest"
        return None

    return None


def extract_cases(framework: str, path: Path, text: str) -> list[str]:
    if framework == "maestro":
        m = re.search(r"^name:\s*(.+)$", text, re.M)
        return [m.group(1).strip() if m else path.stem]
    if framework in {"flutter", "patrol", "integration_test"}:
        return CASE_PATTERNS["dart"].findall(text)
    if framework == "xcuitest":
        return CASE_PATTERNS["swift"].findall(text)
    if framework in {"espresso", "android-instrumented"}:
        names = CASE_PATTERNS["jvm"].findall(text)
        names += CASE_PATTERNS["jvm_named"].findall(text)
        return list(dict.fromkeys(names))
    if framework in {"appium", "selenium", "webdriverio"}:
        suffix = path.suffix.lower()
        if suffix == ".py":
            return CASE_PATTERNS["python"].findall(text)
        if suffix == ".rb":
            return CASE_PATTERNS["ruby"].findall(text)
        if suffix in {".kt", ".kts", ".java"}:
            names = CASE_PATTERNS["jvm"].findall(text)
            names += CASE_PATTERNS["jvm_named"].findall(text)
            return list(dict.fromkeys(names))
        if suffix == ".cs":
            return CASE_PATTERNS["csharp"].findall(text)
        if suffix == ".swift":
            return CASE_PATTERNS["swift"].findall(text)
        return CASE_PATTERNS["js"].findall(text)
    if framework == "pytest":
        return CASE_PATTERNS["python"].findall(text)
    if framework == "go":
        return CASE_PATTERNS["go"].findall(text)
    if framework == "rspec":
        return CASE_PATTERNS["ruby"].findall(text)
    return CASE_PATTERNS["js"].findall(text)

def scan(root: Path) -> Inventory:
    root = root.resolve()
    inv = Inventory(root=str(root))
    candidates: list[Path] = []
    if root.is_file():
        candidates = [root]
    else:
        for p in sorted(root.rglob("*")):
            if any(part in SKIP_DIRS for part in p.parts):
                continue
            if p.is_file() and p.suffix.lower() in {
                ".yaml", ".yml", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs",
                ".dart", ".py", ".go", ".rb", ".swift", ".kt", ".kts",
                ".java", ".cs",
            }:
                candidates.append(p)
    for p in candidates:
        try:
            if p.stat().st_size > MAX_FILE_BYTES:
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        fw = detect_framework(p, text)
        if fw is None:
            continue
        rel = str(p.relative_to(root)) if root.is_dir() else p.name
        tf = TestFile(
            path=rel, framework=fw, is_e2e=fw in E2E_FRAMEWORKS,
            cases=extract_cases(fw, p, text),
            good_waits=len(GOOD_WAIT.findall(text)),
            interactions=len(INTERACTION.findall(text)),
            assertions=len(ASSERTION.findall(text)),
            lines=text.count("\n") + 1,
        )
        for i, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith(("//", "#", "/*", "*")):
                continue  # comment mentioning a sleep is not a sleep
            for kind, pat in SLEEP_PATTERNS:
                if pat.search(line):
                    tf.sleeps.append(SleepHit(rel, i, kind, line.strip()[:120]))
                    break
        inv.files.append(tf)
    return inv


# --- timing logs -----------------------------------------------------------

def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def parse_timings(path: Path) -> list[tuple[str, float]]:
    """Return (test name, seconds) from JUnit XML, JSON, or CSV logs."""
    text = path.read_text(encoding="utf-8", errors="ignore")
    out: list[tuple[str, float]] = []
    suffix = path.suffix.lower()
    if suffix == ".xml" or text.lstrip().startswith("<"):
        root = ET.fromstring(text)
        for tc in root.iter("testcase"):
            name = tc.get("name") or ""
            cls = tc.get("classname") or ""
            try:
                secs = float(tc.get("time") or 0)
            except ValueError:
                continue
            out.append((f"{cls} {name}".strip(), secs))
        return out
    if suffix == ".csv":
        for row in csv.DictReader(io.StringIO(text)):
            keys = {k.lower(): v for k, v in row.items() if k}
            name = keys.get("name") or keys.get("test") or keys.get("title") or ""
            raw = keys.get("duration_s") or keys.get("seconds") or keys.get("time") or ""
            ms = keys.get("duration_ms") or keys.get("ms") or ""
            try:
                secs = float(raw) if raw else float(ms) / 1000
            except ValueError:
                continue
            if name:
                out.append((name, secs))
        return out
    data = json.loads(text)

    def walk(node: object) -> None:
        if isinstance(node, dict):
            # Playwright JSON: specs[].tests[].results[].duration (ms)
            if "title" in node and "tests" in node and isinstance(node["tests"], list):
                total = 0.0
                for t in node["tests"]:
                    for r in t.get("results", []) if isinstance(t, dict) else []:
                        total += float(r.get("duration") or 0)
                if total:
                    out.append((str(node["title"]), total / 1000))
            # Vitest/Jest: assertionResults[].{title,duration}
            if "title" in node and "duration" in node and isinstance(node["duration"], (int, float)):
                out.append((str(node["title"]), float(node["duration"]) / 1000))
            # Generic: {name, duration_s|duration_ms|seconds}
            if "name" in node:
                for key, div in (("duration_s", 1), ("seconds", 1), ("duration_ms", 1000)):
                    if isinstance(node.get(key), (int, float)):
                        out.append((str(node["name"]), float(node[key]) / div))
                        break
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(data)
    return out


def parse_timing_stats(path: Path) -> dict:
    """Failure / skip / retry counts from a timing log (flake signals)."""
    text = path.read_text(encoding="utf-8", errors="ignore")
    stats = {"entries": 0, "failures": 0, "skipped": 0, "retries": 0}
    if path.suffix.lower() == ".xml" or text.lstrip().startswith("<"):
        root = ET.fromstring(text)
        for tc in root.iter("testcase"):
            stats["entries"] += 1
            if tc.find("failure") is not None or tc.find("error") is not None:
                stats["failures"] += 1
            if tc.find("skipped") is not None:
                stats["skipped"] += 1
        return stats
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        def walk(node: object) -> None:
            if isinstance(node, dict):
                if "tests" in node and isinstance(node["tests"], list):
                    for t in node["tests"]:
                        if isinstance(t, dict):
                            results = t.get("results", [])
                            stats["entries"] += 1
                            stats["retries"] += max(0, len(results) - 1)
                            if results and results[-1].get("status") in {"failed", "timedOut"}:
                                stats["failures"] += 1
                            if t.get("status") == "skipped":
                                stats["skipped"] += 1
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        walk(data)
    return stats


def attach_timings(inv: Inventory, timings: list[tuple[str, float]]) -> list[TestCase]:
    """Match timing entries to scanned cases by normalized name."""
    cases = inv.cases
    by_norm: dict[str, TestCase] = {}
    for c in cases:
        by_norm.setdefault(_norm(c.name), c)
    inv.timings_total = len(timings)
    unmatched: list[TestCase] = []
    for name, secs in timings:
        n = _norm(name)
        hit = by_norm.get(n)
        if hit is None:
            for cn, c in by_norm.items():
                if cn and (cn in n or n in cn):
                    hit = c
                    break
        if hit is not None:
            hit.duration_s = (hit.duration_s or 0) + secs
            inv.timings_matched += 1
        else:
            unmatched.append(TestCase(name, "(timing log only)", "unknown", False, secs))
    timed = [c for c in cases if c.duration_s is not None]
    return sorted(timed + unmatched, key=lambda c: -(c.duration_s or 0))


# --- findings ---------------------------------------------------------------

def duplicates(inv: Inventory) -> list[dict]:
    seen: dict[str, list[str]] = {}
    for c in inv.cases:
        seen.setdefault(_norm(c.name), []).append(f"{c.framework}:{c.file}")
    return [
        {"name": name, "locations": locs}
        for name, locs in sorted(seen.items())
        if name and len(locs) > 1
    ]


def downgrade_candidates(inv: Inventory) -> list[dict]:
    """E2E cases that look like they could live at a cheaper layer.

    Heuristics only — a human decides. Each candidate says why.
    """
    out: list[dict] = []
    for f in inv.files:
        if not f.is_e2e:
            continue
        for name in f.cases:
            reasons = []
            if DOWNGRADE_KEYWORDS.search(name):
                reasons.append("name suggests pure logic (validation/format/calc), testable without a UI")
            if f.interactions == 0 and f.assertions > 0:
                reasons.append("file has assertions but no UI interaction markers")
            if f.assertions >= 10 and f.interactions <= 2:
                reasons.append(f"{f.assertions} assertions vs {f.interactions} interactions in file — mostly checking values, not flows")
            if reasons:
                out.append({"name": name, "file": f.path, "framework": f.framework, "reasons": reasons})
    return out


def sleep_ranking(inv: Inventory) -> list[dict]:
    rows = [
        {"file": f.path, "framework": f.framework, "sleeps": len(f.sleeps),
         "good_waits": f.good_waits}
        for f in inv.files if f.sleeps
    ]
    return sorted(rows, key=lambda r: -r["sleeps"])


DEFAULT_BUDGET = {
    "total_seconds": None,
    "per_test_seconds": None,
    "max_sleeps": None,
    "max_e2e_cases": None,
    "max_e2e_files": None,
}


def check_budget(inv: Inventory, ranked: list[TestCase], budget: dict) -> list[str]:
    failures: list[str] = []
    s = inv.summary()
    total = sum(c.duration_s or 0 for c in ranked)
    if budget.get("total_seconds") is not None and total > budget["total_seconds"]:
        failures.append(f"total timed duration {total:.1f}s exceeds budget {budget['total_seconds']}s")
    if budget.get("per_test_seconds") is not None:
        for c in ranked:
            if (c.duration_s or 0) > budget["per_test_seconds"]:
                failures.append(
                    f"slow test {c.duration_s:.1f}s > {budget['per_test_seconds']}s: {c.name} ({c.file})"
                )
    if budget.get("max_sleeps") is not None and s["sleeps"] > budget["max_sleeps"]:
        failures.append(f"fixed waits {s['sleeps']} exceeds budget {budget['max_sleeps']}")
    if budget.get("max_e2e_cases") is not None and s["e2e_cases"] > budget["max_e2e_cases"]:
        failures.append(f"E2E cases {s['e2e_cases']} exceeds budget {budget['max_e2e_cases']}")
    if budget.get("max_e2e_files") is not None and s["e2e_files"] > budget["max_e2e_files"]:
        failures.append(f"E2E files {s['e2e_files']} exceeds budget {budget['max_e2e_files']}")
    return failures


def build_report(inv: Inventory, ranked: list[TestCase], timing_stats: dict | None = None) -> dict:
    return {
        "summary": inv.summary(),
        "timing_stats": timing_stats or {},
        "slowest": [asdict(c) for c in ranked[:30]],
        "sleep_ranking": sleep_ranking(inv),
        "sleep_hits": [asdict(h) for f in inv.files for h in f.sleeps],
        "duplicates": duplicates(inv),
        "downgrade_candidates": downgrade_candidates(inv),
        "files": [
            {k: v for k, v in asdict(f).items() if k != "sleeps"}
            | {"sleeps": len(f.sleeps)}
            for f in inv.files
        ],
    }


def render_markdown(report: dict) -> str:
    s = report["summary"]
    lines = [
        "# Test inventory (testledger)",
        "",
        f"- Files: {s['files']} / Cases: {s['cases']} "
        f"(E2E: {s['e2e_files']} files, {s['e2e_cases']} cases)",
        f"- Fixed waits (sleep): {s['sleeps']} / Condition waits: {s['good_waits']}",
    ]
    if s["timings_total"]:
        lines.append(f"- Timing log matched: {s['timings_matched']}/{s['timings_total']}")
    ts = report.get("timing_stats") or {}
    if ts.get("entries"):
        lines.append(f"- Timing log health: {ts['failures']} failures, "
                     f"{ts['skipped']} skipped, {ts['retries']} retries "
                     f"of {ts['entries']} entries (flake signal)")
    lines += ["", "## By framework", "", "| framework | files | cases | sleeps | layer |",
              "|---|---:|---:|---:|---|"]
    for fw, d in s["by_framework"].items():
        lines.append(f"| {fw} | {d['files']} | {d['cases']} | {d['sleeps']} | "
                     f"{'E2E' if d['e2e'] else 'unit/integration'} |")
    if report["slowest"]:
        lines += ["", "## Slowest tests", "",
                  "Seconds are per-test durations; their sum is not wall-clock time "
                  "when tests run in parallel. Budget the sum as work, and watch "
                  "your CI wall-clock separately.",
                  "", "| seconds | test | file |", "|---:|---|---|"]
        for c in report["slowest"]:
            lines.append(f"| {c['duration_s']:.2f} | {c['name']} | {c['file']} |")
    if report["sleep_ranking"]:
        lines += ["", "## Fixed waits by file", "",
                  "Replace fixed waits with condition waits (wait for the element/state, not the clock).",
                  "", "| sleeps | condition waits | file |", "|---:|---:|---|"]
        for r in report["sleep_ranking"]:
            lines.append(f"| {r['sleeps']} | {r['good_waits']} | {r['file']} |")
    if report["duplicates"]:
        lines += ["", "## Duplicate test names", ""]
        for d in report["duplicates"]:
            lines.append(f"- `{d['name']}` — {', '.join(d['locations'])}")
    if report["downgrade_candidates"]:
        lines += ["", "## Candidates to move to a cheaper layer", "",
                  "Heuristics only. A human decides; E2E should keep the flows that break revenue or trust.",
                  ""]
        for c in report["downgrade_candidates"]:
            lines.append(f"- **{c['name']}** ({c['file']}): {'; '.join(c['reasons'])}")
    lines += ["", "## How to shrink the loop", "",
              "1. Cut E2E to the flows that must not break; move value-checking to unit/integration.",
              "2. Replace every fixed wait with a condition wait.",
              "3. Parallelize; re-run only failures first.",
              "4. Set a budget (`testledger check`) so the suite cannot silently grow back.",
              ""]
    return "\n".join(lines)
