"""The App's installation tokens (specs 004, 038, 054, 060, 065 and 093): each minted for the repos and the
permissions asked and no more, refused when GitHub's answer is broader. The kept ones are read and
written through `KeptTokens`, which a command gives, since `forge` never imports `store`.

Nothing here prints a token, logs it, or puts it in a process's arguments"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import AuthFailure
from shipmill.domain.gate.app_permissions import (
    ACCESS_WORDS,
    IMPLIED,
    NOTICE_PERMISSIONS,
    OPTIONAL_PERMISSIONS,
    PERMISSIONS,
    PRODUCT_PERMISSIONS,
    READ_PERMISSIONS,
    TICK_OPTIONAL_PERMISSIONS,
    TICK_READ_PERMISSIONS,
    Narrowing,
    Permission,
)
from shipmill.domain.gate.app_tokens import REUSE_FOR, AppToken, ProductToken, expiry, repo_name, same_repos
from shipmill.domain.gate.kept_tokens import KeptTokens
from shipmill.domain.grammar import is_plain_repo
from shipmill.forge.app_api import Api, jwt, ok_json, rate_limited, unavailable
from shipmill.forge.app_installation import app_slug, install_fix, installation, installed
from shipmill.host.app_key import Signer, check_key


class MintRefused(AuthFailure):
    """GitHub refused to mint an installation token"""


def _scope(data: Mapping[str, object], repo: str, path: str) -> None:
    """D-14: the token must be limited to the gate's repo, as asked"""
    repos = data.get("repositories")
    if not isinstance(repos, list) or len(repos) != 1:
        raise ShipmillError(f"POST {path} gave a token not limited to {repo}; refusing it")
    only = repos[0]
    full = only.get("full_name") if isinstance(only, dict) else None
    if not isinstance(full, str) or full.lower() != repo.lower():
        raise ShipmillError(f"POST {path} gave a token for another repository than {repo}; refusing it")


def mint(
    app_id: int,
    repo: str,
    key: Path,
    now: dt.datetime,
    signer: Signer,
    api: Api,
    table: tuple[Permission, ...] = PERMISSIONS,
    optional: tuple[Permission, ...] = (),
    exact: bool = False,
) -> AppToken:
    """Spec 004, Tokens: an installation token limited to repo and the table's permissions (a
    session's, unless another is given), plus each optional one the installation grants (D-77):
    GitHub refuses a token asking for a permission the installation hasn't accepted, so one it
    lacks is never asked for, only named in the token's notices. Exact (D-90), a token GitHub
    gives with a permission it wasn't asked for, or broader, but metadata read, is refused"""
    name = repo_name(repo)
    bearer = jwt(app_id, check_key(key), now, signer)
    found = installation(app_id, repo, bearer, api, table)
    path = f"/app/installations/{found.id}/access_tokens"
    asked = table + found.grants(optional)
    body = {"repositories": [name], "permissions": {p.key: str(p.access) for p in asked}}
    answer = api.post(path, bearer, body)
    # ok_json names a 401 (the JWT's), a 5xx, and a rate limit
    if answer.status not in (201, 401) and not unavailable(answer.status) and not rate_limited(answer):
        problem = f"POST {path} for app_id {app_id} answered {answer.status}: {answer.body.strip()[:300]}"
        raise MintRefused(problem, install_fix(repo))
    data = ok_json(answer, path, app_id, "POST", 201)
    value = data.get("token")
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        raise ShipmillError(f"POST {path} gave no token")
    expires = expiry(data.get("expires_at"))
    if expires is None:
        raise ShipmillError(f"POST {path} gave no expires_at with an offset")
    _scope(data, repo, path)
    if exact:
        _no_broader(data, asked, path)
    return AppToken(value, expires, repo, app_id, found.notices(repo, optional))


def _no_broader(data: Mapping[str, object], asked: tuple[Permission, ...], path: str) -> None:
    """D-90: GitHub's answer grants nothing but the asked permissions at their access, and
    metadata read, which it adds to every token"""
    granted = data.get("permissions")
    if not isinstance(granted, dict):
        raise ShipmillError(f"POST {path} gave a token without its permissions; refusing it")
    allowed = {IMPLIED.key: IMPLIED.access} | {p.key: p.access for p in asked}
    for key, value in granted.items():
        access = ACCESS_WORDS.get(value) if isinstance(value, str) else None
        wanted = allowed.get(key) if isinstance(key, str) else None
        if access is None or wanted is None or not wanted.covers(access) or value == "admin":
            raise ShipmillError(f"POST {path} gave a token with {key}: {value}, broader than it asked; refusing it")


def app_token(
    kept: KeptTokens,
    cache: Path,
    repo: str,
    app_id: int,
    key: Path,
    now: dt.datetime,
    signer: Signer,
    api: Api,
    narrowing: Narrowing | None = None,
) -> str:
    """The cached token while it has at least 10 minutes left by this host's clock, else a new
    one, cached. GitHub's expiry is an hour out, so the margin also absorbs a host clock up to
    10 minutes behind GitHub's. Narrowed (D-90), the token asks for the narrowing's permissions
    alone and is cached beside the session's cache under the narrowing's name, never in it"""
    repo_name(repo)
    if narrowing is not None:
        cache = cache.with_name(narrowing.cache)
    cached = kept.load_token(cache)
    if cached is not None and cached.reusable(repo, app_id, now):
        return cached.value
    if narrowing is None:
        fresh = mint(app_id, repo, key, now, signer, api, PERMISSIONS, OPTIONAL_PERMISSIONS)
    else:
        fresh = mint(app_id, repo, key, now, signer, api, narrowing.permissions, exact=True)
    kept.save_token(cache, fresh)
    return fresh.value


@dataclass(frozen=True, slots=True)
class _Kind:
    """Which of the tokens over several repos is minted: its permissions, and whose it is, as a
    refusal names it"""

    table: tuple[Permission, ...]
    whose: str


_PRODUCT = _Kind(PRODUCT_PERMISSIONS, "the coordinator asks (D-47)")


_READ = _Kind(READ_PERMISSIONS, "a component's read token asks (D-84)")


def _product_scope(data: Mapping[str, object], repos: tuple[str, ...], path: str, kind: _Kind = _PRODUCT) -> None:
    """S-038-6, S-065-4, mirroring `_scope`: GitHub's answer covers exactly the asked repos and
    grants no permission broader than the kind's table (a key not asked, write where read was,
    or admin)"""
    _covers_exactly(data, repos, path)
    granted = data.get("permissions")
    if not isinstance(granted, dict):
        raise ShipmillError(f"POST {path} gave a token without its permissions; refusing it")
    table = {p.key: p.access for p in kind.table}
    for key, value in granted.items():
        access = ACCESS_WORDS.get(value) if isinstance(value, str) else None
        wanted = table.get(key) if isinstance(key, str) else None
        if access is None or wanted is None or not wanted.covers(access) or value == "admin":
            raise ShipmillError(f"POST {path} gave a token with {key}: {value}, broader than {kind.whose}; refusing it")


def _covers_exactly(data: Mapping[str, object], repos: tuple[str, ...], path: str) -> None:
    """GitHub's answer lists exactly the asked repos, case ignored; an answer without the list,
    such as one over the whole installation, is refused"""
    listed = data.get("repositories")
    names: list[str] = []
    if isinstance(listed, list):
        for each in listed:
            full = each.get("full_name") if isinstance(each, dict) else None
            if not isinstance(full, str):
                raise ShipmillError(f"POST {path} gave a repository with no full_name; refusing the token")
            names.append(full)
    asked = ", ".join(repos)
    if not isinstance(listed, list) or len(names) != len(repos) or not same_repos(tuple(names), repos):
        raise ShipmillError(f"POST {path} gave a token for other repositories than {asked}; refusing it")


def mint_product(
    app_id: int, repos: tuple[str, ...], key: Path, now: dt.datetime, signer: Signer, api: Api, kind: _Kind = _PRODUCT
) -> ProductToken:
    """Spec 038: one installation token over repos, all of one owner, asking PRODUCT_PERMISSIONS
    (spec 065: READ_PERMISSIONS for a component's read token). Each repo's installation must
    grant them (NotInstalled and Lacks name the repo), and all must be the one installation of
    the App on that owner"""
    owners = {r.partition("/")[0].lower() for r in repos}
    if not repos or len(owners) != 1 or not all(is_plain_repo(r) for r in repos):
        raise ShipmillError(f"a product token covers owner/name repos of one owner; got {', '.join(repos) or 'none'}")
    bearer = jwt(app_id, check_key(key), now, signer)
    slug = app_slug(app_id, bearer, api)
    ids = {installed(app_id, slug, repo, bearer, api, kind.table).id for repo in repos}
    if len(ids) != 1:
        raise ShipmillError(f"app {slug} has more than one installation over {', '.join(repos)}; refusing the token")
    path = f"/app/installations/{ids.pop()}/access_tokens"
    body = {
        "repositories": [repo_name(r) for r in repos],
        "permissions": {p.key: str(p.access) for p in kind.table},
    }
    data = ok_json(api.post(path, bearer, body), path, app_id, "POST", 201)
    value = data.get("token")
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        raise ShipmillError(f"POST {path} gave no token")
    expires = expiry(data.get("expires_at"))
    if expires is None:
        raise ShipmillError(f"POST {path} gave no expires_at with an offset")
    _product_scope(data, repos, path, kind)
    return ProductToken(value, expires, repos, app_id)


def product_token(
    kept: KeptTokens,
    cache: Path,
    repos: tuple[str, ...],
    app_id: int,
    key: Path,
    now: dt.datetime,
    signer: Signer,
    api: Api,
) -> str:
    """S-038-8: the cached product token while it has 10 minutes left and covers the very repos
    asked (`with_home`'s), else a new one, cached only once its scope checks out; a token cached
    before the home joined them no longer matches, so it is minted again"""
    cached = kept.load_product_token(cache)
    if cached is not None and cached.reusable(repos, app_id, now):
        return cached.value
    fresh = mint_product(app_id, repos, key, now, signer, api)
    kept.save_product_token(cache, fresh)
    return fresh.value


def cached_read_token(
    kept: KeptTokens, cache: Path, needed: tuple[str, ...], app_id: int, now: dt.datetime
) -> ProductToken | None:
    """S-065-5: the cached read token while the same App minted it, it has at least 10 minutes
    left, and it covers every repo needed; else None. The home's list isn't read for it, so a
    repo the home drops stays readable until the token expires"""
    cached = kept.load_product_token(cache)
    if cached is None or cached.app_id != app_id or cached.expires - now < REUSE_FOR:
        return None
    covered = {r.lower() for r in cached.repos}
    return cached if all(r.lower() in covered for r in needed) else None


def mint_read(
    app_id: int, repos: tuple[str, ...], key: Path, now: dt.datetime, signer: Signer, api: Api
) -> ProductToken:
    """Spec 065: one installation token over repos, all of one owner, asking READ_PERMISSIONS;
    refused, never returned, when GitHub's answer covers other repos or grants more (S-065-4)"""
    return mint_product(app_id, repos, key, now, signer, api, _READ)


class OtherOwner(ShipmillError):
    """Spec 093: the product names a repo of another owner than the gate's repo, so no one
    installation token covers what the tick reads; the message is the tick's `why`"""

    def __init__(self, repo: str) -> None:
        super().__init__(f"the product lists {repo} of another owner")
        self.repo = repo


def mint_tick(
    app_id: int, repos: tuple[str, ...], key: Path, now: dt.datetime, signer: Signer, api: Api
) -> ProductToken:
    """Spec 093, S-093-4: one installation token over repos, the gate's repo first and all of its
    owner, asking exactly TICK_READ_PERMISSIONS, plus deployments read where the installation
    grants it (D-77). GitHub's answer must list exactly the asked repos (an answer over the
    whole installation lists none, and a `repository_selection` but "selected" is refused too)
    and grant nothing beyond what was asked, else the token is refused, never returned"""
    if not repos or not all(is_plain_repo(r) for r in repos):
        raise ShipmillError(f"the tick's read token covers owner/name repos; got {', '.join(repos) or 'none'}")
    owner = repos[0].partition("/")[0].lower()
    for repo in repos:
        if repo.partition("/")[0].lower() != owner:
            raise OtherOwner(repo)
    bearer = jwt(app_id, check_key(key), now, signer)
    slug = app_slug(app_id, bearer, api)
    found = [installed(app_id, slug, repo, bearer, api, TICK_READ_PERMISSIONS) for repo in repos]
    ids = {each.id for each in found}
    if len(ids) != 1:
        raise ShipmillError(f"app {slug} has more than one installation over {', '.join(repos)}; refusing the token")
    path = f"/app/installations/{ids.pop()}/access_tokens"
    asked = TICK_READ_PERMISSIONS + found[0].grants(TICK_OPTIONAL_PERMISSIONS)
    body = {"repositories": [repo_name(r) for r in repos], "permissions": {p.key: str(p.access) for p in asked}}
    data = ok_json(api.post(path, bearer, body), path, app_id, "POST", 201)
    value = data.get("token")
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        raise ShipmillError(f"POST {path} gave no token")
    expires = expiry(data.get("expires_at"))
    if expires is None:
        raise ShipmillError(f"POST {path} gave no expires_at with an offset")
    selection = data.get("repository_selection", "selected")
    if selection != "selected":
        raise ShipmillError(f"POST {path} gave a token over repository_selection {selection!r}; refusing it")
    _covers_exactly(data, repos, path)
    _no_broader(data, asked, path)
    return ProductToken(value, expires, repos, app_id)


def mint_installation(app_id: int, installation: int, bearer: str, api: Api) -> str:
    """Spec 060: a token over every repo of the installation, asking NOTICE_PERMISSIONS alone;
    refused, never returned, when GitHub's answer grants more (S-060-14). It is cached nowhere
    and handed to no session: the notice holds it for its reads"""
    path = f"/app/installations/{installation}/access_tokens"
    body = {"permissions": {p.key: str(p.access) for p in NOTICE_PERMISSIONS}}
    data = ok_json(api.post(path, bearer, body), path, app_id, "POST", 201)
    value = data.get("token")
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        raise ShipmillError(f"POST {path} gave no token")
    granted = data.get("permissions")
    if not isinstance(granted, dict):
        raise ShipmillError(f"POST {path} gave a token without its permissions; refusing it")
    asked = {p.key: p.access for p in NOTICE_PERMISSIONS}
    for key, level in granted.items():
        access = ACCESS_WORDS.get(level) if isinstance(level, str) else None
        wanted = asked.get(key) if isinstance(key, str) else None
        if access is None or wanted is None or not wanted.covers(access) or level == "admin":
            raise ShipmillError(
                f"POST {path} gave a token with {key}: {level}, broader than the notice asks; refusing it"
            )
    return value
