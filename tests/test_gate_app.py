"""Spec 004, At launch steps 4 and 5: with [agents] app_id set, the gate starts a session as
the App's bot, through `--settings` env that holds no token; unset, it launches as before"""

import json
import os
import plistlib
import subprocess
from pathlib import Path

import pytest

from shipmill.domain.gate.app_identity import Identity
from shipmill.domain.gate.app_tokens import BOT_IDS
from shipmill.forge.app_installation import app_check, bot_id
from shipmill.host.git import Git, state_dir
from shipmill.host.launchd import build
from shipmill.store.app_files import BotIds
from shipmill.store.session_helpers import CREDENTIAL_HELPER, Helpers, session_env

from .test_app import APP_ID, BOT_ID, BOT_PATH, REPO, FakeApi, FakeSigner, key_file


@pytest.fixture
def checkout(tmp_path: Path) -> Git:
    root = tmp_path / "demo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    git = Git(root)
    git.run("remote", "add", "origin", f"https://github.com/{REPO}.git")
    return git


# S-004-6


def test_s004_6_the_bot_account_is_read_with_the_token_given() -> None:
    """#1034: a read with a token counts against its own limit, not the host's anonymous 60 an hour"""
    api = FakeApi()
    assert bot_id("demo-agent", APP_ID, api, "ghs_not-a-real-token") == BOT_ID
    assert api.calls == [(BOT_PATH, "ghs_not-a-real-token")]


def test_s004_6_the_app_check_reads_the_bot_account_without_a_token(tmp_path: Path) -> None:
    """The App check mints no token (S-048-5), so its bot read stays anonymous"""
    api = FakeApi()
    identity = app_check(REPO, key_file(tmp_path), tmp_path, FakeSigner(), api)(APP_ID)
    assert identity.bot_id == BOT_ID
    assert api.calls[-1] == (BOT_PATH, None)


# #1034: the bot account's id, cached in the gate's state folder by App id


CACHED_ID = 4242  # unlike BOT_ID, so a launch's email shows which one it used


def bots_file(git: Git) -> Path:
    return state_dir(git) / BOT_IDS


def cache_ids(path: Path, entries: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries), encoding="utf-8")


def test_1034_a_miss_reads_the_id_once_and_writes_it(checkout: Git, tmp_path: Path) -> None:
    path = bots_file(checkout)
    cache_ids(path, {"777": {"slug": "other-agent", "bot_id": 5}})  # another App's entry is kept
    api = FakeApi()
    check = app_check(REPO, key_file(tmp_path), tmp_path, FakeSigner(), api, bots=BotIds(path, True))
    assert check(APP_ID).bot_id == BOT_ID
    assert check(APP_ID).bot_id == BOT_ID
    assert [call for call in api.calls if call[0] == BOT_PATH] == [(BOT_PATH, None)]  # anonymous: no token minted
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "777": {"slug": "other-agent", "bot_id": 5},
        str(APP_ID): {"slug": "demo-agent", "bot_id": BOT_ID},
    }
    assert [p.name for p in path.parent.iterdir() if p.name.startswith(f".{BOT_IDS}")] == []  # no temp file left


def test_1034_a_slug_that_no_longer_matches_reads_the_id_again(checkout: Git, tmp_path: Path) -> None:
    path = bots_file(checkout)
    cache_ids(path, {str(APP_ID): {"slug": "renamed-agent", "bot_id": CACHED_ID}})
    api = FakeApi()
    identity = app_check(REPO, key_file(tmp_path), tmp_path, FakeSigner(), api, bots=BotIds(path, True))(APP_ID)
    assert (identity.slug, identity.bot_id) == ("demo-agent", BOT_ID)
    assert api.calls[-1] == (BOT_PATH, None)
    assert json.loads(path.read_text(encoding="utf-8")) == {str(APP_ID): {"slug": "demo-agent", "bot_id": BOT_ID}}


def test_s004_6_a_helper_path_that_needs_quoting_goes_in_as_a_shell_command(tmp_path: Path) -> None:
    folder = tmp_path / "a b"
    helpers = Helpers(folder, folder / "gh", folder / CREDENTIAL_HELPER, Path("/usr/bin/gh"))
    identity = Identity(APP_ID, "demo-agent", BOT_ID, tmp_path / "k.pem")
    env = session_env(identity, helpers, "/usr/bin")
    assert env["GIT_CONFIG_VALUE_1"] == f"!'{folder / CREDENTIAL_HELPER}'"
    assert env["PATH"] == f"{folder}{os.pathsep}/usr/bin"


# S-004-13


def tools(folder: Path) -> str:
    folder.mkdir(parents=True)
    for name in ("claude", "gh", "git", "uvx"):
        (folder / name).write_text("#!/bin/sh\n", encoding="utf-8")
        (folder / name).chmod(0o755)
    return str(folder)


def test_s004_13_launchd_puts_app_key_in_the_gates_arguments(tmp_path: Path) -> None:
    path = tools(tmp_path / "bin")
    key = tmp_path / "keys & <more>" / "app.pem"
    job = build(REPO, tmp_path / "gate", "x", ["--permission-mode=auto"], tmp_path, path, lambda _: False, key)
    args = plistlib.loads(job.document)["ProgramArguments"]
    assert args[args.index("gate") :] == [
        "gate",
        REPO,
        "--refresh",
        "--app-key",
        str(key),
        "--claude-arg=--permission-mode=auto",
    ]


def test_s004_13_without_app_key_the_job_names_no_key(tmp_path: Path) -> None:
    job = build(REPO, tmp_path / "gate", "x", [], tmp_path, tools(tmp_path / "bin"), lambda _: False)
    assert "--app-key" not in plistlib.loads(job.document)["ProgramArguments"]
