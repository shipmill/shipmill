"""`shipmill app-login` (spec 051, D-65): a person lets `[agents] app_id`'s App write as them, by GitHub's device
flow. The code to enter is a line on stderr, and the token goes to its file alone, mode 0600"""

import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import app_of
from shipmill.domain.gate.app_identity import session_key
from shipmill.domain.gate.kept_tokens import KeptTokens
from shipmill.forge.app_api import Api, Clock, UrllibApi, utc_now
from shipmill.forge.person_login import UrllibWeb, Web, store_login
from shipmill.host.app_key import Openssl, Signer
from shipmill.store.token_files import TokenFiles

NAME = "app-login"
HELP = "let the repo's GitHub App write as you, by GitHub's device flow (spec 051)"


@dataclass(frozen=True, slots=True)
class LoginStored(ops.Result):
    """Whose user access token was stored, for which App, and in which file; never the token"""

    login: str
    app_id: int
    path: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Place:
    """What the command runs with besides its arguments; a test passes its own"""

    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)
    home: Path = field(default_factory=Path.home)
    api: Api = field(default_factory=UrllibApi)
    web: Web = field(default_factory=UrllibWeb)
    signer: Signer = field(default_factory=Openssl)
    kept: KeptTokens = field(default_factory=TokenFiles)
    now: Clock = utc_now
    sleep: Callable[[float], None] = time.sleep


def told(line: str) -> None:
    """A line for the person, on stderr"""
    print(line, file=sys.stderr, flush=True)


def read(root: Path, key: Path | None, place: Place) -> LoginStored:
    """S-051-5: the device flow, its code told on stderr, and the token stored in the person's file"""
    app_id = app_of(root, NAME)
    path = key if key is not None else session_key(app_id, place.environ, place.home)
    login, stored = store_login(
        place.kept, app_id, path, place.home, place.api, place.web, place.signer, told, place.now, place.sleep
    )
    return LoginStored(NAME, str(login), app_id, str(stored))


def run(argv: Sequence[str], place: Place | None = None) -> LoginStored:
    parser = arguments(
        NAME,
        "Let [agents] app_id's GitHub App write as you: GitHub's device flow, your user access token stored"
        " in ~/.config/shipmill/user-<app_id>-<login>.json with mode 0600.",
    )
    parser.add_argument(
        "--app-key",
        type=Path,
        help="the App's private key (default: $SHIPMILL_APP_KEY when set, else ~/.config/shipmill/app-<app_id>.pem)",
    )
    args = parser.parse_args(argv)
    return read(args.repo, args.app_key, place or Place())
