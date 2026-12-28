"""A person's user access token for the App on this host, `~/.config/shipmill/user-<app_id>-<login>.json`,
mode 0600 (spec 051). No message quotes the file"""

import datetime as dt
import json
from collections.abc import Mapping
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.person_token import REVOKE_PAGE, UserLogin, UserToken, user_file
from shipmill.domain.grammar import PERSON
from shipmill.store.app_files import write_atomic


def stored_logins(app_id: int, home: Path) -> list[UserLogin]:
    """The logins with a stored user access token for the App on this host, sorted, read from
    the files' names alone, never opening one (S-051-15); a name that holds no login raises
    naming the file"""
    folder = home / ".config" / "shipmill"
    prefix = f"user-{app_id}-"
    if not folder.is_dir():
        return []
    logins = []
    for path in folder.glob(f"{prefix}*.json"):
        name = path.name.removeprefix(prefix).removesuffix(".json")
        if PERSON.fullmatch(name) is None:
            raise ShipmillError(f"{path} is not named user-{app_id}-<login>.json; delete it, or run app-login again")
        logins.append(UserLogin(name))
    return sorted(logins, key=lambda login: login.key)


def _record(token: UserToken) -> dict[str, object]:
    """The token as its file holds it"""
    refresh_until = token.refresh_token_expires_at
    return {
        "app_id": token.app_id,
        "client_id": token.client_id,
        "login": token.login.value,
        "access_token": token.access_token,
        "expires_at": None if token.expires_at is None else token.expires_at.isoformat(),
        "refresh_token": token.refresh_token,
        "refresh_token_expires_at": None if refresh_until is None else refresh_until.isoformat(),
    }


def save_user_token(home: Path, token: UserToken) -> Path:
    """Write the token's file: its folder created 0700 when missing, the file created 0600 and
    renamed into place, so it is never readable by others, even for a moment"""
    path = user_file(token.app_id, token.login, home)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_atomic(path, (json.dumps(_record(token), indent=2) + "\n").encode(), 0o600)
    return path


def _malformed(path: Path, reason: str) -> ShipmillError:
    return ShipmillError(
        f"the stored user token {path} is malformed ({reason}); delete it, and revoke the App under "
        f"your GitHub settings ({REVOKE_PAGE}, Applications, Authorized GitHub Apps)"
    )


def _moment(data: Mapping[str, object], key: str, path: Path) -> dt.datetime | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise _malformed(path, f"{key} is not an ISO time")
    try:
        moment = dt.datetime.fromisoformat(value)
    except ValueError:
        raise _malformed(path, f"{key} is not an ISO time") from None
    if moment.tzinfo is None:
        raise _malformed(path, f"{key} has no offset")
    return moment


def load_user_token(path: Path) -> UserToken:
    """The stored token; a malformed file raises naming it, never quoting it"""
    try:
        data = json.loads(path.read_bytes())
    except json.JSONDecodeError, UnicodeDecodeError:
        raise _malformed(path, "not JSON") from None
    if not isinstance(data, dict):
        raise _malformed(path, "not a JSON object")
    app_id, client_id, login = data.get("app_id"), data.get("client_id"), data.get("login")
    access, refresh = data.get("access_token"), data.get("refresh_token")
    if not isinstance(app_id, int) or isinstance(app_id, bool):
        raise _malformed(path, "app_id is not an integer")
    if not isinstance(client_id, str) or not client_id:
        raise _malformed(path, "client_id is not a non-empty string")
    if not isinstance(login, str) or PERSON.fullmatch(login) is None:
        raise _malformed(path, "login is not a GitHub login")
    if not isinstance(access, str) or not access:
        raise _malformed(path, "access_token is not a non-empty string")
    if refresh is not None and (not isinstance(refresh, str) or not refresh):
        raise _malformed(path, "refresh_token is not a non-empty string")
    return UserToken(
        app_id,
        client_id,
        UserLogin(login),
        access,
        _moment(data, "expires_at", path),
        refresh,
        _moment(data, "refresh_token_expires_at", path),
    )
