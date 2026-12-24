"""Where a gate keeps its records on this host: a checkout's state folder and its GitHub repo, and the
same for each gate job launchd runs here. It reads git and the jobs' plists, and imports no gate"""

import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import GITHUB_ORIGIN, RepoName
from shipmill.launchd import gate_repos, loaded, read_job
from shipmill.store.files import state_folder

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
