"""Roles, permissions and the mapping from identity provider groups to roles.

Endpoints check permissions, never roles, so the role matrix lives in one place.
"""

from collections.abc import Iterable, Mapping
from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    ANALYST = "analyst"
    AUDITOR = "auditor"
    # Follows posture, consistency and effort across the groups they own; changes no baseline
    # or setting.
    MANAGER = "manager"
    # Rates, labor cost, capitalization and period closing (roadmap M17). Pay is never visible to
    # administrators unless they are also in a finance group (ADR-0020).
    FINANCE = "finance"


class Permission(StrEnum):
    INVENTORY_READ = "inventory:read"
    FINDINGS_READ = "findings:read"
    EVIDENCE_READ = "evidence:read"
    EVIDENCE_EXPORT = "evidence:export"
    # Build an audit-period evidence package with a reproducible sample of changes.
    EVIDENCE_PACKAGE = "evidence:package"
    # Add evidence items (uploads and references), edit and submit one's own drafts, and check
    # references (roadmap M15.2).
    EVIDENCE_MANAGE = "evidence:manage"
    # Accept or reject submitted evidence items (never one's own) and read restricted ones.
    EVIDENCE_REVIEW = "evidence:review"
    # Assess a control: write, edit and submit one's own draft assessments (roadmap M15.3).
    ASSESSMENTS_WRITE = "assessments:write"
    # Approve or reject submitted assessments, never one's own.
    ASSESSMENTS_REVIEW = "assessments:review"
    # Change any finding's owner or deadline, with a reason: administrators everywhere, managers
    # for the projects of their groups. A finding's owner may change their own without it.
    FINDINGS_MANAGE = "findings:manage"
    POLICY_WRITE = "policy:write"
    # Ask for a time-limited waiver of a failing rule.
    EXCEPTION_REQUEST = "exception:request"
    # Approve, reject or revoke one; never one's own request (enforced separately).
    EXCEPTION_APPROVE = "exception:approve"
    # Draft and submit remediation plans, and apply approved ones while remediation writes are
    # switched on (ADR-0012).
    REMEDIATION_PLAN = "remediation:plan"
    # Approve or reject a submitted plan; never one's own (enforced separately).
    REMEDIATION_APPROVE = "remediation:approve"
    # Build template change sets, save selections, and withdraw one's own proposed set.
    CHANGES_PLAN = "changes:plan"
    # Approve or reject change sets (never one's own), and apply, continue, cancel or roll back
    # approved ones while template writes are switched on.
    CHANGES_APPROVE = "changes:approve"
    SETTINGS_MANAGE = "settings:manage"
    AUDIT_LOG_READ = "audit_log:read"
    JOBS_READ = "jobs:read"
    # The operating profile, Baluarte's posture against it, its exceptions and attestations.
    COMPLIANCE_READ = "compliance:read"
    # The manager space: overview and trends across groups and tags.
    MANAGER_READ = "manager:read"
    # Time spent and estimated, as totals.
    TIME_READ = "time:read"
    # Time per person, only for projects in the reader's manager scope (admins: all).
    TIME_READ_PEOPLE = "time:read_people"
    # Create Baluarte tags and assign them to groups and projects; never changes GitLab.
    TAGS_WRITE = "tags:write"
    # Change the auditable issue register: selection rules, and including or excluding an issue
    # with a reason. Reading it needs only evidence:read.
    REGISTER_WRITE = "register:write"
    # Read rates per person, exchange rates and the reporting currency (roadmap M17.1). Finance
    # only: never granted to administrators by being administrators.
    RATES_READ = "rates:read"
    # Set the reporting currency, add and end rates and exchange rates.
    RATES_MANAGE = "rates:manage"
    # Propose a CapEx/OpEx classification for a project, epic, issue or work category, and read
    # classifications and the review queue (roadmap M17.2).
    CLASSIFICATIONS_PROPOSE = "classifications:propose"
    # Approve or reject proposed classifications, never one's own. Finance only.
    CLASSIFICATIONS_APPROVE = "classifications:approve"
    # Keep capitalization policies and project phases. Finance only.
    CAPITALIZATION_MANAGE = "capitalization:manage"
    # Labor cost per line, person and total (roadmap M17.3). Costs per person reveal rates, so
    # finance only.
    COSTS_READ = "costs:read"
    # Close and reopen calendar months, freezing their cost (roadmap M17.4).
    PERIODS_CLOSE = "periods:close"
    # Download a month's cost lines and reconciliation as CSV and JSON Lines (roadmap M17.5).
    COSTS_EXPORT = "costs:export"
    # Portfolios, programs, initiatives and milestones (roadmap M18.1). Auditors keep their
    # evidence-only view.
    PORTFOLIO_READ = "portfolio:read"
    PORTFOLIO_MANAGE = "portfolio:manage"
    # Initiative cost as aggregates (roadmap M18.5): totals, CapEx and OpEx, budget versus actual,
    # never lines, people or rates; totals from fewer than three people are withheld.
    PORTFOLIO_COSTS = "portfolio:costs"
    # Set initiative budgets (roadmap M18.5). Finance only.
    BUDGETS_MANAGE = "budgets:manage"


_READ = frozenset({Permission.INVENTORY_READ, Permission.FINDINGS_READ, Permission.EVIDENCE_READ})
# Pay and accounting decisions: held by the finance role alone (ADR-0020).
FINANCE_ONLY = frozenset(
    {
        Permission.RATES_READ,
        Permission.RATES_MANAGE,
        Permission.CLASSIFICATIONS_APPROVE,
        Permission.CAPITALIZATION_MANAGE,
        Permission.COSTS_READ,
        Permission.PERIODS_CLOSE,
        Permission.COSTS_EXPORT,
        Permission.BUDGETS_MANAGE,
    }
)

ROLE_PERMISSIONS: Mapping[Role, frozenset[Permission]] = {
    Role.ADMIN: frozenset(Permission) - FINANCE_ONLY,
    Role.ANALYST: _READ
    | {
        Permission.POLICY_WRITE,
        Permission.EXCEPTION_REQUEST,
        Permission.REMEDIATION_PLAN,
        Permission.CHANGES_PLAN,
        Permission.EVIDENCE_PACKAGE,
        Permission.MANAGER_READ,
        Permission.TIME_READ,
        Permission.TAGS_WRITE,
        Permission.REGISTER_WRITE,
        Permission.EVIDENCE_MANAGE,
        Permission.ASSESSMENTS_WRITE,
        Permission.PORTFOLIO_READ,
    },
    Role.AUDITOR: _READ
    | {
        Permission.EVIDENCE_MANAGE,
        Permission.EVIDENCE_REVIEW,
        Permission.ASSESSMENTS_WRITE,
        Permission.ASSESSMENTS_REVIEW,
        Permission.EVIDENCE_EXPORT,
        Permission.EVIDENCE_PACKAGE,
        Permission.AUDIT_LOG_READ,
        Permission.COMPLIANCE_READ,
        Permission.MANAGER_READ,
        Permission.TIME_READ,
        Permission.REGISTER_WRITE,
    },
    Role.MANAGER: _READ
    | {
        Permission.FINDINGS_MANAGE,
        Permission.MANAGER_READ,
        Permission.TIME_READ,
        Permission.TIME_READ_PEOPLE,
        Permission.TAGS_WRITE,
        Permission.CLASSIFICATIONS_PROPOSE,
        Permission.PORTFOLIO_READ,
        Permission.PORTFOLIO_MANAGE,
        Permission.PORTFOLIO_COSTS,
    },
    # The common read permissions, so the rest of the app works for them, plus pay.
    Role.FINANCE: _READ
    | FINANCE_ONLY
    | {
        Permission.TIME_READ,
        Permission.CLASSIFICATIONS_PROPOSE,
        Permission.PORTFOLIO_READ,
        Permission.PORTFOLIO_COSTS,
    },
}


def permissions_for(roles: Iterable[Role]) -> frozenset[Permission]:
    granted: frozenset[Permission] = frozenset()
    for role in roles:
        granted |= ROLE_PERMISSIONS[role]
    return granted


def roles_from_claim(claim: object, group_roles: Mapping[Role, frozenset[str]]) -> frozenset[Role]:
    """Map a groups claim to roles. Anything other than a string or list of strings grants none."""
    if isinstance(claim, str):
        groups = {claim}
    elif isinstance(claim, list):
        groups = {item for item in claim if isinstance(item, str)}
    else:
        return frozenset()
    return frozenset(role for role, mapped in group_roles.items() if groups & mapped)
