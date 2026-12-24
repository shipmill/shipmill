"""Spec 112, A person's read commands read as the App: with [agents] app_id, `status` (every
form) and `product plans` give each gh read and script (`goals report` is test_goals_report.py's)
they run spec 093's read token in that one command's environment, and say whose reads they
were on stderr (S-112-17 to S-112-21), and the docs name them (S-112-24). No test reaches the
network: GitHub is TickApi, each read a recorded fake"""

import datetime as dt
import json
import os
import re
import stat
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from shipmill import commands
from shipmill.agent_marker import marked
from shipmill.app import TICK_CACHE, Answer, Identity
from shipmill.cli import main
from shipmill.commands import entry, status
from shipmill.commands.state_triage import Asked as TriageAsked
from shipmill.commands.state_triage import Triage
from shipmill.commands.state_watch import Asked as WatchAsked
from shipmill.commands.state_watch import Config as WatchConfig
from shipmill.commands.state_watch import Watched
from shipmill.commands.status import LoginOf
from shipmill.forge import gh_call, person_reads
from shipmill.forge.person_reads import PersonReads
from shipmill.gate import state_dir
from shipmill.gitrepo import Git
from shipmill.store.gate_job import host_run
from shipmill.store.origin_head import state_folder

from . import writes as wt
from .conftest import guarded_home
from .test_answer import QUESTION, at
from .test_app import APP_ID, BOT, BOT_PATH, REPO, FakeSigner
from .test_app_gh import WITH_APP, Host, checkout
from .test_app_token import FAKE_GH, MintApi, executable
from .test_s169_status import NEEDED
from .test_s169_status import Reads as StatusReads
from .test_s169_status import checkout as status_checkout
from .test_s169_status import host as status_host
from .test_tick_read import TICK, TickApi

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "token-1"  # TickApi's first token
NO_APP = '[agents]\nprompt = "/t"\n'
FORMS: tuple[tuple[str, ...], ...] = (
    ("status",),
    ("status", "--rows"),
    ("status", "--json"),
)


class ReadApi(TickApi):
    """TickApi, plus the App's bot user, which status reads for the App's questions"""

    def get(self, path: str, token: str | None) -> Answer:
        if path == BOT_PATH:
            self.calls.append((path, token))
            return Answer(200, json.dumps({"login": "demo-agent[bot]", "id": 987654, "type": "Bot"}))
        return super().get(path, token)


def api(**changes: object) -> ReadApi:
    return ReadApi(now=dt.datetime.now(dt.UTC), **changes)  # type: ignore[arg-type]


@dataclass
class Reads(StatusReads):
    """Each read status makes in its process (the watch, its host sections, triage) and each gh call,
    with the environment its children run with: the read token's, or None for this process's own"""

    runs: list[tuple[list[str], dict[str, str] | None]] = field(default_factory=list)

    def placed(self, cmd: list[str]) -> None:
        env = gh_call.placed(None)
        self.runs.append((cmd, None if env is None else dict(env)))

    def watch(self, asked: WatchAsked, top: Path, now: dt.datetime, config: WatchConfig | None) -> Watched:
        self.placed(["state", "watch"])
        return super().watch(asked, top, now, config)

    def triage(self, asked: TriageAsked, top: Path, now: dt.datetime) -> Triage:
        self.placed(["state", "triage"])
        return super().triage(asked, top, now)

    def answer(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.placed(list(cmd))
        return super().answer(cmd)

    def github(self) -> list[dict[str, str] | None]:
        """The environment of each GitHub read"""
        return [env for _, env in self.runs]


def repo(tmp_path: Path, config: str | None = WITH_APP) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    return status_checkout(tmp_path / "repo", None if config is None else NEEDED + config, repo=REPO)


def as_app(app_id: int, key: Path) -> Identity:
    return Identity(app_id, BOT.removesuffix("[bot]"), 99, key)


def home(tmp_path: Path, key: bool = True) -> Path:
    """The person's home, holding the App's key at its default path when key"""
    found = tmp_path / "home"
    folder = found / ".config" / "shipmill"
    folder.mkdir(parents=True)
    if key:
        path = folder / f"app-{APP_ID}.pem"
        path.write_text("not a real key\n", encoding="utf-8")
        path.chmod(0o600)
    return found


def argv(root: Path, form: Sequence[str]) -> list[str]:
    return ["--repo", str(root), *(str(root) if part == "{root}" else part for part in form)]


def cli(
    root: Path,
    form: Sequence[str],
    reads: Reads,
    github: ReadApi,
    at_home: Path,
    environ: Mapping[str, str] | None = None,
) -> int:
    """status in form, its reads settled as a person's are (spec 112) with this App, home and environment,
    its stdout and stderr written to this process's, and its exit code"""

    def settle(top: Path, repo: str) -> PersonReads:
        given = environ if environ is not None else {"PATH": os.environ.get("PATH", "")}
        return person_reads.settled(top, repo, state_folder(top), given, at_home, github, FakeSigner())

    def apps(repo: str, state: Path | None, home: Path) -> tuple[Callable[[int, Path], Identity], LoginOf]:
        return as_app, lambda app_id, key: BOT

    host = status_host(at_home.parent, reads, home=at_home, settle=settle, apps=apps)
    found = commands.find(argv(root, form))
    assert found is not None
    module = SimpleNamespace(HELP=status.HELP, run=lambda words: status.run(words, host))
    return entry.execute(found, sys.stdout, sys.stderr, load=lambda name: cast(commands.Command, module))


def beside_checks(out: str) -> object:
    """status's answer but this host's checks, whose github app check reads the App's key where the host has
    it; its text, or its JSON without them"""
    if not out.startswith("{"):
        return out
    found = json.loads(out)
    found.pop("checks", None)
    return found


def reads_lines(err: str) -> list[str]:
    return [line for line in err.splitlines() if line.startswith("reads as")]


@pytest.mark.parametrize("form", FORMS)
def test_s112_17_every_gh_read_and_script_gets_the_read_token(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], form: tuple[str, ...]
) -> None:
    root = repo(tmp_path)
    reads = Reads()
    cli(root, form, reads, api(), home(tmp_path))
    found = reads.github()
    assert found, "the command ran no read"
    assert all(env is not None and env["GH_TOKEN"] == TOKEN for env in found)
    # any other process (launchctl, sysctl) never sees it: each runs with this process's own environment
    assert status.Host().run is host_run
    assert reads_lines(capsys.readouterr().err) == [f"reads as app {APP_ID}"]


@pytest.mark.parametrize("form", FORMS)
def test_s112_18_the_login_reads_apart_and_os_environ_gains_no_token(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], form: tuple[str, ...]
) -> None:
    root = repo(tmp_path)
    reads = Reads()
    before = os.environ.get("GH_TOKEN")
    cli(root, form, reads, api(), home(tmp_path))
    assert os.environ.get("GH_TOKEN") == before
    assert TOKEN not in os.environ.values()
    assert not any(cmd[:3] == ["gh", "api", "user"] for cmd, _ in reads.runs)  # host_login reads it, as before


@dataclass
class DecisionGh:
    """gh as `decision answer`'s `shipmill gh` runs it: the viewer, an open issue #7 with the
    App's needs-decision question, then the comment's URL; each environment is kept"""

    envs: list[dict[str, str]] = field(default_factory=list)
    calls: list[list[str]] = field(default_factory=list)
    relay: str | None = None  # the answer posted, read back from its body file

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        self.calls.append(args)
        self.envs.append(dict(env))
        if args[:2] == ["api", "graphql"]:
            return 0, f"{BOT}\n"
        if args[:2] == ["api", "--paginate"]:
            rows = [(BOT, "NONE", marked(QUESTION), at(1))]
            if self.relay is not None:
                rows.append((BOT, "NONE", self.relay, at(2)))
            if ".user.type" not in args[-1]:  # answer's read
                return 0, "".join(json.dumps(list(row)) + "\n" for row in rows)
            # the label's guard reads triage.REST_COMMENT's fields: the id, the times, the type
            return 0, "".join(json.dumps([*row[:3], i + 1, row[3], row[3], "Bot"]) + "\n" for i, row in enumerate(rows))
        if wt.step(args) == wt.COMMENT:  # spec 158 section 11: the relay's create, answered as GitHub does
            self.relay = wt.body_of(args)
            return 0, wt.comment_answer("o/r", 7, self.relay, BOT)
        if args[0] == "api":
            issue = {"state": "open", "labels": [{"name": "needs-decision"}], "body": "", "created_at": at(0)}
            return 0, json.dumps(issue)
        return 0, "https://github.com/o/r/issues/7#issuecomment-1\n"


def test_s112_18_decision_answers_move_writes_with_no_read_token(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    (tmp_path / "record").mkdir()
    answer_host = Host(fakes, tmp_path / "record", guarded_home(tmp_path / "home"))
    root = checkout(tmp_path, WITH_APP)
    key = answer_host.home / ".config" / "shipmill" / f"app-{APP_ID}.pem"
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text("not a real key\n", encoding="utf-8")
    key.chmod(0o600)
    gh = DecisionGh()
    github = MintApi(expires_from=dt.datetime.now(dt.UTC))
    before = os.environ.get("GH_TOKEN")
    code = main(
        ["--repo", str(root), "decision", "answer", "7", "1", "--by", "amy"],
        api=github,
        signer=FakeSigner(),
        environ=answer_host.env(),
        home=answer_host.home,
        gh_capture=gh,
        login=lambda: "amy",
    )
    assert code == 0
    assert any(wt.step(call) == wt.COMMENT for call in gh.calls)  # the move was written
    # the move writes with the session's token, spec 004's, and settles no read token: none is
    # asked with the tick's table or cached, and os.environ gains none
    assert github.posts and all(body.get("permissions") != TICK for _, _, body in github.posts)
    assert not (state_dir(Git(root)) / TICK_CACHE).exists()
    assert os.environ.get("GH_TOKEN") == before
    assert reads_lines(capsys.readouterr().err) == []


def test_s112_19_asked_with_the_tick_table_over_tick_repos_and_cached_with_the_tick(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo(tmp_path)
    github, at_home = api(), home(tmp_path)
    cli(root, ("status", "--json"), Reads(), github, at_home)
    [(path, body)] = github.posts
    assert path == "/app/installations/55/access_tokens"
    assert body["permissions"] == TICK
    assert body["repositories"] == ["demo"]  # tick_repos: the repo alone without [product]
    cache = state_dir(Git(root)) / TICK_CACHE
    assert stat.S_IMODE(cache.stat().st_mode) == 0o600
    # S-093-6's reuse rule: the next read command, or a gate of the checkout, reuses it
    again = Reads()
    cli(root, ("status",), again, github, at_home)
    assert len(github.posts) == 1
    assert all(env is not None and env["GH_TOKEN"] == TOKEN for env in again.github())
    capsys.readouterr()


@pytest.mark.parametrize("form", FORMS)
def test_s112_19_the_token_never_reaches_stdout_stderr_or_a_processs_arguments(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], form: tuple[str, ...]
) -> None:
    root = repo(tmp_path)
    reads = Reads()
    cli(root, form, reads, api(), home(tmp_path))
    said = capsys.readouterr()
    assert TOKEN not in said.out and TOKEN not in said.err
    assert not any(TOKEN in part for cmd, _ in reads.runs for part in cmd)


@pytest.mark.parametrize("form", FORMS)
def test_s112_20_one_reads_as_line_and_the_same_stdout_as_app_as_host_and_without_app(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], form: tuple[str, ...]
) -> None:
    root = repo(tmp_path / "app")
    as_app = cli(root, form, Reads(), api(), home(tmp_path / "app"))
    app_said = capsys.readouterr()
    assert reads_lines(app_said.err) == [f"reads as app {APP_ID}"]
    # no key on this host and no token cached: the host, saying why
    (state_dir(Git(root)) / TICK_CACHE).unlink()
    fell_back = Reads()
    as_host = cli(root, form, fell_back, api(), home(tmp_path / "keyless", key=False))
    host_said = capsys.readouterr()
    key = tmp_path / "keyless" / "home" / ".config" / "shipmill" / f"app-{APP_ID}.pem"
    [line] = reads_lines(host_said.err)
    assert line.startswith("reads as host: ") and str(key) in line
    assert all(env is None for _, env in fell_back.runs)
    assert (as_host, beside_checks(host_said.out)) == (as_app, beside_checks(app_said.out))
    # the same config without app_id: no reads as line, and no mint
    root = repo(tmp_path / "plain", NO_APP)  # status reads the config committed at origin/HEAD (#3237)
    github = api()
    plain = Reads()
    cli(root, form, plain, github, home(tmp_path / "plain"))
    plain_said = capsys.readouterr()
    assert reads_lines(plain_said.err) == []
    assert github.posts == [] and all(env is None for _, env in plain.runs)


@pytest.mark.parametrize("form", FORMS)
def test_s112_21_a_failed_mint_reads_as_the_host_with_the_same_stdout_and_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], form: tuple[str, ...]
) -> None:
    root = repo(tmp_path)
    at_home = home(tmp_path)
    as_app = cli(root, form, Reads(), api(), at_home)
    app_said = capsys.readouterr()
    (state_dir(Git(root)) / TICK_CACHE).unlink()  # so the next one mints again
    refused = Reads()
    broader = api(answer={"permissions": dict(TICK, contents="write")})  # GitHub answers a broader token
    code = cli(root, form, refused, broader, at_home)
    said = capsys.readouterr()
    assert (code, said.out) == (as_app, app_said.out)
    assert all(env is None for _, env in refused.runs)
    [line] = reads_lines(said.err)
    assert re.fullmatch(r"reads as host: [^\n]*contents: write, broader[^\n]*", line)
    assert not (state_dir(Git(root)) / TICK_CACHE).exists()  # a refused token is never cached


def test_s112_21_a_component_whose_product_lists_another_owner_reads_as_the_host(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo(tmp_path, WITH_APP + '\n[product]\nrepos = ["elsewhere/web"]\n')
    reads = Reads()
    cli(root, ("status",), reads, api(), home(tmp_path))
    assert reads_lines(capsys.readouterr().err) == ["reads as host: the product lists elsewhere/web of another owner"]
    assert all(env is None for _, env in reads.runs)


# proves: S-112-24
def test_s112_24_install_md_and_product_intake_name_the_read_commands() -> None:
    install = " ".join((ROOT / "docs" / "install.md").read_text(encoding="utf-8").split())
    for command in (
        "`shipmill status`",
        "`shipmill gate --dry-run --walk`",
        "`shipmill goals report`",
        "`shipmill product plans`",
    ):
        assert command in install
    assert "read as the App with that same read-only token" in install
    skill = (ROOT / "skills" / "product-intake" / "SKILL.md").read_text(encoding="utf-8")
    [step] = [line for line in skill.splitlines() if line.startswith("**PROJECT_START_DUE")]
    assert "`shipmill goals report <owner/repo>`" in step and "`shipmill product plans <owner/repo>`" in step
    assert "never a script path" in step
