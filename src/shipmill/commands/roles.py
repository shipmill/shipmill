"""`shipmill roles` (spec 036): who receives each step an agent can't do, from the checkout's
[agents.roles], or as the `--role NAME=FILLER,...` arguments the triage state reader takes"""

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.forge.repo_gh import RepoGh
from shipmill.policy.agents import Login, RolesConfig, Team
from shipmill.policy.roles import GATE_MAINTAINER, LoginReader, ResolvedRole, resolve
from shipmill.store import checkout

NAME = "roles"
HELP = "who receives each step an agent can't do, the maintainer first (spec 036)"


@dataclass(frozen=True, slots=True)
class RoleFillers:
    """Who fills a role; fallback: nobody does yet, so the maintainer's fillers"""

    users: tuple[Login, ...]
    teams: tuple[Team, ...]
    fallback: bool


@dataclass(frozen=True, slots=True)
class Roles(ops.Result):
    """Each role by its name, the maintainer first, and the config's refused keys (S-052-11)"""

    roles: Mapping[str, RoleFillers]
    refused: tuple[Mapping[str, str], ...]


@dataclass(frozen=True, slots=True)
class RolesFlags(ops.Result):
    """The roles as one line of `--role NAME=FILLER,...` arguments"""

    flags: str


def resolved(settings: policy.Settings | None, login: LoginReader, gate: str) -> tuple[ResolvedRole, ...]:
    agents = None if settings is None else settings.agents
    return resolve(RolesConfig() if agents is None else agents.roles, login, gate)


def read(settings: policy.Settings | None, login: LoginReader, gate: str = "") -> Roles:
    """The roles of the settings, None for a checkout without a config: the maintainer is whom they
    list, else gate, the gate's SHIPMILL_MAINTAINER, else login, read only then"""
    roles = {str(r.name): RoleFillers(r.users, r.teams, r.fallback) for r in resolved(settings, login, gate)}
    return Roles(NAME, roles, () if settings is None else tuple(key.record() for key in settings.refused))


def read_flags(settings: policy.Settings | None, login: LoginReader, gate: str = "") -> RolesFlags:
    return RolesFlags(NAME, " ".join(role.flag() for role in resolved(settings, login, gate)))


def run(
    argv: Sequence[str], login: LoginReader | None = None, environ: Mapping[str, str] = os.environ
) -> Roles | RolesFlags:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument("--flags", action="store_true", help="print the roles as --role arguments, bare on one line")
    parser.add_argument(
        "--config",
        type=Path,
        metavar="FILE",
        help="the config to read in the place of the one committed at origin/HEAD, such as one not merged yet",
    )
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    answer = read_flags if args.flags else read
    # read as the merge gate reads the config, since its --park runs this (#3550)
    settings = checkout.landed_settings(root, args.config, policy.judged)
    return answer(settings, login or RepoGh(root).login, environ.get(GATE_MAINTAINER, ""))
