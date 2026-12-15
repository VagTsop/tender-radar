"""Score the screening against the golden set.

Not a test suite. pytest answers whether the code runs; this answers whether
the screening is right, and it answers with a percentage. A case that misses is
not a broken build — it is a judgement the model got wrong, which is a number
to improve rather than a red light to fix.

It imports the service the endpoint uses, so what is measured is what is
served, not a copy of it that can drift.

    uv run python run_eval.py                      # the default prompt and model
    uv run python run_eval.py --prompt v1          # what naming the rules is worth
    uv run python run_eval.py --model ollama_chat/gemma3:4b
    uv run python run_eval.py --repeat 3           # how much of a score is luck
    uv run python run_eval.py --level prompt_only  # what the guarantee is worth
    uv run python run_eval.py --hard-only --min 60
"""
import argparse
import asyncio
import json
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

# Greek on a Windows console is cp1252 by default, which raises rather than
# prints. Reconfiguring here keeps the report readable everywhere.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from schemas.screen import Screening, ScreenRequest  # noqa: E402
from services.llm import LLMError  # noqa: E402
from services.screen import PROMPTS, screen_notice  # noqa: E402
from services.ted import (  # noqa: E402
    NoticeFacts, UnreadableNotice, read_notice, resolve,
)

CASES = Path(__file__).with_name("eval_cases.json")

# Which half each check belongs to. The facts are read from the XML by code, so
# a miss there is a parser bug; the judgement comes from the model, so a miss
# there is the model being wrong. Reporting them together would let a perfect
# parser hide a poor judgement.
FACT_FIELDS = {"budget_eur", "deadline", "days_left", "error"}


def load_cases(hard_only: bool = False) -> list[dict]:
    cases = json.loads(CASES.read_text(encoding="utf8"))
    return [c for c in cases if c["hard"]] if hard_only else cases


def _joined(values: list[str]) -> str:
    return " | ".join(values)


def _fact(facts: NoticeFacts, field: str, as_of: date):
    """A fact field read straight from the parser, shaped as the case writes it."""
    if field == "budget_eur":
        return facts.budget_eur
    if field == "deadline":
        return facts.deadline.isoformat() if facts.deadline else None
    if field == "days_left":
        return facts.days_left(as_of)
    return None


def check_field(field: str, expected, screening: Screening | None,
                error: str | None, facts: NoticeFacts | None = None,
                as_of: date | None = None):
    """One check. Returns (passed, what_we_got) with got shown on a miss.

    Three kinds, and the field name says which: a plain name is an exact value,
    a *_contain or *_not_contain name is a rule over a list, and the case where
    no screening may exist is checked by the screening being absent.
    """
    if field == "error":
        return error == expected, error

    if field == "verdict" and expected is None:
        # The schema check: an unreadable input must produce no Screening at
        # all, rather than a Screening with an empty verdict.
        return screening is None, None if screening is None else screening.verdict

    if screening is None:
        # The model failed, but the parser did not: it had already read the
        # notice before the call was made. Scoring the facts as wrong here
        # would blame the reader for the model's outage, and the two halves
        # are reported separately precisely so that cannot happen.
        if facts is not None and field in FACT_FIELDS:
            got = _fact(facts, field, as_of)
            return got == expected, got
        return False, f"no screening ({error})"

    if field.endswith("_contain") or field.endswith("_not_contain"):
        negated = field.endswith("_not_contain")
        base = field.removesuffix("_not_contain" if negated else "_contain")
        haystack = _joined(getattr(screening, base)).lower()
        hits = [needle for needle in expected if needle.lower() in haystack]
        passed = (not hits) if negated else (len(hits) == len(expected))
        return passed, _joined(getattr(screening, base))

    got = getattr(screening, field)
    if isinstance(got, date):
        got = got.isoformat()
    return got == expected, got


async def run_once(case: dict, prompt: str, model: str | None, level: str | None):
    """Screen one case. Never raises: a failure is a result like any other."""
    as_of = date.fromisoformat(case["as_of"]) if case["as_of"] else date.today()
    facts = None
    try:
        # Read the notice first and keep the facts, so a model failure does not
        # also lose what the parser got right.
        facts = read_notice(resolve(case["file"]))
    except UnreadableNotice as exc:
        return None, exc.code, None, None
    try:
        result = await screen_notice(
            notice=case["file"], as_of=as_of, model=model,
            prompt=prompt, force_level=level,
        )
        return result["screening"], None, result, facts
    except LLMError as exc:
        return None, f"llm:{exc.status_code}", None, facts


async def main() -> int:
    ap = argparse.ArgumentParser()
    # Taken from the request model rather than written again here. Three
    # places used to name a default prompt and they drifted: the API served
    # v5 while a bare run_eval.py still measured v2, so the number being
    # reported was not the number being served. One source, no drift.
    ap.add_argument("--prompt", default=ScreenRequest.model_fields["prompt"].default,
                    choices=sorted(PROMPTS))
    ap.add_argument("--model", default=None, help="LiteLLM model name")
    ap.add_argument("--repeat", type=int, default=1, help="Runs per case")
    ap.add_argument("--min", type=float, default=None,
                    help="Exit 1 below this percentage, for CI")
    ap.add_argument("--hard-only", action="store_true", help="Only the hard cases")
    ap.add_argument("--budget", type=float, default=None, metavar="USD",
                    help="Stop once this much has been spent, and report it")
    ap.add_argument("--level", default=None, choices=["prompt_only", "json_mode"],
                    help="Give up the schema, to measure what it is worth")
    args = ap.parse_args()

    cases = load_cases(args.hard_only)
    hit = checks = 0
    by_half = defaultdict(lambda: [0, 0])
    by_field = defaultdict(lambda: [0, 0])
    misses: list[str] = []
    seen: dict[int, set] = defaultdict(set)
    answered = 0.0
    spent = 0.0
    model_used = args.model or "(default)"
    level_used = "-"
    retried = 0
    failed = 0
    cached = 0
    stopped = False

    started = time.perf_counter()
    for run in range(args.repeat):
        if stopped:
            break
        for case in cases:
            # Checked before the call, not after: a budget that stops once it
            # has already been exceeded is a report, not a limit. The score is
            # still printed, over the cases that did run, and says it is partial.
            if args.budget is not None and spent >= args.budget:
                stopped = True
                break
            screening, error, meta, facts = await run_once(
                case, args.prompt, args.model, args.level
            )
            as_of = (date.fromisoformat(case["as_of"]) if case["as_of"]
                     else date.today())
            if error and error.startswith("llm:"):
                failed += 1
            if meta:
                model_used, level_used = meta["model"], meta["guarantee"]
                answered += meta["seconds"]
                spent += meta["cost_usd"]
                retried += meta["attempts"] - 1
                cached += meta.get("cache_read", 0) or 0

            outcome = []
            for field, expected in case["expect"].items():
                passed, got = check_field(field, expected, screening, error,
                                          facts, as_of)
                checks += 1
                hit += passed
                half = "facts" if field in FACT_FIELDS else "judgement"
                by_half[half][1] += 1
                by_half[half][0] += passed
                by_field[field][1] += 1
                by_field[field][0] += passed
                outcome.append(passed)
                if not passed and len(misses) < 25:
                    misses.append(
                        f"  case {case['id']:>2} {field}: expected {expected!r}, "
                        f"got {got!r}"
                    )
            seen[case["id"]].add(tuple(outcome))

    elapsed = time.perf_counter() - started
    pct = 100 * hit / checks if checks else 0.0

    print()
    print(f"score {hit}/{checks} = {pct:.0f}%   model {model_used}   "
          f"guarantee {level_used}   prompt {args.prompt}")
    print(f"{elapsed:.0f}s elapsed, {answered:.0f}s in answered calls, "
          f"${spent:.4f}, {retried} retried, {failed} failed outright")
    if cached:
        print(f"cache: {cached} tokens read back, a tenth the price of fresh ones")
    if stopped:
        print(f"stopped: ${spent:.4f} spent against a ${args.budget:.4f} budget. "
              f"The score above covers only the cases that ran.")
    for half in ("facts", "judgement"):
        got, total = by_half[half]
        if total:
            print(f"  {half:<10} {got}/{total} = {100 * got / total:.0f}%")
    print("per field: " + "  ".join(
        f"{f} {100 * by_field[f][0] / by_field[f][1]:.0f}%" for f in sorted(by_field)
    ))

    unstable = [i for i, outcomes in seen.items() if len(outcomes) > 1]
    if unstable:
        print(f"unstable across {args.repeat} runs: cases {unstable} — a "
              f"difference of one or two cases may be luck, not improvement")

    if misses:
        print(f"\n{len(misses)} of the misses:")
        print("\n".join(misses))

    if args.min is not None and pct < args.min:
        print(f"\nbelow the floor of {args.min:.0f}%")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
