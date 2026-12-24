"""The host's own gh login, whom a repo that lists no maintainer has as one (spec 036)"""

from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import LOGIN
from shipmill.forge import gh_call

USER = ("gh", "api", "user", "-q", ".login")


def host_login(checkout: Path, execute: gh_call.Execute | None = None) -> str:
    """The login `gh api user` gives in the checkout; a failed read, or an answer that is no
    person's login, is refused. execute stands in for running gh"""
    proc = gh_call.run(USER, checkout, execute=execute)
    if proc.returncode != 0:
        raise ShipmillError(f"{' '.join(USER)} exited {proc.returncode}: {' '.join(proc.stderr.split())}")
    login = proc.stdout.strip()
    if LOGIN.fullmatch(login) is None or login.endswith("[bot]"):
        raise ShipmillError(f"{' '.join(USER)} printed {login[:100]!r}, not a GitHub login")
    return login
