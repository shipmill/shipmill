"""#3799: git's network commands end after a limit (docs/retry-policy.md). Each test runs real git against a
bare origin whose upload-pack or receive-pack is a script that hangs, or an HTTP server that never answers"""

import os
import socket
import stat
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.forge import gh_call
from shipmill.host.git import Git

SHORT = {"fetch": 1.0, "ls-remote": 1.0, "push": 3.0}


def git_(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def checkout(tmp_path: Path) -> Path:
    """A checkout with one commit on main, its origin a bare repo beside it"""
    git_("init", "-q", "--bare", "-b", "main", "origin.git", cwd=tmp_path)
    git_("clone", "-q", "origin.git", "work", cwd=tmp_path)
    root = tmp_path / "work"
    for key, value in (("user.name", "t"), ("user.email", "t@t")):
        git_("config", key, value, cwd=root)
    git_("commit", "-q", "--allow-empty", "-m", "one", cwd=root)
    git_("push", "-q", "origin", "HEAD:refs/heads/main", cwd=root)
    return root


def served_by(tmp_path: Path, root: Path, service: str, body: str) -> None:
    """Make origin's upload-pack or receive-pack a script: it notes its pid and its call, then runs body"""
    script = tmp_path / f"{service}.sh"
    script.write_text(f"#!/bin/sh\necho $$ >> '{tmp_path}/pids'\n{body}\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    git_("config", f"remote.origin.{service.replace('-', '')}", str(script), cwd=root)


def pids(tmp_path: Path) -> list[int]:
    return [int(line) for line in (tmp_path / "pids").read_text(encoding="utf-8").split()]


def running(pid: int) -> bool:
    found = subprocess.run(["ps", "-p", str(pid), "-o", "stat="], capture_output=True, text=True, check=False)
    return found.stdout.strip() not in ("", "Z", "Z+")


def none_left(tmp_path: Path) -> bool:
    """Whether every process the scripts noted ended, given a moment for the system to reap them"""
    until = time.monotonic() + 5
    while any(running(pid) for pid in pids(tmp_path)):
        if time.monotonic() > until:
            return False
        time.sleep(0.05)
    return True


HANG = "sleep 60 &\necho $! >> '{0}/pids'\nwait"


@pytest.mark.parametrize("deaf", [False, True])
def test_3799_a_fetch_that_never_answers_ends_with_an_error_and_leaves_no_process(tmp_path: Path, deaf: bool) -> None:
    """deaf: the hanging child ignores SIGTERM, so only SIGKILL ends it"""
    root = checkout(tmp_path)
    trap = "trap '' TERM\n" if deaf else ""
    served_by(tmp_path, root, "upload-pack", trap + HANG.format(tmp_path))
    slept: list[float] = []
    git = Git(root, sleep=slept.append, limits=SHORT, grace=0.5)
    with pytest.raises(ShipmillError) as e:
        git.fetch("+refs/heads/main:refs/remotes/origin/main")
    assert "git fetch -q --tags origin" in str(e.value) and "run again after 5 s" in str(e.value)
    assert "git fetch gave no answer in 1 s and was stopped: operation timed out" in str(e.value)
    assert slept == [5.0]  # a transient network failure: once more, then the error
    assert len(pids(tmp_path)) == 4 and none_left(tmp_path)
    assert not list((root / ".git").rglob("*.lock"))


def test_3799_a_read_that_hangs_once_goes_through_on_its_second_run(tmp_path: Path) -> None:
    root = checkout(tmp_path)
    once = f"if [ ! -e '{tmp_path}/hung' ]; then touch '{tmp_path}/hung'; exec sleep 60; fi\n"
    served_by(tmp_path, root, "upload-pack", once + 'exec git upload-pack "$@"')
    git = Git(root, sleep=lambda _: None, limits={**SHORT, "ls-remote": 2.0}, grace=0.5)
    assert git.remote_branch("main") == git.sha("HEAD")
    assert none_left(tmp_path)


def test_3799_a_push_that_hangs_after_it_landed_reads_unsure_and_runs_once(tmp_path: Path) -> None:
    root = checkout(tmp_path)
    served_by(tmp_path, root, "receive-pack", 'git receive-pack "$@"\nexec sleep 60')
    git = Git(root, sleep=lambda _: None, limits=SHORT, grace=0.5)
    error = git.push("HEAD:refs/heads/new")
    assert "git push gave no answer in 3 s and was stopped" in error
    assert "the push may have landed" in error
    assert len(pids(tmp_path)) == 1 and none_left(tmp_path)
    assert git.remote_branch("new") == git.sha("HEAD")


def test_3799_a_push_origin_refused_is_not_called_unsure(tmp_path: Path) -> None:
    root = checkout(tmp_path)
    hook = tmp_path / "origin.git" / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho closed >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    error = Git(root).push("HEAD:refs/heads/new")
    assert "closed" in error and "may have landed" not in error


def test_3799_a_local_command_has_no_limit(tmp_path: Path) -> None:
    root = checkout(tmp_path)
    hook = root / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nsleep 1.5\n", encoding="utf-8")
    hook.chmod(0o755)
    git = Git(root, limits=dict.fromkeys(SHORT, 0.1))
    git.run("commit", "-q", "--allow-empty", "-m", "two")
    assert git.run("log", "-1", "--format=%s").strip() == "two"


@pytest.fixture
def silent() -> Iterator[str]:
    """The URL of a server that takes a connection and never answers it"""
    with socket.create_server(("127.0.0.1", 0)) as server:
        yield f"http://127.0.0.1:{server.getsockname()[1]}/o/r.git"


def test_3799_a_stalled_http_transfer_ends_by_gits_low_speed_limit(tmp_path: Path, silent: str) -> None:
    """Long before the whole command's limit, as a transient failure; a setting of the environment is kept"""
    root = checkout(tmp_path)
    git_("remote", "set-url", "origin", silent, cwd=root)
    slept: list[float] = []
    git = Git(root, sleep=slept.append)
    git.env = {"GIT_HTTP_LOW_SPEED_LIMIT": "1", "GIT_HTTP_LOW_SPEED_TIME": "1"}
    with pytest.raises(ShipmillError, match=r"git ls-remote .*run again after 5 s: .*Operation too slow"):
        git.remote_branch("main")
    assert slept == [5.0]


def test_3799_the_low_speed_limit_is_set_for_reads_and_never_for_a_push(tmp_path: Path) -> None:
    root = checkout(tmp_path)
    for service, pack in (("upload-pack", "upload-pack"), ("receive-pack", "receive-pack")):
        said = f"echo \"$GIT_HTTP_LOW_SPEED_LIMIT $GIT_HTTP_LOW_SPEED_TIME\" > '{tmp_path}/{pack}.env'\n"
        served_by(tmp_path, root, service, f'{said}exec git {pack} "$@"')
    git = Git(root)
    git.env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_HTTP_LOW")}
    git.fetch("+refs/heads/main:refs/remotes/origin/main")
    assert git.push("HEAD:refs/heads/new") == ""
    assert (tmp_path / "upload-pack.env").read_text(encoding="utf-8") == "1 300\n"
    assert (tmp_path / "receive-pack.env").read_text(encoding="utf-8").strip() == ""


def test_3799_the_watchs_own_git_reads_end_too(tmp_path: Path) -> None:
    """state_watch runs `git fetch` and `git ls-remote` through gh_call, not through Git"""
    root = checkout(tmp_path)
    served_by(tmp_path, root, "upload-pack", HANG.format(tmp_path))
    done = gh_call.run(["git", "ls-remote", "--heads", "origin"], root, timeout=1.0)
    assert done.returncode != 0 and "git ls-remote gave no answer in 1 s and was stopped" in done.stderr
    assert none_left(tmp_path)
