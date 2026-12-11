"""Local spaCy keyword extraction for the MeTTaClaw ECAN keyword space.

This module deliberately performs no embedding or LLM calls. It is imported by
PeTTa as a Python extension and called through ``py-call`` from
``src/ecan_space.metta``.

Trace stages:

* ``ecan.extract.input``  -- the restored request text and extractor config.
* ``ecan.extract.output`` -- the rows returned to MeTTa.

Both traces are emitted only when ``METTACLAW_TRACE_MEMORY=1``.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
import uuid
from datetime import datetime
from functools import lru_cache

MODEL_NAME = os.environ.get("ECAN_SPACY_MODEL", "en_core_web_sm")
CONFIG_VERSION = os.environ.get("ECAN_KEYWORD_CONFIG_VERSION", "ecan-keywords-v2")

# UUID v5 namespace keeps request IDs stable across processes without a counter.
REQUEST_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")


def _clean(text):
    """Undo the escaping applied by MeTTa's ``string-safe`` helper."""
    return (
        str(text)
        .replace("_quote_", '"')
        .replace("_apostrophe_", "'")
        .replace("_newline_", "\n")
    )


def _trace(stage, value):
    """Emit a diagnostic only when explicitly enabled; never transform value."""
    if os.environ.get("METTACLAW_TRACE_MEMORY") == "1":
        print(
            "[MEMORY_TRACE] "
            + json.dumps(
                {
                    "time": datetime.now()
                    .astimezone()
                    .isoformat(timespec="milliseconds"),
                    "stage": stage,
                    "value": value,
                },
                ensure_ascii=False,
                default=repr,
            ),
            flush=True,
        )
    return 0


@lru_cache(maxsize=1)
def _nlp():
    """Load the pinned local spaCy model once per process."""
    import spacy

    return spacy.load(MODEL_NAME)


def stable_request_id(session, turn, timestamp, text):
    """Return a deterministic request ID for one conversation request."""
    cleaned = _clean(text)
    key = "|".join(str(x) for x in (session, turn, timestamp, cleaned))
    return "req_" + uuid.uuid5(REQUEST_NAMESPACE, key).hex


def _normalize(raw, nlp):
    """Normalize a candidate phrase to a stable canonical concept label."""
    text = unicodedata.normalize("NFKC", raw).strip().lower()
    text = re.sub(r"\s+", " ", text)
    if not text:
        return ""
    doc = nlp(text)
    parts = []
    for token in doc:
        if token.is_space or token.is_punct or token.is_stop:
            continue
        lemma = token.lemma_.lower().strip()
        if lemma and lemma != "-pron-":
            parts.append(lemma)
    return " ".join(parts).strip()


def extract(text):
    """Extract stable keyword rows from ``text``.

    Each row is ``[label, raw_phrase, source, start, end]`` so MeTTa can
    destructure it directly after ``py-call``.
    """
    cleaned = _clean(text)
    _trace(
        "ecan.extract.input",
        {
            "text": cleaned,
            "model": MODEL_NAME,
            "config_version": CONFIG_VERSION,
            "text_length": len(cleaned),
        },
    )

    nlp = _nlp()
    doc = nlp(cleaned)
    candidates = []
    seen = {}

    def add(raw, source, priority, start, end):
        if raw is None:
            return
        label = _normalize(raw, nlp)
        if not label or len(label) < 2 or label in seen:
            return
        seen[label] = source
        candidates.append(
            (
                priority,
                start,
                end,
                [label, raw, source, start, end],
            )
        )

    for ent in doc.ents:
        add(ent.text, "ent", 1, ent.start_char, ent.end_char)

    for chunk in doc.noun_chunks:
        add(chunk.text, "noun_chunk", 2, chunk.start_char, chunk.end_char)

    candidates.sort(key=lambda item: (item[1], item[0], item[2], item[3][0]))
    rows = [item[3] for item in candidates]
    _trace(
        "ecan.extract.output",
        {
            "rows": rows,
            "row_count": len(rows),
            "sources": sorted({row[2] for row in rows}),
        },
    )
    return rows
