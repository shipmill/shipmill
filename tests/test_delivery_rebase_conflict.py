"""#2344, D-150: where app-writes is on, the delivery hook refuses `git rebase --continue` while
a rebase stopped with a change the session hasn't committed, such as a resolved conflict, so the
resolution is committed with the session's own Shipmill-Session trailer and the session reads as
a writer of the head it pushes (D-132); a rebase that stopped on nothing passes"""

import io
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from .test_delivery_hooks import APP, APP_KEY, DELIVERY, fixture, key_home, leaks_pass, refused

SESSION = "00000000-0000-4000-8000-000000000000"  # bash-read.json's session_id
TRAILER = f'--trailer "Shipmill-Session: {SESSION}"'
COMMIT = f"git commit -C REBASE_HEAD {TRAILER}"
AUTHOR = "AAA-1"  # the session that wrote the rebased commit
NO_SESSION = "Rule: the hook input names no session"


def git(*args: str, cwd: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    who = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.editor=true")
    return subprocess.run(["git", *who, *args], cwd=cwd, check=check, capture_output=True, text=True)


def history(root: Path, config: str = APP) -> Path:
    """A repo whose topic branch conflicts with main on f; topic is checked out"""
    root.mkdir(parents=True)
    git("init", "-q", "-b", "main", cwd=root)
    (root / ".github").mkdir()
    (root / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    (root / "f").write_text("base\n", encoding="utf-8")
    git("add", "-A", cwd=root)
    git("commit", "-q", "-m", "base", cwd=root)
    git("switch", "-q", "-c", "topic", cwd=root)
    (root / "f").write_text("topic\n", encoding="utf-8")
    git("commit", "-q", "-am", f"Change f\n\nShipmill-Session: {AUTHOR}", cwd=root)
    (root / "g").write_text("g\n", encoding="utf-8")
    git("add", "g", cwd=root)
    git("commit", "-q", "-m", f"Add g\n\nShipmill-Session: {AUTHOR}", cwd=root)
    git("switch", "-q", "main", cwd=root)
    (root / "f").write_text("main\n", encoding="utf-8")
    git("commit", "-q", "-am", "Change f on main", cwd=root)
    git("switch", "-q", "topic", cwd=root)
    return root


def stopped(where: Path, *options: str) -> Path:
    """where's rebase of topic onto main, stopped on f's conflict"""
    result = git("rebase", *options, "main", cwd=where, check=False)
    assert result.returncode == 1 and "CONFLICT" in result.stdout, result.stdout + result.stderr
    return where


def resolve(where: Path) -> None:
    (where / "f").write_text("resolved\n", encoding="utf-8")
    git("add", "f", cwd=where)


@pytest.fixture
def keyed(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """The hook's environment where the App is available: its key file under HOME"""
    return {"HOME": str(key_home(tmp_path_factory.mktemp("home")))}


def bash(command: str, cwd: Path, env: dict[str, str], **given: object) -> subprocess.CompletedProcess[str]:
    """The pre hook on command in cwd; given replaces keys of the input, a None value drops it"""
    data: dict[str, Any] = fixture("bash-read.json", cwd, command)
    for key, value in given.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    stderr = io.StringIO()
    code = DELIVERY.main(["pre"], io.StringIO(json.dumps(data)), stderr, env=env, timed=leaks_pass)
    return subprocess.CompletedProcess(["delivery.py", "pre"], code, "", stderr.getvalue())


def allowed(result: subprocess.CompletedProcess[str]) -> None:
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def instead(result: subprocess.CompletedProcess[str]) -> str:
    return result.stderr.splitlines()[2].removeprefix("Instead: ")


def sessions(where: Path) -> list[str]:
    """Each commit of topic past main: its subject and the sessions its trailers name"""
    fmt = "%s|%(trailers:key=Shipmill-Session,valueonly,separator=%x2C)"
    return git("log", f"--format={fmt}", "main..topic", cwd=where).stdout.splitlines()


def test_2344_continue_with_a_resolved_uncommitted_conflict_is_refused(tmp_path: Path, keyed: dict[str, str]) -> None:
    repo = stopped(history(tmp_path / "app"))
    resolve(repo)
    result = bash("git rebase --continue", repo, keyed)
    refused(result, "session-trailer", "D-150")
    assert result.stderr.splitlines()[0] == "shipmill hook session-trailer: git rebase --continue"
    assert instead(result) == f"{COMMIT}, then git rebase --continue"


def test_2344_continue_with_the_conflict_still_unresolved_is_refused(tmp_path: Path, keyed: dict[str, str]) -> None:
    repo = stopped(history(tmp_path / "app"))
    refused(bash("git rebase --continue", repo, keyed), "session-trailer", "D-150")


def test_2344_committed_with_the_trailer_continue_passes_and_the_commit_names_the_session(
    tmp_path: Path, keyed: dict[str, str]
) -> None:
    """The command the refusal names: git keeps the commit's message and author, and --continue
    goes on to the next commit"""
    repo = stopped(history(tmp_path / "app"))
    resolve(repo)
    allowed(bash(COMMIT, repo, keyed))  # the session-trailer rule passes it
    git("commit", "-C", "REBASE_HEAD", "--trailer", f"Shipmill-Session: {SESSION}", cwd=repo)
    allowed(bash("git rebase --continue", repo, keyed))
    git("rebase", "--continue", cwd=repo)
    assert sessions(repo) == [f"Add g|{AUTHOR}", f"Change f|{AUTHOR},{SESSION}"]


def test_2344_the_apply_backend_resumes_with_skip(tmp_path: Path, keyed: dict[str, str]) -> None:
    """git am's --continue finds nothing to apply once the resolution is committed: --skip goes on"""
    repo = stopped(history(tmp_path / "app"), "--apply")
    resolve(repo)
    result = bash("git rebase --continue", repo, keyed)
    refused(result, "session-trailer", "D-150")
    assert instead(result) == f"{COMMIT}, then git rebase --skip"
    git("commit", "-C", "REBASE_HEAD", "--trailer", f"Shipmill-Session: {SESSION}", cwd=repo)
    allowed(bash("git rebase --continue", repo, keyed))
    allowed(bash("git rebase --skip", repo, keyed))
    git("rebase", "--skip", cwd=repo)
    assert sessions(repo) == [f"Add g|{AUTHOR}", f"Change f|{AUTHOR},{SESSION}"]


@pytest.mark.parametrize("command", ["git rebase --abort", "git rebase --skip", "git rebase --quit", "git status"])
def test_2344_abort_skip_and_other_commands_pass_while_a_rebase_stopped(
    tmp_path: Path, keyed: dict[str, str], command: str
) -> None:
    repo = stopped(history(tmp_path / "app"))
    resolve(repo)
    allowed(bash(command, repo, keyed))


def test_2344_a_rebase_with_no_conflict_passes(tmp_path: Path, keyed: dict[str, str]) -> None:
    repo = history(tmp_path / "app")
    allowed(bash("git rebase --continue", repo, keyed))  # no rebase in progress
    git("rebase", "--exec", "false", "HEAD~1", cwd=repo, check=False)  # stopped on a failed exec, nothing staged
    assert (repo / ".git" / "rebase-merge").is_dir()
    allowed(bash("git rebase --continue", repo, keyed))


@pytest.mark.parametrize(
    ("form", "expected"),
    [
        ("git -C {repo} rebase --continue", "git -C {repo} commit -C REBASE_HEAD {trailer}, then {form}"),
        ("cd {repo} && git rebase --continue", "git commit -C REBASE_HEAD {trailer}, then git rebase --continue"),
        (
            "git -C {repo} -c core.editor=true rebase --continue",
            "git -C {repo} -c core.editor=true commit -C REBASE_HEAD {trailer}, then {form}",
        ),
        (
            "GIT_EDITOR=true git -C {repo} rebase --continue",
            "GIT_EDITOR=true git -C {repo} commit -C REBASE_HEAD {trailer}, then {form}",
        ),
    ],
)
def test_2344_the_rule_reads_git_c_and_cd_forms(
    tmp_path: Path, keyed: dict[str, str], form: str, expected: str
) -> None:
    repo = stopped(history(tmp_path / "app"))
    resolve(repo)
    command = form.format(repo=repo)
    result = bash(command, tmp_path, keyed)
    refused(result, "session-trailer", "D-150")
    assert instead(result) == expected.format(repo=repo, trailer=TRAILER, form=command)


def test_2344_a_linked_worktree_whose_git_is_a_file_is_read(tmp_path: Path, keyed: dict[str, str]) -> None:
    repo = history(tmp_path / "app")
    git("switch", "-q", "main", cwd=repo)
    linked = tmp_path / "linked"
    git("worktree", "add", "-q", str(linked), "topic", cwd=repo)
    assert (linked / ".git").is_file()
    stopped(linked)
    resolve(linked)
    refused(bash("git rebase --continue", linked, keyed), "session-trailer", "D-150")
    allowed(bash("git rebase --continue", repo, keyed))  # the main checkout has no rebase of its own


def test_2344_where_app_writes_is_off_continue_passes(tmp_path: Path, keyed: dict[str, str]) -> None:
    agents = stopped(history(tmp_path / "agents", "[agents]\nprs = true\n"))
    resolve(agents)
    allowed(bash("git rebase --continue", agents, keyed))  # no app_id
    repo = stopped(history(tmp_path / "app"))
    resolve(repo)
    allowed(bash("git rebase --continue", repo, {"HOME": str(tmp_path)}))  # app_id, no key
    refused(bash("git rebase --continue", repo, {APP_KEY: "k"}), "session-trailer", "D-150")


def test_2344_an_input_with_no_session_id_refuses_continue_with_an_uncommitted_change(
    tmp_path: Path, keyed: dict[str, str]
) -> None:
    repo = stopped(history(tmp_path / "app"))
    resolve(repo)
    result = bash("git rebase --continue", repo, keyed, session_id=None)
    refused(result, "session-trailer", "D-150")
    assert result.stderr.splitlines()[1].startswith(NO_SESSION)
