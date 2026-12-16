"""Strict threshold decisions for *verified* Argus audit reports.

No I/O, no imputation. The report's original verdict is never overwritten.
The proof concerns one frozen, normalized, higher-is-better weighted roster;
it cannot authorize deployment or estimate out-of-sample performance.
"""
from decimal import Decimal
from fractions import Fraction
import re

__all__ = ("decide",)
_RATIO = re.compile(r"-?[0-9]{1,128}(/[1-9][0-9]{0,127})?")


def _ratio(text):
    """Read bounded rational strings, not rounded display numbers."""
    if not isinstance(text, str) or not _RATIO.fullmatch(text):
        raise ValueError("invalid exact value")
    return Fraction(text)


def _threshold(value):
    if isinstance(value, bool):
        raise ValueError("threshold must be a number")
    if isinstance(value, (float, str, Decimal)):
        s = str(value)
        if _RATIO.fullmatch(s):
            value = _ratio(s)
        elif re.fullmatch(r"-?(?:[0-9]{1,128}(?:\.[0-9]{0,128})?|\.[0-9]{1,128})(?:[Ee][+-]?[0-9]{1,3})?", s):
            value = Fraction(s)
    if not isinstance(value, (int, Fraction)) or not -1 <= value <= 1:
        raise ValueError("threshold must be a finite number between -1 and 1")
    return Fraction(value)


def _read(report):
    """Check consistency of the exact interval and the missing-cell plan.

    Not a replacement for recomputing the audit / verifying its source bundle.
    """
    if report["schema"] != "argus.audit.v1":
        raise ValueError("unsupported report")
    bounds = report["exact"]["bounds"]
    if not isinstance(bounds, list) or len(bounds) != 2:
        raise ValueError("expected a pair of exact bounds")
    lo, hi = map(_ratio, bounds)
    if not -1 <= lo <= hi <= 1:
        raise ValueError("invalid interval")
    plan, reasons = report["rerun_plan"], report["blocked_reasons"]
    if not isinstance(plan, list) or not isinstance(report["issues"], list):
        raise ValueError("bad report shape")
    if lo == hi:
        outcome = "IMPROVED" if lo > 0 else "REGRESSED" if lo < 0 else "TIED"
        if (plan or reasons != [] or report["issues"] or report["verdict"] != outcome
                or _ratio(report["exact"]["full_delta"]) != lo):
            raise ValueError("complete report is inconsistent")
        return lo, hi, []
    if (not plan or reasons != ["MISSING_ID"] or report["verdict"] != "UNKNOWN"
            or report["exact"]["full_delta"] is not None):
        raise ValueError("only pure missingness permits interval decisions")
    missing = set()
    for item in report["issues"]:
        key = (item["id"], item["side"])
        if item["code"] != "MISSING_ID" or key in missing:
            raise ValueError("incompatible issue")
        missing.add(key)
    cells = []
    for item in plan:
        key = (item["id"], item["side"])
        if (key not in missing or key[1] not in ("baseline", "candidate")
                or not isinstance(key[0], str) or not key[0]):
            raise ValueError("plan does not match missing evidence")
        missing.remove(key)
        width = _ratio(item["width_reduction_exact"])
        if not 0 < width <= 1:
            raise ValueError("invalid cell weight")
        cells.append((width, key[0], key[1]))
    if missing or sum(x[0] for x in cells) != hi - lo:
        raise ValueError("missing cells do not explain interval")
    cells.sort(key=lambda x: (-x[0], x[1], x[2]))
    return lo, hi, cells


def _cut(op, value, possible):
    return {"op": op, "cut_exact": str(value), "possible": possible}


def decide(report, threshold=0):
    """Can *every* compatible completion clear the strict threshold?

    BLOCKED means not comparable or inconsistent. Steps are the earliest
    *possible* lock with favorable observations, not predicted costs. For the
    next test, each cut suffices even if all other unknowns turn out adversely.
    Input: output of argus.audit; threshold uses score units, e.g. 0.02 for 2 pp.
    """
    t = _threshold(threshold)
    out = {"schema": "argus.decision.v1", "threshold_exact": str(t),
           "status": "BLOCKED", "next_test": None,
           "min_steps_above": None, "min_steps_not_above": None}
    try:
        lo, hi, cells = _read(report)
    except (TypeError, ValueError, KeyError, IndexError, ZeroDivisionError):
        return out
    if lo > t:
        out.update(status="GUARANTEED_ABOVE", min_steps_above=0)
        return out
    if hi <= t:
        out.update(status="CANNOT_EXCEED", min_steps_not_above=0)
        return out

    # A chosen cell reduces the remaining uncertainty width by exactly w.
    # Largest k widths maximize both best-case movements for a fixed k.
    out["status"] = "UNRESOLVED"
    moved = Fraction(0)
    for k, (width, _, _) in enumerate(cells, 1):
        moved += width
        if out["min_steps_above"] is None and lo + moved > t:
            out["min_steps_above"] = k
        if out["min_steps_not_above"] is None and hi - moved <= t:
            out["min_steps_not_above"] = k
        if out["min_steps_above"] and out["min_steps_not_above"]:
            break

    width, name, side = cells[0]
    # For a candidate score x, favorable progress z=x. For a baseline, z=1-x.
    # New lower bound = lo + w*z; upper = hi - w*(1-z).
    a = (t - lo) / width
    b = 1 - (hi - t) / width
    above, not_above = _cut(">", a, a < 1), _cut("<=", b, b >= 0)
    if side == "baseline":
        above, not_above = _cut("<", 1-a, a < 1), _cut(">=", 1-b, b >= 0)
    out["next_test"] = {"id": name, "side": side, "width_reduction_exact": str(width),
                        "above": above, "not_above": not_above}
    return out
