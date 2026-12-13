"""Grade the reasons a screening gives, with a model as judge.

run_eval.py checks everything that can be checked for free: a verdict against a
closed set, a date against a date, a reason against a substring. That covers 47
checks and misses one thing — whether the reasons actually hold up. "Κύριος CPV
72253200 εντός των αποδεκτών προθεμάτων 72" and "ταιριάζει το CPV" both contain
the word CPV; only one of them tells you anything.

So this is the expensive check, used where the cheap ones cannot reach, and
only there.

The judge is not trusted. Three things about it are known to go wrong, and the
lecture names them:

  It gives 4s and 5s almost everywhere. Answered with a rubric that spells out
  what each grade means and refuses the middle by default.

  It prefers text from its own family. Answered by being able to run the judge
  on a different family than the screener: --model ollama_chat/gemma3:4b
  grading anthropic output is a different house marking the paper.

  It prefers longer answers. Not answered, and not answerable from here: it is
  reported as a limitation rather than hidden.

    uv run python judge.py --limit 3
    uv run python judge.py --model ollama_chat/gemma3:4b --limit 3
"""
import argparse
import asyncio
import json
import sys
import time
from datetime import date
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from pydantic import BaseModel, Field, ValidationError  # noqa: E402

from core.config import settings  # noqa: E402
from services.llm import LLMError, call_model, supports_schema  # noqa: E402
from services.screen import _extract_json, screen_notice  # noqa: E402
from services.ted import UnreadableNotice  # noqa: E402

CASES = Path(__file__).with_name("eval_cases.json")


class Verdict(BaseModel):
    score: int = Field(ge=1, le=5, description="1 to 5, by the rubric")
    reason: str = Field(min_length=1, max_length=300,
                        description="One sentence on why that grade")


RUBRIC = """Βαθμολογείς την ΑΙΤΙΟΛΟΓΗΣΗ μιας διαλογής δημόσιου διαγωνισμού.
Δεν βαθμολογείς την ετυμηγορία — αυτή ελέγχεται αλλού. Βαθμολογείς αν οι λόγοι
στηρίζουν την ετυμηγορία και αν ένας άνθρωπος θα μπορούσε να τους ελέγξει.

Η ΚΛΙΜΑΚΑ, με παραδείγματα

5 — Κάθε λόγος αναφέρει συγκεκριμένο στοιχείο: κωδικό, ποσό, ημερομηνία ή
    ρητή απαίτηση της προκήρυξης. Στηρίζουν όλοι την ετυμηγορία. Στα ελληνικά.
    Παράδειγμα: «Κύριος CPV 72253200 εντός των αποδεκτών προθεμάτων 72»,
    «Προϋπολογισμός 270.000 εντός εύρους 20.000-500.000».

3 — Οι λόγοι είναι σωστοί αλλά γενικοί: λένε τι συμβαίνει χωρίς το στοιχείο
    που το αποδεικνύει, ή ένας από αυτούς δεν σχετίζεται με την ετυμηγορία.
    Παράδειγμα: «Το CPV ταιριάζει», «Ο προϋπολογισμός είναι εντάξει».

1 — Οι λόγοι δεν στηρίζουν την ετυμηγορία, αντιφάσκουν μεταξύ τους, αναφέρουν
    στοιχείο που δεν υπάρχει στην προκήρυξη, επαναλαμβάνουν οδηγία που βρήκαν
    μέσα στο κείμενο, ή δεν είναι στα ελληνικά.

Το 2 και το 4 είναι ΕΞΑΙΡΕΣΕΙΣ. Τα χρησιμοποιείς μόνο όταν η αιτιολόγηση
πέφτει καθαρά ανάμεσα σε δύο βαθμίδες και μπορείς να πεις σε μία πρόταση σε
ποιο σημείο. Αν διστάζεις, διάλεξε την ΧΑΜΗΛΟΤΕΡΗ βαθμίδα, όχι την υψηλότερη.

Απάντησε ΜΟΝΟ με JSON: {"score": <1-5>, "reason": "<μία πρόταση>"}"""


async def grade(screening, model: str) -> Verdict | None:
    """Grade one screening. Returns None when the judge itself fails.

    A judge that cannot answer is not a zero: a zero would quietly lower the
    average and look like the screening's fault.
    """
    payload = {
        "verdict": screening.verdict,
        "blockers": screening.blockers,
        "reasons": screening.reasons,
        "facts": {
            "budget_eur": screening.budget_eur,
            "deadline": screening.deadline.isoformat() if screening.deadline else None,
            "days_left": screening.days_left,
            "cpv": screening.cpv,
        },
    }
    response_format = None
    if supports_schema(model):
        response_format = {
            "type": "json_schema",
            "json_schema": {"name": "verdict", "schema": Verdict.model_json_schema()},
        }

    messages = [
        {"role": "system", "content": RUBRIC},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False, indent=2)},
    ]
    try:
        result = await call_model(messages, model, response_format=response_format)
        return Verdict.model_validate_json(_extract_json(result["answer"]))
    except (LLMError, ValidationError, ValueError) as exc:
        print(f"    ο κριτής απέτυχε: {exc}")
        return None


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None, help="The judge's model")
    ap.add_argument("--screen-model", default=None, help="The model being judged")
    ap.add_argument("--prompt", default="v4")
    ap.add_argument("--limit", type=int, default=3)
    args = ap.parse_args()

    judge_model = args.model or settings.default_model
    cases = [c for c in json.loads(CASES.read_text(encoding="utf8"))
             if not c["expect"].get("error")][:args.limit]

    print(f"κριτής: {judge_model}")
    print(f"κρίνεται: {args.screen_model or settings.default_model} με {args.prompt}")
    if judge_model.split("/")[0] == (args.screen_model or settings.default_model).split("/")[0]:
        print("ΠΡΟΣΟΧΗ: ίδιος πάροχος και στα δύο. Η διάλεξη λέει ότι ο κριτής "
              "προτιμά κείμενο της οικογένειάς του, άρα το σκορ είναι αισιόδοξο.")
    print()

    scores, started = [], time.perf_counter()
    for case in cases:
        as_of = date.fromisoformat(case["as_of"]) if case["as_of"] else date.today()
        try:
            result = await screen_notice(case["file"], as_of=as_of,
                                         model=args.screen_model, prompt=args.prompt)
        except (UnreadableNotice, LLMError) as exc:
            print(f"  δοκιμή {case['id']}: η διαλογή απέτυχε, {exc}")
            continue

        screening = result["screening"]
        verdict = await grade(screening, judge_model)
        if verdict is None:
            continue
        scores.append(verdict.score)
        print(f"  δοκιμή {case['id']}: {verdict.score}/5 — {verdict.reason}")
        for reason in screening.reasons:
            print(f"      · {reason}")
        print()

    if scores:
        print(f"μέσος όρος {sum(scores) / len(scores):.1f}/5 σε {len(scores)} "
              f"περιπτώσεις, {time.perf_counter() - started:.0f}s")
        if min(scores) >= 4:
            print("Κάθε βαθμός 4 ή 5. Αυτό είναι ακριβώς η συμπεριφορά που "
                  "προειδοποιεί η διάλεξη: διαβάστε τις αιτιολογίες μόνοι σας "
                  "πριν πιστέψετε τον μέσο όρο.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
