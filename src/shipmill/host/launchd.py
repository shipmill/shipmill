"""launchd on this Mac: the programs a gate job runs, found on PATH, and the job written, loaded, unloaded and
deleted (S-175-22). A job's PATH skips folders under the temp directory: a terminal app's shims there (cmux
puts claude in one) vanish when the app restarts"""

import os
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.launchd_job import DEFAULT_CHECK_EVERY, TOOLS, LaunchdJob, check_interval, job, label

_TEMP_ROOTS = ("/tmp/", "/private/tmp/", "/var/folders/", "/private/var/folders/")


def is_temporary(folder: str) -> bool:
    resolved = os.path.realpath(folder) + "/"
    temp = os.path.realpath(tempfile.gettempdir()) + "/"
    return resolved.startswith((temp, *_TEMP_ROOTS)) or folder.startswith(_TEMP_ROOTS)


def find_tool(name: str, path: str, skip: Callable[[str], bool] = is_temporary) -> Path:
    """The first executable `name` on `path` outside the folders `skip` rejects"""
    for folder in path.split(os.pathsep):
        candidate = Path(folder) / name
        if folder and not skip(folder) and candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    raise ShipmillError(f"{name} is not on PATH outside temporary folders; install it, then run this again")


def build(
    repo: str,
    checkout: Path,
    tool: str,
    claude_args: Sequence[str],
    home: Path,
    path: str,
    skip: Callable[[str], bool] = is_temporary,
    app_key: Path | None = None,
    claude_token: Path | None = None,
    sandbox: bool = False,
    check_minutes: int = DEFAULT_CHECK_EVERY,
    anthropic_api_key: Path | None = None,
) -> LaunchdJob:
    """`launchd_job.job` with the programs it runs found on path, outside the folders skip rejects"""
    check_interval(check_minutes)
    return job(
        repo,
        checkout,
        tool,
        [find_tool(name, path, skip) for name in TOOLS],
        claude_args,
        home,
        app_key=app_key,
        claude_token=claude_token,
        sandbox=sandbox,
        check_minutes=check_minutes,
        anthropic_api_key=anthropic_api_key,
    )


def host_run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """launchctl and sysctl, run with this process's own environment, never a read token (S-112-17)"""
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


type Run = Callable[[list[str]], subprocess.CompletedProcess[str]]
"""A command's run: `host_run`, or a test's stand-in"""


def printed(name: str) -> str | None:
    """`launchctl print` of the job in this user's GUI domain; None when it isn't loaded"""
    done = host_run(["launchctl", "print", f"gui/{os.getuid()}/{name}"])
    return done.stdout if done.returncode == 0 else None


class Launchd:
    """This user's launchd domain and the jobs' files; refused on any other system than a Mac"""

    def __init__(self, run: Run = host_run, platform: str = sys.platform) -> None:
        if platform != "darwin":
            raise ShipmillError(
                f"launchd runs on macOS; on Linux, run `{cli_command()} gate` from a systemd timer or cron"
            )
        self._run = run
        self._domain = f"gui/{os.getuid()}"

    def _launchctl(self, *args: str) -> None:
        done = self._run(["launchctl", *args])
        if done.returncode != 0:
            said = (done.stderr or done.stdout).strip()
            raise ShipmillError(f"launchctl {' '.join(args)} failed: {said}")

    def loaded(self, name: str) -> bool:
        """Whether the job is loaded, as `launchctl print` finds it"""
        return self._run(["launchctl", "print", f"{self._domain}/{name}"]).returncode == 0

    def unload(self, name: str) -> None:
        self._launchctl("bootout", f"{self._domain}/{name}")

    def load(self, plist: Path) -> None:
        self._launchctl("bootstrap", self._domain, str(plist))

    def write(self, made: LaunchdJob) -> None:
        made.plist.parent.mkdir(parents=True, exist_ok=True)
        made.log.parent.mkdir(parents=True, exist_ok=True)
        made.plist.write_bytes(made.document)

    def delete(self, plist: Path) -> bool:
        """Whether there was a plist to delete"""
        if not plist.is_file():
            return False
        plist.unlink()
        return True


def loaded(repo: str) -> bool:
    """Whether the repo's gate job is loaded; history --chart reads a gate whose job isn't as stopped
    (S-115-7)"""
    return Launchd().loaded(label(repo))
