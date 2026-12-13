"""Optional local Tk desktop application sharing the CLI's processing engine."""
from __future__ import annotations

from pathlib import Path
from queue import Empty, Queue
from threading import Thread

from .core import Counts, InputError, Options, reconcile

def launch() -> int:
    try:
        import tkinter as tk
        from tkinter import filedialog, ttk
    except ImportError:
        print("Tk is not installed. Use the terminal command: python -m lot_history --help")
        return 2

    try:
        root = tk.Tk()
    except tk.TclError:
        print("A desktop display is not available. Use: python -m lot_history --help")
        return 2

    root.title("Lot History Studio")
    root.minsize(650, 480)
    root.geometry("760x555")
    root.columnconfigure(0, weight=1)
    ui = ttk.Frame(root, padding=20)
    ui.grid(row=0, column=0, sticky="nsew")
    ui.columnconfigure(1, weight=1)
    ttk.Label(ui, text="Lot History Studio", font=("TkDefaultFont", 21, "bold")).grid(
        row=0, column=0, columnspan=3, sticky="w")
    ttk.Label(ui, text="Match Lot + Depot and keep every matching master history row.").grid(
        row=1, column=0, columnspan=3, sticky="w", pady=(2, 15))

    paths = {}
    for row, label, key in ((2, "Master CSV", "master"), (3, "Request CSV", "requests"),
                            (4, "New report folder", "output")):
        value = paths[key] = tk.StringVar()
        ttk.Label(ui, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10), pady=3)
        ttk.Entry(ui, textvariable=value).grid(row=row, column=1, sticky="ew", pady=3)
        def browse(k=key, target=value):
            if k == "output":
                folder = filedialog.askdirectory()
                if folder:
                    target.set(str(Path(folder) / "lot-history-reports"))
            else:
                file = filedialog.askopenfilename(filetypes=[("CSV exports", "*.csv"), ("All files", "*")])
                if file:
                    target.set(file)
        ttk.Button(ui, text="Browse…", command=browse).grid(row=row, column=2, padx=(8, 0), pady=3)

    mappings = ttk.LabelFrame(ui, text="Column names, exactly as in each CSV header", padding=10)
    mappings.grid(row=5, column=0, columnspan=3, sticky="ew", pady=10)
    mappings.columnconfigure(1, weight=1)
    mappings.columnconfigure(3, weight=1)
    fields = {}
    for row, (side, side_label) in enumerate((("master", "Master"), ("request", "Request"))):
        for i, (key, label) in enumerate((("lot", "lot"), ("depot", "depot"))):
            value = fields[f"{side}_{key}"] = tk.StringVar(value=key)
            ttk.Label(mappings, text=f"{side_label} {label}").grid(row=row, column=2*i, sticky="w", padx=(0, 7), pady=3)
            ttk.Entry(mappings, textvariable=value).grid(row=row, column=2*i+1, sticky="ew", padx=(0, 8), pady=3)

    settings = ttk.Frame(ui)
    settings.grid(row=6, column=0, columnspan=3, sticky="w", pady=(0, 5))
    trim, ignore_case, delimiter = tk.BooleanVar(), tk.BooleanVar(), tk.StringVar(value="Comma")
    ttk.Checkbutton(settings, variable=trim, text="Trim key whitespace").pack(side="left", padx=(0, 12))
    ttk.Checkbutton(settings, variable=ignore_case, text="Ignore key case").pack(side="left", padx=(0, 12))
    ttk.Label(settings, text="Delimiter").pack(side="left", padx=(0, 5))
    ttk.Combobox(settings, width=12, state="readonly", textvariable=delimiter,
                 values=("Comma", "Semicolon", "Tab")).pack(side="left")
    ttk.Label(ui, text="Files stay on this computer. Desktop input: UTF-8 CSV.").grid(
        row=7, column=0, columnspan=3, sticky="w")
    status = tk.StringVar(value="Choose both CSV files and a new report folder.")
    ttk.Label(ui, textvariable=status, wraplength=670).grid(row=9, column=0, columnspan=3, sticky="w", pady=(10, 0))
    result: Queue[Counts | Exception] = Queue()

    def work(master, requests, output, options):
        try:
            result.put(reconcile(master, requests, output, options))
        except Exception as exc:
            result.put(exc)

    def poll(output):
        try:
            finished = result.get_nowait()
        except Empty:
            root.after(80, poll, output)
            return
        run.state(["!disabled"])
        if isinstance(finished, Exception):
            status.set(f"Could not build reports: {finished}")
        else:
            status.set(f"Saved {finished.matched_history_rows:,} history rows. "
                       f"{finished.unmatched_keys:,} unmatched key(s). Reports: {output}")

    def click():
        values = {key: var.get() for key, var in paths.items()}
        if any(not v.strip() for v in values.values()):
            status.set("Choose both CSV files and a new report folder.")
            return
        options = {key: var.get() for key, var in fields.items()}
        try:
            spec = Options(**options, trim=trim.get(), ignore_case=ignore_case.get(),
                           delimiter={"Comma": ",", "Semicolon": ";", "Tab": "\t"}[delimiter.get()])
        except InputError as exc:
            status.set(str(exc))
            return
        output = Path(values["output"])
        run.state(["disabled"])
        status.set("Reading CSV exports…")
        Thread(target=work, args=(Path(values["master"]), Path(values["requests"]), output, spec),
               daemon=False).start()
        root.after(80, poll, output)

    run = ttk.Button(ui, text="Build reports", command=click)
    run.grid(row=8, column=0, columnspan=3, sticky="w", pady=(12, 0))
    root.mainloop()
    return 0

if __name__ == "__main__":
    raise SystemExit(launch())
