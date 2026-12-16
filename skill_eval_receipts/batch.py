"""Ordered local batch replay. The single-receipt verifier decides consistency."""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat

from .core import InputError
from .files import _capture, _decode, verify_bundle

INDEX_SCHEMA = "argus.replay-index.v1"
RESULT_SCHEMA = "argus.replay-batch.v1"
MAX_INDEX_BYTES = 256 * 1024
MAX_RECEIPTS = 128
_INVALID_INDEX = "invalid local replay index"
_ASCII_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
_HEX = re.compile(r"[0-9A-Fa-f]{64}\Z")
_RESERVED = frozenset(
    ["CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"]
    + [f"{stem}{n}" for stem in ("COM", "LPT") for n in range(1, 10)]
)
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_EXACT = ("naive_delta", "matched_delta", "full_delta", "bounds")


def _require(condition):
    if not condition:
        raise InputError(_INVALID_INDEX)


def _index_rows(doc):
    _require(isinstance(doc, dict) and set(doc) == {"schema", "receipts"}
             and doc["schema"] == INDEX_SCHEMA)
    rows = doc["receipts"]
    _require(isinstance(rows, list) and 1 <= len(rows) <= MAX_RECEIPTS)
    ids, paths = set(), set()
    prepared = []
    for row in rows:
        _require(isinstance(row, dict) and set(row) in
                 ({"id", "path"}, {"id", "path", "sha256"}))
        name, path = row["id"], row["path"]
        _require(isinstance(name, str) and _ASCII_NAME.fullmatch(name))
        _require(isinstance(path, str) and 1 <= len(path) <= 512)
        parts = path.split("/")
        for part in parts:
            _require(_ASCII_NAME.fullmatch(part) and not part.endswith(".")
                     and part.split(".", 1)[0].upper() not in _RESERVED)
        digest = row.get("sha256")
        if "sha256" in row:
            _require(isinstance(digest, str) and _HEX.fullmatch(digest))
        identity, location = name.lower(), path.lower()
        _require(identity not in ids and location not in paths)
        ids.add(identity)
        paths.add(location)
        prepared.append((name, tuple(parts), digest))
    return prepared


def _directory(root, parts):
    """Check a static directory chain; not an OS sandbox against concurrent edits."""
    path = root
    try:
        for part in parts:
            path = path / part
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & _REPARSE:
                return None, "UNSAFE_PATH"
            if not stat.S_ISDIR(info.st_mode):
                return None, "BUNDLE_UNAVAILABLE"
        access = os.R_OK if os.name == "nt" else os.R_OK | os.X_OK
        if not os.access(path, access):
            return None, "BUNDLE_UNAVAILABLE"
    except OSError:
        return None, "BUNDLE_UNAVAILABLE"
    return path, None


def verify_many(index_path):
    """Replay all explicitly listed local v1 bundles, in their index order.

    Raises InputError with a fixed message if the whole index is invalid.
    A verified bundle can still describe a comparison that is UNKNOWN.
    A supplied digest is not evidence of identity or independent retention.
    """
    try:
        index = Path(index_path)
        rows = _index_rows(_decode(_capture(index, "index", MAX_INDEX_BYTES), "index"))
        root = index.parent.resolve(strict=True)
    except (InputError, OSError, TypeError, ValueError, RuntimeError):
        raise InputError(_INVALID_INDEX) from None
    receipts = []
    matched = 0
    for name, parts, digest in rows:
        result = {"id": name, "check": "local_consistency" if digest is None else "indexed_sha256"}
        path, code = _directory(root, parts)
        if code is None:
            try:
                report = verify_bundle(path, expected_sha256=digest)
            except (InputError, OSError):
                code = "REPLAY_MISMATCH"
        if code is None:
            result.update(status="REPLAY_MATCH", verdict=report["verdict"],
                          matched_count=report["matched_count"], planned_count=report["planned_count"],
                          exact={key: report["exact"][key] for key in _EXACT})
            matched += 1
        else:
            result.update(status="REPLAY_ERROR", code=code)
        receipts.append(result)
    return {"schema": RESULT_SCHEMA, "total": len(rows), "replay_match": matched,
            "replay_error": len(rows) - matched, "receipts": receipts}


def render_text(result):
    """Render the same ordered summary without receipt paths or task identifiers."""
    def value(x):
        return "unavailable" if x is None else str(x)

    lines = [f'Replay: {result["replay_match"]}/{result["total"]} match; '
             f'{result["replay_error"]} failed.']
    for row in result["receipts"]:
        tag = "listed SHA-256" if row["check"] == "indexed_sha256" else "local consistency only"
        if row["status"] == "REPLAY_ERROR":
            lines.append(f'{row["id"]} · {row["status"]} · {row["code"]} · {tag}')
            continue
        exact = row["exact"]
        bounds = "unavailable" if exact["bounds"] is None else "[" + ", ".join(exact["bounds"]) + "]"
        lines.append(f'{row["id"]} · {row["status"]} · {row["verdict"]} · '
                     f'{row["matched_count"]}/{row["planned_count"]} tasks matched · {tag}')
        lines.append(f'  visible delta {value(exact["naive_delta"])}; '
                     f'paired delta {value(exact["matched_delta"])}; '
                     f'full-roster delta {value(exact["full_delta"])}; bounds {bounds}')
    lines.append("Score units: 1/20 = 5 percentage points. A replay match does not imply improvement. A matching digest does not prove identity.")
    return "\n".join(lines) + "\n"
