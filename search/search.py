"""Search the tender passages by meaning. Run build_index.py first.

Usage:  python search/search.py "χρειάζομαι ISO για τον Ασπρόπυργο"
        python search/search.py "πότε λήγει η προθεσμία" --k 5
        python search/search.py                    (asks repeatedly, «τέλος» to stop)

Every hit prints the notice, the file and the page, because a passage without
its source is the thing this project exists to avoid: an answer that cannot be
checked against the document it came from.
"""
import json
import sys

from tender_embed import INDEX, embed, load_faq, option, top_k

k = int(option(sys.argv, "--k", "3"))

if not INDEX.exists():
    sys.exit("Δεν υπάρχει ευρετήριο. Τρέξτε πρώτα: python search/build_index.py")

stored = json.loads(INDEX.read_text(encoding="utf-8"))
faq = load_faq()
by_id = {item["id"]: item for item in faq}
# The index stores ids beside vectors rather than trusting their order, so a
# passage added to faq.json in the middle cannot silently shift every answer.
ordered = [by_id[i] for i in stored["ids"]]


def run(query: str) -> None:
    vector = embed([query])[0]
    for score, item in top_k(vector, ordered, stored["vectors"], k):
        print(f"  {score:.2f}  {item['id']}  {item['notice']}  "
              f"{item['file'][:34]} σελ.{item['page']}")
        print(f"        {item['question']}")


if len(sys.argv) > 1 and not sys.argv[1].startswith("--"):
    run(sys.argv[1])
else:
    while True:
        question = input("\nΕρώτηση: ")
        if question in ("τέλος", "exit", ""):
            break
        run(question)
