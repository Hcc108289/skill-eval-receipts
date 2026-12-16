"""A local demonstration using authored bookmark-to-Markdown fixtures.

Run from a clean checkout: python -B examples/demo.py
This compares fixed sample lines, not a live Skill or model. Work happens in a
new temporary directory; only a copy is altered for the integrity check.
"""
from __future__ import annotations

from argparse import ArgumentParser
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent.parent
TOPIC = "bookmark-export/line-checks/v1"
WEIGHTS = {"nested-folders": 1, "same-title": 1, "unicode-title": 2}

# Five binary checks per case: Markdown heading, folder line, two links, count.
# The fixed-order lines below are written solely for this demonstration. All
# example.invalid targets are inert text; none is fetched.
FIXTURES = {
    "nested-folders": (
        "# Reading",
        "## Courses / Signals",
        "- [Slides](https://example.invalid/slides)",
        "- [Exercises](https://example.invalid/exercises)",
        "Bookmarks: 2",
    ),
    "same-title": (
        "# Reading",
        "## Reference",
        "- [API](https://example.invalid/v1)",
        "- [API](https://example.invalid/v2)",
        "Bookmarks: 2",
    ),
    "unicode-title": (
        "# Reading",
        "## 数学 · 课堂",
        "- [矩阵](https://example.invalid/matrices)",
        "- [Σ · 求和](https://example.invalid/sums)",
        "Bookmarks: 2",
    ),
}


def markdown(lines):
    return "\n".join(lines) + "\n"


# Stand-ins for byte-stable outputs stored by an earlier, same-round run.
# The candidate unicode output is available in the demonstration archive,
# but the first candidate score table deliberately excludes its row.
OLD = {
    "nested-folders": markdown(FIXTURES["nested-folders"][:4]),
    "same-title": markdown(FIXTURES["same-title"]),
    "unicode-title": markdown((FIXTURES["unicode-title"][0], "## Class",
                               "- [Matrices](https://example.invalid/matrices)",
                               "- [Sums](https://example.invalid/sums)")),
}
NEW = {
    "nested-folders": markdown(FIXTURES["nested-folders"][:3] +
                               ("- Exercises: https://example.invalid/exercises",)),
    "same-title": markdown(FIXTURES["same-title"][:3] + FIXTURES["same-title"][-1:]),
    "unicode-title": markdown(FIXTURES["unicode-title"][:2] +
                              ("- [Matrix](https://example.invalid/matrices)",
                               "- Sum: https://example.invalid/sums")),
}


def check(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def score(case, document):
    """The five predeclared literal-line checks, independent of Argus."""
    lines = document.splitlines()
    return sum(pattern in lines for pattern in FIXTURES[case])


def put(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def inputs(root):
    check([score(k, OLD[k]) for k in WEIGHTS] == [4, 5, 1], "old fixture drift")
    check([score(k, NEW[k]) for k in WEIGHTS] == [3, 4, 2], "new fixture drift")
    manifest = {"expected": [
        {"id": k, "protocol": TOPIC, "weight": w} for k, w in WEIGHTS.items()
    ]}
    def rows(outputs):
        return {"rows": [{"id": k, "protocol": TOPIC, "score": score(k, v) / 5}
                        for k, v in outputs.items()]}
    plan, old, partial, full = [
        root / f"{name}.json" for name in ("plan", "old", "new-partial", "new-from-archive")
    ]
    put(plan, manifest)
    put(old, rows(OLD))
    put(partial, rows({k: v for k, v in NEW.items() if k != "unicode-title"}))
    put(full, rows(NEW))
    return plan, old, partial, full


def call(*args, expected, allow_diagnostic=False):
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONUTF8="1")
    p = subprocess.run(
        [sys.executable, "-B", "-m", "skill_eval_receipts", *map(str, args)],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    check(p.returncode == expected,
          f"skill-eval-receipts {args[0]}: expected exit {expected}, got {p.returncode}\n{p.stderr}")
    check(allow_diagnostic or not p.stderr, f"unexpected diagnostic from {args[0]}: {p.stderr}")
    return p.stdout


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def comparison(root):
    plan, old, partial, full = inputs(root)
    archive = root / "receipts"
    archive.mkdir()
    first, recovered = archive / "first", archive / "with-archive"
    before = json.loads(call("audit", plan, old, partial, "--bundle", first, expected=1))
    nxt = before["rerun_plan"]
    x = before["exact"]
    check(before["verdict"] == "UNKNOWN" and before["matched_count"] == 2
          and x["naive_delta"] == "1/30" and x["matched_delta"] == "-1/5"
          and x["full_delta"] is None and x["bounds"] == ["-1/5", "3/10"]
          and len(nxt) == 1 and nxt[0]["id"] == "unicode-title" and nxt[0]["side"] == "candidate",
          "before: unexpected evidence or arithmetic")
    lower, upper = map(Fraction, x["bounds"])
    cut = -lower / (upper - lower)
    check(cut == Fraction(2, 5), "unexpected breakpoint")
    first_pin = digest(first / "report.json")
    check(json.loads(call("verify", first, "--expect-sha256", first_pin,
                          expected=0)) == before, "UNKNOWN receipt could not be verified")
    after = json.loads(call("audit", plan, old, full, "--bundle", recovered, expected=0))
    check(after["verdict"] == "TIED" and after["exact"]["full_delta"] == "0"
          and after["matched_count"] == 3 and after["sources"]["baseline"] == before["sources"]["baseline"]
          and after["sources"]["manifest"] == before["sources"]["manifest"],
          "after: unexpected evidence or arithmetic")
    check(digest(first / "report.json") == first_pin, "initial result was changed")
    return first, recovered, first_pin, digest(recovered / "report.json")


def make_index(root, first, recovered, first_pin, recovered_pin):
    altered = first.parent / "review-copy"
    shutil.copytree(recovered, altered)

    # Save the known-good fingerprints outside the receipt directories before
    # changing anything. A real reviewer would separately retain these at the
    # point of handoff. They are hashes, not signatures.
    pins = root / "known-good.json"
    put(pins, {"first": first_pin, "with-archive": recovered_pin, "review-copy": recovered_pin})
    p = altered / "candidate.json"
    rows = json.loads(p.read_bytes())
    rows["rows"][-1]["score"] = 0.6
    p.write_text(json.dumps(rows, ensure_ascii=False) + "\n", encoding="utf-8")

    def index(names, dst):
        kept = json.loads(pins.read_bytes())
        out = {"schema": "argus.replay-index.v1", "receipts": [
            {"id": name, "path": f"receipts/{name}", "sha256": kept[name]} for name in names
        ]}
        where = root / dst
        put(where, out)
        return where

    clean = index(("first", "with-archive"), "clean-index.json")
    mixed = index(("first", "review-copy", "with-archive"), "index.json")
    return clean, mixed


def check_batch(root, clean, mixed):
    valid = json.loads(call("verify-many", clean, "--format", "json", expected=0))
    check((valid["total"], valid["replay_match"], valid["replay_error"]) == (2, 2, 0),
          "good receipts did not replay")
    one = call("verify-many", mixed, "--format", "json", expected=2)
    two = call("verify-many", mixed, "--format", "json", expected=2)
    check(one == two and str(root) not in one, "batch JSON changed or disclosed the temp path")
    data = json.loads(one)
    check(data["schema"] == "argus.replay-batch.v1"
          and (data["total"], data["replay_match"], data["replay_error"]) == (3, 2, 1),
          "mixed batch totals differ")
    a, b, c = data["receipts"]
    check([r["id"] for r in (a, b, c)] == ["first", "review-copy", "with-archive"],
          "batch did not preserve the declared order")
    check([r["status"] for r in (a, b, c)] == ["REPLAY_MATCH", "REPLAY_ERROR", "REPLAY_MATCH"]
          and all(r["check"] == "indexed_sha256" for r in (a, b, c)),
          "replay status or verification basis differs")
    check(a["verdict"] == "UNKNOWN" and a["exact"]["bounds"] == ["-1/5", "3/10"]
          and b["code"] == "REPLAY_MISMATCH" and "verdict" not in b
          and c["verdict"] == "TIED" and c["exact"]["full_delta"] == "0",
          "replay changed the per-receipt evidence")
    text = call("verify-many", mixed, "--format", "text", expected=2)
    check(text == call("verify-many", mixed, expected=2), "default should match explicit text")
    check(str(root) not in text and all(r["id"] in text and r["status"] in text for r in (a, b, c))
          and all(s in text for s in ("UNKNOWN", "TIED", "REPLAY_MISMATCH")),
          "batch text omitted receipts or exposed the temp path")
    # Parity with the same single-receipt operation, not a speed benchmark.
    known = json.loads(mixed.read_bytes())["receipts"]
    for i, entry in enumerate(known):
        out = call("verify", root / entry["path"], "--expect-sha256", entry["sha256"],
                   expected=2 if i == 1 else 0, allow_diagnostic=i == 1)
        if i == 1:
            check(not out, "single check produced a report for an altered receipt")
        else:
            check(json.loads(out)["verdict"] == data["receipts"][i]["verdict"],
                  "single and batch verdicts disagree")
    return text


def main():
    p = ArgumentParser(description=__doc__)
    p.parse_args()
    if not (ROOT / "skill_eval_receipts" / "__main__.py").is_file():
        raise RuntimeError("run from the source checkout (skill_eval_receipts directory is missing)")
    with TemporaryDirectory(prefix="skill-eval-receipts-") as folder:
        root = Path(folder) / "release check"
        root.mkdir()
        first, recovered, first_pin, recovered_pin = comparison(root)
        clean, mixed = make_index(root, first, recovered, first_pin, recovered_pin)
        batch = check_batch(root, clean, mixed)
    print("Bookmark-to-Markdown release check (synthetic; no model or Skill run)")
    print("Visible-only means: +1/30; matched tasks: -1/5; full plan: UNKNOWN.")
    print("Check the new version's unicode-title record first. With five binary checks,")
    print("three passes or more is needed for an increase; two passes give a tie.")
    print("The demonstration archive has two passes: the new evaluation is TIED.")
    print("A fresh receipt is written; the incomplete one remains intact.")
    print("The mixed batch is expected to exit 2 because a copy was changed:")
    print(batch.rstrip())
    print("Demo passed: the two unchanged synthetic receipts replayed; the changed copy failed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"demo failed: {exc}")
