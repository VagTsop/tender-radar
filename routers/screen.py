"""The screening endpoint."""
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from core.config import settings
from schemas.screen import ScreenRequest, ScreenResponse
from services.llm import LLMError
from services.screen import screen_notice
from services.ted import UnreadableNotice

router = APIRouter(tags=["screen"])


@router.post(
    "/screen",
    summary="Screen a notice against the company profile",
    description="Value, deadline and CPV codes are read from the notice; the "
                "verdict, the blockers and the reasons come from the model. "
                "Nothing is guessed: a notice that publishes no value is "
                "screened with budget_eur null, and an input that cannot be "
                "read returns an error rather than a verdict.",
    response_model=ScreenResponse,
    responses={
        422: {"description": "The input could not be read, so no screening exists"},
        502: {"description": "The model did not produce a usable screening"},
    },
)
async def screen(payload: ScreenRequest) -> ScreenResponse:
    try:
        result = await screen_notice(
            notice=payload.notice,
            as_of=payload.as_of,
            model=payload.model,
            prompt=payload.prompt,
        )
    except UnreadableNotice as exc:
        raise HTTPException(
            status_code=422,
            detail={"error": exc.code, "detail": exc.detail},
        ) from exc
    except LLMError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error": "model_failed", "detail": exc.message},
        ) from exc
    return ScreenResponse(**result)


@router.get(
    "/notices",
    summary="The notices held in the corpus",
    description="Which notices can be screened without fetching anything.",
)
async def notices(
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    ids = sorted(p.stem for p in settings.notices_dir.glob("*.xml"))
    return {"count": len(ids), "limit": limit, "notices": ids[:limit]}
