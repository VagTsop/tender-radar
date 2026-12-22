"""Embed the passages once and keep the vectors, so searching is free.

Usage:  python search/build_index.py

The course uses Chroma here. This writes a JSON file instead, which slide 28
offers as the right answer for a few hundred items: 54 passages do not need a
database, and chromadb would pull onnxruntime into an image that serves an API
and nothing else. Swapping it in later changes this file and search.py, not
the index's shape or the evaluation.
"""
import json
import time

from tender_embed import EMBED_MODEL, INDEX, embed, faq_text, load_faq

faq = load_faq()
start = time.perf_counter()
vectors = embed([faq_text(item) for item in faq])

INDEX.write_text(json.dumps({
    "model": EMBED_MODEL,
    "dimensions": len(vectors[0]),
    "ids": [item["id"] for item in faq],
    "vectors": vectors,
}, ensure_ascii=False), encoding="utf-8")

size_mb = INDEX.stat().st_size / 1_048_576
print(f"Στο ευρετήριο: {len(faq)} κομμάτια | {len(vectors[0])} διαστάσεις | "
      f"{time.perf_counter() - start:.1f}s | {size_mb:.1f} MB | {EMBED_MODEL}")
