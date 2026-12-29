"""Spec 118: the delivery hook's session-trailer and review-writer rules, on exactly where the
app-writes rule is (D-132), and doctor's hooks block and self-test for them (S-118-16)"""

import io
import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from shipmill.policy.table import CONFIG_PATH

from .conftest import Repo
from .doctoring import app_writes, doctor, session_rules
from .test_delivery_hooks import (
    AGENTS,
    APP,
    APP_KEY,
    DELIVERY,
    HOOKS_JSON,
    PINNED,
    RELEASE_ONLY,
    SCRIPT,
    Sandbox,
    allowed,
    fixture,
    git_repo,
    key_home,
    leaks_pass,
    refused,
)
from .test_hooks_selftest import AGENTS as SELFTEST_AGENTS
from .test_hooks_selftest import APP as SELFTEST_APP
from .test_hooks_selftest import Host, hooks_block, install_copy, run_test

SESSION = "00000000-0000-4000-8000-000000000000"  # bash-read.json's session_id
TRAILER = f'--trailer "Shipmill-Session: {SESSION}"'
SHA = "0123456789abcdef0123456789abcdef01234567"
RECORD = f"review record 5 --head {SHA} --verdict merge --body-file r.md"
NO_SESSION = "Rule: the hook input names no session"


@pytest.fixture(scope="module")
def box(tmp_path_factory: pytest.TempPathFactory) -> Sandbox:
    base = tmp_path_factory.mktemp("session-hooks")
    outside = base / "outside"
    outside.mkdir()
    return Sandbox(
        app=git_repo(base / "app", APP),
        agents=git_repo(base / "agents", AGENTS),
        release=git_repo(base / "release", RELEASE_ONLY),
        bare=git_repo(base / "bare", None),
        outside=outside,
    )


@pytest.fixture(scope="module")
def keyed(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """The hook's environment where the App is available: its key file under HOME"""
    return {"HOME": str(key_home(tmp_path_factory.mktemp("home")))}


def run(data: dict[str, Any], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    stderr = io.StringIO()
    code = DELIVERY.main(["pre"], io.StringIO(json.dumps(data)), stderr, env=env, timed=leaks_pass)
    return subprocess.CompletedProcess(["delivery.py", "pre"], code, "", stderr.getvalue())


def bash(command: str, cwd: Path, env: dict[str, str], **given: object) -> subprocess.CompletedProcess[str]:
    """The pre hook on command in cwd; given replaces keys of the input, a None value drops it"""
    data = fixture("bash-read.json", cwd, command)
    for key, value in given.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    return run(data, env)


def instead(result: subprocess.CompletedProcess[str]) -> str:
    return result.stderr.splitlines()[2].removeprefix("Instead: ")


# --- S-118-1 -------------------------------------------------------------------------------------


def test_s118_1_a_commit_without_the_trailer_is_refused_naming_the_inputs_session(
    box: Sandbox, keyed: dict[str, str]
) -> None:
    result = bash("git commit -m x", box.app, keyed)
    refused(result, "session-trailer", "D-132")
    assert result.stderr.splitlines()[0] == "shipmill hook session-trailer: git commit -m x"
    assert instead(result) == f"git commit -m x {TRAILER}"


@pytest.mark.parametrize(
    "command",
    [
        f"git commit -m x {TRAILER}",
        f"git commit -m x --trailer=Shipmill-Session={SESSION}",
        f"git commit -m x --trailer 'shipmill-session:{SESSION.upper()}'",  # compared in lowercase
        f'git commit -m x --trailer "Co-authored-by: A <a@example.com>" {TRAILER} -- a.py',
    ],
)
def test_s118_1_a_commit_naming_the_inputs_session_passes(box: Sandbox, keyed: dict[str, str], command: str) -> None:
    allowed(bash(command, box.app, keyed))


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ('git commit -m x --trailer "Shipmill-Session: other-1"', f"git commit -m x {TRAILER}"),
        ("git commit --trailer=Shipmill-Session=other-1 -m x", f"git commit {TRAILER} -m x"),
        (
            f'git commit -m x --trailer "Shipmill-Session: other-1" {TRAILER}',  # one names another: refused
            f"git commit -m x {TRAILER}",
        ),
        (
            "git commit -m 'a b' --trailer 'Co-authored-by: A' -- a.py",
            f"git commit -m 'a b' --trailer 'Co-authored-by: A' {TRAILER} -- a.py",
        ),
    ],
)
def test_s118_1_another_id_is_refused_and_the_inputs_takes_its_place(
    box: Sandbox, keyed: dict[str, str], command: str, expected: str
) -> None:
    result = bash(command, box.app, keyed)
    refused(result, "session-trailer", "D-132")
    assert instead(result) == expected


def process(command: str, cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """delivery.py run as the process Claude Code starts, in env alone"""
    data = json.dumps(fixture("bash-read.json", cwd, command))
    argv = [sys.executable, str(SCRIPT), "pre"]
    return subprocess.run(argv, input=data, cwd=cwd, env=env, capture_output=True, text=True, check=False)


def test_s118_1_the_hook_as_a_process_answers_alike(box: Sandbox, keyed: dict[str, str]) -> None:
    result = process("git commit -m x", box.app, keyed)
    assert result.returncode == 2 and result.stdout == ""
    assert result.stderr.splitlines()[2] == f"Instead: git commit -m x {TRAILER}"
    allowed(process(f"git commit -m x {TRAILER}", box.app, keyed))


# --- S-118-2 -------------------------------------------------------------------------------------


def test_s118_2_the_rule_finds_git_commit_as_s026_8_reads_a_command(box: Sandbox, keyed: dict[str, str]) -> None:
    where = box.outside
    for command in (
        f"git -C {box.app} commit -m x",
        f"cd {box.app} && git commit -m x",
        f"cd {box.app}; git add -A && git commit -m x",
        f"cd {box.app} && git commit -m x | cat",
        f"cd {box.app} && git status; git commit -m x",
    ):
        refused(bash(command, where, keyed), "session-trailer", "D-132")
    result = bash("A=1 B='two words' git commit -m x", box.app, keyed)
    refused(result, "session-trailer", "D-132")
    assert instead(result) == f"A=1 'B=two words' git commit -m x {TRAILER}"  # shlex.quote's form
    allowed(bash(f"git -C {box.app} commit -m x {TRAILER}", where, keyed))
    allowed(bash(f"cd {box.app} && git add -A && git commit -m x {TRAILER} | cat", where, keyed))
    allowed(bash(f"git -C {box.agents} commit -m x", where, keyed))  # no app_id there


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("git commit --amend --no-edit", f"git commit --amend --no-edit {TRAILER}"),
        ("git commit -F msg.txt", f"git commit -F msg.txt {TRAILER}"),
        ("git commit -am x", f"git commit -am x {TRAILER}"),
        ("git commit --fixup abc123", f"git commit --fixup abc123 {TRAILER}"),
        ("git commit -C HEAD", f"git commit -C HEAD {TRAILER}"),
    ],
)
def test_s118_2_every_form_of_git_commit_is_refused_without_the_trailer(
    box: Sandbox, keyed: dict[str, str], command: str, expected: str
) -> None:
    result = bash(command, box.app, keyed)
    refused(result, "session-trailer", "D-132")
    assert instead(result) == expected
    allowed(bash(expected, box.app, keyed))


def test_s118_2_a_message_word_that_reads_as_the_option_is_no_trailer(box: Sandbox, keyed: dict[str, str]) -> None:
    """-m's value is the message, even when it is the word --trailer"""
    result = bash(f"git commit -m --trailer -m 'Shipmill-Session: {SESSION}'", box.app, keyed)
    refused(result, "session-trailer", "D-132")


# --- S-118-3 -------------------------------------------------------------------------------------


@pytest.mark.parametrize("session", [None, "", "a/b", "x" * 65, 5, "has space", "../x"])
def test_s118_3_an_input_with_no_session_id_refuses_any_commit(
    box: Sandbox, keyed: dict[str, str], session: object
) -> None:
    for command in ("git commit -m x", f"git commit -m x {TRAILER}", "git commit -m x --trailer=Shipmill-Session=x"):
        result = bash(command, box.app, keyed, session_id=session)
        refused(result, "session-trailer", "D-132")
        assert result.stderr.splitlines()[1].startswith(NO_SESSION)


def test_s118_3_a_session_id_of_64_characters_is_one(box: Sandbox, keyed: dict[str, str]) -> None:
    session = "a" * 64
    allowed(bash(f"git commit -m x --trailer 'Shipmill-Session: {session}'", box.app, keyed, session_id=session))


# --- S-118-4 -------------------------------------------------------------------------------------


def test_s118_4_where_app_writes_is_off_a_commit_passes(box: Sandbox, keyed: dict[str, str], tmp_path: Path) -> None:
    allowed(bash("git commit -m x", box.agents, keyed))  # no app_id
    allowed(bash("git commit -m x", box.app, {}))  # app_id, no key and no HOME
    allowed(bash("git commit -m x", box.app, {"HOME": str(tmp_path)}))  # app_id, no key file
    allowed(bash("git commit -m x", box.app, {"HOME": str(tmp_path), APP_KEY: ""}))
    # a command's own NAME=value is never read for it (D-54)
    allowed(bash(f"{APP_KEY}=k git commit -m x", box.app, {}))
    refused(bash("git commit -m x", box.app, {APP_KEY: "k"}), "session-trailer", "D-132")
    allowed(bash("git commit -m x", box.release, keyed))
    allowed(bash("git commit -m x", box.bare, keyed))
    allowed(bash("git commit -m x", box.agents, keyed, session_id=None))  # off: no session needed


@pytest.mark.parametrize(
    "command",
    [
        "git rebase origin/main",
        "git rebase --continue",
        "git cherry-pick abc123",
        "git revert --no-edit abc123",
        "git merge --no-ff feat/x",
        "git merge --squash feat/x",
    ],
)
def test_s118_4_rebase_cherry_pick_revert_and_merge_pass_under_every_config(
    box: Sandbox, keyed: dict[str, str], tmp_path: Path, command: str
) -> None:
    broken = git_repo(tmp_path / "broken", "[agents]\napp_id = 'x'\n")
    for where in (box.app, box.agents, box.release, box.bare, box.outside, broken):
        for env in (keyed, {APP_KEY: "k"}, {}):
            allowed(bash(command, where, env))
            allowed(bash(command, where, env, session_id=None))


# --- S-118-5 -------------------------------------------------------------------------------------

FORMS = [
    f"uvx --from ./shipmill shipmill {RECORD}",
    f"uvx {PINNED} {RECORD}",
    f"uvx shipmill==0.1.0 {RECORD}",
    f"uvx --from git+https://github.com/shipmill/shipmill@v0 shipmill {RECORD}",
    f"uvx {PINNED} --repo . {RECORD}",
]


@pytest.mark.parametrize("command", FORMS)
def test_s118_5_review_record_without_writer_is_refused_naming_the_inputs_session(
    box: Sandbox, keyed: dict[str, str], command: str
) -> None:
    words = refused(bash(command, box.app, keyed), "review-writer", "D-132")
    assert words == [*shlex.split(command), "--writer", SESSION]
    allowed(bash(f"{command} --writer {SESSION}", box.app, keyed))
    allowed(bash(f"{command} --writer={SESSION.upper()}", box.app, keyed))


def test_s118_5_a_writer_naming_another_id_is_refused_and_replaced(box: Sandbox, keyed: dict[str, str]) -> None:
    command = f"uvx {PINNED} review record 5 --writer other-1 --head {SHA} --verdict merge --body-file r.md"
    words = refused(bash(command, box.app, keyed), "review-writer", "D-132")
    assert words == shlex.split(command.replace("--writer other-1", f"--writer {SESSION}"))
    command = f"shipmill review record 5 --writer={SESSION} --writer=other-1 --head {SHA}"
    words = refused(bash(command, box.app, keyed), "review-writer", "D-132")
    assert words == ["uvx", PINNED, "review", "record", "5", "--writer", SESSION, "--head", SHA]  # pinned, D-160


def test_s118_5_where_app_writes_is_off_review_record_passes(
    box: Sandbox, keyed: dict[str, str], tmp_path: Path
) -> None:
    for command in FORMS:
        allowed(bash(command, box.agents, keyed))
        allowed(bash(command, box.app, {"HOME": str(tmp_path)}))
        allowed(bash(command, box.release, keyed))
    allowed(bash(f"uvx {PINNED} review history 5", box.app, keyed))  # another subcommand


@pytest.mark.parametrize(
    "command",
    [
        f"uvx {PINNED} review record --help",
        f"uvx {PINNED} review record -h",
        f"uvx {PINNED} review record 5 --head {SHA} --help",
        "uvx --from ./shipmill shipmill review record -h --verdict merge",
    ],
)
def test_2876_review_record_help_passes_the_writer_rule(box: Sandbox, keyed: dict[str, str], command: str) -> None:
    """#2876: --help or -h before any `--` only reads the help, so it needs no --writer"""
    allowed(bash(command, box.app, keyed))


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        # after `--` it is a pass-through argument, not the help
        (
            f"uvx {PINNED} review record 5 -- --help",
            ["uvx", PINNED, "review", "record", "5", "--writer", SESSION, "--", "--help"],
        ),
        (
            f"uvx {PINNED} review record 5 -- -h",
            ["uvx", PINNED, "review", "record", "5", "--writer", SESSION, "--", "-h"],
        ),
        # a value option's value is never the flag: --writer -h names another id
        (
            f"uvx {PINNED} review record 5 --writer -h --head {SHA}",
            ["uvx", PINNED, "review", "record", "5", "--writer", SESSION, "--head", SHA],
        ),
        (
            f"uvx {PINNED} review record 5 --writer=-h",
            ["uvx", PINNED, "review", "record", "5", "--writer", SESSION],
        ),
        (
            f"uvx {PINNED} review record 5 --body-file --help",
            ["uvx", PINNED, "review", "record", "5", "--body-file", "--help", "--writer", SESSION],
        ),
    ],
)
def test_2876_a_help_word_that_is_no_option_is_still_refused(
    box: Sandbox, keyed: dict[str, str], command: str, expected: list[str]
) -> None:
    assert refused(bash(command, box.app, keyed), "review-writer", "D-132") == expected


def test_s118_5_an_input_with_no_session_id_refuses_review_record(box: Sandbox, keyed: dict[str, str]) -> None:
    result = bash(f"shipmill {RECORD} --writer {SESSION}", box.app, keyed, session_id=None)
    refused(result, "review-writer", "D-132")
    assert result.stderr.splitlines()[1].startswith(NO_SESSION)


# --- S-118-16 ------------------------------------------------------------------------------------


@pytest.fixture
def agents_repo(repo: Repo) -> Repo:
    repo.write(str(CONFIG_PATH), repo.read(str(CONFIG_PATH)) + SELFTEST_AGENTS)
    repo.git.run("remote", "set-head", "origin", "main")
    return repo


def state(line: str) -> str:
    """A session rule line's case: on, gate (on in gate sessions only), or off"""
    rest = line.partition(" ")[2]
    return "gate" if rest.startswith("on in gate sessions only") else rest.partition(":")[0]


def test_s118_16_doctor_prints_both_rules_by_the_app_writes_reading(agents_repo: Repo, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    found = [c.detail for c in hooks_block(doctor(agents_repo.root, home=home))]
    trailer, writer = found[7], found[8]
    assert trailer == "session-trailer off: no [agents] app_id, as app-writes"
    assert writer == "review-writer off: no [agents] app_id, as app-writes"
    text = agents_repo.read(str(CONFIG_PATH)).replace(SELFTEST_AGENTS, SELFTEST_APP)
    agents_repo.write(str(CONFIG_PATH), text)
    key = home / ".config" / "shipmill" / "app-5209412.pem"
    found = [c.detail for c in hooks_block(doctor(agents_repo.root, home=home))]
    assert found[7].startswith(f"session-trailer on in gate sessions only: no key at {key} on this host")
    assert found[8].startswith(f"review-writer on in gate sessions only: no key at {key}")
    key_home(home)
    found = [c.detail for c in hooks_block(doctor(agents_repo.root, home=home))]
    assert found[7] == (
        f"session-trailer on: the App's key is at {key}, so a git commit needs --trailer \"Shipmill-Session:"
        ' <session id>" (D-132)'
    )
    assert found[8] == (
        f"review-writer on: the App's key is at {key}, so shipmill review record needs --writer <session id> (D-132)"
    )


@pytest.mark.parametrize("app_id", [None, 5209412])
@pytest.mark.parametrize("key", [False, True])
def test_s118_16_the_lines_never_disagree_with_app_writes(tmp_path: Path, app_id: int | None, key: bool) -> None:
    home = tmp_path / "home"
    home.mkdir()
    if key:
        key_home(home)
    writes = app_writes(app_id, home)
    expected = "gate" if "gate sessions only" in writes else "off" if writes.startswith("app-writes: off") else "on"
    assert [state(line) for line in session_rules(app_id, home)] == [expected, expected]


def with_pre(command: str) -> str:
    """This repo's hooks.json with its Bash PreToolUse running command"""
    data = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    data["hooks"]["PreToolUse"][0]["hooks"][0]["command"] = command
    return json.dumps(data)


# refuses the rebase merge as the real hook does, and lets every other command through
REBASE_ONLY = (
    "i=$(cat); case \"$i\" in *'gh pr merge'*) echo 'shipmill hook rebase-merge: gh pr merge 1 --rebase' >&2;"
    " exit 2;; esac; exit 0"
)


def test_s118_16_the_self_test_fails_when_a_commit_without_the_trailer_passes(
    agents_repo: Repo, tmp_path: Path
) -> None:
    files = install_copy(tmp_path / "install", with_pre(REBASE_ONLY))
    found = run_test(agents_repo.root, Host(files), tmp_path / "home")
    assert found.failed, found.line()
    assert found.problem is not None and found.problem.startswith(
        "the PreToolUse hook of shipmill@shipmill 0.52.0 (user scope) exited 0 on `git commit -m x` under a config"
        " with app_id and the App available, not 2 with its refusal"
    )
    assert found.fix is not None and "claude plugin update shipmill@shipmill --scope user" in found.fix
    (last,) = [c for c in hooks_block(doctor(agents_repo.root, hooks=lambda: found)) if c.status == "FAIL"]
    assert last.detail == found.line()


def test_s118_16_the_commit_case_runs_with_app_id_the_app_and_a_session(agents_repo: Repo, tmp_path: Path) -> None:
    """The commit case's input carries a session_id, its folder's config sets app_id, and the
    hook's environment holds SHIPMILL_APP_KEY; the real hook refuses it"""
    seen = tmp_path / "seen"
    seen.mkdir()
    record = (
        f'i=$(cat); case "$i" in *"git commit"*) printf %s "$i" >"{seen}/input.json";'
        f' cp .github/shipmill.toml "{seen}/config.toml"; test -n "$SHIPMILL_APP_KEY" && touch "{seen}/key";'
        " echo 'shipmill hook session-trailer: git commit -m x' >&2; exit 2;; esac;"
        " echo 'shipmill hook rebase-merge: gh pr merge 1 --rebase' >&2; exit 2"
    )
    files = install_copy(tmp_path / "install", with_pre(record))
    found = run_test(agents_repo.root, Host(files), tmp_path / "home")
    assert found.ok, found.line()
    data = json.loads((seen / "input.json").read_text(encoding="utf-8"))
    assert data["session_id"] and data["tool_input"]["command"] == "git commit -m x"
    assert "app_id = " in (seen / "config.toml").read_text(encoding="utf-8")
    assert (seen / "key").exists()
    if shutil.which("uv") is None:
        pytest.fail("uv runs the hooks")
    real = run_test(agents_repo.root, Host(install_copy(tmp_path / "real")), tmp_path / "home")
    assert real.ok, real.line()
    assert "`git commit -m x` without its session trailer" in real.line()


def test_s118_16_the_plugin_hook_inputs_carry_a_session_id() -> None:
    """The fixtures the hook tests read are Claude Code's shape, a session_id included"""
    folder = Path(__file__).resolve().parent / "fixtures" / "hooks"
    for path in sorted(folder.glob("bash-*.json")):
        assert DELIVERY.session_id(json.loads(path.read_text(encoding="utf-8"))["session_id"]), path
