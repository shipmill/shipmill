"""An App's installations as GitHub lists them, and the wait for a person's click (specs 007, 082). GitHub has
no API to install an App, and adding a repo to an installation refuses the gh login's token, so shipmill
never makes the click: it opens the App's Install App page, says per account which button and which repos,
and reads with the App's JWT until each repo is covered"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_coverage import Guided, Installed, steps
from shipmill.domain.gate.app_identity import Lacks, NotInstalled
from shipmill.forge.app_api import (
    Api,
    Clock,
    GitHubUnavailable,
    RateLimited,
    get_json,
    get_pages,
    jwt,
    rate_limited,
    unavailable,
    utc_now,
)
from shipmill.forge.app_tokens import MintRefused
from shipmill.forge.auth_preflight import app_read
from shipmill.host.app_key import Signer, check_key

POLL_SECONDS = 5
WAIT_SECONDS = 600


def app_page(api: Api, token: str) -> tuple[str, str]:
    """S-007-4: the App's slug and its Install App page, which lists every account with an
    Install or Configure button"""
    data = get_json(api, "/app", token)
    slug, owner = data.get("slug"), data.get("owner") or {}
    login = owner.get("login")
    if not isinstance(slug, str) or not slug or not isinstance(login, str):
        raise ShipmillError("GET /app gave no slug or owner")
    if owner.get("type") == "Organization":
        return slug, f"https://github.com/organizations/{login}/settings/apps/{slug}/installations"
    return slug, f"https://github.com/settings/apps/{slug}/installations"


def installations(api: Api, token: str) -> dict[str, Installed]:
    """The App's installations by account login, lowercased"""
    found: dict[str, Installed] = {}
    for item in get_pages(api, "/app/installations", token):
        account = item.get("account") or {}
        login, number = account.get("login"), item.get("id")
        if isinstance(login, str) and isinstance(number, int):
            selected = item.get("repository_selection") == "selected"
            found[login.lower()] = Installed(number, login, account.get("type") == "Organization", selected)
    return found


def covered(api: Api, token: str, repo: str) -> bool:
    """S-007-3: whether the App's installation covers the repo"""
    path = f"/repos/{repo}/installation"
    answer = api.get(path, token)
    if answer.status not in (200, 404):
        raise ShipmillError(f"can't tell whether the App covers {repo}: GET {path} answered {answer.status}")
    return answer.status == 200


@dataclass(frozen=True, slots=True)
class Checked:
    """S-082-8: whether the App's token, minted for the repo, reads it"""

    app_id: int
    slug: str
    repo: str
    page: str  # the App's installation settings page, its Install App page
    problem: str | None  # None when the read answered 200

    @property
    def reads(self) -> bool:
        return self.problem is None

    def line(self) -> str:
        bot = f"App {self.app_id} ({self.slug}[bot])"
        if self.problem is None:
            return f"{bot} can read {self.repo}"
        return (
            f"{bot} can't read {self.repo}: {self.problem}; install it on {self.repo} at {self.page},"
            f" then run `{cli_command()} app-install {self.repo}`"
        )


def check(
    app_id: int,
    key: Path,
    repo: str,
    api: Api,
    signer: Signer,
    clock: Clock = utc_now,
) -> Checked:
    """S-082-8: mint the token the gate's preflight mints for the repo and read `GET /repos/<repo>`
    with it (app_read, spec 048); the token goes nowhere else. The App not installed on the repo,
    its installation lacking a permission, a refused mint, and a read answering other than 200
    are the Checked's problem; a missing or open key, a refused JWT, and GitHub out of reach or
    rate-limiting raise, naming their fix"""
    token = jwt(app_id, check_key(key), clock(), signer)
    slug, page = app_page(api, token)
    try:
        read = app_read(app_id, key, repo, signer, api, clock)
    except (NotInstalled, Lacks, MintRefused) as exc:
        return Checked(app_id, slug, repo, page, exc.problem)
    answer = read.answer
    if answer.status == 200:
        return Checked(app_id, slug, repo, page, None)
    path = f"/repos/{repo}"
    if unavailable(answer.status):
        raise GitHubUnavailable("GET", path, answer.status)
    if rate_limited(answer):
        raise RateLimited("GET", path, answer)
    return Checked(app_id, slug, repo, page, f"GET {path} answered {answer.status}")


def guide(
    app_id: int,
    key: Path,
    repos: Sequence[str],
    api: Api,
    signer: Signer,
    say: Callable[[str], None],
    browse: Callable[[str], object],
    clock: Clock = utc_now,
    sleep: Callable[[float], None] = time.sleep,
    seconds: float = WAIT_SECONDS,
) -> Guided:
    """S-007-3 to S-007-6: find what is covered; for the rest, open the App's Install App
    page once, say what each account needs, and wait until each is covered or the time runs
    out. Nothing is installed or added for the maintainer"""
    token = jwt(app_id, key, clock(), signer)
    slug, page = app_page(api, token)
    already = tuple(r for r in repos if covered(api, token, r))
    missing = [r for r in repos if r not in already]
    if not missing:
        return Guided(slug, page, (), already, already)
    planned = steps(missing, installations(api, token))
    say(f"{slug} doesn't cover {', '.join(missing)} yet; GitHub needs your click. Open {page}")
    for step in planned:
        say(step.line())
    browse(page)
    start = clock()
    found: list[str] = []
    while True:
        token = jwt(app_id, key, clock(), signer)
        for repo in missing:
            if repo not in found and covered(api, token, repo):
                found.append(repo)
                say(f"installed on {repo}")
        if len(found) == len(missing) or (clock() - start).total_seconds() >= seconds:
            done = already + tuple(r for r in missing if r in found)
            return Guided(slug, page, tuple(planned), already, done)
        sleep(POLL_SECONDS)
