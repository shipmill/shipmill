"""The App's tokens as records (specs 004, 012, 038, 065 and 093): what each covers, when a cached one is
reused, the names of their cache files, and git's credential lines. No repr shows a token's value"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, field

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import plain_part

CACHE = "app-token.json"  # in the gate's state folder, `$(git rev-parse --git-common-dir)/shipmill`


TICK_CACHE = "app-token-tick.json"  # in the gate's state folder, beside and never the session's `app-token.json`


BOT_IDS = "bot-ids.json"  # in the gate's state folder: each App's slug and bot account id, by App id (#1034)


HELPERS = "bin"  # in the gate's state folder, next to the token cache


REUSE_FOR = dt.timedelta(minutes=10)  # a cached token is reused while it has at least this long left


def expiry(value: object) -> dt.datetime | None:
    """An ISO time with its offset, as GitHub gives an expiry and a cache keeps it; None for anything else"""
    if not isinstance(value, str):
        return None
    try:
        moment = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def repo_name(repo: str) -> str:
    """The name in owner/name, which the token is limited to"""
    owner, slash, name = repo.partition("/")
    if not owner or not slash or not name or "/" in name:
        raise ShipmillError(f"the repo is owner/name, such as romamo/demo; got {repo!r}")
    return name


def product_cache(owner: str) -> str:
    """Spec 038: the product token's cache for owner's repos, beside the session's `app-token.json`
    in the state folder and never the same file"""
    if not plain_part(owner):
        raise ShipmillError(f"the owner is letters, digits, '.', '-', or '_'; got {owner!r}")
    return f"app-token-product-{owner.lower()}.json"


def read_cache(owner: str) -> str:
    """Spec 065: a component's read token's cache for owner's repos, beside the session's
    `app-token.json` and the coordinator's `app-token-product-<owner>.json`, never either"""
    if not plain_part(owner):
        raise ShipmillError(f"the owner is letters, digits, '.', '-', or '_'; got {owner!r}")
    return f"app-token-read-{owner.lower()}.json"


def home_read_cache(owner: str) -> str:
    """Spec 071, #3771: the cache of a component's read token over its home alone, beside and never
    the read token's over the product's repos (`read_cache`), the coordinator's, or the session's, so
    a read of the home with `gh --product` never takes a token that covers the home alone"""
    if not plain_part(owner):
        raise ShipmillError(f"the owner is letters, digits, '.', '-', or '_'; got {owner!r}")
    return f"app-token-home-{owner.lower()}.json"


def with_home(repos: tuple[str, ...], home: str | None) -> tuple[str, ...]:
    """S-038-8, #1032: the repos one product token covers: one owner's listed repos, plus the
    home repo when it has their owner and isn't among them, so the token sees both ends of a
    home-repo report and a listed repo's issue under it. A home of another owner, or one that
    can't be told, adds nothing: one installation token never spans owners"""
    if home is None or not repos:
        return repos
    owner = repos[0].partition("/")[0].lower()
    if home.partition("/")[0].lower() != owner or any(r.lower() == home.lower() for r in repos):
        return repos
    return (*repos, home)


def same_repos(one: tuple[str, ...], other: tuple[str, ...]) -> bool:
    return sorted(r.lower() for r in one) == sorted(r.lower() for r in other)


@dataclass(frozen=True, slots=True)
class AppToken:
    """An installation token for one repository; repr leaves the value out"""

    value: str = field(repr=False)
    expires: dt.datetime
    repo: str
    app_id: int
    notices: tuple[str, ...] = field(default=(), compare=False)  # D-77: the optional permissions it went without

    def reusable(self, repo: str, app_id: int, now: dt.datetime) -> bool:
        return self.repo.lower() == repo.lower() and self.app_id == app_id and self.expires - now >= REUSE_FOR


@dataclass(frozen=True, slots=True)
class ProductToken:
    """The coordinator's token over one owner's listed repos (spec 038); repr leaves the value out"""

    value: str = field(repr=False)
    expires: dt.datetime
    repos: tuple[str, ...]
    app_id: int

    def reusable(self, repos: tuple[str, ...], app_id: int, now: dt.datetime) -> bool:
        """S-038-8: the same App, the very repos asked (the config's, with the home of the same
        owner), and at least 10 minutes left"""
        return self.app_id == app_id and same_repos(self.repos, repos) and self.expires - now >= REUSE_FOR


CREDENTIAL_HOST = "github.com"


def credential(operation: str, request: str, token: Callable[[], str]) -> str:
    """git-credential(1)'s helper protocol. get answers an https request for github.com with
    the App's token as x-access-token, and anything else with nothing, so git asks its next
    helper; store, erase, and any other operation are ignored, as the protocol asks"""
    if operation != "get":
        return ""
    asked: dict[str, str] = {}
    for line in request.splitlines():
        if not line:
            break
        key, equals, value = line.partition("=")
        if not equals or not key:
            raise ShipmillError("git sent a credential request line that is not key=value")
        asked[key] = value
    if asked.get("protocol") != "https" or asked.get("host") != CREDENTIAL_HOST:
        return ""
    return f"username=x-access-token\npassword={token()}\n"
