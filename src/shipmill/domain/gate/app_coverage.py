"""Which repos an App's installations cover, and the click each account needs for the rest (spec 007)"""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Installed:
    """One installation of the App, as GET /app/installations lists it"""

    id: int
    account: str
    is_org: bool
    selected: bool  # repository_selection is "selected", not "all"


@dataclass(frozen=True, slots=True)
class Step:
    """What one account needs so its repos are covered"""

    account: str
    action: str  # install, or add to the installation there
    repos: tuple[str, ...]

    def line(self) -> str:
        picked = ", ".join(self.repos)
        if self.action == "install":
            return f"  {self.account}: click Install, choose Only select repositories, pick {picked}"
        return f"  {self.account}: click Configure, add {picked} under Repository access, Save"


def steps(missing: Sequence[str], found: dict[str, Installed]) -> list[Step]:
    """S-007-4, S-007-5: one step per account, listing each of its repos to pick"""
    by_account: dict[str, list[str]] = {}
    for repo in missing:
        by_account.setdefault(repo.partition("/")[0], []).append(repo)
    return [
        Step(
            installed.account if (installed := found.get(account.lower())) else account,
            "add" if installed else "install",
            tuple(repos),
        )
        for account, repos in by_account.items()
    ]


@dataclass(frozen=True, slots=True)
class Guided:
    slug: str
    page: str  # the App's Install App page
    steps: tuple[Step, ...]
    already: tuple[str, ...]
    installed: tuple[str, ...]  # covered by the end, the already ones included

    def action(self, repo: str) -> str:
        """What the repo needed (S-007-8): `install`, `add`, or `none` for one covered from the start"""
        return next((step.action for step in self.steps if repo in step.repos), "none")
