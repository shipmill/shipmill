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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.commands.gate import Prechecker
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_tokens import TICK_CACHE, ProductToken
from shipmill.domain.gate.gate_records import ERROR, NO_APP, Reader, ReadsAs, TickRecord
from shipmill.domain.gate.precheck import KeptRead, PrecheckReads
from shipmill.domain.gate.watch_row import GateRead
from shipmill.forge import gh_call
from shipmill.forge.command import run_command
from shipmill.forge.precheck import through_tick
from shipmill.forge.tick_read import AS_APP, TickReads, settle
from shipmill.host.git import Git, state_dir
from shipmill.policy.autonomy import Hold
from shipmill.reconcile.state_read import StateRead
from shipmill.store.app_files import load_product_token, save_product_token
from shipmill.store.gate_records import TICK, save_tick
from shipmill.store.token_files import TokenFiles

from .conftest import OFF
from .test_app import APP_ID, FakeSigner, key_file
from .test_gate import NOW, checkout
from .test_gate_walk import graphql_answer
from .test_tick_read import WITH_APP, TickApi
from .tick_parts import load_tick, tick_hold, tick_state

__all__ = ["checkout"]  # the fixture, imported for the tests below

REPO = "romamo/demo"
TOKEN = "ghs_tick-read-token-not-real"
BOT = "demo-agent[bot]"
RUNS = f"repos/{REPO}/actions/workflows/release-bot.yml/runs?per_page=10"
LATER = NOW + dt.timedelta(minutes=15)


def as_app() -> tuple[ReadsAs, str | None]:
    return AS_APP, TOKEN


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
    (root / ".github" / "shipmill.toml").write_text(OFF, encoding="utf-8")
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


# -- S-093-9 ---------------------------------------------------------------------------------


def app_checkout(root: Path) -> Git:
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    git = Git(root)
    git.run("remote", "add", "origin", f"https://github.com/{REPO}.git")
    (root / ".github").mkdir()
    (root / ".github" / "shipmill.toml").write_text(OFF + WITH_APP, encoding="utf-8")
    return git


def written(git: Git) -> dict[str, object]:
    found = json.loads((state_dir(git) / TICK).read_text(encoding="utf-8"))
    assert isinstance(found, dict)
    return found


def test_s093_9_a_product_of_another_owner_reads_as_the_host_naming_it(tmp_path: Path) -> None:
    git = app_checkout(tmp_path / "home")
    config = git.root / ".github" / "shipmill.toml"
    config.write_text(OFF + WITH_APP + '\n[product]\nrepos = ["other/web"]\n', encoding="utf-8")
    api = TickApi()
    key = key_file(tmp_path)
    reads = TickReads(
        settle(git.root, REPO, state_dir(git), key, tmp_path, lambda: NOW, FakeSigner(), api, TokenFiles(), True)
    )
    assert reads.env() is None and api.calls == []
    assert reads.reads_as == ReadsAs(Reader.HOST, "the product lists other/web of another owner")


def test_s175_27_a_bad_table_elsewhere_doesnt_change_whose_the_reads_are(tmp_path: Path) -> None:
    git, api = app_checkout(tmp_path / "demo"), TickApi(now=NOW)
    config = git.root / ".github" / "shipmill.toml"
    config.write_text(config.read_text(encoding="utf-8") + "\n[lanes.dev]\nzzz = 1\n", encoding="utf-8")
    key = key_file(tmp_path)
    settled = settle(git.root, REPO, state_dir(git), key, tmp_path, lambda: NOW, FakeSigner(), api, TokenFiles(), True)
    reads = TickReads(settled)
    assert reads.env() is not None and reads.reads_as == AS_APP


def test_s093_5_a_malformed_kept_token_fails_the_tick_naming_its_file(tmp_path: Path) -> None:
    git, api = app_checkout(tmp_path / "home"), TickApi()
    path = state_dir(git) / TICK_CACHE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{", encoding="utf-8")
    key = key_file(tmp_path)
    reads = TickReads(
        settle(git.root, REPO, state_dir(git), key, tmp_path, lambda: NOW, FakeSigner(), api, TokenFiles(), True)
    )
    with pytest.raises(ShipmillError) as refused:
        reads.env()
    assert str(path) in str(refused.value) and api.calls == [] and path.read_text(encoding="utf-8") == "{"


# -- S-093-10 --------------------------------------------------------------------------------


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
    reads = TickReads(
        settle(git.root, REPO, state_dir(git), key, tmp_path, lambda: NOW, FakeSigner(), api, TokenFiles(), True)
    )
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
    settled = settle(
        git.root, REPO, state_dir(git), key, git.root.parent, lambda: at, FakeSigner(), api, TokenFiles(), True
    )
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
        reads = TickReads(
            settle(git.root, REPO, state_dir(git), key, tmp_path, lambda: NOW, FakeSigner(), api, TokenFiles(), True)
        )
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


def test_s093_12_the_cli_records_null_for_an_error_before_any_read(checkout: Git, tmp_path: Path) -> None:
    """The CLI end to end: the checkout's origin is another repo, so the tick ends on its error,
    exit 2, as a failed read as the App ends it, and read nothing from GitHub"""
    env = {**os.environ, "HOME": str(tmp_path / "home")}
    command = [sys.executable, "-c", "from shipmill.commands.entry import run; run()", "--repo", str(checkout.root)]
    done = subprocess.run([*command, "gate", "romamo/other"], capture_output=True, text=True, env=env)
    assert done.returncode == 2
    assert (written(checkout)["action"], written(checkout)["reads_as"]) == (ERROR, None)


# -- S-093-12 --------------------------------------------------------------------------------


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
    with pytest.raises(ShipmillError, match="tick.json is malformed"):
        load_tick(path)


# -- S-093-13 --------------------------------------------------------------------------------


def test_s093_13_install_says_whose_budget_the_gates_reads_draw_on() -> None:
    text = (Path(__file__).resolve().parents[1] / "docs" / "install.md").read_text(encoding="utf-8")
    assert "The gate's own reads still use your `gh` login" not in text
    assert "the gate's own reads go as the App with a read-only token" in " ".join(text.split())
    assert "without one, as your `gh` login" in " ".join(text.split())
