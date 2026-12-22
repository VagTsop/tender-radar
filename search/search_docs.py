"""Search the tender documents, not the curated FAQ.

Usage:
    python search/search_docs.py "τι εγγυητική ζητάει;"
    python search/search_docs.py "ISO" --buyer ΛΕΒΑΔΕΩΝ
    python search/search_docs.py "προθεσμία" --notice 641905-2026 --k 5

The filters are the point. Two passages in this corpus are identical character
for character and belong to different municipalities, because Greek tenders
are built from one official template — similarity alone cannot tell them
apart, and --buyer can.
"""
import sys
import textwrap

from store import Store
from tender_embed import EMBED_MODEL, embed, option


def main() -> int:
    argv = sys.argv[1:]
    queries = [a for a in argv if not a.startswith("--")]
    # option() consumes the value after each flag, so drop those too.
    for flag in ("--k", "--notice", "--buyer", "--cpv", "--model"):
        if flag in argv:
            value = argv[argv.index(flag) + 1] if argv.index(flag) + 1 < len(argv) else None
            if value in queries:
                queries.remove(value)
    if not queries:
        print(__doc__)
        return 1

    query = queries[0]
    k = int(option(argv, "--k", "3"))
    model = option(argv, "--model", EMBED_MODEL)
    notice = option(argv, "--notice", "") or None
    buyer = option(argv, "--buyer", "") or None
    cpv = option(argv, "--cpv", "") or None

    store = Store.load()
    if not len(store):
        print("Η βάση είναι άδεια. Τρέξε πρώτα το ingest.py.")
        return 1

    results = store.search(embed([query], model)[0], k, notice=notice, buyer=buyer, cpv=cpv)
    if not results:
        print("Κανένα κομμάτι δεν περνά τα φίλτρα.")
        return 1

    where = ", ".join(f"{name}={value}" for name, value in
                      (("προκήρυξη", notice), ("φορέας", buyer), ("cpv", cpv)) if value)
    print(f"{len(store)} κομμάτια από {len(store.notices())} προκηρύξεις"
          + (f" | φίλτρο: {where}" if where else ""))
    print()

    for score, chunk in results:
        print(f"{score:.3f}  {chunk['notice']}  σελ.{chunk['page']}  {chunk['source'][:40]}")
        if chunk.get("buyer"):
            print(f"       {chunk['buyer'][:70]}")
        for line in textwrap.wrap(chunk["text"][:400], width=84)[:5]:
            print(f"       {line}")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
