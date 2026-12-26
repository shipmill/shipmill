"""`shipmill ruleset` (spec 054): the body of a branch ruleset that protects the default branch and lets
the App land, for `gh api -X POST repos/<repo>/rulesets --input -`. It writes nothing and calls no API"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shipmill import cli_command, ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release import branch_ruleset
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.workflow_file import WORKFLOWS_DIR
from shipmill.host import checkout

NAME = "ruleset"
HELP = "a branch ruleset that protects the default branch and lets the App land, for gh api"
ERRORS_AS_LINES = True
TITLE = "shipmill: protected default branch"
CALLER = f"{WORKFLOWS_DIR}/release.yml"


@dataclass(frozen=True, slots=True)
class Ruleset(ops.Result):
    """`body`: what GitHub's create-ruleset endpoint takes"""

    body: Mapping[str, Any]


def body_of(app_id: int, checks: tuple[str, ...], *, hotfix: bool) -> dict[str, Any]:
    """S-054-17: the ruleset's body, its one bypass actor the App releases land as (S-172-6)"""
    return {
        "name": TITLE,
        "target": "branch",
        "enforcement": "active",
        "conditions": {
            "ref_name": {
                "include": ["~DEFAULT_BRANCH", *([branch_ruleset.RELEASE_BRANCHES] if hotfix else [])],
                "exclude": [],
            }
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


def read(root: Path) -> Ruleset:
    """The ruleset of the checkout root is in, by its working tree. A config with no App is refused: a
    protected branch on an organization's repository lands unattended only through one"""
    top = checkout.top(root)
    settings = checkout.required(top)
    if settings.land_app_id is None:
        raise ShipmillError(
            "the ruleset lets the App land past its rules, and the config sets no [release] app_id and no"
            " [agents] app_id: set one in .github/shipmill.toml to the App's id"
        )
    caller = top / CALLER
    if not caller.is_file():
        raise ShipmillError(
            f"no {CALLER}, whose CI workflow names the required checks; `{cli_command()} init` writes one"
        )
    file = branch_ruleset.ci_called(caller.read_text(encoding="utf-8"))
    workflow = top / WORKFLOWS_DIR / file
    if not workflow.is_file():
        raise ShipmillError(f"{CALLER} calls {file}, which isn't in {WORKFLOWS_DIR}")
    checks = branch_ruleset.check_names(workflow.read_text(encoding="utf-8"), file)
    return Ruleset(NAME, body_of(settings.land_app_id, checks, hotfix=Lane.HOTFIX in settings.lanes))


def run(argv: Sequence[str]) -> Ruleset:
    parser = arguments(NAME, f"Print {HELP} -X POST repos/<repo>/rulesets --input -. It writes nothing.")
    return read(parser.parse_args(argv).repo)
