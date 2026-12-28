"""The App's installation on a repo as GitHub gives it (spec 004): its slug, permissions and bot account, and
the gate's check of them"""

import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import AppRecord, AuthFailure, Identity, Installation, default_key
from shipmill.domain.gate.app_permissions import (
    ACCESS_WORDS,
    PERMISSIONS,
    PRODUCT_PERMISSIONS,
    Access,
    Permission,
    missing,
)
from shipmill.domain.gate.kept_tokens import KeptBotIds
from shipmill.domain.grammar import plain_part
from shipmill.forge.app_api import Api, Clock, jwt, ok_json, utc_now
from shipmill.host.app_key import Signer, check_key


class NotInstalled(AuthFailure):
    """The App has no installation on the repo, or its installation is suspended; the message
    is spec 004's, S-004-5"""


class Lacks(AuthFailure):
    """The App's installation on the repo lacks a permission the table asks for"""


def install_fix(repo: str) -> str:
    return f"{cli_command()} app-install {repo}"


def app_slug(app_id: int, token: str, api: Api) -> str:
    """The App's slug, from GET /app with its JWT"""
    app = ok_json(api.get("/app", token), "/app", app_id)
    slug = app.get("slug")
    if not isinstance(slug, str) or not slug:
        raise ShipmillError(f"GET /app for app_id {app_id} gave no slug")
    return slug


def _permissions(raw: object, path: str) -> dict[str, Access]:
    if not isinstance(raw, dict):
        raise ShipmillError(f"GET {path}: permissions is not an object")
    granted = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise ShipmillError(f"GET {path}: permission {key!r} has access {value!r}, not a string")
        if value not in ACCESS_WORDS:
            raise ShipmillError(f"GET {path}: permission {key} has unknown access {value!r}")
        granted[key] = ACCESS_WORDS[value]
    return granted


def installation(
    app_id: int, repo: str, token: str, api: Api, table: tuple[Permission, ...] = PERMISSIONS
) -> Installation:
    """Spec 004, At launch step 3: the App's slug, then its installation on repo, which must
    grant every permission in the table (a session's, unless another is given)"""
    return installed(app_id, app_slug(app_id, token, api), repo, token, api, table)


def installed(
    app_id: int, slug: str, repo: str, token: str, api: Api, table: tuple[Permission, ...] = PERMISSIONS
) -> Installation:
    """`installation` once the App's slug is known: its installation on repo, granting every
    permission in the table; NotInstalled and Lacks name the repo. A suspended installation is
    none (spec 048): it can't mint a token"""
    path = f"/repos/{repo}/installation"
    answer = api.get(path, token)
    if answer.status == 404:
        raise NotInstalled(f"app {slug} is not installed on {repo}", install_fix(repo))
    found = ok_json(answer, path, app_id)
    number = found.get("id")
    if not isinstance(number, int) or isinstance(number, bool):
        raise ShipmillError(f"GET {path} gave no installation id")
    if found.get("suspended_at") is not None:
        raise NotInstalled(f"app {slug}'s installation on {repo} is suspended", install_fix(repo))
    granted = _permissions(found.get("permissions"), path)
    page = found.get("html_url")
    found_installation = Installation(slug, number, granted, page if isinstance(page, str) and page else None)
    if lacking := missing(granted, table):
        names = ", ".join(p.named() for p in lacking)
        problem = f"app {slug} on {repo} lacks these permissions: {names}"
        fix = f"grant them in the App's settings, then accept them at {found_installation.settings}"
        raise Lacks(problem, fix, f"{problem}; {fix}")
    return found_installation


def bot_id(slug: str, app_id: int, api: Api, token: str | None) -> int:
    """Spec 004, At launch step 4: the user id of the App's bot account, read with token, an
    installation token, so the read counts against the App's own rate limit (#1034). None
    reads it anonymously, under GitHub's 60 an hour per IP that every gate on the host shares;
    the App's JWT is never given, since GitHub accepts it only on the App's own endpoints"""
    login = f"{slug}[bot]"
    path = f"/users/{urllib.parse.quote(login)}"
    answer = api.get(path, token)
    if answer.status == 404:
        raise ShipmillError(f"GitHub has no bot account {login} for app_id {app_id}")
    found = ok_json(answer, path, app_id)
    number = found.get("id")
    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        raise ShipmillError(f"GET {path} gave no user id")
    if found.get("login") != login:
        raise ShipmillError(f"GET {path} answered for {found.get('login')!r}, not {login}")
    return number


def kept_bot_id(bots: KeptBotIds, slug: str, app_id: int, api: Api) -> int:
    """The kept id when its slug is the App's; else the id read anonymously (no token is
    minted, S-048-5) and kept"""
    known = bots.kept(slug, app_id)
    if known is not None:
        return known
    number = bot_id(slug, app_id, api, None)
    bots.keep(slug, app_id, number)
    return number


AppCheck = Callable[[int], Identity]


def _no_product() -> tuple[str, ...]:
    return ()


def app_check(
    repo: str,
    key: Path | None,
    home: Path,
    signer: Signer,
    api: Api,
    product: Callable[[], tuple[str, ...]] = _no_product,
    clock: Clock = utc_now,
    bots: KeptBotIds | None = None,
) -> AppCheck:
    """The gate's App check for repo, spec 004's At launch steps 1 to 4: the key (`--app-key`,
    else the default path for the App's id), the JWT, the installation, then the bot account.
    In the product's home repo (S-038-7) product gives the config's `[product] repos`, and the
    App must be installed on each with PRODUCT_PERMISSIONS before any session starts.
    The JWT is signed with clock's time when the check runs, never the tick's start, which a
    slow prune can put past VALID_FOR (#694).
    The bot account's id comes from bots, the state folder's cache, when it holds the App's
    slug, and is read from GitHub only on a miss (#1034); None reads it on every check.
    Any failure raises ShipmillError (exit 2). It writes only the cache, and only when bots
    may write, so a dry run runs it too and writes nothing"""

    def check(app_id: int) -> Identity:
        path = check_key(key if key is not None else default_key(app_id, home))
        bearer = jwt(app_id, path, clock(), signer)
        found = installation(app_id, repo, bearer, api)
        for listed in product():
            installed(app_id, found.slug, listed, bearer, api, PRODUCT_PERMISSIONS)
        # anonymous on a miss: the check mints no token (S-048-5), so a rate limit reads as a wait
        number = bot_id(found.slug, app_id, api, None) if bots is None else kept_bot_id(bots, found.slug, app_id, api)
        return Identity(app_id, found.slug, number, path)

    return check


AppLogin = Callable[[int, Path], str]


def app_login(signer: Signer, api: Api, clock: Clock = utc_now) -> AppLogin:
    """The App's bot login, `<slug>[bot]`, with the key at the path: the JWT and GET /app
    alone, one GitHub call, without the full check's installation and bot account reads
    (#311). Whose needs-decision questions are the gate's (D-21), whether or not the App is
    installed and granted today; any failure raises ShipmillError. The JWT is signed with
    clock's time at the call (#694)"""

    def login(app_id: int, key: Path) -> str:
        return f"{app_slug(app_id, jwt(app_id, check_key(key), clock(), signer), api)}[bot]"

    return login


def app_record(app_id: int, bearer: str, api: Api) -> AppRecord:
    """Spec 060: the App's slug and owner, from GET /app with its JWT"""
    found = ok_json(api.get("/app", bearer), "/app", app_id)
    slug, owner = found.get("slug"), found.get("owner")
    if not isinstance(slug, str) or not slug:
        raise ShipmillError(f"GET /app for app_id {app_id} gave no slug")
    login = owner.get("login") if isinstance(owner, dict) else None
    kind = owner.get("type") if isinstance(owner, dict) else None
    if not isinstance(login, str) or not plain_part(login) or kind not in ("User", "Organization"):
        raise ShipmillError(f"GET /app for app_id {app_id} gave no owner with a login and a User or Organization type")
    return AppRecord(slug, login, kind == "Organization")
