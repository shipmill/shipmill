"""Where a gate keeps its records on this host: a checkout's state folder and its GitHub repo, and the
same for each gate job launchd runs here. It reads git and the jobs' plists, and imports no gate"""

import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.credential import (
    HEADLESS_ONLY,
    HEADLESS_ONLY_FIX,
    KEY_FLAG,
    ApiKey,
    Credential,
    KeySource,
    TokenRefused,
    TokenSource,
    job_source,
)
from shipmill.domain.grammar import GITHUB_ORIGIN, RepoName
from shipmill.launchd import SANDBOX_FLAG, gate_repos, loaded, read_job
from shipmill.policy.agents import Mode
from shipmill.store.files import state_folder

type ReadCredential = Callable[[TokenSource | KeySource], Credential]
"""A credential's file read or refused, `host.claude.inspect`: `store` imports no `host`"""

type Loaded = Callable[[str], bool]
"""Whether launchd has the gate job of a repo loaded"""

job_loaded: Loaded = loaded


def origin_repo(checkout: Path) -> str | None:
    """The checkout's GitHub origin as owner/name; None without an origin, or with one elsewhere"""
    asked = ["git", "-C", str(checkout), "remote", "get-url", "origin"]
    proc = subprocess.run(asked, capture_output=True, text=True, check=False)
    found = GITHUB_ORIGIN.search(proc.stdout.strip()) if proc.returncode == 0 else None
    return None if found is None else found[1]


@dataclass(frozen=True, slots=True)
class GateJob:
    """A gate job of this host: its repo, and the checkout it runs in"""

    repo: RepoName
    checkout: Path

    @property
    def state(self) -> Path | None:
        """The gate's state folder; None when its checkout is gone or is no git checkout"""
        return state_folder(self.checkout) if self.checkout.is_dir() else None


def gate_job(repo: RepoName, home: Path) -> GateJob | None:
    """The repo's gate job on this host; None without one"""
    job = read_job(str(repo), home)
    if job is None:
        return None
    checkout = job.get("WorkingDirectory")
    if not isinstance(checkout, str):
        raise ShipmillError(f"the launchd job for {repo} has no WorkingDirectory")
    return GateJob(repo, Path(checkout))


def job_key(job: Mapping[str, object]) -> Path | None:
    """The App's key the gate's launchd job passes it (`--app-key`), None for the default key"""
    args = job.get("ProgramArguments")
    if isinstance(args, list) and "--app-key" in args[:-1]:
        return Path(str(args[args.index("--app-key") + 1]))
    return None


def app_login(
    repo: str, app_id: int | None, home: Path, platform: str, login: Callable[[int, Path], str | None]
) -> str | None:
    """#311: the App bot's login, asked with the key the gate's App check would use: on a Mac the
    one the repo's gate job passes, else the App's default key. None without `[agents] app_id`,
    when that key isn't on this host, and when the gate's job can't be read, which the gate check
    reports (S-044-4)"""
    if app_id is None:
        return None
    from shipmill.app import default_key

    key = None
    if platform == "darwin":
        try:
            key = job_key(read_job(repo, home) or {})
        except ShipmillError, OSError:
            return None
    path = key if key is not None else default_key(app_id, home)
    return login(app_id, path) if path.is_file() else None


def job_repos(home: Path) -> tuple[RepoName, ...]:
    """The repos of this host's gate jobs, in plist order"""
    return tuple(RepoName(repo) for repo in gate_repos(home))


# -- the credential a gate job's sessions read (specs 035 and 100), lifted from `gate` (spec 169, slice 20)

NEEDS_SANDBOX = "an API key file needs the sandbox: an unsandboxed session's Bash can read it"


def needs_sandbox_fix(repo: str, path: Path) -> str:
    """S-100-21: the reinstall that gives a key gate's job the sandbox"""
    return f"reinstall the job with shipmill launchd {repo} {SANDBOX_FLAG} {KEY_FLAG} {path}"


def unsandboxed(source: KeySource, repo: str) -> Credential:
    """Spec 100 (S-100-21, D-144): the key file of a gate run without --sandbox, refused before
    it is looked at: an unsandboxed session's Bash allowlist (git diff --no-index, gh
    --body-file, uv run python) can read any file its user can, so only the sandbox's denyRead
    keeps the key from it. The tick then starts no session and stops none, as for any refused
    key file"""
    return Credential(source, None, TokenRefused(source.path, NEEDS_SANDBOX, needs_sandbox_fix(repo, source.path)))


def job_credential(args: Sequence[str] | None, home: Path, repo: str, read: ReadCredential) -> Credential:
    """The credential the gate's launchd job reads, as status and doctor show it: its key file
    refused unopened when the job doesn't pass --sandbox (S-100-23), else read's answer,
    `host.claude.inspect`'s, for the source the job's arguments name"""
    return gate_credential(job_source(args, home), args is not None and SANDBOX_FLAG in args, repo, read)


def gate_credential(source: TokenSource | KeySource, sandboxed: bool, repo: str, read: ReadCredential) -> Credential:
    """The credential a gate reads: a key file without --sandbox refused before it is looked at (S-100-21,
    D-144), else read's answer"""
    if isinstance(source, KeySource) and not sandboxed:
        return unsandboxed(source, repo)
    return read(source)


def for_mode(found: Credential, mode: Mode) -> Credential:
    """S-100-8 as status and doctor read it: a key file the gate reads, on a gate whose [agents]
    mode is interactive, is refused with the reason and fix headless_only gives the tick"""
    if isinstance(found.token, ApiKey) and mode is Mode.INTERACTIVE:
        return Credential(found.source, None, TokenRefused(found.source.path, HEADLESS_ONLY, HEADLESS_ONLY_FIX))
    return found
