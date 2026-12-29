"""Spec 100: a gate's headless sessions billed to a Console API key from a file. Never the real
claude and never a real key: the files hold a sentinel, the runners and spawners are fakes, and
every output is scanned for any 8 characters of the key past its first 13"""

import os
import plistlib
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill import cli
from shipmill.commands import launchd
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.credential import (
    KEY_ENV,
    KEY_FLAG,
    Credential,
    KeySource,
    TokenRefused,
)
from shipmill.domain.gate.credential import KEY_PREFIX as API_KEY
from shipmill.domain.gate.launchd_job import SANDBOX_FLAG
from shipmill.host.claude import inspect, key_source, read_key
from shipmill.host.launchd import build
from shipmill.store.launchd_jobs import cli_fix

from .connecting import printed_job
from .test_app import REPO
from .test_gate_token import SENTINEL as TOKEN
from .test_gate_token import token_file

KEY = API_KEY + "03-R4tY7uIo2Pa5Sd8Fg1Hj3Kl6Zx9Cv0Bn"  # built, so no line holds a key's shape (D-94)
SHOWN = 13  # the key's first characters a message may hold: its kind's prefix and a few more


def past(secret: str) -> set[str]:
    """Every 8-character substring of secret that reaches past its first 13 characters"""
    return {secret[i : i + 8] for i in range(SHOWN - 7, len(secret) - 7)}


def leaks(text: str, secret: str = KEY) -> set[str]:
    return {piece for piece in past(secret) if piece in text}


def key_file(folder: Path, text: str = KEY + "\n", mode: int = 0o600) -> Path:
    path = folder / "keys" / "console-key"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def key_of(path: Path) -> Credential:
    return inspect(key_source(path))


class Untouched:
    """A file system whose every stat and read fails the test: the key file is never looked at"""

    def stat(self, path: Path) -> os.stat_result:
        raise AssertionError(f"{path} was looked at")

    def read(self, path: Path) -> bytes:
        raise AssertionError(f"{path} was opened for reading")


# S-100-4


def test_s100_4_mode_400_is_accepted(tmp_path: Path) -> None:
    assert read_key(KeySource(key_file(tmp_path, mode=0o400))).value == KEY


# S-100-7


@pytest.mark.parametrize("command", [["gate", REPO], ["launchd", REPO]])
def test_s100_7_the_key_and_the_token_flag_together_exit_2_writing_nothing(
    tmp_path: Path, command: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    key = key_file(tmp_path)
    token = token_file(tmp_path / "home")
    before = sorted(tmp_path.rglob("*"))
    argv = ["--repo", str(tmp_path), *command, "--claude-token", str(token), KEY_FLAG, str(key)]
    with pytest.raises(SystemExit) as exited:
        cli.run(argv)
    assert exited.value.code == 2
    said = capsys.readouterr()
    assert "not allowed with argument" in said.out + said.err
    assert sorted(tmp_path.rglob("*")) == before


def tools(folder: Path) -> str:
    """A PATH folder holding the tools a launchd job looks up"""
    folder.mkdir()
    for name in ("claude", "gh", "git", "uvx"):
        (folder / name).write_text("#!/bin/sh\n", encoding="utf-8")
        (folder / name).chmod(0o755)
    return str(folder)


# S-100-9


def test_s100_9_launchd_writes_the_flag_and_the_absolute_path_never_the_key(tmp_path: Path) -> None:
    path = key_file(tmp_path)
    given = path.parent / ".." / path.parent.name / path.name
    printed = printed_job(tmp_path / "printed", REPO, SANDBOX_FLAG, KEY_FLAG, str(given))["ProgramArguments"]
    resolved = Path(printed[printed.index(KEY_FLAG) + 1])  # checked as the gate reads it, then made absolute
    # `..` kept as given: collapsed as text after a linked folder it would name another file
    assert resolved == given and resolved.is_absolute() and resolved.resolve() == path.resolve()
    assert key_source(Path("~") / "key").path == Path.home() / "key"  # `~` expanded, a linked home kept
    folder = tools(tmp_path / "bin")
    plain = build(REPO, tmp_path / "gate", "x", ["--model=x"], tmp_path, folder, lambda _: False, sandbox=True)
    made = build(
        REPO,
        tmp_path / "gate",
        "x",
        ["--model=x"],
        tmp_path,
        folder,
        lambda _: False,
        sandbox=True,
        anthropic_api_key=resolved,
    )
    plist = plistlib.loads(made.document)
    program = plist["ProgramArguments"]
    at = program.index(KEY_FLAG)
    assert program[at + 1] == str(resolved)
    # every other argument and key as the job without the flag writes it
    assert program[:at] + program[at + 2 :] == plistlib.loads(plain.document)["ProgramArguments"]
    assert {k: v for k, v in plist.items() if k != "ProgramArguments"} == {
        k: v for k, v in plistlib.loads(plain.document).items() if k != "ProgramArguments"
    }
    document = made.document.decode()
    assert KEY_ENV not in document and KEY not in document and leaks(document) == set()
    # a job rewritten by the latest shipmill keeps its key file's path (cli_fix)
    assert f"{KEY_FLAG} {resolved}" in cli_fix(plist, REPO)
    assert KEY_FLAG not in cli_fix(plistlib.loads(plain.document), REPO)


@pytest.mark.parametrize(
    ("make", "said"),
    [
        (lambda folder: folder / "nowhere" / "key", "doesn't exist"),
        (lambda folder: key_file(folder).parent, "is not a regular file"),
        (lambda folder: key_file(folder, mode=0o644), "has mode 644"),
        (lambda folder: key_file(folder, TOKEN + "\n"), "holds a subscription token"),
        (lambda folder: key_file(folder, "not-a-key\n"), f"doesn't start with {API_KEY}"),
    ],
)
def test_s100_9_launchd_exits_2_before_the_plist_is_written_for_a_file_the_gate_refuses(
    tmp_path: Path, make: Callable[[Path], Path], said: str
) -> None:
    path = make(tmp_path / "files")
    before = sorted(tmp_path.rglob("*"))
    with pytest.raises(TokenRefused) as refused:  # a ReleaseError, exit 2; before the checkout is looked at
        launchd.run(["--repo", str(tmp_path), REPO, SANDBOX_FLAG, KEY_FLAG, str(path)])
    assert said in refused.value.reason and str(path.resolve()) in refused.value.reason
    assert leaks(str(refused.value)) == set() and leaks(str(refused.value), TOKEN) == set()
    assert sorted(tmp_path.rglob("*")) == before


# S-100-22


@pytest.mark.parametrize("mode", [0o600, 0o000])  # mode 000: a read would fail, and none is tried
@pytest.mark.parametrize("printed", [False, True], ids=["install", "print"])
def test_s100_22_launchd_refuses_the_key_without_the_sandbox_writing_no_plist(
    tmp_path: Path, mode: int, printed: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    path = key_file(tmp_path / "files", mode=mode).resolve()
    argv = ["--repo", str(tmp_path), REPO, KEY_FLAG, str(path), *(["--print"] if printed else [])]
    before = sorted(tmp_path.rglob("*"))
    with pytest.raises(ShipmillError) as refused:  # exit 2, before the key file or the checkout is read
        launchd.run(argv)
    said = str(refused.value)
    assert f"{KEY_FLAG} needs {SANDBOX_FLAG}" in said and "can't be read" not in said
    assert said.endswith(f"fix: run shipmill launchd {REPO} {SANDBOX_FLAG} {KEY_FLAG} {path}")
    assert capsys.readouterr().out == "" and sorted(tmp_path.rglob("*")) == before


def test_s100_22_launchd_with_the_sandbox_writes_both_flags_and_cli_fix_keeps_both(tmp_path: Path) -> None:
    path = key_file(tmp_path)
    printed = printed_job(tmp_path / "printed", REPO, SANDBOX_FLAG, KEY_FLAG, str(path))["ProgramArguments"]
    assert SANDBOX_FLAG in printed
    resolved = Path(printed[printed.index(KEY_FLAG) + 1])
    folder = tools(tmp_path / "bin")
    made = build(
        REPO,
        tmp_path / "gate",
        "x",
        [],
        tmp_path,
        folder,
        lambda _: False,
        sandbox=True,
        anthropic_api_key=resolved,
    )
    plist = plistlib.loads(made.document)
    program = plist["ProgramArguments"]
    assert SANDBOX_FLAG in program and program[program.index(KEY_FLAG) + 1] == str(resolved)
    fixed = cli_fix(plist, REPO)
    assert SANDBOX_FLAG in fixed.split() and f"{KEY_FLAG} {resolved}" in fixed
