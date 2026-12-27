"""The App's installation as the permission notice reads it (spec 060), with a token of its own over every
repo of it, asking only metadata, contents and issues read (S-060-14). It is held here alone, cached
nowhere, handed to no session and used to write nothing"""

import json
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import AppRecord, Identity, Installation
from shipmill.domain.items.label_registry import PERMISSION
from shipmill.domain.items.permission_item import InstalledRepo, PermissionItem
from shipmill.domain.marks import config_marks
from shipmill.forge.app_api import Api, Clock, contents, jwt, utc_now
from shipmill.forge.app_installation import app_record, installed
from shipmill.forge.app_tokens import mint_installation
from shipmill.host.app_key import Signer, check_key
from shipmill.policy.table import CONFIG_PATH

PAGE = 100  # GitHub's largest page


def _answer(api: Api, path: str, token: str) -> Any:
    answer = api.get(path, token)
    if answer.status != 200:
        raise ShipmillError(f"GET {path} answered {answer.status}: {answer.body.strip()[:300]}")
    try:
        return json.loads(answer.body)
    except json.JSONDecodeError:
        raise ShipmillError(f"GET {path} answered {answer.status} without JSON") from None


def _filed(repo: str, number: int, body: str, open_: bool) -> PermissionItem | None:
    """The App's labelled issue as the notice reads it: its permission pair, or unread when it
    is the App's own text (the agent marker, D-62) with none; None for neither"""
    found = config_marks.permission(body)
    if found is None and not config_marks.unread(body, config_marks.PERMISSION):
        return None
    return PermissionItem(repo, number, found, open_)


@dataclass(frozen=True, slots=True)
class ApiReads:
    """Reads over GitHub's API with the installation-wide token; repr leaves the token out"""

    app: AppRecord
    installation: Installation
    token: str = field(repr=False)
    api: Api = field(repr=False)

    def repos(self) -> tuple[InstalledRepo, ...]:
        found: list[InstalledRepo] = []
        page = 1
        while True:
            path = f"/installation/repositories?per_page={PAGE}&page={page}"
            data = _answer(self.api, path, self.token)
            listed = data.get("repositories") if isinstance(data, dict) else None
            if not isinstance(listed, list):
                raise ShipmillError(f"GET {path} gave no repositories list")
            for each in listed:
                full = each.get("full_name") if isinstance(each, dict) else None
                if not isinstance(full, str) or "/" not in full:
                    raise ShipmillError(f"GET {path} gave a repository with no full_name")
                archived = each.get("archived")
                if not isinstance(archived, bool):
                    raise ShipmillError(f"GET {path} gave {full} without its archived flag")
                found.append(InstalledRepo(full, archived))
            if len(listed) < PAGE:
                return tuple(found)
            page += 1

    def issues(self, repo: str) -> tuple[PermissionItem, ...]:
        found: list[PermissionItem] = []
        page = 1
        while True:
            query = urllib.parse.urlencode({"labels": PERMISSION, "state": "all", "per_page": PAGE, "page": page})
            path = f"/repos/{repo}/issues?{query}"
            data = _answer(self.api, path, self.token)
            if not isinstance(data, list):
                raise ShipmillError(f"GET {path} gave no list of issues")
            for each in data:
                if not isinstance(each, dict) or "pull_request" in each:
                    continue
                number, state, user = each.get("number"), each.get("state"), each.get("user")
                if not isinstance(number, int) or isinstance(number, bool) or state not in ("open", "closed"):
                    raise ShipmillError(f"GET {path} gave an issue without its number and state")
                login = user.get("login") if isinstance(user, dict) else None
                if not isinstance(login, str):
                    raise ShipmillError(f"GET {path} gave issue #{number} without its author's login")
                if login.lower() != f"{self.app.slug}[bot]".lower():  # D-62: the App's own alone
                    continue
                body = each.get("body")
                filed = _filed(repo, number, body if isinstance(body, str) else "", state == "open")
                if filed is not None:
                    found.append(filed)
            if len(data) < PAGE:
                return tuple(found)
            page += 1

    def config(self, repo: str) -> str | None:
        return contents(repo, CONFIG_PATH.as_posix(), self.token, self.api)


def open_reads(identity: Identity, repo: str, signer: Signer, api: Api, clock: Clock) -> ApiReads:
    """The App's JWT, its record, its installation on repo (read alone: nothing is required of
    it), then the installation-wide token asking NOTICE_PERMISSIONS (S-060-14)"""
    bearer = jwt(identity.app_id, check_key(identity.key), clock(), signer)
    record = app_record(identity.app_id, bearer, api)
    found = installed(identity.app_id, record.slug, repo, bearer, api, ())
    return ApiReads(record, found, mint_installation(identity.app_id, found.id, bearer, api), api)


def api_reads(repo: str, signer: Signer, api: Api, clock: Clock = utc_now) -> Callable[[Identity], ApiReads]:
    """The CLI's reads: opened with the App's key on each sweep, as open_reads does"""

    def opened(identity: Identity) -> ApiReads:
        return open_reads(identity, repo, signer, api, clock)

    return opened
