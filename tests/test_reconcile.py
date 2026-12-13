from __future__ import annotations

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from lot_history.core import InputError, Options, normalize, reconcile

ROOT = Path(__file__).resolve().parents[1]

def csv_rows(path):
    with path.open(encoding="utf-8", newline="") as fp:
        return list(csv.reader(fp))

class Reports(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.output = self.path / "out"

    def write(self, name, content, encoding="utf-8"):
        dest = self.path / name
        dest.write_text(content, encoding=encoding, newline="")
        return dest

    def test_preserves_every_matching_history_row_and_disjoint_counts(self):
        master = ROOT / "examples/history.csv"
        request = ROOT / "examples/requests.csv"
        before = master.read_bytes(), request.read_bytes()
        result = reconcile(master, request, self.output, Options("Lot No", "Depot", "lot_ref", "depot_code"))
        self.assertEqual((master.read_bytes(), request.read_bytes()), before)
        rows = csv_rows(self.output / "matched-history.csv")
        self.assertEqual(rows, [csv_rows(master)[i] for i in (0, 1, 2, 3, 6)])
        self.assertEqual(rows[2][3], "0")
        self.assertEqual(rows[2], rows[3])
        self.assertEqual(result.request_rows, result.unique_requested_keys + result.duplicate_requests + result.incomplete_requests)
        self.assertEqual(result.master_rows, result.matched_history_rows + result.incomplete_master_rows + result.other_master_rows)
        self.assertEqual(result.unique_requested_keys, result.matched_keys + result.unmatched_keys)
        self.assertEqual(csv_rows(self.output / "request-summary.csv")[1], ["2", "0012", "North", "3", "matched"])
        issues = [r[2] for r in csv_rows(self.output / "exceptions.csv")[1:]]
        self.assertCountEqual(issues, ["duplicate_request", "incomplete_key", "incomplete_key", "not_found"])
        self.assertEqual(json.loads((self.output / "summary.json").read_text())["counts"]["matched_history_rows"], 4)

    def test_csv_quotes_bom_unicode_and_newline_preserved(self):
        master = self.write("master.csv", 'lot,depot,memo\r\n"00,12",हिन्दी,"A ""quote""\r\nnext line"\r\n', "utf-8-sig")
        request = self.write("requests.csv", 'lot,depot\n"00,12",हिन्दी\n')
        self.assertEqual(reconcile(master, request, self.output).matched_history_rows, 1)
        self.assertEqual(csv_rows(self.output / "matched-history.csv")[1], ["00,12","हिन्दी",'A "quote"\r\nnext line'])

    def test_flags_opt_in_and_values_left_unchanged(self):
        master = self.write("master.csv", "lot,depot,qty\n002, NORTH ,0\n2,NORTH,9\n")
        request = self.write("requests.csv", "lot,depot\n002,north\n")
        self.assertEqual(reconcile(master, request, self.output).matched_history_rows, 0)
        result_2 = self.path / "with-flags"
        self.assertEqual(reconcile(master, request, result_2, Options(trim=True, ignore_case=True)).matched_history_rows, 1)
        self.assertEqual(csv_rows(result_2 / "matched-history.csv")[1], ["002", " NORTH ", "0"])

    def test_tuple_keys_do_not_collide_on_separator(self):
        self.assertNotEqual(normalize("AB", "C", Options()), normalize("A", "BC", Options()))
        master = self.write("master.csv", "lot,depot\nAB,C\nA,BC\n")
        request = self.write("requests.csv", "lot,depot\nAB,C\n")
        self.assertEqual(reconcile(master, request, self.output).matched_history_rows, 1)

    def test_header_only_passes(self):
        master = self.write("master.csv", "lot,depot\n")
        request = self.write("requests.csv", "lot,depot\n")
        self.assertEqual(reconcile(master, request, self.output).master_rows, 0)
        self.assertEqual(csv_rows(self.output / "matched-history.csv"), [["lot", "depot"]])

    def test_malformed_master_does_not_publish_partial_results(self):
        master = self.write("master.csv", "lot,depot\n001,N\n002\n")
        request = self.write("requests.csv", "lot,depot\n001,N\n")
        with self.assertRaisesRegex(InputError, "expected 2"):
            reconcile(master, request, self.output)
        self.assertFalse(self.output.exists())
        self.assertEqual(sorted(p.name for p in self.path.iterdir()), ["master.csv", "requests.csv"])

    def test_unclosed_quote_is_rejected(self):
        master = self.write("master.csv", 'lot,depot\n001,"N\n')
        request = self.write("requests.csv", "lot,depot\n001,N\n")
        with self.assertRaisesRegex(InputError, "could not read CSV"):
            reconcile(master, request, self.output)
        self.assertFalse(self.output.exists())

    def test_rejects_duplicate_headers_and_same_mapped_column(self):
        master = self.write("master.csv", "lot,depot,lot\n001,N,001\n")
        request = self.write("requests.csv", "lot,depot\n001,N\n")
        with self.assertRaisesRegex(InputError, "unique"):
            reconcile(master, request, self.output)
        with self.assertRaisesRegex(InputError, "distinct"):
            Options(master_lot="x", master_depot="x")

    def test_no_overwrite_or_symlink(self):
        master = self.write("master.csv", "lot,depot\n001,N\n")
        request = self.write("requests.csv", "lot,depot\n001,N\n")
        self.output.mkdir()
        (self.output / "existing.txt").write_text("do not modify")
        with self.assertRaisesRegex(InputError, "Output already exists"):
            reconcile(master, request, self.output)
        self.assertEqual((self.output / "existing.txt").read_text(), "do not modify")
        with self.assertRaisesRegex(InputError, "must be different"):
            reconcile(master, master, self.path / "another")
        if hasattr(Path, "symlink_to"):
            link = self.path / "dangling-link"
            try:
                link.symlink_to(self.path / "nonexistent", target_is_directory=True)
            except (NotImplementedError, OSError):
                return
            with self.assertRaisesRegex(InputError, "Output already exists"):
                reconcile(master, request, link)

    def test_cli_semicolons_and_rejected_mapping(self):
        master = self.write("master.csv", "Lot;Depot\n001;N\n")
        request = self.write("requests.csv", "lot_ref;depot_ref\n001;N\n")
        command = [sys.executable, "-m", "lot_history", str(master), str(request), "-o", str(self.output),
                   "--master-lot", "Lot", "--master-depot", "Depot", "--delimiter", "semicolon",
                   "--request-lot", "lot_ref"]
        invalid = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("could not find", invalid.stderr)
        self.assertFalse(self.output.exists())
        valid = subprocess.run([*command, "--request-depot", "depot_ref"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertIn("Saved 1 history rows", valid.stdout)
        self.assertEqual(csv_rows(self.output / "matched-history.csv"), [["Lot","Depot"],["001","N"]])

if __name__ == "__main__":
    unittest.main()
