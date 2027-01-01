"""#3960: `script pr-gate` run without --bot-login, in a checkout whose config at the default branch sets
`[agents] app_id`, takes the App's login from it (D-62), so the App's relayed answers count; where that login
can't be read it exits 2 naming the flag, never reading on without them. The login reader is passed in (D-208)"""

import io
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from shipmill.commands import Found, entry, script_pr__gate
from shipmill.commands.item_read import Host, checkout_app_login
from shipmill.commands.script_pr__gate import Place
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import default_key
from shipmill.policy.merge_base import BaseSettings
from shipmill.policy.merge_base import read as read_base_settings

from .test_pr_gate import (
    AGENTS,
    BASE_SHA,
    BOT,
    DIRECTION,
    MAIN_READY,
    PROTECTED_ZONE,
    REVIEW,
    asked,
    checkout,
    classify_as,
    environ,
    headed,
    in_process,
    relayed,
    review,
    thread,
)

APP_ID = 5209412
MAINTAINER = '\n[agents.roles]\nmaintainer = ["romamo"]\n'
FLAG = "--bot-login '<slug>[bot]'"


class Reader:
    """A stand-in for the App's login read: each call's checkout, app_id and repo, and its answer"""

    def __init__(self, login: str | None) -> None:
        self.login, self.calls = login, list[tuple[Path, int, str | None]]()

    def __call__(self, top: Path, app_id: int, repo: str | None) -> str | None:
        self.calls.append((top, app_id, repo))
        return self.login


def config_checkout(tmp_path: Path, app_id: bool) -> Path:
    """A clone whose main holds the direction, a REVIEW.md protecting src/land.py, and [agents], with app_id
    or without, the zones asking for #7's protected file"""
    config = AGENTS + (f"app_id = {APP_ID}\n" if app_id else "") + MAINTAINER
    work = checkout(tmp_path, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW, ".github/shipmill.toml": config})
    classify_as(tmp_path, {7: [PROTECTED_ZONE]})
    return work


def gate(tmp_path: Path, work: Path, reader: Reader, *args: str) -> tuple[int, str, str]:
    """`script pr-gate 7` in work, #7 an agent's change to src/land.py whose question the App relayed the
    maintainer's answer to, approved at its head: its exit code, its text and its refusals"""
    data = headed(files=("src/land.py",))
    fake: dict[str, Any] = {
        "7": data,
        "repo": "demo/app",
        "issues": {},
        "base": {"sha": BASE_SHA, "statuses": [], "check_runs": []},
        "threads": {"7": thread(asked(), relayed(option=1))},
        "permissions": {},
        "reviews": {"7": [review(commit=data["headRefOid"])]},
        **{key: {} for key in ("deployments", "incidents", "behind", "gained", "head_runs", "issue_labels", "states")},
        "holds": [],
        "open": [],
    }
    fakes = tmp_path / "fakes"
    env = {
        **os.environ,
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "XDG_STATE_HOME": str(tmp_path / "host-state"),
        "GIT_CEILING_DIRECTORIES": str(tmp_path),
    }
    execute = in_process(json.loads(json.dumps(fake)), tmp_path / "gh-calls", env, work)
    err = io.StringIO()
    place = Place(execute, str(work), err, app_login=reader)
    module = SimpleNamespace(HELP=script_pr__gate.HELP, run=lambda rest: script_pr__gate.run(rest, place))
    printed = io.StringIO()
    with environ(env):
        found = Found(("script", "pr-gate"), "script_pr__gate", ("7", *args, "--json"))
        code = entry.execute(found, printed, err, lambda _: module)
    answer = json.loads(printed.getvalue())
    text = "".join(f"{line}\n" for pull in answer.get("prs") or () for line in pull["lines"])
    refusals = " ".join(refusal["message"] for refusal in answer.get("refusals") or ())
    return code, text, refusals


def test_3960_without_the_flag_the_apps_login_from_app_id_reads_its_relayed_answer(tmp_path: Path) -> None:
    work = config_checkout(tmp_path, app_id=True)
    reader = Reader(BOT)
    assert gate(tmp_path, work, reader) == (0, MAIN_READY, "")
    assert [(top.resolve(), app_id) for top, app_id, _ in reader.calls] == [(work.resolve(), APP_ID)]


@pytest.mark.parametrize("wait", [(), ("--wait", "--interval", "1", "--timeout", "1")])
def test_3960_without_the_flag_an_unreadable_login_exits_2_naming_the_flag(
    tmp_path: Path, wait: tuple[str, ...]
) -> None:
    work = config_checkout(tmp_path, app_id=True)
    code, text, refusals = gate(tmp_path, work, Reader(None), *wait)
    assert (code, text) == (2, ""), refusals
    assert FLAG in refusals and f"app_id {APP_ID}" in refusals
    assert not (tmp_path / "gh-calls").exists()  # refused before any GitHub read


def test_3960_the_flag_given_reads_no_login(tmp_path: Path) -> None:
    work = config_checkout(tmp_path, app_id=True)
    reader = Reader(None)
    assert gate(tmp_path, work, reader, "--bot-login", BOT) == (0, MAIN_READY, "")
    assert reader.calls == []


def test_3960_without_app_id_it_reads_as_before(tmp_path: Path) -> None:
    """no login read, and the App's relay, by no --bot-login, counts for nothing: the ask stands"""
    work = config_checkout(tmp_path, app_id=False)
    reader = Reader(BOT)
    code, text, refusals = gate(tmp_path, work, reader)
    assert code == 5 and text.startswith("#7 NEEDS_DECISION "), text + refusals
    assert reader.calls == []


def test_3960_an_app_id_that_is_no_number_exits_2_naming_the_flag(tmp_path: Path) -> None:
    """policy reads app_id (S-171-12), only when the run asks, and the gate refuses before any GitHub read"""
    config = AGENTS + 'app_id = "5209412"\n' + MAINTAINER
    work = checkout(tmp_path, {"docs/product.md": DIRECTION, "REVIEW.md": REVIEW, ".github/shipmill.toml": config})
    classify_as(tmp_path, {7: [PROTECTED_ZONE]})
    reader = Reader(BOT)
    code, text, refusals = gate(tmp_path, work, reader)
    assert (code, text) == (2, ""), refusals
    assert FLAG in refusals and "app_id to '5209412', not a number" in refusals
    assert reader.calls == [] and not (tmp_path / "gh-calls").exists()
    assert gate(tmp_path, work, reader, "--bot-login", BOT) == (0, MAIN_READY, "")


def test_3960_policy_reads_app_id_of_the_base_config() -> None:
    where = ".github/shipmill.toml at origin/main"
    assert read_base_settings(f"[agents]\napp_id = {APP_ID}\n", where).app_id() == APP_ID
    assert read_base_settings("[agents]\n", where).app_id() is None
    assert BaseSettings().app_id() is None
    with pytest.raises(ShipmillError, match="app_id to True, not a number"):
        read_base_settings("[agents]\napp_id = true\n", where).app_id()


def test_3960_the_real_reader_asks_the_apps_key_and_gives_none_without_it(tmp_path: Path) -> None:
    """outside a checkout there is no item cache: the App is asked live with its default key, and with no
    key on the host, or an App that fails, the login is None, which the command refuses with exit 2"""
    asked: list[tuple[int, Path]] = []

    def login(app_id: int, key: Path) -> str:
        asked.append((app_id, key))
        if not key.read_text():
            raise ShipmillError("GET /app failed")
        return BOT

    host = Host(lambda top: "romamo", "", login, tmp_path / "home")
    top = tmp_path / "outside"
    top.mkdir()
    assert checkout_app_login(top, APP_ID, "demo/app", host) is None and asked == []  # no key here
    key = default_key(APP_ID, host.home)
    key.parent.mkdir(parents=True)
    key.write_text("a key")
    assert checkout_app_login(top, APP_ID, "demo/app", host) == BOT and asked == [(APP_ID, key)]
    key.write_text("")
    assert checkout_app_login(top, APP_ID, "demo/app", host) is None
    assert checkout_app_login(top, APP_ID, None, host) is None  # no repo: no origin to name it


def test_3960_the_real_reader_in_a_checkout_prints_nothing_when_the_app_fails(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    """S-154-7: `pr-gate --json` writes nothing to stderr, so a failed login read through the checkout's item
    cache is a None the command refuses with exit 2, not a stderr note that the App's questions read
    unanswered"""

    asked: list[int] = []

    def login(app_id: int, key: Path) -> str:
        asked.append(app_id)
        if not key.read_text():
            raise ShipmillError("GET /app failed")
        return BOT

    host = Host(lambda top: "romamo", "", login, tmp_path / "home")
    key = default_key(APP_ID, host.home)
    key.parent.mkdir(parents=True)
    key.write_text("")
    top = tmp_path / "work"
    top.mkdir()
    subprocess.run(["git", "init", "-q", str(top)], check=True)
    capfd.readouterr()
    assert checkout_app_login(top, APP_ID, "demo/app", host) is None
    assert capfd.readouterr().err == ""
    key.write_text("a key")
    assert checkout_app_login(top, APP_ID, "demo/app", host) == BOT
    key.write_text("")
    assert checkout_app_login(top, APP_ID, "demo/app", host) == BOT  # kept: served without asking again
    assert asked == [APP_ID, APP_ID]
