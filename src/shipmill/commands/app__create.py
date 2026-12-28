"""`shipmill app-create` (spec 006): the gate's GitHub App planned from the repos the gate runs for, created through
GitHub's manifest flow, where a person clicks, its key saved, and its installation guided. The key is
written once with mode 0600, before anything else is asked, never printed and never overwritten. No
repo's config is edited (D-4): the answer holds the `app_id` line to commit"""

import dataclasses
import sys
import time
import webbrowser
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shipmill import cli_command, ops
from shipmill.commands import arguments
from shipmill.domain.gate.app_plan import Account, Plan, given_repos, owner_menu, pick_owner, plan
from shipmill.forge.app_api import Api, Clock, UrllibApi, utc_now
from shipmill.forge.app_coverage import guide
from shipmill.forge.app_creation import accounts, convert, free_name, gated_repos, host_token
from shipmill.host import app_flow
from shipmill.host.app_key import Openssl, Signer, check_key_dir, save_key
from shipmill.policy.table import CONFIG_PATH

NAME = "app-create"
HELP = "create the gate's GitHub App in one click (spec 006)"

type Browse = Callable[[str], object]
"""Opens a URL for the person"""

type Ask = Callable[[str], str]
"""A question's answer, as the person typed it"""


@dataclass(frozen=True, slots=True)
class AppPlanned(ops.Result):
    """`--dry-run`: the App as planned, with nothing created. `repos`: those the gate runs for"""

    owner: str
    owner_type: str
    public: bool
    name: str
    reason: str
    repos: tuple[str, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AppCreated(ops.Result):
    """The App made: `key` is the path of its private key, never the key. `missing`: the repos it is still to be
    installed on, at `page`; `complete` is false while there is one"""

    owner: str
    owner_type: str
    public: bool
    name: str
    reason: str
    repos: tuple[str, ...]
    warnings: tuple[str, ...]
    app_id: int
    slug: str
    key: str
    installed: tuple[str, ...]
    missing: tuple[str, ...]
    page: str
    complete: bool
    prove: str  # the command that proves the App works, once the app_id line is committed


def told(line: str) -> None:
    """A line for the person, on stderr, as it happens (S-006-19)"""
    print(line, file=sys.stderr, flush=True)


def typed(prompt: str) -> str:
    """The person's answer to a prompt written on stderr, since stdout is the command's answer"""
    print(prompt, end="", file=sys.stderr, flush=True)
    return sys.stdin.readline()


def on_terminal() -> Ask | None:
    """How to ask the person; None off a terminal, where nobody answers"""
    return typed if sys.stdin.isatty() else None


@dataclass(frozen=True, slots=True, kw_only=True)
class Place:
    """What the command runs with besides its arguments; a test passes its own"""

    home: Path = field(default_factory=Path.home)
    api: Api = field(default_factory=UrllibApi)
    signer: Signer = field(default_factory=Openssl)
    token: Callable[[], str] = host_token
    browse: Browse = webbrowser.open
    ask: Ask | None = field(default_factory=on_terminal)
    now: Clock = utc_now
    sleep: Callable[[float], None] = time.sleep
    seconds: float = app_flow.FLOW_SECONDS  # how long the create and the install steps each wait


def _owner(found: Sequence[Account], repos: Sequence[str], ask: Ask | None) -> str:
    """The owner the person picks (S-006-20). Off a terminal a choice they'd have to make is refused, and one
    account is no choice (S-175-21)"""
    if ask is None:
        if len(found) == 1:
            return found[0].login
        names = ", ".join(account.login for account in found)
        raise ops.refuse(
            ops.Code.BAD_ARGUMENTS,
            f"--owner is missing: you administer {names}, and off a terminal nobody can be asked which owns the App",
            f"pass --owner, such as --owner {found[0].login}",
        )
    for line in owner_menu(found, repos):
        told(line)
    return pick_owner(found, ask(f"Owner [1-{len(found)}, Enter for {found[0].login}]: "))


def planned(
    place: Place, token: str, owner: str | None, public: bool | None, name: str | None, repos: str | None, dry: bool
) -> Plan:
    """The App to make. A dry run asks nothing: without --owner it plans the personal account's"""
    told(f"looking for the accounts you administer and their repos with {CONFIG_PATH.as_posix()}...")
    found = accounts(place.api, token)
    gated = given_repos(repos.split(","), found) if repos else gated_repos(place.api, token, found)
    if owner is None and not dry:
        owner = _owner(found, gated, place.ask)
    made = plan(found, gated, owner, public, name)
    free, note = free_name(place.api, token, made, found[0].login, name is not None)
    if note is not None:
        told(f"note: {note}")
    return dataclasses.replace(made, name=free)


def create(made: Plan, token: str, place: Place, browse: Browse) -> AppCreated:
    keys = place.home / ".config" / "shipmill"
    check_key_dir(keys)

    def opened(url: str) -> None:
        told(f"open {url}")
        browse(url)

    app = convert(app_flow.create(made, opened, place.seconds), place.api, token)
    key = save_key(keys, app.app_id, app.pem)  # before anything else is asked (S-175-21)
    told(f"saved the key of {app.slug} (App ID {app.app_id}) in {key}")
    targets = made.installable
    guided = guide(
        app.app_id, key, targets, place.api, place.signer, told, opened, place.now, place.sleep, place.seconds
    )
    missing = tuple(repo for repo in targets if repo not in guided.installed)
    return AppCreated(
        NAME,
        owner=made.owner.login,
        owner_type=made.owner.kind,
        public=made.public,
        name=made.name,
        reason=made.reason,
        repos=made.repos,
        warnings=made.warnings,
        app_id=app.app_id,
        slug=app.slug,
        key=str(key),
        installed=guided.installed,
        missing=missing,
        page=guided.page,
        complete=not missing,
        prove=f"{cli_command()} --repo <gate checkout> gate <owner/repo> --dry-run",
    )


def run(argv: Sequence[str], place: Place | None = None) -> AppPlanned | AppCreated:
    parser = arguments(
        NAME,
        "Create the gate's GitHub App: shipmill plans it and fills in GitHub's page, you click Create, and the"
        " App's private key is saved in ~/.config/shipmill with mode 0600.",
    )
    parser.add_argument(
        "--owner",
        help="the personal account or org that owns the App (default: asked on a terminal; with --dry-run,"
        " your personal account)",
    )
    visibility = parser.add_mutually_exclusive_group()
    visibility.add_argument(
        "--public", dest="public", action="store_const", const=True, help="installable on any account"
    )
    visibility.add_argument(
        "--private", dest="public", action="store_const", const=False, help="installable on the owner only"
    )
    parser.add_argument(
        "--name", help="the App's name, unique on GitHub (default: shipmill-<owner>, then shipmill-<login>)"
    )
    parser.add_argument("--repos", help="the gated repos as owner/name,...; skips looking for them")
    parser.add_argument("--dry-run", action="store_true", help="print the plan; create nothing")
    parser.add_argument("--no-browser", action="store_true", help="print the URLs instead of opening them")
    args = parser.parse_args(argv)
    here = place or Place()
    token = here.token()
    made = planned(here, token, args.owner, args.public, args.name, args.repos, args.dry_run)
    if args.dry_run:
        return AppPlanned(
            NAME,
            owner=made.owner.login,
            owner_type=made.owner.kind,
            public=made.public,
            name=made.name,
            reason=made.reason,
            repos=made.repos,
            warnings=made.warnings,
        )
    for line in made.lines():
        told(line)
    return create(made, token, here, (lambda url: None) if args.no_browser else here.browse)
