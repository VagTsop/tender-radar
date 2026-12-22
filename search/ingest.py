"""Put the tender documents into the vector store, one notice at a time.

Usage:
    python search/ingest.py                    every notice that has documents
    python search/ingest.py 628490-2026        one notice
    python search/ingest.py --estimate         count the chunks, embed nothing
    python search/ingest.py --fresh            start the store over
    python search/ingest.py --size 1200 --overlap 300

This is the «μία φορά» half of the two flows: documents in, vectors stored.
Answering reads the store and never opens a PDF.

It is resumable, and saves after each notice. The whole corpus is 12,123
chunks, measured at 1.3 a second on embeddinggemma and 0.6 on bge-m3 — about
2.6 and 5.5 hours. A job that long has to survive being interrupted, so a
notice already in the store is skipped unless --fresh is given.
"""
import shutil
import sys
import time

from documents import CHUNK_OVERLAP, CHUNK_SIZE, load_notice, notices_with_documents
from store import DB, Store
from tender_embed import EMBED_MODEL, embed, option

# Ollama embeds serially, so this changes nothing about speed. It is the unit
# that gets saved, and a smaller one means less lost when a run is stopped.
BATCH = 128


def estimate(notices: list[str], size: int, overlap: int) -> int:
    total = chars = 0
    print(f"{'προκήρυξη':16} {'κομμάτια':>9} {'χαρακτήρες':>12}")
    for notice in notices:
        chunks = load_notice(notice, size, overlap)
        total += len(chunks)
        chars += sum(len(c["text"]) for c in chunks)
        print(f"{notice:16} {len(chunks):>9} {sum(len(c['text']) for c in chunks):>12,}")
    if total:
        print(f"\n{'σύνολο':16} {total:>9} {chars:>12,}  "
              f"| μέσο μήκος {chars // total} | size {size} overlap {overlap}")
        print(f"Με 1,3 κομμάτια/δευτ. (embeddinggemma): {total / 1.3 / 3600:.1f} ώρες.")
    return 0


def main() -> int:
    argv = sys.argv[1:]
    size = int(option(argv, "--size", str(CHUNK_SIZE)))
    overlap = int(option(argv, "--overlap", str(CHUNK_OVERLAP)))
    model = option(argv, "--model", EMBED_MODEL)
    fresh = "--fresh" in argv

    asked = [a for a in argv if not a.startswith("--") and a[:1].isdigit()]
    notices = asked or notices_with_documents()
    if not notices:
        print("Δεν βρέθηκαν προκηρύξεις με τεύχη στο corpus/documents.")
        return 1

    if "--estimate" in argv:
        return estimate(notices, size, overlap)

    if fresh and DB.exists():
        shutil.rmtree(DB)

    store = Store.load()
    done = store.notices()

    start = time.perf_counter()
    added = skipped = 0
    for notice in notices:
        if notice in done:
            skipped += 1
            continue
        t0 = time.perf_counter()
        chunks = load_notice(notice, size, overlap)
        if not chunks:
            print(f"{notice}  κανένα κομμάτι — παραλείπεται")
            continue
        # By notice, not by file: a Greek tender is amended by publishing a
        # further document, so the whole notice is what goes stale together.
        store.delete_notice(notice)
        for first in range(0, len(chunks), BATCH):
            batch = chunks[first:first + BATCH]
            store.add(batch, embed([c["text"] for c in batch], model))
            # Saved per batch, not per run: hours of embedding should never be
            # lost to one interruption.
            store.save()
        added += len(chunks)
        print(f"{notice}  {len(chunks):>5} κομμάτια  {time.perf_counter() - t0:6.1f}s")

    seconds = time.perf_counter() - start
    print(f"\nΣτη βάση: {len(store)} κομμάτια από {len(store.notices())} προκηρύξεις "
          f"({added} νέα, {skipped} ήδη μέσα) | {seconds:.1f}s "
          f"| size {size} overlap {overlap} | {model}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
