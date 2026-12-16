"""Skill Eval Receipts entry point: both checkout and installed console."""
import argparse
import sys

from . import AUDIT_ENGINE_VERSION, InputError, __version__, audit_files, verify_bundle
from .files import _canonical


def parser():
    p = argparse.ArgumentParser(
        prog="skill-eval-receipts",
        description="Compare two recorded score tables against a fixed plan, offline.",
        epilog=("Audit exit 0 = complete (not necessarily improved), 1 = UNKNOWN, 2 = input error. "
                "Verify and verify-many exit 0 only for replay match; 2 on error."))
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__} (audit engine {AUDIT_ENGINE_VERSION})")
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("audit", help="audit three UTF-8 JSON files; write JSON to stdout")
    a.add_argument("manifest", help="fixed expected IDs, weights and optional protocols")
    a.add_argument("baseline", help="old version's score rows")
    a.add_argument("candidate", help="new version's score rows")
    a.add_argument("--bundle", metavar="NEW_DIR", help="copy inputs and report locally (contains raw data)")
    v = sub.add_parser("verify", help="recompute and compare a saved evidence bundle")
    v.add_argument("path", help="directory written by audit --bundle")
    v.add_argument("--expect-sha256", help="independently retained hex digest of report.json")
    sub.add_parser("verify-many", help="verify the receipts named by a single local index")
    return p


class _BatchArguments(argparse.ArgumentParser):
    def error(self, _message):
        # Invalid arguments should not echo pasted paths or other private values.
        self.print_usage(sys.stderr)
        self.exit(2, "invalid verify-many arguments\n")


def main(argv=None):
    tokens = list(sys.argv[1:] if argv is None else argv)
    if tokens[:1] == ["verify-many"]:
        b = _BatchArguments(prog="skill-eval-receipts verify-many", allow_abbrev=False,
                            description="Independently replay the receipts listed in a local index.")
        b.add_argument("index", metavar="INDEX.json",
                       help="UTF-8 JSON index; paths are relative to its parent")
        b.add_argument("--format", choices=("text", "json"), default="text", help="default: text")
        args = b.parse_args(tokens[1:])
        args.command = "verify-many"
    else:
        args = parser().parse_args(tokens)
    try:
        if args.command == "verify-many":
            from .batch import render_text, verify_many
            batch = verify_many(args.index)
            output = (_canonical(batch) if args.format == "json"
                      else (render_text(batch).rstrip("\n") + "\n").encode("utf-8"))
            sys.stdout.buffer.write(output)
            sys.stdout.buffer.flush()
            return 2 if batch["replay_error"] else 0
        if args.command == "audit":
            report = audit_files(args.manifest, args.baseline, args.candidate, bundle=args.bundle)
            status = int(report["verdict"] == "UNKNOWN")
        else:
            report = verify_bundle(args.path, expected_sha256=args.expect_sha256)
            status = 0  # Valid replay can still be an UNKNOWN comparison.
        sys.stdout.buffer.write(_canonical(report))
        sys.stdout.buffer.flush()
        return status
    except InputError as exc:
        sys.stderr.buffer.write(_canonical({"error":"INPUT_ERROR","detail":str(exc)}))
        return 2
    except OSError:
        print("skill-eval-receipts: local read/write failed", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

