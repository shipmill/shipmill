"""Spec 175, slice 5: `app-token`, `app-login` and `app-logout` run from `commands/`, no output, file or
argument gives a token away, and the session's gh helper starts the budget in `forge/`. Every key, token and
login here is made up"""

import datetime as dt
import json
import os
import shlex
import stat
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from shipmill import commands
from shipmill.commands import app__logout
from shipmill.commands.app__token import CredentialLines, TokenPrinted
from shipmill.domain.gate.app_tokens import CACHE, AppToken
from shipmill.domain.gate.person_token import UserLogin, UserToken
from shipmill.forge.app_api import Answer
from shipmill.host.app_key import Openssl
from shipmill.store.app_files import save_token
from shipmill.store.person_files import load_user_token, save_user_token
from shipmill.store.session_helpers import write_helpers

from .conftest import POLICY

REPO = "romamo/demo"
APP_ID = 123456
TOKEN = "ghs_FakeInstallationToken"
ACCESS = "ghu_FakeAccessToken"
REFRESH = "ghr_FakeRefreshToken"
KEY = "FakePrivateKeyBytes"
GET = "protocol=https\nhost=github.com\n\n"
HOUR = dt.timedelta(hours=1)

STAND_IN_GH = """#!/bin/sh
printf '%s\\n' "$@" >> "$RECORD/gh-args"
printf '%s' "$GH_TOKEN" > "$RECORD/gh-token"
echo said-by-gh
"""


@dataclass(frozen=True)
class Host:
    """A checkout, a home and a PATH whose `gh` is a stand-in"""

    root: Path
    home: Path
    fakes: Path
    record: Path
    state: Path

    def env(self) -> dict[str, str]:
        return {
            "PATH": os.pathsep.join([str(self.fakes), "/usr/bin", "/bin"]),
            "HOME": str(self.home),
            "XDG_STATE_HOME": str(self.state),
            "XDG_CACHE_HOME": str(self.home / ".cache"),
            "RECORD": str(self.record),
            "GH_TOKEN": "the-hosts-own-token",
        }

    def run(self, argv: Sequence[str], stdin: str = "") -> subprocess.CompletedProcess[str]:
        return subprocess.run(argv, input=stdin, capture_output=True, text=True, check=False, env=self.env())

    def shipmill(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
        return self.run([sys.executable, "-m", "shipmill", "--repo", str(self.root), *args], stdin)

    def cache(self) -> Path:
        return self.root / ".git" / "shipmill" / CACHE

    def keep_token(self) -> None:
        save_token(self.cache(), AppToken(TOKEN, dt.datetime.now(dt.UTC) + HOUR, REPO, APP_ID))


@pytest.fixture
def host(tmp_path: Path) -> Host:
    made = Host(*(tmp_path / name for name in ("checkout", "home", "fakes", "record", "state")))
    for folder in (made.root / ".github", made.home, made.fakes, made.record):
        folder.mkdir(parents=True)
    config = f'{POLICY}\n[agents]\nprompt = "/t"\napp_id = {APP_ID}\n'
    (made.root / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(made.root)], check=True)
    subprocess.run(["git", "-C", str(made.root), "remote", "add", "origin", f"https://github.com/{REPO}"], check=True)
    gh = made.fakes / "gh"
    gh.write_text(STAND_IN_GH, encoding="utf-8")
    gh.chmod(0o700)
    return made


@pytest.fixture
def umask_0() -> Iterator[None]:
    """No umask, so a mode on disk is the mode the code created it with"""
    old = os.umask(0)
    yield
    os.umask(old)


@pytest.mark.parametrize("name", ["app-token", "app-login", "app-logout"])
def test_s175_14_s175_16_the_three_commands_run_from_commands(name: str) -> None:
    found = commands.find([name])
    assert found is not None and found.module == name.replace("-", "__")


def test_s175_14_app_token_prints_the_token_alone(host: Host) -> None:
    host.keep_token()
    done = host.shipmill("app-token", REPO, "--app-id", str(APP_ID))
    assert (done.returncode, done.stdout, done.stderr) == (0, f"{TOKEN}\n", "")


@pytest.mark.parametrize(
    ("operation", "asked", "printed"),
    [
        ("get", GET, f"username=x-access-token\npassword={TOKEN}\n"),
        ("get", "protocol=https\nhost=gitlab.com\n\n", ""),
        ("store", GET, ""),
        ("erase", GET, ""),
    ],
)
def test_s175_14_app_token_answers_git_with_its_lines_alone(
    host: Host, operation: str, asked: str, printed: str
) -> None:
    host.keep_token()
    done = host.shipmill("app-token", REPO, "--app-id", str(APP_ID), "--git-credential", operation, stdin=asked)
    assert (done.returncode, done.stdout, done.stderr) == (0, printed, "")


@pytest.mark.parametrize(
    ("args", "said"),
    [
        ([REPO, "--app-id", str(APP_ID)], "no App private key at"),
        ([REPO, "--app-id", str(APP_ID), "--git-credential", "get"], "no App private key at"),
        ([REPO, "--app-id", str(APP_ID), "--product"], "app-token"),
        ([REPO, "--app-id", "zero"], "zero"),
        (["not-a-repo", "--app-id", str(APP_ID)], "not-a-repo"),
        ([REPO], "app-token needs owner/name and --app-id"),
        (["--check"], "isn't available here: no key at"),
        ([REPO, "--app-id", str(APP_ID), "--no-such-option"], "--no-such-option"),
    ],
)
def test_s175_14_every_failure_exits_2_with_nothing_on_stdout_and_asks_no_gh(
    host: Host, args: list[str], said: str
) -> None:
    done = host.shipmill("app-token", *args, stdin=GET)
    assert (done.returncode, done.stdout) == (2, "")
    assert said in done.stderr
    assert "the-hosts-own-token" not in done.stderr
    assert not (host.record / "gh-args").exists()  # D-14: never the host's gh login instead


def test_s175_14_a_cache_that_cant_be_read_exits_2_without_quoting_it(host: Host) -> None:
    host.cache().parent.mkdir(parents=True)
    host.cache().write_text(f'{{"token": "{TOKEN}"', encoding="utf-8")
    done = host.shipmill("app-token", REPO, "--app-id", str(APP_ID))
    assert (done.returncode, done.stdout) == (2, "")
    assert str(host.cache()) in done.stderr and TOKEN not in done.stderr


def test_s175_14_a_checkout_git_cant_read_keeps_its_token_in_the_cache_folder(host: Host) -> None:
    git = host.root / ".git"
    git.rename(host.root / "moved")
    git.write_text("no gitdir here\n", encoding="utf-8")  # git refuses it, as it does another user's checkout
    kept = host.home / ".cache" / "shipmill" / REPO / CACHE
    save_token(kept, AppToken(TOKEN, dt.datetime.now(dt.UTC) + HOUR, REPO, APP_ID))
    done = host.shipmill("app-token", REPO, "--app-id", str(APP_ID))
    assert (done.returncode, done.stdout, done.stderr) == (0, f"{TOKEN}\n", "")


def test_s175_15_each_file_that_holds_a_token_is_made_0600(host: Host, umask_0: None) -> None:
    host.keep_token()
    login = save_user_token(host.home, UserToken(APP_ID, "Iv1", UserLogin("amy"), ACCESS, None, REFRESH, None))
    assert [stat.S_IMODE(path.stat().st_mode) for path in (host.cache(), login)] == [0o600, 0o600]


def test_s175_15_a_result_that_holds_a_token_leaves_it_out_of_its_repr() -> None:
    results = (TokenPrinted("app-token", TOKEN), CredentialLines("app-token", (f"password={TOKEN}",)))
    assert [TOKEN in repr(found) for found in results] == [False, False]


def test_s175_15_openssl_is_given_the_keys_path_never_its_bytes(host: Host) -> None:
    key = host.home / "app.pem"
    key.write_text(KEY, encoding="utf-8")
    openssl = host.fakes / "openssl"
    record = shlex.quote(str(host.record / "openssl-args"))
    openssl.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {record}\necho signed\n", encoding="utf-8")
    openssl.chmod(0o700)
    assert Openssl(str(openssl)).sign(key, b"data") == b"signed\n"
    args = (host.record / "openssl-args").read_text(encoding="utf-8")
    assert str(key) in args and KEY not in args


@pytest.fixture
def helper(host: Host) -> Path:
    """The gh a session finds first on its PATH, with a token already kept"""
    host.keep_token()
    absent = host.home / "absent.pem"
    folder = host.root.parent / "bin"
    return write_helpers(folder, Path(sys.executable), host.root, REPO, APP_ID, absent, host.fakes / "gh").gh


def test_s175_16_the_gh_helper_starts_the_budget_in_forge_and_calls_gh(host: Host, helper: Path) -> None:
    text = helper.read_text(encoding="utf-8")
    assert "shipmill.forge.budget" in text and "github_budget" not in text
    done = host.run([str(helper), "api", "user"])
    assert (done.returncode, done.stdout) == (0, "said-by-gh\n"), done.stderr
    args = (host.record / "gh-args").read_text(encoding="utf-8").split()
    assert [word for word in args if word != "--include"] == ["api", "user"]  # the budget reads the headers
    assert (host.record / "gh-token").read_text(encoding="utf-8") == TOKEN


def test_s175_15_the_helper_leaves_no_token_in_an_argument_a_ledger_line_or_its_output(
    host: Host, helper: Path
) -> None:
    done = host.run([str(helper), "api", "user"])
    written = [path for path in host.state.rglob("*") if path.is_file()]
    assert any("calls" in path.parts for path in written)  # the call has its ledger line
    said = [done.stdout, done.stderr, helper.read_text(encoding="utf-8")]
    said += [path.read_text(encoding="utf-8") for path in (*written, host.record / "gh-args")]
    assert [text for text in said if TOKEN in text] == []


STORED = {  # the file as 0.422.0 wrote it
    "app_id": APP_ID,
    "client_id": "Iv23liFakeClientId",
    "login": "OctoCat",
    "access_token": ACCESS,
    "expires_at": "2026-11-01T20:00:00+00:00",
    "refresh_token": REFRESH,
    "refresh_token_expires_at": "2027-05-04T12:00:00+00:00",
}


class Revokes:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, method: str, url: str, headers: Mapping[str, str], data: bytes | None) -> Answer:
        self.sent.append(f"{method} {url}")
        return Answer(204, "")


def test_s175_16_a_login_stored_before_the_move_is_read_and_removed(host: Host) -> None:
    path = host.home / ".config" / "shipmill" / f"user-{APP_ID}-octocat.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(STORED, indent=2) + "\n", encoding="utf-8")
    found = load_user_token(path)
    assert (str(found.login), found.access_token, found.refresh_token) == ("OctoCat", ACCESS, REFRESH)
    save_user_token(host.home, found)
    assert json.loads(path.read_text(encoding="utf-8")) == STORED  # and written back the same
    web = Revokes()
    place = app__logout.Place(environ={"SHIPMILL_APP_CLIENT_SECRET": "made-up"}, home=host.home, web=web)
    gone = app__logout.run(["--repo", str(host.root), "OctoCat"], place)
    assert gone.revoked and not path.exists()
    assert web.sent == ["DELETE https://api.github.com/applications/Iv23liFakeClientId/token"]


def test_s175_15_app_logout_as_a_process_says_neither_token(host: Host) -> None:
    path = host.home / ".config" / "shipmill" / f"user-{APP_ID}-octocat.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(STORED), encoding="utf-8")
    done = host.shipmill("app-logout", "OctoCat")  # without the client secret nothing is sent
    assert done.returncode == 1 and not path.exists()
    assert ACCESS not in done.stdout + done.stderr and REFRESH not in done.stdout + done.stderr
