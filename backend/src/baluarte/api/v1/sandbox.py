"""The sandbox's guards and persona sign-in (roadmap M20.1, docs/SANDBOX.md).

``environment_open`` runs before every route but the liveness probe: it refuses to serve while
``BALUARTE_SANDBOX`` and the database's mark disagree. The persona routes exist only in sandbox
mode on a database marked as the sandbox's; elsewhere they answer 404, like any unknown path.
"""

import logging
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.api.v1.ready import optional_engine
from baluarte.auth.dependencies import auth_settings, database
from baluarte.auth.sessions import create_session, revoke_token, upsert_user
from baluarte.sandbox import (
    BANNER,
    SANDBOX_ENVIRONMENT,
    EnvironmentGate,
    database_environment,
    sandbox_mode,
)
from baluarte.sandbox.personas import BY_KEY, ISSUER, PERSONAS
from baluarte.workspaces import default_workspace_id

logger = logging.getLogger(__name__)

# A header a cross-site form cannot send, so another site cannot sign a browser in.
SANDBOX_HEADER = "X-Baluarte-Sandbox"

_gate = EnvironmentGate()


def environment_open(engine: Annotated[Engine | None, Depends(optional_engine)]) -> None:
    """503 while the deployment's setting and the database's mark disagree. Without a configured
    database there is nothing to compare; routes that need one answer 503 themselves."""
    if engine is not None and not _gate.open(engine):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            {
                "code": "environment_mismatch",
                "message": "The deployment and its database disagree about whether this is the "
                "sandbox; see the API log",
            },
        )


def not_in_sandbox() -> None:
    """404 in the sandbox: for routes that only make sense with real accounts or providers."""
    if sandbox_mode():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")


def reading_only_in_sandbox(what: str) -> Callable[[Request], None]:
    """A dependency refusing every change (anything but GET) to ``what`` in the sandbox."""

    def refuse(request: Request) -> None:
        if sandbox_mode() and request.method not in ("GET", "HEAD", "OPTIONS"):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {"code": "sandbox", "message": f"{what} are not available in the sandbox"},
            )

    return refuse


def _sandbox_only(db: Session) -> None:
    if not sandbox_mode() or database_environment(db) != SANDBOX_ENVIRONMENT:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")


router = APIRouter(prefix="/auth/sandbox", tags=["sandbox"])


class PersonaOut(BaseModel):
    key: str
    name: str
    title: str
    roles: list[str]
    description: str


class SandboxOut(BaseModel):
    environment: Literal["sandbox"]
    banner: str
    personas: list[PersonaOut]


class SignIn(BaseModel):
    persona: str = Field(min_length=1, max_length=32)


@router.get("", response_model=SandboxOut, summary="The sandbox's personas (sandbox only)")
def personas(db: Annotated[Session, Depends(database)]) -> SandboxOut:
    _sandbox_only(db)
    return SandboxOut(
        environment="sandbox",
        banner=BANNER,
        personas=[
            PersonaOut(
                key=p.key,
                name=p.name,
                title=p.title,
                roles=sorted(p.roles),
                description=p.description,
            )
            for p in PERSONAS
        ],
    )


@router.post(
    "/sign-in",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Sign in as a sandbox persona (sandbox only)",
    description=f"Requires the `{SANDBOX_HEADER}: 1` header.",
)
def sign_in(
    body: SignIn,
    request: Request,
    db: Annotated[Session, Depends(database)],
    marker: Annotated[str | None, Header(alias=SANDBOX_HEADER)] = None,
) -> Response:
    _sandbox_only(db)
    settings = auth_settings()
    if marker != "1":
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "sandbox_header"})
    persona = BY_KEY.get(body.persona)
    if persona is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "persona"})
    user = upsert_user(
        db,
        ISSUER,
        persona.key,
        email=persona.email,
        display_name=persona.name,
        username=persona.key,
    )
    previous = request.cookies.get(settings.session_cookie)
    if previous:
        revoke_token(db, previous)
    workspace_roles = {default_workspace_id(db): persona.roles}
    token = create_session(db, user, persona.roles, settings, workspace_roles)
    audit.record(
        db,
        actor=f"user:{user.id}",
        action="auth.login",
        resource_type="session",
        details={
            "roles": sorted(persona.roles),
            "workspaces": {str(k): sorted(v) for k, v in workspace_roles.items()},
            "sandbox_persona": persona.key,
        },
    )
    db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.set_cookie(
        settings.session_cookie,
        token,
        max_age=int(settings.session_lifetime.total_seconds()),
        path="/",
        secure=settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )
    return response
