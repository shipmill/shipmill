"""Spec 012: `shipmill app-token` with no checkout, and `shipmill gh`, which runs gh as the
repo's App when [agents] app_id is set and as the host's login when it isn't. No test
reaches the network: GitHub is MintApi and openssl FakeSigner"""

import datetime as dt
import io
import json
import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import question_family
from shipmill.agent_marker import PAIR, marked
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_tokens import CACHE
from shipmill.errors import ReleaseError
from shipmill.forge.gh_merge import named_repo
from shipmill.host.git import Git, state_dir
from shipmill.operations import Code, Refused
from shipmill.store.app_files import cache_outside, load_token

from . import questions, threads
from .conftest import TEMPLATES, guarded_home
from .gh_main import main
from .test_app import APP_ID, BOT, GRANTED, REPO, FakeSigner, key_file
from .test_app_token import FAKE_GH, MintApi, executable
from .test_gate import write_config

ORIGIN_ELSEWHERE = "https://github.com/romamo/elsewhere.git"
# the origin lines a pull request's body carries outside a gate session (spec 119): a person by hand
HAND = "Shipmill-Session: none\nShipmill-Origin: hand"


@dataclass
class Runner:
    """Stands in for gh: records each argv and env, answers with code"""

    code: int = 7
    calls: list[tuple[list[str], dict[str, str]]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> int:
        self.calls.append((list(argv), dict(env)))
        return self.code


@dataclass(frozen=True)
class Host:
    fakes: Path  # holds the gh on PATH
    record: Path
    home: Path

    @property
    def gh(self) -> str:
        return str(self.fakes / "gh")

    def env(self, **extra: str) -> dict[str, str]:
        path = os.pathsep.join([str(self.fakes), "/usr/bin", "/bin"])
        # spec 155: gh's calls record in the test's own host state, never the host's
        state = str(self.record.parent / "host-state")
        return {"PATH": path, "RECORD": str(self.record), "XDG_STATE_HOME": state, **extra}


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record = tmp_path / "record"
    record.mkdir()
    return Host(fakes, record, guarded_home(tmp_path / "home"))


def _init(tree: Path, origin: str) -> None:
    subprocess.run(["git", "init", "-q", str(tree)], check=True)
    Git(tree).run("remote", "add", "origin", origin)


def checkout(tmp_path: Path, config: str | None, origin: str = f"https://github.com/{REPO}.git") -> Path:
    """A new checkout whose origin is origin: a copy of the session's one per origin (#3137)"""
    root = tmp_path / "demo"
    root.mkdir()
    TEMPLATES.copy(root, ("test_app_gh.checkout", origin), lambda tree: _init(tree, origin))
    if config is not None:
        write_config(root, config)
    return root


def default_branch(root: Path, files: Mapping[str, str] | None = None) -> None:
    """origin/HEAD at a commit holding files, so `shipmill gh pr create` reads the default
    branch's docs/product.md (S-055-17) locally rather than asking the GitHub origin with `git
    ls-remote`, which a test must not reach; the work tree is left as it is"""
    git = Git(root, "t", "t@example.com")
    for name, text in (files or {}).items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        git.run("add", "--", name)
    git.run("commit", "-q", "--allow-empty", "-m", "base")
    git.run("update-ref", "refs/remotes/origin/main", "HEAD")
    git.run("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")


WITH_APP = f'[agents]\nprompt = "/t"\napp_id = {APP_ID}\n'


def gh(root: Path, args: list[str], host: Host, api: MintApi, runner: Runner, **env: str) -> int:
    return main(
        ["--repo", str(root), "gh", *args],
        api=api,
        signer=FakeSigner(),
        environ=host.env(**env),
        home=host.home,
        gh_runner=runner,
    )


def outside(tmp_path: Path) -> Path:
    folder = tmp_path / "nowhere"
    folder.mkdir()
    assert not Git(folder).ok("rev-parse", "--git-dir")  # not in any checkout
    return folder


def token_args(root: Path, tmp_path: Path) -> list[str]:
    return ["--repo", str(root), "app-token", REPO, "--app-id", str(APP_ID), "--app-key", str(key_file(tmp_path))]


# S-012-1


@pytest.mark.parametrize("xdg", [True, False])
def test_s012_1_app_token_outside_a_checkout_caches_under_the_xdg_cache(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str], xdg: bool
) -> None:
    folder = outside(tmp_path)
    environ = {"XDG_CACHE_HOME": str(tmp_path / "xdg")} if xdg else {}
    api = MintApi(expires_from=dt.datetime.now(dt.UTC))
    assert main(token_args(folder, tmp_path), api=api, signer=FakeSigner(), environ=environ, home=host.home) == 0
    assert capsys.readouterr() == ("token-1\n", "")
    base = tmp_path / "xdg" if xdg else host.home / ".cache"
    cache = base / "shipmill" / "romamo" / "demo" / CACHE
    assert stat.S_IMODE(cache.stat().st_mode) == 0o600
    assert [p.name for p in cache.parent.iterdir()] == [CACHE]
    assert json.loads(cache.read_text(encoding="utf-8"))["repository"] == REPO
    # the same reuse rule: a second call asks GitHub nothing more
    assert main(token_args(folder, tmp_path), api=api, signer=FakeSigner(), environ=environ, home=host.home) == 0
    assert capsys.readouterr().out == "token-1\n"
    assert len(api.posts) == 1


def test_s012_1_an_empty_xdg_cache_home_means_the_home_cache(tmp_path: Path) -> None:
    home = tmp_path / "home"
    assert cache_outside(REPO, {"XDG_CACHE_HOME": ""}, home) == home / ".cache" / "shipmill" / "romamo" / "demo" / CACHE


def test_s012_1_inside_a_checkout_the_cache_is_spec_004s(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, None)
    environ = {"XDG_CACHE_HOME": str(tmp_path / "xdg")}
    api = MintApi(expires_from=dt.datetime.now(dt.UTC))
    assert main(token_args(root, tmp_path), api=api, signer=FakeSigner(), environ=environ, home=host.home) == 0
    assert capsys.readouterr().out == "token-1\n"
    assert load_token(state_dir(Git(root)) / CACHE) is not None
    assert not (tmp_path / "xdg").exists()


@pytest.mark.parametrize(
    ("repo", "environ", "message"),
    [
        ("../demo", {}, "owner/name of letters"),
        ("romamo/..", {}, "owner/name of letters"),
        ("rom amo/demo", {}, "owner/name of letters"),
        (REPO, {"XDG_CACHE_HOME": "relative/cache"}, "XDG_CACHE_HOME must be an absolute path"),
    ],
)
def test_s012_1_the_cache_path_never_leaves_the_cache_folder(
    tmp_path: Path, repo: str, environ: dict[str, str], message: str
) -> None:
    with pytest.raises(ReleaseError, match=message):
        cache_outside(repo, environ, tmp_path)


def test_a_missing_repo_folder_is_refused(tmp_path: Path, host: Host) -> None:
    with pytest.raises(ReleaseError, match="is not a folder"):
        main(token_args(tmp_path / "typo", tmp_path), api=MintApi(), signer=FakeSigner(), environ={}, home=host.home)


# S-012-2


def test_s012_2_gh_runs_with_exactly_its_arguments_and_origins_token(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, WITH_APP)
    default_branch(root)
    key_file(tmp_path)
    args = ["pr", "review", "7", "--comment", "--body", "two words", "--", "--repo", "x/y", "--app-key", "k", "-h"]
    api = MintApi()
    runner = Runner()
    assert gh(root, ["--app-key", str(tmp_path / "app.pem"), *args], host, api, runner) == 7
    [(argv, env)] = runner.calls
    # past `--` nothing is read as a flag; the body ends with the agent marker (spec 050)
    assert argv == [host.gh, *args[:5], f"two words\n\n{PAIR}", *args[6:]]
    assert env["GH_TOKEN"] == "token-1"
    assert env["PATH"] == host.env()["PATH"]
    [(_, _, body)] = api.posts
    assert body["repositories"] == ["demo"]
    assert capsys.readouterr() == ("", "")  # the token never reaches output


@pytest.mark.parametrize(
    "flag",
    [["-R", REPO], ["--repo", REPO], [f"--repo={REPO}"], [f"-R{REPO}"], [f"-R={REPO}"], ["-R", f"github.com/{REPO}"]],
)
def test_s012_2_the_token_is_limited_to_the_repo_gh_names(tmp_path: Path, host: Host, flag: list[str]) -> None:
    root = checkout(tmp_path, WITH_APP, origin=ORIGIN_ELSEWHERE)
    key_file(tmp_path)
    args = ["issue", "edit", "250", *flag, "--add-label", "ready"]
    api = MintApi()
    runner = Runner()
    assert gh(root, ["--app-key", str(tmp_path / "app.pem"), *args], host, api, runner) == 7
    [(argv, env)] = runner.calls
    assert argv == [host.gh, *args]
    assert env["GH_TOKEN"] == "token-1"
    assert [path for path, _ in api.calls][:2] == ["/app", f"/repos/{REPO}/installation"]


def test_s012_2_the_default_key_and_an_empty_gh_token_replaced(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    key = host.home / ".config" / "shipmill" / f"app-{APP_ID}.pem"
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text("not a real key\n", encoding="utf-8")
    key.chmod(0o600)
    runner = Runner(code=0)
    assert gh(root, ["api", "user"], host, MintApi(), runner, GH_TOKEN="") == 0
    [(argv, env)] = runner.calls
    assert (argv, env["GH_TOKEN"]) == ([host.gh, "api", "user"], "token-1")


def test_s012_2_the_real_gh_on_path_gets_the_token_and_its_code_is_shipmills(tmp_path: Path, host: Host) -> None:
    """End to end through subprocess: the fake gh records its arguments and GH_TOKEN, exits 7"""
    root = checkout(tmp_path, WITH_APP)
    key_file(tmp_path)
    args = ["pr", "comment", "1", "--body", "it's -R x"]
    code = main(
        ["--repo", str(root), "gh", "--app-key", str(tmp_path / "app.pem"), *args],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
    )
    assert code == 7
    sent = [*args[:-1], f"{args[-1]}\n\n{PAIR}"]  # spec 050
    assert (host.record / "gh-args").read_text() == "".join(f"{a}\n" for a in sent)
    assert (host.record / "gh-token").read_text() == "token-1"


def test_s012_2_a_repo_flag_off_github_is_refused(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    runner = Runner()
    with pytest.raises(ReleaseError, match="owner/name on github.com"):
        gh(root, ["pr", "list", "-R", "ghe.example.com/a/b"], host, MintApi(), runner)
    assert runner.calls == []


@pytest.mark.parametrize(
    ("args", "repo"),
    [
        (["pr", "list"], None),
        (["pr", "list", "-R", "a/one", "--repo", "a/two"], "a/two"),  # the last, as gh takes it
        (["api", "--", "-R", "a/b"], None),
        (["pr", "list", "-Ra/b"], "a/b"),
    ],
)
def test_s012_2_named_repo_reads_only_the_repo_flag(args: list[str], repo: str | None) -> None:
    assert named_repo(args) == repo


def test_s012_2_a_repo_flag_without_a_value_is_refused() -> None:
    with pytest.raises(ReleaseError, match="needs a repo"):
        named_repo(["pr", "list", "-R"])


# S-012-3


def _no_permission() -> MintApi:
    return MintApi(permissions={k: v for k, v in GRANTED.items() if k != "issues"})


@pytest.mark.parametrize(
    ("key_mode", "api", "cause", "fix"),
    [
        (None, MintApi(), "no App private key at", "download it from the App's settings"),
        (0o644, MintApi(), "readable by group or others", "chmod 600"),
        (0o600, MintApi(installed=False), "app demo-agent is not installed on romamo/demo", f"app-install {REPO}"),
        (0o600, _no_permission(), "lacks these permissions: Issues: write", "grant them in the App's settings"),
    ],
)
def test_s012_3_a_failure_to_get_the_token_exits_2_and_never_runs_gh(
    tmp_path: Path, host: Host, key_mode: int | None, api: MintApi, cause: str, fix: str
) -> None:
    root = checkout(tmp_path, WITH_APP)
    key = tmp_path / "app.pem" if key_mode is None else key_file(tmp_path, key_mode)
    runner = Runner()
    with pytest.raises(ReleaseError) as raised:  # cli.run prints it and exits 2
        gh(root, ["--app-key", str(key), "issue", "comment", "1", "--body", "x"], host, api, runner)
    assert cause in str(raised.value)
    assert fix in str(raised.value)
    assert runner.calls == []
    assert api.posts == []


def test_s012_3_the_exit_code_is_2(tmp_path: Path, host: Host) -> None:
    """Through `python -m shipmill`, a missing key exits 2 and gh never runs"""
    root = checkout(tmp_path, WITH_APP)
    env = {**host.env(), "HOME": str(host.home)}
    done = subprocess.run(
        [sys.executable, "-m", "shipmill", "--repo", str(root), "gh", "pr", "list"],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert done.returncode == 2
    assert "no App private key" in done.stderr
    assert not (host.record / "gh-args").exists()


# S-012-4


@pytest.mark.parametrize(
    "config",
    [None, '[agents]\nprompt = "/t"\n', "[release]\n", "outside"],
)
def test_s012_4_without_app_id_gh_runs_as_the_host_with_no_gh_token_and_no_mint(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str], config: str | None
) -> None:
    root = outside(tmp_path) if config == "outside" else checkout(tmp_path, config)
    api = MintApi()
    signer = FakeSigner()
    runner = Runner()
    # a read: spec 037 refuses a write here, and S-012-4 still holds for a read
    args = ["issue", "view", "250", "-R", REPO, "--json", "body", "--", "--app-key", "x"]
    code = main(
        ["--repo", str(root), "gh", *args],
        api=api,
        signer=signer,
        environ=host.env(GH_TOKEN=""),
        home=host.home,
        gh_runner=runner,
    )
    assert code == 7
    [(argv, env)] = runner.calls
    assert argv == [host.gh, *args]
    assert "GH_TOKEN" not in env
    assert (api.calls, api.posts, signer.signed) == ([], [], [])
    assert capsys.readouterr() == ("", "")


def test_without_app_id_a_callers_own_gh_token_is_left_as_it_is(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, None)
    runner = Runner()
    assert gh(root, ["auth", "status"], host, MintApi(), runner, GH_TOKEN="the-callers") == 7
    assert runner.calls[0][1]["GH_TOKEN"] == "the-callers"


def broken(root: Path) -> Path:
    """The checkout as a worktree whose main repo is gone: git can't read it"""
    shutil.rmtree(root / ".git")
    (root / ".git").write_text(f"gitdir: {root.parent / 'gone'}\n", encoding="utf-8")
    assert not Git(root).ok("rev-parse", "--show-toplevel")
    return root


def test_s012_3_a_checkout_git_cant_read_never_runs_gh_as_the_host(tmp_path: Path, host: Host) -> None:
    """A worktree whose main repo is gone (or one git calls of dubious ownership) still sets
    app_id; git failing there must not read as "no checkout", which would write as the person"""
    root = broken(checkout(tmp_path, WITH_APP))
    runner = Runner()
    with pytest.raises(ReleaseError, match="git can't read the checkout"):
        gh(root / ".github", ["issue", "comment", "1", "-R", REPO, "--body", "x"], host, MintApi(), runner)
    assert runner.calls == []


def test_without_app_id_a_checkout_git_cant_read_runs_gh_as_the_host(tmp_path: Path, host: Host) -> None:
    root = broken(checkout(tmp_path, '[agents]\nprompt = "/t"\n'))
    runner = Runner()
    assert gh(root, ["pr", "list"], host, MintApi(), runner) == 7
    assert "GH_TOKEN" not in runner.calls[0][1]


def test_without_app_id_an_app_key_is_refused(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, None)
    runner = Runner()
    with pytest.raises(ReleaseError, match="no \\[agents\\] app_id"):
        gh(root, ["--app-key", "k.pem", "pr", "list"], host, MintApi(), runner)
    assert runner.calls == []


# the passthrough


@pytest.mark.parametrize("args", [[], ["--help"], ["--version"], ["-R"], ["gh", "--repo", "x"]])
def test_every_argument_after_gh_goes_to_gh(tmp_path: Path, host: Host, args: list[str]) -> None:
    root = checkout(tmp_path, '[agents]\nprompt = "/t"\nidentity = "host"\n')  # spec 037: the repo allows any
    runner = Runner()
    assert gh(root, args, host, MintApi(), runner) == 7
    assert runner.calls[0][0] == [host.gh, *args]


# #1491: a relayed decision names the person in a code span, so it emails nobody (D-61)

# spec 160: a relay is its marker under its visible line, which names the person in a code span
BARE_RELAY = f"{question_family.relay_pair(REPO, by='romamo', option=1)}\n\nRelayed by Claude Code."
# #1947: the maintainer's needs-decision question on item 5, one comment as shipmill gh reads it
ASKED_ROW = json.dumps(
    ["romamo", "OWNER", questions.question("which one?"), 1, "2026-11-01T10:00:00Z", "2026-11-01T10:00:00Z", "User"]
)


def _comment_args(tmp_path: Path, how: str, body: str) -> tuple[list[str], io.StringIO | None]:
    """A comment posting body, given as how says: inline, from a file, or from stdin"""
    if how == "body":
        return ["issue", "comment", "5", "--body", body], None
    if how == "file":
        path = tmp_path / "relay.md"
        path.write_text(body, encoding="utf-8")
        return ["pr", "comment", "5", "--body-file", str(path)], None
    if how == "stdin":
        return ["pr", "comment", "5", "-F", "-"], io.StringIO(body)
    if how == "close":
        return ["pr", "close", "5", "--comment", body], None
    return ["api", f"repos/{REPO}/issues/5/comments", "-f", f"body={body}"], None


@pytest.mark.parametrize("how", ["body", "file", "stdin", "close", "api"])
@pytest.mark.parametrize("lead", ["", "\n\n  "])
def test_1491_a_relay_naming_its_person_bare_exits_2_before_github(
    tmp_path: Path, host: Host, how: str, lead: str
) -> None:
    root = checkout(tmp_path, WITH_APP)
    key_file(tmp_path)
    args, stdin = _comment_args(tmp_path, how, lead + BARE_RELAY)
    api = MintApi()
    runner = Runner()
    # S-150-13: a relay by hand is refused, by RELAY_BY_OPERATION, before a token or gh
    with pytest.raises(Refused) as raised:
        main(
            ["--repo", str(root), "gh", "--app-key", str(tmp_path / "app.pem"), *args],
            api=api,
            signer=FakeSigner(),
            environ=host.env(),
            home=host.home,
            gh_runner=runner,
            stdin=stdin,
        )
    assert [r.code for r in raised.value.refusals] == [Code.RELAY_BY_OPERATION]
    assert (runner.calls, api.posts) == ([], [])  # no token minted, gh never ran


def test_1491_a_relay_naming_its_person_bare_is_refused_as_the_host_too(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, '[agents]\nprompt = "/t"\nidentity = "host"\n')
    runner = Runner()
    with pytest.raises(Refused, match="a relay is written by its operation"):
        gh(root, ["issue", "comment", "5", "--body", BARE_RELAY], host, MintApi(), runner)
    assert runner.calls == []


@pytest.mark.parametrize("how", ["body", "file", "stdin", "close", "api"])
@pytest.mark.parametrize(
    "body",
    [
        # a header alone, a question, and a decided comment go through their operations (S-150-12, S-150-13)
        "Thanks `@romamo`.\n\nDecision by @romamo, relayed by Claude Code",  # not a relay: its first line isn't
        "Thanks `@romamo`, taken up below",
    ],
)
def test_1491_a_comment_whose_first_line_is_no_relay_still_posts(
    tmp_path: Path, host: Host, how: str, body: str
) -> None:
    root = checkout(tmp_path, WITH_APP)
    key_file(tmp_path)
    args, stdin = _comment_args(tmp_path, how, body)
    runner = Runner(code=0)
    code = main(
        ["--repo", str(root), "gh", "--app-key", str(tmp_path / "app.pem"), *args],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=runner,
        gh_feed=lambda argv, env, fed: runner(argv, env),
        gh_capture=lambda argv, env: (0, f"{ASKED_ROW}\n"),  # S-030-25's item and #1947's question, no advisory
        stdin=stdin,
    )
    assert code == 0
    assert len(runner.calls) == 1


def test_only_repo_may_come_before_gh(tmp_path: Path, host: Host) -> None:
    for argv in (["--", "gh"], ["--", "gh", "pr", "list"]):
        with pytest.raises(SystemExit) as exited:  # argparse's own refusal
            main(argv, environ=host.env(), home=host.home)
        assert exited.value.code == 2


# proves: S-171-41
def test_s171_41_a_repo_flag_after_gh_is_ghs_and_names_no_checkout(tmp_path: Path, host: Host) -> None:
    """Read as gh's own words, which the landing guard refuses for want of a command's name"""
    runner = Runner()
    with pytest.raises(ShipmillError, match=f"gh --repo {REPO} is refused: .*gh names no such command"):
        main(["gh", "--repo", REPO, "issue", "list"], environ=host.env(), home=host.home, gh_runner=runner)
    assert runner.calls == []


# #1484: a question on a pull request names its head, and a relay keeps to its grammar (D-93), or
# neither is posted: the gate would discard the answer to either

HEAD = "0123456789abcdef0123456789abcdef01234567"
OLD_HEAD = "fedcba9876543210fedcba9876543210fedcba98"
ASKED = (
    "{pair}\n@romamo Decision needed: rename the flag?\n{lines}\n"
    "1. Rename it (recommended): clearer\n2. Keep it: no churn\n\nReply here with a number or your own answer."
)


def _asked(head: str | None, lines: str) -> str:
    """The question as shipmill gh posts it: its needs-decision pair naming head, and the agent marker"""
    keys = {"zone": "contract-change", "to": "romamo"} | ({} if head is None else {"head": head})
    return marked(ASKED.format(pair=question_family.pair("needs-decision", **keys), lines=lines))


HEADLESS = _asked(None, "")
HEADED = _asked(HEAD, "CI on 0123456: 5 checks green\n")
OLD_HEADED = _asked(OLD_HEAD, "CI on fedcba9: 5 checks green\n")
RELAY_HEADER = question_family.relay_pair(REPO, by="romamo", option=1)  # a relay's marker pair (spec 160)


@dataclass
class ItemReads:
    """Stands in for the gh that reads an item as the App: its comments, one JSON line each as
    decision_label's jq filter prints them, and, for the GraphQL read, its type and head"""

    thread: list[tuple[str, str, str]]
    kind: str = "PullRequest"
    head: str = HEAD
    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        self.calls.append(list(argv))
        if argv[2].endswith("/pulls/41"):
            return 0, json.dumps({"head": {"sha": self.head}})
        if argv[2].endswith("/issues/41"):
            return 0, threads.rest_item(41, pull=self.kind == "PullRequest")
        return 0, threads.rest_thread(self.thread, BOT, repo=REPO)  # each reply read as a session reads it


def as_app_1484(
    tmp_path: Path,
    host: Host,
    args: list[str],
    reads: ItemReads | None = None,
    stdin: str = "",
    runner: Runner | None = None,
) -> Runner:
    """args through shipmill gh as the App; gh, runner, runs them unless shipmill refuses (ReleaseError)"""
    root = checkout(tmp_path, WITH_APP)
    runner = Runner(code=0) if runner is None else runner
    main(
        ["--repo", str(root), "gh", "--app-key", str(key_file(tmp_path)), *args],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=runner,
        gh_feed=lambda argv, env, fed: runner(argv, env),
        gh_capture=reads or ItemReads([]),
        stdin=io.StringIO(stdin),
    )
    return runner


def _body_file(tmp_path: Path, body: str) -> str:
    path = tmp_path / "comment.md"
    path.write_text(body, encoding="utf-8")
    return str(path)


# (1) the label goes on a pull request only under a question naming its current head


@pytest.mark.parametrize("group", ["pr", "issue"])  # `gh issue edit` labels a pull request too
@pytest.mark.parametrize(
    ("question", "found"),
    [(HEADLESS, "names no head"), (OLD_HEADED, f"names {OLD_HEAD}")],
    ids=["headless", "old-head"],
)
def test_1484_adding_the_label_under_a_question_not_naming_the_head_exits_2(
    tmp_path: Path, host: Host, group: str, question: str, found: str
) -> None:
    reads, runner = ItemReads([(BOT, "NONE", question)]), Runner()
    with pytest.raises(
        ReleaseError, match=rf"{found}.*names {HEAD} in its needs-decision marker's `head` key"
    ) as raised:
        as_app_1484(tmp_path, host, [group, "edit", "41", "--add-label", "needs-decision"], reads, runner=runner)
    assert "decision ask 41" in str(raised.value) and "adds the label" in str(raised.value)  # spec 150
    assert runner.calls == []  # gh never ran


@pytest.mark.parametrize("group", ["pr", "issue"])
def test_1484_adding_the_label_under_a_question_naming_the_head_runs(tmp_path: Path, host: Host, group: str) -> None:
    args = [group, "edit", "41", "--add-label", "needs-decision"]
    runner = as_app_1484(tmp_path, host, args, ItemReads([(BOT, "NONE", HEADED)]))
    [(argv, _)] = runner.calls
    assert argv[1:] == args


def test_1484_an_issue_question_carries_no_head_and_still_takes_the_label(tmp_path: Path, host: Host) -> None:
    args = ["issue", "edit", "41", "--add-label", "needs-decision"]
    runner = as_app_1484(tmp_path, host, args, ItemReads([(BOT, "NONE", HEADLESS)], kind="Issue"))
    assert len(runner.calls) == 1


# (2) a question posted on a pull request names its head


@pytest.mark.parametrize("how", ["body", "file", "stdin"])
def test_1484_a_pull_request_question_without_its_head_line_exits_2(tmp_path: Path, host: Host, how: str) -> None:
    given = {
        "body": (["--body", HEADLESS], ""),
        "file": (["--body-file", _body_file(tmp_path, HEADLESS)], ""),
        "stdin": (["--body-file", "-"], HEADLESS),
    }
    flags, stdin = given[how]
    reads, runner = ItemReads([]), Runner()
    # S-150-12: a question by hand is refused; `decision ask` writes the head line from the head it reads
    with pytest.raises(Refused, match="decision ask"):
        as_app_1484(tmp_path, host, ["pr", "comment", "41", *flags], reads, stdin, runner)
    assert (reads.calls, runner.calls) == ([], [])  # nothing read or written


@pytest.mark.parametrize(
    "args",
    [
        ["pr", "comment", "41", "--body", HEADED],  # a pull request's question naming its head
        ["issue", "comment", "41", "--body", HEADLESS],  # an issue's question carries none
    ],
    ids=["pull-request", "issue"],
)
def test_1484_a_question_as_the_protocol_writes_it_by_hand_is_refused(
    tmp_path: Path, host: Host, args: list[str]
) -> None:
    # S-150-12: only `decision ask`'s own route posts it
    runner = Runner()
    with pytest.raises(Refused) as raised:
        as_app_1484(tmp_path, host, args, runner=runner)
    assert [r.code for r in raised.value.refusals] == [Code.QUESTION_BY_OPERATION]
    assert runner.calls == []


# (3) a relay out of the relay grammar (D-93), read by retro.py's parse_relay


@pytest.mark.parametrize("group", ["issue", "pr"])
@pytest.mark.parametrize(
    "lines",
    [
        ["Answered in the session: 1", "Thanks, and rename the flag later."],  # a paragraph before Note:
        ["Answered in the session: own:"],  # an empty own:
        ["Answered in the session: 1", "Basis: everything"],  # a malformed Basis:
        ["1", "<!-- a comment -->"],  # an HTML comment before Note:
    ],
    ids=["paragraph", "empty-own", "bad-basis", "html-comment"],
)
def test_1484_a_relay_out_of_its_grammar_exits_2(tmp_path: Path, host: Host, group: str, lines: list[str]) -> None:
    # S-143-8: by hand it is refused for going around its operation, before any read
    body = "\n\n".join([RELAY_HEADER, *lines])
    reads, runner = ItemReads([("romamo", "OWNER", HEADLESS)]), Runner()
    args = [group, "comment", "41", "--body-file", _body_file(tmp_path, body)]
    with pytest.raises(Refused, match=r"a relay is written by its operation"):
        as_app_1484(tmp_path, host, args, reads, runner=runner)
    assert runner.calls == []


@pytest.mark.parametrize("group", ["issue", "pr"])
@pytest.mark.parametrize(
    "lines",
    [["own: veto keep it", "Thanks, and rename the flag later."], ["own: veto", "<!-- a comment -->"]],
    ids=["paragraph", "html-comment"],
)
def test_1484_a_veto_relay_out_of_its_grammar_exits_2(tmp_path: Path, host: Host, group: str, lines: list[str]) -> None:
    # S-150-13: a veto relay by hand is refused too, before any read; `decision veto` writes it
    body = "\n\n".join([RELAY_HEADER, *lines])
    decided = questions.decided("scope", dt.datetime(2026, 12, 2, 14, 0, tzinfo=dt.UTC), "x")
    reads, runner = ItemReads([("romamo", "OWNER", decided)]), Runner()
    args = [group, "comment", "41", "--body-file", _body_file(tmp_path, body)]
    with pytest.raises(Refused, match=r"a relay is written by its operation"):
        as_app_1484(tmp_path, host, args, reads, runner=runner)
    assert (reads.calls, runner.calls) == ([], [])


@pytest.mark.parametrize(
    "lines",
    [
        ["Answered in the session: own: veto keep it, and document it"],
        ["own: veto", "Note: checked against the diff"],
        [],  # a header alone
    ],
    ids=["veto", "veto-and-note", "header-only"],
)
def test_1484_a_veto_relay_in_its_grammar_by_hand_is_refused(tmp_path: Path, host: Host, lines: list[str]) -> None:
    # S-150-13: the veto relay by hand that D-120 let post, and a header alone, are refused
    body = "\n\n".join([RELAY_HEADER, *lines])
    decided = questions.decided("scope", dt.datetime(2026, 12, 2, 14, 0, tzinfo=dt.UTC), "x")
    args = ["pr", "comment", "41", "--body-file", _body_file(tmp_path, body)]
    runner = Runner()
    with pytest.raises(Refused, match=r"a relay is written by its operation"):
        as_app_1484(tmp_path, host, args, ItemReads([(BOT, "NONE", decided)]), runner=runner)
    assert runner.calls == []
