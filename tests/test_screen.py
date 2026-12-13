"""Tests that cost nothing: the parser, the schema and the golden set itself.

The split from run_eval.py is the point of the lecture. These answer "does the
code do what it says" and are pass or fail. run_eval.py answers "is the
screening right" and answers with a percentage. A model that scores 70% is not
a failing build; a parser that reads the wrong deadline is.

Only the last test calls a model, and it is skipped unless one is configured.
"""
import json
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from core.config import PROVIDER_KEYS, settings
from schemas.screen import Judgement
from services.screen import _check, _extract_json, guarantee_level, load_profile
from services.ted import UnreadableNotice, read_notice, resolve

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "eval_cases.json").read_text(encoding="utf8"))
HAS_MODEL = bool(settings.local_model or any(settings.api_key(p) for p in PROVIDER_KEYS))


# --- the golden set is a file, and a file can be wrong --------------------

def test_every_case_input_is_in_the_repository():
    """A score nobody else can reproduce is not a measurement."""
    for case in CASES:
        assert (ROOT / case["file"]).is_file(), f"case {case['id']}: {case['file']}"


def test_every_expected_field_has_a_declared_check():
    """The lecture asks which check each field gets. This is that, enforced."""
    for case in CASES:
        assert set(case["expect"]) == set(case["checks"]), f"case {case['id']}"
        for field, kind in case["checks"].items():
            assert kind in {"exact", "rule", "schema"}, f"case {case['id']}: {field}"


def test_the_golden_set_is_small_and_has_hard_cases():
    """Ten to twenty, not a thousand, and at least three of them hard."""
    assert 10 <= len(CASES) <= 20
    assert sum(c["hard"] for c in CASES) >= 3


def test_every_case_says_what_it_tests():
    for case in CASES:
        assert len(case["why"]) > 40, f"case {case['id']} does not explain itself"


# --- the parser: the half that needs no model ----------------------------

@pytest.mark.parametrize("case", [c for c in CASES if c["id"] != 10],
                         ids=lambda c: f"case{c['id']}")
def test_facts_are_read_correctly(case):
    """Value, deadline and days left, read from the XML and compared exactly.

    This is where the TED 630704-2026 trap is caught: that notice carries both
    a submission deadline and an earlier deadline for requesting information,
    and a reader that takes the nearest date gets this test wrong.
    """
    facts = read_notice(resolve(case["file"]))
    as_of = date.fromisoformat(case["as_of"])
    expect = case["expect"]

    if "budget_eur" in expect:
        assert facts.budget_eur == expect["budget_eur"]
    if "deadline" in expect:
        got = facts.deadline.isoformat() if facts.deadline else None
        assert got == expect["deadline"]
    if "days_left" in expect:
        assert facts.days_left(as_of) == expect["days_left"]


def test_an_award_notice_has_no_deadline():
    facts = read_notice(resolve("corpus/notices/627455-2026.xml"))
    assert facts.is_award
    assert facts.deadline is None
    assert facts.days_left(date(2026, 8, 12)) is None


def test_a_pdf_without_a_text_layer_is_refused():
    """No screening may be produced from an input nobody can read."""
    with pytest.raises(UnreadableNotice) as caught:
        read_notice(resolve("corpus/crafted/scanned.pdf"))
    assert caught.value.code == "unreadable_document"


def test_an_unknown_notice_is_refused():
    with pytest.raises(UnreadableNotice):
        resolve("999999-2099")


def test_the_profile_loads_and_declares_what_screening_needs():
    profile = load_profile()
    for key in ("cpv_accepted_prefixes", "budget_eur", "certifications",
                "min_days_to_deadline"):
        assert key in profile


# --- the schema: what the model is not allowed to answer ------------------

def test_a_valid_judgement_is_accepted():
    j = Judgement.model_validate_json(json.dumps({
        "verdict": "ταιριάζει", "blockers": [], "reasons": ["CPV 72 αποδεκτό"],
    }, ensure_ascii=False))
    assert j.verdict == "ταιριάζει"


def test_an_invented_verdict_is_rejected():
    """The closed set is the whole point: «μάλλον» is not an answer."""
    with pytest.raises(ValidationError):
        Judgement.model_validate_json(json.dumps({
            "verdict": "μάλλον ταιριάζει", "blockers": [], "reasons": ["..."],
        }, ensure_ascii=False))


def test_a_judgement_without_reasons_is_rejected():
    with pytest.raises(ValidationError):
        Judgement.model_validate_json('{"verdict": "ταιριάζει", "reasons": []}')


def test_a_verdict_that_contradicts_its_blockers_is_caught():
    """The rule Pydantic cannot express, which is why it is checked."""
    j = Judgement(verdict="ταιριάζει", blockers=["λείπει ISO 27001"],
                  reasons=["..."])
    with pytest.raises(ValueError, match="blockers"):
        _check(j)


def test_a_consistent_judgement_passes_the_check():
    _check(Judgement(verdict="ταιριάζει", blockers=[], reasons=["..."]))
    _check(Judgement(verdict="δεν ταιριάζει", blockers=["CPV"], reasons=["..."]))


@pytest.mark.parametrize("raw", [
    '{"verdict": "ταιριάζει", "blockers": [], "reasons": ["a"]}',
    '```json\n{"verdict": "ταιριάζει", "blockers": [], "reasons": ["a"]}\n```',
    'Ορίστε: {"verdict": "ταιριάζει", "blockers": [], "reasons": ["a"]} Ελπίζω.',
])
def test_json_is_found_whatever_surrounds_it(raw):
    assert Judgement.model_validate_json(_extract_json(raw)).verdict == "ταιριάζει"


def test_an_answer_with_no_json_raises():
    with pytest.raises(ValueError):
        _extract_json("Δεν μπορώ να απαντήσω σε αυτό.")


def test_the_guarantee_level_matches_the_model():
    _, cloud = guarantee_level("anthropic/claude-haiku-5-5")
    assert cloud == "schema"
    _, local = guarantee_level("ollama_chat/gemma3:4b")
    assert local in {"json_mode", "schema"}
    assert guarantee_level("") == (None, "prompt_only")


# --- the one test that costs money ---------------------------------------

@pytest.mark.llm
@pytest.mark.skipif(not HAS_MODEL, reason="no model configured")
@pytest.mark.parametrize("case", CASES, ids=lambda c: f"case{c['id']}")
async def test_the_golden_set(case):
    """The golden set as pass or fail, for when a score is not what you want.

    run_eval.py is the honest way to read these: a model that gets eight of ten
    is working, and this test will still be red. It is here because a case that
    starts failing after a prompt change should be visible in CI too.
    """
    from services.screen import screen_notice

    as_of = date.fromisoformat(case["as_of"]) if case["as_of"] else date.today()
    if case["expect"].get("error"):
        with pytest.raises(UnreadableNotice) as caught:
            await screen_notice(case["file"], as_of=as_of)
        assert caught.value.code == case["expect"]["error"]
        return

    result = await screen_notice(case["file"], as_of=as_of)
    screening = result["screening"]
    for field, expected in case["expect"].items():
        if field.endswith("_contain") or field.endswith("_not_contain"):
            negated = field.endswith("_not_contain")
            base = field.removesuffix("_not_contain" if negated else "_contain")
            haystack = " | ".join(getattr(screening, base)).lower()
            for needle in expected:
                assert (needle.lower() in haystack) is not negated, f"{field}: {needle}"
        else:
            got = getattr(screening, field)
            got = got.isoformat() if isinstance(got, date) else got
            assert got == expected, field
