"""The body of a branch ruleset that protects the default branch and lets the App land (spec 054)"""

from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.workflow_file import WORKFLOWS_DIR, calls, has_matrix, jobs, reported_name

NAME = "shipmill: protected default branch"
RELEASE_BRANCHES = "refs/heads/release/*"
"""Where a hotfix lane lands"""

LOCAL = f"./{WORKFLOWS_DIR}/"
RELEASE_WORKFLOWS = frozenset({"prepare.yml", "land.yml", "shipmill-land.yml"})
"""The workflows a release calls beside its CI, the local land job among them (S-121-11)"""


def ci_called(text: str) -> str:
    """The file name of the one local CI workflow the release workflow's text calls on its release commit"""
    named = {called.removeprefix(LOCAL) for job in jobs(text) if (called := calls(text, job) or "").startswith(LOCAL)}
    found = sorted(named - RELEASE_WORKFLOWS)
    if len(found) != 1:
        said = ", ".join(found) or "none"
        raise ShipmillError(
            f"the release workflow must call one local CI workflow to name the required checks; it calls {said}"
        )
    return found[0]


def check_names(text: str, file: str) -> tuple[str, ...]:
    """The check each job of the workflow reports on a pull request. A job whose check name its text doesn't
    tell (a matrix, a reusable workflow's call, a name with an expression) is refused"""
    names = []
    for job in jobs(text):
        name = reported_name(text, job)
        if name is None or has_matrix(text, job) or calls(text, job) is not None:
            raise ShipmillError(
                f"{file}'s job {job.id} reports checks whose names its text doesn't tell (a matrix, a reusable"
                " workflow's call, or a name with an expression): give it a plain name:, or add its checks to the"
                " printed ruleset by hand"
            )
        names.append(name)
    if not names:
        raise ShipmillError(f"{file} has no jobs")
    return tuple(names)


def body(app_id: int, checks: tuple[str, ...], *, hotfix: bool) -> dict[str, Any]:
    """S-054-17: the ruleset's body, its one bypass actor the App releases land as (S-172-6)"""
    return {
        "name": NAME,
        "target": "branch",
        "enforcement": "active",
        "conditions": {
            "ref_name": {"include": ["~DEFAULT_BRANCH", *([RELEASE_BRANCHES] if hotfix else [])], "exclude": []}
        },
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {
                "type": "pull_request",
                "parameters": {
                    "required_approving_review_count": 0,  # the maintainer raises it
                    "dismiss_stale_reviews_on_push": False,
                    "require_code_owner_review": False,
                    "require_last_push_approval": False,
                    "required_review_thread_resolution": False,
                },
            },
            {
                "type": "required_status_checks",
                "parameters": {
                    "strict_required_status_checks_policy": False,
                    "required_status_checks": [{"context": name} for name in checks],
                },
            },
        ],
        "bypass_actors": [{"actor_id": app_id, "actor_type": "Integration", "bypass_mode": "always"}],
    }
