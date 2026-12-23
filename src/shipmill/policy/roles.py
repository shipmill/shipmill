"""Spec 036: who receives each step an agent can't do. [agents.roles] resolved: the maintainer is its
listed users and teams, or with none the gate's SHIPMILL_MAINTAINER in a gate session, else the
host's gh login; a role nobody fills yet falls back to the maintainer's fillers.

Lifted from `roles.py`, which imports each name back for the gate and `status`"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.policy.agents import MAINTAINER, ROLES, Filler, Login, RoleName, RolesConfig, Team

LoginReader = Callable[[], str]  # the host's gh login, `gh api user`
# The maintainer's login shipmill gate sets in every headless session's environment (spec 062);
# under the App's installation token `gh api user` answers 403 (#1314)
GATE_MAINTAINER = "SHIPMILL_MAINTAINER"


@dataclass(frozen=True, slots=True)
class ResolvedRole:
    """A role and who fills it; fallback: nobody does yet, so the maintainer's fillers"""

    name: RoleName
    users: tuple[Login, ...]
    teams: tuple[Team, ...]
    fallback: bool

    @property
    def fillers(self) -> tuple[Filler, ...]:
        return (*self.users, *self.teams)

    @property
    def value(self) -> str:
        """The --role flag's value, NAME=FILLER[,FILLER...]"""
        return f"{self.name}={','.join(str(f) for f in self.fillers)}"

    def flag(self) -> str:
        return f"--role {self.value}"


def resolve(config: RolesConfig, login: LoginReader, gate: str = "") -> tuple[ResolvedRole, ...]:
    """maintainer first, then the table's other roles in its order. When the maintainer lists
    nobody, it is gate, the gate's SHIPMILL_MAINTAINER, when non-empty (a malformed one exits 2
    naming the variable, #1314), else login, read only then; an unreadable one exits 2 (S-036-4)"""
    name = RoleName(MAINTAINER)
    listed = config.get(MAINTAINER)
    if listed is not None and listed.fillers:
        maintainer = ResolvedRole(name, listed.users, listed.teams, fallback=False)
    elif gate:
        try:
            given = Login(gate)
        except ShipmillError as exc:
            raise ShipmillError(
                f"{ROLES} {MAINTAINER} lists nobody, so the maintainer is the gate's {GATE_MAINTAINER}, which is "
                f"malformed: {exc}"
            ) from None
        maintainer = ResolvedRole(name, (given,), (), fallback=False)
    else:
        try:
            host = Login(login())
        except ShipmillError as exc:
            raise ShipmillError(
                f"{ROLES} {MAINTAINER} lists nobody, so the maintainer is the host's gh login, which can't be "
                f"read: {exc}"
            ) from None
        maintainer = ResolvedRole(name, (host,), (), fallback=False)
    others = tuple(
        ResolvedRole(r.name, r.users, r.teams, fallback=False)
        if r.fillers
        else ResolvedRole(r.name, maintainer.users, maintainer.teams, fallback=True)
        for r in config.roles
        if r.name.value != MAINTAINER
    )
    return (maintainer, *others)


def arguments(roles: Sequence[ResolvedRole]) -> list[str]:
    """The --role flags as argv items, `--role` and its value apart, never through a shell"""
    return [item for r in roles for item in ("--role", r.value)]
