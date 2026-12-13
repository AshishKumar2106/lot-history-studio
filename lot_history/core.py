"""Streaming CSV reconciliation. Values remain text throughout."""

from __future__ import annotations

import csv
import json
import shutil
import tempfile
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterator, TextIO


class InputError(ValueError):
    """Invalid export, column mapping, or output path."""

@dataclass(frozen=True)
class Options:
    master_lot: str = "lot"
    master_depot: str = "depot"
    request_lot: str = "lot"
    request_depot: str = "depot"
    trim: bool = False
    ignore_case: bool = False
    delimiter: str = ","
    encoding: str = "utf-8-sig"

    def __post_init__(self):
        if len(self.delimiter) != 1 or self.delimiter in ('"', '\r', '\n', '\x00'):
            raise InputError("Delimiter must be one character other than quote or newline.")
        if self.master_lot == self.master_depot or self.request_lot == self.request_depot:
            raise InputError("Lot and depot must be mapped to distinct columns within each file.")

@dataclass
class Request:
    row: int
    lot: str
    depot: str
    matched: int = 0

@dataclass
class Counts:
    request_rows: int = 0
    unique_requested_keys: int = 0
    duplicate_requests: int = 0
    incomplete_requests: int = 0
    master_rows: int = 0
    matched_keys: int = 0
    unmatched_keys: int = 0
    matched_history_rows: int = 0
    incomplete_master_rows: int = 0
    other_master_rows: int = 0

def normalize(lot: str, depot: str, options: Options) -> tuple[str, str] | None:
    if not lot.strip() or not depot.strip():
        return None
    if options.trim:
        lot, depot = lot.strip(), depot.strip()
    if options.ignore_case:
        lot, depot = lot.casefold(), depot.casefold()
    return lot, depot

@contextmanager
def source(path: Path, lot: str, depot: str, options: Options):
    try:
        with path.open(encoding=options.encoding, newline="") as fp:
            reader = csv.reader(fp, delimiter=options.delimiter, strict=True)
            first = next((row for row in reader if row), None)
            if first is None:
                raise InputError(f"{path.name}: CSV header is missing.")
            if any(not value.strip() for value in first) or len(first) != len(set(first)):
                raise InputError(f"{path.name}: CSV header names must be nonblank and unique.")
            try:
                lot_index, depot_index = first.index(lot), first.index(depot)
            except ValueError:
                raise InputError(f"{path.name}: could not find both mapped columns {lot!r} and {depot!r}.") from None

            def rows() -> Iterator[tuple[int, list[str]]]:
                for record in reader:
                    if not record:
                        continue
                    if len(record) != len(first):
                        raise InputError(f"{path.name}: record ending on line {reader.line_num} has "
                                         f"{len(record)} fields, expected {len(first)}.")
                    yield reader.line_num, record
            yield first, lot_index, depot_index, rows()
    except (csv.Error, UnicodeError) as exc:
        raise InputError(f"{path.name}: could not read CSV ({exc}).") from exc

def outputs(fp: TextIO):
    return csv.writer(fp, lineterminator="\r\n")

def reconcile(master: Path, requests: Path, output: Path, options: Options = Options()) -> Counts:
    """Build reports in a new directory; do not modify input files."""
    master, requests, output = map(Path, (master, requests, output))
    if master.samefile(requests):
        raise InputError("The master and request files must be different.")
    if output.exists() or output.is_symlink():
        raise InputError(f"Output already exists: {output}. Choose a new directory.")
    counts = Counts()
    keys: dict[tuple[str, str], Request] = {}

    with tempfile.TemporaryDirectory(prefix=".lot-history-", dir=output.parent) as tmp:
        scratch = Path(tmp)
        with (scratch / "exceptions.csv").open("w", encoding="utf-8", newline="") as ef:
            exceptions = outputs(ef)
            exceptions.writerow(("source", "line", "issue", "lot", "depot", "details"))
            with source(requests, options.request_lot, options.request_depot, options) as (_, li, di, rows):
                for line, record in rows:
                    counts.request_rows += 1
                    lot, depot = record[li], record[di]
                    key = normalize(lot, depot, options)
                    if key is None:
                        counts.incomplete_requests += 1
                        exceptions.writerow(("requests", line, "incomplete_key", lot, depot, "Blank lot or depot"))
                    elif key in keys:
                        counts.duplicate_requests += 1
                        exceptions.writerow(("requests", line, "duplicate_request", lot, depot,
                                             f"Same key as line {keys[key].row}"))
                    else:
                        keys[key] = Request(line, lot, depot)
            counts.unique_requested_keys = len(keys)
            with (scratch / "matched-history.csv").open("w", encoding="utf-8", newline="") as hf:
                history = outputs(hf)
                with source(master, options.master_lot, options.master_depot, options) as (header, li, di, rows):
                    history.writerow(header)
                    for line, record in rows:
                        counts.master_rows += 1
                        lot, depot = record[li], record[di]
                        key = normalize(lot, depot, options)
                        if key is None:
                            counts.incomplete_master_rows += 1
                            exceptions.writerow(("master", line, "incomplete_key", lot, depot, "Blank lot or depot"))
                        elif key in keys:
                            history.writerow(record)
                            keys[key].matched += 1
                            counts.matched_history_rows += 1
                        else:
                            counts.other_master_rows += 1
            with (scratch / "request-summary.csv").open("w", encoding="utf-8", newline="") as sf:
                summary = outputs(sf)
                summary.writerow(("request_line", "lot", "depot", "history_rows", "status"))
                for request in keys.values():
                    status = "matched" if request.matched else "not_found"
                    summary.writerow((request.row, request.lot, request.depot, request.matched, status))
                    if request.matched:
                        counts.matched_keys += 1
                    else:
                        counts.unmatched_keys += 1
                        exceptions.writerow(("requests", request.row, status, request.lot, request.depot,
                                             "No matching master history row"))
        result = {"counts": asdict(counts), "matching": asdict(options)}
        (scratch / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

        # mkdir reserves the final name without overwriting any existing path.
        try:
            output.mkdir()
        except FileExistsError:
            raise InputError(f"Output already exists: {output}. Choose a new directory.") from None
        try:
            for file in scratch.iterdir():
                file.replace(output / file.name)
        except OSError:
            shutil.rmtree(output)
            raise
    return counts
