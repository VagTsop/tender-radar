"""How well does the search find the right passage? hit@1 and hit@3.

Usage:  python search/eval_search.py
        python search/eval_search.py --model ollama/bge-m3
        python search/eval_search.py --k 5

hit@1 means the right passage came first; hit@3 means it was in the top three.
The distinction matters because a RAG prompt is handed the top three, so hit@3
is the number that decides whether the model can answer at all, and hit@1 only
says how much of what it reads is noise.

Embeds afresh rather than reading the index, so a different model can be
compared without rebuilding anything.
"""
import sys
import time

from tender_embed import EMBED_MODEL, embed, faq_text, load_cases, load_faq, option, top_k

model = option(sys.argv, "--model", EMBED_MODEL)
k = int(option(sys.argv, "--k", "3"))

cases = load_cases()
faq = load_faq()
start = time.perf_counter()
faq_vectors = embed([faq_text(item) for item in faq], model)
query_vectors = embed([case["query"] for case in cases], model)

print(f"{model} | {len(faq)} κομμάτια | {len(cases)} δοκιμές\n")

# Counted apart, because a set that mixes them reports one number for two
# different questions: whether the search works, and where it breaks.
tally = {False: [0, 0, 0], True: [0, 0, 0]}
for case, vector in zip(cases, query_vectors):
    found = [item["id"] for _, item in top_k(vector, faq, faq_vectors, k)]
    first = found[0] == case["expected"]
    within = case["expected"] in found
    row = tally[bool(case.get("hard"))]
    row[0] += 1
    row[1] += first
    row[2] += within
    mark = "✓" if first else ("~" if within else "✗")
    tag = "δύσκολη" if case.get("hard") else "       "
    print(f"{mark} {tag} {case['query'][:44]:<45} περίμενα {case['expected']}, βρήκε {found}")
    if not within:
        # A miss is the useful output of this script, so say what it preferred
        # rather than only that it was wrong.
        best = {item["id"]: item for item in faq}[found[0]]
        print(f"    προτίμησε: {best['question'][:72]}")

print()
for hard, label in ((False, "εύκολες"), (True, "δύσκολες")):
    n, h1, hk = tally[hard]
    if n:
        print(f"{label:9} hit@1 {h1}/{n} = {100 * h1 / n:3.0f}%   "
              f"hit@{k} {hk}/{n} = {100 * hk / n:3.0f}%")
n = len(cases)
h1 = tally[False][1] + tally[True][1]
hk = tally[False][2] + tally[True][2]
print(f"{'σύνολο':9} hit@1 {h1}/{n} = {100 * h1 / n:3.0f}%   "
      f"hit@{k} {hk}/{n} = {100 * hk / n:3.0f}%   {time.perf_counter() - start:.1f}s")
