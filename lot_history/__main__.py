"""Command-line entry point for Lot History Studio."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import __version__
from .core import InputError, Options, reconcile

def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="lot-history",
        description="Keep every master CSV history row whose Lot + Depot pair is requested.",
        allow_abbrev=False,
    )
    p.add_argument("master", type=Path, help="CSV containing the master history")
    p.add_argument("requests", type=Path, help="CSV containing requested Lot + Depot pairs")
    p.add_argument("--output", "-o", required=True, type=Path,
                   help="new output folder, inside an existing parent")
    cols = p.add_argument_group("column mappings (exact header names, case-sensitive)")
    cols.add_argument("--master-lot", default="lot")
    cols.add_argument("--master-depot", default="depot")
    cols.add_argument("--request-lot", default="lot")
    cols.add_argument("--request-depot", default="depot")
    p.add_argument("--trim", action="store_true", help="trim surrounding whitespace on key fields")
    p.add_argument("--ignore-case", action="store_true", help="case-insensitive key comparison")
    p.add_argument("--delimiter", default=",", help="input delimiter in both files: comma (default), semicolon, or tab")
    p.add_argument("--encoding", default="utf-8-sig", help="input encoding used for both files (default: utf-8-sig)")
    p.add_argument("--version", action="version", version=__version__)
    return p

def main(argv: list[str] | None = None) -> int:
    p = parser()
    a = p.parse_args(argv)
    delimiter = {"comma": ",", "semicolon": ";", "tab": "\t"}.get(a.delimiter, a.delimiter)
    try:
        opts = Options(a.master_lot, a.master_depot, a.request_lot, a.request_depot,
                       a.trim, a.ignore_case, delimiter, a.encoding)
        result = reconcile(a.master, a.requests, a.output, opts)
    except (OSError, InputError, LookupError) as exc:
        print(f"lot-history: {exc}", file=sys.stderr)
        return 2
    print(f"Saved {result.matched_history_rows:,} history rows for {result.matched_keys:,} key(s). "
          f"{result.unmatched_keys:,} unmatched. Reports: {a.output}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
