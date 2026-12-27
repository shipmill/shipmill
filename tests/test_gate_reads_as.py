"""Spec 093: a gate tick's own GitHub reads (the hold check, the change check, the subjects'
updatedAt and waits-on markers, each tier and the sweep) run with GH_TOKEN the tick's read token
in the environment of that one command, never the gate's own; `gh api user` and the sessions
never get it; tick.json and `shipmill gate --json` record reads_as (S-093-1 to S-093-3, S-093-8
to S-093-13). No test reaches the network: GitHub is TickApi, and gh a stand-in"""

import datetime as dt
import json
import os
import stat
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.agents import AgentsConfig, Mode
from shipmill.app import TICK_CACHE, ProductToken, load_product_token, save_product_token
from shipmill.autonomy import Hold
from shipmill.commands.gate import Prechecker, host_login
from shipmill.domain.gate.credential import Credential
from shipmill.domain.gate.gate_records import ERROR, NO_APP, Action, Reader, ReadsAs, TickRecord
from shipmill.domain.gate.precheck import KeptRead, PrecheckReads
from shipmill.domain.gate.watch_row import GateRead
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.errors import ReleaseError
from shipmill.forge import gh_call
from shipmill.forge.command import run_command
from shipmill.forge.precheck import through_tick
from shipmill.forge.tick_read import AS_APP, WITHOUT_APP, TickReads, settle
from shipmill.host.claude_session import ClaudeCli
from shipmill.host.git import Git, state_dir
from shipmill.reconcile.state_read import StateRead
from shipmill.store.gate_records import TICK, save_tick

from .gate_wiring import credential as credential_of
from .gate_wiring import exit_of
from .old_tick import Decision, load_tick, tick_hold, tick_lines, tick_record, tick_state
from .test_app import APP_ID, FakeSigner, key_file
from .test_gate import ISSUES, NO_PRUNE, NOW, FakeClaude, cfg, checkout, host
from .test_gate_walk import graphql_answer
from .test_tick_read import WITH_APP, TickApi
from .tick_cases import gate

__all__ = ["checkout"]  # the fixture, imported for the tests below

REPO = "romamo/demo"
TOKEN = "ghs_tick-read-token-not-real"
BOT = "demo-agent[bot]"
RUNS = f"repos/{REPO}/actions/workflows/release-bot.yml/runs?per_page=10"
LATER = NOW + dt.timedelta(minutes=15)


def as_app() -> tuple[ReadsAs, str | None]:
    return AS_APP, TOKEN


def as_host() -> tuple[ReadsAs, str | None]:
    return WITHOUT_APP, None


@dataclass
class Gh:
    """gh as WatchState runs it, recording each command's env: the change check's query, each
    workflow's runs, the subjects' updatedAt, and the waits-on markers' comments"""

    seen: list[tuple[str, Mapping[str, str] | None]] = field(default_factory=list)

    def __call__(self, cmd: list[str], cwd: Path, env: Mapping[str, str] | None) -> str:
        if cmd[:3] == ["gh", "api", "graphql"]:
            query = next(a for a in cmd if a.startswith("query="))
            if "comments(last: 50)" in query and "pulls: " not in query:  # the change check reads them too
                self.seen.append(("waited", env))
                return json.dumps({"data": {"repository": {"i3": {"comments": {"nodes": []}}}}})
            if "i3: issueOrPullRequest" in query:
                self.seen.append(("issues", env))
                return json.dumps({"data": {"repository": {"i3": {"updatedAt": "2026-10-04T11:00:00Z"}}}})
            self.seen.append(("changes", env))
            return json.dumps(graphql_answer())
        if cmd[:2] == ["gh", "api"] and cmd[2] == RUNS:
            self.seen.append(("runs", env))
            return json.dumps({"workflow_runs": []})
        raise AssertionError(f"unexpected gh {cmd}")


@dataclass
class State:
    """watch_state.py's read as WatchState makes a tier or the sweep in process, recording each
    one's env"""

    seen: list[tuple[str, Mapping[str, str] | None]] = field(default_factory=list)

    def __call__(self, words: list[str], env: Mapping[str, str] | None, known: Mapping[str, object]) -> GateRead:
        what = "sweep" if "--sweep" in words else f"tier {words[words.index('--tier') + 1]}"
        self.seen.append((what, env))
        return GateRead([], "")


@dataclass
class Issues:
    """GhCli as the hold check builds it, recording the env it was given"""

    envs: list[Mapping[str, str] | None] = field(default_factory=list)

    def __call__(self, root: Path, env: Mapping[str, str] | None) -> Issues:
        self.envs.append(env)
        return self

    def open_issues(self, label: str) -> list[str]:
        return []


def watched(root: Path) -> Path:
    """A checkout whose change check reads one workflow's runs, the release bot's"""
    (root / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
    (root / ".github" / "shipmill.toml").write_text('mode = "off"\n', encoding="utf-8")
    (root / ".github" / "workflows" / "release-bot.yml").write_text("on: push\n", encoding="utf-8")
    return root


def all_reads(reads: TickReads, root: Path, state: Path) -> tuple[Gh, State]:
    gh, run = Gh(), State()
    source = tick_state(REPO, root, state, NOW, reads, gh, run)(StateRead(bot_login=BOT))
    changes = source.changes(NOW - dt.timedelta(hours=1))
    source.issues([3])
    source.waited([3])
    source.tier(1, changes)
    source.sweep(changes)
    return gh, run


# -- S-093-1 ---------------------------------------------------------------------------------


def test_s093_1_the_change_check_and_subject_reads_run_with_the_read_token(tmp_path: Path) -> None:
    host_env = dict(os.environ)
    gh, _ = all_reads(TickReads(as_app), watched(tmp_path), tmp_path / "state")
    assert [what for what, _ in gh.seen] == ["changes", "runs", "issues", "waited"]
    for what, env in gh.seen:
        assert env is not None and env["GH_TOKEN"] == TOKEN, what
        assert {k: v for k, v in env.items() if k != "GH_TOKEN"} == {
            **{k: v for k, v in host_env.items() if k != "GH_TOKEN"},
            "SHIPMILL_GH_PRIORITY": "tick",  # S-155-14
        }
    assert dict(os.environ) == host_env


def test_s093_1_the_hold_check_runs_with_the_read_token(tmp_path: Path) -> None:
    issues = Issues()
    assert tick_hold(tmp_path, TickReads(as_app), issues)() == Hold()
    [env] = issues.envs
    assert env is not None and env["GH_TOKEN"] == TOKEN


def test_s093_1_gh_itself_gets_the_token_in_its_env_and_the_gates_keeps_none(tmp_path: Path) -> None:
    """The real GhCli and run_command, a stand-in gh that writes the GH_TOKEN it got"""
    tools = tmp_path / "tools"
    tools.mkdir()
    seen = tmp_path / "seen"
    gh = tools / "gh"
    gh.write_text(f'#!/bin/sh\nprintf "%s\\n" "$GH_TOKEN" >> "{seen}"\necho "[]"\n', encoding="utf-8")
    gh.chmod(0o755)
    environ = {"PATH": os.pathsep.join([str(tools), "/usr/bin", "/bin"])}
    reads = TickReads(as_app, environ)
    before = dict(os.environ)
    assert tick_hold(tmp_path, reads)() == Hold()
    assert run_command(["gh", "api", "graphql"], tmp_path, reads.env()) == "[]\n"
    assert seen.read_text(encoding="utf-8").splitlines() == [TOKEN, TOKEN]
    assert dict(os.environ) == before


# -- S-093-2 ---------------------------------------------------------------------------------


def test_s093_2_each_tier_and_the_sweep_get_the_read_token(tmp_path: Path) -> None:
    _, run = all_reads(TickReads(as_app), watched(tmp_path), tmp_path / "state")
    assert [what for what, _ in run.seen] == ["tier 1", "sweep"]
    assert all(env is not None and env["GH_TOKEN"] == TOKEN for _, env in run.seen)


def test_s093_2_watch_state_and_the_scripts_it_runs_inherit_the_env_given() -> None:
    """A read's subprocess gets env whole; a child it starts in turn inherits it"""
    grandchild = "import os; print(os.environ['GH_TOKEN'])"
    child = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {grandchild!r}])"
    done = gh_call.run([sys.executable, "-c", child], env={**os.environ, "GH_TOKEN": TOKEN})
    assert (done.returncode, done.stdout) == (0, f"{TOKEN}\n")
    assert os.environ.get("GH_TOKEN") != TOKEN


# -- S-093-3 ---------------------------------------------------------------------------------


@dataclass
class Bg:
    """ClaudeCli's runner for an interactive tick, and host_login's, recording os.environ at each
    call: `gh api user`, `claude agents`, and `claude --bg` run in the gate's own environment"""

    seen: list[tuple[str, str | None]] = field(default_factory=list)

    def __call__(self, cmd: list[str], cwd: Path) -> str:
        self.seen.append((" ".join(cmd[:3]), os.environ.get("GH_TOKEN")))
        if cmd[:3] == ["gh", "api", "user"]:
            return "amy\n"
        if cmd[:2] == ["claude", "agents"]:
            return "[]"
        if cmd[:2] == ["claude", "--bg"]:
            assert not any(TOKEN in arg for arg in cmd)
            return "started; claude attach s9\n"
        raise AssertionError(f"unexpected command {cmd}")


@pytest.mark.parametrize("settled", [as_app, as_host], ids=["as the app", "as the host"])
def test_s093_3_gh_api_user_and_the_session_run_without_the_token_and_os_environ_is_unchanged(
    checkout: Git, settled: Callable[[], tuple[ReadsAs, str | None]]
) -> None:
    before = dict(os.environ)
    reads = TickReads(settled)
    issues = Issues()
    used: list[Mapping[str, str] | None] = []

    def findings(read: StateRead) -> list[Finding]:
        used.append(reads.env())
        return [ISSUES]

    runner = Bg()
    decision, launched, _, _ = gate(
        checkout,
        REPO,
        cfg,
        ClaudeCli(run=runner),
        findings,
        NOW,
        tick_hold(checkout.root, reads, issues),
        NO_PRUNE,
        login=lambda: host_login(checkout.root, runner),
        reads=reads,
    )
    assert (decision.action, launched) == (Action.LAUNCH, "s9")
    assert [what for what, _ in runner.seen] == ["claude agents --json", "gh api user", "claude --bg -n"]
    assert all(token != TOKEN for _, token in runner.seen)
    assert dict(os.environ) == before
    token = TOKEN if settled is as_app else None
    assert [None if e is None else e.get("GH_TOKEN") for e in [*issues.envs, *used]] == [token, token]
    assert TOKEN not in json.dumps(json.loads((state_dir(checkout) / TICK).read_text(encoding="utf-8")))


def test_s093_3_a_headless_session_starts_without_the_token(checkout: Git) -> None:
    started: list[tuple[list[str], Mapping[str, str]]] = []

    def spawn(cmd: list[str], cwd: Path, log: Path, env: Mapping[str, str]) -> int:
        started.append((cmd, env))
        return os.getpid()

    reads = TickReads(as_app)

    def findings(read: StateRead) -> list[Finding]:
        reads.env()
        return [ISSUES]

    headless = AgentsConfig(prompt="/t", prs=False, retry_hours=24, mode=Mode.HEADLESS)
    claude = ClaudeCli(run=Bg(), spawn=spawn)
    decision, launched, _, _ = gate(
        checkout, REPO, lambda: headless, claude, findings, NOW, Hold, NO_PRUNE, login=host, reads=reads
    )
    assert decision.action is Action.LAUNCH and launched is not None
    [(cmd, env)] = started
    assert env.get("GH_TOKEN") != TOKEN and not any(TOKEN in arg for arg in cmd)


# -- S-093-8 ---------------------------------------------------------------------------------


def test_s093_8_without_app_id_the_reads_keep_the_gates_env_and_record_why(checkout: Git, tmp_path: Path) -> None:
    api = TickApi()
    reads = TickReads(
        settle(checkout.root, REPO, state_dir(checkout), None, tmp_path, lambda: NOW, FakeSigner(), api, True)
    )
    gh, run = all_reads(reads, watched(checkout.root), state_dir(checkout))
    assert [env for _, env in gh.seen + run.seen] == [None] * 6  # None: the gate's own env, nothing added
    assert api.calls == [] and api.posts == []
    assert reads.reads_as == ReadsAs(Reader.HOST, "no [agents] app_id")
    decision = tick(checkout, reads)
    assert written(checkout)["reads_as"] == {"identity": "host", "why": "no [agents] app_id"}
    assert "reads as" not in tick_lines(decision, None, (), (), dry_run=False)[0]


# -- S-093-9 ---------------------------------------------------------------------------------


def app_checkout(root: Path) -> Git:
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    git = Git(root)
    git.run("remote", "add", "origin", f"https://github.com/{REPO}.git")
    (root / ".github").mkdir()
    (root / ".github" / "shipmill.toml").write_text(WITH_APP, encoding="utf-8")
    return git


def tick(
    git: Git,
    reads: TickReads,
    findings: Callable[[StateRead], Sequence[Finding]] | None = None,
    credential: Callable[[], Credential] | None = None,
) -> Decision:
    """A real tick whose hold check and findings read through reads, as the CLI's do"""

    def read_issues(read: StateRead) -> list[Finding]:
        reads.env()
        return [ISSUES]

    decision, _, _, _ = gate(
        git,
        REPO,
        cfg,
        FakeClaude(),
        read_issues if findings is None else findings,
        NOW,
        tick_hold(git.root, reads, Issues()),
        NO_PRUNE,
        login=host,
        credential=credential,
        reads=reads,
    )
    return decision


def written(git: Git) -> dict[str, object]:
    found = json.loads((state_dir(git) / TICK).read_text(encoding="utf-8"))
    assert isinstance(found, dict)
    return found


def test_s093_9_a_failed_mint_reads_as_the_host_with_the_same_decision_and_exit(tmp_path: Path) -> None:
    failed = app_checkout(tmp_path / "failed")
    api = TickApi()
    missing = tmp_path / "missing.pem"
    reads = TickReads(
        settle(failed.root, REPO, state_dir(failed), missing, tmp_path, lambda: NOW, FakeSigner(), api, True)
    )
    decision = tick(failed, reads)
    why = f"no App private key at {missing}; download it from the App's settings to that path"
    assert reads.reads_as == ReadsAs(Reader.HOST, why) and reads.env() is None
    assert api.posts == []
    hosted = app_checkout(tmp_path / "hosted")
    same = tick(hosted, TickReads(as_host))
    assert (decision.action, decision.reason, exit_of(decision)) == (same.action, same.reason, exit_of(same))
    assert written(failed)["reads_as"] == {"identity": "host", "why": why}
    assert tick_lines(decision, "s1", (), (), dry_run=False)[0].endswith(f"; reads as host: {why}")
    assert "reads as" not in tick_lines(same, "s1", (), (), dry_run=False)[0]  # no App: the line as before


def test_s093_9_a_product_of_another_owner_reads_as_the_host_naming_it(tmp_path: Path) -> None:
    git = app_checkout(tmp_path / "home")
    config = git.root / ".github" / "shipmill.toml"
    config.write_text(WITH_APP + '\n[product]\nrepos = ["other/web"]\n', encoding="utf-8")
    api = TickApi()
    key = key_file(tmp_path)
    reads = TickReads(settle(git.root, REPO, state_dir(git), key, tmp_path, lambda: NOW, FakeSigner(), api, True))
    assert reads.env() is None and api.calls == []
    assert reads.reads_as == ReadsAs(Reader.HOST, "the product lists other/web of another owner")


def test_s093_9_a_malformed_tick_cache_is_no_failed_mint_and_ends_the_tick_error(tmp_path: Path) -> None:
    """Q-1, as S-004-8's app-token.json: a malformed app-token-tick.json stops the tick naming its
    path, rather than reading as the host on every tick while the file stays as it is"""
    git = app_checkout(tmp_path / "demo")
    state_dir(git).mkdir(parents=True, exist_ok=True)
    (state_dir(git) / "app-token-tick.json").write_text("{", encoding="utf-8")
    api = TickApi(now=NOW)
    key = key_file(tmp_path)
    reads = TickReads(settle(git.root, REPO, state_dir(git), key, tmp_path, lambda: NOW, FakeSigner(), api, True))
    with pytest.raises(ReleaseError, match="app-token-tick.json"):
        tick(git, reads)
    assert api.posts == [] and written(git)["action"] == ERROR


# -- S-093-10 --------------------------------------------------------------------------------


def test_s093_10_a_minted_token_records_reads_as_app_and_no_reads_as_on_the_line(tmp_path: Path) -> None:
    git = app_checkout(tmp_path / "demo")
    api = TickApi(now=NOW)
    key = key_file(tmp_path)
    reads = TickReads(settle(git.root, REPO, state_dir(git), key, tmp_path, lambda: NOW, FakeSigner(), api, True))
    decision = tick(git, reads)
    assert reads.reads_as == AS_APP and api.minted() == [["demo"]]
    env = reads.env()
    assert env is not None and env["GH_TOKEN"] == "token-1"
    assert written(git)["reads_as"] == {"identity": "app", "why": None}
    assert tick_record(decision, "s1", (), (), dry_run=False)["reads_as"] == {"identity": "app", "why": None}
    assert "reads as" not in tick_lines(decision, "s1", (), (), dry_run=False)[0]
    assert "token-1" not in json.dumps(written(git)) and "token-1" not in repr(reads)


def test_s093_6_a_ticks_reads_run_with_a_fresh_token_though_the_cached_one_has_20_minutes_left(
    tmp_path: Path,
) -> None:
    """#1980: the tick mints its own read token, valid an hour, rather than reuse a cached one
    that expires partway through a 20-minute tick"""
    git = app_checkout(tmp_path / "demo")
    cache = state_dir(git) / TICK_CACHE
    save_product_token(cache, ProductToken("cached", NOW + dt.timedelta(minutes=20), (REPO,), APP_ID))
    api = TickApi(now=NOW)
    key = key_file(tmp_path)
    reads = TickReads(settle(git.root, REPO, state_dir(git), key, tmp_path, lambda: NOW, FakeSigner(), api, True))
    gh, run = all_reads(reads, watched(tmp_path / "watched"), state_dir(git))
    assert api.minted() == [["demo"]]
    assert [env["GH_TOKEN"] for _, env in gh.seen + run.seen if env is not None] == ["token-1"] * 6
    assert all(env is not None for _, env in gh.seen + run.seen)
    assert reads.reads_as == AS_APP


# -- #2482: the tick reuses its read token, so the pre-check's ETags answer 304 ---------------

# gh as precheck.py runs it (`gh api -i [-H If-None-Match: E] PATH`), with GitHub's ETag varying
# by token: an ETag answers 304 only with the token that got it. It logs [token, ETag, path] to
# GH_LOG, and answers 401 to a token GH_REFUSED lists
STAND_IN_GH = """
import json, os, sys
args = sys.argv[1:]
etag = args[args.index("-H") + 1].split(": ", 1)[1] if "-H" in args else None
path, token = args[-1], os.environ.get("GH_TOKEN", "")
with open(os.environ["GH_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps([token, etag, path]) + "\\n")
if token in os.environ.get("GH_REFUSED", "").split():
    sys.stdout.write('HTTP/2.0 401 Unauthorized\\n\\n{"message": "Bad credentials"}')
    sys.exit(1)
tag = '"' + token + '"'
if etag == tag:
    sys.stdout.write("HTTP/2.0 304 Not Modified\\netag: " + tag + "\\n\\n")
    sys.exit(1)
if "/issues?" in path:
    body = []
elif "/git/ref/heads/" in path:
    body = {"object": {"sha": "abc"}}
elif path.endswith("releases/latest"):
    body = {"tag_name": "v1"}
else:
    body = {"total_count": 0, "workflow_runs": []}
sys.stdout.write("HTTP/2.0 200 OK\\netag: " + tag + "\\n\\n" + json.dumps(body))
"""


def stand_in_gh(tmp_path: Path, refused: str = "") -> tuple[dict[str, str], Path]:
    """The environment a tick's reads run gh in, the stand-in first on PATH, and its log"""
    tools = tmp_path / "tools"
    tools.mkdir(exist_ok=True)
    gh = tools / "gh"
    gh.write_text(f"#!{sys.executable}\n{STAND_IN_GH}", encoding="utf-8")
    gh.chmod(0o755)
    log = tmp_path / "gh.log"
    path = os.pathsep.join([str(tools), "/usr/bin", "/bin"])
    return {"PATH": path, "GH_LOG": str(log), "GH_REFUSED": refused}, log


def logged(log: Path) -> list[list[str | None]]:
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def precheck_at(
    git: Git, environ: Mapping[str, str], at: dt.datetime, api: TickApi, kept: Sequence[KeptRead] = ()
) -> tuple[PrecheckReads, TickReads]:
    """One tick's pre-check at `at`, its reads settled as the CLI settles a tick's (spec 093)"""
    key = key_file(git.root.parent)
    settled = settle(git.root, REPO, state_dir(git), key, git.root.parent, lambda: at, FakeSigner(), api, True)
    reads = TickReads(settled, environ)
    prechecker = Prechecker(through_tick(git.root, reads), lambda: (), lambda: "main")
    return prechecker.read(REPO, "main", kept), reads


def test_2482_a_second_tick_within_the_hour_mints_nothing_and_sends_the_stored_etag_with_the_same_token(
    tmp_path: Path,
) -> None:
    git = app_checkout(tmp_path / "demo")
    environ, log = stand_in_gh(tmp_path)
    first = TickApi(now=NOW)
    found, _ = precheck_at(git, environ, NOW, first)
    assert first.minted() == [["demo"]]  # one mint, though the reads run at once
    assert [r.etag for r in found.reads] == ['"token-1"'] * 4
    log.unlink()
    again = TickApi(now=LATER, answer={"token": "token-2"})
    second, reads = precheck_at(git, environ, LATER, again, found.reads)
    assert again.posts == [] and reads.reads_as == AS_APP
    assert (second.not_modified, second.moved) == (4, ())
    assert [(token, etag) for token, etag, _ in logged(log)] == [("token-1", '"token-1"')] * 4
    cache = state_dir(git) / TICK_CACHE
    assert stat.S_IMODE(cache.stat().st_mode) == 0o600  # a credential: not world readable


def test_2482_a_tick_reuses_a_cached_token_past_its_margin_and_mints_within_it(tmp_path: Path) -> None:
    """The margin keeps #1980 covered: a tick never starts on a token that may expire under it"""
    git = app_checkout(tmp_path / "demo")
    key = key_file(tmp_path)
    cache = state_dir(git) / TICK_CACHE
    for left, minted in ((35, []), (25, [["demo"]])):
        save_product_token(cache, ProductToken("cached", NOW + dt.timedelta(minutes=left), (REPO,), APP_ID))
        api = TickApi(now=NOW, answer={"token": "fresh"})
        reads = TickReads(settle(git.root, REPO, state_dir(git), key, tmp_path, lambda: NOW, FakeSigner(), api, True))
        env = reads.env()
        assert env is not None and api.minted() == minted, left
        assert env["GH_TOKEN"] == ("cached" if not minted else "fresh"), left


def test_2482_a_refused_cached_token_mints_anew_and_the_read_is_answered(tmp_path: Path) -> None:
    git = app_checkout(tmp_path / "demo")
    environ, _ = stand_in_gh(tmp_path)
    found, _ = precheck_at(git, environ, NOW, TickApi(now=NOW))
    revoked, log = stand_in_gh(tmp_path, refused="token-1")
    log.unlink()
    again = TickApi(now=LATER, answer={"token": "token-2"})
    second, reads = precheck_at(git, revoked, LATER, again, found.reads)
    assert again.minted() == [["demo"]] and reads.reads_as == AS_APP  # one mint, though every read was refused
    assert [r.etag for r in second.reads] == ['"token-2"'] * 4 and second.moved == ()  # a 200, the same digest
    tokens = [token for token, _, _ in logged(log)]
    assert "token-1" in tokens and tokens.count("token-2") == 4  # refused, then each read again with the new one
    env = reads.env()
    assert env is not None and env["GH_TOKEN"] == "token-2"  # the rest of the tick reads with it
    cached = load_product_token(state_dir(git) / TICK_CACHE)
    assert cached is not None and cached.value == "token-2"


def test_2482_the_prechecks_reads_run_concurrently(tmp_path: Path) -> None:
    """Each read waits for all four to start: read one after another, the first never returns"""
    started = threading.Barrier(4, timeout=5)

    def transport(path: str, etag: str | None) -> tuple[int, str | None, str]:
        started.wait()
        return 0, None, "no answer"

    prechecker = Prechecker(transport, lambda: (), lambda: "main")
    found = prechecker.read(REPO, "main", ())
    assert len(found.moved) == 4  # each failed read is a move, as before (S-103-3)


# -- S-093-11 --------------------------------------------------------------------------------


def test_s093_11_a_failed_read_as_the_app_ends_the_tick_error_and_is_not_read_as_the_host(checkout: Git) -> None:
    reads = TickReads(as_app)
    envs: list[Mapping[str, str] | None] = []

    def limited(read: StateRead) -> Sequence[Finding]:
        envs.append(reads.env())
        raise ReleaseError("gh api graphql failed: API rate limit already exceeded for installation ID 55")

    with pytest.raises(ReleaseError, match="rate limit"):
        tick(checkout, reads, findings=limited)
    assert len(envs) == 1 and envs[0] is not None and envs[0]["GH_TOKEN"] == TOKEN  # read once, as the App
    record = written(checkout)
    assert (record["action"], record["reads_as"]) == (ERROR, {"identity": "app", "why": None})
    assert record["reason"] == "gh api graphql failed: API rate limit already exceeded for installation ID 55"


def test_s093_12_the_cli_records_null_for_an_error_before_any_read(checkout: Git, tmp_path: Path) -> None:
    """The CLI end to end: the checkout's origin is another repo, so the tick ends on its error,
    exit 2, as a failed read as the App ends it, and read nothing from GitHub"""
    env = {**os.environ, "HOME": str(tmp_path / "home")}
    command = [sys.executable, "-c", "from shipmill.cli import run; run()", "--repo", str(checkout.root)]
    done = subprocess.run([*command, "gate", "romamo/other"], capture_output=True, text=True, env=env)
    assert done.returncode == 2
    assert (written(checkout)["action"], written(checkout)["reads_as"]) == (ERROR, None)


# -- S-093-12 --------------------------------------------------------------------------------


def test_s093_12_a_tick_that_reads_nothing_records_reads_as_null(checkout: Git, tmp_path: Path) -> None:
    def unread() -> tuple[ReadsAs, str | None]:
        raise AssertionError("a CLAUDE_AUTH refusal reads nothing from GitHub")

    reads = TickReads(unread)
    refused = credential_of(tmp_path / "missing-token", tmp_path)
    decision = tick(checkout, reads, credential=lambda: refused)
    assert decision.action is Action.CLAUDE_AUTH and reads.reads_as is None
    assert written(checkout)["reads_as"] is None
    assert tick_record(decision, None, (), (), dry_run=False)["reads_as"] is None


def test_s093_12_a_tick_json_without_reads_as_loads_as_null(tmp_path: Path) -> None:
    path = tmp_path / TICK
    old = {"at": NOW.isoformat(), "action": "QUIET", "reason": "r", "fix": None, "failing": None, "running": None}
    path.write_text(json.dumps(old | {"in_flight": None}), encoding="utf-8")
    found = load_tick(path)
    assert found is not None and found.reads_as is None
    for reads_as in (AS_APP, ReadsAs(Reader.HOST, NO_APP), None):
        record = TickRecord(LATER, "QUIET", "r", None, None, reads_as=reads_as)
        save_tick(path, record)
        assert load_tick(path) == record
    path.write_text(
        json.dumps(old | {"in_flight": None, "reads_as": {"identity": "bot", "why": None}}), encoding="utf-8"
    )
    with pytest.raises(ReleaseError, match="tick.json is malformed"):
        load_tick(path)


# -- S-093-13 --------------------------------------------------------------------------------


def test_s093_13_install_says_whose_budget_the_gates_reads_draw_on() -> None:
    text = (Path(__file__).resolve().parents[1] / "docs" / "install.md").read_text(encoding="utf-8")
    assert "The gate's own reads still use your `gh` login" not in text
    assert "the gate's own reads go as the App with a read-only token" in " ".join(text.split())
    assert "without one, as your `gh` login" in " ".join(text.split())
