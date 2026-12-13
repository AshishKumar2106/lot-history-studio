"""Generate an isolated synthetic CSV, verify exact results, and print timings."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import sys
import tempfile
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lot_history.core import reconcile

def benchmark(n: int) -> dict:
    if n < 0:
        raise ValueError("row count cannot be negative")
    wanted = {0, 2, 5}
    key_limit = min(n, 997)
    reference_counts = {idx: (n - idx + 996) // 997 for idx in wanted if idx < key_limit}
    expected = sum(reference_counts.values())
    with tempfile.TemporaryDirectory(prefix="synthetic-lot-history-") as folder:
        p = Path(folder)
        master, req = p / "history.csv", p / "requests.csv"
        with master.open("w", encoding="utf-8", newline="") as fp:
            w = csv.writer(fp)
            w.writerow(["lot", "depot", "movement", "qty"])
            for i in range(n):
                k = i % 997
                w.writerow([f"{k:05}", "North" if k % 2 == 0 else "South", i, 0 if i % 3 == 0 else 5])
        with req.open("w", encoding="utf-8", newline="") as fp:
            w = csv.writer(fp)
            w.writerow(["lot", "depot"])
            w.writerows([("00000", "North"), ("00002","North"), ("00005","South"), ("00005","South"), ("00997","West")])
        start = perf_counter()
        counts = reconcile(master, req, p / "reports")
        elapsed = perf_counter() - start
        assert counts.master_rows == n
        assert counts.matched_history_rows == expected
        assert counts.matched_keys == len(reference_counts)
        assert counts.duplicate_requests == 1
        assert counts.unmatched_keys == 4 - len(reference_counts)
        with (p / "reports/matched-history.csv").open(encoding="utf-8", newline="") as fp:
            reader = csv.DictReader(fp)
            actual = 0
            previous = -1
            for row in reader:
                i = int(row["movement"])
                assert i > previous and i % 997 in wanted
                assert row["lot"] == f"{i%997:05}" and row["qty"] == ("0" if i % 3 == 0 else "5")
                previous = i
                actual += 1
        assert actual == expected
        return {"master_rows":n,"matched_history_rows":actual,
                "matched_keys":counts.matched_keys,"elapsed_seconds":round(elapsed,3)}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=889000)
    print(json.dumps(benchmark(parser.parse_args().rows), indent=2))
