"""The release commands of spec 174's slices 4 and 6 run as the console script runs them, on a stand-in for GitHub"""

from types import ModuleType
from typing import Any

from shipmill.commands import (
    cleanup,
    close__milestone,
    close__proposal,
    land,
    milestones,
    plan,
    prepare,
    propose,
    settle__minutes,
)

from .conftest import Repo
from .moved_commands import Ran, command

MODULES = (settle__minutes, plan, milestones, propose, close__proposal, close__milestone, prepare, land, cleanup)
COMMANDS: dict[str, ModuleType] = {module.NAME: module for module in MODULES}
NO_HUB = ("settle-minutes", "cleanup")
NO_ENVIRON = (*NO_HUB, "milestones")


def release(repo: Repo, name: str, *argv: str, github: Any = None, tty: bool = False, **given: Any) -> Ran:
    """`shipmill <name> <argv>` in the repo's checkout, its GitHub the repo's stand-in or github, and no
    variable of this process's environment read"""
    module = COMMANDS[name]
    if name not in NO_HUB:
        given["runs" if name == "prepare" else "hub"] = github or repo.github
    if name not in NO_ENVIRON:
        given.setdefault("environ", {})
    return command(module, "--repo", str(repo.root), *argv, tty=tty, **given)
