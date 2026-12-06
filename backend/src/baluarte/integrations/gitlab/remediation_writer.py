"""The remediation writer (ADR-0012), on the shared base in ``writer``.

Holds its own write token and is built only by ``baluarte.remediation.execute``. Values are fixed
here rather than taken from the caller, so it can restrict a project but never make one public,
and can only add a Maintainer-level protection. There is no delete or unprotect, and each write is
sent once.
"""

from baluarte.integrations.gitlab.writer import GitLabWriter, WriteResult

__all__ = ["MAINTAINER", "RESTRICTED", "RemediationWriter", "WriteResult"]

# The visibility levels a project may be restricted to.
RESTRICTED = ("private", "internal")
# GitLab's access level for Maintainer.
MAINTAINER = 40


class RemediationWriter(GitLabWriter):
    def restrict_visibility(self, project_id: int, visibility: str) -> WriteResult:
        if visibility not in RESTRICTED:
            raise ValueError("a project is only ever restricted, to private or internal")
        return self._send("PUT", f"/projects/{project_id}", {"visibility": visibility})

    def protect_branch(self, project_id: int, branch: str) -> WriteResult:
        if not branch or "*" in branch:
            raise ValueError("one branch by name, without wildcards")
        return self._send(
            "POST",
            f"/projects/{project_id}/protected_branches",
            {
                "name": branch,
                "push_access_level": MAINTAINER,
                "merge_access_level": MAINTAINER,
                "unprotect_access_level": MAINTAINER,
            },
        )
