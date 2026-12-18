"""Trusted notebook and input registry. All paths originate here."""

import csv
import hashlib
import io
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "runs/notebooks"
BOOKS = {
    "gaa": ("PiMLP_GAA", "04", "lg_nm r_nw_nm tox_nm"),
    "mosfet_45nm": ("IV_curve_train_v3_45nmIV_transfer_Opt", "07", "instance"),
    "tft": ("PiMLP_TFT", "03", "die L_um sweep_type"),
    "reram": ("PiRNN_final", "01", "W"),
    "feram": ("PiGRU_FeRAM", "02", "freq_Hz"),
    "mtj": ("MTJ_NeuralODE_NormFlow", "05", "D_nm I_ratio"),
    "gan_rf": ("GaN_RF_TCN_FNO", "06", "pa_device split"),
}
FILES = {
    k: sorted(p for p in (ROOT / "datasets" / k).glob("*.csv") if "_temp_" not in p.name)
    for k in BOOKS
}
TEXT = {"instance", "node", "corner", "die", "sweep_type", "pa_device", "split"}


def notebook(key):
    return ROOT / (BOOKS[key][0] + ".ipynb")


def columns(path):
    with path.open() as f:
        return next(csv.reader(f))


def parse(data):
    lines = data.lstrip("\ufeff").strip().splitlines()
    if not lines:
        raise ValueError("Empty file.")
    delim = next((d for d in (",", "\t", ";") if d in lines[0]), None)
    rows = csv.reader(lines, delimiter=delim) if delim else (s.split() for s in lines)
    header = [s.strip() for s in next(rows)]
    for key, paths in FILES.items():
        for path in paths:
            fields = columns(path)
            if sorted(fields) == sorted(header):
                return key, path, header, rows
    raise ValueError(
        "Unrecognized columns. Download a template CSV and keep its header, units and device groups."
    )


def normalize(data):
    key, path, header, rows = parse(data)
    group = BOOKS[key][2].split()
    if "trial" in header:
        group.append("T_K")

    def identity(row):
        return tuple(row[k] if k in TEXT else float(row[k]) for k in group)

    with path.open() as f:
        required = {identity(row) for row in csv.DictReader(f)}
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    found = set()
    count = 0
    for n, values in enumerate(rows, 2):
        if not values:
            continue
        if len(values) != len(header) or n > 200002:
            raise ValueError(f"Invalid row width or row limit exceeded at line {n}.")
        row = dict(zip(header, map(str.strip, values)))
        for name, val in row.items():
            try:
                ok = (
                    re.fullmatch(r"[a-zA-Z0-9_.+-]{1,64}", val)
                    if name in TEXT
                    else math.isfinite(float(val))
                )
            except ValueError:
                ok = False
            if not ok:
                raise ValueError(f"Invalid {name} on line {n}.")
        found.add(identity(row))
        writer.writerow(row.values())
        count += 1
    if required - found:
        raise ValueError(
            f"{key} needs the notebook sweep groups ({', '.join(group)}). Missing {sorted(required - found)[:4]}."
        )
    if key == "gan_rf" and found != required:
        raise ValueError("Unknown RF device or split.")
    return key, path.name, out.getvalue().encode(), count


def prepare(folder, key, uploads):
    inputs = []
    for src in FILES[key]:
        target = folder / src.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        data, rows = uploads[src.name] if src.name in uploads else (src.read_bytes(), None)
        target.write_bytes(data)
        inputs.append(
            {
                "name": src.name,
                "source": "upload" if rows else "project",
                "rows": rows or len(data.splitlines()) - 1,
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    book = notebook(key)
    (folder / book.name).write_bytes(book.read_bytes())
    return {
        "device": key,
        "inputs": inputs,
        "notebook": book.name,
        "sha256": hashlib.sha256(book.read_bytes()).hexdigest(),
    }
