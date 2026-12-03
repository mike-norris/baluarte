"""ASGI application entry point."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from baluarte import __version__
from baluarte.api import v1
from baluarte.auth.settings import deployment_auth_present
from baluarte.configuration import effective
from baluarte.configuration.setup import issue_startup_code_when_ready
from baluarte.sandbox import SandboxRefused, install_outbound_guard, sandbox_mode
from baluarte.settings import configure_logging_from_env, development_mode

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Runs after uvicorn has configured its own loggers, so they are re-routed through ours.
    configure_logging_from_env()
    logger.info("baluarte %s API starting", __version__)
    if development_mode():
        logger.warning(
            "development mode: two-person review may be turned off whatever the compliance "
            "profile; evidence from this instance is not audit evidence"
        )
    if sandbox_mode():
        # Fictional data only: nothing leaves the deployment, and there is no setup code.
        install_outbound_guard()
        logger.warning("sandbox mode: fictional data; outbound calls and real sign-in are refused")
    elif not deployment_auth_present():
        # Until setup completes, each start issues a new setup code and logs it once.
        issue_startup_code_when_ready(lambda: effective.engine_provider())
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Baluarte",
        version=__version__,
        description="Governance and audit evidence for self-managed GitLab.",
        lifespan=lifespan,
    )
    app.include_router(v1.router)

    @app.exception_handler(SandboxRefused)
    async def sandbox_refused(_request: Request, exc: SandboxRefused) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": {"code": "sandbox", "message": str(exc)}},
        )

    return app


app = create_app()
