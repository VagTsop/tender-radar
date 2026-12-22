"""Does every passage discuss the topic its question asks about?

Three passages once did not. The extractor takes a window of characters around
a keyword, and a keyword can sit inside a clause about something else: a
consortium rule filed under certifications, a third-party capacity rule filed
under contract terms. Retrieval found them correctly and they could not answer,
which hit@k counts as success — so the defect hid behind a good score.

This is the check that would have caught them. Run it after any change to
faq.json, before building the index.

Usage:  python search/check_faq.py        (exits non-zero on a problem)
"""
import json
import re
import sys

from tender_embed import load_faq

# The vocabulary a passage on this topic cannot avoid using. Deliberately
# generous: the point is to catch a passage about something else entirely,
# not to grade how well it answers.
TOPIC_WORDS = {
    "πιστοποιήσεις": r"ISO|πιστοποι|διαχείρισης ποιότητας|πρότυπ",
    "εγγυήσεις": r"εγγυητικ|εγγύηση",
    "προθεσμίες": r"καταληκτικ|ημερομηνία|ώρα|λήγει|προθεσμ",
    "προϋπολογισμός": r"εκτιμώμενη αξία|προϋπολογισμ|€|ευρώ",
    "πληρωμές": r"πληρωμ|τιμολόγ|εξόφλ",
    "σύμβαση": r"διάρκεια|υπεργολαβ|σύμβαση|χρόνος εκτέλεσης",
    "προσφορές": r"προσφορ|ισχύ",
    "υποβολή": r"υποβολ|ΕΣΗΔΗΣ|ηλεκτρονικ",
    "ανάθεση": r"ανάθεσ|κριτήριο|βαθμολογ",
    "κριτήρια επιλογής": r"καταλληλότητ|επάρκει|αποκλεισμ|κριτήρι|ικανότητ",
}

MIN_ANSWER = 90


def main() -> int:
    faq = load_faq()
    problems = []

    seen_ids = set()
    for item in faq:
        if item["id"] in seen_ids:
            problems.append((item["id"], "διπλό id"))
        seen_ids.add(item["id"])

        words = TOPIC_WORDS.get(item["category"])
        if words is None:
            problems.append((item["id"], f"άγνωστη κατηγορία: {item['category']}"))
        elif not re.search(words, item["answer"], re.I):
            problems.append((item["id"], f"η απάντηση δεν μιλά για «{item['category']}»"))

        if len(item["answer"]) < MIN_ANSWER:
            problems.append((item["id"], f"απάντηση {len(item['answer'])} χαρ., κάτω από {MIN_ANSWER}"))

        # A bullet or a list marker — «•», «α)», «1.» — is where an item begins,
        # so each is as good a start as a capital. A bare lower-case letter is
        # not: that passage was cut inside a word, and the clause it belongs to
        # starts somewhere out of the reader's sight.
        head = item["answer"][:1]
        marker = re.match(r"[•\-–]\s|[α-ωa-z0-9]['\)\.]\s", item["answer"])
        if not (marker or head.isupper() or head.isdigit()):
            problems.append((item["id"], f"ξεκινά στη μέση λέξης: {item['answer'][:24]!r}"))

    print(f"{len(faq)} κομμάτια, {len(seen_ids)} μοναδικά id")
    if not problems:
        print("όλα μιλούν για το θέμα τους")
        return 0

    for pid, why in problems:
        print(f"  {pid}: {why}")
    print(f"\n{len(problems)} προβλήματα")
    return 1


if __name__ == "__main__":
    sys.exit(main())
