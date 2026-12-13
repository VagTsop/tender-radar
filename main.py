"""The tender-radar service.

One endpoint does the work: POST /api/v1/screen takes a notice and answers
whether it is worth bidding for. The rest reports what the service is
configured with and what it holds.
"""
from fastapi import FastAPI

from core.config import PROVIDER_KEYS, settings
from routers.screen import router as screen_router

app = FastAPI(
    title="tender-radar",
    version="0.1.0",
    description="Screening Greek public tenders against a company profile.",
)

app.include_router(screen_router, prefix="/api/v1")


@app.get("/api/v1/health", tags=["health"], summary="What is configured")
async def health() -> dict:
    """Which providers have a key, and how much corpus there is.

    The names of configured providers only. A key's value is never read here,
    logged, or returned: knowing that anthropic is configured is what a caller
    needs, and the value is not theirs to see.
    """
    return {
        "status": "ok",
        "default_model": settings.default_model,
        "local_model": settings.local_model,
        "providers_configured": settings.configured_providers(),
        "providers_known": sorted(PROVIDER_KEYS),
        "notices": len(list(settings.notices_dir.glob("*.xml"))),
        "profile": settings.profile_path.name,
    }
