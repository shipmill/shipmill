"""What the commands that write share: the checkout they run in, its settings and maintainers, the
cache that follows them, and the arguments and run of one that records a maintainer's words.

A command that writes takes `at`, which gives it its `Desk`; a test passes one of its own"""

import argparse
import datetime as dt
import functools
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

from shipmill import ops, policy
from shipmill.commands import Arguments, arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import LARGEST, RepoName
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.writer import AppReach, Folder, OneCall, Writer
from shipmill.host import checkout, repo_checkout
from shipmill.host.disk import mounts
from shipmill.host.origin_head import kept_folder
from shipmill.ops.product_bounds import Bounds
from shipmill.ops.progress import Progress, progress
from shipmill.ops.relay import AGENT, Relay, RelayHub
from shipmill.policy.agents import RolesConfig
from shipmill.policy.roles import GATE_MAINTAINER, LoginReader, resolve
from shipmill.policy.table import CONFIG_PATH
from shipmill.store.follow import follow
from shipmill.store.token_files import TokenFiles


@dataclass(frozen=True, slots=True)
class Desk[H]:
    """The checkout a write runs in: its top, its GitHub repo, and the hub that writes there.
    `settings` and `maintainers`, whose logins are in lower case, are those of `origin/HEAD`, read
    when asked; `bot` is the App's bot login, by which the item cache reads a row. `writer` is the
    one under `hub`, for a command whose call needs an adapter of its own, such as a review"""

    command: str
    top: Path
    repo: str
    hub: H
    writer: Writer
    settings: Callable[[], policy.Settings | None]
    maintainers: Callable[[], frozenset[str]]
    bot: Callable[[], str | None] = lambda: None

    def carry[R: ops.Result](self, operate: Callable[[], ops.Effect[R]]) -> ops.Effect[R]:
        """The operation run, and the item cache brought up to what it wrote, all of it or a part"""
        try:
            effect = operate()
        except ops.Partial as partial:
            self._follow(partial.done)
            raise
        self._follow(effect.done)
        return effect

    def _follow(self, done: ops.Done) -> None:
        follow(lambda: kept_folder(self.top), mounts, self.command, done.touched, done.wrote, self.bot)


class At[H](Protocol):
    """Finds the desk of a folder; write is False on a dry run, which needs no identity to write.
    repo is another repo to write to than the checkout's own; once is the call of a command that takes
    `--as-host`"""

    def __call__(
        self, root: Path, command: str, *, write: bool, repo: str | None = None, once: OneCall | None = None
    ) -> Desk[H]: ...


class MakeWriter(Protocol):
    """Makes the writer of a checkout to a repo, for a command"""

    def __call__(self, top: Path, repo: str, command: str, /, *, once: OneCall | None = None) -> Writer: ...


def own_writer(top: Path, repo: str, command: str, /, *, once: OneCall | None = None) -> Writer:
    """The writer over this host: GitHub's API, openssl, and the tokens kept here"""
    return Writer(top, repo, command, reach=AppReach.real(TokenFiles()), once=once)


def desk(
    root: Path,
    command: str,
    *,
    write: bool,
    repo: str | None = None,
    once: OneCall | None = None,
    environ: Mapping[str, str] = os.environ,
    login: LoginReader | None = None,
    writer: MakeWriter = own_writer,
) -> Desk[ItemHub]:
    """The desk of the checkout root is in, writing to its own repo or to the one given. Refused,
    before any read of GitHub, for a folder in no checkout, an origin that is no GitHub repo, a repo
    not its own in a component, and a write that no identity allows or whose App has no key on this host"""
    if not root.is_dir():
        raise ShipmillError(f"--repo {root} is not a folder")
    top, git = repo_checkout.top_of(root, {}, f"shipmill {command}")
    own = checkout.origin(top) if repo is not None else repo_checkout.repo_of(top, git, None, f"shipmill {command}")
    target = str(RepoName(repo)) if repo is not None else str(own)
    out = writer(top, target, command, once=once)
    if write:
        out.ready()

    @functools.cache
    def settings() -> policy.Settings | None:
        found = checkout.landed_settings(top)
        if found is not None and found.product is not None:
            found.product.refuse_self(own)
            found.product.refuse_outside(target, own, "-R")
        return found

    def maintainers() -> frozenset[str]:
        found = settings()
        roles = RolesConfig() if found is None or found.agents is None else found.agents.roles
        resolved = resolve(roles, login or RepoGh(top).login, environ.get(GATE_MAINTAINER, ""))
        return frozenset(str(user).lower() for user in resolved[0].users)

    if repo is not None:
        settings()  # a component writes to its own repo alone
    hub = ItemHub(out)
    return Desk(command, top, target, hub, out, settings, functools.cache(maintainers), hub.bot)


def bounds_of(here: Desk[ItemHub]) -> Bounds:
    """The product of the desk's checkout, whose repo is the desk's own or, for another one's item, its origin"""
    found = here.settings()
    product = None if found is None else found.product
    own = here.repo if product is None else checkout.origin(here.top)
    if own is None:
        raise ShipmillError(f"{here.top}'s origin is no GitHub repo, so what is outside its product can't be told")
    return Bounds(own, product, functools.cache(here.writer.home_repos))


def app_of(root: Path, command: str) -> int:
    """The App `app-login` and `app-logout` act for, the checkout's `[agents] app_id`; refused without it"""
    top = checkout.top(root)
    app_id = Folder.of(top).agents().app_id
    if app_id is None:
        raise ShipmillError(f"{command} needs [agents] app_id in {top / CONFIG_PATH}: it names the App you authorize")
    return app_id


def status_comment(top: Path, writer: Writer, number: int, text: str) -> str:
    """The item's one status comment written by `progress`'s operation, and its URL. A refusal's fix joins
    its message, for a caller that prints the message alone"""
    hub = ItemHub(writer)
    here = Desk("progress", top, writer.repo, hub, writer, lambda: None, frozenset, hub.bot)
    given = Progress(number=number, text=text)
    try:
        written = here.carry(lambda: progress(hub, given, dt.datetime.now(dt.UTC)))
    except ShipmillError as exc:
        raise ops.Refused(
            [r if r.fix is None else replace(r, message=f"{r.message}; {r.fix}") for r in ops.reported(exc).refusals]
        ) from None
    return str(written.result.comment)


def item_number(text: str) -> int:
    """An issue's or a pull request's number as an argument gives it"""
    if not text.isascii() or not text.isdigit() or not 1 <= int(text) <= LARGEST:
        raise argparse.ArgumentTypeError(f"{text!r} is no issue or pull request number")
    return int(text)


def item_repo(parser: Arguments) -> None:
    """The option of a command that takes an item of another repo"""
    parser.add_argument("-R", dest="item_repo", metavar="OWNER/NAME", help="the item's repo (default: the checkout's)")


def body_of(path: Path, rule: str, flag: str = "--body-file") -> str:
    """The text of the file a command's flag names; one that can't be read is refused by the command's rule"""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ops.refuse(ops.Code.BAD_ARGUMENTS, f"{flag} {path} can't be read: {exc}", rule=rule) from None


MAINTAINER_SAID = "the maintainer who said it, a login the maintainer role names"


def relay_arguments(command: str, about: str, *, own_text: bool = False, by: str = MAINTAINER_SAID) -> Arguments:
    """The parser of a command that records a maintainer's words on an item; by is its `--by`'s help"""
    parser = arguments(command, about, own_text=own_text)
    parser.add_argument("number", type=item_number, help="the issue or pull request")
    parser.add_argument("--by", required=True, help=by)
    parser.add_argument("--relayed-by", default=AGENT, help=f"the relaying agent (default: {AGENT})")
    parser.add_argument("--dry-run", action="store_true", help="print the comment and the label step; write nothing")
    return parser


type Record = Callable[[RelayHub, frozenset[str], Relay, argparse.Namespace], ops.Effect[ops.Recorded]]
"""A relay's operation, given the hub, the maintainers, the shared arguments and the command's own"""


def relay(parser: Arguments, record: Record, argv: Sequence[str], at: At[RelayHub]) -> ops.Effect[ops.Recorded]:
    """The operation of a command whose parser `relay_arguments` made, run at the desk of its `--repo`"""
    return desk_relay(parser, lambda here, given, args: record(here.hub, here.maintainers(), given, args), argv, at)


type DeskRecord[H] = Callable[[Desk[H], Relay, argparse.Namespace], ops.Effect[ops.Recorded]]
"""A relay's operation, given the whole desk, for one that reads more than the item"""


def desk_relay[H](parser: Arguments, record: DeskRecord[H], argv: Sequence[str], at: At[H]) -> ops.Effect[ops.Recorded]:
    """`relay` for an operation that takes the desk"""
    args = parser.parse_args(argv)
    given = Relay(
        command=parser.prog.removeprefix("shipmill "),
        number=args.number,
        by=args.by.removeprefix("@"),
        relayed_by=args.relayed_by,
        dry_run=args.dry_run,
    )
    here = at(args.repo, given.command, write=not given.dry_run)
    return here.carry(lambda: record(here, given, args))
