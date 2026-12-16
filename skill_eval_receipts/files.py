"""Local-only JSON ingress and repeatable evidence folders.

Files are parsed exactly once from their captured bytes. A receipt is a
consistency check, not a signature. Keep the digest separately if needed.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import stat

from .core import InputError, audit

ROLES = ("manifest", "baseline", "candidate")
MAX_BYTES = 32 * 1024 * 1024
REPORT = "report.json"
COMMIT = "COMPLETE.sha256"


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError("duplicate JSON field")
        result[key] = value
    return result


def _constant(_):
    raise InputError("non-finite JSON number")


_STRUCTURE = re.compile(rb'\\.|["{}\[\]]')


def _limit_depth(raw):
    """A v1 record only needs three levels; bound deeper off-schema data uniformly."""
    depth, quoted = 0, False
    for token in _STRUCTURE.finditer(raw):
        c = raw[token.start()]
        if c == 34:  # Escape pairs were consumed as one token, so this quote is literal.
            quoted = not quoted
        elif not quoted and c in (91, 123):
            depth += 1
            if depth > 64:
                raise InputError("JSON exceeds 64 nesting levels")
        elif not quoted and c in (93, 125):
            depth -= 1


def _decode(raw, role):
    try:
        _limit_depth(raw)
        return json.loads(raw.decode("utf-8-sig"), parse_float=Decimal,
                          parse_int=Decimal, parse_constant=_constant,
                          object_pairs_hook=_object)
    except InputError as exc:
        raise InputError(f"{role}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise InputError(f"{role}: malformed JSON at {exc.lineno}:{exc.colno}") from exc
    except (ValueError, ArithmeticError, InvalidOperation, RecursionError) as exc:
        raise InputError(f"{role}: invalid UTF-8, JSON number or nesting") from exc


def _canonical(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8")


def _capture(path, label, limit=MAX_BYTES):
    path = Path(path)
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise InputError(f"{label}: expected a regular file (not a link)")
        if info.st_size > limit:
            raise InputError(f"{label}: exceeds {limit} bytes")
        with path.open("rb") as src:
            data = src.read(limit + 1)
        if len(data) > limit:
            raise InputError(f"{label}: exceeds {limit} bytes")
        if len(data) != info.st_size:
            raise InputError(f"{label}: size changed while reading")
        return data
    except OSError as exc:
        raise InputError(f"{label}: cannot read file ({type(exc).__name__})") from exc


def _analyze(sources):
    docs = [_decode(sources[role], role) for role in ROLES]
    report = audit(*docs)
    report["sources"] = {role: {"sha256": sha256(raw).hexdigest(), "bytes": len(raw)}
                         for role, raw in sources.items()}
    return report


def _put(path, data):
    with path.open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def _seal(directory, sources, report):
    """Never replace prior evidence. A missing final marker rejects interrupted writes."""
    root = Path(directory)
    try:
        root.mkdir(mode=0o700)
    except FileExistsError as exc:
        raise InputError("bundle: destination exists, choose a new directory") from exc
    except OSError as exc:
        raise InputError("bundle: cannot create a new directory in the chosen parent") from exc
    try:
        for role, raw in sources.items():
            _put(root / f"{role}.json", raw)
        data = _canonical(report)
        _put(root / REPORT, data)
        _put(root / COMMIT, (sha256(data).hexdigest() + "\n").encode("ascii"))
    except OSError as exc:
        raise InputError("bundle: write interrupted, preserve it and choose a new destination") from exc


def audit_files(manifest, baseline, candidate, *, bundle=None):
    """Audit UTF-8 files in the explicit role order. Optional bundle copies exact inputs."""
    sources = {role: _capture(p, role) for role, p in zip(ROLES, (manifest, baseline, candidate))}
    report = _analyze(sources)
    if bundle is not None:
        _seal(bundle, sources, report)
    return report


def _replay(path, expected_sha256=None):
    root = Path(path)
    if root.is_symlink() or not root.is_dir():
        raise InputError("bundle: expected an evidence directory (not a link)")
    marker = _capture(root / COMMIT, "bundle completion marker", 65)
    if not re.fullmatch(rb"[0-9a-f]{64}\n", marker):
        raise InputError("bundle: incomplete or malformed completion marker")
    if expected_sha256 is not None:
        if not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9A-Fa-f]{64}", expected_sha256):
            raise InputError("bundle: expected fingerprint must be 64 hex digits")
        if expected_sha256.lower() != marker[:-1].decode("ascii"):
            raise InputError("bundle: fingerprint differs from the independent reference")
    sources = {role: _capture(root / f"{role}.json", role) for role in ROLES}
    report = _analyze(sources)
    data = _canonical(report)
    if sha256(data).hexdigest().encode("ascii") != marker[:-1]:
        raise InputError("bundle: source bytes or audit version differ from the receipt")
    if _capture(root / REPORT, "stored report", len(data)) != data:
        raise InputError("bundle: stored report differs from replay")
    return sources, report


def verify_bundle(path, *, expected_sha256=None):
    """Return a freshly computed audit only if its input bytes and report agree.

    An optional independently retained SHA-256 detects substitution of a whole
    bundle. This function does not certify origin or read arbitrary extra files.
    """
    return _replay(path, expected_sha256)[1]

