"""The vector store: chunks, their vectors, and a search over them.

The lecture uses Chroma, and this project cannot. chromadb requires
onnxruntime, which publishes no wheel for this project's Python, so it does not
install at all here — the sharper form of the objection already in
build_index.py, that chromadb drags a machine-learning runtime into an image
that serves one JSON API.

What it does instead is what Chroma does for a corpus this size: hold the
vectors in one array and take a dot product against all of them. At 12,000
chunks of 1,024 dimensions that is 12M multiply-adds, which numpy does in
milliseconds and pure Python does in seconds. Vectors are normalised on the
way in, so the dot product *is* the cosine and no division is needed per query.

What is given up is what a database gives: concurrent writers, and a corpus
larger than memory. 12,000 chunks is 50 MB, and one process writes. When
either stops being true, this file is the one to replace.
"""
import json
from pathlib import Path

import numpy as np

DB = Path(__file__).resolve().parent / "db"
VECTORS = DB / "vectors.npy"
CHUNKS = DB / "chunks.json"


class Store:
    """Chunks and vectors that stay in step, because they are written together."""

    def __init__(self, chunks: list[dict] | None = None, vectors: np.ndarray | None = None):
        self.chunks = chunks if chunks is not None else []
        self.vectors = vectors if vectors is not None else np.zeros((0, 0), dtype=np.float32)

    # ---- persistence -----------------------------------------------------

    @classmethod
    def load(cls) -> "Store":
        if not VECTORS.exists() or not CHUNKS.exists():
            return cls()
        chunks = json.loads(CHUNKS.read_text(encoding="utf8"))
        vectors = np.load(VECTORS)
        if len(chunks) != len(vectors):
            raise ValueError(
                f"Η βάση είναι ασυνεπής: {len(chunks)} κομμάτια, {len(vectors)} διανύσματα. "
                "Τρέξε το ingest.py --fresh."
            )
        return cls(chunks, vectors)

    def save(self) -> None:
        DB.mkdir(parents=True, exist_ok=True)
        # The vectors first: a half-written pair is detected on load by the
        # length check, and losing the cheap file is better than losing the
        # expensive one.
        np.save(VECTORS, self.vectors)
        CHUNKS.write_text(json.dumps(self.chunks, ensure_ascii=False), encoding="utf8")

    # ---- writing ---------------------------------------------------------

    def notices(self) -> set[str]:
        return {c.get("notice", "") for c in self.chunks} - {""}

    def delete_notice(self, notice: str) -> int:
        keep = [i for i, c in enumerate(self.chunks) if c.get("notice") != notice]
        removed = len(self.chunks) - len(keep)
        if removed:
            self.chunks = [self.chunks[i] for i in keep]
            self.vectors = self.vectors[keep] if len(self.vectors) else self.vectors
        return removed

    def add(self, chunks: list[dict], vectors: list[list[float]]) -> None:
        if not chunks:
            return
        block = np.asarray(vectors, dtype=np.float32)
        # Normalised here, once, so every later query is a plain dot product.
        lengths = np.linalg.norm(block, axis=1, keepdims=True)
        lengths[lengths == 0] = 1.0
        block /= lengths
        if len(self.vectors) == 0:
            self.vectors = block
        else:
            self.vectors = np.vstack([self.vectors, block])
        self.chunks.extend(chunks)

    # ---- reading ---------------------------------------------------------

    def search(self, vector: list[float], k: int = 5,
               notice: str | None = None, buyer: str | None = None,
               cpv: str | None = None) -> list[tuple[float, dict]]:
        """The k closest chunks, optionally within one tender, buyer or CPV.

        The filter is the reason the metadata is stored. Two chunks in this
        corpus are identical character for character and belong to different
        municipalities, so a question about one of them cannot be answered by
        similarity at all — only by filtering to the buyer first.
        """
        if not len(self.vectors):
            return []
        q = np.asarray(vector, dtype=np.float32)
        norm = np.linalg.norm(q)
        q = q / norm if norm else q

        scores = self.vectors @ q

        mask = np.ones(len(scores), dtype=bool)
        for field, wanted in (("notice", notice), ("buyer", buyer), ("cpv", cpv)):
            if wanted:
                mask &= np.array([wanted.lower() in str(c.get(field, "")).lower()
                                  for c in self.chunks])
        if not mask.any():
            return []
        scores = np.where(mask, scores, -np.inf)

        k = min(k, int(mask.sum()))
        best = np.argpartition(-scores, k - 1)[:k] if k < len(scores) else np.arange(len(scores))
        best = best[np.argsort(-scores[best])]
        return [(float(scores[i]), self.chunks[i]) for i in best]

    def __len__(self) -> int:
        return len(self.chunks)
