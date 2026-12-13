"""Study notes from a transcript, made on this computer without any model.

The notes are the most informative sentences of the transcript, taken
verbatim (never paraphrased), grouped under the time they were said. A
recording must never fail because notes failed.
"""
from __future__ import annotations

import logging
import math

from . import anchor
from .transcribe import sentence_text

log = logging.getLogger(__name__)

CHARS_PER_TOKEN = 3.6          # English ASR prose
CHUNK_TOKENS = 1800
OVERLAP_SENTS = 2


def chunk(t: dict) -> list[dict]:
    """Split into ~CHUNK_TOKENS windows, snapped to sentence boundaries."""
    sents = t.get("sents") or []
    if not sents:
        return []
    budget = CHUNK_TOKENS * CHARS_PER_TOKEN
    out, cur, size = [], [], 0
    for s in sents:
        txt = sentence_text(t, s)
        if cur and size + len(txt) > budget:
            out.append(cur)
            cur = cur[-OVERLAP_SENTS:] if len(cur) > OVERLAP_SENTS else []
            size = sum(len(sentence_text(t, x)) for x in cur)
        cur.append(s)
        size += len(txt)
    if cur:
        out.append(cur)
    return [{"sents": c, "t0": c[0]["t0"], "t1": c[-1]["t1"]} for c in out if c]


class Cancelled(Exception):
    """generate() was asked to stop (the pipeline's archive failed). Not a
    notes failure: nothing is produced and nothing falls back."""


def generate(t: dict, *, progress_cb=None, premapped: dict | None = None,
             stats: dict | None = None, cancel=None) -> dict:
    """The notes for a transcript. The extra arguments are kept so callers do not change."""
    if cancel is not None and cancel.is_set():
        raise Cancelled()
    return extractive(t)


def extractive(t: dict, *, reason: str = "") -> dict:
    """Picks real sentences; never paraphrases."""
    sents = t.get("sents") or []
    if not sents:
        return {"schema": 1, "engine": "extractive", "summary": "",
                "sections": [], "terms": [], "quiz": [], "fallback": reason}
    m = anchor.Matcher(t, window_sizes=(1,))
    scored = []
    for i, s in enumerate(sents):
        toks = anchor.tokenize(m.sentence_text(i))
        if len(toks) < 6:
            continue
        score = sum(m.idf.get(tok, 0.0) for tok in set(toks)) / math.sqrt(len(toks))
        scored.append((score, i))
    scored.sort(reverse=True)
    keep = sorted(i for _, i in scored[:max(6, len(sents) // 6)])

    chunks = chunk(t) or [{"t0": 0, "t1": t.get("duration_ms", 0),
                           "sents": sents}]
    sections = []
    for n, ch in enumerate(chunks):
        lo, hi = ch["sents"][0]["sid"], ch["sents"][-1]["sid"]
        bullets = []
        for i in keep:
            s = sents[i]
            if lo <= s["sid"] <= hi:
                bullets.append({"text": m.sentence_text(i), "cites": [s["sid"]],
                                "t_ms": s["t0"], "tier": "precise",
                                "sid": s["sid"], "score": 1.0,
                                "preview": m.sentence_text(i)[:160]})
        if bullets:
            mins = ch["t0"] // 60000
            sections.append({"heading": f"From {mins}:{ch['t0']//1000%60:02d}",
                             "t0": ch["t0"], "bullets": bullets})
    return {"schema": 1, "engine": "extractive", "summary": "",
            "sections": sections, "terms": [], "quiz": [], "fallback": reason}


# ------------------------------------------------------------------ render
def to_markdown(doc: dict, title: str, recovery_note: str | None = None) -> str:
    """notes.md carries its anchors inline, so they survive an index wipe."""
    def stamp(ms: int) -> str:
        return f"[{ms//60000:02d}:{ms//1000%60:02d}](#t={ms/1000:.1f})"

    out = [f"# {title}", ""]
    if recovery_note:
        out += [f"> {recovery_note}", ""]
    if doc.get("fallback") and not doc.get("sections"):
        out += [f"> No study notes for this recording: {doc['fallback']}.", ""]
    elif doc.get("fallback"):
        out += ["> These are the most important sentences taken verbatim from the "
                "transcript.", ""]
    if doc.get("summary"):
        out += [doc["summary"], ""]
    for sec in doc.get("sections") or []:
        out.append(f"## {sec['heading']}")
        for b in sec["bullets"]:
            mark = "" if b.get("tier") == "precise" else " ~"
            out.append(f"- {b['text']} {stamp(b['t_ms'])}{mark}")
        out.append("")
    if doc.get("terms"):
        out += ["## Key terms", ""]
        for term in doc["terms"]:
            out.append(f"- **{term['term']}** — {term['definition']} {stamp(term['t_ms'])}")
        out.append("")
    if doc.get("quiz"):
        out += ["## Check yourself", ""]
        for i, q in enumerate(doc["quiz"], 1):
            out += [f"{i}. {q['q']}", f"   - {q['a']}"]
        out.append("")
    out += ["---", "", "`~` marks an approximate timestamp: the note summarises a "
            "stretch of the lecture rather than one sentence."]
    return "\n".join(out) + "\n"
