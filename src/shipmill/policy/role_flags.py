"""The `--role NAME=FILLER[,FILLER...]` flags `shipmill roles --flags` prints (spec 036), for a report
that asks only which logins the maintainer's are"""

from collections.abc import Sequence

from shipmill.domain.errors import ShipmillError
from shipmill.policy.agents import MAINTAINER, Filler, Login, RoleName, filler


def maintainer_logins(flags: Sequence[str]) -> frozenset[str]:
    """The maintainer's logins, lowercased, from one flag per role, maintainer among them; a team is
    no login and names nobody here. Empty without flags, refused naming what is wrong"""
    roles: dict[str, list[Filler]] = {}
    for flag in flags:
        name, sep, fillers = flag.partition("=")
        if not sep:
            raise ShipmillError(f"--role wants NAME=FILLER[,FILLER...], got {flag!r}")
        if name in roles:
            raise ShipmillError(f"--role {name} is given twice")
        if not fillers:
            raise ShipmillError(f"--role {name} has no fillers")
        try:
            RoleName(name)
            roles[name] = [filler(text) for text in fillers.split(",")]
        except ShipmillError as exc:
            raise ShipmillError(f"--role {name}: {exc}") from None
    if flags and MAINTAINER not in roles:
        raise ShipmillError(f"--role flags must include {MAINTAINER}=FILLER[,FILLER...]")
    return frozenset(login.key for login in roles.get(MAINTAINER, []) if isinstance(login, Login))
