# Changelog

## 0.2.0 — 2026-12-30
- Expanded E2E detection beyond Maestro / Playwright / Cypress / Detox:
  Appium, XCUITest, Espresso / Android instrumented tests, Patrol,
  Flutter `integration_test`, Selenium, and WebdriverIO. Added case
  extraction and fixed-wait detection for Swift, Kotlin/Java, C#, Dart,
  Python, Ruby, and JavaScript/TypeScript test files, plus samples under
  `examples/e2e-tools/`.

## 0.1.0 — 2026-12-30
- Initial release: scan / check / init, framework detection (Maestro,
  Playwright, Cypress, Detox, Flutter, pytest, Jest/Vitest, Go, RSpec),
  timing import (JUnit XML, Playwright JSON, Vitest JSON, CSV),
  fixed-wait detection, duplicates, downgrade candidates, budget gate.
