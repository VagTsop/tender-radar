"""Shared helpers for embedding search, following the course's pythia_embed.

Same shape as week 6's helper — embed, cosine, load_faq, faq_text, top_k — so
the two can be read side by side. What differs is the corpus: the course asks
about a coffee shop's FAQ, this asks about Greek tender documents, where every
passage was lifted from a published PDF and carries the page it came from.
"""
import json
import math
import os
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
load_dotenv(HERE.parent / ".env")

from litellm import embedding  # noqa: E402

# Local by default: the index is built once and the project has no reason to
# send 54 passages of public procurement text to a paid provider to do it.
#
# bge-m3 rather than the course's embeddinggemma, because it was measured and
# the gap was not small: 15/15 against 11/15 on hit@1 over the same cases. It
# answers a question that names both a municipality and a topic, and it reads
# greeklish, neither of which embeddinggemma manages here. It costs twice the
# time to index, which for 54 passages built once is nothing.
EMBED_MODEL = os.getenv("EMBED_MODEL", "ollama/bge-m3")

FAQ = HERE / "faq.json"
CASES = HERE / "search_cases.json"
INDEX = HERE / "index.json"


def embed(texts: list[str], model: str = EMBED_MODEL) -> list[list[float]]:
    """Turn texts into vectors. One call for the whole list, not one each."""
    response = embedding(model=model, input=texts)
    return [item["embedding"] for item in response.data]


def cosine(a: list[float], b: list[float]) -> float:
    """How far two vectors point in the same direction, 1.0 being identical.

    Dividing by both lengths is what makes it an angle rather than a size: a
    long passage and a three-word question are the same question asked twice.
    """
    dot = sum(x * y for x, y in zip(a, b))
    length_a = math.sqrt(sum(x * x for x in a))
    length_b = math.sqrt(sum(y * y for y in b))
    return dot / (length_a * length_b)


def load_faq() -> list[dict]:
    return json.loads(FAQ.read_text(encoding="utf-8"))


def load_cases() -> list[dict]:
    return json.loads(CASES.read_text(encoding="utf-8"))


def faq_text(item: dict) -> str:
    """What gets embedded: the question and the passage together.

    The question alone is too short to place well, and the passage alone is
    written in the language of a legal notice rather than of someone asking.
    Together they cover both ways the same thing can be said.
    """
    return item["question"] + "\n" + item["answer"]


def top_k(query_vector: list[float], faq: list[dict],
          faq_vectors: list[list[float]], k: int = 3) -> list[tuple[float, dict]]:
    scored = [(cosine(query_vector, v), item) for v, item in zip(faq_vectors, faq)]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return scored[:k]


def option(argv: list[str], name: str, default):
    if name in argv:
        return argv[argv.index(name) + 1]
    return default
