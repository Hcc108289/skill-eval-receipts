"""Reproducible local tests; temporary scores are synthetic and intentionally small."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from skill_eval_receipts.batch import verify_many
from skill_eval_receipts.core import InputError
from skill_eval_receipts.files import audit_files, verify_bundle


ROOT = Path(__file__).resolve().parents[1]
ENGINE_VERSION = "0.1.0"


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="evidence review 中文 ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.plan = self.put(
            "plan.json", {"expected": [
                {"id": "internal-title", "weight": 3, "protocol": "extract.v1"},
                {"id": "internal-region", "weight": 2, "protocol": "extract.v1"},
            ]},
        )
        self.old = self.scores("old.json", 0.8, 0.25)
        self.partial = self.scores("partial.json", 0.7)
        self.full = self.scores("full.json", 0.7, 0.6)
        self.missing = self.root / "a"
        self.done = self.root / "b"

    def put(self, name, value):
        p = self.root / name
        p.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return p

    def scores(self, name, title, region=None):
        data = [("internal-title", title)]
        if region is not None:
            data.append(("internal-region", region))
        return self.put(name, {"rows": [
            {"id": key, "score": score, "protocol": "extract.v1"}
            for key, score in data
        ]})

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", "-S", "-m", "skill_eval_receipts",
                               *map(str, args)], cwd=ROOT, capture_output=True, timeout=15,
                              check=False)

    def index(self, *rows):
        return self.put("index.json", {"schema": "argus.replay-index.v1", "receipts": rows})

    def pair(self):
        partial = audit_files(self.plan, self.old, self.partial, bundle=self.missing)
        full = audit_files(self.plan, self.old, self.full, bundle=self.done)
        return partial, full

    def test_audit_exposes_incomplete_evidence(self):
        a, b = self.pair()
        self.assertEqual(a["version"], ENGINE_VERSION)
        self.assertEqual(a["verdict"], "UNKNOWN")
        self.assertEqual(a["exact"]["naive_delta"], "7/40")
        self.assertEqual(a["exact"]["matched_delta"], "-1/10")
        self.assertEqual(a["exact"]["bounds"], ["-4/25", "6/25"])
        self.assertIsNone(a["exact"]["full_delta"])
        self.assertEqual(b["verdict"], "IMPROVED")
        self.assertEqual(b["exact"]["full_delta"], "2/25")

    def test_roundtrip_with_retained_fingerprint(self):
        a, b = self.pair()
        pin = sha256((self.done / "report.json").read_bytes()).hexdigest()
        self.assertEqual(verify_bundle(self.done, expected_sha256=pin), b)
        with self.assertRaises(InputError):
            verify_bundle(self.done, expected_sha256="f" * 64)
        result = verify_many(self.index({"id": "still-open", "path": "a"},
                                        {"id": "completed", "path": "b", "sha256": pin.upper()}))
        self.assertEqual(result["replay_match"], 2)
        self.assertEqual(result["receipts"][0]["verdict"], a["verdict"])
        self.assertEqual(result["receipts"][1]["check"], "indexed_sha256")

    def test_mismatch_continues_and_redacts_task_data(self):
        self.pair()
        (self.missing / "candidate.json").write_bytes(self.full.read_bytes())
        p = self.index({"id": "first", "path": "a"}, {"id": "second", "path": "b"})
        r = self.cli("verify-many", p, "--format", "json")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertEqual(r.stderr, b"")
        result = json.loads(r.stdout)
        self.assertEqual([x.get("code") for x in result["receipts"]], ["REPLAY_MISMATCH", None])
        self.assertEqual(result["receipts"][1]["status"], "REPLAY_MATCH")
        self.assertNotIn(b"internal-title", r.stdout)
        self.assertNotIn(str(self.root).encode(), r.stdout)

    def test_wrong_pin_does_not_stop_later_checks(self):
        self.pair()
        result = verify_many(self.index({"id": "first", "path": "b", "sha256": "0" * 64},
                                        {"id": "second", "path": "a"}))
        self.assertEqual(result["receipts"][0]["code"], "REPLAY_MISMATCH")
        self.assertEqual(result["receipts"][1]["verdict"], "UNKNOWN")

    def test_unknown_receipt_is_valid(self):
        self.pair()
        result = self.cli("verify-many", self.index({"id": "first", "path": "a"}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"UNKNOWN", result.stdout)
        self.assertIn(b"REPLAY_MATCH", result.stdout)
        self.assertEqual(result.stderr, b"")

    def test_no_raw_details_for_bad_index(self):
        cases = [
            ({"id": "private-label", "path": "../sensitive-path"},),
            ({"id": "first", "path": "folder/nul.txt"},),
            ({"id": "first", "path": "a", "sha256": None},),
            ({"id": "first", "path": "dupe"}, {"id": "FIRST", "path": "another"}),
            ({"id": "first", "path": "dupe"}, {"id": "second", "path": "DUPE"}),
        ]
        for rows in cases:
            with self.subTest(rows=rows):
                result = self.cli("verify-many", self.index(*rows), "--format=json")
                self.assertEqual((result.returncode, result.stdout), (2, b""))
                self.assertEqual(json.loads(result.stderr), {
                    "error": "INPUT_ERROR", "detail": "invalid local replay index"})

    def test_no_discovery_or_writes(self):
        self.pair()
        p = self.index({"id": "absent", "path": "not-in-this-folder"})
        before = {str(x.relative_to(self.root)): x.read_bytes()
                  for x in self.root.rglob("*") if x.is_file()}
        result = verify_many(p)
        after = {str(x.relative_to(self.root)): x.read_bytes()
                 for x in self.root.rglob("*") if x.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["receipts"][0]["code"], "BUNDLE_UNAVAILABLE")

    def test_no_linked_bundle_directory(self):
        self.pair()
        try:
            (self.root / "link").symlink_to(self.done, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory symlinks unavailable")
        r = verify_many(self.index({"id": "not-admitted", "path": "link"}))
        self.assertEqual(r["receipts"][0]["code"], "UNSAFE_PATH")

    def test_does_not_overwrite_a_receipt(self):
        self.pair()
        before = (self.missing / "report.json").read_bytes()
        result = self.cli("audit", self.plan, self.old, self.full, "--bundle", self.missing)
        self.assertEqual(result.returncode, 2)
        self.assertEqual((self.missing / "report.json").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
