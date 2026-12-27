"""Spec 048, The GitHub preflight: a launch first asks whether the identity a session writes
with reaches the repo, and a failing App check reads GITHUB_AUTH with its fix. Never GitHub:
a fake API answers the App's calls and a fake runner answers `gh api repos/<repo>`"""

import datetime as dt
import json
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.domain.gate.app_identity import AuthFailure, Identity
from shipmill.forge.app_api import Answer
from shipmill.forge.app_installation import app_check, install_fix
from shipmill.forge.auth_preflight import GH_MISSING_FIX, HOST_FIX, GitHubAuth, app_reach, host_reach

from .test_app import APP_ID, BOT, BOT_ID, GRANTED, REPO, FakeApi, FakeSigner, key_file
from .test_gate import NOW

ACCESS = "/app/installations/77/access_tokens"
SECRET = "ghs_not-a-real-token"
REPO_PATH = f"/repos/{REPO}"


def minted() -> Answer:
    expires = (NOW + dt.timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    return Answer(201, json.dumps({"token": SECRET, "expires_at": expires, "repositories": [{"full_name": REPO}]}))


@dataclass
class ReachApi(FakeApi):
    """FakeApi that also mints the session's token and answers the repo read, each call in events"""

    events: list[str] = field(default_factory=list)
    app: Answer | None = None  # GET /app's answer instead of the App's slug
    found: Answer | None = None  # the installation's answer instead of FakeApi's
    mint: Answer = field(default_factory=minted)
    repo: Answer = field(default_factory=lambda: Answer(200, json.dumps({"full_name": REPO})))

    def get(self, path: str, token: str | None) -> Answer:
        self.events.append(f"GET {path}")
        if path == "/app" and self.app is not None:
            self.calls.append((path, token))
            return self.app
        if path == f"{REPO_PATH}/installation" and self.found is not None:
            self.calls.append((path, token))
            return self.found
        if path == REPO_PATH:
            self.calls.append((path, token))
            return self.repo
        return super().get(path, token)

    def post(self, path: str, token: str, body: Mapping[str, object]) -> Answer:
        self.events.append(f"POST {path}")
        if path != ACCESS:
            raise AssertionError(f"unexpected POST {path}")
        return self.mint


# S-048-3


def test_s048_3_gh_that_doesnt_answer_is_github_auth_with_the_login_fix(tmp_path: Path) -> None:
    def hangs(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd, 60)

    assert host_reach(REPO, tmp_path, hangs) == GitHubAuth(
        f"the host's gh login can't reach {REPO}: gh api repos/{REPO} didn't answer in 60 s", HOST_FIX
    )


def test_s048_3_a_host_login_that_cant_read_the_repo_fails_naming_its_exit(tmp_path: Path) -> None:
    def refuses(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, "", "gh: Not Found (HTTP 404)\nmore")

    said = f"the host's gh login can't read {REPO} (gh api repos/{REPO} exited 1: gh: Not Found (HTTP 404))"
    assert host_reach(REPO, tmp_path, refuses) == GitHubAuth(said, HOST_FIX)


def test_s048_3_a_host_without_gh_fails_naming_its_install(tmp_path: Path) -> None:
    def missing(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError(cmd[0])

    said = f"gh isn't on PATH, so the host's gh login can't read {REPO}"
    assert host_reach(REPO, tmp_path, missing) == GitHubAuth(said, GH_MISSING_FIX)


UNAVAILABLE_FIX = "wait for GitHub (https://www.githubstatus.com): nothing here needs repair, the next tick tries again"


RATE_LIMITED_FIX = "wait for GitHub's rate limit to reset: nothing here needs repair, the next tick tries again"
PRIMARY = Answer(403, '{"message": "API rate limit exceeded for 203.0.113.7. (But here\'s the good news: ...)"}')
SECONDARY = Answer(429, '{"message": "You have exceeded a secondary rate limit. Please wait a few minutes."}')
FORBIDDEN = Answer(403, '{"message": "Resource not accessible by integration"}')


@pytest.mark.parametrize(
    ("api", "call"),
    [
        (ReachApi(mint=PRIMARY), f"POST {ACCESS} answered 403"),
        (ReachApi(mint=SECONDARY), f"POST {ACCESS} answered 429"),
        (ReachApi(found=PRIMARY), f"GET {REPO_PATH}/installation answered 403"),
        (ReachApi(repo=PRIMARY), f"GET {REPO_PATH} answered 403"),
        (ReachApi(repo=SECONDARY), f"GET {REPO_PATH} answered 429"),
    ],
)
def test_s048_3_github_rate_limiting_the_mint_or_the_repo_read_is_a_wait_not_app_install(
    tmp_path: Path, api: ReachApi, call: str
) -> None:
    """#1034: a rate limit needs no repair here: the next tick tries again"""
    identity = Identity(APP_ID, "demo-agent", BOT_ID, key_file(tmp_path))
    found = app_reach(identity, REPO, FakeSigner(), api, clock=lambda: NOW)
    assert found == GitHubAuth(f"GitHub rate-limited the call ({call})", RATE_LIMITED_FIX)
    assert found.fix is not None and "app-install" not in found.fix


@pytest.mark.parametrize(
    ("api", "problem"),
    [
        (ReachApi(mint=FORBIDDEN), f"POST {ACCESS} for app_id {APP_ID} answered 403: {FORBIDDEN.body}"),
        (
            ReachApi(repo=FORBIDDEN),
            f"the token of {BOT} can't read {REPO} (GET {REPO_PATH} answered 403: {FORBIDDEN.body})",
        ),
    ],
)
def test_s048_3_a_403_without_a_rate_limit_keeps_the_app_install_fix(
    tmp_path: Path, api: ReachApi, problem: str
) -> None:
    identity = Identity(APP_ID, "demo-agent", BOT_ID, key_file(tmp_path))
    found = app_reach(identity, REPO, FakeSigner(), api, clock=lambda: NOW)
    assert found == GitHubAuth(problem, install_fix(REPO))


def test_s048_3_github_answering_5xx_to_the_mints_installation_lookup_is_unavailable(tmp_path: Path) -> None:
    identity = Identity(APP_ID, "demo-agent", BOT_ID, key_file(tmp_path))
    api = ReachApi(found=Answer(502, "<html>Bad Gateway</html>"))
    found = app_reach(identity, REPO, FakeSigner(), api, clock=lambda: NOW)
    assert found == GitHubAuth(f"GitHub is unavailable (GET {REPO_PATH}/installation answered 502)", UNAVAILABLE_FIX)


@pytest.mark.parametrize(
    ("api", "call"),
    [
        (ReachApi(mint=Answer(503, '{"message": "Service Unavailable"}')), f"POST {ACCESS} answered 503"),
        (ReachApi(repo=Answer(504, "<html>Gateway Timeout</html>")), f"GET {REPO_PATH} answered 504"),
        (ReachApi(repo=Answer(500, '{"message": "Server Error"}')), f"GET {REPO_PATH} answered 500"),
    ],
)
def test_s048_3_github_answering_5xx_to_the_mint_or_the_repo_read_is_an_outage(
    tmp_path: Path, api: ReachApi, call: str
) -> None:
    """#981: an outage on GitHub's side needs no repair here: the next tick tries again"""
    identity = Identity(APP_ID, "demo-agent", BOT_ID, key_file(tmp_path))
    found = app_reach(identity, REPO, FakeSigner(), api, clock=lambda: NOW)
    assert found == GitHubAuth(f"GitHub is unavailable ({call})", UNAVAILABLE_FIX) and found.outage


# S-048-4: what the gate's App check refuses, each with its problem and its fix


def refused(api: FakeApi, tmp_path: Path) -> AuthFailure:
    check = app_check(REPO, key_file(tmp_path), tmp_path, FakeSigner(), api, clock=lambda: NOW)
    with pytest.raises(AuthFailure) as raised:
        check(APP_ID)
    return raised.value


def test_s048_4_a_refused_jwt_names_the_clock_and_the_apps_key(tmp_path: Path) -> None:
    found = refused(ReachApi(app=Answer(401, '{"message": "Bad credentials"}')), tmp_path)
    assert found.problem == (
        f'GitHub refused the JWT for app_id {APP_ID} (GET /app: 401 {{"message": "Bad credentials"}})'
    )
    assert found.fix == f"set the host's clock (`sntp -sS time.apple.com`), or use App {APP_ID}'s own private key"


def test_s048_4_a_missing_or_suspended_installation_names_the_apps_install(tmp_path: Path) -> None:
    missing = refused(ReachApi(installed=False), tmp_path)
    assert (missing.problem, missing.fix) == (f"app demo-agent is not installed on {REPO}", install_fix(REPO))
    held = Answer(200, json.dumps({"id": 77, "permissions": GRANTED, "suspended_at": "2026-10-01T00:00:00Z"}))
    suspended = refused(ReachApi(found=held), tmp_path)
    assert suspended.problem == f"app demo-agent's installation on {REPO} is suspended"
    assert suspended.fix == install_fix(REPO)


# proves: S-004-5
def test_s048_4_each_missing_permission_is_named_with_its_access(tmp_path: Path) -> None:
    granted = dict(GRANTED, contents="read", checks="write")  # write covers read
    del granted["workflows"], granted["statuses"]
    found = refused(FakeApi(permissions=granted), tmp_path)
    assert found.problem == (
        f"app demo-agent on {REPO} lacks these permissions: Contents: write, Workflows: write, Commit statuses: read"
    )
