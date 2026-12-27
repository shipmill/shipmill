"""The gate's GitHub preflight (spec 048): before a launch, whether the identity a session
writes as can reach the repo.

With `[agents] app_id` set the preflight mints an installation token for the repo, with the
session's permission table, and reads `GET /repos/<repo>` with it; the token is never printed
or cached (`mint`, not `app_token`), so a dry run writes nothing. Without an App it reads
`gh api repos/<repo>` as the host's gh login. Any failure is the verdict's (spec 048: "Any
failure is GITHUB_AUTH"): one the GITHUB_AUTH table names reads its problem and fix; any other
shipmill error, such as GitHub being unreachable or an answer shipmill refuses, reads its first
line, naming the identity and the repo, with the table's last fix. A 5xx from GitHub, in the App
check, the mint, or the repo read, reads GitHub as unavailable, with waiting as its fix (#981),
and so does a 403 or 429 there whose body says a rate limit was exceeded (#1034).

#2492 (D-167): a verdict says whether it is an outage, GitHub's own failure on every repo: a 5xx,
a timeout, or GitHub unreachable. An outage pauses the gate's bucket on the host; a refusal (a
401, 403 or 404) stays the gate's own.
"""

import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import AuthFailure, Identity
from shipmill.domain.gate.app_permissions import OPTIONAL_PERMISSIONS, PERMISSIONS
from shipmill.forge.app_api import (
    Answer,
    Api,
    Clock,
    GitHubUnavailable,
    RateLimited,
    rate_limited,
    unavailable,
    utc_now,
)
from shipmill.forge.app_installation import install_fix
from shipmill.forge.app_tokens import mint
from shipmill.forge.budget import TIMED_OUT, host_budget
from shipmill.forge.call_path import call
from shipmill.forge.gh_output import GH_UNAVAILABLE
from shipmill.host.app_key import Signer

HOST_FIX = "gh auth login"


# with gh missing, logging in can't help: the gate's PATH needs it (launchd builds that PATH)
GH_MISSING_FIX = "install the GitHub CLI (https://cli.github.com), then rerun shipmill launchd"


TIMEOUT = 60  # seconds `gh api repos/<repo>` may take


UNREACHABLE = "GitHub's API is unreachable"  # how `forge.app_api.UrllibApi`'s failure to reach GitHub starts


HostRunner = Callable[[list[str], Path], subprocess.CompletedProcess[str]]  # (command, cwd) -> its result


def first_line(exc: Exception) -> str:
    lines = str(exc).strip().splitlines()
    return lines[0] if lines else type(exc).__name__


@dataclass(frozen=True, slots=True)
class GitHubAuth:
    """The preflight's verdict: problem None when the identity reaches the repo, else what
    failed, with its fix; outage when the failure is GitHub's own on every repo (#2492), which
    two verdicts that read alike don't compare by"""

    problem: str | None
    fix: str | None = None
    notices: tuple[str, ...] = ()  # D-77: warnings that start the session anyway, such as an optional permission
    outage: bool = field(default=False, compare=False)

    def __post_init__(self) -> None:
        if (self.problem is None) != (self.fix is None):
            raise ValueError("a GitHub preflight verdict has a problem and a fix, or neither")
        if self.outage and self.problem is None:
            raise ValueError("only a failed GitHub preflight is an outage")

    @classmethod
    def of(cls, failure: AuthFailure) -> GitHubAuth:
        """A failure the GITHUB_AUTH table names: its problem and fix; a 5xx is an outage"""
        return cls(failure.problem, failure.fix, outage=isinstance(failure, GitHubUnavailable))

    @classmethod
    def unnamed(cls, error: ShipmillError, who: str, repo: str, fix: str) -> GitHubAuth:
        """Any other failure: its first line, naming who couldn't reach repo, with the fix given;
        GitHub unreachable is an outage"""
        return cls(f"{who} can't reach {repo}: {first_line(error)}", fix, outage=str(error).startswith(UNREACHABLE))

    @classmethod
    def app_failed(cls, error: ShipmillError, app_id: int, repo: str) -> GitHubAuth:
        """The App's failure, the table's row when it names one, else its last row's fix"""
        if isinstance(error, AuthFailure):
            return cls.of(error)
        return cls.unnamed(error, f"the App {app_id}", repo, install_fix(repo))

    @property
    def ok(self) -> bool:
        return self.problem is None

    def reason(self) -> str:
        """A GITHUB_AUTH tick's reason, ending with the fix after "fix: " """
        return f"{self.problem}: no session starts; fix: {self.fix}"


GitHubPreflight = Callable[[Identity | None], GitHubAuth]  # the App's identity, or None for the host's login


@dataclass(frozen=True, slots=True)
class AppRead:
    """What the App's read of a repo answered, and the notices of the token it read with; the
    token itself is kept nowhere"""

    answer: Answer
    notices: tuple[str, ...]


def app_read(app_id: int, key: Path, repo: str, signer: Signer, api: Api, clock: Clock = utc_now) -> AppRead:
    """Mint the session's token for repo, then read `GET /repos/<repo>` with it; the token goes
    nowhere else, never printed or cached. A failure to mint, and the API's own failures
    (unreachable, an answer that isn't JSON), are ShipmillErrors"""
    token = mint(app_id, repo, key, clock(), signer, api, PERMISSIONS, OPTIONAL_PERMISSIONS)
    return AppRead(api.get(f"/repos/{repo}", token.value), token.notices)


def app_reach(identity: Identity, repo: str, signer: Signer, api: Api, clock: Clock = utc_now) -> GitHubAuth:
    """app_read, as the gate's preflight reads it: any failure is the verdict's. An optional
    permission the installation lacks is a notice, and the verdict stays ok (D-77)"""
    path = f"/repos/{repo}"
    try:
        read = app_read(identity.app_id, identity.key, repo, signer, api, clock)
    except ShipmillError as exc:
        return GitHubAuth.app_failed(exc, identity.app_id, repo)
    answer = read.answer
    if answer.status == 200:
        return GitHubAuth(None, notices=read.notices)
    if unavailable(answer.status):  # GitHub's own failure: no repair, the next tick tries again (#981)
        return GitHubAuth.of(GitHubUnavailable("GET", path, answer.status))
    if rate_limited(answer):  # a limit that resets: no repair, the next tick tries again (#1034)
        return GitHubAuth.of(RateLimited("GET", path, answer))
    said = f"GET {path} answered {answer.status}: {answer.body.strip()[:300]}"
    return GitHubAuth(f"the token of {identity.login} can't read {repo} ({said})", install_fix(repo))


def run_host(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return call(cmd, cwd, timeout=TIMEOUT, folder=host_budget)


def host_reach(repo: str, cwd: Path, run: HostRunner = run_host) -> GitHubAuth:
    """`gh api repos/<repo>` as the host's gh login; only its exit code and the first line of
    its stderr are ever shown"""
    cmd = ["gh", "api", f"repos/{repo}"]
    who = "the host's gh login"
    try:
        proc = run(cmd, cwd)
    except FileNotFoundError:
        return GitHubAuth(f"gh isn't on PATH, so {who} can't read {repo}", GH_MISSING_FIX)
    except OSError as exc:  # gh found but not runnable
        return GitHubAuth.unnamed(ShipmillError(f"gh can't run: {exc}"), who, repo, HOST_FIX)
    except subprocess.TimeoutExpired:  # an outage (#2492)
        timed_out = ShipmillError(f"gh api repos/{repo} didn't answer in {TIMEOUT} s")
        return replace(GitHubAuth.unnamed(timed_out, who, repo, HOST_FIX), outage=True)
    if proc.returncode == 0:
        return GitHubAuth(None)
    lines = proc.stderr.strip().splitlines()
    said = f": {lines[0][:200]}" if lines else ""
    problem = f"{who} can't read {repo} (gh api repos/{repo} exited {proc.returncode}{said})"
    # spec 155: the budget ends a run its timeout killed with TIMED_OUT, not TimeoutExpired
    killed = proc.returncode == TIMED_OUT
    outage = killed or (bool(lines) and GH_UNAVAILABLE.search(lines[0]) is not None)
    return GitHubAuth(problem, HOST_FIX, outage=outage)


def github_auth(
    repo: str, cwd: Path, signer: Signer, api: Api, run: HostRunner = run_host, clock: Clock = utc_now
) -> GitHubPreflight:
    """The preflight the gate asks on a LAUNCH: as the App when it has one (D-14: never as the
    host's login then), else as the host's gh login"""

    def ask(identity: Identity | None) -> GitHubAuth:
        return host_reach(repo, cwd, run) if identity is None else app_reach(identity, repo, signer, api, clock)

    return ask
