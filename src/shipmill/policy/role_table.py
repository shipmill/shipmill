"""The `--role NAME=FILLER[,FILLER...]` flags `shipmill roles --flags` prints (spec 036), as the triage
rules read a role: its users and its teams, each once.

Lifted from `state/triage.py` (spec 169, slice 8), whose `parse_roles` and `roles_table` refuse with a
ValueError what these refuse"""

from collections.abc import Iterable, Sequence

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.item_rules import Roles, unique
from shipmill.policy.agents import MAINTAINER, Login, RoleName, filler

NAMED = "[a-z0-9][a-z0-9-]{0,44}"
"""A role's name, as a refusal shows it"""


def parsed(flags: Sequence[str]) -> Roles:
    """The roles of the flags, one per role, which must include maintainer"""
    pairs: list[tuple[str, list[str]]] = []
    for flag in flags:
        name, sep, fillers = flag.partition("=")
        if not sep or not named(name):
            raise ShipmillError(f"--role wants NAME=FILLER[,FILLER...] with NAME matching {NAMED}, got {flag!r}")
        pairs.append((name, fillers.split(",") if fillers else []))
    return table(pairs)


def table(given: Iterable[tuple[str, Sequence[str]]]) -> Roles:
    """#3114: the roles from each role's name and its fillers (logins or @org/team): each name once
    and well formed, each with fillers, each filler a login or a team, maintainer among them"""
    roles: Roles = {}
    for name, fillers in given:
        if not named(name):
            raise ShipmillError(f"a role's NAME must match {NAMED}, got {name!r}")
        if name in roles:
            raise ShipmillError(f"--role {name} is given twice")
        if not fillers:
            raise ShipmillError(f"--role {name} has no fillers")
        users: list[str] = []
        teams: list[str] = []
        for text in fillers:
            try:
                held = filler(text)
            except ShipmillError:
                raise ShipmillError(f"--role {name}: {text!r} is neither a GitHub login nor @org/team") from None
            (users if isinstance(held, Login) else teams).append(text)
        roles[name] = (unique(users), unique(teams))
    if MAINTAINER not in roles:
        raise ShipmillError(f"--role flags must include {MAINTAINER}=FILLER[,FILLER...]")
    return roles


def named(name: str) -> bool:
    """Whether name is a role's name"""
    try:
        RoleName(name)
    except ShipmillError:
        return False
    return True
