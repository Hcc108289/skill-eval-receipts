# Skill Eval Receipts

Compare two recorded Skill evaluations against a fixed plan. Create a local receipt with the original inputs, then replay one receipt or check an explicit list of receipts in one command.

[中文快速开始](QUICKSTART.zh-CN.md) · [Release notes](RELEASE_NOTES.md)

## Why use it

A reported average can rise when a low-scoring case disappears from the new run. This tool keeps three results separate: the average of submitted scores, the change on comparable cases, and the result for the full plan. With missing scores and no other conflicts, it reports a possible range for the full change. It does not treat a missing score as zero.

## Install and run the demo

From a source checkout, use a clean Python environment. The package has no runtime dependencies. The package requires Python 3.12 or later. A local Python with `venv` and `pip` is required for the installation below. This candidate uses only a source checkout or a local wheel; it does not require a registry. See the [release notes](RELEASE_NOTES.md#verification-scope) for the Linux installation checks.

```sh
python -m venv .venv
.venv/bin/python -m pip --disable-pip-version-check install --no-index --no-deps --no-build-isolation .
.venv/bin/python -m skill_eval_receipts --version
.venv/bin/python -B examples/demo.py
```

On Windows use `.venv\Scripts\python.exe` in place of `.venv/bin/python`. To install the supplied wheel instead of building from the checkout, pass its local path to `python -m pip --disable-pip-version-check install --no-index --no-deps`. After activating the environment, `skill-eval-receipts` is equivalent to `python -m skill_eval_receipts`. The demo uses the checkout's source, so it can also run before installation.

The [demo](examples/demo.py) scores three hand-written bookmark-to-Markdown fixtures using five fixed checks per case. The new run's visible average is up **3⅓ percentage points**, even though the two comparable cases are down **20 points**. The Unicode case is missing, so the full result is **UNKNOWN** (possible change: **−20 to +30 points**). On that missing case, at least three of the five checks must pass for the new version to finish ahead. The demonstration's same-round archive has two passes. With that row restored in a fresh receipt, the result is **TIED**.

The demo then passes both receipts and a deliberately altered copy to `verify-many`. The incomplete and tied receipts both replay; the altered copy fails and does not stop the rest of the batch. The demo creates its files in a temporary directory and runs no Skill, model, or external service.

## Use your own scores

**Keep actual evaluation files outside every Git checkout.** Activate the environment where you installed the package, then change into a private local directory before running the commands below. For example, on Linux run `source .venv/bin/activate` from the checkout for activation only; in PowerShell use `.\.venv\Scripts\Activate.ps1`. Then leave the checkout in the same terminal. Alternatively, use the absolute path to the installed `skill-eval-receipts` executable.

Create the private directory yourself in a location that is not shared or automatically synced. Put your input files, receipts, and review index there, not in the source tree. Do not rely on `.gitignore` to protect them. The checkout demo and workflow tests use synthetic inputs and do not require your files.

1. Before evaluation, record the expected case IDs, weights, and scoring protocol in a plan. Use a distinct stable ID for each planned trial.
2. Export two comparable tables under that protocol: **old version first**, **new version second**. Scores are JSON numbers from 0 to 1, higher is better. Use consistent scoring rules and keep the originals.
3. Compare, then review the paired results and any gaps rather than approving a release from the visible average.

Minimal normalized input (one case, three UTF-8 JSON files):

| File | Contents |
| --- | --- |
| `plan.json` | `{"expected":[{"id":"nested-folders","weight":1,"protocol":"bookmark-export/v1"}]}` |
| `old.json` | `{"rows":[{"id":"nested-folders","score":0.8,"protocol":"bookmark-export/v1"}]}` |
| `new.json` | `{"rows":[{"id":"nested-folders","score":0.6,"protocol":"bookmark-export/v1"}]}` |

Run these commands **inside your private audit directory**, after placing the three inputs there. Create the `receipts` parent directory first if it does not exist.

```sh
mkdir receipts
skill-eval-receipts audit plan.json old.json new.json --bundle receipts/first
skill-eval-receipts verify receipts/first
```

The example is a 20-point regression. A receipt stores the complete input JSON files, report and completion marker. Choose a new receipt directory; an existing receipt is not overwritten. Without `--bundle`, audit just writes its report to standard output.

If a score is missing, look for the original record of **that version and evaluation round** first. If it exists, include it in a corrected input table and audit into a **new** receipt; keep the earlier one. If it does not exist, report the gap. Any new measurement belongs to a separately recorded evaluation, not the old round.

## Replay a list

Save the review index at the root of your private audit directory, next to the `receipts` folder. The example below uses two local checks: it does not pin an independent digest.

```json
{
  "schema": "argus.replay-index.v1",
  "receipts": [
    {"id": "first", "path": "receipts/first"},
    {"id": "after-review", "path": "receipts/after-review"}
  ]
}
```

Save as `index.json` and list only directories you have actually created with `audit --bundle`. Each path is relative to the index's directory; use forward slashes and ASCII path components, without links or parent traversal. A list can contain up to 128 entries.

```sh
skill-eval-receipts verify-many index.json
skill-eval-receipts verify-many index.json --format json
```

Each entry can also include a `sha256` of the original `report.json`, independently retained when the receipt was created. With `verify`, pass that same value as `--expect-sha256`. A digest copied from the receipt being checked does not establish independent retention. Use trusted local directories; hashes check consistency, not authenticity, authorship, or permission to publish.

| Command | Exit codes |
| --- | --- |
| `audit` | **0** complete comparison, including a regression or tie; **1** UNKNOWN; **2** input or filesystem error |
| `verify` | **0** replay matches, including an UNKNOWN report; **2** cannot replay |
| `verify-many` | **0** every receipt replayed; **2** invalid index or at least one receipt could not replay. For a valid index, review all rows in the output. |

Batch replay reduces the number of separate commands a reviewer has to start manually. The comparison and replay operations are the same as checking each listed receipt individually. This is not a claim of superiority over a script that already loops over the same index, or a measurement of time saved.

## Run the workflow tests

From the checkout:

```sh
python -B -m unittest discover -s tests -v
```

## Scope

Released under the [MIT License](LICENSE).

- This candidate accepts **normalized scores**. It does not import arbitrary Skill, agent, or model logs, generate scores, run missing tests, fix a Skill, or publish a release.
- Replaying a receipt does not approve the underlying evaluation. The tool cannot verify whether the plan was precommitted, the declared protocol was followed, or the source data represents real use.
- The range is an arithmetic bound for the fixed plan, not a confidence interval. A fixed-plan difference is not a claim about the Skill's overall performance.
- Released fixture data in the demo is synthetic. It contains no real user records or prior private holdouts.
