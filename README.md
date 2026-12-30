# testledger

One checkout test took 42.5s. Nobody knew. Suites grow like that when nobody owns the list.

testledger counts your tests, ranks the slow ones from timing logs, finds fixed waits (`sleep`), and fails CI past a budget you set. Zero dependencies, no network. It reads only the path you give it, so company code stays on the machine.

```console
$ testledger check examples/demo --timings examples/demo/junit.xml
FAIL total timed duration 50.5s exceeds budget 30s
FAIL slow test 42.5s > 20s: checkout completes (e2e/checkout.spec.ts)
FAIL fixed waits 2 exceeds budget 0
FAIL E2E cases 4 exceeds budget 3
```

## Install

```bash
pip install git+https://github.com/nomuman/testledger  # Python 3.10+, nothing else
# no install: git clone, then PYTHONPATH=src python3 -m testledger.cli scan .
```

## Use

```bash
testledger scan . --timings junit.xml --out report.md
testledger init .                       # writes testledger.json
testledger check . --timings junit.xml  # exit 1 when over budget
```

E2E frameworks: Maestro, Playwright, Cypress, Detox, Appium, XCUITest, Espresso / Android instrumented tests, Patrol, Flutter `integration_test`, Selenium, WebdriverIO. Unit/integration: Flutter test, pytest, Jest/Vitest, Go test, RSpec. Timings: JUnit XML, Playwright JSON, Vitest JSON, CSV. Samples for the added E2E tools are in `examples/e2e-tools/`.

The report ranks slow tests, counts sleeps per file, lists duplicate names, and marks E2E cases that look like pure logic (validation, formatting, calculation). That last one is a guess; a human decides what moves down to unit tests. `--format json` if you want it raw.

## 日本語

E2Eが遅いのは、棚卸しが誰の仕事でもないから。testledgerはテストを数えて、遅い順に並べて、sleepを探して、予算を超えたらCIを落とす。Maestro、Playwright、Cypress、Detox、Appium、XCUITest、Espresso、Patrol、Flutter integration_test、Selenium、WebdriverIOに対応。依存ゼロ、通信なし。社用PCでそのまま使える。

## Limits

Parallel runs: per-test times sum to work, not wall-clock. Budget the sum, watch CI time separately. One timing log is one sample, so a borderline gate can flip on runner noise. Detection is regex-based; sleeps hidden in helpers and runtime-generated test names (`parametrize`, `it.each`, `t.Run`) get under-counted. Duplicates are same-name only. Case-count budgets invite merging tests to cheat; time and sleep budgets are harder to game.

## License

MIT
