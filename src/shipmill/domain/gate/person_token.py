"""A person's consent to the App writing as them (spec 051, D-65) as records: their login, the token
`app-login` stores for them, and the person a write goes out as. No repr shows a token's value"""

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import PERSON

REVOKE_PAGE = "https://github.com/settings/apps/authorizations"


@dataclass(frozen=True, slots=True)
class UserLogin:
    """A GitHub user's login, such as octocat; never an App's bot. Logins compare
    case-insensitively, so the stored file is named by the lowercase form"""

    value: str

    def __post_init__(self) -> None:
        if PERSON.fullmatch(self.value) is None:
            raise ShipmillError(f"{self.value!r} is not a GitHub user's login, such as octocat")

    @classmethod
    def given(cls, text: str) -> UserLogin:
        """A login as a person types it, `octocat` or `@octocat`"""
        return cls(text.removeprefix("@"))

    @property
    def key(self) -> str:
        return self.value.lower()

    def __str__(self) -> str:
        return self.value


def user_file(app_id: int, login: UserLogin, home: Path) -> Path:
    """Where a person's user access token for the App lives on this host (spec 051)"""
    return home / ".config" / "shipmill" / f"user-{app_id}-{login.key}.json"


@dataclass(frozen=True, slots=True)
class UserToken:
    """A person's user access token for the App, with its refresh token and their expiries;
    an expiry is None when GitHub gave none (an App with expiring tokens off). repr leaves the
    values out"""

    app_id: int
    client_id: str
    login: UserLogin
    access_token: str = field(repr=False)
    expires_at: dt.datetime | None
    refresh_token: str | None = field(repr=False)
    refresh_token_expires_at: dt.datetime | None

    def record(self) -> dict[str, object]:
        return {
            "app_id": self.app_id,
            "client_id": self.client_id,
            "login": self.login.value,
            "access_token": self.access_token,
            "expires_at": None if self.expires_at is None else self.expires_at.isoformat(),
            "refresh_token": self.refresh_token,
            "refresh_token_expires_at": (
                None if self.refresh_token_expires_at is None else self.refresh_token_expires_at.isoformat()
            ),
        }


@dataclass(frozen=True, slots=True)
class PersonWriter:
    """S-051-10, S-051-11: the person a write goes out as: their stored token, taken by GitHub,
    and their account as GET /user gave it with that token. repr leaves the token's values out"""

    token: UserToken
    login: UserLogin
