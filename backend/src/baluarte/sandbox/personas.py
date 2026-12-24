"""The sandbox's fictional people, one per role, who sign in without a password (ADR-0023).

Sign-in as a persona exists only in sandbox mode on a database marked as the sandbox's.
"""

from dataclasses import dataclass

from baluarte.auth.roles import Role
from baluarte.auth.settings import AuthSettings, public_url, session_lifetimes
from baluarte.settings import env

ISSUER = "https://sandbox.invalid"
# Where the sandbox's Compose overlay serves it unless BALUARTE_PUBLIC_URL says otherwise.
DEFAULT_URL = "http://127.0.0.1:8088"


@dataclass(frozen=True)
class Persona:
    key: str
    name: str
    title: str
    roles: frozenset[Role]
    description: str

    @property
    def email(self) -> str:
        return f"{self.key}@sandbox.invalid"


PERSONAS: tuple[Persona, ...] = (
    Persona(
        "jordan",
        "Jordan Ellis",
        "Compliance manager",
        frozenset({Role.ADMIN}),
        "Our controls, baselines, changes to request and evidence; holds the administrator role.",
    ),
    Persona(
        "alex",
        "Alex Rivera",
        "Platform administrator",
        frozenset({Role.ADMIN}),
        "Connections, baselines, templates, people and settings.",
    ),
    Persona(
        "morgan",
        "Morgan Lee",
        "Engineering manager",
        frozenset({Role.MANAGER}),
        "Approves the team's time; plans initiatives; sees cost only as aggregates.",
    ),
    Persona(
        "fran",
        "Fran Okafor",
        "Finance manager",
        frozenset({Role.FINANCE}),
        "Rates, CapEx and OpEx, costs, closing and finance reports.",
    ),
    Persona(
        "riley",
        "Riley Brooks",
        "Financial controller",
        frozenset({Role.FINANCE}),
        "Approves what Fran proposes, such as the label map; never their own.",
    ),
    Persona(
        "avery",
        "Avery Chen",
        "Auditor",
        frozenset({Role.AUDITOR}),
        "Controls, the issue register, evidence and audit packages.",
    ),
    Persona(
        "sam",
        "Sam Patel",
        "Security analyst",
        frozenset({Role.ANALYST}),
        "Findings, exceptions and evidence, read-only.",
    ),
    Persona(
        "dana",
        "Dana Kim",
        "Developer",
        frozenset({Role.ANALYST}),
        "Records time on the work; submits timesheets for Morgan to approve.",
    ),
    Persona(
        "omar",
        "Omar Haddad",
        "Site reliability engineer",
        frozenset({Role.ANALYST}),
        "Logs time in GitLab; fixes there what Baluarte finds missing or Morgan asks to correct.",
    ),
)

BY_KEY = {persona.key: persona for persona in PERSONAS}


def auth_settings() -> AuthSettings:
    """Session settings for the sandbox: cookies and lifetimes as usual, and no identity
    provider; people sign in as a persona."""
    idle, lifetime = session_lifetimes()
    return AuthSettings(
        public_url=public_url(env("BALUARTE_PUBLIC_URL") or DEFAULT_URL),
        issuer=ISSUER,
        client_id="sandbox",
        client_secret=None,
        scopes="openid",
        roles_claim="groups",
        group_roles={},
        session_idle=idle,
        session_lifetime=lifetime,
    )
