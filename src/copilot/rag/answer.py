"""Retrieve-then-generate: the whole of "plain RAG" in one small file."""

from __future__ import annotations

from dataclasses import dataclass

from copilot import llm
from copilot.config import Settings
from copilot.rag.store import ControlStore, Hit

SYSTEM_PROMPT = """You are a security compliance assistant answering questions about \
NIST SP 800-53 Rev. 5.

Rules:
- Answer ONLY from the numbered context passages provided.
- Cite the control ID in square brackets after each claim, e.g. [AC-2] or [AC-2(1)].
- If the context does not contain the answer, say so plainly instead of guessing.
- Be concise: a short paragraph or a few bullets."""


@dataclass(frozen=True)
class Answer:
    question: str
    text: str
    sources: list[Hit]


def build_prompt(question: str, hits: list[Hit]) -> str:
    passages = "\n\n".join(f"[{i}] {hit.text}" for i, hit in enumerate(hits, start=1))
    return f"Context passages:\n\n{passages}\n\nQuestion: {question}"


def ask(settings: Settings, store: ControlStore, question: str, k: int = 5) -> Answer:
    hits = store.search(question, k=k)
    if not hits:
        return Answer(question, "The index is empty. Run `copilot ingest nist` first.", [])
    text = llm.complete(settings, SYSTEM_PROMPT, build_prompt(question, hits))
    return Answer(question, text, hits)
