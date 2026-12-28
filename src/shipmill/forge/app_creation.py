"""What `app-create` reads of GitHub with a person's token (spec 006): the accounts they administer, the repos the
gate runs for, whether an App's name is free, and the App GitHub made of the manifest"""

import json
import urllib.parse
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_plan import Account, Plan, default_name, slug
from shipmill.forge.app_api import Api, get_json, get_pages
from shipmill.forge.auth_preflight import HostRunner, run_host
from shipmill.policy.table import CONFIG_PATH


def host_token(run: HostRunner = run_host) -> str:
    """The host's gh login token, for the reads and the conversion; never printed"""
    done = run(["gh", "auth", "token"], Path.cwd())
    token = done.stdout.strip() if done.returncode == 0 else ""
    if not token:
        raise ShipmillError("gh is not signed in; run `gh auth login`", "run `gh auth login`")
    return token


def accounts(api: Api, token: str) -> tuple[Account, ...]:
    """S-006-1: the login, then each org it administers, by name"""
    user = get_json(api, "/user", token)
    login = user.get("login") if isinstance(user, dict) else None
    if not isinstance(login, str) or not login:
        raise ShipmillError("GET /user gave no login")
    if api.get("/user/memberships/orgs?per_page=1", token).status in (401, 403, 404):
        raise ShipmillError("gh's token can't read your org memberships; run `gh auth refresh -s read:org`")
    orgs = []
    for m in get_pages(api, "/user/memberships/orgs", token):
        org = m.get("organization")
        name = org.get("login") if isinstance(org, dict) else None
        if m.get("state") == "active" and m.get("role") == "admin" and isinstance(name, str):
            orgs.append(Account(name, "Organization"))
    return (Account(login, "User"), *sorted(orgs, key=lambda a: a.login.lower()))


def gated_repos(api: Api, token: str, found: Sequence[Account]) -> tuple[str, ...]:
    """S-006-2: the unarchived repos of the accounts with the config on their default branch"""
    gated = []
    for account in found:
        path = f"/orgs/{account.login}/repos" if account.is_org else "/user/repos?affiliation=owner"
        for repo in get_pages(api, path, token):
            name = repo.get("full_name")
            if not isinstance(name, str) or repo.get("archived") is True:
                continue
            answer = api.get(f"/repos/{name}/contents/{CONFIG_PATH.as_posix()}", token)
            if answer.status == 200:
                gated.append(name)
            elif answer.status != 404:
                raise ShipmillError(
                    f"can't tell whether {name} has {CONFIG_PATH.as_posix()}: GET answered {answer.status}"
                )
    return tuple(sorted(gated, key=str.lower))


def taken(api: Api, token: str, name: str) -> bool:
    """S-006-17: whether an App already uses the name's slug"""
    answer = api.get(f"/apps/{slug(name)}", token)
    if answer.status not in (200, 404):
        raise ShipmillError(f"can't tell whether the App name {name} is free: GET answered {answer.status}")
    return answer.status == 200


def free_name(api: Api, token: str, p: Plan, login: str, chosen: bool) -> tuple[str, str | None]:
    """S-006-17: a chosen --name when free; by default the first free of shipmill-<owner> and
    shipmill-<login>, with a note when it isn't the first. Otherwise exits 2 naming free
    alternatives to pass as --name"""
    if chosen:
        if not taken(api, token, p.name):
            return p.name, None
        tried = [p.name]
    else:
        candidates = list(dict.fromkeys([p.name, default_name(login)]))
        for index, name in enumerate(candidates):
            if not taken(api, token, name):
                note = None if index == 0 else f"{candidates[0]} is taken; using {name} (--name picks another)"
                return name, note
        tried = candidates
    owner, me = p.owner.login.lower(), login.lower()
    extra = [f"shipmill-{who}-agent" for who in (owner, me) if who != "shipmill"]
    extra += [f"{owner}-shipmill"] if owner != "shipmill" else []
    alternatives = [n for n in dict.fromkeys([default_name(owner), default_name(me), *extra]) if n not in tried]
    free = [n for n in alternatives if not taken(api, token, n)]
    hint = f"; free: {', '.join(free)}; pass one as --name" if free else "; pass another --name"
    names = f"names {' and '.join(tried)} are" if len(tried) > 1 else f"name {tried[0]} is"
    raise ShipmillError(f"the App {names} taken{hint}")


@dataclass(frozen=True, slots=True)
class Made:
    """The App GitHub made, with its private key, which no representation shows"""

    app_id: int
    slug: str
    pem: str = field(repr=False)


def convert(code: str, api: Api, token: str) -> Made:
    """S-006-11: the manifest code for the App's id, slug, and key; the secrets are dropped"""
    path = f"/app-manifests/{urllib.parse.quote(code)}/conversions"
    answer = api.post(path, token, {})
    if answer.status != 201:
        raise ShipmillError(f"POST {path} answered {answer.status}; the code may have expired")
    try:
        data = json.loads(answer.body)
    except json.JSONDecodeError:
        raise ShipmillError(f"POST {path} answered without JSON") from None
    app_id, named, pem = data.get("id"), data.get("slug"), data.get("pem")
    if (
        not isinstance(app_id, int)
        or isinstance(app_id, bool)
        or not isinstance(named, str)
        or not isinstance(pem, str)
    ):
        raise ShipmillError(f"POST {path} gave no App id, slug, or key")
    return Made(app_id, named, pem)
