# testledger

**Your E2E suite is slow because nobody owns the inventory. Own it.**

testledger scans your test files, ranks the slow ones from your timing
logs, finds fixed waits (`sleep`), flags duplicates and E2E cases that
could live at a cheaper layer, and fails CI when the suite grows past a
budget you set.

Deterministic. Zero dependencies. No network. **Your code never leaves
the machine** — it only reads files under the path you point it at, so it
is safe on a work PC with company code.

日本語の要約は下にあります。

## See it fail first

```console
$ testledger check examples/demo --timings examples/demo/junit.xml
FAIL total timed duration 50.5s exceeds budget 30s
FAIL slow test 42.5s > 20s: checkout completes (e2e/checkout.spec.ts)
FAIL fixed waits 2 exceeds budget 0
FAIL E2E cases 4 exceeds budget 3
```

## Install

```bash
pip install git+https://github.com/nomuman/testledger
# or, without installing:
git clone https://github.com/nomuman/testledger
PYTHONPATH=testledger/src python3 -m testledger.cli scan .
```

Requires Python 3.10+. Nothing else.

## Use

```bash
# 1. Inventory: what tests exist, where, how many sleeps
testledger scan .

# 2. Add real timings from CI (JUnit XML / Playwright JSON / Vitest JSON / CSV)
testledger scan . --timings junit.xml --out report.md

# 3. Set a budget and gate it in CI
testledger init .          # writes testledger.json
testledger check . --timings junit.xml   # exit 1 when over budget
```

Detected frameworks: Maestro, Playwright, Cypress, Detox, Flutter test,
pytest, Jest/Vitest, Go test, RSpec.

The report (Markdown or `--format json`) gives you:

- files / cases per framework, E2E vs unit/integration split
- slowest tests, ranked from your timing log
- fixed waits by file, next to condition waits — replace clock-waiting
  with state-waiting
- duplicate test names across frameworks
- downgrade candidates: E2E cases whose name or shape suggests pure
  logic (validation, formatting, calculation) that a unit test can own.
  Heuristics only; a human decides.

## How to shrink the loop

1. Cut E2E to the flows that must not break (login, checkout, the core
   loop). Move value-checking down to unit/integration.
2. Replace every fixed wait with a condition wait.
3. Parallelize; re-run only failures first.
4. Keep a budget in CI so the suite cannot silently grow back. This is
   the part agents need most: a fast verification loop means more
   attempts, and more attempts mean better fixes.

## 日本語要約

E2Eテストが長いのは、棚卸しが誰の仕事でもないからです。testledgerは
テストファイルを走査して、実行時間ログから遅いテストを順位付けし、
固定待ち（sleep）・重複・「E2Eじゃなくてユニットでいい」候補を洗い出し、
予算を超えたらCIを落とします。

依存ゼロ、ネットワークなし、**コードは外部に送信されません**。社用PCでも
そのまま使えます。Maestro / Playwright / Cypress / Flutter test / pytest /
Jest・Vitest / Go / RSpec に対応。実行時間は JUnit XML / Playwright JSON /
Vitest JSON / CSV を取り込めます。

```bash
pip install git+https://github.com/nomuman/testledger
testledger scan . --timings junit.xml --out report.md
testledger init . && testledger check . --timings junit.xml
```

## Honest limitations

- Per-test durations sum to *work*, not wall-clock time, when tests run
  in parallel. Budget the sum; watch CI wall-clock separately. A single
  timing log is one sample — runner variance can move a borderline gate.
- Detection is regex-based (that is the price of zero dependencies):
  sleeps hidden behind helpers, and parameterized tests whose names are
  generated at runtime (`parametrize`, `it.each`, `t.Run`), are
  under-counted. Comment lines mentioning a sleep are not counted.
- Duplicate detection is same-name only. Same scenario, different
  wording, is a human call.
- Case-count budgets can be gamed by merging tests. Prefer time and
  sleep budgets; use counts as a tripwire, not a target.
- Downgrade candidates are heuristics. A checkout-total test may be
  exactly what E2E must keep guarding.

## License

MIT
