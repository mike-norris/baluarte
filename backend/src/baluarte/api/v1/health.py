"""Liveness endpoint.

Reports only that the process is serving requests. It does not check PostgreSQL or GitLab,
so a database outage does not restart the container; see /api/v1/ready for that.
"""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from baluarte import __version__
from baluarte.sandbox import environment_name as environment

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str
    # What the deployment says it is (BALUARTE_SANDBOX); the database's mark is checked by
    # every other route.
    environment: Literal["live", "sandbox"]


@router.get("/health", response_model=HealthResponse, summary="Liveness check")
async def health() -> HealthResponse:
    return HealthResponse(status="ok", version=__version__, environment=environment())
