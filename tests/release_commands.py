"""The release commands of spec 174's slice 4 run as the console script runs them, on a stand-in for GitHub"""

from types import ModuleType
from typing import Any

from shipmill.commands import close__milestone, close__proposal, milestones, plan, propose, settle__minutes

from .conftest import Repo
from .moved_commands import Ran, command

COMMANDS: dict[str, ModuleType] = {
    module.NAME: module for module in (settle__minutes, plan, milestones, propose, close__proposal, close__milestone)
}


def release(repo: Repo, name: str, *argv: str, github: Any = None, tty: bool = False, **given: Any) -> Ran:
    """`shipmill <name> <argv>` in the repo's checkout, its GitHub the repo's stand-in or github, and no
    variable of this process's environment read"""
    module = COMMANDS[name]
    if name != "settle-minutes":
        given["hub"] = github or repo.github
    if name not in ("settle-minutes", "milestones"):
        given.setdefault("environ", {})
    return command(module, "--repo", str(repo.root), *argv, tty=tty, **given)
