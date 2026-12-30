"""Relational schema. See docs/DATA_MODEL.md.

Status-like columns are text with CHECK constraints rather than PostgreSQL enum types, so adding
a value is a constraint change rather than an enum migration. All timestamps are timezone-aware
and stored in UTC.
"""

from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from baluarte.db.base import Base

VISIBILITIES = ("private", "internal", "public")
NAMESPACE_KINDS = ("group", "user")
INVENTORY_STATES = ("active", "missing", "inaccessible")
JOB_STATES = ("queued", "running", "succeeded", "failed", "cancelled")
COLLECTION_STATUSES = ("ok", "partial", "forbidden", "not_found", "unsupported", "failed")
OUTCOMES = ("pass", "fail", "unknown", "unsupported", "excepted")
TARGET_TYPES = ("instance", "group", "project")
SEVERITIES = ("low", "medium", "high", "critical")
FINDING_STATES = ("open", "resolved", "excepted")
# Change requests (M27.2): kinds that ask someone for something, states and how one was sent.
CHANGE_REQUEST_KINDS = ("setting", "past_activity")
CHANGE_REQUEST_STATES = ("open", "sent", "done", "withdrawn")
CHANGE_REQUEST_CHANNELS = ("text", "export", "gitlab_issue", "github_issue")
EXPORT_STATES = ("queued", "running", "succeeded", "failed")
ROLES = ("admin", "analyst", "auditor", "manager", "finance")
RUN_KINDS = (
    "capabilities",
    "groups",
    "projects",
    "security_policies",
    "changes",
    "labels",
    "time",
    "issues",
)
SECURITY_POLICY_TYPES = (
    "scan_execution",
    "approval",
    "pipeline_execution",
    "vulnerability_management",
)
# Where a discovered security policy lives: its security policy project, or only the group or
# project it is linked to when Baluarte cannot see which policy project that is.
POLICY_ORIGINS = ("policy_project", "linked_source")
RUN_STATUSES = ("running", "succeeded", "partial", "failed")
ANCESTRIES = ("complete", "incomplete")
CAPABILITY_STATUSES = ("not_required", "supported", "unsupported", "unknown")
FINDING_RESOLUTIONS = (
    "passed",
    "no_longer_applies",
    "project_archived",
    "project_excluded",
    "project_removed",
)
# ``replaced``: ended early because its reassessment was approved (roadmap M15.5b).
EXCEPTION_STATES = ("requested", "approved", "rejected", "revoked", "expired", "replaced")
# Longest an exception may last, from its request.
MAX_EXCEPTION_DAYS = 365
# One exception in force, or one fresh request, per project and rule or setting; a reassessment
# waits beside the exception it cites (one at a time, ``uq_*_reassessment``).
EXCEPTION_ACTIVE = "state = 'approved' OR (state = 'requested' AND reassesses_id IS NULL)"
POLICY_CHANGE_KINDS = ("version", "assign", "unassign")
POLICY_CHANGE_STATES = ("proposed", "approved", "rejected")
COMPLIANCE_EXCEPTION_STATES = ("proposed", "approved", "rejected", "revoked")
MAPPING_CHANGE_KINDS = ("map", "unmap", "not_applicable", "manual", "withdraw")
MAPPING_CHANGE_STATES = ("proposed", "active", "rejected", "withdrawn")
MAPPING_FRAMEWORKS = ("soc2", "iso27001", "nist_800_53_moderate")
# Length of a control mapping change's justification, and of its evidence reference.
MIN_JUSTIFICATION = 20
MAX_JUSTIFICATION = 2000
SCOPE_TARGET_TYPES = ("project", "group", "personal_namespaces")
SCOPE_EXCLUSION_STATES = ("proposed", "active", "rejected", "ended")
MAX_EVIDENCE_REF = 500
# The organization's own controls (ADR-0030, M27.3).
OWN_CONTROL_FREQUENCIES = (
    "continuous",
    "weekly",
    "monthly",
    "quarterly",
    "semiannual",
    "annual",
)
OWN_CONTROL_STATUS_KINDS = ("manual", "not_applicable")
OWN_CONTROL_STATES = ("proposed", "active", "rejected", "superseded")
MAX_OWN_CONTROL_KEY = 64
MAX_OWN_CONTROL_NAME = 200
MAX_OWN_CONTROL_DESCRIPTION = 4000
MAX_OWN_CONTROL_OWNER = 200
# Longest a compliance exception may last, from its request, and the length of its texts.
MAX_COMPLIANCE_EXCEPTION_DAYS = 365
MIN_STATEMENT = 10
MAX_STATEMENT = 2000
PLAN_STATES = (
    "draft",
    "submitted",
    "approved",
    "rejected",
    "expired",
    "applying",
    "applied",
    "failed",
)
# Longest a remediation plan stays valid, from its creation, and the most steps it may hold.
MAX_PLAN_HOURS = 72
MAX_PLAN_STEPS = 100
# Sections and secrets that can be stored through the web UI (ADR-0008).
SETTING_KEYS = (
    "oidc",
    "gitlab",
    "governance",
    "operations",
    "audit_shipping",
    "change_evidence",
    "label_write_token",
    "time_tracking",
    "notifications",
    "remediation_write_token",
    "template_write_token",
    "finding_deadlines",
    "github_signin",
)
SECRET_NAMES = (
    "oidc_client_secret",
    "gitlab_token",
    "audit_shipping_es_api_key",
    "audit_shipping_es_password",
    "label_write_token",
    "notifications_smtp_password",
    "notifications_webhook_url",
    "remediation_write_token",
    "template_write_token",
    "github_signin_client_secret",
)
NOTIFICATION_EVENTS = (
    "new_findings",
    "collection_unhealthy",
    "collection_recovered",
    "review_waiting",
    "weekly_digest",
    "findings_overdue",
    "exceptions_expiring",
    "timesheets_missing",
    "control_reviews",
)
# ``owner_email`` goes to one person (``recipient_user_id``) through the email channel.
NOTIFICATION_CHANNELS = ("email", "webhook", "owner_email")
# Where a finding's deadline came from: the severity default, or a person (with a reason).
DUE_SOURCES = ("default", "person")
MAX_ASSIGNMENT_REASON = 2000
DELIVERY_STATUSES = ("pending", "sent", "failed")
BACKUP_STATUSES = ("succeeded", "failed")
CHANGE_KINDS = ("merge_request", "direct_push", "deployment")
CHANGE_OUTCOMES = ("pass", "fail", "unknown")
LABEL_TAXONOMY_STATES = ("proposed", "approved", "rejected")
LABEL_PLAN_STATES = (
    "draft",
    "submitted",
    "approved",
    "rejected",
    "applying",
    "applied",
    "failed",
    "expired",
)
# A label plan is valid this long from its creation, and holds at most this many steps.
LABEL_PLAN_HOURS = 24
MAX_LABEL_PLAN_STEPS = 1000
# An issue plan (ADR-0011) is valid this long, and holds at most this many steps.
ISSUE_PLAN_HOURS = 24
MAX_ISSUE_PLAN_STEPS = 5000
CLOSED_ISSUE_COMMITS = ("merge_request", "mention", "none", "unknown", "not_checked")
# The auditable issue register (roadmap M12, ADR-0015).
REGISTER_CATEGORIES = ("engineering", "security_finding", "exception", "remediation")
REGISTER_DECISIONS = ("include", "exclude")
MIN_REGISTER_REASON = 20
MAX_REGISTER_REASON = 2000
ISSUE_EVIDENCE_STATUSES = ("complete", "partial", "failed")
ISSUE_MAPPING_STATES = ("proposed", "active", "rejected", "withdrawn")
ISSUE_EVIDENCE_KINDS = (
    "description",
    "note",
    "event",
    "link",
    "merge_request",
    "pipeline",
    "release",
    "attachment",
)
MIN_MAPPING_RATIONALE = 20
MAX_MAPPING_RATIONALE = 2000
MIN_ITEM_RATIONALE = 10
MAX_ITEM_RATIONALE = 1000
MAX_PERIOD_NAME = 120
MAX_TAXONOMY_JUSTIFICATION = 2000


def one_of(column: str, values: Iterable[str]) -> CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=f"{column}_allowed")


def sha256_hex(column: str) -> CheckConstraint:
    return CheckConstraint(f"{column} ~ '^[0-9a-f]{{64}}$'", name=f"{column}_sha256")


def pk() -> Mapped[int]:
    return mapped_column(BigInteger, Identity(), primary_key=True)


def utc_now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Workspace(Base):
    """The isolation boundary: an organization's connections and everything built on them
    (ADR-0013)."""

    __tablename__ = "workspace"
    __table_args__ = (
        CheckConstraint("slug ~ '^[a-z0-9][a-z0-9-]{0,62}$'", name="slug_format"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint(
            "group_roles IS NULL OR jsonb_typeof(group_roles) = 'object'",
            name="group_roles_object",
        ),
        CheckConstraint(
            "github_team_roles IS NULL OR jsonb_typeof(github_team_roles) = 'object'",
            name="github_team_roles_object",
        ),
    )

    id: Mapped[int] = pk()
    slug: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    # Identity provider groups per role, {"admin": ["group", ...]}; NULL for the default
    # workspace, which uses the sign-in settings' mapping.
    group_roles: Mapped[dict[str, list[str]] | None] = mapped_column(JSONB)
    # GitHub organization teams per role, the same shape; NULL for the default workspace, which
    # uses the GitHub sign-in settings' teams. Kept apart from group_roles (docs/SIGN_IN.md).
    github_team_roles: Mapped[dict[str, list[str]] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = utc_now()


PROVIDERS = ("gitlab", "github", "bitbucket")
AUTH_KINDS = ("token", "app")
PROVIDER_STATES = ("active", "missing")
MEMBERSHIP_SUBJECTS = ("organization", "team")


class GitLabInstance(Base):
    """A provider connection in a workspace (ADR-0013). Named for its first provider; GitHub
    connections follow in roadmap M13."""

    __tablename__ = "gitlab_instance"
    __table_args__ = (
        one_of("provider", PROVIDERS),
        one_of("auth_kind", AUTH_KINDS),
        CheckConstraint("auth_kind = 'token' OR provider = 'github'", name="app_for_github"),
        CheckConstraint(
            "(auth_kind = 'app') = (app_id IS NOT NULL AND installation_id IS NOT NULL)",
            name="app_identified",
        ),
        CheckConstraint("name IS NULL OR char_length(name) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint("timeout_seconds BETWEEN 1 AND 120", name="timeout_range"),
        CheckConstraint(
            "sync_interval_minutes = 0 OR sync_interval_minutes BETWEEN 15 AND 10080",
            name="interval_range",
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    provider: Mapped[str] = mapped_column(Text, server_default="gitlab")
    # A display name; the URL is shown when it is not set.
    name: Mapped[str | None] = mapped_column(Text)
    # A paused connection is not collected; its data stays.
    paused: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Settings for connections added on the Connections page; the connection configured in the
    # deployment or on the Settings page uses those settings instead.
    timeout_seconds: Mapped[float] = mapped_column(Float, server_default=text("15"))
    sync_interval_minutes: Mapped[int] = mapped_column(Integer, server_default=text("360"))
    # Whether the URL may resolve to a private network address (a self-managed host).
    allow_private_network: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Bitbucket only: an administrator acknowledged the workspace is on a paid plan, where merge
    # checks can block a merge. Bitbucket does not report the plan, so Free is assumed.
    paid_plan: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # How a connection authenticates: a token (both providers) or, for GitHub, an App
    # installation (``app_id`` and ``installation_id``; the private key is sealed like a token).
    auth_kind: Mapped[str] = mapped_column(Text, server_default="token")
    app_id: Mapped[int | None] = mapped_column(BigInteger)
    installation_id: Mapped[int | None] = mapped_column(BigInteger)
    # A removed connection is no longer collected; its data and evidence stay.
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    base_url: Mapped[str] = mapped_column(Text, unique=True)
    version: Mapped[str | None] = mapped_column(Text)
    edition: Mapped[str | None] = mapped_column(Text)
    capability_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = utc_now()


class ProviderTeam(Base):
    """A team in a connection's organization (GitHub; roadmap M13.2), upserted on its provider ID.
    A team no longer listed is ``missing``; its row and history stay."""

    __tablename__ = "provider_team"
    __table_args__ = (
        UniqueConstraint("instance_id", "provider_id"),
        one_of("state", PROVIDER_STATES),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    provider_id: Mapped[int] = mapped_column(BigInteger)
    parent_provider_id: Mapped[int | None] = mapped_column(BigInteger)
    slug: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    privacy: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="active")
    first_seen_at: Mapped[datetime] = utc_now()
    last_seen_at: Mapped[datetime] = utc_now()


WEBHOOK_STATUSES = ("queued", "processed", "ignored", "failed")
WEBHOOK_VIA = ("direct", "relay")


class WebhookDelivery(Base):
    """A webhook delivery a connection accepted (GitHub; roadmap M13.4b), once per delivery ID.

    ``queued`` until a read covers it, then ``processed``; ``ignored`` for an event Baluarte does
    not act on; ``failed`` when its read failed. The body is never stored, only its SHA-256.
    """

    __tablename__ = "webhook_delivery"
    __table_args__ = (
        UniqueConstraint("instance_id", "delivery_id"),
        one_of("status", WEBHOOK_STATUSES),
        one_of("via", WEBHOOK_VIA),
        CheckConstraint("char_length(delivery_id) BETWEEN 1 AND 100", name="delivery_id_length"),
        sha256_hex("body_sha256"),
        Index(
            "ix_webhook_delivery_pending",
            "instance_id",
            "repository_id",
            "received_at",
            postgresql_where=text("status = 'queued'"),
        ),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    delivery_id: Mapped[str] = mapped_column(Text)
    event: Mapped[str] = mapped_column(Text)
    action: Mapped[str | None] = mapped_column(Text)
    repository_id: Mapped[int | None] = mapped_column(BigInteger)
    body_sha256: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    job_id: Mapped[int | None] = mapped_column(BigInteger)
    received_at: Mapped[datetime] = utc_now()
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    # ``direct`` from GitHub, or pulled from the connection's ``relay`` (M22.5).
    via: Mapped[str] = mapped_column(Text, server_default="direct")


class WebhookRelay(Base):
    """Where a connection's webhook deliveries wait outside the network (roadmap M22.5).

    The worker pulls deliveries from ``url`` with the pull token sealed as
    ``connection_relay_token:<instance id>``; ``lease_owner`` and ``lease_until`` keep two workers
    from pulling the same relay at once. The rest says how the last pulls went.
    """

    __tablename__ = "webhook_relay"
    __table_args__ = (
        UniqueConstraint("instance_id"),
        CheckConstraint("url ~ '^https://'", name="https"),
        CheckConstraint(
            "pulled >= 0 AND refused >= 0 AND (waiting IS NULL OR waiting >= 0)", name="counts"
        ),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    url: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()
    next_pull_at: Mapped[datetime] = utc_now()
    lease_owner: Mapped[str | None] = mapped_column(Text)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_pulled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    waiting: Mapped[int | None] = mapped_column(Integer)
    pulled: Mapped[int] = mapped_column(BigInteger, server_default="0")
    refused: Mapped[int] = mapped_column(BigInteger, server_default="0")
    # Why the latest refused delivery was refused, and when: refusals are not recorded.
    last_refused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_refusal: Mapped[str | None] = mapped_column(Text)


class GitHubAppSetup(Base):
    """A GitHub App created and installed from Baluarte (roadmap M22.3).

    Started by *Create the App* with the SHA-256 of the one-time ``state`` sent to GitHub; then
    the App GitHub created once its manifest code is exchanged (``app_id``, ``slug``); then the
    connection made when it is installed (``instance_id``, ``installation_id``). The private key
    and webhook secret are sealed in ``stored_secret`` under the row's id, never here.
    """

    __tablename__ = "github_app_setup"
    __table_args__ = (
        UniqueConstraint("state_sha256"),
        UniqueConstraint("app_id"),
        sha256_hex("state_sha256"),
        CheckConstraint(
            "(app_id IS NULL) = (slug IS NULL) AND (app_id IS NULL) = (created_at IS NULL)",
            name="created_together",
        ),
        CheckConstraint(
            "(instance_id IS NULL) = (installation_id IS NULL) "
            "AND (instance_id IS NULL) = (installed_at IS NULL)",
            name="installed_together",
        ),
        CheckConstraint(
            "instance_id IS NULL OR app_id IS NOT NULL", name="installed_after_created"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    organization: Mapped[str] = mapped_column(Text)
    state_sha256: Mapped[str] = mapped_column(Text)
    requested_by: Mapped[str] = mapped_column(Text)
    requested_at: Mapped[datetime] = utc_now()
    app_id: Mapped[int | None] = mapped_column(BigInteger)
    slug: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    instance_id: Mapped[int | None] = mapped_column(ForeignKey("gitlab_instance.id"))
    installation_id: Mapped[int | None] = mapped_column(BigInteger)
    installed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProviderMembership(Base):
    """Who belongs to the organization (``subject_kind`` ``organization``) or a team, and their
    role there, as last listed (roadmap M13.2). Someone no longer listed is ``missing``."""

    __tablename__ = "provider_membership"
    __table_args__ = (
        UniqueConstraint(
            "instance_id",
            "subject_kind",
            "subject_provider_id",
            "user_provider_id",
            name="uq_provider_membership_member",
        ),
        Index("ix_provider_membership_login", "instance_id", "login"),
        one_of("subject_kind", MEMBERSHIP_SUBJECTS),
        one_of("state", PROVIDER_STATES),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    subject_kind: Mapped[str] = mapped_column(Text)
    subject_provider_id: Mapped[int] = mapped_column(BigInteger)
    user_provider_id: Mapped[int] = mapped_column(BigInteger)
    login: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="active")
    first_seen_at: Mapped[datetime] = utc_now()
    last_seen_at: Mapped[datetime] = utc_now()


class GitLabGroup(Base):
    __tablename__ = "gitlab_group"
    __table_args__ = (
        UniqueConstraint("instance_id", "gitlab_id"),
        Index("ix_gitlab_group_parent", "instance_id", "parent_gitlab_id"),
        one_of("visibility", VISIBILITIES),
        one_of("state", INVENTORY_STATES),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    gitlab_id: Mapped[int] = mapped_column(BigInteger)
    parent_gitlab_id: Mapped[int | None] = mapped_column(BigInteger)
    full_path: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    visibility: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="active")
    first_seen_at: Mapped[datetime] = utc_now()
    last_seen_at: Mapped[datetime] = utc_now()
    # Set when the last attempt to confirm this resource failed; cleared when it is seen again.
    last_error: Mapped[str | None] = mapped_column(Text)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Two-factor enforcement for the group's members; null when GitLab did not report it.
    require_two_factor_authentication: Mapped[bool | None] = mapped_column(Boolean)
    # Hours members have to set up two-factor authentication once it is required.
    two_factor_grace_period: Mapped[int | None] = mapped_column(Integer)


class GitLabProject(Base):
    __tablename__ = "gitlab_project"
    __table_args__ = (
        UniqueConstraint("instance_id", "gitlab_id"),
        Index("ix_gitlab_project_namespace", "instance_id", "namespace_gitlab_id"),
        one_of("visibility", VISIBILITIES),
        one_of("state", INVENTORY_STATES),
        one_of("namespace_kind", NAMESPACE_KINDS),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    gitlab_id: Mapped[int] = mapped_column(BigInteger)
    namespace_gitlab_id: Mapped[int] = mapped_column(BigInteger)
    # A group or a user (personal project); null when unknown, e.g. not yet rediscovered.
    namespace_kind: Mapped[str | None] = mapped_column(Text)
    path_with_namespace: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    visibility: Mapped[str | None] = mapped_column(Text)
    archived: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    default_branch: Mapped[str | None] = mapped_column(Text)
    # Sorted, without duplicates; None until a discovery has read them (migration 0047).
    topics: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    state: Mapped[str] = mapped_column(Text, server_default="active")
    first_seen_at: Mapped[datetime] = utc_now()
    last_seen_at: Mapped[datetime] = utc_now()
    # Set when the last attempt to confirm this resource failed; cleared when it is seen again.
    last_error: Mapped[str | None] = mapped_column(Text)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GitLabSecurityPolicy(Base):
    """A GitLab security policy seen by discovery: current state, rebuilt each complete run.

    One row per policy, keyed by where it lives (``origin_path``) rather than per group it is
    linked to, so a policy project linked to three groups gives one row per policy. The evidence
    is the per-group and per-project observations; this table is the catalogue built from them.
    """

    __tablename__ = "gitlab_security_policy"
    __table_args__ = (
        UniqueConstraint(
            "instance_id",
            "policy_type",
            "origin_path",
            "name",
            name="uq_gitlab_security_policy_key",
        ),
        one_of("policy_type", SECURITY_POLICY_TYPES),
        one_of("origin_kind", POLICY_ORIGINS),
        one_of("state", ("active", "missing")),
        sha256_hex("yaml_digest"),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    policy_type: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    origin_kind: Mapped[str] = mapped_column(Text)
    # The security policy project's path, or for ``linked_source`` the group or project path.
    origin_path: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool | None] = mapped_column(Boolean)
    yaml: Mapped[str | None] = mapped_column(Text)
    yaml_digest: Mapped[str | None] = mapped_column(Text)
    # When GitLab says the policy YAML last changed.
    gitlab_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Normalized policy_scope, and the groups and projects the policy is linked through.
    scope: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    linked_from: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    state: Mapped[str] = mapped_column(Text, server_default="active")
    first_seen_at: Mapped[datetime] = utc_now()
    last_seen_at: Mapped[datetime] = utc_now()
    last_collection_run_id: Mapped[int | None] = mapped_column(ForeignKey("collection_run.id"))


class CollectionJob(Base):
    """Background job, leased by workers. See baluarte.jobs and ADR-0002."""

    __tablename__ = "collection_job"
    __table_args__ = (
        Index("ix_collection_job_claimable", "state", "run_after"),
        Index(
            "ix_collection_job_lease",
            "lease_until",
            postgresql_where=text("state = 'running'"),
        ),
        one_of("state", JOB_STATES),
        CheckConstraint("attempt >= 0", name="attempt_non_negative"),
        CheckConstraint("max_attempts >= 1", name="max_attempts_positive"),
        CheckConstraint("attempt <= max_attempts", name="attempt_within_max"),
        CheckConstraint(
            "(state = 'running') = (lease_owner IS NOT NULL)"
            " AND (state = 'running') = (lease_until IS NOT NULL)",
            name="lease_iff_running",
        ),
    )

    id: Mapped[int] = pk()
    kind: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="queued")
    idempotency_key: Mapped[str] = mapped_column(Text, unique=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    attempt: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, server_default=text("5"))
    run_after: Mapped[datetime] = utc_now()
    lease_owner: Mapped[str | None] = mapped_column(Text)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CollectionRun(Base):
    """One attempt at a collection job, for freshness and error reporting (BAL-015)."""

    __tablename__ = "collection_run"
    __table_args__ = (
        Index("ix_collection_run_kind_started", "instance_id", "kind", "started_at"),
        one_of("kind", RUN_KINDS),
        one_of("status", RUN_STATUSES),
        CheckConstraint(
            "(status = 'running') = (finished_at IS NULL)", name="finished_unless_running"
        ),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    kind: Mapped[str] = mapped_column(Text)
    collection_job_id: Mapped[int | None] = mapped_column(ForeignKey("collection_job.id"))
    # The job attempt this run belongs to; a later attempt closes this run if it was cut short.
    attempt: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, server_default="running")
    started_at: Mapped[datetime] = utc_now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seen: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # Reconciliation outcomes, e.g. {"missing": 1, "unchanged": 2}.
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    error: Mapped[str | None] = mapped_column(Text)


class Policy(Base):
    """An immutable policy version. A changed baseline is a new row with a higher version."""

    __tablename__ = "policy"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name", "version"),
        CheckConstraint("version >= 1", name="version_positive"),
        sha256_hex("yaml_digest"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    name: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer)
    source_yaml: Mapped[str] = mapped_column(Text)
    yaml_digest: Mapped[str] = mapped_column(Text)
    effective_at: Mapped[datetime] = utc_now()
    created_at: Mapped[datetime] = utc_now()


class ConfigurationTemplate(Base):
    """An immutable configuration template version (roadmap M14.1, ADR-0016); a trigger refuses
    any change or deletion. ``extends_id`` is the exact parent version it extends."""

    __tablename__ = "configuration_template"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name", "version"),
        CheckConstraint("version >= 1", name="version_positive"),
        sha256_hex("yaml_digest"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    name: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer)
    source_yaml: Mapped[str] = mapped_column(Text)
    yaml_digest: Mapped[str] = mapped_column(Text)
    extends_id: Mapped[int | None] = mapped_column(ForeignKey("configuration_template.id"))
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()


class TemplateAssignment(Base):
    """One template version pinned to a connection, group or project (roadmap M14.1).

    ``target_id`` is the provider ID of a group or project, or the connection's row ID, as for
    ``PolicyAssignment``. A target holds at most one template; ``overrides`` replace settings for
    it and need ``override_reason``.
    """

    __tablename__ = "template_assignment"
    __table_args__ = (
        UniqueConstraint("instance_id", "target_type", "target_id"),
        Index("ix_template_assignment_template_id", "template_id"),
        one_of("target_type", TARGET_TYPES),
        CheckConstraint(
            "target_type <> 'instance' OR target_id = instance_id", name="instance_target"
        ),
        CheckConstraint(
            "(overrides IS NULL) = (override_reason IS NULL) AND (override_reason IS NULL "
            "OR char_length(override_reason) BETWEEN 20 AND 2000)",
            name="override_reason",
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    template_id: Mapped[int] = mapped_column(ForeignKey("configuration_template.id"))
    target_type: Mapped[str] = mapped_column(Text)
    target_id: Mapped[int] = mapped_column(BigInteger)
    overrides: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    override_reason: Mapped[str | None] = mapped_column(Text)
    # Propose (never apply) a change set fixing drift of the settings this assignment decides.
    auto_remediate: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    assigned_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()


RELEASE_PRESETS = ("merge_request", "release_tag", "release_branch", "custom")


class ReleasePractice(Base):
    """How projects are meant to reach production (release governance RG.2, ADR-0017).

    ``settings`` holds the practice's parameters, validated by ``baluarte.releases.practices``.
    Unlike templates, a practice is edited in place; every change is audited with its values.
    """

    __tablename__ = "release_practice"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name"),
        one_of("preset", RELEASE_PRESETS),
        CheckConstraint("char_length(name) BETWEEN 1 AND 63", name="name_length"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    name: Mapped[str] = mapped_column(Text)
    preset: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()
    updated_by: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = utc_now()


class ReleasePracticeAssignment(Base):
    """One release practice for a connection, group or project; the nearest on a project's path
    decides. ``target_id`` is as for ``TemplateAssignment``."""

    __tablename__ = "release_practice_assignment"
    __table_args__ = (
        UniqueConstraint("instance_id", "target_type", "target_id"),
        Index("ix_release_practice_assignment_practice_id", "practice_id"),
        one_of("target_type", TARGET_TYPES),
        CheckConstraint(
            "target_type <> 'instance' OR target_id = instance_id", name="instance_target"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    practice_id: Mapped[int] = mapped_column(ForeignKey("release_practice.id"))
    target_type: Mapped[str] = mapped_column(Text)
    target_id: Mapped[int] = mapped_column(BigInteger)
    assigned_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()


class TemplateException(Base):
    """A time-limited waiver of one template setting for one project, approved by someone else
    (roadmap M14.2). The same lifecycle and trigger rules as ``PolicyException``; ``setting`` is
    a template setting key such as ``merge_requests.min_approvals``."""

    __tablename__ = "template_exception"
    __table_args__ = (
        Index(
            "uq_template_exception_active",
            "project_id",
            "setting",
            unique=True,
            postgresql_where=text(EXCEPTION_ACTIVE),
        ),
        Index(
            "uq_template_exception_reassessment",
            "reassesses_id",
            unique=True,
            postgresql_where=text("state = 'requested'"),
        ),
        one_of("state", EXCEPTION_STATES),
        CheckConstraint("reassesses_id <> id", name="reassesses_another"),
        CheckConstraint("length(justification) > 0", name="justified"),
        CheckConstraint(
            f"expires_at > requested_at AND expires_at <= requested_at + "
            f"interval '{MAX_EXCEPTION_DAYS * 24} hours'",
            name="expiry_bounded",
        ),
        CheckConstraint(
            "decided_by_user_id IS NULL OR decided_by_user_id <> requested_by_user_id "
            "OR development_decision",
            name="decided_by_another_user",
        ),
        CheckConstraint(
            "NOT development_decision OR decided_by_user_id = requested_by_user_id",
            name="development_decision_by_proposer",
        ),
        CheckConstraint(
            "(decided_at IS NULL) = (decided_by_user_id IS NULL)", name="decision_complete"
        ),
        CheckConstraint(
            "state NOT IN ('approved', 'rejected') OR decided_at IS NOT NULL",
            name="decided_has_decision",
        ),
        CheckConstraint(
            "(state IN ('revoked', 'expired', 'replaced')) = (ended_at IS NOT NULL)",
            name="ended_has_time",
        ),
        CheckConstraint(
            "(state = 'revoked') = (ended_by_user_id IS NOT NULL)", name="revoked_has_user"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"), index=True)
    setting: Mapped[str] = mapped_column(Text)
    justification: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="requested")
    requested_by_user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    requested_at: Mapped[datetime] = utc_now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    development_decision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    ended_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_note: Mapped[str | None] = mapped_column(Text)
    # A reassessment cites the approved exception it would replace (M15.5b).
    reassesses_id: Mapped[int | None] = mapped_column(ForeignKey("template_exception.id"))
    # When its requester and approver were told it expires soon; set once.
    expiry_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


CHANGE_SET_STATES = (
    "proposed",
    "approved",
    "rejected",
    "withdrawn",
    "expired",
    "applying",
    "paused",
    "cancelled",
    "finished",
    "rolling_back",
    "rolled_back",
)
CHANGE_ITEM_STATUSES = (
    "pending",
    "writing",
    "applied",
    "skipped",
    "out_of_date",
    "manual",
    "failed",
    "cancelled",
)
ROLLBACK_STATUSES = ("rolled_back", "not_rolled_back", "failed")
MAX_CHANGE_SET_HOURS = 7 * 24


class TemplateChangeSet(Base):
    """Exact template changes to selected projects, with before and after values from evidence
    (roadmap M14.3, ``baluarte.templates.change_sets``).

    The document, its digest and its counts never change. ``proposed`` becomes ``approved`` or
    ``rejected`` by someone other than the creator; a ``sensitive`` set (one that weakens
    protection or removes access) needs a first approval and then a second by a different
    person. The creator may withdraw a proposed set; ``proposed`` and ``approved`` sets expire at
    ``expires_at``. Approval records the digest reviewed, which must equal the set's. A trigger
    (migration 0040) enforces the transitions, keeps recorded decisions and rejects ``DELETE``.
    """

    __tablename__ = "template_change_set"
    __table_args__ = (
        Index("ix_template_change_set_state", "instance_id", "state", "id"),
        one_of("state", CHANGE_SET_STATES),
        sha256_hex("digest"),
        CheckConstraint("length(title) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("targets >= 1 AND changes >= 1 AND skipped >= 0", name="counts"),
        CheckConstraint(
            f"expires_at > created_at AND expires_at <= created_at + "
            f"interval '{MAX_CHANGE_SET_HOURS} hours'",
            name="expiry_bounded",
        ),
        CheckConstraint(
            "(first_approved_at IS NULL) = (first_approved_by_user_id IS NULL)",
            name="first_approval_complete",
        ),
        CheckConstraint(
            "sensitive OR first_approved_at IS NULL", name="first_approval_when_sensitive"
        ),
        CheckConstraint(
            "(decided_at IS NULL) = (decided_by_user_id IS NULL)", name="decision_complete"
        ),
        CheckConstraint(
            "state IN ('proposed', 'withdrawn') OR decided_at IS NOT NULL "
            "OR (state = 'expired' AND approved_digest IS NULL)",
            name="decided_has_decision",
        ),
        CheckConstraint(
            "state <> 'rejected' OR length(decision_note) > 0", name="rejection_explained"
        ),
        CheckConstraint(
            "state IN ('proposed', 'rejected', 'withdrawn', 'expired') "
            "OR approved_digest IS NOT NULL",
            name="approved_has_digest",
        ),
        CheckConstraint(
            "state IN ('proposed', 'approved', 'rejected', 'withdrawn', 'expired') "
            "OR (apply_started_at IS NOT NULL AND applied_by_user_id IS NOT NULL "
            "AND stage_targets >= 1 AND runs >= 1)",
            name="applying_has_start",
        ),
        CheckConstraint("stage_targets BETWEEN 0 AND targets", name="stage_bounded"),
        CheckConstraint(
            "(state IN ('finished', 'rolled_back')) = (finished_at IS NOT NULL) "
            "OR state = 'rolling_back'",
            name="finished_has_time",
        ),
        CheckConstraint(
            "(cancelled_at IS NULL) = (cancelled_by_user_id IS NULL) "
            "AND (state <> 'cancelled' OR cancelled_at IS NOT NULL)",
            name="cancelled_has_user",
        ),
        CheckConstraint(
            "(state IN ('rolling_back', 'rolled_back')) = (rollback_started_at IS NOT NULL) "
            "AND (rollback_started_at IS NULL) = (rollback_by_user_id IS NULL)",
            name="rollback_has_start",
        ),
        CheckConstraint(
            "state NOT IN ('proposed', 'rejected', 'withdrawn') OR approved_digest IS NULL",
            name="unapproved_has_no_digest",
        ),
        CheckConstraint(
            "approved_digest IS NULL OR approved_digest = digest", name="approval_binds_digest"
        ),
        CheckConstraint(
            "NOT sensitive OR state <> 'approved' OR first_approved_at IS NOT NULL",
            name="sensitive_approved_twice",
        ),
        CheckConstraint(
            "development_decision OR ("
            "(decided_by_user_id IS NULL OR decided_by_user_id <> created_by_user_id) "
            "AND (first_approved_by_user_id IS NULL "
            "OR (first_approved_by_user_id <> created_by_user_id "
            "AND first_approved_by_user_id IS DISTINCT FROM decided_by_user_id)))",
            name="decided_by_others",
        ),
        CheckConstraint(
            "NOT development_decision OR decided_by_user_id = created_by_user_id "
            "OR first_approved_by_user_id = created_by_user_id",
            name="development_decision_by_proposer",
        ),
        CheckConstraint(
            "(state IN ('withdrawn', 'expired')) = (ended_at IS NOT NULL)", name="ended_has_time"
        ),
        CheckConstraint(
            "(created_by_user_id IS NULL) = created_by_system", name="system_or_user_creator"
        ),
        CheckConstraint(
            "NOT (created_by_system AND development_decision)",
            name="system_sets_not_development",
        ),
        CheckConstraint(
            "rationale IS NULL OR length(rationale) BETWEEN 20 AND 2000",
            name="rationale_length",
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    title: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="proposed")
    # The canonical document; ``digest`` is the SHA-256 of its canonical JSON.
    document: Mapped[dict[str, Any]] = mapped_column(JSONB)
    digest: Mapped[str] = mapped_column(Text)
    targets: Mapped[int] = mapped_column(Integer)
    changes: Mapped[int] = mapped_column(Integer)
    skipped: Mapped[int] = mapped_column(Integer)
    sensitive: Mapped[bool] = mapped_column(Boolean)
    # None for a set Baluarte proposed itself (automatic remediation, created_by_system).
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_by_system: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = utc_now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    first_approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    first_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_approval_note: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    approved_digest: Mapped[str | None] = mapped_column(Text)
    # Development mode only: the creator gave an approval (baluarte.settings).
    development_decision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Applying (M14.4): who started it, how many targets the stages allow so far, and how many
    # runs (start, continue, rollback) have been queued.
    applied_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    apply_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stage_targets: Mapped[int] = mapped_column(Integer, server_default="0")
    runs: Mapped[int] = mapped_column(Integer, server_default="0")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rollback_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    rollback_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Why the last run stopped before its stage was done (writes switched off, no token).
    halt_reason: Mapped[str | None] = mapped_column(Text)
    # Why the change is wanted (M14.6): 20 to 2,000 characters, never changed. None only for
    # sets created before migration 0049.
    rationale: Mapped[str | None] = mapped_column(Text)


CHANGE_RUN_KINDS = ("apply", "continue", "rollback")


class TemplateChangeRun(Base):
    """Who started each run that writes to the provider for a change set (roadmap M14.6).

    One row per apply, continue or rollback. Its user is never one of the set's approvers; a
    trigger (migration 0049) refuses the row otherwise, unless ``development_execution``
    (development mode only, ``baluarte.settings``), and refuses any change or ``DELETE``.
    """

    __tablename__ = "template_change_run"
    __table_args__ = (
        Index("ix_template_change_run_change_set", "change_set_id", "id"),
        one_of("kind", CHANGE_RUN_KINDS),
        CheckConstraint("stage_targets IS NULL OR stage_targets >= 1", name="stage_positive"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    change_set_id: Mapped[int] = mapped_column(ForeignKey("template_change_set.id"))
    kind: Mapped[str] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    started_at: Mapped[datetime] = utc_now()
    # The targets the stages allow after an apply or continue; None for a rollback.
    stage_targets: Mapped[int | None] = mapped_column(Integer)
    # Development mode only: an approver of the set started the run.
    development_execution: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class TemplateChangeItem(Base):
    """One change of a template change set and its progress (roadmap M14.4).

    What was approved (project, setting, ``before``, ``after``, ``irreversible``) never changes;
    a trigger (migration 0041) enforces that and rejects ``DELETE``. ``previous`` is the value
    read just before writing, kept for rollback; ``observed`` is what a read showed afterwards.
    """

    __tablename__ = "template_change_item"
    __table_args__ = (
        UniqueConstraint("change_set_id", "position"),
        one_of("status", CHANGE_ITEM_STATUSES),
        CheckConstraint(
            "rollback_status IS NULL OR rollback_status IN "
            "('rolled_back', 'not_rolled_back', 'failed')",
            name="rollback_status_allowed",
        ),
        CheckConstraint(
            "position >= 0 AND target_index >= 0 AND attempts >= 0", name="non_negative"
        ),
        CheckConstraint(
            "(status IN ('pending', 'writing')) = (finished_at IS NULL)", name="finished_has_time"
        ),
        CheckConstraint(
            "(rollback_status IS NULL) = (rolled_back_at IS NULL)", name="rollback_has_time"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    change_set_id: Mapped[int] = mapped_column(ForeignKey("template_change_set.id"))
    position: Mapped[int] = mapped_column(Integer)
    # The target's place in the set's document; stages run targets in this order.
    target_index: Mapped[int] = mapped_column(Integer)
    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"))
    project_gitlab_id: Mapped[int] = mapped_column(BigInteger)
    project_path: Mapped[str] = mapped_column(Text)
    setting: Mapped[str] = mapped_column(Text)
    before: Mapped[Any] = mapped_column(JSONB)
    after: Mapped[Any] = mapped_column(JSONB)
    # Why this change cannot be fully undone, disclosed before applying; None when it can.
    irreversible: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    request_status: Mapped[int | None] = mapped_column(Integer)
    previous: Mapped[Any | None] = mapped_column(JSONB)
    observed: Mapped[Any | None] = mapped_column(JSONB)
    message: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rollback_status: Mapped[str | None] = mapped_column(Text)
    rollback_message: Mapped[str | None] = mapped_column(Text)
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SavedSelection(Base):
    """Named target criteria for change sets (``baluarte.templates.selection``)."""

    __tablename__ = "saved_selection"
    __table_args__ = (
        UniqueConstraint("instance_id", "name"),
        CheckConstraint("length(name) BETWEEN 1 AND 100", name="name_length"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    name: Mapped[str] = mapped_column(Text)
    selection: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()


class PolicyAssignment(Base):
    """Pins one immutable policy version to the instance, a group or a project (BAL-018).

    ``target_id`` is the GitLab ID of a group or project, or the ``gitlab_instance`` row ID for
    the instance. A target holds at most one version of each policy name; how assignments are
    inherited is in ``baluarte.policy.assignments``. A trigger (migration 0006) rejects a
    ``policy_name`` that differs from the name of the version ``policy_id`` refers to.
    """

    __tablename__ = "policy_assignment"
    __table_args__ = (
        UniqueConstraint(
            "instance_id",
            "target_type",
            "target_id",
            "policy_name",
            name="uq_policy_assignment_target_policy_name",
        ),
        Index("ix_policy_assignment_policy_id", "policy_id"),
        one_of("target_type", TARGET_TYPES),
        CheckConstraint(
            "target_type <> 'instance' OR target_id = instance_id", name="instance_target"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    policy_id: Mapped[int] = mapped_column(ForeignKey("policy.id"))
    policy_name: Mapped[str] = mapped_column(Text)
    target_type: Mapped[str] = mapped_column(Text)
    target_id: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = utc_now()


class Observation(Base):
    """Evidence collected from GitLab at a point in time. Rows cannot be updated.

    A row with neither project nor group is an instance-level observation (e.g. capabilities).
    """

    __tablename__ = "observation"
    __table_args__ = (
        Index("ix_observation_project_collected", "project_id", "collected_at"),
        Index("ix_observation_group_collected", "group_id", "collected_at"),
        Index(
            "ix_observation_project_source_ref",
            "project_id",
            "source",
            "source_ref",
            "collected_at",
        ),
        Index(
            "ix_observation_instance_collected",
            "instance_id",
            "source",
            "collected_at",
            postgresql_where=text("project_id IS NULL AND group_id IS NULL"),
        ),
        one_of("collection_status", COLLECTION_STATUSES),
        sha256_hex("payload_digest"),
        CheckConstraint("project_id IS NULL OR group_id IS NULL", name="single_target"),
        CheckConstraint("(payload IS NULL) = (payload_digest IS NULL)", name="payload_has_digest"),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("gitlab_project.id"))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("gitlab_group.id"))
    collection_job_id: Mapped[int | None] = mapped_column(ForeignKey("collection_job.id"))
    collection_run_id: Mapped[int | None] = mapped_column(ForeignKey("collection_run.id"))
    source: Mapped[str] = mapped_column(Text)
    source_ref: Mapped[str | None] = mapped_column(Text)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    collection_status: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    payload_digest: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    retention_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvaluationRun(Base):
    """One attempt at evaluating every project's effective policies (BAL-021)."""

    __tablename__ = "evaluation_run"
    __table_args__ = (
        Index("ix_evaluation_run_started", "instance_id", "started_at"),
        one_of("status", RUN_STATUSES),
        CheckConstraint(
            "(status = 'running') = (finished_at IS NULL)", name="finished_unless_running"
        ),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    collection_job_id: Mapped[int | None] = mapped_column(ForeignKey("collection_job.id"))
    attempt: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, server_default="running")
    started_at: Mapped[datetime] = utc_now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    projects: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # Results by outcome and finding transitions, e.g. {"pass": 3, "opened": 1}.
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    error: Mapped[str | None] = mapped_column(Text)


class Evaluation(Base):
    """Outcome of one rule for one project, linked to the observation it judged.

    Rows cannot be updated. ``pass`` and ``fail`` always reference an observation; ``unknown``
    and ``unsupported`` reference the project's latest observation when there is one.
    """

    __tablename__ = "evaluation"
    __table_args__ = (
        Index("ix_evaluation_policy_rule", "policy_id", "rule_id"),
        Index("ix_evaluation_project_rule", "project_id", "policy_name", "rule_id", "evaluated_at"),
        Index("ix_evaluation_run", "evaluation_run_id"),
        # Trends count each run's results by outcome and severity for a set of projects.
        Index(
            "ix_evaluation_run_outcome", "evaluation_run_id", "outcome", "severity", "project_id"
        ),
        one_of("outcome", OUTCOMES),
        one_of("severity", SEVERITIES),
        one_of("ancestry", ANCESTRIES),
        one_of("capability_status", CAPABILITY_STATUSES),
        CheckConstraint(
            "(outcome = 'unknown') = (cardinality(unknown_reasons) > 0)",
            name="unknown_has_reasons",
        ),
        CheckConstraint(
            "outcome IN ('pass', 'fail', 'excepted') OR observed IS NULL",
            name="observed_only_when_decided",
        ),
        CheckConstraint(
            "outcome NOT IN ('pass', 'fail', 'excepted') OR observation_id IS NOT NULL",
            name="decided_has_evidence",
        ),
        CheckConstraint(
            "(outcome = 'excepted') = (exception_id IS NOT NULL)", name="excepted_has_exception"
        ),
        Index("ix_evaluation_observation_ids", "observation_ids", postgresql_using="gin"),
        sha256_hex("evidence_digest"),
        CheckConstraint(
            "(observation_ids IS NULL) = (evidence_digest IS NULL)",
            name="observation_ids_have_digest",
        ),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"))
    evaluation_run_id: Mapped[int | None] = mapped_column(ForeignKey("evaluation_run.id"))
    observation_id: Mapped[int | None] = mapped_column(ForeignKey("observation.id"), index=True)
    policy_id: Mapped[int] = mapped_column(ForeignKey("policy.id"))
    policy_name: Mapped[str] = mapped_column(Text)
    rule_id: Mapped[str] = mapped_column(Text)
    rule_type: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    # Every reason an unknown result could not be decided, most fundamental first.
    unknown_reasons: Mapped[list[str]] = mapped_column(
        ARRAY(Text), server_default=text("'{}'::text[]")
    )
    expected: Mapped[Any] = mapped_column(JSONB)
    observed: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    source: Mapped[str] = mapped_column(Text)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    capability_name: Mapped[str | None] = mapped_column(Text)
    capability_status: Mapped[str] = mapped_column(Text)
    collection_kind: Mapped[str] = mapped_column(Text)
    collection_status: Mapped[str] = mapped_column(Text)
    collection_last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ancestry: Mapped[str] = mapped_column(Text)
    # The approved exception that waived a failure; set exactly when ``outcome = excepted``.
    exception_id: Mapped[int | None] = mapped_column(ForeignKey("policy_exception.id"))
    evaluated_at: Mapped[datetime] = utc_now()
    # A result judged from many observations (the change rules): every observation it judged,
    # and the SHA-256 of their IDs and payload digests (``baluarte.policy.evaluation.store``).
    # ``observation_id`` then names the project's change-read observation.
    observation_ids: Mapped[list[int] | None] = mapped_column(ARRAY(BigInteger))
    evidence_digest: Mapped[str | None] = mapped_column(Text)


class Finding(Base):
    """A rule a project failed, followed across policy versions until it passes again.

    Keyed by policy name, not version, so a new version of the same baseline continues the
    finding. ``latest_outcome`` is the latest evaluation's outcome: an ``unknown`` result
    never resolves or opens a finding, it only shows that the last check could not decide.
    """

    __tablename__ = "finding"
    __table_args__ = (
        UniqueConstraint("project_id", "policy_name", "rule_id"),
        Index("ix_finding_state", "state", "id"),
        one_of("severity", SEVERITIES),
        one_of("state", FINDING_STATES),
        one_of("latest_outcome", OUTCOMES),
        one_of("resolution", FINDING_RESOLUTIONS),
        CheckConstraint(
            "(state = 'resolved') = (resolved_at IS NOT NULL)", name="resolved_has_time"
        ),
        CheckConstraint(
            "(state = 'resolved') = (resolution IS NOT NULL)", name="resolved_has_resolution"
        ),
        CheckConstraint(
            "(state = 'excepted') = (exception_id IS NOT NULL)", name="excepted_has_exception"
        ),
        one_of("due_source", DUE_SOURCES),
        CheckConstraint("(due_on IS NULL) = (due_source IS NULL)", name="due_has_source"),
        Index(
            "ix_finding_owner", "owner_user_id", postgresql_where=text("owner_user_id IS NOT NULL")
        ),
    )

    id: Mapped[int] = pk()
    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"))
    # The policy version of the latest evaluation.
    policy_id: Mapped[int] = mapped_column(ForeignKey("policy.id"))
    policy_name: Mapped[str] = mapped_column(Text)
    rule_id: Mapped[str] = mapped_column(Text)
    latest_evaluation_id: Mapped[int] = mapped_column(ForeignKey("evaluation.id"))
    latest_outcome: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="open")
    first_seen_at: Mapped[datetime] = utc_now()
    # When an evaluation last found the rule failing.
    last_seen_at: Mapped[datetime] = utc_now()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution: Mapped[str | None] = mapped_column(Text)
    # The exception waiving the failure while ``state = excepted``.
    exception_id: Mapped[int | None] = mapped_column(ForeignKey("policy_exception.id"))
    # Owner and deadline (roadmap M15.5). ``opened_at`` is when it last opened (first seen, or
    # reopened); a default deadline is that day plus the severity's days. ``overdue_notified_on``
    # is the deadline an overdue notice was last sent for, so each deadline is notified once.
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    opened_at: Mapped[datetime] = utc_now()
    due_on: Mapped[date | None] = mapped_column(Date)
    due_source: Mapped[str | None] = mapped_column(Text)
    overdue_notified_on: Mapped[date | None] = mapped_column(Date)


class FindingAssignment(Base):
    """A person changing a finding's owner or deadline, with a reason. Rows never change."""

    __tablename__ = "finding_assignment"
    __table_args__ = (
        Index("ix_finding_assignment_finding", "finding_id", "id"),
        CheckConstraint(
            f"length(reason) BETWEEN 1 AND {MAX_ASSIGNMENT_REASON}", name="reason_length"
        ),
    )

    id: Mapped[int] = pk()
    finding_id: Mapped[int] = mapped_column(ForeignKey("finding.id"))
    previous_owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    previous_due_on: Mapped[date | None] = mapped_column(Date)
    due_on: Mapped[date | None] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text)
    changed_by: Mapped[str] = mapped_column(Text)
    changed_by_user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    changed_at: Mapped[datetime] = utc_now()


class PolicyException(Base):
    """A time-limited waiver of one rule for one project, approved by someone else.

    ``requested`` becomes ``approved`` or ``rejected``; ``requested`` or ``approved`` becomes
    ``revoked``, or ``expired`` once ``expires_at`` has passed. A trigger enforces those
    transitions, keeps what was requested unchanged and rejects ``DELETE``; the audit trail
    records who did each. An approved exception whose ``expires_at`` has passed is in force no
    longer, whether or not its row has been marked ``expired`` yet.
    """

    __tablename__ = "policy_exception"
    __table_args__ = (
        Index(
            "uq_policy_exception_active",
            "project_id",
            "policy_name",
            "rule_id",
            unique=True,
            postgresql_where=text(EXCEPTION_ACTIVE),
        ),
        Index(
            "uq_policy_exception_reassessment",
            "reassesses_id",
            unique=True,
            postgresql_where=text("state = 'requested'"),
        ),
        one_of("state", EXCEPTION_STATES),
        CheckConstraint("reassesses_id <> id", name="reassesses_another"),
        CheckConstraint("length(justification) > 0", name="justified"),
        CheckConstraint(
            f"expires_at > requested_at AND expires_at <= requested_at + "
            f"interval '{MAX_EXCEPTION_DAYS * 24} hours'",
            name="expiry_bounded",
        ),
        CheckConstraint(
            "decided_by_user_id IS NULL OR decided_by_user_id <> requested_by_user_id "
            "OR development_decision",
            name="decided_by_another_user",
        ),
        CheckConstraint(
            "NOT development_decision OR decided_by_user_id = requested_by_user_id",
            name="development_decision_by_proposer",
        ),
        CheckConstraint(
            "(decided_at IS NULL) = (decided_by_user_id IS NULL)", name="decision_complete"
        ),
        CheckConstraint(
            "state NOT IN ('approved', 'rejected') OR decided_at IS NOT NULL",
            name="decided_has_decision",
        ),
        CheckConstraint(
            "(state IN ('revoked', 'expired', 'replaced')) = (ended_at IS NOT NULL)",
            name="ended_has_time",
        ),
        CheckConstraint(
            "(state = 'revoked') = (ended_by_user_id IS NOT NULL)", name="revoked_has_user"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"), index=True)
    policy_name: Mapped[str] = mapped_column(Text)
    rule_id: Mapped[str] = mapped_column(Text)
    justification: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="requested")
    requested_by_user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    requested_at: Mapped[datetime] = utc_now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    # Development mode only: the proposer decided their own item (baluarte.settings).
    development_decision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    # Set when revoked (with the user) or expired (by the system).
    ended_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_note: Mapped[str | None] = mapped_column(Text)
    # A reassessment cites the approved exception it would replace (M15.5b).
    reassesses_id: Mapped[int | None] = mapped_column(ForeignKey("policy_exception.id"))
    # When its requester and approver were told it expires soon; set once.
    expiry_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PolicyChange(Base):
    """A change to the baselines in force: a new version, an assignment or an unassignment.

    ``policy`` and ``policy_assignment`` hold only what is in force. A change made while review
    is required (the ``governance`` setting) is ``proposed`` and changes nothing until someone
    other than the proposer approves it; then it is applied and records its result
    (``policy_id`` of the new version, ``assignment_id`` of the new assignment). While review is
    not required a change is applied at once and recorded ``approved`` with the proposer as
    approver and ``self_approved`` set. Rows from before migration 0015 are ``migrated``.

    A trigger allows only ``proposed`` -> ``approved`` | ``rejected``, keeps what was proposed
    unchanged and rejects ``DELETE``. User IDs are recorded values, like ``audit_event.actor``,
    and are not foreign keys.
    """

    __tablename__ = "policy_change"
    __table_args__ = (
        Index(
            "uq_policy_change_proposed_version",
            "workspace_id",
            "policy_name",
            unique=True,
            postgresql_where=text("state = 'proposed' AND kind = 'version'"),
        ),
        Index(
            "uq_policy_change_proposed_target",
            "instance_id",
            "target_type",
            "target_id",
            "policy_name",
            unique=True,
            postgresql_where=text("state = 'proposed' AND kind <> 'version'"),
        ),
        Index("ix_policy_change_policy_id", "policy_id"),
        Index("ix_policy_change_assignment_id", "assignment_id"),
        one_of("kind", POLICY_CHANGE_KINDS),
        one_of("state", POLICY_CHANGE_STATES),
        CheckConstraint(
            "kind <> 'version' OR (source_yaml IS NOT NULL AND yaml_digest IS NOT NULL "
            "AND instance_id IS NULL AND target_type IS NULL AND target_id IS NULL "
            "AND assignment_id IS NULL)",
            name="version_shape",
        ),
        CheckConstraint(
            "kind = 'version' OR (source_yaml IS NULL AND yaml_digest IS NULL "
            "AND instance_id IS NOT NULL AND target_type IS NOT NULL AND target_id IS NOT NULL "
            "AND policy_id IS NOT NULL)",
            name="assignment_shape",
        ),
        CheckConstraint("kind <> 'unassign' OR assignment_id IS NOT NULL", name="unassign_names"),
        CheckConstraint(
            "state <> 'approved' OR kind <> 'version' OR policy_id IS NOT NULL",
            name="approved_version_has_result",
        ),
        CheckConstraint(
            "state <> 'approved' OR kind <> 'assign' OR assignment_id IS NOT NULL",
            name="approved_assignment_has_result",
        ),
        CheckConstraint(
            "target_type IS NULL OR target_type IN ('instance', 'group', 'project')",
            name="target_type_allowed",
        ),
        CheckConstraint(
            "yaml_digest IS NULL OR yaml_digest ~ '^[0-9a-f]{64}$'", name="yaml_digest_sha256"
        ),
        CheckConstraint(
            "(state = 'proposed') = (decided_at IS NULL)", name="decided_unless_proposed"
        ),
        CheckConstraint("(decided_at IS NULL) = (decided_by IS NULL)", name="decision_complete"),
        CheckConstraint(
            "migrated OR (proposed_by_user_id IS NOT NULL "
            "AND (decided_at IS NULL) = (decided_by_user_id IS NULL))",
            name="users_recorded",
        ),
        CheckConstraint(
            "NOT review_required OR decided_by_user_id IS NULL "
            "OR decided_by_user_id <> proposed_by_user_id OR development_decision",
            name="decided_by_another_user",
        ),
        CheckConstraint(
            "NOT development_decision OR decided_by_user_id = proposed_by_user_id",
            name="development_decision_by_proposer",
        ),
        CheckConstraint("review_required OR state = 'approved'", name="unreviewed_is_applied"),
        CheckConstraint(
            "self_approved = (NOT review_required AND NOT migrated)",
            name="self_approved_when_unreviewed",
        ),
        CheckConstraint(
            "NOT self_approved OR decided_by_user_id = proposed_by_user_id",
            name="self_approved_by_proposer",
        ),
        CheckConstraint("NOT migrated OR NOT review_required", name="migrated_unreviewed"),
        CheckConstraint(
            "state <> 'rejected' OR length(decision_note) > 0", name="rejection_explained"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    kind: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    policy_name: Mapped[str] = mapped_column(Text)
    # version: the proposed source; set on approval, policy_id is the version it became.
    source_yaml: Mapped[str | None] = mapped_column(Text)
    yaml_digest: Mapped[str | None] = mapped_column(Text)
    # The latest version in force when the change was proposed, for comparison.
    base_version: Mapped[int | None] = mapped_column(Integer)
    # assign: the version to pin; unassign: the version pinned.
    policy_id: Mapped[int | None] = mapped_column(ForeignKey("policy.id"))
    instance_id: Mapped[int | None] = mapped_column(ForeignKey("gitlab_instance.id"))
    target_type: Mapped[str | None] = mapped_column(Text)
    target_id: Mapped[int | None] = mapped_column(BigInteger)
    # unassign: the assignment to remove; assign: set on approval to the assignment made.
    # Not a foreign key: assignments are deleted when removed or replaced.
    assignment_id: Mapped[int | None] = mapped_column(BigInteger)
    review_required: Mapped[bool] = mapped_column(Boolean)
    self_approved: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    migrated: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    proposed_by: Mapped[str] = mapped_column(Text)
    proposed_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    proposed_at: Mapped[datetime] = utc_now()
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    # Development mode only: the proposer decided their own item (baluarte.settings).
    development_decision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)


class FrameworkVersion(Base):
    """An edition of a framework (roadmap M15.1, docs/EVIDENCE_MANAGEMENT.md): its publisher, a
    licence note and whether the catalogue may carry the publisher's control text. One version
    per framework is ``current``; a new one is added beside the old, and records keep the version
    they were made against. Only ``current`` ever changes, and nothing is deleted (a trigger)."""

    __tablename__ = "framework_version"
    __table_args__ = (
        UniqueConstraint("framework", "version"),
        Index(
            "uq_framework_version_current",
            "framework",
            unique=True,
            postgresql_where=text("current"),
        ),
        one_of("framework", MAPPING_FRAMEWORKS),
        CheckConstraint("length(version) BETWEEN 1 AND 40", name="version_length"),
    )

    id: Mapped[int] = pk()
    framework: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    edition: Mapped[str] = mapped_column(Text)
    publisher: Mapped[str] = mapped_column(Text)
    licence_note: Mapped[str] = mapped_column(Text)
    text_redistributable: Mapped[bool] = mapped_column(Boolean)
    current: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    added_at: Mapped[datetime] = utc_now()


FRAMEWORK_TEXT_SOURCES = ("baluarte", "publisher")


class FrameworkControl(Base):
    """A control of a framework version. ``title`` is Baluarte's paraphrase (``text_source``
    ``baluarte``) unless the version's licence allows the publisher's text. Never changed or
    deleted (a trigger)."""

    __tablename__ = "framework_control"
    __table_args__ = (
        UniqueConstraint("framework_version_id", "control_id"),
        one_of("text_source", FRAMEWORK_TEXT_SOURCES),
    )

    id: Mapped[int] = pk()
    framework_version_id: Mapped[int] = mapped_column(ForeignKey("framework_version.id"))
    control_id: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    area: Mapped[str] = mapped_column(Text)
    text_source: Mapped[str] = mapped_column(Text, server_default="baluarte")


MAX_CONTROL_DESCRIPTION = 4000


class FrameworkControlDescription(Base):
    """An organization's own description of a control, for its own use; never part of the
    built-in catalogue. The latest row for a control is in force (an empty one clears it); none
    is changed or deleted (a trigger)."""

    __tablename__ = "framework_control_description"
    __table_args__ = (
        Index(
            "ix_framework_control_description_control",
            "workspace_id",
            "framework_control_id",
            "id",
        ),
        CheckConstraint(
            f"length(description) BETWEEN 0 AND {MAX_CONTROL_DESCRIPTION}",
            name="description_length",
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"))
    framework_control_id: Mapped[int] = mapped_column(ForeignKey("framework_control.id"))
    description: Mapped[str] = mapped_column(Text)
    added_by: Mapped[str] = mapped_column(Text)
    added_by_user_id: Mapped[int] = mapped_column(BigInteger)
    added_at: Mapped[datetime] = utc_now()


EVIDENCE_ITEM_KINDS = ("file", "reference")
EVIDENCE_ITEM_STATES = ("draft", "submitted", "accepted", "rejected")
EVIDENCE_CHECK_STATUSES = ("reachable", "unreachable")
# Bounds of an evidence item's text, and the largest file it may carry (25 MiB).
EVIDENCE_TITLE = (3, 200)
MAX_EVIDENCE_DESCRIPTION = 4000
MAX_EVIDENCE_URL = 2000
MAX_EVIDENCE_FILE_BYTES = 25 * 1024 * 1024


class EvidenceItem(Base):
    """Evidence a person adds (roadmap M15.2, docs/EVIDENCE_MANAGEMENT.md#evidence-items-m152):
    an uploaded file (stored once in ``captured_file`` by its SHA-256) or a reference to a
    document elsewhere, with the controls it supports, the period it covers and how long it
    stays fresh (``valid_until``).

    ``draft`` -> ``submitted`` -> ``accepted`` or ``rejected``, reviewed by someone other than
    whoever added it (development mode excepted, recorded in ``development_review``). A trigger
    lets a draft change and be deleted, a submitted item only be decided, and a decided item
    change only in its reference check and, through retention, lose its file; a correction is a
    new item that ``supersedes`` an accepted one.
    """

    __tablename__ = "evidence_item"
    __table_args__ = (
        Index("ix_evidence_item_workspace", "workspace_id", "state", "id"),
        one_of("kind", EVIDENCE_ITEM_KINDS),
        one_of("state", EVIDENCE_ITEM_STATES),
        one_of("check_status", EVIDENCE_CHECK_STATUSES),
        sha256_hex("file_sha256"),
        sha256_hex("check_sha256"),
        sha256_hex("removed_sha256"),
        CheckConstraint(
            f"length(title) BETWEEN {EVIDENCE_TITLE[0]} AND {EVIDENCE_TITLE[1]}",
            name="title_length",
        ),
        CheckConstraint(
            f"length(description) <= {MAX_EVIDENCE_DESCRIPTION}", name="description_length"
        ),
        CheckConstraint(
            f"url IS NULL OR (length(url) <= {MAX_EVIDENCE_URL} AND url ~ '^https?://')",
            name="url_form",
        ),
        CheckConstraint("(kind = 'reference') = (url IS NOT NULL)", name="reference_has_url"),
        CheckConstraint(
            "kind = 'file' OR (file_sha256 IS NULL AND file_removed_at IS NULL)",
            name="file_only_for_files",
        ),
        CheckConstraint(
            "state = 'draft' OR kind = 'reference' OR file_sha256 IS NOT NULL "
            "OR file_removed_at IS NOT NULL",
            name="submitted_with_file",
        ),
        CheckConstraint(
            f"size_bytes IS NULL OR size_bytes BETWEEN 1 AND {MAX_EVIDENCE_FILE_BYTES}",
            name="size_bounds",
        ),
        CheckConstraint(
            "period_start IS NULL OR period_end IS NULL OR period_end >= period_start",
            name="period_order",
        ),
        CheckConstraint(
            "(state IN ('accepted', 'rejected')) = (reviewed_at IS NOT NULL) "
            "AND (reviewed_at IS NULL) = (reviewed_by_user_id IS NULL)",
            name="reviewed_when_decided",
        ),
        CheckConstraint(
            "(state = 'draft') = (submitted_at IS NULL)", name="submitted_unless_draft"
        ),
        CheckConstraint(
            "reviewed_by_user_id IS NULL OR reviewed_by_user_id <> added_by_user_id "
            "OR development_review",
            name="reviewed_by_another_user",
        ),
        CheckConstraint(
            "NOT development_review OR reviewed_by_user_id = added_by_user_id",
            name="development_review_by_adder",
        ),
        CheckConstraint(
            "state <> 'rejected' OR length(review_note) > 0", name="rejection_explained"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"))
    kind: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, server_default="")
    owner_user_id: Mapped[int] = mapped_column(BigInteger)
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    valid_until: Mapped[date | None] = mapped_column(Date)
    # Visible only to reviewers (``evidence:review``) and whoever added it.
    restricted: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    state: Mapped[str] = mapped_column(Text, server_default="draft")
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("evidence_item.id"))
    file_sha256: Mapped[str | None] = mapped_column(ForeignKey("captured_file.sha256"))
    filename: Mapped[str | None] = mapped_column(Text)
    content_type: Mapped[str | None] = mapped_column(Text)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    # Set when retention removed the file; its SHA-256 stays in ``removed_sha256``.
    file_removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_sha256: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    check_status: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    check_http_status: Mapped[int | None] = mapped_column(Integer)
    check_sha256: Mapped[str | None] = mapped_column(Text)
    added_by: Mapped[str] = mapped_column(Text)
    added_by_user_id: Mapped[int] = mapped_column(BigInteger)
    added_at: Mapped[datetime] = utc_now()
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[str | None] = mapped_column(Text)
    reviewed_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    development_review: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


EVIDENCE_CAPTURE_METHODS = ("snapshot", "page")


class EvidenceCapture(Base):
    """How Baluarte made a file evidence item's file (M27.5, ADR-0030): a ``snapshot`` of a
    project's settings as last read, or one frame of a ``page`` a person shared, with the address
    they confirmed. Written with the item while it is a draft, never changed, and removed only
    with a draft (a trigger).
    """

    __tablename__ = "evidence_capture"
    __table_args__ = (
        one_of("method", EVIDENCE_CAPTURE_METHODS),
        CheckConstraint("(method = 'page') = (page_url IS NOT NULL)", name="page_has_url"),
        CheckConstraint(
            "(method = 'snapshot') = (project_id IS NOT NULL)", name="snapshot_has_project"
        ),
        CheckConstraint(
            f"page_url IS NULL OR (length(page_url) <= {MAX_EVIDENCE_URL} AND page_url ~ '^https?://')",
            name="page_url_form",
        ),
    )

    evidence_item_id: Mapped[int] = mapped_column(
        ForeignKey("evidence_item.id", ondelete="CASCADE"), primary_key=True
    )
    method: Mapped[str] = mapped_column(Text)
    # What was captured, as shown: the project's path, or the page's title.
    subject: Mapped[str] = mapped_column(Text)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("gitlab_project.id"))
    page_url: Mapped[str | None] = mapped_column(Text)
    # A snapshot's observations: id, source, source_ref, collected_at, status, payload_digest.
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    captured_at: Mapped[datetime] = utc_now()


class EvidenceItemControl(Base):
    """A control an evidence item supports, in a framework version. Added or removed only while
    the item is a draft (a trigger)."""

    __tablename__ = "evidence_item_control"
    __table_args__ = (
        UniqueConstraint("evidence_item_id", "framework_control_id"),
        Index("ix_evidence_item_control_control", "framework_control_id"),
    )

    id: Mapped[int] = pk()
    evidence_item_id: Mapped[int] = mapped_column(
        ForeignKey("evidence_item.id", ondelete="CASCADE")
    )
    framework_control_id: Mapped[int] = mapped_column(ForeignKey("framework_control.id"))


ASSESSMENT_CONCLUSIONS = ("effective", "partially_effective", "not_effective", "not_tested")
ASSESSMENT_STATES = ("draft", "submitted", "approved", "rejected")
CITATION_KINDS = ("evidence_item", "observation", "change_record", "change_set", "control_status")
ASSESSMENT_NARRATIVE = (20, 8000)
MAX_CITATION_RATIONALE = 2000


class ControlAssessment(Base):
    """A person's conclusion about a control for a period (roadmap M15.3,
    docs/EVIDENCE_MANAGEMENT.md#control-assessments-m153), kept apart from automated results.

    ``draft`` -> ``submitted`` -> ``approved`` or ``rejected`` by a reviewer other than the
    assessor (development mode excepted, recorded in ``development_review``); only an approved
    assessment counts. A trigger lets a draft change and be deleted, a submitted assessment only
    be decided, and nothing change after; a later assessment ``supersedes`` an approved one.
    """

    __tablename__ = "control_assessment"
    __table_args__ = (
        Index("ix_control_assessment_control", "workspace_id", "framework_control_id", "id"),
        Index("ix_control_assessment_own_control", "workspace_id", "own_control_id", "id"),
        CheckConstraint(
            "(framework_control_id IS NULL) <> (own_control_id IS NULL) "
            "AND (own_control_id IS NULL) = (own_control_version_id IS NULL)",
            name="one_control",
        ),
        one_of("conclusion", ASSESSMENT_CONCLUSIONS),
        one_of("state", ASSESSMENT_STATES),
        CheckConstraint(
            f"length(narrative) BETWEEN {ASSESSMENT_NARRATIVE[0]} AND {ASSESSMENT_NARRATIVE[1]}",
            name="narrative_length",
        ),
        CheckConstraint("period_end >= period_start", name="period_order"),
        CheckConstraint(
            "(state IN ('approved', 'rejected')) = (reviewed_at IS NOT NULL) "
            "AND (reviewed_at IS NULL) = (reviewed_by_user_id IS NULL)",
            name="reviewed_when_decided",
        ),
        CheckConstraint(
            "(state = 'draft') = (submitted_at IS NULL)", name="submitted_unless_draft"
        ),
        CheckConstraint(
            "reviewed_by_user_id IS NULL OR reviewed_by_user_id <> assessor_user_id "
            "OR development_review",
            name="reviewed_by_another_user",
        ),
        CheckConstraint(
            "NOT development_review OR reviewed_by_user_id = assessor_user_id",
            name="development_review_by_assessor",
        ),
        CheckConstraint(
            "state <> 'rejected' OR length(review_note) > 0", name="rejection_explained"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"))
    # A framework control, or an own control with its version in force when the assessment was
    # started (M27.3): exactly one.
    framework_control_id: Mapped[int | None] = mapped_column(ForeignKey("framework_control.id"))
    own_control_id: Mapped[int | None] = mapped_column(ForeignKey("own_control.id"))
    own_control_version_id: Mapped[int | None] = mapped_column(ForeignKey("own_control_version.id"))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    conclusion: Mapped[str] = mapped_column(Text)
    narrative: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="draft")
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("control_assessment.id"))
    assessor: Mapped[str] = mapped_column(Text)
    assessor_user_id: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = utc_now()
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[str | None] = mapped_column(Text)
    reviewed_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    development_review: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class AssessmentCitation(Base):
    """One piece of evidence an assessment cites, with why: an accepted evidence item, a
    collected observation, a change on a default branch, a template change set, or the control's
    automated status as it stood (``snapshot``). ``digest`` fixes what was cited: the item's file
    or check SHA-256, the observation's (or the change's observation's) payload digest, the change
    set's digest, or the snapshot's. Added or removed only while the assessment is a draft (a
    trigger); retention keeps cited observations and changes, and the files of evidence items
    cited by an assessment still in force."""

    __tablename__ = "assessment_citation"
    __table_args__ = (
        Index("ix_assessment_citation_assessment", "assessment_id", "id"),
        one_of("kind", CITATION_KINDS),
        CheckConstraint(
            f"length(rationale) BETWEEN 1 AND {MAX_CITATION_RATIONALE}", name="rationale_length"
        ),
        CheckConstraint(
            "(kind = 'evidence_item') = (evidence_item_id IS NOT NULL) "
            "AND (kind = 'observation') = (observation_id IS NOT NULL) "
            "AND (kind = 'change_record') = (change_record_id IS NOT NULL) "
            "AND (kind = 'change_set') = (change_set_id IS NOT NULL) "
            "AND (kind = 'control_status') = (snapshot IS NOT NULL)",
            name="one_target",
        ),
    )

    id: Mapped[int] = pk()
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("control_assessment.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(Text)
    evidence_item_id: Mapped[int | None] = mapped_column(ForeignKey("evidence_item.id"))
    observation_id: Mapped[int | None] = mapped_column(ForeignKey("observation.id"))
    change_record_id: Mapped[int | None] = mapped_column(ForeignKey("change_record.id"))
    change_set_id: Mapped[int | None] = mapped_column(ForeignKey("template_change_set.id"))
    snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    digest: Mapped[str | None] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text)
    cited_at: Mapped[datetime] = utc_now()


class ControlMappingChange(Base):
    """An organization's change to the control mapping, with its justification.

    ``map`` and ``unmap`` add a rule type to a control or remove a default pair;
    ``not_applicable`` scopes a control out and ``manual`` records that it is met outside GitLab,
    both until ``review_by``; ``withdraw`` ends the active change ``supersedes_id``. A
    ``not_applicable`` or ``manual`` change may also supersede the control's current one, to
    renew it. Made while review is required (the ``governance`` setting) a change is
    ``proposed`` until someone other than the proposer approves it (``active``) or rejects it;
    otherwise it is ``active`` at once with ``self_approved`` set. The change it supersedes
    becomes ``withdrawn`` when it takes effect.

    A trigger allows only ``proposed`` -> ``active`` | ``rejected`` and ``active`` ->
    ``withdrawn``, changes nothing but the decision, and rejects ``DELETE``. User IDs are
    recorded values, like ``audit_event.actor``, and are not foreign keys.
    """

    __tablename__ = "control_mapping_change"
    __table_args__ = (
        Index(
            "uq_control_mapping_change_open",
            "framework",
            "control_id",
            "kind",
            text("coalesce(rule_type, '')"),
            unique=True,
            postgresql_where=text(
                "state IN ('proposed', 'active') AND kind <> 'withdraw' AND supersedes_id IS NULL"
            ),
        ),
        Index(
            "uq_control_mapping_change_withdraw",
            "supersedes_id",
            unique=True,
            postgresql_where=text("state IN ('proposed', 'active') AND supersedes_id IS NOT NULL"),
        ),
        Index("ix_control_mapping_change_control", "framework", "control_id", "id"),
        one_of("kind", MAPPING_CHANGE_KINDS),
        one_of("state", MAPPING_CHANGE_STATES),
        one_of("framework", MAPPING_FRAMEWORKS),
        CheckConstraint(
            f"length(justification) BETWEEN {MIN_JUSTIFICATION} AND {MAX_JUSTIFICATION}",
            name="justification_length",
        ),
        CheckConstraint(
            f"evidence_ref IS NULL OR length(evidence_ref) BETWEEN 1 AND {MAX_EVIDENCE_REF}",
            name="evidence_ref_length",
        ),
        CheckConstraint(
            "(rule_type IS NOT NULL) = (kind IN ('map', 'unmap'))", name="rule_type_for_pairs"
        ),
        CheckConstraint(
            "(review_by IS NOT NULL) = (kind IN ('not_applicable', 'manual'))",
            name="review_by_for_status",
        ),
        CheckConstraint("kind <> 'manual' OR evidence_ref IS NOT NULL", name="manual_has_evidence"),
        CheckConstraint(
            "kind <> 'withdraw' OR supersedes_id IS NOT NULL", name="withdraw_names_change"
        ),
        CheckConstraint(
            "supersedes_id IS NULL OR kind IN ('withdraw', 'not_applicable', 'manual')",
            name="supersedes_allowed",
        ),
        CheckConstraint(
            "(state = 'proposed') = (decided_at IS NULL)", name="decided_unless_proposed"
        ),
        CheckConstraint(
            "(decided_at IS NULL) = (decided_by IS NULL) "
            "AND (decided_at IS NULL) = (decided_by_user_id IS NULL)",
            name="decision_complete",
        ),
        CheckConstraint(
            "NOT review_required OR decided_by_user_id IS NULL "
            "OR decided_by_user_id <> proposed_by_user_id OR development_decision",
            name="decided_by_another_user",
        ),
        CheckConstraint(
            "NOT development_decision OR decided_by_user_id = proposed_by_user_id",
            name="development_decision_by_proposer",
        ),
        CheckConstraint(
            "review_required OR state IN ('active', 'withdrawn')", name="unreviewed_is_applied"
        ),
        CheckConstraint(
            "self_approved = NOT review_required", name="self_approved_when_unreviewed"
        ),
        CheckConstraint(
            "NOT self_approved OR decided_by_user_id = proposed_by_user_id",
            name="self_approved_by_proposer",
        ),
        CheckConstraint(
            "state <> 'rejected' OR length(decision_note) > 0", name="rejection_explained"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    framework: Mapped[str] = mapped_column(Text)
    control_id: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    # map and unmap: the rule type added to or removed from the control.
    rule_type: Mapped[str | None] = mapped_column(Text)
    justification: Mapped[str] = mapped_column(Text)
    # Where the evidence for a manual or not-applicable control is kept.
    evidence_ref: Mapped[str | None] = mapped_column(Text)
    # not_applicable and manual: the last day the change counts without being renewed.
    review_by: Mapped[date | None] = mapped_column(Date)
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("control_mapping_change.id"))
    state: Mapped[str] = mapped_column(Text)
    review_required: Mapped[bool] = mapped_column(Boolean)
    self_approved: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # The catalogue version (``baluarte.controls.catalogue.MAPPING_VERSION``) proposed against.
    mapping_version: Mapped[str] = mapped_column(Text)
    # The framework version the change was made against; never changes (a trigger).
    framework_version_id: Mapped[int] = mapped_column(ForeignKey("framework_version.id"))
    proposed_by: Mapped[str] = mapped_column(Text)
    proposed_by_user_id: Mapped[int] = mapped_column(BigInteger)
    proposed_at: Mapped[datetime] = utc_now()
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    # Development mode only: the proposer decided their own item (baluarte.settings).
    development_decision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)


class ScopeExclusion(Base):
    """A project, a group or every personal-namespace project taken out of monitoring.

    Excluded projects stay in the inventory but are not evaluated or read in detail
    (``baluarte.scope``). Rows proposed together share ``batch_id`` and are decided together.
    Made while review is required (the ``governance`` setting) a row is ``proposed`` until
    someone other than the proposer approves (``active``) or rejects the batch; otherwise it is
    ``active`` at once with ``self_approved`` set. Ending an exclusion (``ended``) brings the
    projects back into monitoring and needs its own justification, but no second person.

    A trigger allows only ``proposed`` -> ``active`` | ``rejected`` and ``active`` -> ``ended``,
    changes nothing but the decision or the end, and rejects ``DELETE``. ``target_id`` is the
    GitLab ID (null for ``personal_namespaces``); ``target_path`` is its path when proposed.
    User IDs are recorded values, like ``audit_event.actor``, and are not foreign keys.
    """

    __tablename__ = "scope_exclusion"
    __table_args__ = (
        Index(
            "uq_scope_exclusion_open",
            "instance_id",
            "target_type",
            text("coalesce(target_id, 0)"),
            unique=True,
            postgresql_where=text("state IN ('proposed', 'active')"),
        ),
        Index("ix_scope_exclusion_batch", "batch_id"),
        Index("ix_scope_exclusion_state", "instance_id", "state"),
        one_of("target_type", SCOPE_TARGET_TYPES),
        one_of("state", SCOPE_EXCLUSION_STATES),
        CheckConstraint(
            "(target_id IS NULL) = (target_type = 'personal_namespaces')",
            name="target_id_unless_personal",
        ),
        CheckConstraint(
            f"length(justification) BETWEEN {MIN_JUSTIFICATION} AND {MAX_JUSTIFICATION}",
            name="justification_length",
        ),
        CheckConstraint(
            f"end_justification IS NULL OR length(end_justification) "
            f"BETWEEN {MIN_JUSTIFICATION} AND {MAX_JUSTIFICATION}",
            name="end_justification_length",
        ),
        CheckConstraint(
            "(state = 'proposed') = (decided_at IS NULL)", name="decided_unless_proposed"
        ),
        CheckConstraint(
            "(decided_at IS NULL) = (decided_by IS NULL) "
            "AND (decided_at IS NULL) = (decided_by_user_id IS NULL)",
            name="decision_complete",
        ),
        CheckConstraint("(state = 'ended') = (ended_at IS NOT NULL)", name="ended_when_ended"),
        CheckConstraint(
            "(ended_at IS NULL) = (ended_by IS NULL) "
            "AND (ended_at IS NULL) = (ended_by_user_id IS NULL) "
            "AND (ended_at IS NULL) = (end_justification IS NULL)",
            name="end_complete",
        ),
        CheckConstraint(
            "NOT review_required OR decided_by_user_id IS NULL "
            "OR decided_by_user_id <> proposed_by_user_id OR development_decision",
            name="decided_by_another_user",
        ),
        CheckConstraint(
            "NOT development_decision OR decided_by_user_id = proposed_by_user_id",
            name="development_decision_by_proposer",
        ),
        CheckConstraint(
            "review_required OR state IN ('active', 'ended')", name="unreviewed_is_applied"
        ),
        CheckConstraint(
            "self_approved = NOT review_required", name="self_approved_when_unreviewed"
        ),
        CheckConstraint(
            "NOT self_approved OR decided_by_user_id = proposed_by_user_id",
            name="self_approved_by_proposer",
        ),
        CheckConstraint(
            "state <> 'rejected' OR length(decision_note) > 0", name="rejection_explained"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    target_type: Mapped[str] = mapped_column(Text)
    target_id: Mapped[int | None] = mapped_column(BigInteger)
    target_path: Mapped[str | None] = mapped_column(Text)
    batch_id: Mapped[str] = mapped_column(Text)
    justification: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    review_required: Mapped[bool] = mapped_column(Boolean)
    self_approved: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    proposed_by: Mapped[str] = mapped_column(Text)
    proposed_by_user_id: Mapped[int] = mapped_column(BigInteger)
    proposed_at: Mapped[datetime] = utc_now()
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    # Development mode only: the proposer decided their own item (baluarte.settings).
    development_decision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_justification: Mapped[str | None] = mapped_column(Text)


class ChangeRecord(Base):
    """One change on a project's default branch: a merged merge request, a direct push, or a
    successful deployment to a production environment (``baluarte.changes``).

    What was read about it is an observation; ``observation_id`` names the latest one, and the
    earlier ones stay as its history (same project, source and ``source_ref``). ``outcome`` and
    ``reasons`` are derived from that observation with the default review and pipeline checks.
    A trigger lets an update change only those columns, ``complete`` and ``updated_at``.
    ``sha`` is the commit on the default branch (the merge or squash commit when there is one)
    or the deployed commit; ``shas`` every commit that identifies the change.
    """

    __tablename__ = "change_record"
    __table_args__ = (
        Index("ix_change_record_project_changed", "project_id", "changed_at"),
        Index("ix_change_record_instance_changed", "instance_id", "changed_at"),
        Index("ix_change_record_observation", "observation_id"),
        Index(
            "uq_change_record_merge_request",
            "project_id",
            "iid",
            unique=True,
            postgresql_where=text("kind = 'merge_request'"),
        ),
        Index(
            "uq_change_record_direct_push",
            "project_id",
            "sha",
            unique=True,
            postgresql_where=text("kind = 'direct_push'"),
        ),
        Index(
            "uq_change_record_deployment",
            "project_id",
            "deployment_id",
            unique=True,
            postgresql_where=text("kind = 'deployment'"),
        ),
        one_of("kind", CHANGE_KINDS),
        one_of("outcome", CHANGE_OUTCOMES),
        one_of("review_outcome", CHANGE_OUTCOMES),
        CheckConstraint(
            "(kind = 'merge_request') = (iid IS NOT NULL)", name="iid_for_merge_requests"
        ),
        CheckConstraint(
            "(kind = 'deployment') = (deployment_id IS NOT NULL)",
            name="deployment_id_for_deployments",
        ),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"))
    kind: Mapped[str] = mapped_column(Text)
    iid: Mapped[int | None] = mapped_column(BigInteger)
    deployment_id: Mapped[int | None] = mapped_column(BigInteger)
    sha: Mapped[str] = mapped_column(Text)
    shas: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    # Merged, committed or deployed.
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    observation_id: Mapped[int] = mapped_column(ForeignKey("observation.id"))
    outcome: Mapped[str] = mapped_column(Text)
    reasons: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    # False when part of it could not be read for a passing reason; it is read again.
    complete: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    # The review check alone (approvals, no direct push), for review rates; null for a
    # deployment, or for a change recorded before it was kept.
    review_outcome: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()
    updated_at: Mapped[datetime] = utc_now()


MAX_POST_MERGE_NOTE = 2000


class PostMergeReview(Base):
    """A review of a change after it merged without the review its baseline requires (M32.3,
    ADR-0035). ``reviewer_usernames`` are the reviewer's provider usernames when they recorded
    it, checked against the author and merger. One per change; append-only (trigger)."""

    __tablename__ = "post_merge_review"
    __table_args__ = (
        UniqueConstraint("change_record_id"),
        Index("ix_post_merge_review_project", "project_id", "reviewed_at"),
        CheckConstraint(f"length(note) BETWEEN 1 AND {MAX_POST_MERGE_NOTE}", name="note_length"),
        sha256_hex("digest"),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"))
    change_record_id: Mapped[int] = mapped_column(ForeignKey("change_record.id"))
    reviewer: Mapped[str] = mapped_column(Text)
    reviewer_user_id: Mapped[int] = mapped_column(BigInteger)
    reviewer_usernames: Mapped[list[str]] = mapped_column(JSONB)
    note: Mapped[str] = mapped_column(Text)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    digest: Mapped[str] = mapped_column(Text)


class ChangeCursor(Base):
    """How far a project's changes have been read, so each collection reads only what is new.

    ``history_since`` is where its change history starts: the first collection's look-back.
    """

    __tablename__ = "change_cursor"

    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"), primary_key=True)
    history_since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_merged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_commit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_deployed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = utc_now()


class ComplianceException(Base):
    """A recorded, time-limited departure from the operating profile.

    While one is in force (``approved`` and before ``expires_on``, UTC) a control it names may be
    unmet: a setting may be saved below the profile's minimum, and the posture shows the control
    ``excepted`` rather than ``not_met``. Made while two-person review is required (the
    ``governance`` setting) it is ``proposed`` until someone other than the requester approves
    it; otherwise it is ``approved`` at once with ``self_approved`` set.

    A trigger allows only ``proposed`` -> ``approved`` | ``rejected`` | ``revoked`` and
    ``approved`` -> ``revoked``, keeps the request and the decision unchanged, and rejects
    ``DELETE``. User IDs are recorded values, like ``audit_event.actor``.
    """

    __tablename__ = "compliance_exception"
    __table_args__ = (
        Index("ix_compliance_exception_control", "control_id", "state"),
        Index(
            "uq_compliance_exception_proposed",
            "control_id",
            unique=True,
            postgresql_where=text("state = 'proposed'"),
        ),
        one_of("state", COMPLIANCE_EXCEPTION_STATES),
        CheckConstraint("control_id ~ '^[a-z][a-z0-9-]{0,63}$'", name="control_id_format"),
        CheckConstraint(
            f"length(justification) BETWEEN {MIN_STATEMENT} AND {MAX_STATEMENT}",
            name="justification_length",
        ),
        CheckConstraint(
            "expires_on > (requested_at AT TIME ZONE 'UTC')::date AND expires_on <= "
            f"(requested_at AT TIME ZONE 'UTC')::date + {MAX_COMPLIANCE_EXCEPTION_DAYS}",
            name="expiry_bounded",
        ),
        CheckConstraint(
            "state NOT IN ('approved', 'rejected') OR decided_at IS NOT NULL",
            name="decided_has_decision",
        ),
        CheckConstraint("state <> 'proposed' OR decided_at IS NULL", name="proposed_undecided"),
        CheckConstraint(
            "(decided_at IS NULL) = (decided_by IS NULL) "
            "AND (decided_at IS NULL) = (decided_by_user_id IS NULL)",
            name="decision_complete",
        ),
        CheckConstraint(
            "(state = 'revoked') = (revoked_at IS NOT NULL) "
            "AND (revoked_at IS NULL) = (revoked_by IS NULL) "
            "AND (revoked_at IS NULL) = (revoked_by_user_id IS NULL)",
            name="revocation_complete",
        ),
        CheckConstraint(
            "NOT review_required OR decided_by_user_id IS NULL "
            "OR decided_by_user_id <> requested_by_user_id OR development_decision",
            name="decided_by_another_user",
        ),
        CheckConstraint(
            "NOT development_decision OR decided_by_user_id = requested_by_user_id",
            name="development_decision_by_proposer",
        ),
        CheckConstraint("self_approved = NOT review_required", name="self_approved_unreviewed"),
        CheckConstraint(
            "NOT self_approved OR (decided_by_user_id = requested_by_user_id "
            "AND state IN ('approved', 'revoked'))",
            name="self_approved_by_requester",
        ),
        CheckConstraint(
            "state <> 'rejected' OR length(decision_note) > 0", name="rejection_explained"
        ),
    )

    id: Mapped[int] = pk()
    # A control in baluarte.compliance.catalogue; not a foreign key, the catalogue is code.
    control_id: Mapped[str] = mapped_column(Text)
    justification: Mapped[str] = mapped_column(Text)
    # The first UTC day it is no longer in force.
    expires_on: Mapped[date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(Text)
    review_required: Mapped[bool] = mapped_column(Boolean)
    self_approved: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    requested_by: Mapped[str] = mapped_column(Text)
    requested_by_user_id: Mapped[int] = mapped_column(BigInteger)
    requested_at: Mapped[datetime] = utc_now()
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    # Development mode only: the proposer decided their own item (baluarte.settings).
    development_decision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    revoked_by: Mapped[str | None] = mapped_column(Text)
    revoked_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ComplianceAttestation(Base):
    """An administrator's statement that a control Baluarte cannot observe is in place.

    Current until ``expires_at``; a newer one replaces it. Rows cannot be updated or deleted.
    """

    __tablename__ = "compliance_attestation"
    __table_args__ = (
        Index("ix_compliance_attestation_control", "control_id", "attested_at"),
        CheckConstraint("control_id ~ '^[a-z][a-z0-9-]{0,63}$'", name="control_id_format"),
        CheckConstraint(
            f"length(statement) BETWEEN {MIN_STATEMENT} AND {MAX_STATEMENT}",
            name="statement_length",
        ),
        CheckConstraint("expires_at > attested_at", name="expires_after_attested"),
    )

    id: Mapped[int] = pk()
    control_id: Mapped[str] = mapped_column(Text)
    statement: Mapped[str] = mapped_column(Text)
    attested_by: Mapped[str] = mapped_column(Text)
    attested_by_user_id: Mapped[int] = mapped_column(BigInteger)
    attested_at: Mapped[datetime] = utc_now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RemediationPlan(Base):
    """A remediation plan (BAL-031, BAL-032): the GitLab changes that would fix open findings.

    The plan document and its digest never change. ``draft`` becomes ``submitted`` (by its
    creator), then ``approved`` or ``rejected`` by someone else; ``draft``, ``submitted`` or
    ``approved`` becomes ``expired`` once ``expires_at`` has passed. Approval records the digest
    the approver reviewed, which must equal the plan's. An approved plan becomes ``applying``
    when someone applies it before it expires, then ``applied`` or ``failed``; ``progress``
    holds each step's outcome. A trigger enforces the transitions, keeps the plan and the
    decision unchanged and rejects ``DELETE``.
    """

    __tablename__ = "remediation_plan"
    __table_args__ = (
        Index("ix_remediation_plan_state", "instance_id", "state", "id"),
        one_of("state", PLAN_STATES),
        sha256_hex("plan_digest"),
        CheckConstraint(
            f"expires_at > created_at AND expires_at <= created_at + "
            f"interval '{MAX_PLAN_HOURS} hours'",
            name="expiry_bounded",
        ),
        CheckConstraint(f"steps BETWEEN 1 AND {MAX_PLAN_STEPS}", name="steps_bounded"),
        CheckConstraint("skipped >= 0", name="skipped_non_negative"),
        CheckConstraint(
            "decided_by_user_id IS NULL OR decided_by_user_id <> created_by_user_id "
            "OR development_decision",
            name="decided_by_another_user",
        ),
        CheckConstraint(
            "NOT development_decision OR decided_by_user_id = created_by_user_id",
            name="development_decision_by_proposer",
        ),
        CheckConstraint(
            "(decided_at IS NULL) = (decided_by_user_id IS NULL)", name="decision_complete"
        ),
        CheckConstraint(
            "state NOT IN ('approved', 'rejected', 'applying', 'applied', 'failed') "
            "OR decided_at IS NOT NULL",
            name="decided_has_decision",
        ),
        CheckConstraint(
            "state NOT IN ('submitted', 'approved', 'rejected', 'applying', 'applied', 'failed') "
            "OR submitted_at IS NOT NULL",
            name="submitted_has_time",
        ),
        CheckConstraint(
            "state NOT IN ('approved', 'applying', 'applied', 'failed') "
            "OR approved_digest IS NOT NULL",
            name="approved_has_digest",
        ),
        CheckConstraint(
            "state NOT IN ('draft', 'submitted', 'rejected') OR approved_digest IS NULL",
            name="unapproved_has_no_digest",
        ),
        CheckConstraint(
            "approved_digest IS NULL OR approved_digest = plan_digest",
            name="approval_binds_digest",
        ),
        CheckConstraint("(state = 'expired') = (ended_at IS NOT NULL)", name="expired_has_time"),
        CheckConstraint(
            "state NOT IN ('applying', 'applied', 'failed') "
            "OR (apply_started_at IS NOT NULL AND applied_by_user_id IS NOT NULL)",
            name="applying_has_start",
        ),
        CheckConstraint(
            "(state IN ('applied', 'failed')) = (finished_at IS NOT NULL)",
            name="finished_has_time",
        ),
        CheckConstraint("(state = 'failed') = (failure IS NOT NULL)", name="failure_explained"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    state: Mapped[str] = mapped_column(Text, server_default="draft")
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The canonical plan document; ``plan_digest`` is the SHA-256 of its canonical JSON.
    plan: Mapped[dict[str, Any]] = mapped_column(JSONB)
    plan_digest: Mapped[str] = mapped_column(Text)
    steps: Mapped[int] = mapped_column(Integer)
    skipped: Mapped[int] = mapped_column(Integer)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    # Development mode only: the proposer decided their own item (baluarte.settings).
    development_decision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    # The digest the approver reviewed; equal to ``plan_digest`` when approved.
    approved_digest: Mapped[str | None] = mapped_column(Text)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    applied_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    apply_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_step: Mapped[int | None] = mapped_column(Integer)
    failure: Mapped[str | None] = mapped_column(Text)
    # One entry per step: its status, the write's HTTP status and the verification.
    progress: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )


class LabelTaxonomy(Base):
    """A version of the label taxonomy (``baluarte.labels.taxonomy``), proposed or decided.

    The taxonomy in force is the latest ``approved`` version by ``decided_at``. A version is
    reviewed like a baseline change: while review is required it waits ``proposed`` for someone
    other than its proposer; otherwise it is approved at once by its proposer, ``self_approved``.
    A trigger lets an update only decide a proposed version, and rejects ``DELETE``.
    """

    __tablename__ = "label_taxonomy"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "instance_id", "version", name="uq_label_taxonomy_version"
        ),
        Index(
            "uq_label_taxonomy_proposed",
            "workspace_id",
            "instance_id",
            unique=True,
            postgresql_where=text("state = 'proposed'"),
        ),
        Index("ix_label_taxonomy_decided", "instance_id", "state", "decided_at"),
        one_of("state", LABEL_TAXONOMY_STATES),
        sha256_hex("yaml_digest"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            f"justification IS NULL OR length(justification) <= {MAX_TAXONOMY_JUSTIFICATION}",
            name="justification_length",
        ),
        CheckConstraint(
            "(state = 'proposed') = (decided_at IS NULL)", name="decided_unless_proposed"
        ),
        CheckConstraint(
            "(decided_at IS NULL) = (decided_by IS NULL) "
            "AND (decided_at IS NULL) = (decided_by_user_id IS NULL)",
            name="decision_complete",
        ),
        CheckConstraint(
            "NOT review_required OR decided_by_user_id IS NULL "
            "OR decided_by_user_id <> proposed_by_user_id OR development_decision",
            name="decided_by_another_user",
        ),
        CheckConstraint(
            "NOT development_decision OR decided_by_user_id = proposed_by_user_id",
            name="development_decision_by_proposer",
        ),
        CheckConstraint("review_required OR state = 'approved'", name="unreviewed_is_approved"),
        CheckConstraint(
            "self_approved = NOT review_required", name="self_approved_when_unreviewed"
        ),
        CheckConstraint(
            "state <> 'rejected' OR length(decision_note) > 0", name="rejection_explained"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(Text)
    source_yaml: Mapped[str] = mapped_column(Text)
    yaml_digest: Mapped[str] = mapped_column(Text)
    justification: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    review_required: Mapped[bool] = mapped_column(Boolean)
    self_approved: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    proposed_by: Mapped[str] = mapped_column(Text)
    proposed_by_user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    proposed_at: Mapped[datetime] = utc_now()
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    # Development mode only: the proposer decided their own item (baluarte.settings).
    development_decision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)


class LabelPlan(Base):
    """A dry-run label plan (``baluarte.labels.plans``) and, once approved, its application.

    The plan document, its digest and the taxonomy it was built for never change. ``draft`` ->
    ``submitted`` -> ``approved`` or ``rejected``; ``approved`` -> ``applying`` -> ``applied`` or
    ``failed``; ``draft``, ``submitted`` and ``approved`` become ``expired`` after ``expires_at``.
    ``progress`` holds each step's outcome as it is applied. A trigger keeps the plan unchanged
    and rejects ``DELETE``.
    """

    __tablename__ = "label_plan"
    __table_args__ = (
        Index("ix_label_plan_state", "instance_id", "state", "id"),
        one_of("state", LABEL_PLAN_STATES),
        sha256_hex("plan_digest"),
        CheckConstraint(
            f"expires_at > created_at AND expires_at <= created_at + "
            f"interval '{LABEL_PLAN_HOURS} hours'",
            name="expiry_bounded",
        ),
        CheckConstraint(
            f"steps BETWEEN 0 AND {MAX_LABEL_PLAN_STEPS} AND manual >= 0 AND steps + manual >= 1",
            name="steps_bounded",
        ),
        CheckConstraint(
            "NOT review_required OR decided_by_user_id IS NULL "
            "OR decided_by_user_id <> created_by_user_id OR development_decision",
            name="decided_by_another_user",
        ),
        CheckConstraint(
            "NOT development_decision OR decided_by_user_id = created_by_user_id",
            name="development_decision_by_proposer",
        ),
        CheckConstraint(
            "(decided_at IS NULL) = (decided_by_user_id IS NULL)", name="decision_complete"
        ),
        CheckConstraint(
            "state NOT IN ('approved', 'rejected', 'applying', 'applied', 'failed') "
            "OR decided_at IS NOT NULL",
            name="decided_has_decision",
        ),
        CheckConstraint(
            "state NOT IN ('approved', 'applying', 'applied', 'failed') "
            "OR approved_digest = plan_digest",
            name="approval_binds_digest",
        ),
        CheckConstraint(
            "state NOT IN ('draft', 'submitted', 'rejected') OR approved_digest IS NULL",
            name="unapproved_has_no_digest",
        ),
        CheckConstraint(
            "state NOT IN ('applying', 'applied', 'failed') OR apply_started_at IS NOT NULL",
            name="applying_has_start",
        ),
        CheckConstraint(
            "(state IN ('applied', 'failed', 'expired')) = (finished_at IS NOT NULL)",
            name="finished_has_time",
        ),
        CheckConstraint("(state = 'failed') = (failure IS NOT NULL)", name="failure_explained"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    taxonomy_id: Mapped[int] = mapped_column(ForeignKey("label_taxonomy.id"))
    state: Mapped[str] = mapped_column(Text, server_default="draft")
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The canonical plan document; ``plan_digest`` is the SHA-256 of its canonical JSON.
    plan: Mapped[dict[str, Any]] = mapped_column(JSONB)
    plan_digest: Mapped[str] = mapped_column(Text)
    steps: Mapped[int] = mapped_column(Integer)
    manual: Mapped[int] = mapped_column(Integer)
    review_required: Mapped[bool] = mapped_column(Boolean)
    self_approved: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    # Development mode only: the proposer decided their own item (baluarte.settings).
    development_decision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    # The digest the approver reviewed; equal to ``plan_digest`` once approved.
    approved_digest: Mapped[str | None] = mapped_column(Text)
    applied_by: Mapped[str | None] = mapped_column(Text)
    apply_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_step: Mapped[int | None] = mapped_column(Integer)
    failure: Mapped[str | None] = mapped_column(Text)
    # One entry per step reached: its status, the write's HTTP status and the verification.
    progress: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )


class ClosedIssue(Base):
    """A closed issue as last read, for the time rules on closed issues (ADR-0011).

    ``commits`` says what links the issue to code: ``merge_request`` (a merge request closes it
    or is linked to it), ``mention`` (a commit or merge request mentions it in a system note),
    ``none``, ``unknown`` while that could not be read, or ``not_checked`` when no rule needs it
    (time was logged). ``commits_for`` is the
    ``issue_updated_at`` it was determined for, so it is checked again after the issue changes.
    A reopened issue's row is removed.
    """

    __tablename__ = "closed_issue"
    __table_args__ = (
        Index("ix_closed_issue_instance", "instance_id"),
        Index("ix_closed_issue_observation", "observation_id"),
        one_of("commits", CLOSED_ISSUE_COMMITS),
    )

    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"), primary_key=True)
    issue_iid: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    issue_type: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    web_url: Mapped[str | None] = mapped_column(Text)
    labels: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    estimate_seconds: Mapped[int] = mapped_column(Integer)
    spent_seconds: Mapped[int] = mapped_column(Integer)
    merge_requests_count: Mapped[int] = mapped_column(Integer)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    issue_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    commits: Mapped[str] = mapped_column(Text)
    commits_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    observation_id: Mapped[int] = mapped_column(ForeignKey("observation.id"))
    read_at: Mapped[datetime] = utc_now()


class RegisterIssue(Base):
    """A project issue as last read, for the auditable issue register (ADR-0015).

    Every issue type GitLab lists (issues, incidents, tasks, test cases) is kept, in any state, for
    the projects of workspaces that have a register. ``opened_at``, ``source_updated_at`` and
    ``closed_at`` are GitLab's timestamps; ``read_at`` is when Baluarte read it, and
    ``observation_id`` the read that recorded it.
    """

    __tablename__ = "register_issue"
    __table_args__ = (
        Index("ix_register_issue_instance", "instance_id"),
        Index("ix_register_issue_observation", "observation_id"),
        Index("ix_register_issue_labels", "labels", postgresql_using="gin"),
    )

    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"), primary_key=True)
    issue_iid: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    gitlab_id: Mapped[int | None] = mapped_column(BigInteger)
    issue_type: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str | None] = mapped_column(Text)
    labels: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    author: Mapped[str | None] = mapped_column(Text)
    assignees: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    milestone: Mapped[str | None] = mapped_column(Text)
    web_url: Mapped[str | None] = mapped_column(Text)
    confidential: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    observation_id: Mapped[int] = mapped_column(ForeignKey("observation.id"))
    read_at: Mapped[datetime] = utc_now()


class IssueEvidence(Base):
    """The latest evidence capture of an auditable issue (roadmap M12.2, ADR-0015).

    ``observation_id`` is the capture itself: one observation holding the issue, its comments,
    history, links, merge requests, releases and attachments, with a status per source.
    ``captured_for`` is the issue's ``source_updated_at`` it was taken for; ``status`` is
    ``complete`` when every source was read, ``partial`` when some were not (``gaps`` says which),
    and ``failed`` when the issue itself could not be read.
    """

    __tablename__ = "issue_evidence"
    __table_args__ = (
        Index("ix_issue_evidence_instance", "instance_id"),
        Index("ix_issue_evidence_observation", "observation_id"),
        one_of("status", ISSUE_EVIDENCE_STATUSES),
    )

    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"), primary_key=True)
    issue_iid: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    observation_id: Mapped[int] = mapped_column(ForeignKey("observation.id"))
    status: Mapped[str] = mapped_column(Text)
    gaps: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    captured_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    captured_at: Mapped[datetime] = utc_now()


class CapturedFile(Base):
    """A file captured as evidence, stored once by its SHA-256 however many records cite it.

    Rows are never updated or deleted by the application. The content type is the one GitLab
    sent, kept for the record; files are always served as downloads.
    """

    __tablename__ = "captured_file"
    __table_args__ = (
        sha256_hex("sha256"),
        CheckConstraint("size_bytes = octet_length(content)", name="size_matches"),
    )

    sha256: Mapped[str] = mapped_column(Text, primary_key=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    content_type: Mapped[str | None] = mapped_column(Text)
    content: Mapped[bytes] = mapped_column(LargeBinary)
    captured_at: Mapped[datetime] = utc_now()


class IssueControlMapping(Base):
    """An auditable issue mapped to a framework control (roadmap M12.3,
    ``baluarte.register.mapping``), with a rationale and the capture it rests on.

    Review follows the ``governance`` setting like ``control_mapping_change``: ``proposed`` until
    someone other than the proposer approves it (``active``) or rejects it, or ``active`` at once
    with ``self_approved``. A revision supersedes an active mapping, which is ``withdrawn`` when
    the revision takes effect; an active mapping may also be withdrawn with a reason. A trigger
    allows only those transitions, changes nothing that was proposed, and rejects ``DELETE``.
    """

    __tablename__ = "issue_control_mapping"
    __table_args__ = (
        Index(
            "uq_issue_control_mapping_open",
            "workspace_id",
            "project_id",
            "issue_iid",
            "framework",
            "control_id",
            unique=True,
            postgresql_where=text("state IN ('proposed', 'active') AND supersedes_id IS NULL"),
        ),
        Index(
            "uq_issue_control_mapping_revision",
            "supersedes_id",
            unique=True,
            postgresql_where=text("state IN ('proposed', 'active') AND supersedes_id IS NOT NULL"),
        ),
        Index("ix_issue_control_mapping_issue", "project_id", "issue_iid"),
        Index("ix_issue_control_mapping_control", "framework", "control_id"),
        Index("ix_issue_control_mapping_workspace", "workspace_id", "state"),
        one_of("state", ISSUE_MAPPING_STATES),
        one_of("framework", MAPPING_FRAMEWORKS),
        CheckConstraint(
            f"length(rationale) BETWEEN {MIN_MAPPING_RATIONALE} AND {MAX_MAPPING_RATIONALE}",
            name="rationale_length",
        ),
        CheckConstraint(
            "(state = 'withdrawn') = (withdrawn_at IS NOT NULL)", name="withdrawn_when_ended"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"))
    issue_iid: Mapped[int] = mapped_column(BigInteger)
    framework: Mapped[str] = mapped_column(Text)
    control_id: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text)
    observation_id: Mapped[int] = mapped_column(ForeignKey("observation.id"))
    supersedes_id: Mapped[int | None] = mapped_column(ForeignKey("issue_control_mapping.id"))
    state: Mapped[str] = mapped_column(Text)
    review_required: Mapped[bool] = mapped_column(Boolean)
    self_approved: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    development_decision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    mapping_version: Mapped[str] = mapped_column(Text)
    # The framework version the mapping was made against; never changes (a trigger).
    framework_version_id: Mapped[int] = mapped_column(ForeignKey("framework_version.id"))
    proposed_by: Mapped[str] = mapped_column(Text)
    proposed_by_user_id: Mapped[int] = mapped_column(BigInteger)
    proposed_at: Mapped[datetime] = utc_now()
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    withdrawn_by: Mapped[str | None] = mapped_column(Text)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdraw_reason: Mapped[str | None] = mapped_column(Text)


class IssueControlEvidence(Base):
    """One captured item a mapping cites, with its own rationale. ``item_key`` names it in the
    pinned capture; its kind, label and the time it happened are copied from the capture, so
    the mapping reads the same whatever is captured later. Rows are written with their mapping
    and never changed or deleted (a trigger)."""

    __tablename__ = "issue_control_evidence"
    __table_args__ = (
        one_of("item_kind", ISSUE_EVIDENCE_KINDS),
        CheckConstraint(
            f"length(rationale) BETWEEN {MIN_ITEM_RATIONALE} AND {MAX_ITEM_RATIONALE}",
            name="rationale_length",
        ),
        UniqueConstraint("mapping_id", "item_key", name="uq_issue_control_evidence_item"),
    )

    mapping_id: Mapped[int] = mapped_column(
        ForeignKey("issue_control_mapping.id"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_key: Mapped[str] = mapped_column(Text)
    item_kind: Mapped[str] = mapped_column(Text)
    item_label: Mapped[str] = mapped_column(Text)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rationale: Mapped[str] = mapped_column(Text)


class AuditPeriod(Base):
    """A named audit period: evidence dated inside it is kept apart from later remediation.
    Periods may overlap (one per framework, say). Ended, never edited or deleted (a trigger)."""

    __tablename__ = "audit_period"
    __table_args__ = (
        Index("ix_audit_period_workspace", "workspace_id"),
        CheckConstraint("ends_on >= starts_on", name="ends_after_start"),
        CheckConstraint(f"length(name) BETWEEN 1 AND {MAX_PERIOD_NAME}", name="name_length"),
        CheckConstraint("(ended_at IS NULL) = (ended_by IS NULL)", name="ended_together"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"))
    name: Mapped[str] = mapped_column(Text)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RegisterCursor(Base):
    """How far a project's issues have been read: ``read_through`` is GitLab's ``updated_at`` of
    the latest change seen, so the next read lists only what changed since."""

    __tablename__ = "register_cursor"

    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"), primary_key=True)
    read_through: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime] = utc_now()


class RegisterRule(Base):
    """A selection rule: issues matching all its non-empty criteria are auditable.

    ``labels`` matches an issue with any of them, ``project_ids`` (``gitlab_project.id``) one of
    the projects, ``issue_types`` one of the types. Rules are not edited: one is ended and another
    created, and a trigger allows only setting ``ended_at`` and ``ended_by`` once, and rejects
    ``DELETE``.
    """

    __tablename__ = "register_rule"
    __table_args__ = (
        Index(
            "uq_register_rule_active_name",
            "workspace_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        one_of("category", REGISTER_CATEGORIES),
        CheckConstraint(
            "cardinality(labels) + cardinality(project_ids) + cardinality(issue_types) > 0",
            name="has_criteria",
        ),
        CheckConstraint("length(name) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint("(ended_at IS NULL) = (ended_by IS NULL)", name="ended_together"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"))
    name: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(Text)
    labels: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    project_ids: Mapped[list[int]] = mapped_column(
        ARRAY(BigInteger), server_default=text("'{}'::bigint[]")
    )
    issue_types: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RegisterDecision(Base):
    """An explicit decision on one issue: ``include`` it, whatever the rules say, or ``exclude``
    one the rules select. Both need a reason; an excluded issue stays listed with it, so nothing
    leaves the register unseen. One open decision per issue; it is ended, not edited or deleted
    (enforced by a trigger, like ``register_rule``)."""

    __tablename__ = "register_decision"
    __table_args__ = (
        Index(
            "uq_register_decision_open",
            "project_id",
            "issue_iid",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index("ix_register_decision_workspace", "workspace_id"),
        one_of("decision", REGISTER_DECISIONS),
        CheckConstraint(
            "category IS NULL OR (decision = 'include' AND category IN "
            + "("
            + ", ".join(f"'{value}'" for value in REGISTER_CATEGORIES)
            + "))",
            name="category_for_inclusions",
        ),
        CheckConstraint(
            f"length(reason) BETWEEN {MIN_REGISTER_REASON} AND {MAX_REGISTER_REASON}",
            name="reason_length",
        ),
        CheckConstraint("(ended_at IS NULL) = (ended_by IS NULL)", name="ended_together"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"))
    issue_iid: Mapped[int] = mapped_column(BigInteger)
    decision: Mapped[str] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    decided_by: Mapped[str] = mapped_column(Text)
    decided_at: Mapped[datetime] = utc_now()
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IssuePlan(Base):
    """A dry-run issue plan (``baluarte.timetracking.issue_plans``, ADR-0011): labels and time
    estimates to set on closed issues, and once approved, its application.

    The plan document and its digest never change. ``draft`` ->
    ``submitted`` -> ``approved`` or ``rejected``; ``approved`` -> ``applying`` -> ``applied`` or
    ``failed``; ``draft``, ``submitted`` and ``approved`` become ``expired`` after ``expires_at``.
    ``progress`` holds each step's outcome as it is applied. A trigger keeps the plan unchanged
    and rejects ``DELETE``.
    """

    __tablename__ = "issue_plan"
    __table_args__ = (
        Index("ix_issue_plan_state", "instance_id", "state", "id"),
        one_of("state", LABEL_PLAN_STATES),
        sha256_hex("plan_digest"),
        CheckConstraint(
            f"expires_at > created_at AND expires_at <= created_at + "
            f"interval '{ISSUE_PLAN_HOURS} hours'",
            name="expiry_bounded",
        ),
        CheckConstraint(
            f"steps BETWEEN 0 AND {MAX_ISSUE_PLAN_STEPS} AND manual >= 0 AND steps + manual >= 1",
            name="steps_bounded",
        ),
        CheckConstraint(
            "NOT review_required OR decided_by_user_id IS NULL "
            "OR decided_by_user_id <> created_by_user_id OR development_decision",
            name="decided_by_another_user",
        ),
        CheckConstraint(
            "NOT development_decision OR decided_by_user_id = created_by_user_id",
            name="development_decision_by_proposer",
        ),
        CheckConstraint(
            "(decided_at IS NULL) = (decided_by_user_id IS NULL)", name="decision_complete"
        ),
        CheckConstraint(
            "state NOT IN ('approved', 'rejected', 'applying', 'applied', 'failed') "
            "OR decided_at IS NOT NULL",
            name="decided_has_decision",
        ),
        CheckConstraint(
            "state NOT IN ('approved', 'applying', 'applied', 'failed') "
            "OR approved_digest = plan_digest",
            name="approval_binds_digest",
        ),
        CheckConstraint(
            "state NOT IN ('draft', 'submitted', 'rejected') OR approved_digest IS NULL",
            name="unapproved_has_no_digest",
        ),
        CheckConstraint(
            "state NOT IN ('applying', 'applied', 'failed') OR apply_started_at IS NOT NULL",
            name="applying_has_start",
        ),
        CheckConstraint(
            "(state IN ('applied', 'failed', 'expired')) = (finished_at IS NOT NULL)",
            name="finished_has_time",
        ),
        CheckConstraint("(state = 'failed') = (failure IS NOT NULL)", name="failure_explained"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    state: Mapped[str] = mapped_column(Text, server_default="draft")
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The canonical plan document; ``plan_digest`` is the SHA-256 of its canonical JSON.
    plan: Mapped[dict[str, Any]] = mapped_column(JSONB)
    plan_digest: Mapped[str] = mapped_column(Text)
    steps: Mapped[int] = mapped_column(Integer)
    manual: Mapped[int] = mapped_column(Integer)
    review_required: Mapped[bool] = mapped_column(Boolean)
    self_approved: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    # Development mode only: the proposer decided their own item (baluarte.settings).
    development_decision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    # The digest the approver reviewed; equal to ``plan_digest`` once approved.
    approved_digest: Mapped[str | None] = mapped_column(Text)
    applied_by: Mapped[str | None] = mapped_column(Text)
    apply_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_step: Mapped[int | None] = mapped_column(Integer)
    failure: Mapped[str | None] = mapped_column(Text)
    # One entry per step reached: its status, the write's HTTP status and the verification.
    progress: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )


class AuditEvent(Base):
    """Administrative audit trail. Rows cannot be updated or deleted, except by the retention
    function ``baluarte_expire_audit`` (migration 0016)."""

    __tablename__ = "audit_event"
    __table_args__ = (
        Index("ix_audit_event_occurred", "occurred_at"),
        sha256_hex("details_digest"),
    )

    id: Mapped[int] = pk()
    actor: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    resource_type: Mapped[str] = mapped_column(Text)
    resource_id: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    details_digest: Mapped[str] = mapped_column(Text)
    occurred_at: Mapped[datetime] = utc_now()
    # The workspace the request or job acted in; NULL for events before migration 0032 and for
    # actions outside any workspace (sign-in, deployment settings).
    workspace_id: Mapped[int | None] = mapped_column(ForeignKey("workspace.id"), index=True)


class AuditShipment(Base):
    """Where audit shipping has got to for one destination (``baluarte.compliance.shipping``).

    ``destination_fingerprint`` is the SHA-256 of the destination's type and address, so a new
    destination starts from the oldest retained event. ``last_shipped_id`` is the highest event
    ID delivered there; delivery is in ID order and at least once.
    """

    __tablename__ = "audit_shipment"
    __table_args__ = (
        sha256_hex("destination_fingerprint"),
        CheckConstraint("last_shipped_id >= 0", name="last_shipped_id_nonnegative"),
        CheckConstraint("consecutive_failures >= 0", name="consecutive_failures_nonnegative"),
    )

    destination_fingerprint: Mapped[str] = mapped_column(Text, primary_key=True)
    # A summary without credentials, e.g. "syslog_tls siem.example.internal:6514".
    destination: Mapped[str] = mapped_column(Text)
    last_shipped_id: Mapped[int] = mapped_column(BigInteger, server_default="0")
    last_shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    consecutive_failures: Mapped[int] = mapped_column(Integer, server_default="0")
    created_at: Mapped[datetime] = utc_now()


class Notification(Base):
    """A message produced by one event (``baluarte.notifications``), stored as it is sent.

    ``dedup_key`` names the event, e.g. ``findings:<run id>`` or ``digest:<ISO week>``; it is
    unique, so an event produces at most one notification however many workers notice it.
    Messages hold no personal data: counts, project paths, rule IDs and links only.
    """

    __tablename__ = "notification"
    __table_args__ = (
        Index("ix_notification_event_type", "event_type", "id"),
        Index("ix_notification_created", "created_at"),
        one_of("event_type", NOTIFICATION_EVENTS),
        sha256_hex("body_digest"),
        CheckConstraint("length(dedup_key) BETWEEN 1 AND 200", name="dedup_key_length"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    event_type: Mapped[str] = mapped_column(Text)
    dedup_key: Mapped[str] = mapped_column(Text, unique=True)
    created_at: Mapped[datetime] = utc_now()
    subject: Mapped[str] = mapped_column(Text)
    body_text: Mapped[str] = mapped_column(Text)
    body_html: Mapped[str] = mapped_column(Text)
    # SHA-256 of the subject and the plain text body.
    body_digest: Mapped[str] = mapped_column(Text)


class NotificationDelivery(Base):
    """One notification sent to one channel: ``pending`` until sent, retried with backoff, then
    ``sent`` or ``failed``. ``last_error`` is redacted and never holds a secret."""

    __tablename__ = "notification_delivery"
    __table_args__ = (
        UniqueConstraint("notification_id", "channel"),
        Index(
            "ix_notification_delivery_due",
            "next_attempt_at",
            postgresql_where=text("status = 'pending'"),
        ),
        one_of("channel", NOTIFICATION_CHANNELS),
        one_of("status", DELIVERY_STATUSES),
        CheckConstraint("attempts >= 0", name="attempts_nonnegative"),
        CheckConstraint(
            "(status = 'pending') = (next_attempt_at IS NOT NULL)",
            name="pending_has_next_attempt",
        ),
        CheckConstraint("(status = 'sent') = (sent_at IS NOT NULL)", name="sent_has_time"),
        CheckConstraint(
            "(channel = 'owner_email') = (recipient_user_id IS NOT NULL)",
            name="recipient_for_owner_email",
        ),
    )

    id: Mapped[int] = pk()
    notification_id: Mapped[int] = mapped_column(ForeignKey("notification.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(Text)
    # ``owner_email`` only: the person it goes to, at their address when it is sent.
    recipient_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text)
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = utc_now()


class BackupRun(Base):
    """One run of the ``baluarte-backup`` service, reported by it. Rows cannot be updated
    (migration 0017); retention deletes them with other evidence."""

    __tablename__ = "backup_run"
    __table_args__ = (
        Index("ix_backup_run_finished", "finished_at"),
        one_of("status", BACKUP_STATUSES),
        sha256_hex("sha256"),
        CheckConstraint("finished_at >= started_at", name="finished_after_started"),
        CheckConstraint("size_bytes IS NULL OR size_bytes >= 0", name="size_nonnegative"),
        CheckConstraint(
            "status <> 'succeeded' OR (file_name IS NOT NULL AND size_bytes IS NOT NULL "
            "AND sha256 IS NOT NULL AND encrypted)",
            name="success_complete",
        ),
        CheckConstraint(
            "offsite_status IS NULL OR offsite_status IN ('copied', 'failed')",
            name="offsite_status_allowed",
        ),
        CheckConstraint(
            "offsite_status IS NULL OR (offsite_location IS NOT NULL AND "
            "(offsite_status = 'copied') = (offsite_error IS NULL))",
            name="offsite_complete",
        ),
    )

    id: Mapped[int] = pk()
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = utc_now()
    status: Mapped[str] = mapped_column(Text)
    file_name: Mapped[str | None] = mapped_column(Text)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(Text)
    encrypted: Mapped[bool] = mapped_column(Boolean)
    # The age recipient (a public key) the file was encrypted to; not a secret.
    recipient: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    host: Mapped[str | None] = mapped_column(Text)
    reported_by: Mapped[str] = mapped_column(Text, server_default=text("CURRENT_USER"))
    # The off-site copy (migration 0042): None when no off-site target is configured, else
    # copied (uploaded and its size and checksum read back) or failed, where to
    # (s3://bucket/key at the endpoint's host, never credentials) and why it failed.
    offsite_status: Mapped[str | None] = mapped_column(Text)
    offsite_location: Mapped[str | None] = mapped_column(Text)
    offsite_error: Mapped[str | None] = mapped_column(Text)


class RestoreRun(Base):
    """One restore test reported by the ``baluarte-backup`` service (migration 0043): a backup
    fetched, checked against its recorded SHA-256, decrypted into a temporary PostgreSQL and
    checked. Rows cannot be updated. ``backup_run_id`` is not a foreign key, since retention
    removes old backup runs while their restore runs stay as evidence."""

    __tablename__ = "restore_run"
    __table_args__ = (
        Index("ix_restore_run_finished", "finished_at"),
        one_of("status", BACKUP_STATUSES),
        CheckConstraint("source IS NULL OR source IN ('offsite', 'local')", name="source_allowed"),
        sha256_hex("sha256"),
        CheckConstraint("finished_at >= started_at", name="finished_after_started"),
        CheckConstraint(
            "coalesce(table_count, 0) >= 0 AND coalesce(audit_events, 0) >= 0 "
            "AND coalesce(digest_mismatches, 0) >= 0",
            name="counts_nonnegative",
        ),
        CheckConstraint(
            "status <> 'succeeded' OR (file_name IS NOT NULL AND sha256 IS NOT NULL "
            "AND source IS NOT NULL AND schema_revision IS NOT NULL AND table_count > 0 "
            "AND audit_events IS NOT NULL AND digest_mismatches = 0 AND error IS NULL)",
            name="success_complete",
        ),
        CheckConstraint("status <> 'failed' OR error IS NOT NULL", name="failure_explained"),
    )

    id: Mapped[int] = pk()
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = utc_now()
    status: Mapped[str] = mapped_column(Text)
    backup_run_id: Mapped[int | None] = mapped_column(BigInteger)
    file_name: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(Text)
    # Where the file came from: the off-site copy when there is one, else the local directory.
    source: Mapped[str | None] = mapped_column(Text)
    # What the restored database held: its alembic revision, its tables, its audit events and
    # how many of their details digests did not match (must be 0 to succeed).
    schema_revision: Mapped[str | None] = mapped_column(Text)
    table_count: Mapped[int | None] = mapped_column(Integer)
    audit_events: Mapped[int | None] = mapped_column(BigInteger)
    digest_mismatches: Mapped[int | None] = mapped_column(BigInteger)
    error: Mapped[str | None] = mapped_column(Text)
    host: Mapped[str | None] = mapped_column(Text)
    reported_by: Mapped[str] = mapped_column(Text, server_default=text("CURRENT_USER"))


class ExportJob(Base):
    __tablename__ = "export_job"
    __table_args__ = (
        one_of("status", EXPORT_STATES),
        sha256_hex("manifest_digest"),
        CheckConstraint("period_end > period_start", name="period_ordered"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    requested_by: Mapped[str] = mapped_column(Text)
    scope: Mapped[dict[str, Any]] = mapped_column(JSONB)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, server_default="queued")
    manifest_digest: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AppUser(Base):
    """A person who has signed in through OIDC, identified by issuer and subject."""

    __tablename__ = "app_user"
    __table_args__ = (UniqueConstraint("issuer", "subject"),)

    id: Mapped[int] = pk()
    issuer: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    display_name: Mapped[str | None] = mapped_column(Text)
    # The sign-in's preferred_username, to suggest a provider link (M16.1); never linked by itself.
    username: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserSession(Base):
    """Server-side browser session. Only the SHA-256 digest of the cookie value is stored.

    Roles are resolved from identity provider claims at sign-in and fixed for the session.
    """

    __tablename__ = "user_session"
    __table_args__ = (
        sha256_hex("token_digest"),
        CheckConstraint(
            f"cardinality(roles) > 0 AND roles <@ ARRAY[{', '.join(map(repr, ROLES))}]::text[]",
            name="roles_allowed",
        ),
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
        CheckConstraint(
            "mfa_method IS NULL OR mfa_method IN ('provider', 'totp', 'recovery')",
            name="mfa_method_allowed",
        ),
        CheckConstraint("mfa_failures >= 0", name="mfa_failures_nonnegative"),
        CheckConstraint("NOT mfa_pending OR mfa_method IS NULL", name="pending_without_method"),
        CheckConstraint("NOT (mfa_pending AND password_pending)", name="one_step_pending"),
    )

    id: Mapped[int] = pk()
    token_digest: Mapped[str] = mapped_column(Text, unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    roles: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # Roles per workspace, {"<workspace id>": ["admin", ...]}; ``roles`` is their union.
    workspace_roles: Mapped[dict[str, list[str]]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = utc_now()
    last_seen_at: Mapped[datetime] = utc_now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # How a second factor was proven at sign-in (migrations 0044, 0045): "provider" when the ID
    # token's amr proved it, "totp" or "recovery" for built-in TOTP; None when none was.
    mfa_method: Mapped[str | None] = mapped_column(Text)
    # Signed in, with a TOTP code still to enter; such a session grants nothing else.
    mfa_pending: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # Wrong codes entered; the session ends at totp.MAX_FAILURES.
    mfa_failures: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    # A local account that must choose a new password first; such a session grants nothing else.
    password_pending: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


LOCAL_ISSUER = "baluarte:local"


class LocalAccount(Base):
    """A local account's credentials (docs/SIGN_IN.md). The user is an ``app_user`` with issuer
    ``baluarte:local`` and a random subject; only a scrypt hash of the password is stored."""

    __tablename__ = "local_account"
    __table_args__ = (
        CheckConstraint("username = lower(username)", name="username_lowercase"),
        CheckConstraint("username ~ '^[a-z0-9][a-z0-9._-]{0,63}$'", name="username_format"),
        CheckConstraint("failed_attempts >= 0", name="failed_attempts_nonnegative"),
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    username: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    must_change_password: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    # The account created on a fresh install (``admin``); flagged while it is enabled.
    builtin: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = utc_now()


class LocalRole(Base):
    """A role an administrator gave a local account in a workspace; read at sign-in."""

    __tablename__ = "local_role"
    __table_args__ = (
        CheckConstraint(f"role IN ({', '.join(map(repr, ROLES))})", name="role_allowed"),
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("local_account.user_id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspace.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(Text, primary_key=True)


class UserTotp(Base):
    """A user's authenticator for built-in TOTP (docs/SECURITY.md#built-in-totp).

    The shared secret is sealed like a stored secret, bound to ``totp:<user id>``. Until
    ``confirmed_at`` the user has not yet entered a code from it. ``last_step`` is the last
    accepted time step; only a later one is accepted, so a code works once.
    """

    __tablename__ = "user_totp"
    __table_args__ = (
        CheckConstraint("key_id ~ '^[0-9a-f]{16}$'", name="key_id_format"),
        CheckConstraint("octet_length(nonce) = 12", name="nonce_length"),
        CheckConstraint("octet_length(ciphertext) > 16", name="ciphertext_length"),
        CheckConstraint("last_step IS NULL OR last_step >= 0", name="last_step_nonnegative"),
        CheckConstraint(
            "last_step IS NULL OR confirmed_at IS NOT NULL", name="steps_after_confirmation"
        ),
    )

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    key_id: Mapped[str] = mapped_column(Text)
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    last_step: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = utc_now()
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AttentionAcknowledgement(Base):
    """A message of the attention strip a person has put aside (docs/UX_REVIEW.md, ADR-0029).

    ``key`` names the message (``overdue``, ``collection``, ...); ``level`` is how serious it was
    when acknowledged, such as the number of overdue items. The message stays hidden until
    ``until`` unless its level rises above the acknowledged one.
    """

    __tablename__ = "attention_acknowledgement"
    __table_args__ = (
        CheckConstraint("key ~ '^[a-z][a-z0-9_]{0,63}$'", name="key_format"),
        CheckConstraint("level >= 0", name="level_nonnegative"),
    )

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    level: Mapped[int] = mapped_column(BigInteger)
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    acknowledged_at: Mapped[datetime] = utc_now()


class UserRecoveryCode(Base):
    """A one-time code for a lost authenticator; only its SHA-256 digest is stored."""

    __tablename__ = "user_recovery_code"
    __table_args__ = (sha256_hex("digest"), UniqueConstraint("user_id", "digest"))

    id: Mapped[int] = pk()
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    digest: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OidcLogin(Base):
    """A sign-in that has been sent to the identity provider and not yet completed.

    Keyed by the SHA-256 digest of the ``state`` parameter; each row is used at most once.
    """

    __tablename__ = "oidc_login"
    __table_args__ = (sha256_hex("state_digest"),)

    state_digest: Mapped[str] = mapped_column(Text, primary_key=True)
    nonce: Mapped[str] = mapped_column(Text)
    code_verifier: Mapped[str] = mapped_column(Text)
    return_to: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class StoredSetting(Base):
    """Settings entered through the web UI; one row per section, used when the deployment sets
    none for that section (ADR-0008). Secret values live in ``app_secret``."""

    __tablename__ = "app_setting"
    __table_args__ = (one_of("key", SETTING_KEYS),)

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = utc_now()
    updated_by: Mapped[str] = mapped_column(Text)


class StoredSecret(Base):
    """A secret entered through the web UI, sealed with AES-256-GCM (ADR-0008).

    ``key_id`` names the key that sealed it; the plaintext is never stored.
    """

    __tablename__ = "app_secret"
    __table_args__ = (
        CheckConstraint(
            "name IN ({}) OR name ~ '^connection_token:[1-9][0-9]*$' "
            "OR name ~ '^connection_webhook_secret:[1-9][0-9]*$' "
            "OR name ~ '^github_app_key:[1-9][0-9]*$' "
            "OR name ~ '^github_app_webhook_secret:[1-9][0-9]*$' "
            "OR name ~ '^connection_relay_token:[1-9][0-9]*$'".format(
                ", ".join(f"'{name}'" for name in SECRET_NAMES)
            ),
            name="name_allowed",
        ),
        CheckConstraint("key_id ~ '^[0-9a-f]{16}$'", name="key_id_format"),
        CheckConstraint("octet_length(nonce) = 12", name="nonce_length"),
        CheckConstraint("octet_length(ciphertext) > 16", name="ciphertext_length"),
    )

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    key_id: Mapped[str] = mapped_column(Text)
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[datetime] = utc_now()
    updated_by: Mapped[str] = mapped_column(Text)


class SetupState(Base):
    """First run: a single row. The built-in administrator is created once, on a fresh install
    (docs/SIGN_IN.md); setup completes when the first administrator signs in."""

    __tablename__ = "setup_state"
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint(
            "(completed_at IS NULL) = (completed_by_user_id IS NULL)", name="completed_by_whom"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    builtin_admin_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


TAG_NAME_FORMAT = "^[a-z0-9][a-z0-9._-]{0,62}$"
TAG_TARGET_TYPES = ("group", "project")


class ManagerScope(Base):
    """A GitLab group an administrator assigned to a manager (docs/MANAGER_SPACE.md).

    The manager sees time per person for the group's projects, subgroups included. Rows are
    never rewritten or deleted; a trigger lets an open assignment be ended, once.
    """

    __tablename__ = "manager_scope"
    __table_args__ = (
        Index(
            "uq_manager_scope_open",
            "user_id",
            "group_gitlab_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index("ix_manager_scope_user", "user_id"),
        CheckConstraint("(ended_at IS NULL) = (ended_by IS NULL)", name="ended_by_whom"),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    group_gitlab_id: Mapped[int] = mapped_column(BigInteger)
    # As the inventory recorded it when assigned.
    group_path: Mapped[str] = mapped_column(Text)
    assigned_by: Mapped[str] = mapped_column(Text)
    assigned_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    assigned_at: Mapped[datetime] = utc_now()
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


PERSON_SOURCES = ("provider", "baluarte")
APPROVER_ROLES = ("primary", "backup")


class Person(Base):
    """Someone whose time is recorded (roadmap M16.1, docs/TIME_CAPTURE.md#people-m161).

    Linked to one Baluarte user or none, deployment-wide. Never deleted (trigger); deactivated.
    """

    __tablename__ = "person"
    __table_args__ = (
        Index("uq_person_user_id", "user_id", unique=True),
        CheckConstraint("length(display_name) BETWEEN 1 AND 200", name="display_name_length"),
    )

    id: Mapped[int] = pk()
    user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    display_name: Mapped[str] = mapped_column(Text)
    time_zone: Mapped[str] = mapped_column(Text, server_default="UTC")
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    updated_at: Mapped[datetime] = utc_now()


class PersonIdentity(Base):
    """A provider username on a connection, confirmed as a person's by an administrator. An
    imported time log counts for a person only through an open link. Only an open link may be
    ended, once (trigger)."""

    __tablename__ = "person_identity"
    __table_args__ = (
        Index(
            "uq_person_identity_open",
            "instance_id",
            text("lower(username)"),
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        CheckConstraint("length(username) BETWEEN 1 AND 255", name="username_length"),
        CheckConstraint("(ended_at IS NULL) = (ended_by IS NULL)", name="ended_by_whom"),
    )

    id: Mapped[int] = pk()
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    username: Mapped[str] = mapped_column(Text)
    confirmed_by: Mapped[str] = mapped_column(Text)
    confirmed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    confirmed_at: Mapped[datetime] = utc_now()
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PersonSource(Base):
    """A person's source of record for issue time from a date: ``provider`` or ``baluarte``.
    Append-only (trigger); the latest row on or before a date is in force."""

    __tablename__ = "person_source"
    __table_args__ = (
        Index("ix_person_source_person_id", "person_id", "effective_from"),
        CheckConstraint("source IN ('provider', 'baluarte')", name="source_allowed"),
    )

    id: Mapped[int] = pk()
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"))
    source: Mapped[str] = mapped_column(Text)
    effective_from: Mapped[date] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(Text)
    set_by: Mapped[str] = mapped_column(Text)
    set_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    set_at: Mapped[datetime] = utc_now()


class PersonApprover(Base):
    """A person's time approver, ``primary`` or ``backup``. Only an open assignment may be
    ended, once (trigger); one open assignment per person and role."""

    __tablename__ = "person_approver"
    __table_args__ = (
        Index(
            "uq_person_approver_open",
            "person_id",
            "role",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        CheckConstraint("role IN ('primary', 'backup')", name="role_allowed"),
        CheckConstraint("(ended_at IS NULL) = (ended_by IS NULL)", name="ended_by_whom"),
    )

    id: Mapped[int] = pk()
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"), index=True)
    approver_user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"), index=True)
    role: Mapped[str] = mapped_column(Text)
    assigned_by: Mapped[str] = mapped_column(Text)
    assigned_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    assigned_at: Mapped[datetime] = utc_now()
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


PERIOD_KINDS = ("weekly", "monthly")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class TimePeriod(Base):
    """The timesheet period for the whole deployment from a date (roadmap M16.2): ``weekly``
    from an ISO weekday, or ``monthly``. Append-only (trigger); the latest row on or before a day
    is in force."""

    __tablename__ = "time_period"
    __table_args__ = (
        CheckConstraint("kind IN ('weekly', 'monthly')", name="kind_allowed"),
        CheckConstraint(
            "(kind = 'weekly') = (week_starts_on IS NOT NULL) "
            "AND (week_starts_on IS NULL OR week_starts_on BETWEEN 1 AND 7)",
            name="week_start",
        ),
        CheckConstraint(
            "CASE WHEN kind = 'monthly' THEN extract(day FROM effective_from) = 1 "
            "ELSE extract(isodow FROM effective_from) = week_starts_on END",
            name="starts_a_period",
        ),
    )

    id: Mapped[int] = pk()
    kind: Mapped[str] = mapped_column(Text)
    week_starts_on: Mapped[int | None] = mapped_column(SmallInteger)
    effective_from: Mapped[date] = mapped_column(Date, index=True)
    reason: Mapped[str | None] = mapped_column(Text)
    set_by: Mapped[str] = mapped_column(Text)
    set_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    set_at: Mapped[datetime] = utc_now()


class WorkSchedule(Base):
    """Expected minutes for each weekday. Never changed once made, only archived (trigger)."""

    __tablename__ = "work_schedule"
    __table_args__ = (
        CheckConstraint("length(name) BETWEEN 1 AND 100", name="name_length"),
        CheckConstraint(
            " AND ".join(f"{d}_minutes BETWEEN 0 AND 1440" for d in WEEKDAYS),
            name="minutes_range",
        ),
    )

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(Text)
    mon_minutes: Mapped[int] = mapped_column(Integer)
    tue_minutes: Mapped[int] = mapped_column(Integer)
    wed_minutes: Mapped[int] = mapped_column(Integer)
    thu_minutes: Mapped[int] = mapped_column(Integer)
    fri_minutes: Mapped[int] = mapped_column(Integer)
    sat_minutes: Mapped[int] = mapped_column(Integer)
    sun_minutes: Mapped[int] = mapped_column(Integer)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()

    def minutes(self) -> tuple[int, ...]:
        """Minutes Monday to Sunday."""
        return tuple(int(getattr(self, f"{d}_minutes")) for d in WEEKDAYS)


class HolidayCalendar(Base):
    """A named calendar of holidays, such as a country's or an office's."""

    __tablename__ = "holiday_calendar"
    __table_args__ = (CheckConstraint("length(name) BETWEEN 1 AND 100", name="name_length"),)

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()


class Holiday(Base):
    """A dated day off in a calendar. Removed by ending it, never deleted (trigger)."""

    __tablename__ = "holiday"
    __table_args__ = (
        Index(
            "uq_holiday_open",
            "calendar_id",
            "day",
            unique=True,
            postgresql_where=text("removed_at IS NULL"),
        ),
        CheckConstraint("length(name) BETWEEN 1 AND 100", name="name_length"),
        CheckConstraint("(removed_at IS NULL) = (removed_by IS NULL)", name="removed_by_whom"),
    )

    id: Mapped[int] = pk()
    calendar_id: Mapped[int] = mapped_column(ForeignKey("holiday_calendar.id"))
    day: Mapped[date] = mapped_column(Date)
    name: Mapped[str] = mapped_column(Text)
    added_by: Mapped[str] = mapped_column(Text)
    added_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    added_at: Mapped[datetime] = utc_now()
    removed_by: Mapped[str | None] = mapped_column(Text)
    removed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LeaveType(Base):
    """A kind of leave; its key never changes (trigger)."""

    __tablename__ = "leave_type"
    __table_args__ = (
        CheckConstraint("key ~ '^[a-z][a-z0-9_]{0,39}$'", name="key_format"),
        CheckConstraint("length(name) BETWEEN 1 AND 100", name="name_length"),
    )

    id: Mapped[int] = pk()
    key: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    paid: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()


class PersonSchedule(Base):
    """The work schedule a person follows from a date. Append-only (trigger)."""

    __tablename__ = "person_schedule"
    __table_args__ = (Index("ix_person_schedule_person_id", "person_id", "effective_from"),)

    id: Mapped[int] = pk()
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"))
    schedule_id: Mapped[int] = mapped_column(ForeignKey("work_schedule.id"))
    effective_from: Mapped[date] = mapped_column(Date)
    set_by: Mapped[str] = mapped_column(Text)
    set_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    set_at: Mapped[datetime] = utc_now()


class PersonCalendar(Base):
    """The holiday calendar a person follows from a date, or none. Append-only (trigger)."""

    __tablename__ = "person_calendar"
    __table_args__ = (Index("ix_person_calendar_person_id", "person_id", "effective_from"),)

    id: Mapped[int] = pk()
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"))
    calendar_id: Mapped[int | None] = mapped_column(ForeignKey("holiday_calendar.id"))
    effective_from: Mapped[date] = mapped_column(Date)
    set_by: Mapped[str] = mapped_column(Text)
    set_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    set_at: Mapped[datetime] = utc_now()


TARGET_KINDS = ("project", "issue", "merge_request", "epic")
TIMER_STOP_REASONS = ("stopped", "replaced", "expired", "discarded")
_TARGET_SHAPE = (
    "(target_kind IS NULL AND project_id IS NULL AND group_id IS NULL AND item_iid IS NULL)"
    " OR (target_kind = 'project' AND project_id IS NOT NULL AND group_id IS NULL"
    " AND item_iid IS NULL)"
    " OR (target_kind IN ('issue', 'merge_request') AND project_id IS NOT NULL"
    " AND group_id IS NULL AND item_iid IS NOT NULL)"
    " OR (target_kind = 'epic' AND group_id IS NOT NULL AND project_id IS NULL"
    " AND item_iid IS NOT NULL)"
)
_TARGET_KIND = "target_kind IS NULL OR target_kind IN ('project', 'issue', 'merge_request', 'epic')"


class WorkCategory(Base):
    """A kind of work (roadmap M16.3). ``needs_work_item``: an entry must name what it is for;
    ``is_leave``: an entry records leave of a type. The key never changes (trigger)."""

    __tablename__ = "work_category"
    __table_args__ = (
        CheckConstraint("key ~ '^[a-z][a-z0-9_]{0,39}$'", name="key_format"),
        CheckConstraint("length(name) BETWEEN 1 AND 100", name="name_length"),
        CheckConstraint("NOT (is_leave AND needs_work_item)", name="leave_has_no_item"),
    )

    id: Mapped[int] = pk()
    key: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    needs_work_item: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    is_leave: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()


class TimeTimer(Base):
    """A timer, at most one running per person. Only stopped, once (trigger)."""

    __tablename__ = "time_timer"
    __table_args__ = (
        Index(
            "uq_time_timer_running",
            "person_id",
            unique=True,
            postgresql_where=text("stopped_at IS NULL"),
        ),
        CheckConstraint(_TARGET_SHAPE, name="target_shape"),
        CheckConstraint(_TARGET_KIND, name="target_kind"),
        CheckConstraint(
            "description IS NULL OR length(description) <= 1000", name="description_length"
        ),
        CheckConstraint(
            "(stopped_at IS NULL) = (stop_reason IS NULL) AND (stop_reason IS NULL OR "
            "stop_reason IN ('stopped', 'replaced', 'expired', 'discarded'))",
            name="stop_reason",
        ),
        CheckConstraint("stopped_at IS NULL OR stopped_at >= started_at", name="stops_after_start"),
    )

    id: Mapped[int] = pk()
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    category_id: Mapped[int] = mapped_column(ForeignKey("work_category.id"))
    target_kind: Mapped[str | None] = mapped_column(Text)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("gitlab_project.id"))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("gitlab_group.id"))
    item_iid: Mapped[int | None] = mapped_column(BigInteger)
    description: Mapped[str | None] = mapped_column(Text)
    started_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stop_reason: Mapped[str | None] = mapped_column(Text)
    stopped_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))


class TimeRecord(Base):
    """Time a person records in Baluarte on a work date in their time zone, to the minute.
    Changed while open; removed by marking it, never deleted (trigger)."""

    __tablename__ = "time_record"
    __table_args__ = (
        Index("ix_time_record_person_day", "person_id", "work_date"),
        CheckConstraint("minutes BETWEEN 1 AND 1440", name="minutes_range"),
        CheckConstraint(_TARGET_SHAPE, name="target_shape"),
        CheckConstraint(_TARGET_KIND, name="target_kind"),
        CheckConstraint(
            "description IS NULL OR length(description) <= 1000", name="description_length"
        ),
        CheckConstraint(
            "source IN ('manual', 'timer') AND (source = 'timer') = (timer_id IS NOT NULL)",
            name="source_allowed",
        ),
        CheckConstraint("(removed_at IS NULL) = (removed_by IS NULL)", name="removed_by_whom"),
    )

    id: Mapped[int] = pk()
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"))
    work_date: Mapped[date] = mapped_column(Date)
    minutes: Mapped[int] = mapped_column(Integer)
    category_id: Mapped[int] = mapped_column(ForeignKey("work_category.id"))
    leave_type_id: Mapped[int | None] = mapped_column(ForeignKey("leave_type.id"))
    target_kind: Mapped[str | None] = mapped_column(Text)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("gitlab_project.id"))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("gitlab_group.id"))
    item_iid: Mapped[int | None] = mapped_column(BigInteger)
    description: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    timer_id: Mapped[int | None] = mapped_column(ForeignKey("time_timer.id"), index=True)
    flagged: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    updated_by: Mapped[str] = mapped_column(Text)
    updated_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    updated_at: Mapped[datetime] = utc_now()
    removed_by: Mapped[str | None] = mapped_column(Text)
    removed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


TIMESHEET_STATES = ("open", "submitted", "approved", "rejected", "superseded")
TIMESHEET_ROUNDING = (0, 5, 6, 10, 15, 30)


class Timesheet(Base):
    """One version of a person's timesheet for a period (roadmap M16.4). Only the state and its
    decision fields change, along legal transitions; never deleted (trigger)."""

    __tablename__ = "timesheet"
    __table_args__ = (
        UniqueConstraint("person_id", "period_start", "version"),
        Index(
            "uq_timesheet_in_progress",
            "person_id",
            "period_start",
            unique=True,
            postgresql_where=text("state IN ('open', 'submitted')"),
        ),
        Index(
            "uq_timesheet_approved",
            "person_id",
            "period_start",
            unique=True,
            postgresql_where=text("state = 'approved'"),
        ),
        Index("ix_timesheet_state", "state"),
        CheckConstraint(
            "state IN ('open', 'submitted', 'approved', 'rejected', 'superseded')",
            name="state_allowed",
        ),
        CheckConstraint("period_end >= period_start", name="period_order"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "(corrects_id IS NULL) = (correction_reason IS NULL)", name="correction_reason"
        ),
        CheckConstraint(
            "(state = 'open') = (submitted_at IS NULL)"
            " AND (submitted_at IS NULL) = (digest IS NULL)"
            " AND (digest IS NULL) = (minutes IS NULL)"
            " AND (digest IS NULL) = (round_minutes IS NULL)",
            name="submitted_fields",
        ),
        CheckConstraint(
            "(state IN ('approved', 'rejected', 'superseded')) = (decided_at IS NOT NULL)"
            " AND (decided_as IS NULL"
            " OR decided_as IN ('primary', 'backup', 'administrator', 'self'))"
            " AND (state <> 'rejected' OR decision_reason IS NOT NULL)",
            name="decision_fields",
        ),
        CheckConstraint(
            "(state = 'superseded') = (superseded_at IS NOT NULL)", name="superseded_at"
        ),
    )

    id: Mapped[int] = pk()
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    version: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(Text)
    corrects_id: Mapped[int | None] = mapped_column(ForeignKey("timesheet.id"))
    correction_reason: Mapped[str | None] = mapped_column(Text)
    round_minutes: Mapped[int | None] = mapped_column(SmallInteger)
    minutes: Mapped[int | None] = mapped_column(Integer)
    digest: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    decided_as: Mapped[str | None] = mapped_column(Text)
    decision_reason: Mapped[str | None] = mapped_column(Text)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()


class TimesheetLine(Base):
    """A counted entry as it stood at submission. Never changed or deleted (trigger)."""

    __tablename__ = "timesheet_line"
    __table_args__ = (
        CheckConstraint(
            "(kind = 'native' AND record_id IS NOT NULL AND time_entry_id IS NULL)"
            " OR (kind = 'imported' AND time_entry_id IS NOT NULL AND record_id IS NULL)",
            name="kind_source",
        ),
        CheckConstraint(
            "kind = 'imported' OR (minutes >= 0 AND rounded_minutes >= 0)", name="minutes_range"
        ),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest_hex"),
    )

    id: Mapped[int] = pk()
    timesheet_id: Mapped[int] = mapped_column(ForeignKey("timesheet.id"), index=True)
    kind: Mapped[str] = mapped_column(Text)
    record_id: Mapped[int | None] = mapped_column(ForeignKey("time_record.id"))
    time_entry_id: Mapped[int | None] = mapped_column(ForeignKey("time_entry.id"))
    work_date: Mapped[date] = mapped_column(Date)
    minutes: Mapped[int] = mapped_column(Integer)
    rounded_minutes: Mapped[int] = mapped_column(Integer)
    category: Mapped[str | None] = mapped_column(Text)
    leave_type: Mapped[str | None] = mapped_column(Text)
    target_kind: Mapped[str | None] = mapped_column(Text)
    reference: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    timelog_id: Mapped[str | None] = mapped_column(Text)
    summary_sha256: Mapped[str | None] = mapped_column(Text)
    digest: Mapped[str] = mapped_column(Text)


class TimesheetDecision(Base):
    """Who submitted, approved, rejected or corrected a version. Append-only (trigger)."""

    __tablename__ = "timesheet_decision"
    __table_args__ = (
        CheckConstraint(
            "action IN ('submitted', 'approved', 'rejected', 'correction_opened')",
            name="action_allowed",
        ),
        CheckConstraint("reason IS NULL OR length(reason) <= 2000", name="reason_length"),
    )

    id: Mapped[int] = pk()
    timesheet_id: Mapped[int] = mapped_column(ForeignKey("timesheet.id"), index=True)
    action: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    acting_as: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    digest: Mapped[str | None] = mapped_column(Text)
    # An approval by someone who also entered, changed or removed the person's entries.
    changed_by_decider: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    decided_at: Mapped[datetime] = utc_now()


class Tag(Base):
    """A key=value tag kept in Baluarte to group projects (docs/TAGS.md); never sent to GitLab.

    Only the description and colour can change; tags are never deleted.
    """

    __tablename__ = "tag"
    __table_args__ = (
        UniqueConstraint("workspace_id", "key", "value"),
        CheckConstraint(f"key ~ '{TAG_NAME_FORMAT}'", name="key_format"),
        CheckConstraint(f"value ~ '{TAG_NAME_FORMAT}'", name="value_format"),
        CheckConstraint("color IS NULL OR color ~ '^#[0-9A-F]{6}$'", name="color_format"),
        CheckConstraint(
            "description IS NULL OR char_length(description) <= 500", name="description_length"
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    key: Mapped[str] = mapped_column(Text)
    value: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    updated_at: Mapped[datetime] = utc_now()


class TagAssignment(Base):
    """A tag assigned to a group (and so its subgroups and projects) or to a project.

    Rows are never rewritten or deleted; a trigger lets an open assignment be ended, once.
    """

    __tablename__ = "tag_assignment"
    __table_args__ = (
        Index(
            "uq_tag_assignment_open",
            "tag_id",
            "target_type",
            "target_gitlab_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index("ix_tag_assignment_target", "target_type", "target_gitlab_id"),
        one_of("target_type", TAG_TARGET_TYPES),
        CheckConstraint("(ended_at IS NULL) = (ended_by IS NULL)", name="ended_by_whom"),
    )

    id: Mapped[int] = pk()
    tag_id: Mapped[int] = mapped_column(ForeignKey("tag.id"))
    target_type: Mapped[str] = mapped_column(Text)
    target_gitlab_id: Mapped[int] = mapped_column(BigInteger)
    target_path: Mapped[str] = mapped_column(Text)
    assigned_by: Mapped[str] = mapped_column(Text)
    assigned_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    assigned_at: Mapped[datetime] = utc_now()
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TimeEntry(Base):
    """One time log from GitLab (docs/TIME_TRACKING.md).

    The summary text is never stored, only its SHA-256. ``removed_at`` marks a log GitLab no
    longer returns when its period is read again (deleted in GitLab); it is kept as history.
    """

    __tablename__ = "time_entry"
    __table_args__ = (
        UniqueConstraint("instance_id", "timelog_id"),
        Index("ix_time_entry_instance_spent", "instance_id", "spent_at"),
        Index("ix_time_entry_project_spent", "project_id", "spent_at"),
        Index("ix_time_entry_user_spent", "username", "spent_at"),
        Index("ix_time_entry_observation", "observation_id"),
        sha256_hex("summary_sha256"),
    )

    id: Mapped[int] = pk()
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"))
    # GitLab's global ID, such as gid://gitlab/Timelog/12.
    timelog_id: Mapped[str] = mapped_column(Text)
    username: Mapped[str | None] = mapped_column(Text)
    # The person's display name in GitLab, as last read.
    user_name: Mapped[str | None] = mapped_column(Text)
    spent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    seconds: Mapped[int] = mapped_column(Integer)
    issue_iid: Mapped[int | None] = mapped_column(BigInteger)
    merge_request_iid: Mapped[int | None] = mapped_column(BigInteger)
    # The issue's or merge request's labels and milestone when the log was read.
    labels: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    milestone: Mapped[str | None] = mapped_column(Text)
    summary_sha256: Mapped[str | None] = mapped_column(Text)
    observation_id: Mapped[int] = mapped_column(ForeignKey("observation.id"))
    created_at: Mapped[datetime] = utc_now()
    updated_at: Mapped[datetime] = utc_now()
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IssueEstimate(Base):
    """An issue's time estimate and total time spent, as GitLab last reported them."""

    __tablename__ = "issue_estimate"
    __table_args__ = (
        Index("ix_issue_estimate_instance", "instance_id"),
        Index("ix_issue_estimate_observation", "observation_id"),
    )

    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"), primary_key=True)
    issue_iid: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    state: Mapped[str | None] = mapped_column(Text)
    estimate_seconds: Mapped[int] = mapped_column(Integer)
    spent_seconds: Mapped[int] = mapped_column(Integer)
    labels: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    milestone: Mapped[str | None] = mapped_column(Text)
    issue_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    observation_id: Mapped[int] = mapped_column(ForeignKey("observation.id"))
    read_at: Mapped[datetime] = utc_now()


class IssueContext(Base):
    """Where an issue with logged time sits in GitLab's planning, as last read.

    Read from the issue's work item: its type and title, parent, top-level ancestor (the first
    of its ancestors, usually an epic), milestone, iteration and estimate. ``iteration_status``
    is ``ok`` or ``unsupported`` (no iterations on this GitLab), so a missing iteration is not
    taken for "none".
    """

    __tablename__ = "issue_context"
    __table_args__ = (
        Index("ix_issue_context_instance", "instance_id"),
        Index("ix_issue_context_observation", "observation_id"),
    )

    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"), primary_key=True)
    issue_iid: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    work_item_type: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    web_url: Mapped[str | None] = mapped_column(Text)
    parent_type: Mapped[str | None] = mapped_column(Text)
    parent_reference: Mapped[str | None] = mapped_column(Text)
    parent_title: Mapped[str | None] = mapped_column(Text)
    top_type: Mapped[str | None] = mapped_column(Text)
    top_reference: Mapped[str | None] = mapped_column(Text)
    top_title: Mapped[str | None] = mapped_column(Text)
    milestone: Mapped[str | None] = mapped_column(Text)
    iteration_status: Mapped[str] = mapped_column(Text)
    iteration: Mapped[str | None] = mapped_column(Text)
    estimate_seconds: Mapped[int | None] = mapped_column(Integer)
    # The issue's own labels, as last read (M29.1).
    labels: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    observation_id: Mapped[int] = mapped_column(ForeignKey("observation.id"))
    read_at: Mapped[datetime] = utc_now()


class MergeRequestContext(Base):
    """A merge request with logged time, as last read (M29.2, ADR-0032): the issues of its own
    project it closes, so its time can follow them when it has no label of its own, and its own
    labels (M29.5; NULL until read)."""

    __tablename__ = "merge_request_context"
    __table_args__ = (Index("ix_merge_request_context_instance", "instance_id"),)

    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"), primary_key=True)
    merge_request_iid: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    closes_issue_iids: Mapped[list[int]] = mapped_column(
        ARRAY(BigInteger), server_default=text("'{}'::bigint[]")
    )
    labels: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    observation_id: Mapped[int] = mapped_column(ForeignKey("observation.id"))
    read_at: Mapped[datetime] = utc_now()


class GitLabTimeCorrection(Base):
    """What an approver asks GitLab to show for a person on an issue or merge request on a day
    (M29.4, ADR-0032). A collection showing it confirms it; the approver may withdraw it."""

    __tablename__ = "gitlab_time_correction"
    __table_args__ = (
        CheckConstraint("item_kind IN ('issue', 'merge_request')", name="item_kind"),
        CheckConstraint("minutes BETWEEN 0 AND 1440", name="minutes"),
        CheckConstraint("withdrawn_at IS NULL OR confirmed_at IS NULL", name="one_end"),
        Index("ix_gitlab_time_correction_person", "person_id"),
    )

    id: Mapped[int] = pk()
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"))
    item_kind: Mapped[str] = mapped_column(Text)
    item_iid: Mapped[int] = mapped_column(BigInteger)
    work_date: Mapped[date] = mapped_column(Date)
    # What GitLab should show for the person on the item that day; 0 to remove it.
    minutes: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text)
    requested_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    requested_at: Mapped[datetime] = utc_now()
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_run_id: Mapped[int | None] = mapped_column(ForeignKey("collection_run.id"))


class GitLabFixCheck(Base):
    """A person said an item on their "Fix in GitLab" list is done (M29.4, ADR-0032): its
    projects are collected again, and the collection confirms it or reopens it."""

    __tablename__ = "gitlab_fix_check"
    __table_args__ = (
        CheckConstraint("outcome IN ('confirmed', 'reopened')", name="outcome"),
        CheckConstraint("(outcome IS NULL) = (settled_at IS NULL)", name="settled"),
        Index("ix_gitlab_fix_check_person", "person_id", "fix_key"),
        Index(
            "uq_gitlab_fix_check_open",
            "person_id",
            "fix_key",
            "instance_id",
            unique=True,
            postgresql_where=text("outcome IS NULL"),
        ),
    )

    id: Mapped[int] = pk()
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"))
    fix_key: Mapped[str] = mapped_column(Text)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    project_ids: Mapped[list[int]] = mapped_column(ARRAY(BigInteger))
    # The first day the collection re-reads.
    read_from: Mapped[date] = mapped_column(Date)
    collection_job_id: Mapped[int | None] = mapped_column(ForeignKey("collection_job.id"))
    marked_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    marked_at: Mapped[datetime] = utc_now()
    outcome: Mapped[str | None] = mapped_column(Text)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    settled_run_id: Mapped[int | None] = mapped_column(ForeignKey("collection_run.id"))


class EpicContext(Base):
    """An epic that issues with time sit under, or that time was recorded on, as last read
    (M29.1, ADR-0032): its title and labels. Read for epics in groups Baluarte knows."""

    __tablename__ = "epic_context"
    __table_args__ = (Index("ix_epic_context_instance", "instance_id"),)

    group_id: Mapped[int] = mapped_column(ForeignKey("gitlab_group.id"), primary_key=True)
    epic_iid: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    title: Mapped[str | None] = mapped_column(Text)
    web_url: Mapped[str | None] = mapped_column(Text)
    labels: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    observation_id: Mapped[int] = mapped_column(ForeignKey("observation.id"))
    read_at: Mapped[datetime] = utc_now()


class TimeCursor(Base):
    """How far a project's time logs and issue estimates have been read.

    ``history_since`` is where its time history starts: the first collection's look-back.
    """

    __tablename__ = "time_cursor"

    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"), primary_key=True)
    history_since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_spent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    issues_updated_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # How far closed issues have been read; null until every closed issue was read once.
    closed_updated_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = utc_now()


# --- Labor cost (roadmap M17, docs/LABOR_COST.md) -------------------------------------------

RATE_KINDS = ("employee", "contractor")
CURRENCY_FORMAT = "^[A-Z]{3}$"


class ReportingCurrency(Base):
    """The one currency costs are reported in, deployment-wide (roadmap M17.1). Append-only
    (trigger); the latest row is in force."""

    __tablename__ = "reporting_currency"
    __table_args__ = (
        CheckConstraint(f"currency ~ '{CURRENCY_FORMAT}'", name="currency_format"),
        CheckConstraint("reason IS NULL OR length(reason) <= 1000", name="reason_length"),
    )

    id: Mapped[int] = pk()
    currency: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    set_by: Mapped[str] = mapped_column(Text)
    set_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    set_at: Mapped[datetime] = utc_now()


class ExchangeRate(Base):
    """One unit of ``currency`` in ``reporting_currency``, from a date (roadmap M17.1). Never
    rewritten or deleted: only ended, once, with a reason (trigger). One open rate per pair and
    date."""

    __tablename__ = "exchange_rate"
    __table_args__ = (
        Index(
            "uq_exchange_rate_open",
            "currency",
            "reporting_currency",
            "effective_from",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        CheckConstraint(f"currency ~ '{CURRENCY_FORMAT}'", name="currency_format"),
        CheckConstraint(
            f"reporting_currency ~ '{CURRENCY_FORMAT}' AND reporting_currency <> currency",
            name="reporting_currency_other",
        ),
        CheckConstraint("rate > 0", name="rate_positive"),
        CheckConstraint("length(source) BETWEEN 1 AND 500", name="source_length"),
        CheckConstraint(
            "(ended_at IS NULL) = (ended_by IS NULL) AND (ended_at IS NULL) = (end_reason IS NULL)",
            name="ended_by_whom",
        ),
    )

    id: Mapped[int] = pk()
    currency: Mapped[str] = mapped_column(Text)
    reporting_currency: Mapped[str] = mapped_column(Text)
    rate: Mapped[Decimal] = mapped_column(Numeric(20, 10))
    effective_from: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(Text)


class LaborRate(Base):
    """A person's hourly rate from a date (roadmap M17.1): ``employee`` or ``contractor``, in a
    currency, with a loaded-cost factor. Pay: read only with ``rates:read``. Never rewritten or
    deleted: a newer rate supersedes it from its date, or it is ended, once, with a reason
    (trigger). One open rate per person and date."""

    __tablename__ = "labor_rate"
    __table_args__ = (
        Index(
            "uq_labor_rate_open",
            "person_id",
            "effective_from",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        one_of("kind", RATE_KINDS),
        CheckConstraint(f"currency ~ '{CURRENCY_FORMAT}'", name="currency_format"),
        CheckConstraint("hourly_amount > 0", name="amount_positive"),
        CheckConstraint("loaded_factor >= 1 AND loaded_factor <= 10", name="factor_range"),
        CheckConstraint("note IS NULL OR length(note) <= 1000", name="note_length"),
        CheckConstraint(
            "(ended_at IS NULL) = (ended_by IS NULL) AND (ended_at IS NULL) = (end_reason IS NULL)",
            name="ended_by_whom",
        ),
    )

    id: Mapped[int] = pk()
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"), index=True)
    kind: Mapped[str] = mapped_column(Text)
    hourly_amount: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    currency: Mapped[str] = mapped_column(Text)
    loaded_factor: Mapped[Decimal] = mapped_column(Numeric(6, 4), server_default=text("1"))
    effective_from: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(Text)


CLASSIFICATION_TARGETS = ("project", "epic", "issue", "category")
TREATMENTS = ("capex", "opex", "mixed")
CLASSIFICATION_STATES = ("proposed", "approved", "rejected", "withdrawn", "superseded")
PROJECT_PHASES = ("preliminary", "development", "post_implementation")


class CapitalizationPolicy(Base):
    """A capitalization policy kept by finance (roadmap M17.2). Its text lives in versions.
    Never deleted (trigger); only its name and whether it is archived change."""

    __tablename__ = "capitalization_policy"
    __table_args__ = (CheckConstraint("length(name) BETWEEN 1 AND 200", name="name_length"),)

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(Text, unique=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()


class CapitalizationPolicyVersion(Base):
    """A version of a policy's text from a date. Append-only (trigger); numbered from 1."""

    __tablename__ = "capitalization_policy_version"
    __table_args__ = (
        UniqueConstraint("policy_id", "version"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("length(body) BETWEEN 1 AND 20000", name="body_length"),
    )

    id: Mapped[int] = pk()
    policy_id: Mapped[int] = mapped_column(ForeignKey("capitalization_policy.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    effective_from: Mapped[date] = mapped_column(Date)
    body: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()


class CostClassification(Base):
    """How time on a project, epic, issue or work category is treated from a date (roadmap
    M17.2): ``capex``, ``opex`` or ``mixed`` with a CapEx percentage. Engineering proposes,
    finance approves citing a policy version, and may change the treatment (the proposal is kept
    in ``proposed_*``). ``always_opex`` marks a category whose time is OpEx whatever else applies.

    ``target_key`` names the target (``project:<id>``, ``issue:<project>:<iid>``,
    ``epic:<group>:<iid>``, ``category:<id>``): one open proposal and one approved
    classification per target and date. Only the decision and supersession change (trigger)."""

    __tablename__ = "cost_classification"
    __table_args__ = (
        Index(
            "uq_cost_classification_proposed",
            "target_key",
            "effective_from",
            unique=True,
            postgresql_where=text("state = 'proposed'"),
        ),
        Index(
            "uq_cost_classification_approved",
            "target_key",
            "effective_from",
            unique=True,
            postgresql_where=text("state = 'approved'"),
        ),
        one_of("target_kind", CLASSIFICATION_TARGETS),
        one_of("treatment", TREATMENTS),
        one_of("state", CLASSIFICATION_STATES),
        CheckConstraint(
            "(target_kind = 'project' AND project_id IS NOT NULL AND group_id IS NULL"
            " AND item_iid IS NULL AND category_id IS NULL)"
            " OR (target_kind = 'issue' AND project_id IS NOT NULL AND item_iid IS NOT NULL"
            " AND group_id IS NULL AND category_id IS NULL)"
            " OR (target_kind = 'epic' AND group_id IS NOT NULL AND item_iid IS NOT NULL"
            " AND project_id IS NULL AND category_id IS NULL)"
            " OR (target_kind = 'category' AND category_id IS NOT NULL AND project_id IS NULL"
            " AND group_id IS NULL AND item_iid IS NULL)",
            name="target_shape",
        ),
        CheckConstraint(
            "(treatment = 'capex' AND capex_percent = 100)"
            " OR (treatment = 'opex' AND capex_percent = 0)"
            " OR (treatment = 'mixed' AND capex_percent BETWEEN 1 AND 99)",
            name="treatment_percent",
        ),
        CheckConstraint(
            "(proposed_treatment = 'capex' AND proposed_capex_percent = 100)"
            " OR (proposed_treatment = 'opex' AND proposed_capex_percent = 0)"
            " OR (proposed_treatment = 'mixed' AND proposed_capex_percent BETWEEN 1 AND 99)",
            name="proposed_treatment_percent",
        ),
        CheckConstraint(
            "NOT always_opex OR (target_kind = 'category' AND treatment = 'opex')",
            name="always_opex_category",
        ),
        CheckConstraint("length(rationale) BETWEEN 1 AND 4000", name="rationale_length"),
        CheckConstraint(
            "decision_note IS NULL OR length(decision_note) <= 4000", name="note_length"
        ),
        CheckConstraint(
            "(state = 'proposed') = (decided_at IS NULL)"
            " AND (decided_at IS NULL) = (decided_by IS NULL)",
            name="decided_by_whom",
        ),
        CheckConstraint(
            "state NOT IN ('approved', 'superseded') OR policy_version_id IS NOT NULL",
            name="approved_cites_policy",
        ),
        CheckConstraint("(state = 'superseded') = (superseded_at IS NOT NULL)", name="superseded"),
    )

    id: Mapped[int] = pk()
    target_kind: Mapped[str] = mapped_column(Text)
    target_key: Mapped[str] = mapped_column(Text, index=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("gitlab_project.id"))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("gitlab_group.id"))
    item_iid: Mapped[int | None] = mapped_column(BigInteger)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("work_category.id"))
    effective_from: Mapped[date] = mapped_column(Date)
    treatment: Mapped[str] = mapped_column(Text)
    capex_percent: Mapped[int] = mapped_column(SmallInteger)
    always_opex: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    rationale: Mapped[str] = mapped_column(Text)
    proposed_treatment: Mapped[str] = mapped_column(Text)
    proposed_capex_percent: Mapped[int] = mapped_column(SmallInteger)
    state: Mapped[str] = mapped_column(Text, server_default=text("'proposed'"))
    proposed_by: Mapped[str] = mapped_column(Text)
    proposed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    proposed_at: Mapped[datetime] = utc_now()
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    policy_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("capitalization_policy_version.id")
    )
    development_review: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


LABEL_MAP_STATES = ("proposed", "approved", "rejected", "withdrawn", "superseded")


class LabelMapVersion(Base):
    """A version of the label map (M29.1, ADR-0032): which of the organization's labels mean
    CapEx, OpEx or a mixed share, from a date, citing a capitalization policy version. Finance
    proposes; another finance user approves or rejects. One proposal waits at a time, and one
    approved version per date; the latest approved on or before a day is in force. Only the
    decision and supersession change (trigger)."""

    __tablename__ = "label_map_version"
    __table_args__ = (
        Index(
            "uq_label_map_version_proposed",
            "state",
            unique=True,
            postgresql_where=text("state = 'proposed'"),
        ),
        Index(
            "uq_label_map_version_approved",
            "effective_from",
            unique=True,
            postgresql_where=text("state = 'approved'"),
        ),
        one_of("state", LABEL_MAP_STATES),
        CheckConstraint("length(rationale) BETWEEN 1 AND 4000", name="rationale_length"),
        CheckConstraint(
            "decision_note IS NULL OR length(decision_note) <= 4000", name="note_length"
        ),
        CheckConstraint(
            "(state = 'proposed') = (decided_at IS NULL)"
            " AND (decided_at IS NULL) = (decided_by IS NULL)",
            name="decided_by_whom",
        ),
        CheckConstraint("(state = 'superseded') = (superseded_at IS NOT NULL)", name="superseded"),
    )

    id: Mapped[int] = pk()
    version: Mapped[int] = mapped_column(Integer, unique=True)
    effective_from: Mapped[date] = mapped_column(Date)
    policy_version_id: Mapped[int] = mapped_column(ForeignKey("capitalization_policy_version.id"))
    rationale: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default=text("'proposed'"))
    proposed_by: Mapped[str] = mapped_column(Text)
    proposed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    proposed_at: Mapped[datetime] = utc_now()
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    development_review: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LabelMapEntry(Base):
    """One label of a label map version and its treatment. ``label_key`` is the label in lower
    case, which is what matching uses. Never changed or deleted (trigger)."""

    __tablename__ = "label_map_entry"
    __table_args__ = (
        UniqueConstraint("version_id", "label_key"),
        one_of("treatment", TREATMENTS),
        CheckConstraint(
            "(treatment = 'capex' AND capex_percent = 100)"
            " OR (treatment = 'opex' AND capex_percent = 0)"
            " OR (treatment = 'mixed' AND capex_percent BETWEEN 1 AND 99)",
            name="treatment_percent",
        ),
        CheckConstraint("length(label) BETWEEN 1 AND 255", name="label_length"),
        CheckConstraint("label_key = lower(label)", name="label_key_lower"),
    )

    id: Mapped[int] = pk()
    version_id: Mapped[int] = mapped_column(ForeignKey("label_map_version.id"), index=True)
    label: Mapped[str] = mapped_column(Text)
    label_key: Mapped[str] = mapped_column(Text)
    treatment: Mapped[str] = mapped_column(Text)
    capex_percent: Mapped[int] = mapped_column(SmallInteger)


class ProjectPhase(Base):
    """A project's development phase from a date, kept by finance (roadmap M17.2).
    ``preliminary`` and ``post_implementation`` make the project's time OpEx. Append-only
    (trigger); the latest row on or before a day is in force."""

    __tablename__ = "project_phase"
    __table_args__ = (
        UniqueConstraint("project_id", "effective_from"),
        one_of("phase", PROJECT_PHASES),
        CheckConstraint("reason IS NULL OR length(reason) <= 1000", name="reason_length"),
    )

    id: Mapped[int] = pk()
    project_id: Mapped[int] = mapped_column(ForeignKey("gitlab_project.id"), index=True)
    phase: Mapped[str] = mapped_column(Text)
    effective_from: Mapped[date] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(Text)
    set_by: Mapped[str] = mapped_column(Text)
    set_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    set_at: Mapped[datetime] = utc_now()


COST_STATES = ("actual", "provisional", "unpriced")
ADJUSTMENT_KINDS = ("added", "changed", "removed")


class PeriodClose(Base):
    """A calendar month closed by finance (roadmap M17.4), with its totals and the digest of its
    frozen cost lines. Reopening sets ``reopened_*`` once; the close stays readable and a later
    close is a new row. One close in force (not reopened) per month. Otherwise never changed or
    deleted (trigger)."""

    __tablename__ = "period_close"
    __table_args__ = (
        Index(
            "uq_period_close_in_force",
            "month",
            unique=True,
            postgresql_where=text("reopened_at IS NULL"),
        ),
        CheckConstraint("extract(day FROM month) = 1", name="month_first_day"),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest_hex"),
        CheckConstraint("note IS NULL OR length(note) <= 2000", name="note_length"),
        CheckConstraint(
            "(reopened_at IS NULL) = (reopened_by IS NULL)"
            " AND (reopened_at IS NULL) = (reopen_reason IS NULL)",
            name="reopened_by_whom",
        ),
        CheckConstraint(
            "reopen_reason IS NULL OR length(reopen_reason) BETWEEN 1 AND 2000",
            name="reopen_reason_length",
        ),
    )

    id: Mapped[int] = pk()
    month: Mapped[date] = mapped_column(Date, index=True)
    reporting_currency: Mapped[str | None] = mapped_column(Text)
    totals: Mapped[dict[str, Any]] = mapped_column(JSONB)
    lines: Mapped[int] = mapped_column(Integer)
    adjustments: Mapped[int] = mapped_column(Integer)
    digest: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    closed_by: Mapped[str] = mapped_column(Text)
    closed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    closed_at: Mapped[datetime] = utc_now()
    reopened_by: Mapped[str | None] = mapped_column(Text)
    reopened_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    reopened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reopen_reason: Mapped[str | None] = mapped_column(Text)


class PeriodCostLine(Base):
    """A cost line as it stood when its month closed (roadmap M17.4): the approved timesheet line,
    the rate, exchange rate and classification used, and the amounts. ``line_key`` names the
    work across timesheet versions (person, source record and day). Never changed or deleted
    (trigger)."""

    __tablename__ = "period_cost_line"
    __table_args__ = (
        UniqueConstraint("close_id", "line_key"),
        one_of("state", COST_STATES),
    )

    id: Mapped[int] = pk()
    close_id: Mapped[int] = mapped_column(ForeignKey("period_close.id"), index=True)
    line_key: Mapped[str] = mapped_column(Text)
    timesheet_line_id: Mapped[int] = mapped_column(ForeignKey("timesheet_line.id"))
    timesheet_id: Mapped[int] = mapped_column(ForeignKey("timesheet.id"))
    timesheet_version: Mapped[int] = mapped_column(Integer)
    line_digest: Mapped[str] = mapped_column(Text)
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"))
    work_date: Mapped[date] = mapped_column(Date)
    minutes: Mapped[int] = mapped_column(Integer)
    hours: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    category: Mapped[str | None] = mapped_column(Text)
    reference: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    rate_id: Mapped[int | None] = mapped_column(ForeignKey("labor_rate.id"))
    hourly_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    rate_currency: Mapped[str | None] = mapped_column(Text)
    loaded_factor: Mapped[Decimal | None] = mapped_column(Numeric(6, 4))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    exchange_rate_id: Mapped[int | None] = mapped_column(ForeignKey("exchange_rate.id"))
    exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 10))
    reporting_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    treatment: Mapped[str | None] = mapped_column(Text)
    capex_percent: Mapped[int] = mapped_column(SmallInteger)
    classified_by: Mapped[str | None] = mapped_column(Text)
    classification_id: Mapped[int | None] = mapped_column(ForeignKey("cost_classification.id"))
    policy_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("capitalization_policy_version.id")
    )
    # The label map version whose labels classified the line (M29.2).
    label_map_version_id: Mapped[int | None] = mapped_column(ForeignKey("label_map_version.id"))
    phase: Mapped[str | None] = mapped_column(Text)
    capex: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    opex: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))


class CostAdjustment(Base):
    """A change to a closed month's cost, posted when a later month closes (roadmap M17.4): time
    approved late (``added``), a correction or a changed rate or classification (``changed``), or
    time no longer approved (``removed``). Deltas are in the reporting currency; ``month`` is the
    month it adjusts and ``close_id`` the close it was posted in. Never changed or deleted
    (trigger)."""

    __tablename__ = "cost_adjustment"
    __table_args__ = (
        one_of("kind", ADJUSTMENT_KINDS),
        CheckConstraint("extract(day FROM month) = 1", name="month_first_day"),
    )

    id: Mapped[int] = pk()
    close_id: Mapped[int] = mapped_column(ForeignKey("period_close.id"), index=True)
    month: Mapped[date] = mapped_column(Date, index=True)
    line_key: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"))
    work_date: Mapped[date] = mapped_column(Date)
    reference: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(Text)
    # The frozen line it adjusts, when the month closed with one.
    previous_line_id: Mapped[int | None] = mapped_column(ForeignKey("period_cost_line.id"))
    # The approved timesheet line it reflects, unless the time was removed.
    timesheet_line_id: Mapped[int | None] = mapped_column(ForeignKey("timesheet_line.id"))
    timesheet_version: Mapped[int | None] = mapped_column(Integer)
    previous_state: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str | None] = mapped_column(Text)
    hours_delta: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    amount_delta: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    capex_delta: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    opex_delta: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    provisional_delta: Mapped[Decimal] = mapped_column(Numeric(18, 4))


PLAN_ITEM_LEVELS = ("portfolio", "program", "initiative", "milestone")
PLAN_ITEM_STATES = ("proposed", "active", "on_hold", "done", "cancelled")
PLAN_ITEM_PRIORITIES = ("critical", "high", "medium", "low")


class PlanItem(Base):
    """A portfolio, program, initiative or milestone (roadmap M18.1, docs/PORTFOLIO.md).

    Fixed levels: a portfolio has no parent, and every other item's parent is the level above
    (trigger). Never deleted (trigger): done or cancelled instead. Every change after creation is
    kept in ``plan_item_change``."""

    __tablename__ = "plan_item"
    __table_args__ = (
        one_of("level", PLAN_ITEM_LEVELS),
        one_of("state", PLAN_ITEM_STATES),
        one_of("priority", PLAN_ITEM_PRIORITIES),
        CheckConstraint("length(name) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint(
            "description IS NULL OR length(description) <= 10000", name="description_length"
        ),
        CheckConstraint("(level = 'portfolio') = (parent_id IS NULL)", name="parent_by_level"),
        CheckConstraint(
            "start_on IS NULL OR target_on IS NULL OR start_on <= target_on",
            name="dates_in_order",
        ),
    )

    id: Mapped[int] = pk()
    level: Mapped[str] = mapped_column(Text)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("plan_item.id"), index=True)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    state: Mapped[str] = mapped_column(Text, server_default="proposed")
    priority: Mapped[str] = mapped_column(Text, server_default="medium")
    start_on: Mapped[date | None] = mapped_column(Date)
    target_on: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    updated_at: Mapped[datetime] = utc_now()


class PlanItemChange(Base):
    """One field of a plan item changed (roadmap M18.1): the values before and after, who changed
    it, when and why. A moved target date stays visible as moved. Append-only (trigger)."""

    __tablename__ = "plan_item_change"
    __table_args__ = (
        CheckConstraint("reason IS NULL OR length(reason) <= 2000", name="reason_length"),
    )

    id: Mapped[int] = pk()
    item_id: Mapped[int] = mapped_column(ForeignKey("plan_item.id"), index=True)
    field: Mapped[str] = mapped_column(Text)
    before: Mapped[Any] = mapped_column(JSONB, nullable=True)
    after: Mapped[Any] = mapped_column(JSONB, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text)
    changed_by: Mapped[str] = mapped_column(Text)
    changed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    changed_at: Mapped[datetime] = utc_now()


class Product(Base):
    """A product label for initiatives (roadmap M18.1): for filtering and grouping, never for
    rolling up money. Archived, never deleted."""

    __tablename__ = "product"
    __table_args__ = (
        Index("uq_product_name", text("lower(name)"), unique=True),
        CheckConstraint("length(name) BETWEEN 1 AND 100", name="name_length"),
    )

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()


class PlanItemProduct(Base):
    """An initiative labeled with a product (roadmap M18.1). Changes are kept as plan item
    changes of the ``products`` field."""

    __tablename__ = "plan_item_product"

    item_id: Mapped[int] = mapped_column(ForeignKey("plan_item.id"), primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"), primary_key=True)


PLAN_LINK_KINDS = ("project", "epic", "issue", "merge_request")


class PlanLink(Base):
    """Provider work linked to an initiative or milestone (roadmap M18.2, docs/PORTFOLIO.md).

    ``target_key`` names the work (``project:<id>``, ``epic:<group id>:<iid>``,
    ``issue:<project id>:<iid>``, ``merge_request:<project id>:<iid>``); ``scope`` is the linked
    item's level. A work item has at most one open link per scope, so it belongs to one initiative
    at a time. Links are in force from ``effective_from`` to ``effective_to`` (inclusive, open
    when null); ending sets ``effective_to`` and ``ended_*`` once (trigger). Never deleted."""

    __tablename__ = "plan_link"
    __table_args__ = (
        Index(
            "uq_plan_link_open",
            "scope",
            "target_key",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index("ix_plan_link_target_key", "target_key"),
        one_of("scope", ("initiative", "milestone")),
        one_of("target_kind", PLAN_LINK_KINDS),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from - 1", name="dates_in_order"
        ),
        CheckConstraint(
            "(ended_at IS NULL) = (ended_by IS NULL)"
            " AND (ended_at IS NULL) = (effective_to IS NULL)",
            name="ended_by_whom",
        ),
        CheckConstraint("reason IS NULL OR length(reason) <= 2000", name="reason_length"),
        CheckConstraint(
            "end_reason IS NULL OR length(end_reason) <= 2000", name="end_reason_length"
        ),
    )

    id: Mapped[int] = pk()
    item_id: Mapped[int] = mapped_column(ForeignKey("plan_item.id"), index=True)
    scope: Mapped[str] = mapped_column(Text)
    target_kind: Mapped[str] = mapped_column(Text)
    target_key: Mapped[str] = mapped_column(Text)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("gitlab_project.id"))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("gitlab_group.id"))
    iid: Mapped[int | None] = mapped_column(BigInteger)
    reference: Mapped[str] = mapped_column(Text)
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(Text)


PLAN_DEPENDENCY_KINDS = ("blocks", "relates")
PLAN_RISK_LEVELS = ("low", "medium", "high")
PLAN_RISK_STATES = ("open", "mitigated", "accepted", "closed")
PLAN_ASSUMPTION_STATES = ("open", "held", "broken")
PLAN_STATUSES = ("on_track", "at_risk", "off_track")


class PlanDependency(Base):
    """``item_id`` depends on ``depends_on_id`` (roadmap M18.3). ``blocks`` dependencies never form
    a cycle (checked on adding). One open dependency per pair; ended once, never deleted."""

    __tablename__ = "plan_dependency"
    __table_args__ = (
        Index(
            "uq_plan_dependency_open",
            "item_id",
            "depends_on_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        one_of("kind", PLAN_DEPENDENCY_KINDS),
        CheckConstraint("item_id <> depends_on_id", name="not_itself"),
        CheckConstraint("(ended_at IS NULL) = (ended_by IS NULL)", name="ended_by_whom"),
        CheckConstraint("reason IS NULL OR length(reason) <= 2000", name="reason_length"),
        CheckConstraint(
            "end_reason IS NULL OR length(end_reason) <= 2000", name="end_reason_length"
        ),
    )

    id: Mapped[int] = pk()
    item_id: Mapped[int] = mapped_column(ForeignKey("plan_item.id"), index=True)
    depends_on_id: Mapped[int] = mapped_column(ForeignKey("plan_item.id"), index=True)
    kind: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(Text)


class PlanRisk(Base):
    """A risk to an initiative or milestone (roadmap M18.3). Accepting needs ``state_reason``.
    Changes are kept in ``plan_record_change``; never deleted (trigger)."""

    __tablename__ = "plan_risk"
    __table_args__ = (
        one_of("likelihood", PLAN_RISK_LEVELS),
        one_of("impact", PLAN_RISK_LEVELS),
        one_of("state", PLAN_RISK_STATES),
        CheckConstraint("length(title) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint(
            "mitigation IS NULL OR length(mitigation) <= 10000", name="mitigation_length"
        ),
        CheckConstraint(
            "state <> 'accepted' OR state_reason IS NOT NULL", name="accepted_with_reason"
        ),
        CheckConstraint(
            "state_reason IS NULL OR length(state_reason) <= 2000", name="state_reason_length"
        ),
    )

    id: Mapped[int] = pk()
    item_id: Mapped[int] = mapped_column(ForeignKey("plan_item.id"), index=True)
    title: Mapped[str] = mapped_column(Text)
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    likelihood: Mapped[str] = mapped_column(Text)
    impact: Mapped[str] = mapped_column(Text)
    mitigation: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="open")
    state_reason: Mapped[str | None] = mapped_column(Text)
    review_on: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    updated_at: Mapped[datetime] = utc_now()


class PlanAssumption(Base):
    """An assumption an initiative rests on (roadmap M18.3), checked by a date and marked held or
    broken. Changes are kept in ``plan_record_change``; never deleted (trigger)."""

    __tablename__ = "plan_assumption"
    __table_args__ = (
        one_of("state", PLAN_ASSUMPTION_STATES),
        CheckConstraint("length(statement) BETWEEN 1 AND 2000", name="statement_length"),
    )

    id: Mapped[int] = pk()
    item_id: Mapped[int] = mapped_column(ForeignKey("plan_item.id"), index=True)
    statement: Mapped[str] = mapped_column(Text)
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    check_by: Mapped[date | None] = mapped_column(Date)
    state: Mapped[str] = mapped_column(Text, server_default="open")
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    updated_at: Mapped[datetime] = utc_now()


class PlanRecordChange(Base):
    """A field changed on a risk or assumption, with who, when and why. Append-only."""

    __tablename__ = "plan_record_change"
    __table_args__ = (
        Index("ix_plan_record_change_record", "record_type", "record_id"),
        one_of("record_type", ("risk", "assumption")),
        CheckConstraint("reason IS NULL OR length(reason) <= 2000", name="reason_length"),
    )

    id: Mapped[int] = pk()
    record_type: Mapped[str] = mapped_column(Text)
    record_id: Mapped[int] = mapped_column(BigInteger)
    field: Mapped[str] = mapped_column(Text)
    before: Mapped[Any] = mapped_column(JSONB, nullable=True)
    after: Mapped[Any] = mapped_column(JSONB, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text)
    changed_by: Mapped[str] = mapped_column(Text)
    changed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    changed_at: Mapped[datetime] = utc_now()


class PlanStatus(Base):
    """A manager's delivery status for an initiative, as reported (roadmap M18.3). The latest is
    current; earlier reports stay. Append-only."""

    __tablename__ = "plan_status"
    __table_args__ = (
        Index("ix_plan_status_item_reported", "item_id", "reported_at"),
        one_of("status", PLAN_STATUSES),
        CheckConstraint("note IS NULL OR length(note) <= 2000", name="note_length"),
    )

    id: Mapped[int] = pk()
    item_id: Mapped[int] = mapped_column(ForeignKey("plan_item.id"))
    status: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    reported_by: Mapped[str] = mapped_column(Text)
    reported_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    reported_at: Mapped[datetime] = utc_now()


class Team(Base):
    """A named set of people with dated membership and a lead (roadmap M18.4). Archived, never
    deleted (trigger)."""

    __tablename__ = "team"
    __table_args__ = (
        Index("uq_team_name", text("lower(name)"), unique=True),
        CheckConstraint("length(name) BETWEEN 1 AND 100", name="name_length"),
    )

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(Text)
    lead_person_id: Mapped[int | None] = mapped_column(ForeignKey("person.id"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    updated_at: Mapped[datetime] = utc_now()


class TeamMember(Base):
    """A person on a team from ``start_on`` to ``end_on`` (inclusive; open when null). A person's
    memberships of one team never overlap. Ended once, never deleted (trigger)."""

    __tablename__ = "team_member"
    __table_args__ = (
        Index("ix_team_member_team_person", "team_id", "person_id"),
        Index("ix_team_member_person", "person_id"),
        CheckConstraint("end_on IS NULL OR end_on >= start_on - 1", name="dates_in_order"),
    )

    id: Mapped[int] = pk()
    team_id: Mapped[int] = mapped_column(ForeignKey("team.id"))
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"))
    start_on: Mapped[date] = mapped_column(Date)
    end_on: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlanAllocation(Base):
    """A planned share of a person or a team for an initiative in a month (roadmap M18.4). A plan,
    never an actual. Changing one withdraws it and adds the new share; withdrawn rows stay. One
    current allocation per initiative, month and person or team."""

    __tablename__ = "plan_allocation"
    __table_args__ = (
        Index(
            "uq_plan_allocation_current",
            "item_id",
            "month",
            text("coalesce(person_id, 0)"),
            text("coalesce(team_id, 0)"),
            unique=True,
            postgresql_where=text("withdrawn_at IS NULL"),
        ),
        Index("ix_plan_allocation_month", "month"),
        CheckConstraint("(person_id IS NULL) <> (team_id IS NULL)", name="person_or_team"),
        CheckConstraint("percent > 0 AND percent <= 100", name="percent_range"),
        CheckConstraint("extract(day FROM month) = 1", name="first_of_month"),
        CheckConstraint(
            "(withdrawn_at IS NULL) = (withdrawn_by IS NULL)", name="withdrawn_by_whom"
        ),
        CheckConstraint("reason IS NULL OR length(reason) <= 2000", name="reason_length"),
    )

    id: Mapped[int] = pk()
    item_id: Mapped[int] = mapped_column(ForeignKey("plan_item.id"), index=True)
    month: Mapped[date] = mapped_column(Date)
    person_id: Mapped[int | None] = mapped_column(ForeignKey("person.id"))
    team_id: Mapped[int | None] = mapped_column(ForeignKey("team.id"))
    percent: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    withdrawn_by: Mapped[str | None] = mapped_column(Text)
    withdrawn_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlanBudget(Base):
    """An initiative's budget for a period of months, in hours, in the reporting currency, or
    both (roadmap M18.5). Set by finance. A change is a new version of the same period with a
    reason; the latest version is current and earlier ones stay. Append-only (trigger)."""

    __tablename__ = "plan_budget"
    __table_args__ = (
        UniqueConstraint("item_id", "start_month", "end_month", "version"),
        CheckConstraint("extract(day FROM start_month) = 1", name="start_first_of_month"),
        CheckConstraint("extract(day FROM end_month) = 1", name="end_first_of_month"),
        CheckConstraint("end_month >= start_month", name="months_in_order"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("hours IS NOT NULL OR amount IS NOT NULL", name="hours_or_amount"),
        CheckConstraint("hours IS NULL OR hours >= 0", name="hours_not_negative"),
        CheckConstraint("amount IS NULL OR amount >= 0", name="amount_not_negative"),
        CheckConstraint("(amount IS NULL) = (currency IS NULL)", name="amount_currency"),
        CheckConstraint("version = 1 OR reason IS NOT NULL", name="change_has_reason"),
        CheckConstraint("reason IS NULL OR length(reason) <= 2000", name="reason_length"),
    )

    id: Mapped[int] = pk()
    item_id: Mapped[int] = mapped_column(ForeignKey("plan_item.id"), index=True)
    start_month: Mapped[date] = mapped_column(Date)
    end_month: Mapped[date] = mapped_column(Date)
    version: Mapped[int] = mapped_column(Integer)
    hours: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    currency: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()


ORG_UNIT_KINDS = ("department", "cost_center")


class OrgUnit(Base):
    """A department or cost center (roadmap M19.1): a short code and a name, kept by
    administrators. Archived once, never deleted; kind and code never change (trigger)."""

    __tablename__ = "org_unit"
    __table_args__ = (
        Index("uq_org_unit_kind_code", "kind", text("lower(code)"), unique=True),
        one_of("kind", ORG_UNIT_KINDS),
        CheckConstraint("code ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$'", name="code_format"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint("(archived_at IS NULL) = (archived_by IS NULL)", name="archived_by_whom"),
    )

    id: Mapped[int] = pk()
    kind: Mapped[str] = mapped_column(Text)
    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    archived_by: Mapped[str | None] = mapped_column(Text)
    archived_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PersonOrgUnit(Base):
    """A person's department or cost center from a date (roadmap M19.1); no unit means none from
    that date. Append-only (trigger); the latest row per kind on or before a date is in force."""

    __tablename__ = "person_org_unit"
    __table_args__ = (
        Index("ix_person_org_unit_person_id", "person_id", "kind", "effective_from"),
        one_of("kind", ORG_UNIT_KINDS),
        CheckConstraint("reason IS NULL OR char_length(reason) <= 1000", name="reason_length"),
    )

    id: Mapped[int] = pk()
    person_id: Mapped[int] = mapped_column(ForeignKey("person.id"))
    kind: Mapped[str] = mapped_column(Text)
    org_unit_id: Mapped[int | None] = mapped_column(ForeignKey("org_unit.id"), index=True)
    effective_from: Mapped[date] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(Text)
    set_by: Mapped[str] = mapped_column(Text)
    set_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    set_at: Mapped[datetime] = utc_now()


class FiscalCalendar(Base):
    """The month the fiscal year starts in, from the first month of a fiscal year (roadmap
    M19.1). Append-only (trigger); the latest row on or before a month is in force, January
    before any row."""

    __tablename__ = "fiscal_calendar"
    __table_args__ = (
        CheckConstraint("start_month BETWEEN 1 AND 12", name="start_month_range"),
        CheckConstraint(
            "extract(day FROM effective_from) = 1 "
            "AND extract(month FROM effective_from) = start_month",
            name="starts_a_year",
        ),
        CheckConstraint("reason IS NULL OR char_length(reason) <= 1000", name="reason_length"),
    )

    id: Mapped[int] = pk()
    start_month: Mapped[int] = mapped_column(SmallInteger)
    effective_from: Mapped[date] = mapped_column(Date, unique=True)
    reason: Mapped[str | None] = mapped_column(Text)
    set_by: Mapped[str] = mapped_column(Text)
    set_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    set_at: Mapped[datetime] = utc_now()


class OrgBudget(Base):
    """A department's or cost center's budget for a period of months, in hours, an amount or
    both (roadmap M19.3). Set by finance. A change is a new version of the same period with a
    reason; the latest version is current. Append-only (trigger)."""

    __tablename__ = "org_budget"
    __table_args__ = (
        UniqueConstraint("org_unit_id", "start_month", "end_month", "version"),
        CheckConstraint("extract(day FROM start_month) = 1", name="start_first_of_month"),
        CheckConstraint("extract(day FROM end_month) = 1", name="end_first_of_month"),
        CheckConstraint("end_month >= start_month", name="months_in_order"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("hours IS NOT NULL OR amount IS NOT NULL", name="hours_or_amount"),
        CheckConstraint("hours IS NULL OR hours >= 0", name="hours_not_negative"),
        CheckConstraint("amount IS NULL OR amount >= 0", name="amount_not_negative"),
        CheckConstraint("(amount IS NULL) = (currency IS NULL)", name="amount_currency"),
        CheckConstraint("version = 1 OR reason IS NOT NULL", name="change_has_reason"),
        CheckConstraint("reason IS NULL OR length(reason) <= 2000", name="reason_length"),
    )

    id: Mapped[int] = pk()
    org_unit_id: Mapped[int] = mapped_column(ForeignKey("org_unit.id"), index=True)
    start_month: Mapped[date] = mapped_column(Date)
    end_month: Mapped[date] = mapped_column(Date)
    version: Mapped[int] = mapped_column(Integer)
    hours: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    currency: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()


ORG_UNIT_KINDS = ("department", "cost_center")


DEPLOYMENT_ENVIRONMENTS = ("live", "sandbox")


class DeploymentEnvironment(Base):
    """Whether this database holds live data or the sandbox's fictional data (roadmap M20.1).
    One row, ``live`` from the start; it becomes ``sandbox`` only while the database is empty,
    and never changes after that (trigger)."""

    __tablename__ = "deployment_environment"
    __table_args__ = (
        CheckConstraint("id = 1", name="one_row"),
        CheckConstraint(
            "environment IN ('live', 'sandbox')",
            name="environment_known",
        ),
    )

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    environment: Mapped[str] = mapped_column(Text)
    set_at: Mapped[datetime] = utc_now()


class ChangeRequest(Base):
    """A change asked of an administrator, saved from Changes to request (ADR-0030, M27.2).

    ``open`` is saved, ``sent`` has gone out (``sent_via``, latest first), ``done`` was set by an
    evaluation once none of its findings is open, ``withdrawn`` by a person with a note. The
    change, who and where are copied when saved, so the request reads as it was sent. One open or
    sent request per connection and change (``key``).
    """

    __tablename__ = "change_request"
    __table_args__ = (
        Index(
            "uq_change_request_active",
            "instance_id",
            "key",
            unique=True,
            postgresql_where=text("state IN ('open', 'sent')"),
        ),
        one_of("kind", CHANGE_REQUEST_KINDS),
        one_of("state", CHANGE_REQUEST_STATES),
        one_of("sent_via", CHANGE_REQUEST_CHANNELS),
        CheckConstraint("(sent_via IS NULL) = (sent_at IS NULL)", name="sent_complete"),
        CheckConstraint("state <> 'sent' OR sent_at IS NOT NULL", name="sent_has_time"),
        CheckConstraint("(state = 'done') = (done_at IS NOT NULL)", name="done_has_time"),
        CheckConstraint(
            "(state = 'withdrawn') = (withdrawn_at IS NOT NULL)"
            " AND (withdrawn_at IS NULL) = (withdrawn_by_user_id IS NULL)",
            name="withdrawn_complete",
        ),
    )

    id: Mapped[int] = pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspace.id"), index=True)
    instance_id: Mapped[int] = mapped_column(ForeignKey("gitlab_instance.id"), index=True)
    key: Mapped[str] = mapped_column(Text)
    change: Mapped[str] = mapped_column(Text)
    who: Mapped[str] = mapped_column(Text)
    who_scope: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(Text)
    clears_on: Mapped[date | None] = mapped_column(Date)
    state: Mapped[str] = mapped_column(Text, server_default="open")
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = utc_now()
    sent_via: Mapped[str | None] = mapped_column(Text)
    sent_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    issue_url: Mapped[str | None] = mapped_column(Text)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdraw_note: Mapped[str | None] = mapped_column(Text)


class ChangeRequestFinding(Base):
    """A finding a change request clears, with the place it was listed under when saved."""

    __tablename__ = "change_request_finding"

    request_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("change_request.id", ondelete="CASCADE"), primary_key=True
    )
    finding_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("finding.id"), primary_key=True, index=True
    )
    place: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    detail: Mapped[str | None] = mapped_column(Text)
    clears_on: Mapped[date | None] = mapped_column(Date)


class OwnControl(Base):
    """One of the organization's own controls, by its own ID (ADR-0030, M27.3).

    What it says lives in ``own_control_version``; this row only holds the ID, which never
    changes. A trigger refuses ``UPDATE`` and ``DELETE``.
    """

    __tablename__ = "own_control"
    __table_args__ = (
        CheckConstraint(f"length(key) BETWEEN 1 AND {MAX_OWN_CONTROL_KEY}", name="key_length"),
    )

    id: Mapped[int] = pk()
    key: Mapped[str] = mapped_column(Text, unique=True)
    created_at: Mapped[datetime] = utc_now()


class OwnControlVersion(Base):
    """A version of an own control: its name, owner, how often it is checked, the baseline rule
    types that decide whether it is met, the framework controls it maps to (a crosswalk that never
    changes its status), and whether it is recorded as met elsewhere or not applicable.

    A version that changes what counts as met (rule types, status record, retirement) waits for a
    second person while review is required (the ``governance`` setting); others take effect at
    once. The version in force is the latest ``active`` one; it becomes ``superseded`` when the
    next takes effect. A trigger allows only ``proposed`` -> ``active`` | ``rejected`` and
    ``active`` -> ``superseded``, changes nothing a version said, and rejects ``DELETE``. User IDs
    are recorded values, like ``audit_event.actor``, and are not foreign keys.
    """

    __tablename__ = "own_control_version"
    __table_args__ = (
        UniqueConstraint("control_id", "version"),
        Index(
            "uq_own_control_version_proposed",
            "control_id",
            unique=True,
            postgresql_where=text("state = 'proposed'"),
        ),
        one_of("frequency", OWN_CONTROL_FREQUENCIES),
        one_of("status_kind", OWN_CONTROL_STATUS_KINDS),
        one_of("state", OWN_CONTROL_STATES),
        CheckConstraint(f"length(name) BETWEEN 1 AND {MAX_OWN_CONTROL_NAME}", name="name_length"),
        CheckConstraint(
            f"description IS NULL OR length(description) <= {MAX_OWN_CONTROL_DESCRIPTION}",
            name="description_length",
        ),
        CheckConstraint(
            f"owner IS NULL OR length(owner) BETWEEN 1 AND {MAX_OWN_CONTROL_OWNER}",
            name="owner_length",
        ),
        CheckConstraint(
            "justification IS NULL OR length(justification) "
            f"BETWEEN {MIN_JUSTIFICATION} AND {MAX_JUSTIFICATION}",
            name="justification_length",
        ),
        CheckConstraint(
            f"evidence_ref IS NULL OR length(evidence_ref) BETWEEN 1 AND {MAX_EVIDENCE_REF}",
            name="evidence_ref_length",
        ),
        CheckConstraint("(status_kind IS NULL) = (review_by IS NULL)", name="review_by_for_status"),
        CheckConstraint(
            "status_kind IS DISTINCT FROM 'manual' OR evidence_ref IS NOT NULL",
            name="manual_has_evidence",
        ),
        CheckConstraint(
            "(state = 'proposed') = (decided_at IS NULL)", name="decided_unless_proposed"
        ),
        CheckConstraint("(decided_at IS NULL) = (decided_by IS NULL)", name="decision_complete"),
    )

    id: Mapped[int] = pk()
    control_id: Mapped[int] = mapped_column(ForeignKey("own_control.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    owner: Mapped[str | None] = mapped_column(Text)
    # The account asked to review the control (M28); ``owner`` stays as their title or team.
    accountable_user_id: Mapped[int | None] = mapped_column(BigInteger)
    frequency: Mapped[str | None] = mapped_column(Text)
    rule_types: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    # [[framework, control_id], ...] from the catalogue.
    framework_controls: Mapped[list[list[str]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    status_kind: Mapped[str | None] = mapped_column(Text)
    evidence_ref: Mapped[str | None] = mapped_column(Text)
    review_by: Mapped[date | None] = mapped_column(Date)
    retired: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    justification: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    review_required: Mapped[bool] = mapped_column(Boolean)
    self_approved: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    development_decision: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    proposed_by: Mapped[str] = mapped_column(Text)
    proposed_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = utc_now()


OWN_CONTROL_REVIEW_OUTCOMES = ("works", "does_not_work")
MAX_OWN_CONTROL_REVIEW_NOTE = 2000


class OwnControlReview(Base):
    """The accountable person's review of an own control for one period of its schedule (M28.2,
    ADR-0031), with the control's version in force. Append-only (a trigger); user IDs are
    recorded values, not foreign keys."""

    __tablename__ = "own_control_review"
    __table_args__ = (
        Index("ix_own_control_review_control", "control_id", "period_start"),
        one_of("outcome", OWN_CONTROL_REVIEW_OUTCOMES),
        CheckConstraint("period_start <= period_end", name="period_order"),
        CheckConstraint(
            f"note IS NULL OR length(note) BETWEEN 1 AND {MAX_OWN_CONTROL_REVIEW_NOTE}",
            name="note_length",
        ),
        CheckConstraint("outcome = 'works' OR note IS NOT NULL", name="problem_has_note"),
    )

    id: Mapped[int] = pk()
    control_id: Mapped[int] = mapped_column(ForeignKey("own_control.id"))
    own_control_version_id: Mapped[int] = mapped_column(ForeignKey("own_control_version.id"))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    outcome: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[str] = mapped_column(Text)
    reviewed_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = utc_now()


class OwnControlReviewEvidence(Base):
    """An evidence item a review cites (M28.2); written with the review and never changed."""

    __tablename__ = "own_control_review_evidence"
    __table_args__ = (UniqueConstraint("review_id", "evidence_item_id"),)

    id: Mapped[int] = pk()
    review_id: Mapped[int] = mapped_column(ForeignKey("own_control_review.id"))
    evidence_item_id: Mapped[int] = mapped_column(ForeignKey("evidence_item.id"), index=True)


class CompensatingControl(Base):
    """An own control that compensates for a baseline rule the provider cannot judge (M32.3,
    ADR-0035). While the link is open and the control is covered, the rule's ``unsupported``
    results count as compensated. One open link per rule; a trigger allows only ending it, once.
    User IDs are recorded values, not foreign keys."""

    __tablename__ = "compensating_control"
    __table_args__ = (
        Index(
            "uq_compensating_control_open_rule",
            "policy_name",
            "rule_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        CheckConstraint(
            f"length(justification) BETWEEN {MIN_JUSTIFICATION} AND {MAX_JUSTIFICATION}",
            name="justification_length",
        ),
        CheckConstraint("(ended_at IS NULL) = (ended_by IS NULL)", name="ended_together"),
    )

    id: Mapped[int] = pk()
    policy_name: Mapped[str] = mapped_column(Text)
    rule_id: Mapped[str] = mapped_column(Text)
    own_control_id: Mapped[int] = mapped_column(ForeignKey("own_control.id"), index=True)
    justification: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = utc_now()
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_by: Mapped[str | None] = mapped_column(Text)
    ended_by_user_id: Mapped[int | None] = mapped_column(BigInteger)


class EvidenceItemOwnControl(Base):
    """An own control an evidence item supports, with the control's version in force when it was
    linked (M27.3). Added or removed only while the item is a draft (a trigger)."""

    __tablename__ = "evidence_item_own_control"
    __table_args__ = (
        UniqueConstraint("evidence_item_id", "own_control_id"),
        Index("ix_evidence_item_own_control_control", "own_control_id"),
    )

    id: Mapped[int] = pk()
    evidence_item_id: Mapped[int] = mapped_column(
        ForeignKey("evidence_item.id", ondelete="CASCADE")
    )
    own_control_id: Mapped[int] = mapped_column(ForeignKey("own_control.id"))
    own_control_version_id: Mapped[int] = mapped_column(ForeignKey("own_control_version.id"))


CHECK_IN_LEVELS = ("limited", "extended")
CHECK_IN_OUTCOMES = ("registered", "checked_in", "reactivated", "failed")


class InstanceCheckIn(Base):
    """The instance check-in (M30.2, ADR-0033): the level an administrator chose, the token the
    registry issued, and the last attempt. One row, written by the worker and the settings page."""

    __tablename__ = "instance_check_in"
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        one_of("level", CHECK_IN_LEVELS),
        CheckConstraint(
            "last_outcome IS NULL OR last_outcome IN ({})".format(
                ", ".join(f"'{outcome}'" for outcome in CHECK_IN_OUTCOMES)
            ),
            name="last_outcome_allowed",
        ),
        CheckConstraint(
            "token IS NULL OR token ~ "
            "'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'",
            name="token_uuid",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, server_default=text("1"))
    level: Mapped[str] = mapped_column(Text, server_default="limited")
    level_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    level_changed_by: Mapped[str | None] = mapped_column(Text)
    token: Mapped[str | None] = mapped_column(Text)
    registered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_outcome: Mapped[str | None] = mapped_column(Text)
    # Why the last attempt failed, in a few words (an HTTP status or an error kind), never a body.
    last_error: Mapped[str | None] = mapped_column(Text)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_body: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
