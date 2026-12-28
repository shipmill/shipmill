"""The App as the gate and a session name it (spec 004): its identity and bot account, its installation on a
repo, its record, where its key is looked for, and the failure that names its fix (spec 048)"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_permissions import OPTIONAL_PERMISSIONS, Access, Permission, missing

# Spec 033: the key's path, which shipmill gate sets on every session it starts. A non-empty
# value makes the App available to the session; `shipmill gh` and `app-token` take the key
# from it before the default path, and a leading --app-key wins over it
APP_KEY = "SHIPMILL_APP_KEY"


def default_key(app_id: int, home: Path) -> Path:
    """Where the key lives when `--app-key` doesn't say"""
    return home / ".config" / "shipmill" / f"app-{app_id}.pem"


def session_key(app_id: int, environ: Mapping[str, str], home: Path) -> Path:
    """The key a session uses without --app-key: a non-empty SHIPMILL_APP_KEY, else the
    default path (spec 033)"""
    named = environ.get(APP_KEY, "")
    return Path(named).expanduser() if named else default_key(app_id, home)


class AuthFailure(ShipmillError):
    """A failure of the identity a gated session writes as, one row of spec 048's GITHUB_AUTH
    table: problem names what failed, fix what to run; the message is the one the error read
    before spec 048, so a caller that prints it is unchanged"""

    def __init__(self, problem: str, fix: str, message: str | None = None) -> None:
        super().__init__(problem if message is None else message)
        self.problem = problem
        self.fix = fix


class KeyRefused(AuthFailure):
    """The App's private key is missing, or readable by group or others"""


class NotInstalled(AuthFailure):
    """The App has no installation on the repo, or its installation is suspended; the message
    is spec 004's, S-004-5"""


class Lacks(AuthFailure):
    """The App's installation on the repo lacks a permission the table asks for"""


@dataclass(frozen=True, slots=True)
class Installation:
    """The App as GitHub knows it, installed on the gate's repo"""

    slug: str
    id: int
    permissions: Mapping[str, Access]
    page: str | None = None  # the installation's settings page, GitHub's html_url

    @property
    def bot(self) -> str:
        return f"{self.slug}[bot]"

    @property
    def settings(self) -> str:
        """Where the owner accepts the App's permissions on this installation"""
        return self.page or f"https://github.com/settings/installations/{self.id}"

    def grants(self, table: tuple[Permission, ...]) -> tuple[Permission, ...]:
        """The table's permissions this installation grants"""
        lacking = missing(self.permissions, table)
        return tuple(p for p in table if p not in lacking)

    def notices(self, repo: str, optional: tuple[Permission, ...] = OPTIONAL_PERMISSIONS) -> tuple[str, ...]:
        """D-77: one warning per optional permission the installation lacks, naming it, what it
        serves, and that the owner accepts it on the installation's page"""
        return tuple(
            f"app {self.slug} on {repo} lacks the optional permission {p.named()} ({p.serves}); sessions"
            f" start without it; fix: add {p.named()} to the App's permissions if it doesn't ask for it yet,"
            f" then the owner accepts it on the App's installation page {self.settings}"
            for p in missing(self.permissions, optional)
        )


NOREPLY = "users.noreply.github.com"


@dataclass(frozen=True, slots=True)
class Identity:
    """Who a gated session writes as: the App's bot account, and the key its helpers mint with"""

    app_id: int
    slug: str
    bot_id: int  # the bot account's user id, not the App's id
    key: Path

    @property
    def login(self) -> str:
        return f"{self.slug}[bot]"

    @property
    def email(self) -> str:
        """The bot's noreply address, which GitHub links its commits to"""
        return f"{self.bot_id}+{self.login}@{NOREPLY}"


@dataclass(frozen=True, slots=True)
class AppRecord:
    """The App as `GET /app` gives it: its slug and the account that owns it (spec 060)"""

    slug: str
    owner: str
    organization: bool  # owned by an organization, not a user

    @property
    def permissions_page(self) -> str:
        """Where the owner sets the App's permissions"""
        if self.organization:
            return f"https://github.com/organizations/{self.owner}/settings/apps/{self.slug}/permissions"
        return f"https://github.com/settings/apps/{self.slug}/permissions"


@dataclass(frozen=True, slots=True)
class TrustRead:
    """D-223: what `GET /repos/<repo>/collaborators/<login>/permission` answered the gate's read
    token for login, a person with write access, such as the host's gh login"""

    login: str
    status: int
