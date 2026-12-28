"""A run of a GitHub Actions workflow, as a release reads it: whether another run may own a work branch, and
whether a publish passed"""

import re
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError

ACTIVE_STATUSES = ("queued", "in_progress", "waiting", "pending", "requested")
"""The statuses of a run that hasn't finished"""

# GITHUB_WORKFLOW_REF: owner/repo/.github/workflows/<file>@<ref>; in a reusable workflow it
# names the caller, the release workflow whose runs share the work branch
_WORKFLOW_REF = re.compile(r"^[^/@]+/[^/@]+/\.github/workflows/(?P<file>[^/@]+\.ya?ml)@\S+$")


class Forbidden(ShipmillError):
    """GitHub refused the call for the token's permissions (HTTP 403, not a rate limit)"""


class Missing(ShipmillError):
    """GitHub has no such record, or no longer has it (HTTP 404 or 410)"""


@dataclass(frozen=True, slots=True)
class RunState:
    """Where one workflow run stands: GitHub's `status`, and its `conclusion` once completed
    (success, failure, cancelled, ...), else empty"""

    status: str
    conclusion: str

    @property
    def done(self) -> bool:
        return self.status == "completed"


@dataclass(frozen=True, slots=True)
class ActionsRun:
    """The GitHub Actions run a command runs in: its release workflow's file and its id"""

    workflow: str
    id: int

    @classmethod
    def parse(cls, ref: str, run_id: str) -> ActionsRun | None:
        """From GITHUB_WORKFLOW_REF and GITHUB_RUN_ID, which GitHub sets in every job; None
        when both are empty, outside Actions"""
        if not ref and not run_id:
            return None
        found = _WORKFLOW_REF.match(ref)
        if found is None or not run_id.isdigit():
            raise ShipmillError(
                f"GITHUB_WORKFLOW_REF={ref!r} and GITHUB_RUN_ID={run_id!r} name no workflow run:"
                " expected owner/repo/.github/workflows/<file>@<ref> and a number"
            )
        return cls(found["file"], int(run_id))
