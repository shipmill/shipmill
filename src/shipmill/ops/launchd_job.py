"""One repo's gate job on this Mac, installed or removed (S-175-22)"""

from pathlib import Path
from typing import Protocol

from shipmill.domain.gate.launchd_job import LaunchdJob, label, plist_of


class Jobs(Protocol):
    """This user's launchd domain and the jobs' files, `host.launchd.Launchd`"""

    def loaded(self, name: str) -> bool: ...

    def unload(self, name: str) -> None: ...

    def load(self, plist: Path) -> None: ...

    def write(self, made: LaunchdJob) -> None: ...

    def delete(self, plist: Path) -> bool: ...


def install(jobs: Jobs, made: LaunchdJob) -> None:
    """Write the job and (re)load it, so it runs once now and then every interval"""
    if jobs.loaded(made.label):
        jobs.unload(made.label)
    jobs.write(made)
    jobs.load(made.plist)


def remove(jobs: Jobs, repo: str, home: Path) -> Path | None:
    """Unload and delete the repo's job; the plist's path, or None when there was none"""
    name, plist = label(repo), plist_of(repo, home)
    if jobs.loaded(name):
        jobs.unload(name)
    return plist if jobs.delete(plist) else None
