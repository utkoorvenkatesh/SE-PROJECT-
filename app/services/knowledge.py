"""Allowlisted finance reference summaries (app/knowledge_base.json), indexed for every project.

These are short paraphrased summaries for retrieval, not copies of the source text
and not legal advice. Applicability must be confirmed by an authorised compliance reviewer.
"""
from __future__ import annotations

import json
from pathlib import Path

from app.services.documents import chunk_text

KB_PATH = Path(__file__).resolve().parents[1] / "knowledge_base.json"
KNOWLEDGE_SOURCES = json.loads(KB_PATH.read_text(encoding="utf-8"))


def in_scope(source: dict, scope: str) -> bool:
    """`scope` is the form's regulatory scope; entries marked "all" apply everywhere."""
    return scope == "Multiple" or source["scope"] in ("all", scope)


def approved_documents(scope: str = "Multiple") -> list[dict]:
    """Return indexable documents for one regulatory scope."""
    documents = []
    for source in KNOWLEDGE_SOURCES:
        if in_scope(source, scope):
            document = {key: value for key, value in source.items() if key not in ("text", "terms")}
            document["chunks"] = [chunk.__dict__ for chunk in chunk_text(source["text"])]
            documents.append(document)
    return documents
