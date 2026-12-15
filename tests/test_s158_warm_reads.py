"""Spec 158, #2913: a warm `items show N` reads no GitHub to set up its rules. The host's login
(`gh api user`, read when [agents.roles] names no maintainer) and the App bot's login (GET /app,
read with [agents] app_id and its key on this host) are kept answers in the item cache, served an
hour as the rules' other repo reads are (D-196), none under --fresh, and a failed read never kept:
S-158-11 and S-158-26"""

import datetime as dt
import json
import subprocess
from collections.abc import Iterator, Mapping
from pathlib import Path

import pytest

from shipmill import cli
from shipmill.app import Answer, default_key
from shipmill.errors import ReleaseError
from shipmill.item_cache import ANSWER_AGE, Cache

from .test_s158_item_cache import GIT_ENV, LOCAL, REPO, T0, Clock, Forge

APP_ID = 7
HOLD = ["gh", "issue", "list", "-R", REPO, "--label", "shipmill-hold", "--state", "open", "--json", "number"]


class Login:
    """The host's `gh api user` login, counting each read; a read in fails raises as gh's 403 does"""

    def __init__(self, fails: int = 0) -> None:
        self.reads = 0
        self.fails = fails

    def __call__(self) -> str:
        self.reads += 1
        if self.reads <= self.fails:
            raise ReleaseError("gh api user -q .login exited 1: HTTP 403")
        return "maint"


class Api:
    """GitHub's REST API as GET /app answers it, counting each GET"""

    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.gets: list[str] = []

    def get(self, path: str, token: str | None) -> Answer:
        self.gets.append(path)
        if path != "/app":
            raise AssertionError(f"unexpected GET {path}")
        return Answer(self.status, json.dumps({"slug": "mill"}) if self.status == 200 else '{"message": "Bad"}')

    def post(self, path: str, token: str, body: Mapping[str, object]) -> Answer:
        raise AssertionError(f"unexpected POST {path}")


class Signer:
    def sign(self, key: Path, data: bytes) -> bytes:
        return b"signature"


@pytest.fixture
def clock() -> Clock:
    return Clock(T0)


@pytest.fixture
def cache(tmp_path: Path, clock: Clock) -> Iterator[Cache]:
    found = Cache(tmp_path / "shipmill", Forge(), clock, listed_mounts=LOCAL)
    found.keep(json.dumps({"command": HOLD}), json.dumps({"stdout": "[]", "stderr": ""}), T0)  # no hold open
    yield found
    found.close()


@pytest.fixture
def home(tmp_path: Path) -> Path:
    key = default_key(APP_ID, tmp_path / "home")
    key.parent.mkdir(parents=True)
    key.write_text("key", encoding="utf-8")
    key.chmod(0o600)
    return tmp_path / "home"


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    clone = tmp_path / "clone"
    subprocess.run(["git", "init", "-q", str(clone)], check=True)
    subprocess.run(["git", "-C", str(clone), "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=GIT_ENV)
    (clone / ".github").mkdir()
    config = f'[agents]\nprompt = "/t"\napp_id = {APP_ID}\n\n[autonomy]\nland = "act"\n'
    (clone / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    return clone


def test_s158_26_a_warm_items_show_reads_no_login_and_no_app(
    checkout: Path, cache: Cache, clock: Clock, home: Path
) -> None:
    login, api = Login(), Api()
    rules_of = cli._item_rules_of(login, "", Signer(), api, home)
    rules_of(checkout, REPO, cache, False)
    assert (login.reads, api.gets) == (1, ["/app"])  # the cold run reads each once
    clock.at = T0 + ANSWER_AGE - dt.timedelta(minutes=1)
    rules_of(checkout, REPO, cache, False)
    assert (login.reads, api.gets) == (1, ["/app"])  # warm: no `gh api user`, no GET /app
    clock.at = T0 + ANSWER_AGE + dt.timedelta(minutes=1)
    cache.keep(json.dumps({"command": HOLD}), json.dumps({"stdout": "[]", "stderr": ""}), clock.at)
    rules_of(checkout, REPO, cache, False)
    assert (login.reads, api.gets) == (2, ["/app", "/app"])  # past the hour, read again (D-196)


def test_s158_16_fresh_reads_the_login_and_the_app_again(
    checkout: Path, cache: Cache, clock: Clock, home: Path
) -> None:
    login, api = Login(), Api()
    rules_of = cli._item_rules_of(login, "", Signer(), api, home)
    rules_of(checkout, REPO, cache, False)
    clock.at = T0 + dt.timedelta(seconds=1)
    cache.keep(json.dumps({"command": HOLD}), json.dumps({"stdout": "[]", "stderr": ""}), clock.at)
    rules_of(checkout, REPO, cache, True)
    assert (login.reads, api.gets) == (2, ["/app", "/app"])


def test_s158_11_a_failed_login_or_app_read_is_not_kept(
    checkout: Path, cache: Cache, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    login, api = Login(fails=1), Api(status=403)
    rules_of = cli._item_rules_of(login, "", Signer(), api, home)
    with pytest.raises(ReleaseError, match="host's gh login, which can't be read"):
        rules_of(checkout, REPO, cache, False)
    rules_of(checkout, REPO, cache, False)
    assert login.reads == 2  # the 403 (#1314) was not kept as an answer
    rules_of(checkout, REPO, cache, False)
    assert login.reads == 2 and api.gets == ["/app", "/app"]  # the failed GET /app is read each run
    assert "the App's bot login is unknown" in capsys.readouterr().err
