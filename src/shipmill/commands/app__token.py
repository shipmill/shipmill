"""`shipmill app-token` (specs 004, 012, 033, 038 and 090): an installation token of a GitHub App for one repo,
alone on stdout or as git's credential lines; with `--product`, the coordinator's token over its product's
repos; with `--check`, whether the App is available to the session, which mints and reads nothing.

It never falls back to the host's gh login (D-14): every failure is a line on stderr, exit 2, with nothing on
stdout, since `$(...)`, a session's gh helper and git read stdout as the token. No failure quotes a token or a key"""

import argparse
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import session_key
from shipmill.domain.gate.app_permissions import Narrowing
from shipmill.domain.gate.app_tokens import CACHE, credential, product_cache
from shipmill.domain.gate.kept_tokens import KeptTokens
from shipmill.forge.app_api import Api, Clock, UrllibApi, utc_now
from shipmill.forge.app_tokens import app_token, product_token
from shipmill.forge.gh_product import coordinator
from shipmill.forge.writer import Folder, owners_choice
from shipmill.host.app_key import Openssl, Signer, availability
from shipmill.host.git import Git
from shipmill.host.origin_head import state_folder
from shipmill.policy.agents import ProductConfig, WriteAs, identity_choices
from shipmill.policy.table import CONFIG_PATH
from shipmill.store.app_files import cache_outside
from shipmill.store.token_files import TokenFiles

NAME = "app-token"
HELP = "print an installation token of a GitHub App, limited to one repo, or say whether the App is available here"
ERRORS_AS_LINES = True


@dataclass(frozen=True, slots=True)
class TokenPrinted(ops.Result):
    """The token itself; repr leaves it out"""

    token: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class CredentialLines(ops.Result):
    """What git's credential protocol gets, the token as its password; none for another host, or for an
    operation but `get`; repr leaves them out"""

    lines: tuple[str, ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class AppChecked(ops.Result):
    """`--check`: whom this session writes as, the App or the host's login the repo chose"""

    reason: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Place:
    """What the command runs with besides its arguments; a test passes its own"""

    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)
    home: Path = field(default_factory=Path.home)
    stdin: TextIO = field(default_factory=lambda: sys.stdin)
    api: Api = field(default_factory=UrllibApi)
    signer: Signer = field(default_factory=Openssl)
    kept: KeptTokens = field(default_factory=TokenFiles)
    now: Clock = utc_now


def check(root: Path, place: Place) -> AppChecked:
    """S-033-16: whether the App is available to the session, by the delivery hook's test: the checkout's
    [agents] app_id, then a non-empty SHIPMILL_APP_KEY or a key file at the default path. Refused when it
    isn't. Without app_id (S-082-6): the host's login when the repo chose it, else a refusal, the owner's
    choice for "none" and the three choices when nothing is chosen. It mints no token, asks no network and
    reads no key's bytes"""
    folder = Folder.of(_folder(root))
    top = folder.top or root
    agents = folder.agents()
    agents.refuse_unknown()  # it answers for the session's writes
    if agents.app_id is not None:
        here = availability(agents.app_id, place.environ, place.home)
        if not here.available:
            raise ShipmillError(here.reason)
        return AppChecked(NAME, here.reason)
    if agents.identity is WriteAs.HOST:
        chosen = f'{top / CONFIG_PATH} sets [agents] identity = "host"'
        return AppChecked(NAME, f"writes here go as the host's gh login: {chosen}")
    repo = Folder(root, top, folder.readable).named()
    if agents.identity is WriteAs.NONE:
        raise owners_choice(repo)
    lines = [f"the App isn't available here: no [agents] app_id in {top / CONFIG_PATH}", *identity_choices(repo)]
    raise ShipmillError("\n".join(lines))


def product(root: Path, repo: str, app_id: int, key: Path, place: Place) -> TokenPrinted:
    """S-038-8: the coordinator's token over the listed repos of repo's owner, and the home when it has that owner"""
    top, _, repos = coordinator(root, repo, f"{NAME} {repo} --product")
    agents = Folder.of(top).agents()
    agents.refuse_unknown()
    configured = agents.app_id
    if configured != app_id:
        raise ShipmillError(
            f"--app-id {app_id} isn't the App the product's token comes from, [agents] app_id {configured}"
        )
    cache = _cache(root, repo, place).with_name(product_cache(repo.partition("/")[0]))
    return TokenPrinted(
        NAME, product_token(place.kept, cache, repos, app_id, key, place.now(), place.signer, place.api)
    )


def minting(
    root: Path, repo: str, app_id: int, key: Path, narrowing: Narrowing | None, place: Place
) -> Callable[[], str]:
    """The token for the repo, minted or taken from its cache when it is asked for; refused at once where the
    checkout is a component and the repo isn't its own (S-065-7)"""
    cache = _cache(root, repo, place)
    _refuse_outside(root, repo)

    def token() -> str:
        return app_token(place.kept, cache, repo, app_id, key, place.now(), place.signer, place.api, narrowing)

    return token


def _folder(root: Path) -> Path:
    if not root.is_dir():
        raise ShipmillError(f"--repo {root} is not a folder")
    return root


def _cache(root: Path, repo: str, place: Place) -> Path:
    """Spec 004's cache in the checkout's state folder; spec 012's under XDG_CACHE_HOME outside one, and where
    git can't read the checkout, such as one another user owns"""
    state = state_folder(root) if Git(_folder(root)).ok("rev-parse", "--git-common-dir") else None
    return cache_outside(repo, place.environ, place.home) if state is None else state / CACHE


def _refuse_outside(root: Path, repo: str) -> None:
    """S-065-7: a checkout whose config sets [product] home gets a token only for its origin repo (D-84).
    Outside a checkout there is no config, so nothing to refuse; a checkout git can't read still has its
    config. It reads [product] alone, as a session's gh helper runs it at each call"""
    folder = Folder.of(root)
    found = None if folder.top is None else ProductConfig.load(folder.top)
    if found is None or not found.component:
        return
    if not folder.readable:
        raise ShipmillError(
            f"git can't read the checkout at {folder.top}, a component of {found.home}, so its origin repo "
            f"can't be told; `git -C {folder.top} status` names why"
        )
    found.refuse_outside(repo, folder.origin(), f"{NAME} {repo}")


def _parsed(argv: Sequence[str]) -> argparse.Namespace:
    parser = arguments(
        NAME,
        "Print an installation token of a GitHub App, limited to one repo; cached in the checkout, else in"
        " $XDG_CACHE_HOME/shipmill/<owner>/<repo>/ (default ~/.cache).",
    )
    parser.add_argument(
        "slug", metavar="owner/name", nargs="?", help="the GitHub repo the token is limited to; --repo is its checkout"
    )
    parser.add_argument("--app-id", type=int, help="the App's id, as [agents] app_id names it; needed but with --check")
    parser.add_argument(
        "--app-key",
        type=Path,
        help="the App's private key (default: $SHIPMILL_APP_KEY when set, else ~/.config/shipmill/app-<app_id>.pem)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help=(
            "say whether the App is available to this session, as the delivery hook tests it, and nothing more: "
            "exit 0 with [agents] app_id set and a non-empty SHIPMILL_APP_KEY or a key file at "
            "~/.config/shipmill/app-<app_id>.pem, else exit 2 naming why; mints, prints, and reads no token or "
            "key (spec 033)"
        ),
    )
    parser.add_argument(
        "--git-credential",
        metavar="OPERATION",
        help=(
            "answer git's credential protocol on stdin: get prints username=x-access-token and the token "
            "as password for https://github.com; store, erase, and other operations print nothing"
        ),
    )
    parser.add_argument(
        "--permission",
        action="append",
        metavar="NAME=ACCESS",
        help=(
            "repeatable: ask for this permission alone instead of a session's whole table, such as "
            "contents=write; each NAME is one the App's table has, at read or write but no more than the table's "
            "access (metadata read comes with every token); the token is cached apart in "
            "app-token-<permissions>.json; with --git-credential too, never with --check or --product (D-90)"
        ),
    )
    parser.add_argument(
        "--product",
        action="store_true",
        help=(
            "in the product's home repo: the coordinator's token over every repo [product] repos lists under "
            "owner (owner/name must be listed), with contents read, issues write, pull requests read, and "
            "metadata read, cached in app-token-product-<owner>.json (spec 038, D-47)"
        ),
    )
    return parser.parse_args(argv)


def answer(args: argparse.Namespace, place: Place) -> TokenPrinted | CredentialLines | AppChecked:
    root: Path = args.repo.resolve()
    if args.check:
        passed = {
            "owner/name": args.slug,
            "--app-id": args.app_id,
            "--app-key": args.app_key,
            "--git-credential": args.git_credential,
            "--permission": args.permission,
            "--product": args.product or None,
        }
        given = ", ".join(flag for flag, value in passed.items() if value is not None)
        if given:
            raise ShipmillError(f"{NAME} --check takes no {given}: it reads [agents] app_id from the checkout")
        return check(root, place)
    if args.slug is None or args.app_id is None:
        raise ShipmillError(f"{NAME} needs owner/name and --app-id, or --check alone")
    repo: str = args.slug
    app_id: int = args.app_id
    if app_id < 1:
        raise ShipmillError(f"--app-id must be 1 or more, got {app_id}")
    key: Path = args.app_key if args.app_key is not None else session_key(app_id, place.environ, place.home)
    if args.product:
        if args.permission is not None:
            raise ShipmillError(
                "--permission narrows a token limited to one repo, never --product's, "
                "whose permissions are fixed (D-90)"
            )
        if args.git_credential is not None:
            raise ShipmillError(
                "--product's token never goes to git: the coordinator's pushes reach only the home repo, "
                "through the session's own token (D-47)"
            )
        return product(root, repo, app_id, key, place)
    narrowing = None if args.permission is None else Narrowing.parse(tuple(args.permission))
    token = minting(root, repo, app_id, key, narrowing, place)
    if args.git_credential is None:
        return TokenPrinted(NAME, token())
    if args.git_credential == "get":  # a push asks here, and the protocol doesn't tell it from a fetch
        Folder.of(_folder(root)).agents().refuse_unknown()
    said = credential(args.git_credential, place.stdin.read(), token)
    return CredentialLines(NAME, tuple(said.splitlines()))


def run(argv: Sequence[str], place: Place | None = None) -> TokenPrinted | CredentialLines | AppChecked:
    args = _parsed(argv)
    try:
        return answer(args, place or Place())
    except OSError as exc:  # a file or a program of the host: a refusal as any other, never a traceback
        raise ShipmillError(f"{NAME}: {exc}") from None
