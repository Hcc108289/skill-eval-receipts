# 0.2.0rc1

Release candidate for the offline, normalized-score workflow. Distribution: `skill-eval-receipts`. Receipt engine remains at 0.1.0.

## Added

- `verify-many INDEX.json` replays up to 128 explicitly listed receipts using the existing single-receipt check. Output follows index order, records the reason a receipt failed, and still reports the remaining entries.
- Results are available as readable text or JSON. Each matching row preserves the original comparison verdict, including `UNKNOWN`, `REGRESSED`, and `TIED`; the replay result is reported separately.
- An index entry can pin a previously retained SHA-256 of `report.json`. With no pin, the result identifies the check as local consistency.
- `python -B examples/demo.py` generates two real receipts from fictional bookmark-to-Markdown fixtures and checks a modified copy. It also compares batch results with single-receipt replay.

## Compatibility

The input format for `audit`, the one-receipt `verify` operation, and their exit semantics are unchanged. The installed command is `skill-eval-receipts`; the Python module is `skill_eval_receipts`. Engine version and package version are reported separately.

## Verification scope

Linux checks ran the demo and workflow tests with CPython 3.12 and 3.13. Both versions were tested with offline installation from the checkout and the local wheel. For the 3.13 environments, an existing pip was invoked with `--python` to target the virtual environment. Neither test uses a package registry. Windows and phone hardware were not tested. See [README](README.md#run-the-workflow-tests) for the test command.

## Boundaries

This candidate contains the normalized receipt workflow. It does not run Skills or models, import arbitrary evaluation logs, automatically merge later scores into old rounds, certify provenance, or recommend publishing based on replay status. A successful batch indicates consistency for the listed evidence, not an improvement. The demo validates functionality on synthetic fixtures only; previous private experiments do not establish the batch workflow's effect on human review time or product quality.

Released under the [MIT License](LICENSE).
