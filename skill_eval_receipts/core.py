"""Audit two normalized score tables against a separately declared finite roster.

No file access, sampling assumptions or model calls. All comparisons are exact
on the supplied decimals. Floats are for presentation and interoperability.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import isfinite
from unicodedata import category, normalize

VERSION = "0.1.0"
MAX_ROWS = 100_000
SIDES = ("baseline", "candidate")
ONE, ZERO = Fraction(1), Fraction(0)
BASE_FIELDS = {"id", "weight", "protocol"}


class InputError(ValueError):
    """Input cannot be read as an audit document, or replay was not verified."""


def _name(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 256:
        return None
    if value.strip() != value or normalize("NFC", value) != value:
        return None
    if any(category(c)[0] == "C" or category(c) in ("Zl", "Zp") for c in value):
        return None
    return value


def _number(value, *, weight=False):
    """Normalize base-10 coefficients without relying on ambient decimal precision."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        if value < 0 or value > (10**9 if weight else 1) or (weight and not value):
            return None
        return Fraction(value)
    if isinstance(value, float) and isfinite(value):
        value = Decimal(str(value))
    if not isinstance(value, Decimal) or not value.is_finite():
        return None
    if not value:
        return None if weight else ZERO
    if value < 0 or value > (10**9 if weight else 1) or value.adjusted() < -36:
        return None
    _, digits, exponent = value.as_tuple()
    end = len(digits)
    while digits[end - 1] == 0:
        end -= 1
    exponent += len(digits) - end
    if end > 36 or exponent < -36:
        return None
    numerator = 0
    for digit in digits[:end]:
        numerator = 10 * numerator + digit
    return Fraction(numerator * 10**max(0, exponent), 10**max(0, -exponent))


def _f(x):
    return None if x is None else float(x)


def _q(x):
    return None if x is None else str(x)


def _diff(b, c):
    return None if b is None or c is None else c - b


@dataclass(slots=True)
class _Row:
    line: int
    weight: Fraction | None
    protocol: str | None
    score: Fraction | None
    valid: bool


def _read(document, side, issue):
    """Return an ID index; a duplicate ID is present but has no canonical row."""
    roster = side == "manifest"
    name = "expected" if roster else "rows"
    if isinstance(document, dict):
        if document.keys() - {name}:
            issue("UNEXPECTED_FIELD", side)
            return {}, None, False
        document = document.get(name)
    if not isinstance(document, list):
        issue("INVALID_FORMAT", side)
        return {}, None, False
    if len(document) > MAX_ROWS:
        raise InputError(f"{side}: exceeds {MAX_ROWS} rows")
    if roster and not document:
        issue("EMPTY_MANIFEST", side)

    fields = BASE_FIELDS if roster else BASE_FIELDS | {"score"}
    total, all_scores_valid = ZERO, True
    index = {}
    for line, obj in enumerate(document, 1):
        if not isinstance(obj, dict):
            issue("INVALID_ROW", side, None, line)
            all_scores_valid = False
            continue
        key = _name(obj.get("id"))
        protocol = _name(obj.get("protocol"))
        weight = _number(obj.get("weight", 1), weight=True)
        score = None if roster else _number(obj.get("score"))
        errors = []
        if obj.keys() - fields:
            errors.append("UNEXPECTED_FIELD")
        if key is None:
            errors.append("INVALID_ID")
        if protocol is None and (not roster or "protocol" in obj):
            errors.append("INVALID_PROTOCOL")
        if weight is None:
            errors.append("INVALID_WEIGHT")
        if not roster:
            if score is None:
                errors.append("INVALID_SCORE")
                all_scores_valid = False
            else:
                total += score
        for code in errors:
            issue(code, side, key, line)
        if key is None:
            continue
        if key in index:
            issue("DUPLICATE_ID", side, key, line)
            index[key] = None
        else:
            declared_weight = weight if roster or "weight" in obj else None
            index[key] = _Row(line, declared_weight, protocol, score, not errors)
    mean = total / len(document) if document and all_scores_valid and not roster else None
    return index, mean, True


def audit(manifest, baseline, candidate):
    """Return a deterministic, JSON-compatible audit of three JSON-like objects.

    Only complete, valid and protocol-compatible rosters get a full delta.
    Partial matching, the unweighted headline and attainable bounds are
    different estimands; none is silently substituted for another.
    """
    issues = []

    def issue(code, side, key=None, line=None):
        issues.append(dict(code=code, side=side, id=key, row=line))

    expected, _, _ = _read(manifest, "manifest", issue)
    valid_manifest = not issues
    if not valid_manifest:
        expected = {}
    indices, naive, healthy = {}, {}, {}
    for side, doc in zip(SIDES, (baseline, candidate)):
        table, naive[side], healthy[side] = _read(doc, side, issue)
        indices[side] = table
        if valid_manifest:
            for key in sorted(table.keys() - expected.keys()):
                issue("UNEXPECTED_ID", side, key, table[key].line if table[key] else None)

    ids = sorted(expected)
    evidence, matched, missing = [], [], []
    weight_sum = matched_weight = low = high = ZERO
    sums = {side: ZERO for side in SIDES}
    for key in ids:
        task = expected[key]
        w = task.weight
        weight_sum += w
        old, new = (indices[side].get(key) for side in SIDES)
        pair_ok = True
        item = dict(id=key, weight=float(w), weight_exact=str(w),
                    expected_protocol=task.protocol, manifest_row=task.line)
        scores = {}
        for side, row in zip(SIDES, (old, new)):
            score = row.score if row else None
            scores[side] = score
            item[side] = _f(score)
            item[side + "_exact"] = _q(score)
            item[side + "_row"] = row.line if row else None
            item[side + "_protocol"] = row.protocol if row else None
            if row is None:
                if healthy[side] and key not in indices[side]:
                    issue("MISSING_ID", side, key)
                    missing.append((w, key, side))
                pair_ok = False
                continue
            if not row.valid:
                pair_ok = False
            if row.weight is not None and row.weight != w:
                issue("WEIGHT_MISMATCH", side, key, row.line)
                pair_ok = False
            if task.protocol and row.protocol and task.protocol != row.protocol:
                issue("PROTOCOL_MISMATCH", side, key, row.line)
                pair_ok = False
        if (not task.protocol and old and new and old.protocol and new.protocol
                and old.protocol != new.protocol):
            issue("PROTOCOL_MISMATCH", "pair", key)
            pair_ok = False
        item["matched"] = pair_ok
        evidence.append(item)
        b, c = scores["baseline"], scores["candidate"]
        if pair_ok:
            matched.append(key)
            matched_weight += w
            sums["baseline"] += w * b
            sums["candidate"] += w * c
        # Entries invalid for reasons other than absence disable bounds below.
        low += w * ((c if c is not None else ZERO) - (b if b is not None else ONE))
        high += w * ((c if c is not None else ONE) - (b if b is not None else ZERO))

    b = sums["baseline"] / matched_weight if matched_weight else None
    c = sums["candidate"] / matched_weight if matched_weight else None
    full = _diff(b, c) if not issues else None
    verdict = ("UNKNOWN" if full is None else "IMPROVED" if full > 0 else
               "REGRESSED" if full < 0 else "TIED")
    reasons = sorted({r["code"] for r in issues})
    bounds, plan = None, []
    if weight_sum and not (set(reasons) - {"MISSING_ID"}):
        bounds = [low / weight_sum, high / weight_sum]
        for w, key, side in sorted(missing, key=lambda r: (-r[0], r[1], r[2])):
            reduction = w / weight_sum
            plan.append(dict(id=key, side=side, width_reduction=float(reduction),
                             width_reduction_exact=str(reduction)))

    numeric = dict(naive_baseline=naive["baseline"], naive_candidate=naive["candidate"],
                   naive_delta=_diff(naive["baseline"], naive["candidate"]),
                   matched_baseline=b, matched_candidate=c, matched_delta=_diff(b, c),
                   full_delta=full)
    exact = {k: _q(v) for k, v in numeric.items()}
    exact["bounds"] = None if bounds is None else list(map(str, bounds))
    return dict(schema="argus.audit.v1", version=VERSION, verdict=verdict,
                expected_ids=ids, planned_count=len(ids), matched_ids=matched,
                matched_count=len(matched), blocked_reasons=reasons, issues=issues,
                bounds=None if bounds is None else list(map(float, bounds)),
                exact=exact, rerun_plan=plan, evidence=evidence,
                **{k: _f(v) for k, v in numeric.items()})

