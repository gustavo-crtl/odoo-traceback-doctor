"""Command line: odoo-doctor diagnose | model | source."""

from __future__ import annotations

import argparse
import json
import sys

from .addons_index import SourceAccessError
from .config import Settings
from .report import render_markdown
from .service import DoctorService
from .traceback_parser import TracebackParseError

EXPECTED_ERRORS = (TracebackParseError, SourceAccessError, FileNotFoundError, LookupError, ValueError, RuntimeError)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="odoo-doctor",
        description="Diagnose Odoo tracebacks and draft fixes by inheritance. Read-only: nothing is written.",
    )
    parser.add_argument("--addons-path", help="Comma separated addons paths (default: $ODOO_ADDONS_PATH).")
    parser.add_argument("--third-party", help="Addons paths to label as third-party (default: $ODOO_THIRD_PARTY_PATHS).")
    sub = parser.add_subparsers(dest="command", required=True)

    diagnose = sub.add_parser("diagnose", help="Diagnose a traceback or server log.")
    diagnose.add_argument("file", nargs="?", default="-", help="File with the traceback/log ('-' or empty: stdin).")
    diagnose.add_argument("--fix-module", help="Name of the fix module (default: <module>_fix).")
    diagnose.add_argument("--format", choices=("md", "json"), default="md")

    model = sub.add_parser("model", help="Show where a model is defined and extended.")
    model.add_argument("model")

    source = sub.add_parser("source", help="Print lines of an addon file (module/path/file.py).")
    source.add_argument("file")
    source.add_argument("--start", type=int, default=1)
    source.add_argument("--end", type=int)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    # Windows consoles default to a legacy code page; tracebacks may contain any character.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        service = DoctorService(Settings.from_env(args.addons_path, args.third_party))
        if args.command == "diagnose":
            text = _read_input(args.file)
            data = service.analyze_traceback(text, args.fix_module)
            print(json.dumps(data, indent=2) if args.format == "json" else render_markdown(data))
        elif args.command == "model":
            print(json.dumps(service.find_model(args.model), indent=2))
        else:
            print(service.read_source(args.file, args.start, args.end)["source"])
    except EXPECTED_ERRORS as exc:
        print(f"odoo-doctor: {exc}", file=sys.stderr)
        return 2
    return 0


def _read_input(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


if __name__ == "__main__":
    sys.exit(main())
