"""#2491: the tick's network git reads (`git fetch`, `git ls-remote`) follow docs/retry-policy.md's
read rule: a transient network failure runs once more after 5 s, anything else fails at once.
Each test runs real git against a bare origin whose upload-pack is a script that fails the
first `fails` calls with the stderr a network or auth failure gives, then serves as git does"""

import datetime as dt
import stat
import subprocess
from collections.abc import Mapping
from pathlib import Path

import pytest

from shipmill.commands.gate import to_stderr
from shipmill.domain.errors import ShipmillError
from shipmill.host.gate_checkout import GitCheckout
from shipmill.host.git import Git, state_dir
from shipmill.ops.checkout import refresh

RESET = "fatal: unable to access 'https://github.com/o/r.git/': Connection reset by peer"
AUTH = "remote: Invalid username or password.\nfatal: Authentication failed for 'https://github.com/o/r.git/'"
GONE = "fatal: couldn't find remote ref refs/heads/gone"


def git_(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def flaky(tmp_path: Path, fails: int, stderr: str) -> Path:
    """An upload-pack that fails its first `fails` calls with stderr, then runs git's; the
    calls it took are counted in the file it returns"""
    counter = tmp_path / "calls"
    script = tmp_path / "upload-pack.sh"
    script.write_text(
        "#!/bin/sh\n"
        f"count=$(cat '{counter}' 2>/dev/null || echo 0)\n"
        f"echo $((count + 1)) > '{counter}'\n"
        f'if [ "$count" -lt {fails} ]; then\n'
        f"  printf '%s\\n' '{stderr.replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}' >&2\n"
        "  exit 128\n"
        "fi\n"
        'exec git upload-pack "$@"\n',
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def checkout(tmp_path: Path) -> tuple[Path, Path]:
    """A detached gate checkout one commit behind origin's main, and the clone that pushed it"""
    origin = tmp_path / "origin.git"
    git_("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp_path)
    pusher = tmp_path / "pusher"
    git_("clone", "-q", str(origin), str(pusher), cwd=tmp_path)
    for k, v in (("user.name", "t"), ("user.email", "t@t")):
        git_("config", k, v, cwd=pusher)
    git_("commit", "-q", "--allow-empty", "-m", "one", cwd=pusher)
    git_("push", "-q", "origin", "main", cwd=pusher)
    root = tmp_path / "gate"
    git_("clone", "-q", str(origin), str(root), cwd=tmp_path)
    git_("checkout", "-q", "--detach", cwd=root)
    git_("commit", "-q", "--allow-empty", "-m", "two", cwd=pusher)
    git_("push", "-q", "origin", "main", cwd=pusher)
    return root, pusher


def calls(tmp_path: Path) -> int:
    return int((tmp_path / "calls").read_text(encoding="utf-8"))


def test_2491_a_fetch_whose_connection_reset_runs_again_after_5_s(tmp_path: Path) -> None:
    root, pusher = checkout(tmp_path)
    git_("config", "remote.origin.uploadpack", str(flaky(tmp_path, 1, RESET)), cwd=root)
    slept: list[float] = []
    Git(root, sleep=slept.append).track("main")
    assert slept == [5.0] and calls(tmp_path) == 2
    assert git_("rev-parse", "origin/main", cwd=root) == git_("rev-parse", "HEAD", cwd=pusher)


def test_2491_the_tick_goes_on_past_one_reset_connection(tmp_path: Path) -> None:
    """The refresh, the tick's first network read: one reset connection and it still moves"""
    root, pusher = checkout(tmp_path)
    git_("config", "remote.origin.uploadpack", str(flaky(tmp_path, 1, RESET)), cwd=root)
    slept: list[float] = []
    git = Git(root, sleep=slept.append)
    refresh(GitCheckout(git), lambda: dt.datetime.now(dt.UTC), to_stderr)
    assert slept == [5.0]
    assert git.run("rev-parse", "HEAD") == git_("rev-parse", "HEAD", cwd=pusher)


def test_2491_a_fetch_that_keeps_failing_ends_the_tick_naming_the_failure(tmp_path: Path) -> None:
    """Two failures, one wait: the ReleaseError that ends the tick ERROR names git's error and the rerun"""
    root, _ = checkout(tmp_path)
    git_("config", "remote.origin.uploadpack", str(flaky(tmp_path, 99, RESET)), cwd=root)
    slept: list[float] = []
    with pytest.raises(ShipmillError, match=r"git ls-remote .*failed, run again after 5 s: .*Connection reset by peer"):
        refresh(GitCheckout(Git(root, sleep=slept.append)), lambda: dt.datetime.now(dt.UTC), to_stderr)
    assert slept == [5.0] and calls(tmp_path) == 2


def test_a_checkout_with_tracked_changes_is_refused_until_they_go(tmp_path: Path) -> None:
    root, pusher = checkout(tmp_path)
    git = Git(root)
    before = git.run("rev-parse", "HEAD")
    (root / "by-hand.txt").write_text("x", encoding="utf-8")
    git.run("add", "by-hand.txt")
    for _ in range(2):
        with pytest.raises(ShipmillError, match=r"has tracked changes \(by-hand.txt\): commit them"):
            refresh(GitCheckout(git), lambda: dt.datetime.now(dt.UTC), to_stderr)
    assert git.run("rev-parse", "HEAD") == before
    git.run("rm", "-q", "-f", "by-hand.txt")
    refresh(GitCheckout(git), lambda: dt.datetime.now(dt.UTC), to_stderr)
    assert git.run("rev-parse", "HEAD") == git_("rev-parse", "HEAD", cwd=pusher)


@pytest.mark.parametrize(("stderr", "named"), [(AUTH, "Authentication failed"), (GONE, "couldn't find remote ref")])
def test_2491_an_auth_failure_or_a_missing_ref_is_not_run_again(tmp_path: Path, stderr: str, named: str) -> None:
    root, _ = checkout(tmp_path)
    git_("config", "remote.origin.uploadpack", str(flaky(tmp_path, 99, stderr)), cwd=root)
    slept: list[float] = []
    with pytest.raises(ShipmillError, match=named) as e:
        Git(root, sleep=slept.append).track("main")
    assert slept == [] and calls(tmp_path) == 1
    assert "run again" not in str(e.value)


def test_2491_a_reset_beside_an_auth_failure_is_not_run_again(tmp_path: Path) -> None:
    """An auth failure is never transient, whatever else git printed with it"""
    root, _ = checkout(tmp_path)
    both = f"{AUTH}\nfatal: the remote end hung up unexpectedly"
    git_("config", "remote.origin.uploadpack", str(flaky(tmp_path, 99, both)), cwd=root)
    slept: list[float] = []
    with pytest.raises(ShipmillError, match="Authentication failed"):
        Git(root, sleep=slept.append).fetch("+refs/heads/main:refs/remotes/origin/main")
    assert slept == [] and calls(tmp_path) == 1


def test_2491_a_push_never_takes_the_read_path(tmp_path: Path) -> None:
    """A write may have landed: the read path refuses anything but fetch and ls-remote"""
    root, _ = checkout(tmp_path)
    with pytest.raises(ValueError, match="git push is not a network read"):
        Git(root, sleep=lambda _: None).read("push", "-q", "origin", "HEAD:refs/heads/x")


class Counting(Git):
    """A git that logs every command it runs, as its argument list"""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.ran: list[tuple[str, ...]] = []

    def _proc(
        self, args: tuple[str, ...], stdin: bytes | None = None, extra: Mapping[str, str] | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        self.ran.append(args)
        return super()._proc(args, stdin, extra)


def test_2512_the_state_folder_reads_gits_common_dir_once_per_instance(tmp_path: Path) -> None:
    """One gate tick asks for its state folder hundreds of times"""
    git_("init", "-q", str(tmp_path / "checkout"), cwd=tmp_path)
    git = Counting(tmp_path / "checkout")
    assert [state_dir(git) for _ in range(3)] == [tmp_path / "checkout" / ".git" / "shipmill"] * 3
    assert git.ran == [("rev-parse", "--git-common-dir")]
