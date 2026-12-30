# Design review notes

An adversarial review (via OpenCode Go, GLM-5.3) attacked v0.1.0 before
release. Adopted fixes: comment lines no longer count as sleeps;
failure/skip/retry counts from timing logs are reported as a flake
signal; the report states that summed durations are work, not
wall-clock; README lists honest limitations (parameterized tests,
same-name-only duplicates, gameable count budgets).

Not adopted as code: semantic sleep detection and scenario-level
duplicate detection need real parsers, which would break the
zero-dependency constraint. They stay documented limitations.
