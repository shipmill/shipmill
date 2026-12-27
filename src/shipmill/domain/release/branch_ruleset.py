"""What a branch ruleset that protects the default branch names (spec 054): the checks of the CI workflow a
release calls, and the branches releases land on"""

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.workflow_file import WORKFLOWS_DIR, calls, has_matrix, jobs, reported_name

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
