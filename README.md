# Lot History Studio

A local Python tool that filters a master history export by **Lot + Depot**, without dropping repeated history rows. It is for cases where returning only the first match would give an incomplete result.

- One matching key can produce many history rows; they are all kept in their original order.
- Repeated requests are reported once per repeated request and do not multiply the matched history.
- Identifiers stay text: `0012` is not silently turned into `12`. Zero quantities are not removed.
- Column names can differ between the two exports. Whitespace trimming and case-insensitive comparison are optional.
- No accounts, API keys, or runtime package downloads. Uses synthetic files in this repository; never commit actual company exports.

## Quick start

Requires Python 3.10 or newer. From the repository folder, run:

```sh
python -m lot_history examples/history.csv examples/requests.csv -o reports --master-lot "Lot No" --master-depot "Depot" --request-lot "lot_ref" --request-depot "depot_code"
```

The example returns **4 history rows for 2 matched keys**, with **1 requested key not found**. It intentionally contains two identical history rows with quantity `0`; both are retained. If you rerun the example, give it a new output folder.

For exports that both use `lot` and `depot` headers, mappings are not needed:

```sh
python -m lot_history path/to/master.csv path/to/requests.csv -o my-report
```

Run `python -m lot_history --help` for all flags. Use `--trim --ignore-case` only if those differences do not identify distinct lots or depots. The outbound values are always unchanged even when matching is normalized.

If you prefer a file-picker interface and have Tk on your desktop, run `python -m lot_history.desktop`. It uses the same processor and opens a new report folder. The CLI was verified here; a desktop display was unavailable for window testing.

## Reports

| File | What it shows |
| --- | --- |
| `matched-history.csv` | Every matching master row, in source order, with original columns and field values. |
| `request-summary.csv` | One row per unique valid requested key, including number of history rows and matched/not-found status. |
| `exceptions.csv` | Incomplete keys on either input, duplicate requests, and requested keys absent from the master. Line numbers refer to the last source line of the CSV record. |
| `summary.json` | Overall counts and the matching options used. |

The output folder must not exist, and its parent folder must exist. Input files are not modified. Header or record-shape errors prevent report publication. Master rows with valid keys that were not requested are counted but are not flagged as exceptions.

## Input and data handling

- CSV only; no direct `.xlsx` or `.xls` ingestion. Save each sheet as an export first. Header names need to be exact and unique.
- UTF-8 (including UTF-8 BOM) is default. CLI `--encoding` can select another Python-supported encoding; it applies to both files.
- Comma is default. CLI `--delimiter semicolon` and `--delimiter tab` support other common exports (same delimiter for both files). Standard quoted records and embedded line breaks are supported.
- This is a faithful text export, not an Excel sanitizer. Assume exported text may contain formula-like content. If opening untrusted CSV in a spreadsheet, import relevant columns as Text with formulas disabled; this also helps preserve leading zeros.
- The master is streamed, so RAM does not grow with master row count. It grows with the number of unique requested keys. Work happens locally, but treat reports with the same sensitivity as the inputs.

## Verification

```sh
python -m unittest discover -s tests -v
python scripts/benchmark.py --rows 889000
```

The benchmark generates and discards synthetic input automatically. The initial Linux check scanned **889,000** rows and verified all **2,676** matching rows (3 keys), order, identifier formatting, and zero quantities. Scan time was approximately 1–2 seconds in two local Linux runs; disk speed, request size, and output size affect timings. No production data was used.
