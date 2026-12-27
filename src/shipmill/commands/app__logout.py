"""`shipmill app-logout` (spec 051): a person's stored token for the App deleted, then revoked with the App's
client secret when the environment has it; else where the person revokes the App themselves"""

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import app_of
from shipmill.domain.gate.kept_tokens import KeptTokens
from shipmill.domain.gate.person_token import UserLogin
from shipmill.forge.person_login import UrllibWeb, Web, remove_login
from shipmill.store.token_files import TokenFiles

NAME = "app-logout"
HELP = "delete a login's stored user token, and revoke it where the App's client secret is set (spec 051)"


@dataclass(frozen=True, slots=True)
class LoggedOut(ops.Result):
    """Whose stored token was deleted, whether GitHub revoked it, and when not, why and where to revoke it"""

    login: str
    app_id: int
    revoked: bool
    why: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Place:
    """What the command runs with besides its arguments; a test passes its own"""

    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)
    home: Path = field(default_factory=Path.home)
    web: Web = field(default_factory=UrllibWeb)
    kept: KeptTokens = field(default_factory=TokenFiles)


def read(root: Path, given: str, place: Place) -> LoggedOut:
    """S-051-6: the person's file deleted, then their token revoked"""
    app_id = app_of(root, NAME)
    login = UserLogin.given(given)
    why = remove_login(place.kept, app_id, login, place.home, place.web, place.environ)
    return LoggedOut(NAME, str(login), app_id, why is None, why)


def run(argv: Sequence[str], place: Place | None = None) -> LoggedOut:
    parser = arguments(
        NAME,
        "Delete a login's stored user token and revoke it when SHIPMILL_APP_CLIENT_SECRET is set; else say"
        " where to revoke the App in GitHub's settings. Exit 1 when it was deleted and not revoked.",
    )
    parser.add_argument("login", help="the GitHub login app-login stored, such as octocat")
    args = parser.parse_args(argv)
    return read(args.repo, args.login, place or Place())
