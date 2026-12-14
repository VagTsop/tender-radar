"""The shape of a screening.

The closed sets are the point. A verdict that can only be one of three values
cannot come back as "μάλλον ναι", and a model that would rather hedge has to
pick. The field the model is most tempted to invent — a figure the notice does
not publish — is typed as optional precisely so that null is a legal answer.

The Greek values are domain data, not prose: they are the words the screening
report uses, and the golden set was written with them.
"""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Verdict = Literal["ταιριάζει", "δεν ταιριάζει", "χρειάζεται έλεγχο"]

VERDICTS: tuple[str, ...] = ("ταιριάζει", "δεν ταιριάζει", "χρειάζεται έλεγχο")

# Closed here as well, so an unknown version is a 422 from the request model
# rather than a KeyError reaching the prompt table as a 500. The service
# asserts that this list and that table stay in step.
PromptVersion = Literal["v1", "v2", "v3", "v4", "v5"]


class Judgement(BaseModel):
    """What the model decides. Everything else is read from the notice.

    blockers and reasons are separate because they answer different questions.
    A blocker is why this cannot proceed as it stands; a reason is why the
    verdict is what it is. An empty blockers list is what makes a ταιριάζει
    verdict legitimate, which is why the service re-checks that pairing
    instead of trusting it.
    """

    verdict: Verdict
    blockers: list[str] = Field(
        default_factory=list,
        max_length=6,
        description="What stands in the way, one short phrase each. Empty when "
                    "nothing does",
    )
    reasons: list[str] = Field(
        min_length=1,
        max_length=6,
        description="Why this verdict, grounded in the notice and the profile",
    )


class Screening(BaseModel):
    """A screening: the facts read from the notice, plus the judgement."""

    notice_id: str
    notice_type: str = Field(description="cn-* is a call for tenders, can-* an award")
    as_of: date = Field(description="The day the screening is made for")

    verdict: Verdict
    blockers: list[str]
    reasons: list[str]

    budget_eur: float | None = Field(
        description="What the notice publishes. null when it publishes nothing, "
                    "which is an answer rather than a gap"
    )
    deadline: date | None = Field(
        description="The tender submission deadline. null on an award notice, "
                    "where the procedure is already over"
    )
    days_left: int | None = Field(description="From as_of to the deadline")
    cpv: list[str] = Field(description="Main code first, then the additional ones")
    lots: int


class ScreenRequest(BaseModel):
    notice: str = Field(
        min_length=1,
        max_length=200,
        description="A TED id such as 630081-2026, or a path to a notice in the "
                    "repository",
    )
    as_of: date | None = Field(
        default=None,
        description="Screen as of this day instead of today. The same notice "
                    "asked on the same day must give the same answer, which is "
                    "what makes a screening reproducible",
    )
    model: str | None = Field(default=None, description="Override the default model")
    # v5 because it is the version that was measured best: 99% over three runs
    # against v4's 94%. A default that is not the measured best means the
    # evaluation never reached the thing people actually call.
    prompt: PromptVersion = Field(
        default="v5", description="Which prompt version to use"
    )


class ScreenResponse(BaseModel):
    screening: Screening
    model: str
    guarantee: str = Field(
        description="How the JSON was obtained: schema, json_mode or prompt_only"
    )
    attempts: int = Field(description="1, or 2 when the first answer was rejected")
    tokens_in: int
    tokens_out: int
    cost_usd: float
    seconds: float
