"""Incremental local knowledge index for the CompactAI ``materials`` folder.

Reads every file under ``materials/`` (never writes there) and stores, in one SQLite file:

* ``files``     one row per source file: hash, device, kind, status
* ``chunks``    retrievable text (notebook prose, recorded notebook outputs, code, dataset profiles,
                document pages), with an FTS5 BM25 index ``chunks_fts``
* ``datasets``  structured profiles of numerical datasets (columns, units, groups, ranges)
* ``series``    chart-ready, downsampled curves for each dataset plot and group

Every value stored is read from the files or computed deterministically from them (ranges,
magnitudes, empirical CDFs); nothing is estimated. Files are re-processed only when their content
hash or the parser version changes.

Usage::

    python -m backend.knowledge.ingest [--materials DIR] [--db PATH] [--force]
"""

from __future__ import annotations

import argparse
import csv
import base64
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import sys
import time
import zipfile
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

PARSER_VERSION = 8
MAX_CHUNK = 1400  # characters; ~350 tokens of English prose
MAX_POINTS = 220  # per series
MAX_SCATTER = 900
TEXT_EXT = {".md", ".txt", ".rst", ".tex", ".va", ".vams", ".sp", ".cir", ".net", ".py", ".json", ".yaml", ".yml"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = Path(__file__).with_name("manifest.json")


def default_db() -> Path:
    base = os.environ.get("COMPACTAI_DATA_DIR") or str(Path.home() / "CompactAI" / "data")
    return Path(base) / "knowledge.db"


def default_materials() -> Path:
    return Path(os.environ.get("COMPACTAI_MATERIALS_DIR") or (ROOT / "materials"))


# ----------------------------------------------------------------------------------------------
# schema


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS files(
  path TEXT PRIMARY KEY, sha256 TEXT NOT NULL, size INTEGER NOT NULL, device TEXT, kind TEXT NOT NULL,
  title TEXT, status TEXT NOT NULL, detail TEXT, duplicate_of TEXT, parser INTEGER NOT NULL, indexed_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS chunks(
  id INTEGER PRIMARY KEY, path TEXT NOT NULL, device TEXT, kind TEXT NOT NULL, title TEXT,
  section TEXT, locator TEXT, text TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS chunks_path ON chunks(path);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
  text, section, title, content='chunks', content_rowid='id', tokenize='porter unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
  INSERT INTO chunks_fts(rowid, text, section, title) VALUES (new.id, new.text, new.section, new.title); END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
  INSERT INTO chunks_fts(chunks_fts, rowid, text, section, title) VALUES ('delete', old.id, old.text, old.section, old.title); END;
CREATE TABLE IF NOT EXISTS datasets(
  id TEXT PRIMARY KEY, path TEXT NOT NULL, device TEXT, title TEXT, profile TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notebooks(
  path TEXT PRIMARY KEY, device TEXT, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS figures(
  id TEXT PRIMARY KEY, path TEXT NOT NULL, device TEXT, locator TEXT, section TEXT, caption TEXT,
  source TEXT NOT NULL, file TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS series(
  dataset TEXT NOT NULL, plot TEXT NOT NULL, grp TEXT NOT NULL, data TEXT NOT NULL,
  PRIMARY KEY(dataset, plot, grp));
"""


def connect(db: Path) -> sqlite3.Connection:
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript(SCHEMA)
    return con


# ----------------------------------------------------------------------------------------------
# helpers


@dataclass
class Chunk:
    kind: str
    text: str
    section: str = ""
    locator: str = ""


@dataclass
class Parsed:
    kind: str
    chunks: list[Chunk] = field(default_factory=list)
    datasets: list[dict[str, Any]] = field(default_factory=list)  # {id, title, profile, series:{(plot,grp): data}}
    detail: str = ""
    notebook: dict[str, Any] | None = None  # structure shown in the device workspace
    figures: list[dict[str, Any]] = field(default_factory=list)  # {caption, section, locator, png bytes | materials path}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def split_text(text: str, limit: int = MAX_CHUNK) -> list[str]:
    """Splits on paragraph, then line, boundaries so chunks stay readable."""
    text = text.strip()
    if len(text) <= limit:
        return [text] if text else []
    parts: list[str] = []
    buf = ""
    for para in re.split(r"\n\s*\n", text):
        pieces = [para] if len(para) <= limit else para.split("\n")
        for piece in pieces:
            while len(piece) > limit:  # a single overlong line
                parts.append(piece[:limit])
                piece = piece[limit:]
            if len(buf) + len(piece) + 2 > limit and buf:
                parts.append(buf.strip())
                buf = ""
            buf += piece + ("\n\n" if piece is para else "\n")
    if buf.strip():
        parts.append(buf.strip())
    # A short tail (e.g. the last row of a table) belongs with the chunk before it.
    if len(parts) > 1 and len(parts[-1]) < 240 and len(parts[-2]) + len(parts[-1]) < limit * 1.3:
        tail = parts.pop()
        parts[-1] = parts[-1] + "\n" + tail
    return parts


def fmt(v: float) -> str:
    if v == 0 or not math.isfinite(v):
        return str(v)
    a = abs(v)
    return f"{v:.4g}" if 1e-3 <= a < 1e5 else f"{v:.3e}"


def to_float(s: str) -> float | None:
    try:
        v = float(s)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def downsample(points: list[tuple[float, float]], limit: int) -> list[tuple[float, float]]:
    if len(points) <= limit:
        return points
    step = (len(points) - 1) / (limit - 1)
    return [points[round(i * step)] for i in range(limit)]


def key_of(values: Iterable[Any]) -> str:
    return ", ".join(str(v) for v in values)


def num_label(v: str) -> str:
    f = to_float(v)
    return fmt(f) if f is not None else v


# ----------------------------------------------------------------------------------------------
# notebooks


EPOCH_LINE = re.compile(r"^\[(?P<label>[^\]]{1,60})\]\s*Epoch\s*\[\s*(?P<ep>\d+)\s*/\s*(?P<total>\d+)\s*\](?P<rest>.*)$")
METRIC = re.compile(r"(?P<name>[A-Za-z][\w .²/^-]{0,40}?)\s*[:=]\s*(?P<val>[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*(?P<unit>[A-Za-zµ/^0-9]{1,12})?")


def parse_training(lines: list[tuple[str, str, str]]) -> list[dict[str, Any]]:
    """Epoch log lines printed by a notebook ("[Base W=5nm] Epoch [ 50/220] (3.4s) | Train MSE: 0.021 | R²: 0.69")."""
    runs: dict[str, dict[str, Any]] = {}
    for locator, section, line in lines:
        m = EPOCH_LINE.match(line.strip())
        if not m:
            continue
        metrics: dict[str, float] = {}
        units: dict[str, str] = {}
        for part in m.group("rest").split("|"):
            part = re.sub(r"^\s*\(\s*[\d.]+s\)\s*", "", part).strip()
            if not part:
                continue
            base = None
            for mm in METRIC.finditer(part):
                name = mm.group("name").strip()
                if base is None:
                    base = name
                elif name in ("R²", "R2"):
                    name = f"{base} R²"
                metrics[name] = float(mm.group("val"))
                if mm.group("unit") and name == base:
                    units[name] = mm.group("unit")
        if not metrics:
            continue
        run = runs.setdefault(m.group("label"), {"label": m.group("label"), "locator": locator, "section": section,
                                                 "total_epochs": int(m.group("total")), "points": [], "units": {}})
        run["units"].update(units)
        ep = int(m.group("ep"))
        if not any(p["epoch"] == ep for p in run["points"]):  # notebooks sometimes print the same line twice
            run["points"].append({"epoch": ep, **metrics})
    return list(runs.values())


def figure_caption(src: str, section: str) -> str:
    titles = re.findall(r"(?:set_title|suptitle)\(\s*f?[\"']([^\"']{3,160})", src)
    clean = []
    for t in titles:
        if "{" in t:  # an f-string template: its numbers are only known when the notebook runs
            continue
        t = re.sub(r"\s{2,}", " ", t.replace("\\n", " ").replace("|", " ")).strip(" :=,")
        if t and t not in clean:
            clean.append(t)
    return " · ".join(clean[:3]) or section


def parse_notebook(path: Path, title: str) -> Parsed:
    nb = json.loads(path.read_text(encoding="utf-8"))
    out = Parsed("notebook")
    heading = title
    sections: list[dict[str, Any]] = []
    outputs: list[dict[str, Any]] = []
    log_lines: list[tuple[str, str, str]] = []
    for idx, cell in enumerate(nb.get("cells", [])):
        src = "".join(cell.get("source", []))
        ctype = cell.get("cell_type")
        loc = f"cell {idx + 1}"
        if ctype == "markdown":
            m = re.search(r"^#{1,4}\s+(.+)$", src, re.M)
            if m:
                heading = re.sub(r"[`*]", "", m.group(1)).strip()[:160]
            for part in split_text(src):
                out.chunks.append(Chunk("notebook_text", part, heading, loc))
            if src.strip():
                sections.append({"heading": heading, "locator": loc, "markdown": src.strip()})
        elif ctype == "code":
            if src.strip() and (re.search(r"^\s*(class|def)\s", src, re.M) or re.search(r"^[A-Z_]{3,}\s*=", src, re.M)):
                # Keep definitions and configuration constants; skip pure plotting cells.
                if not re.fullmatch(r"(?s)\s*(import .*|plt\..*)", src):
                    for part in split_text(src, MAX_CHUNK):
                        out.chunks.append(Chunk("code", part, heading, loc))
            texts = []
            for o in cell.get("outputs", []):
                png = o.get("data", {}).get("image/png")
                if png:
                    data = base64.b64decode("".join(png) if isinstance(png, list) else png)
                    out.figures.append({"caption": figure_caption(src, heading), "section": heading, "locator": loc + " output",
                                        "png": data})
                t = "".join(o.get("text", [])) if "text" in o else "".join(o.get("data", {}).get("text/plain", []))
                t = re.sub(r"<Figure size [^>]+>", "", t).strip()
                if t:
                    texts.append(t)
            if texts:
                joined = "\n".join(texts)
                outputs.append({"heading": heading, "locator": loc + " output", "text": joined[:20000]})
                log_lines += [(loc + " output", heading, line) for line in joined.splitlines()]
                for part in split_text("\n".join(texts)):
                    out.chunks.append(Chunk("recorded_result", part, heading, loc + " output"))
    out.detail = f"{len(nb.get('cells', []))} cells, {len(out.figures)} figures"
    intro = next((x["markdown"] for x in sections), "")
    params = sorted({int(n.replace(",", "")) for n in re.findall(r"(\d{1,3}(?:,\d{3})+|\d{3,7})[- ]parameters?\b", intro + "\n".join(x["markdown"] for x in sections))})
    out.notebook = {"title": title, "intro": intro, "sections": sections, "outputs": outputs,
                    "training": parse_training(log_lines), "parameter_counts": params}
    return out


# ----------------------------------------------------------------------------------------------
# CSV datasets


def read_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    if not rows:
        return [], []
    header = [h.strip() for h in rows[0]]
    return header, [r for r in rows[1:] if len(r) == len(header)]


def column_profile(header: list[str], rows: list[list[str]], units: dict[str, Any]) -> list[dict[str, Any]]:
    cols = []
    for j, name in enumerate(header):
        vals = [r[j] for r in rows]
        nums = [to_float(v) for v in vals]
        numeric = all(v is not None for v in nums) and bool(nums)
        distinct = list(OrderedDict.fromkeys(vals))
        c: dict[str, Any] = {"name": name, "unit": units.get(name), "numeric": numeric, "distinct": len(distinct)}
        if numeric:
            fs = [v for v in nums if v is not None]
            c["min"], c["max"] = min(fs), max(fs)
        if len(distinct) <= 24:
            c["values"] = distinct
        cols.append(c)
    return cols


def plot_series(spec: dict[str, Any], header: list[str], rows: list[list[str]]) -> list[dict[str, Any]]:
    idx = {h: i for i, h in enumerate(header)}
    flt = spec.get("filter") or {}
    def match(cell: str, want: str) -> bool:
        if cell == want:
            return True
        a, b = to_float(cell), to_float(want)
        return a is not None and b is not None and a == b

    sel = [r for r in rows if all(match(r[idx[k]], str(v)) for k, v in flt.items() if k in idx)]
    transform = spec.get("transform")
    by = spec.get("series_by")
    groups: dict[str, list[list[str]]] = OrderedDict()
    for r in sel:
        groups.setdefault(r[idx[by]] if by in idx else "", []).append(r)
    out = []
    for label, rs in groups.items():
        if transform == "ecdf":
            xs = sorted(v for v in (to_float(r[idx[spec["x"]]]) for r in rs) if v is not None)
            n = len(xs)
            pts = [(x, (i + 1) / n) for i, x in enumerate(xs)]
        elif transform == "magnitude":
            xi, xq = (idx[c] for c in spec["x"])
            yi, yq = (idx[c] for c in spec["y"])
            pts = []
            for r in rs:
                a, b, c, d = (to_float(r[k]) for k in (xi, xq, yi, yq))
                if None not in (a, b, c, d):
                    pts.append((math.hypot(a, b), math.hypot(c, d)))  # type: ignore[arg-type]
        else:
            xi, yi = idx[spec["x"]], idx[spec["y"]]
            pts = []
            for r in rs:
                x, y = to_float(r[xi]), to_float(r[yi])
                if x is None or y is None:
                    continue
                if spec.get("abs_y"):
                    y = abs(y)
                if spec.get("log_y") and y <= 0:
                    continue
                pts.append((x, y))
            if spec.get("sort_x", True):
                pts.sort()
        limit = MAX_SCATTER if spec.get("scatter") else MAX_POINTS
        if spec.get("scatter"):
            pts.sort()
        pts = downsample(pts, limit)
        name = f"{by} = {num_label(label)}" if by in idx else (spec.get("title") or "")
        out.append({"name": name, "n": len(rs), "points": [[round(x, 12), float(f"{y:.6g}")] for x, y in pts]})
    return out


def parse_csv(path: Path, rel: str, entry: dict[str, Any]) -> Parsed:
    header, rows = read_csv(path)
    out = Parsed("dataset")
    if not header:
        out.detail = "empty"
        return out
    units = entry.get("units") or {}
    cols = column_profile(header, rows, units)
    group_by = [g for g in entry.get("group_by", []) if g in header]
    gi = [header.index(g) for g in group_by]
    groups: dict[str, list[list[str]]] = OrderedDict()
    for r in rows:
        groups.setdefault(key_of(num_label(r[i]) for i in gi) if gi else "all", []).append(r)
    group_profiles = []
    for gkey, rs in groups.items():
        ranges = {}
        for j, name in enumerate(header):
            if j in gi:
                continue
            fs = [v for v in (to_float(r[j]) for r in rs) if v is not None]
            if fs and len(fs) == len(rs):
                ranges[name] = [min(fs), max(fs)]
        group_profiles.append({"key": gkey, "rows": len(rs), "ranges": ranges})
    ds_id = re.sub(r"[^a-z0-9]+", "_", Path(rel).stem.lower()).strip("_")
    profile = {
        "id": ds_id, "file": rel, "title": entry.get("title") or Path(rel).stem, "device": entry.get("device"),
        "rows": len(rows), "columns": cols, "group_by": group_by, "groups": group_profiles,
        "notes": entry.get("notes"),
        "analysis": analysis_title(rel),
        "plots": [{k: p[k] for k in ("id", "title", "x", "y", "log_y", "scatter", "transform", "series_by") if k in p} for p in entry.get("plots", [])],
    }
    series: dict[tuple[str, str], Any] = {}
    for spec in entry.get("plots", []):
        for gkey, rs in groups.items():
            series[(spec["id"], gkey)] = plot_series(spec, header, rs)
    out.datasets.append({"id": ds_id, "title": profile["title"], "profile": profile, "series": series})

    # Text profile for retrieval: what is in the file, with units, per group.
    def unit(c: str) -> str:
        u = units.get(c)
        return f" [{u}]" if u else ""

    lines = [f"Dataset {rel} ({profile['title']}): {len(rows)} rows, columns " + ", ".join(f"{c['name']}{unit(c['name'])}" for c in cols) + "."]
    if entry.get("notes"):
        lines.append(entry["notes"])
    for c in cols:
        if c["numeric"]:
            lines.append(f"{c['name']}{unit(c['name'])}: {fmt(c['min'])} to {fmt(c['max'])}" + (f" ({c['distinct']} distinct values)" if c["distinct"] <= 24 else ""))
        elif "values" in c:
            lines.append(f"{c['name']}: " + ", ".join(c["values"]))
    if group_by:
        lines.append(f"Groups by {', '.join(group_by)}: {len(groups)}.")
    head = "\n".join(lines)
    out.chunks.extend(Chunk("dataset", p, "Dataset profile", "columns") for p in split_text(head))
    if group_by:
        glines = []
        for g in group_profiles:
            rng = "; ".join(f"{k}{unit(k)} {fmt(a)}..{fmt(b)}" for k, (a, b) in g["ranges"].items() if k not in ("trial", "sample_idx", "device_id"))
            glines.append(f"{', '.join(group_by)} = {g['key']}: {g['rows']} rows; {rng}")
        for p in split_text("\n".join(glines)):
            out.chunks.append(Chunk("dataset", f"Dataset {rel} groups:\n{p}", "Dataset groups", "groups"))
    out.detail = f"{len(rows)} rows, {len(groups)} groups"
    return out


# ----------------------------------------------------------------------------------------------
# NumPy archives (.npz, or .npz inside .zip)


def parse_npz(path: Path, rel: str, entry: dict[str, Any]) -> Parsed:
    import numpy as np

    out = Parsed("dataset")
    arrays: dict[str, Any] = {}
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if name.endswith(".npy") and z.getinfo(name).file_size < 64 * 1024 * 1024:
                with z.open(name) as f:
                    arrays[name[:-4]] = np.load(io.BytesIO(f.read()), allow_pickle=False)
            elif name.endswith(".npz"):
                with z.open(name) as f:
                    with np.load(io.BytesIO(f.read()), allow_pickle=False) as inner:
                        arrays.update({k: inner[k] for k in inner.files})
    desc = []
    for k, a in arrays.items():
        if a.size == 1:
            desc.append(f"{k} = {fmt(float(a.reshape(-1)[0]))}" if a.dtype.kind in "fiu" else f"{k} = {a.reshape(-1)[0]!r}")
        else:
            desc.append(f"{k}: shape {tuple(a.shape)}, {a.dtype}")
    ds_id = re.sub(r"[^a-z0-9]+", "_", Path(rel).name.lower().replace(".npz.zip", "").replace(".zip", "")).strip("_")
    profile = {"id": ds_id, "file": rel, "title": entry.get("title") or rel, "device": entry.get("device"),
               "arrays": {k: {"shape": list(a.shape), "dtype": str(a.dtype), **({"value": float(a.reshape(-1)[0])} if a.size == 1 and a.dtype.kind in "fiu" else {})} for k, a in arrays.items()},
               "plots": []}
    out.datasets.append({"id": ds_id, "title": profile["title"], "profile": profile, "series": {}})
    text = f"NumPy archive {rel} ({profile['title']}): " + "; ".join(desc) + "."
    out.chunks.append(Chunk("dataset", text, "Dataset profile", "arrays"))
    out.detail = f"{len(arrays)} arrays"
    return out


# ----------------------------------------------------------------------------------------------
# documents


def parse_pdf(path: Path) -> Parsed:
    from pypdf import PdfReader

    out = Parsed("document")
    reader = PdfReader(str(path))
    for i, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        for part in split_text(text):
            out.chunks.append(Chunk("document", part, f"page {i + 1}", f"page {i + 1}"))
    out.detail = f"{len(reader.pages)} pages"
    if not out.chunks:
        out.detail += ", no extractable text"
    return out


def parse_text(path: Path) -> Parsed:
    out = Parsed("document")
    text = path.read_text(encoding="utf-8", errors="replace")
    heading = ""
    for block in re.split(r"(?m)^(?=#{1,3}\s)", text):
        m = re.match(r"#{1,3}\s+(.+)", block)
        if m:
            heading = m.group(1).strip()[:160]
        for part in split_text(block):
            out.chunks.append(Chunk("document", part, heading, heading))
    return out


# ----------------------------------------------------------------------------------------------
# indexing


def classify(rel: str, manifest: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    entry = manifest["files"].get(rel) or manifest["files"].get(Path(rel).name) or {}
    device = entry.get("device")
    if not device:
        low = rel.lower()
        for dev_id, d in manifest["devices"].items():
            if any(k in low for k in d["keywords"]):
                device = dev_id
                break
    return device, entry


def parse(path: Path, rel: str, entry: dict[str, Any], title: str) -> Parsed:
    ext = path.suffix.lower()
    name = path.name.lower()
    if ext == ".ipynb":
        return parse_notebook(path, title)
    if ext == ".csv":
        return parse_csv(path, rel, entry)
    if name.endswith(".npz") or (ext == ".zip" and ".npz" in name):
        return parse_npz(path, rel, entry) if ext == ".zip" else _npz_plain(path, rel, entry)
    if ext == ".pdf":
        return parse_pdf(path)
    if ext in TEXT_EXT:
        return parse_text(path)
    if ext in IMAGE_EXT:
        p = Parsed("figure", detail="image; no text extracted")
        p.chunks.append(Chunk("figure", f"Figure image {rel}: {title}. The image itself is not text-searchable.", title, "image"))
        p.figures.append({"caption": title, "section": title, "locator": "image"})
        return p
    return Parsed("other", detail="unsupported format; not indexed")


def _npz_plain(path: Path, rel: str, entry: dict[str, Any]) -> Parsed:
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        z = Path(d) / "a.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.write(path, path.name)
        return parse_npz(z, rel, entry)


def index(materials: Path, db: Path, force: bool = False, log=print, files: Iterable[Path] | None = None) -> dict[str, Any]:
    """Index every file under ``materials``, or only ``files`` (paths inside it) when given."""
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    con = connect(db)
    started = time.time()
    stats = {"scanned": 0, "indexed": 0, "unchanged": 0, "removed": 0, "failed": 0, "duplicates": 0}
    known = {r[0]: (r[1], r[2]) for r in con.execute("SELECT path, sha256, parser FROM files WHERE status != 'failed'")}
    known_all = {r[0] for r in con.execute("SELECT path FROM files")}
    seen: set[str] = set()
    by_hash: dict[str, str] = {}
    # Browser-style copies ("name (1).ext") sort after their original, so the original is indexed.
    files = sorted((p for p in (materials.rglob("*") if files is None else files) if p.is_file() and not p.name.startswith((".", "~$"))),
                   key=lambda p: (bool(re.search(r" \(\d+\)\.[^.]+$", p.name)), str(p).lower()))
    for path in files:
        rel = path.relative_to(materials).as_posix()
        seen.add(rel)
        stats["scanned"] += 1
        digest = sha256(path)
        dup = by_hash.get(digest)
        by_hash.setdefault(digest, rel)
        if not force and rel in known and known[rel] == (digest, PARSER_VERSION):
            stats["unchanged"] += 1
            continue
        device, entry = classify(rel, manifest)
        title = entry.get("title") or path.stem
        with con:
            _drop(con, rel)
            if dup:
                con.execute("INSERT INTO files VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (rel, digest, path.stat().st_size, device, "duplicate", title, "duplicate", f"identical to {dup}", dup, PARSER_VERSION, time.time()))
                stats["duplicates"] += 1
                log(f"  = {rel}  (identical to {dup})")
                continue
            try:
                parsed = parse(path, rel, entry, title)
                status = "indexed" if parsed.chunks or parsed.datasets else "skipped"
            except Exception as e:  # keep going; record the reason
                parsed, status = Parsed("error", detail=f"{type(e).__name__}: {e}"[:300]), "failed"
                stats["failed"] += 1
            con.execute("INSERT INTO files VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (rel, digest, path.stat().st_size, device, parsed.kind, title, status, parsed.detail, None, PARSER_VERSION, time.time()))
            for c in parsed.chunks:
                con.execute("INSERT INTO chunks(path, device, kind, title, section, locator, text) VALUES (?,?,?,?,?,?,?)",
                            (rel, device, c.kind, title, c.section, c.locator, c.text))
            if parsed.notebook is not None:
                con.execute("INSERT OR REPLACE INTO notebooks VALUES (?,?,?)", (rel, device, json.dumps(parsed.notebook)))
            for fig in parsed.figures:
                if "png" in fig:
                    fid = hashlib.sha1(fig["png"]).hexdigest()[:20]
                    target = figures_dir(db) / f"{fid}.png"
                    if not target.exists():
                        target.write_bytes(fig["png"])
                    source, file = "notebook", target.name
                else:
                    fid, source, file = hashlib.sha1(rel.encode()).hexdigest()[:20], "materials", rel
                con.execute("INSERT OR REPLACE INTO figures VALUES (?,?,?,?,?,?,?,?)",
                            (fid, rel, device, fig.get("locator"), fig.get("section"), fig.get("caption"), source, file))
            for ds in parsed.datasets:
                con.execute("INSERT OR REPLACE INTO datasets VALUES (?,?,?,?,?)", (ds["id"], rel, device, ds["title"], json.dumps(ds["profile"])))
                for (plot, grp), data in ds["series"].items():
                    con.execute("INSERT OR REPLACE INTO series VALUES (?,?,?,?)", (ds["id"], plot, grp, json.dumps(data, separators=(",", ":"))))
            if status != "failed":
                stats["indexed"] += 1
            log(f"  + {rel}  [{device or '-'}] {parsed.kind}: {parsed.detail} ({len(parsed.chunks)} chunks){'  FAILED' if status == 'failed' else ''}")
    for rel in known_all - seen:
        with con:
            _drop(con, rel)
        stats["removed"] += 1
        log(f"  - {rel}  (removed)")
    with con:
        con.execute("INSERT OR REPLACE INTO meta VALUES ('materials_dir', ?)", (str(materials),))
        con.execute("INSERT OR REPLACE INTO meta VALUES ('indexed_at', ?)", (str(time.time()),))
        con.execute("INSERT OR REPLACE INTO meta VALUES ('parser_version', ?)", (str(PARSER_VERSION),))
        con.execute("INSERT OR REPLACE INTO meta VALUES ('devices', ?)", (json.dumps(manifest["devices"]),))
        con.execute("INSERT INTO chunks_fts(chunks_fts) VALUES ('optimize')")
    stats["chunks"] = con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    stats["seconds"] = round(time.time() - started, 2)
    con.close()
    return stats


def analysis_title(rel: str) -> str | None:
    from . import analysis  # local import: analysis imports this module

    stem = re.sub(r"[^a-z0-9]+", "_", Path(rel).stem.lower()).strip("_")
    entry = analysis.ANALYSES.get(stem)
    return entry[0] if entry else None


def figures_dir(db: Path) -> Path:
    d = db.parent / "knowledge_figures"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _drop(con: sqlite3.Connection, rel: str) -> None:
    con.execute("DELETE FROM chunks WHERE path = ?", (rel,))
    con.execute("DELETE FROM notebooks WHERE path = ?", (rel,))
    con.execute("DELETE FROM figures WHERE path = ?", (rel,))
    for (ds,) in con.execute("SELECT id FROM datasets WHERE path = ?", (rel,)).fetchall():
        con.execute("DELETE FROM series WHERE dataset = ?", (ds,))
    con.execute("DELETE FROM datasets WHERE path = ?", (rel,))
    con.execute("DELETE FROM files WHERE path = ?", (rel,))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Index the CompactAI materials folder for Fizi.")
    ap.add_argument("--materials", type=Path, default=default_materials())
    ap.add_argument("--db", type=Path, default=default_db())
    ap.add_argument("--force", action="store_true", help="re-process every file")
    args = ap.parse_args(argv)
    if not args.materials.is_dir():
        print(f"materials folder not found: {args.materials}", file=sys.stderr)
        return 2
    print(f"Indexing {args.materials} -> {args.db}")
    stats = index(args.materials, args.db, args.force)
    print(json.dumps(stats))
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
