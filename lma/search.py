"""Small offline TF-IDF search over the legacy functions and the reviewed specs.

No vector store. It answers "where is this rule implemented" by keyword overlap.
"""
from __future__ import annotations

import ast
import math
import re
from collections import Counter

from lma.extract.base import LEGACY_SOURCE, SPEC_DIR


def tokens(text: str) -> list[str]:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return [t for t in re.split(r"[^a-z0-9]+", text.lower()) if len(t) > 1]


def build_chunks() -> list[dict]:
    source = LEGACY_SOURCE.read_text()
    lines = source.splitlines()
    chunks = []
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef):
            body = "\n".join(lines[node.lineno - 1:node.end_lineno])
            chunks.append({"where": f"legacy/{LEGACY_SOURCE.name}:{node.lineno} {node.name}()",
                           "text": body})
    for spec in sorted(SPEC_DIR.glob("*.md")):
        if spec.name.endswith(".draft.md"):
            continue
        for n, line in enumerate(spec.read_text().splitlines(), 1):
            if re.match(r"^- \*\*[A-Z]+-\d+", line):
                chunks.append({"where": f"specs/{spec.name}:{n}", "text": line})
    return chunks


def search(query: str, top: int = 3) -> list[dict]:
    chunks = build_chunks()
    docs = [Counter(tokens(c["text"])) for c in chunks]
    df = Counter(t for d in docs for t in d)
    hits = []
    for chunk, doc in zip(chunks, docs, strict=True):
        norm = math.sqrt(sum(v * v for v in doc.values())) or 1.0
        score = sum(doc[t] / norm * math.log(1 + len(docs) / df[t])
                    for t in set(tokens(query)) if t in doc)
        if score > 0:
            hits.append({"score": round(score, 3), "where": chunk["where"],
                         "preview": chunk["text"].strip().splitlines()[0][:110]})
    return sorted(hits, key=lambda h: -h["score"])[:top]
