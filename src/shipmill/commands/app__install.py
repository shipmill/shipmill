"""`shipmill app-install` (specs 007, 082): the click each account needs so the gate's GitHub App covers more
repos, waited for, or with `--check` whether the App's token reads one repo"""

import sys
import time
import webbrowser
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import default_key
from shipmill.forge.app_api import Api, Clock, UrllibApi, utc_now
from shipmill.forge.app_coverage import WAIT_SECONDS, check, guide
from shipmill.forge.writer import Folder
from shipmill.host import checkout
from shipmill.host.app_key import Openssl, Signer, check_key
from shipmill.policy.settings import KEYS, judged
from shipmill.policy.table import CONFIG_PATH

NAME = "app-install"
HELP = "guide installing the gate's GitHub App on more repos (spec 007)"


@dataclass(frozen=True, slots=True)
class Row:
    """One repo: the click its account needed, `install`, `add` or `none`, and whether the App covers it now"""

    repo: str
    account: str
    action: str
    installed: bool


@dataclass(frozen=True, slots=True)
class AppInstalled(ops.Result):
    """The repos asked for; `complete` is false while the App lacks one, which a person installs it on at `page`"""

    app_id: int
    slug: str
    page: str
    repos: tuple[Row, ...]
    complete: bool
    refused: tuple[Mapping[str, str], ...]  # S-052-11: the config's refused keys


@dataclass(frozen=True, slots=True)
class AppChecked(ops.Result):
    """`--check` (S-082-8): whether a token the App mints for the repo reads it, `summary` in one line"""

    app_id: int
    slug: str
    repo: str
    reads: bool
    page: str
    summary: str
    refused: tuple[Mapping[str, str], ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class Place:
    """What the command runs with besides its arguments; a test passes its own"""

    home: Path = field(default_factory=Path.home)
    api: Api = field(default_factory=UrllibApi)
    signer: Signer = field(default_factory=Openssl)
    browse: Callable[[str], object] = webbrowser.open
    now: Clock = utc_now
    sleep: Callable[[float], None] = time.sleep
    seconds: float = WAIT_SECONDS


def told(line: str) -> None:
    """A line for the person, on stderr, as it happens (S-007-7)"""
    print(line, file=sys.stderr, flush=True)


def _refused(folder: Folder) -> tuple[Mapping[str, str], ...]:
    text = None if folder.top is None else checkout.config_text(folder.top)
    return () if text is None else tuple(key.record() for key in judged(text, str(CONFIG_PATH), tables=KEYS).refused)


def run(argv: Sequence[str], place: Place | None = None) -> AppInstalled | AppChecked:
    parser = arguments(
        NAME,
        "Open the App's Install App page once, say which button each account needs and which repos to pick, and"
        " wait until the App covers them. GitHub lets nobody but you make the click.",
    )
    parser.add_argument(
        "repos", nargs="*", metavar="owner/name", help="the repos the App should cover (default: origin's)"
    )
    parser.add_argument("--app-id", type=int, help="the App's id (default: [agents] app_id)")
    parser.add_argument(
        "--app-key", type=Path, help="the App's private key (default: ~/.config/shipmill/app-<app_id>.pem)"
    )
    parser.add_argument("--no-browser", action="store_true", help="print the page instead of opening it")
    parser.add_argument(
        "--check",
        action="store_true",
        help=(
            "open no page and wait for nothing: exit 0 when a token the App mints for the one repo reads it, "
            "1 when it can't (spec 082)"
        ),
    )
    args = parser.parse_args(argv)
    here = place or Place()
    folder = Folder.of(args.repo)
    repos = tuple(dict.fromkeys(args.repos))
    if not repos:
        origin = folder.origin()
        if origin is None:
            raise ShipmillError(f"{args.repo} is not a GitHub checkout; name the repos, such as owner/name")
        repos = (origin,)
    app_id: int | None = args.app_id if args.app_id is not None else folder.agents().app_id
    if app_id is None:
        raise ShipmillError("no [agents] app_id in this checkout's config; pass --app-id")
    key = check_key(args.app_key if args.app_key is not None else default_key(app_id, here.home))
    if args.check:
        if len(repos) != 1:
            raise ShipmillError(f"app-install --check checks one repo, got {len(repos)}: {' '.join(repos)}")
        found = check(app_id, key, repos[0], here.api, here.signer, here.now)
        return AppChecked(
            NAME,
            app_id=app_id,
            slug=found.slug,
            repo=found.repo,
            reads=found.reads,
            page=found.page,
            summary=found.line(),
            refused=_refused(folder),
        )
    browse: Callable[[str], object] = (lambda url: None) if args.no_browser else here.browse
    guided = guide(app_id, key, repos, here.api, here.signer, told, browse, here.now, here.sleep, here.seconds)
    rows = tuple(Row(r, r.partition("/")[0], guided.action(r), r in guided.installed) for r in repos)
    return AppInstalled(
        NAME,
        app_id=app_id,
        slug=guided.slug,
        page=guided.page,
        repos=rows,
        complete=all(row.installed for row in rows),
        refused=_refused(folder),
    )
