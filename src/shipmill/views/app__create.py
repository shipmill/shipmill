"""`app-create`'s views: the plan, and once the App is made what to commit and what is left to install"""

from shipmill.commands.app__create import AppCreated, AppPlanned
from shipmill.domain.gate.app_plan import Account, Plan
from shipmill.views.base import Exits, View


def plan_lines(found: AppPlanned, asked: tuple[str, ...]) -> list[str]:
    owner = Account(found.owner, found.owner_type)
    return Plan(owner, found.public, found.name, found.reason, found.repos, found.warnings).lines()


def created_lines(found: AppCreated, asked: tuple[str, ...]) -> list[str]:
    """S-006-14: what to commit, and how to prove it"""
    return [
        f"created {found.slug} (App ID {found.app_id}), key in {found.key}",
        "add to [agents] in each repo's .github/shipmill.toml:",
        f"  app_id = {found.app_id}",
        f"then prove it: {found.prove}",
        *(f"not installed on {repo}; install it at {found.page}" for repo in found.missing),
    ]


VIEWS = (
    View(AppPlanned, ("owner", "owner_type", "public", "name", "reason", "repos", "warnings"), exception=plan_lines),
    View(
        AppCreated,
        ("slug", "app_id", "key", "prove", "missing", "page"),
        exception=created_lines,
        exits=Exits("complete", {True: 0, False: 1}),
    ),
)
