"""`roles`' views: a line per role with its fillers, or the `--role` arguments bare"""

from shipmill.commands.roles import RoleFillers, Roles, RolesFlags
from shipmill.views.base import View, refused_lines


def role_line(name: str, role: RoleFillers) -> str:
    who = " ".join([*(f"@{user}" for user in role.users), *(str(team) for team in role.teams)])
    return f"{name}: {who}" + (" (fallback)" if role.fallback else "")


def lines(answer: Roles, asked: tuple[str, ...]) -> list[str]:
    return [
        *(role_line(name, role) for name, role in answer.roles.items()),
        *refused_lines(answer.refused),
    ]


VIEWS = (View(Roles, ("roles", "refused"), lines), View(RolesFlags, bare="flags"))
