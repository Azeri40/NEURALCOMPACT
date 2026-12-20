"""BM25 retrieval over the knowledge index, for the local lab's Fizi.

Python port of Ali's ``KnowledgeStore.search`` and ``FiziService`` citation handling (Java research
service, full-stack branch), so the lab needs no Java server. Ranking weights are the same as there.

Build or refresh the index with ``python -m backend.knowledge.search``.
"""

import json
import re
import sqlite3
from contextlib import closing

from backend.lab.catalog import BOOKS, FILES, ROOT, notebook

from . import ingest

DB = ROOT / "runs/knowledge/knowledge.db"

STOP = set(
    "a an and are as at be by can do does for from how i in is it its me of on or please show tell "
    "that the their there these this to use used using was what when where which who why with you "
    "your about explain describe give between into than then they we our my has have did will would "
    "should could fizi briefly short detail details".split()
)
RESULT_WORDS = set(
    "rmse r2 r² accuracy error result results performance nll ks transfer zero shot scratch fom foms "
    "vth ion ioff trained training test held convergence well perform performed accurate accurately "
    "fit fits reach reached obtained got epoch epochs loss mse metric metrics compare comparison "
    "achieved score".split()
)
CODE_WORDS = set(
    "architecture layer layers parameters parameter class code verilog hyperparameter "
    "hyperparameters optimizer activation activations implementation implemented export exporter va "
    "function module lr hidden neurons structure structured built".split()
)
FIGURE_WORDS = set("figure figures image images plot plots screenshot picture".split())
DATA_WORDS = set(
    "dataset datasets data column columns rows range ranges csv measured measurement sweep sweeps "
    "bias grid samples file files units unit".split()
)
# The question's spelling, then the one used in the notebooks.
ALIASES = {"r2": "r²", "rsquared": "r²", "um": "µm", "uc": "µc", "ohm": "ω"}
CITATION = re.compile(r"\s?\[S(\d{1,2})(?:\s*[,–-]\s*S?(\d{1,2}))?\]")


def build(log=print):
    """Index the registered notebooks and datasets. Unchanged files are skipped."""
    files = [p for k in BOOKS for p in (notebook(k), *FILES[k]) if p.is_file()]
    return ingest.index(ROOT, DB, log=log, files=files)


def terms(text):
    words = re.findall(r"[^\W_]\w*", text.lower().replace("–", " ").replace("-", " "))
    kept = [w for w in words if (len(w) > 1 or w.isdigit()) and w not in STOP]
    return list(dict.fromkeys(kept))[:16]


def mentioned(text, devices):
    low = text.lower()
    return {
        key
        for key, d in devices.items()
        if any(
            re.search(rf"(?<![^\W_]){re.escape(w.lower())}(?![^\W_])", low)
            for w in (d["name"], *d["keywords"])
        )
    }


def search(question, focus="", k=4, max_chars=3600):
    """Best passages for a question. ``focus`` (the previous question) only hints at the device."""
    words = terms(question)
    if not words or not DB.is_file():
        return []
    match = " OR ".join(f'"{w}"' for t in words for w in (t, ALIASES.get(t)) if w)
    try:
        with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            devices = json.loads(
                con.execute("SELECT value FROM meta WHERE key = 'devices'").fetchone()[0]
            )
            rows = con.execute(
                "SELECT c.*, -bm25(chunks_fts, 1.0, 0.5, 0.5) AS score FROM chunks_fts "
                "JOIN chunks c ON c.id = chunks_fts.rowid WHERE chunks_fts MATCH ? "
                "ORDER BY score DESC LIMIT 60",
                (match,),
            ).fetchall()
    except (sqlite3.Error, TypeError):  # missing or half-built index: answer without passages
        return []

    wanted = mentioned(question, devices) or mentioned(focus, devices)
    asked = set(words)
    results = bool(asked & RESULT_WORDS)
    code = bool(asked & CODE_WORDS) or "learning rate" in question.lower()
    figure = bool(asked & FIGURE_WORDS)
    weight = {
        "recorded_result": 2.4 if results else 0.9,
        "notebook_text": 0.8 if results and not code else 1.0,
        "code": 1.25 if code else 0.55,
        "dataset": 1.6 if asked & DATA_WORDS else 0.85,
        "figure": 1.0 if figure else 0.3,
    }
    scored = []
    for row in rows:
        kind = row["kind"]
        low = f"{row['section']} {row['title']} {row['text']}".lower()
        hits = sum(t[:5] in low or ALIASES.get(t, "\0") in low for t in words)
        if len(words) > 1 and hits < 2:
            continue  # one common word is not enough evidence
        score = row["score"] * (0.6 + 0.4 * hits / len(words)) * weight.get(kind, 1.0)
        if wanted:
            score *= 1.6 if row["device"] in wanted else 0.45
        section = (row["section"] or "").lower()
        in_section = sum(len(t) > 3 and t[:5] in section for t in words)
        if kind == "notebook_text" or (results and kind == "recorded_result"):
            score *= 1 + 0.35 * min(3, in_section)
        weak = (kind == "code" and not code) or (kind == "figure" and not figure)
        if weak and score < 10:
            continue
        scored.append((score, row))
    scored.sort(key=lambda s: -s[0])

    out, sections, used = [], {}, 0
    for score, row in scored:
        if len(out) >= k or score < scored[0][0] * 0.4:
            break
        key = (row["path"], row["section"])
        sections[key] = sections.get(key, 0) + 1
        text = row["text"] if len(row["text"]) <= 900 else row["text"][:900] + " …"
        if sections[key] > 2 or (out and used + len(text) > max_chars):
            continue
        used += len(text)
        source = {f: row[f] for f in ("path", "title", "section", "locator", "kind", "device")}
        out.append({"ref": f"S{len(out) + 1}", **source, "text": text})
    return out


def with_context(question, hits):
    """The question with its passages, as the model sees it."""
    if not hits:
        return question
    passages = "\n\n".join(
        f"[{h['ref']}] {h['path']} · {h['locator']} · {h['section']} ({h['kind']})\n{h['text']}"
        for h in hits
    )
    return f"<materials>\n{passages}\n</materials>\n\n{question}"


def keep_known_citations(text, count):
    """Remove [S#] references to passages the model was not given."""

    def check(m):
        first, last = int(m[1]), int(m[2] or m[1])
        return m[0] if 1 <= first <= last <= count else ""

    return CITATION.sub(check, text)


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
