"""#2492 (D-167): a launch preflight that refuses for a cause of the host pauses the host, so one
gate wastes one walk on it and the others none. The first gate HOOKS_FAILED, CLAUDE_AUTH, or a
GITHUB_AUTH outage refuses writes a pause record beside spec 095's; every tick of every gate
reads it before any GitHub read and ends PAUSED, naming it and what lifts it. A refusal of the
gate's own (an App refused on its repo, a self-test failure naming its checkout) pauses only
that gate. Never GitHub or Claude Code: fakes answer every read"""

import datetime as dt
import json
import subprocess
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill import gh_call
from shipmill.agents import AgentsConfig, Mode
from shipmill.app import Answer, app_check
from shipmill.autonomy import Hold
from shipmill.doctor import host_pause_check
from shipmill.domain.gate.claim import Claim, ClaimNumber, Until
from shipmill.domain.gate.credential import ClaudeAuth, Credential, Token, TokenSource
from shipmill.domain.gate.credential_pause import LOGIN
from shipmill.domain.gate.gate_records import Action, End
from shipmill.domain.gate.launch import Claimed
from shipmill.domain.gate.preflight_pause import Preflight, PreflightPause
from shipmill.errors import ReleaseError
from shipmill.github_auth import host_reach
from shipmill.host.claude import credential_id
from shipmill.host.disk import free_space
from shipmill.host.git import Git, state_dir
from shipmill.host.hook_test import HookTest
from shipmill.reconcile.state_read import StateRead
from shipmill.status import HOST_PREFLIGHT
from shipmill.store.host_pause import HostSeams
from shipmill.store.preflight_pauses import start_preflight
from shipmill.store.session_waits import LAST_RESULT, load_last_result
from shipmill.store.walk_records import CURSOR

from .claims_hub import FakeHub, take
from .old_tick import Decision
from .test_app import APP_ID, FakeSigner, key_file
from .test_gate import ISSUES, NO_PRUNE, NOW, FakeClaude, checkout
from .test_gate_app import Prepared, gh_path
from .test_gate_claims import EARLIER, claimed, tip
from .test_gate_ended_hands import ENDS
from .test_gate_ended_hands import logged as ended_log
from .test_gate_github_auth import ReachApi
from .test_gate_headless import PID
from .test_gate_live_launches import FRESH, MINUTE, NEWEST, OTHER, Stops, holder, launch, logged, running, until
from .test_gate_live_pauses import WORKING, two_live
from .test_gate_plugin import FakeRunner, plugin_host
from .test_gate_precheck import Forge, Holds
from .test_gate_precheck import at as precheck_at
from .test_gate_running_reads import MINE, STALLS, Mints, launched, started_at_now
from .test_gate_running_reads import tick as running_tick
from .test_gate_walk import NOW as LIVE_NOW
from .test_gate_walk import REPO as LIVE_REPO
from .test_gate_walk import Source
from .tick_cases import gate

__all__ = ["checkout"]  # the fixture, imported for the tests below

ONE = uuid.UUID("11111111-1111-4111-8111-111111111111")
TOKEN = "claude-token-of-the-test-only"  # a token file's content; a pause record must never hold it
FAILING = HookTest(
    "the PreToolUse hook of shipmill@shipmill 0.32.2 (user scope) exited 1 on `gh pr merge 1 --rebase`,"
    " not 2 with its refusal: no refusal",
    "claude plugin marketplace update shipmill && claude plugin update shipmill@shipmill --scope user",
)
PASSING = HookTest(None, None, "self-test: passed")


def minutes(n: int) -> dt.datetime:
    return NOW + dt.timedelta(minutes=n)


def checkout_of(tmp_path: Path, folder: str, repo: str) -> Git:
    root = tmp_path / folder
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    git = Git(root)
    git.run("remote", "add", "origin", f"https://github.com/{repo}.git")
    return git


def token_at(path: Path, text: str = TOKEN) -> Credential:
    path.write_text(text + "\n", encoding="utf-8")
    path.chmod(0o600)
    return Credential(TokenSource(path, named=True), Token(path, text, NOW))


@dataclass
class Reads:
    """The state reads and hold reads a gate's ticks made, the first GitHub reads of a walk"""

    seen: list[StateRead] = field(default_factory=list)
    holds: int = 0

    def __call__(self, read: StateRead) -> list[Any]:
        self.seen.append(read)
        return [ISSUES]

    def hold(self) -> Hold:
        self.holds += 1
        return Hold()

    @property
    def walked(self) -> bool:
        return bool(self.seen) or self.holds > 0


@dataclass
class Gate:
    """One gate on one checkout; host is the host's pause folder every gate here shares"""

    git: Git
    repo: str
    host: Path
    mode: Mode = Mode.HEADLESS
    app_id: int | None = None
    reads: Reads = field(default_factory=Reads)
    claude: FakeClaude = field(default_factory=FakeClaude)

    def tick(self, now: dt.datetime, **seams: Any) -> Decision:
        agents = AgentsConfig(prompt="/t", prs=False, retry_hours=24, app_id=self.app_id, mode=self.mode)
        decision, _, _, _ = gate(
            self.git,
            self.repo,
            lambda: agents,
            self.claude,
            self.reads,
            now,
            self.reads.hold,
            NO_PRUNE,
            login=lambda: "amy",
            started=lambda pid: "Tue Oct  6 10:09:01 2026",
            new_session=lambda: ONE,
            host_seams=HostSeams(self.host, lambda bucket: None, free_space),
            **seams,
        )
        return decision

    @property
    def started(self) -> int:
        return len(self.claude.started) + len(self.claude.launched)


def pause_lines(host: Path) -> list[tuple[str, str]]:
    """host/pauses.jsonl's lines as (event, cause), in order (S-115-9)"""
    lines = (host / "pauses.jsonl").read_text(encoding="utf-8").splitlines()
    return [(json.loads(line)["event"], json.loads(line)["cause"]) for line in lines]


@pytest.fixture
def host(tmp_path: Path) -> Path:
    return tmp_path / "state" / "shipmill" / "host"


# -- HOOKS_FAILED


def test_after_one_gates_hooks_failed_another_gate_pauses_without_walking_until_the_plugin_changes(
    tmp_path: Path, host: Path
) -> None:
    first = Gate(checkout_of(tmp_path, "demo", "romamo/demo"), "romamo/demo", host)
    second = Gate(checkout_of(tmp_path, "other", "romamo/other"), "romamo/other", host)
    runner = FakeRunner(first.git.root, version=None, user="0.32.2")  # the user install every gate loads
    plugin = plugin_host(runner)

    refused = first.tick(NOW, plugin=plugin, hooks=lambda: FAILING)
    assert refused.action is Action.HOOKS_FAILED and first.reads.walked
    record = json.loads((host / "hooks_failed.json").read_text(encoding="utf-8"))
    assert (record["cause"], record["version"], record["repo"]) == ("hooks_failed", "0.32.2", "romamo/demo")

    def untested() -> HookTest:
        raise AssertionError("a paused gate tests no hooks")

    paused = second.tick(minutes(10), plugin=plugin, hooks=untested)
    assert paused.action is Action.PAUSED
    assert paused.reason.startswith("hooks_failed: the PreToolUse hook of shipmill@shipmill 0.32.2")
    assert "found by the gate of romamo/demo" in paused.reason
    assert "until the installed shipmill@shipmill is no longer 0.32.2" in paused.reason
    assert paused.reason.endswith(f"; fix: {FAILING.fix}, then rm {host / 'hooks_failed.json'}")
    assert not second.reads.walked and second.started == 0  # no walk, no hold read, no session
    assert not (state_dir(second.git) / CURSOR).exists()
    assert first.tick(minutes(11), plugin=plugin, hooks=untested).action is Action.PAUSED  # its own next tick too

    runner.user = "0.33.0"  # the plugin changed: the pause lifts, and the launch tests the hooks again
    launched = second.tick(minutes(20), plugin=plugin, hooks=lambda: PASSING)
    assert launched.action is Action.LAUNCH and second.reads.walked and second.started == 1
    lifted = json.loads((host / "hooks_failed.json").read_text(encoding="utf-8"))
    assert lifted["lifted"] == minutes(20).isoformat()
    assert pause_lines(host) == [("start", "hooks_failed"), ("lift", "hooks_failed")]


def test_status_and_doctor_name_the_host_pause_and_what_lifts_it(tmp_path: Path, host: Path) -> None:
    first = Gate(checkout_of(tmp_path, "demo", "romamo/demo"), "romamo/demo", host)
    second = Gate(checkout_of(tmp_path, "other", "romamo/other"), "romamo/other", host)
    plugin = plugin_host(FakeRunner(first.git.root, version=None, user="0.32.2"))
    agents = AgentsConfig(prompt="/t", prs=False, retry_hours=24, mode=Mode.HEADLESS)
    claude_folder = host.parent / "claude"  # spec 089's folder, beside the host's
    assert host_pause_check(agents, "romamo/other", None, claude_folder, tmp_path).status == "PASS"

    first.tick(NOW, plugin=plugin, hooks=lambda: FAILING)
    paused = second.tick(minutes(10), plugin=plugin, hooks=lambda: FAILING)
    shown = HOST_PREFLIGHT.match(f"{paused.action.value}: {paused.reason}")
    assert shown is not None and shown.group(1) == "hooks_failed"
    assert shown.group(2).startswith("the installed shipmill@shipmill is no longer 0.32.2")

    row = host_pause_check(agents, "romamo/other", None, claude_folder, tmp_path)
    assert row.status == "WARN" and row.detail == paused.reason
    assert not (host / "hooks_failed.json").read_text(encoding="utf-8").count('"lifted"')  # doctor lifts nothing


def test_a_hooks_pause_whose_fix_needs_no_new_plugin_names_the_record_to_remove(tmp_path: Path, host: Path) -> None:
    first = Gate(checkout_of(tmp_path, "demo", "romamo/demo"), "romamo/demo", host)
    second = Gate(checkout_of(tmp_path, "other", "romamo/other"), "romamo/other", host)
    plugin = plugin_host(FakeRunner(first.git.root, version=None, user="0.32.2"))
    no_uv = HookTest("uv isn't on PATH, and the hooks run with it", "install uv on the PATH a session gets")
    assert first.tick(NOW, plugin=plugin, hooks=lambda: no_uv).action is Action.HOOKS_FAILED
    # uv installed, the plugin unchanged: the pause still holds, so its fix names the record to remove
    paused = second.tick(minutes(10), plugin=plugin, hooks=lambda: PASSING)
    assert paused.action is Action.PAUSED
    assert paused.reason.endswith(f"; fix: {no_uv.fix}, then rm {host / 'hooks_failed.json'}")


def test_a_self_test_failure_naming_the_gates_own_checkout_pauses_no_other_gate(tmp_path: Path, host: Path) -> None:
    first = Gate(checkout_of(tmp_path, "demo", "romamo/demo"), "romamo/demo", host)
    second = Gate(checkout_of(tmp_path, "other", "romamo/other"), "romamo/other", host)
    plugin = plugin_host(FakeRunner(first.git.root, version=None, user="0.32.2"))
    settings = first.git.root / ".claude" / "settings.json"
    own = HookTest(
        f"{settings} sets disableAllHooks, so a session runs no hook", f"remove disableAllHooks from {settings}"
    )
    assert first.tick(NOW, plugin=plugin, hooks=lambda: own).action is Action.HOOKS_FAILED
    assert not (host / "hooks_failed.json").exists()
    assert second.tick(minutes(10), plugin=plugin, hooks=lambda: PASSING).action is Action.LAUNCH


def test_a_hooks_pause_holds_no_interactive_gate(tmp_path: Path, host: Path) -> None:
    first = Gate(checkout_of(tmp_path, "demo", "romamo/demo"), "romamo/demo", host)
    second = Gate(checkout_of(tmp_path, "other", "romamo/other"), "romamo/other", host, Mode.INTERACTIVE)
    plugin = plugin_host(FakeRunner(first.git.root, version=None, user="0.32.2"))
    assert first.tick(NOW, plugin=plugin, hooks=lambda: FAILING).action is Action.HOOKS_FAILED
    # S-026-16: an interactive tick reports a failed self-test and launches, so the host's pause holds it not
    assert second.tick(minutes(10), plugin=plugin, hooks=lambda: FAILING).action is Action.LAUNCH
    interactive = AgentsConfig(prompt="/t", prs=False, retry_hours=24, mode=Mode.INTERACTIVE)
    row = host_pause_check(interactive, "romamo/other", None, host.parent / "claude", tmp_path)
    assert row.status == "PASS"  # doctor reads the pauses as the tick does


def test_a_gate_on_a_project_install_neither_is_held_by_nor_lifts_the_hosts_hooks_pause(
    tmp_path: Path, host: Path
) -> None:
    """The pause is written for a user- or managed-scope install's version alone, so a gate whose
    sessions load a project install of another version, or whose install read fails, compares
    nothing with it: it walks and tests its own hooks, and the pause holds for the others"""
    first = Gate(checkout_of(tmp_path, "demo", "romamo/demo"), "romamo/demo", host)
    second = Gate(checkout_of(tmp_path, "other", "romamo/other"), "romamo/other", host)
    runner = FakeRunner(first.git.root, version=None, user="0.32.2")
    plugin = plugin_host(runner)
    assert first.tick(NOW, plugin=plugin, hooks=lambda: FAILING).action is Action.HOOKS_FAILED

    runner.installs[("project", second.git.root.resolve())] = "0.40.0"  # the install its sessions load
    assert second.tick(minutes(10), plugin=plugin, hooks=lambda: PASSING).action is Action.LAUNCH
    assert '"lifted"' not in (host / "hooks_failed.json").read_text(encoding="utf-8")
    assert first.tick(minutes(11), plugin=plugin, hooks=lambda: FAILING).action is Action.PAUSED

    third = Gate(checkout_of(tmp_path, "third", "romamo/third"), "romamo/third", host)
    third.tick(minutes(12), plugin=plugin_host(Unlisted(third.git.root)), hooks=lambda: PASSING)
    assert '"lifted"' not in (host / "hooks_failed.json").read_text(encoding="utf-8")
    assert pause_lines(host) == [("start", "hooks_failed")]


@dataclass
class Unlisted(FakeRunner):
    """claude plugin list fails to print its JSON"""

    def __call__(self, cmd: list[str], cwd: Path) -> str:
        if cmd[:3] == ["claude", "plugin", "list"]:
            return "claude: not a JSON listing"
        return super().__call__(cmd, cwd)


def preflight_paused(git: Git, tmp_path: Path, host: Path, cause: str) -> dict[str, Any]:
    """Another gate's hooks_failed or claude_auth pause that holds this gate, started at NOW,
    and the seams a tick of this gate reads it with"""
    seams: dict[str, Any] = {"host_seams": HostSeams(host, lambda bucket: None, free_space)}
    if cause == "hooks_failed":
        seams["plugin"] = plugin_host(FakeRunner(git.root, version=None, user="0.32.2"))
        pause = PreflightPause(Preflight.HOOKS, None, NOW, "romamo/other", FAILING.problem or "", "fix", "0.32.2")
    else:
        found = token_at(tmp_path / "token")
        seams["credential"] = lambda: found
        seams["auth"] = lambda token: ClaudeAuth("claude auth status says not logged in", token=token.path)
        pause = PreflightPause(Preflight.CLAUDE, credential_id(found.token), NOW, "romamo/other", "logged out", "fix")
    assert start_preflight(host, pause)
    return seams


@pytest.mark.parametrize("cause", ["hooks_failed", "claude_auth"])
def test_s102_9_a_running_session_at_max_sessions_1_renews_its_claims_under_a_hosts_pause(
    checkout: Git, tmp_path: Path, host: Path, cause: str
) -> None:
    """A hooks_failed or claude_auth pause leaves GitHub answering, so a gate whose own session
    still runs decides RUNNING before it reads them, and renews its claims when due (S-102-9)"""
    source, forge, holds, mints, hub = Source(), Forge(), Holds(), Mints(), FakeHub()
    started_at_now(checkout, source, forge, holds, hub)
    claimed(hub, 842, MINE, minutes=20)  # under half of claim_minutes (60) away
    launched(checkout, 20)
    seams = preflight_paused(checkout, tmp_path, host, cause)

    decision = running_tick(checkout, source, forge, precheck_at(5), holds, mints, hub, running=True, **seams)
    assert decision.action is Action.RUNNING
    assert tip(hub, 842)[0] == Claim(ClaimNumber(842), MINE, Until.at(precheck_at(65)))
    assert (forge.requests, holds.calls, source.reads) == ([], 0, [])


@pytest.mark.parametrize("cause", ["hooks_failed", "claude_auth"])
def test_a_stalled_session_at_max_sessions_1_is_stopped_under_a_hosts_pause(
    checkout: Git, tmp_path: Path, host: Path, cause: str
) -> None:
    """A hooks_failed or claude_auth pause is read after a STALLED session is stopped (S-048-19),
    so the pause leaves no silent session running for as long as it holds"""
    source, forge, holds, hub, stopped = Source(), Forge(), Holds(), FakeHub(), list[int]()

    def stop(pid: int) -> bool:
        stopped.append(pid)
        return True

    started_at_now(checkout, source, forge, holds, hub)
    launched(checkout, 50)
    seams = preflight_paused(checkout, tmp_path, host, cause)
    decision = running_tick(
        checkout, source, forge, precheck_at(40), holds, Mints(), hub, running=True, agents=STALLS, stop=stop, **seams
    )
    assert (decision.action, stopped) == (Action.STALLED, [PID])


@pytest.mark.parametrize("cause", ["hooks_failed", "claude_auth"])
def test_a_finished_sessions_end_at_max_sessions_1_is_recorded_under_a_hosts_pause(
    checkout: Git, tmp_path: Path, host: Path, cause: str
) -> None:
    """A hooks_failed or claude_auth pause is read after a session's end with a result is
    recorded (spec 048), then ends the tick PAUSED, launching nothing"""
    source, forge, holds, hub = Source(), Forge(), Holds(), FakeHub()
    started_at_now(checkout, source, forge, holds, hub)
    launched(checkout, 50)
    ended_log(checkout, str(EARLIER), *ENDS[End.OK], at=precheck_at(12))
    seams = preflight_paused(checkout, tmp_path, host, cause)
    decision = running_tick(checkout, source, forge, precheck_at(20), holds, Mints(), hub, running=False, **seams)
    assert decision.action is Action.PAUSED and decision.reason.startswith(f"{cause}: ")
    result = load_last_result(state_dir(checkout) / LAST_RESULT)
    assert result is not None and result.session == str(EARLIER)


def live_tick(git: Git, host: Path, max_sessions: int, hub: FakeHub, **seams: Any) -> Decision:
    """A tick of a gate whose gate.json holds two live launches, both still working (spec 116)"""
    agents = AgentsConfig(
        prompt="/t", prs=False, retry_hours=24, mode=Mode.HEADLESS, max_sessions=max_sessions, claim_minutes=60
    )
    decision, _, _, _ = gate(
        git,
        LIVE_REPO,
        lambda: agents,
        FakeClaude(),
        Reads(),
        LIVE_NOW,
        Hold,
        NO_PRUNE,
        login=lambda: "amy",
        started=running(NEWEST, OTHER),
        new_session=lambda: FRESH,
        stop=Stops(),
        claims=lambda: hub,
        pauses=host.parent / "claude",
        host_seams=HostSeams(host, lambda bucket: None, free_space),
        **seams,
    )
    return decision


@pytest.mark.parametrize("max_sessions", [2, 3])
@pytest.mark.parametrize("cause", ["hooks_failed", "claude_auth"])
def test_s116_15_live_sessions_renew_their_claims_under_a_hosts_preflight_pause(
    tmp_path: Path, host: Path, cause: str, max_sessions: int
) -> None:
    """Above max_sessions 1 a hooks_failed or claude_auth pause is read after the running
    sessions' decision, as spec 089's pause is: each live session's claims are renewed (S-116-15),
    at the cap the tick reads RUNNING (S-116-14), and under it PAUSED naming them, launching nothing"""
    git = checkout_of(tmp_path, "demo", LIVE_REPO)
    hub = FakeHub()
    for number, session in ((842, NEWEST), (900, OTHER)):
        take(hub, Claim(ClaimNumber(number), holder(session), until(20)))
    two_live(
        git,
        newest=launch(NEWEST, "NEW #842", claims=Claimed(holder(NEWEST), (842,), until(20).value)),
        other=launch(OTHER, "NEW #900", claims=Claimed(holder(OTHER), (900,), until(20).value)),
    )
    logged(git, OTHER, *WORKING, at=LIVE_NOW - MINUTE)
    logged(git, NEWEST, *WORKING, at=LIVE_NOW - MINUTE)
    seams: dict[str, Any] = {}
    if cause == "hooks_failed":
        seams["plugin"] = plugin_host(FakeRunner(git.root, version=None, user="0.32.2"))
        pause = PreflightPause(Preflight.HOOKS, None, LIVE_NOW, "romamo/other", FAILING.problem or "", "fix", "0.32.2")
    else:
        pause = PreflightPause(Preflight.CLAUDE, LOGIN, LIVE_NOW, "romamo/other", "logged out", "fix")
    assert start_preflight(host, pause)

    decision = live_tick(git, host, max_sessions, hub, **seams)

    for number, session in ((842, NEWEST), (900, OTHER)):
        tip_now = Claim.parse(hub.commits[hub.refs[f"refs/shipmill/claims/{number}"]].message)
        assert tip_now == Claim(ClaimNumber(number), holder(session), until(60))  # renewed (S-116-15)
    if max_sessions == 2:  # at the cap: RUNNING, as under spec 089's pause
        assert decision.action is Action.RUNNING
        assert decision.reason.startswith("2 of 2 sessions running: ")
    else:  # under it: PAUSED instead of a launch, naming the live sessions it leaves running
        assert decision.action is Action.PAUSED and decision.reason.startswith(f"{cause}: ")
        assert decision.reason.endswith(
            f"; still running, left to end on their own: session {NEWEST} on NEW #842, running 20 min; "
            f"session {OTHER} on NEW #900, running 20 min"
        )


def test_a_malformed_pause_record_fails_the_tick_loudly(tmp_path: Path, host: Path) -> None:
    gate_ = Gate(checkout_of(tmp_path, "demo", "romamo/demo"), "romamo/demo", host)
    host.mkdir(parents=True)
    (host / "hooks_failed.json").write_text('{"cause": "hooks_failed"}\n', encoding="utf-8")
    with pytest.raises(ReleaseError, match="hooks_failed.json is malformed"):
        gate_.tick(NOW, hooks=lambda: PASSING)
    assert not gate_.reads.walked


# -- CLAUDE_AUTH


def test_a_claude_auth_pause_on_one_credential_leaves_a_gate_on_another_running(tmp_path: Path, host: Path) -> None:
    refused, accepted = token_at(tmp_path / "refused-token"), token_at(tmp_path / "other-token", TOKEN + "-2")
    logged_out = {refused.source.path}
    asked: list[Path | None] = []

    def auth(token: Token | None) -> ClaudeAuth:
        asked.append(None if token is None else token.path)
        if token is not None and token.path in logged_out:
            return ClaudeAuth("claude auth status says not logged in", token=token.path)
        return ClaudeAuth(None, token=None if token is None else token.path)

    first = Gate(checkout_of(tmp_path, "demo", "romamo/demo"), "romamo/demo", host)
    other = Gate(checkout_of(tmp_path, "other", "romamo/other"), "romamo/other", host)
    third = Gate(checkout_of(tmp_path, "third", "romamo/third"), "romamo/third", host)

    assert first.tick(NOW, auth=auth, credential=lambda: refused).action is Action.CLAUDE_AUTH
    path = host / "claude_auth" / f"{credential_id(refused.token)}.json"
    assert TOKEN not in path.read_text(encoding="utf-8")  # named by its hash, never held
    assert other.tick(minutes(5), auth=auth, credential=lambda: accepted).action is Action.LAUNCH

    paused = third.tick(minutes(6), auth=auth, credential=lambda: refused)
    assert paused.action is Action.PAUSED and not third.reads.walked and third.started == 0
    assert paused.reason.startswith("claude_auth: claude auth status says not logged in")
    assert "until claude auth status passes with this credential" in paused.reason

    logged_out.clear()  # claude auth status passes: the next tick lifts it and walks
    assert third.tick(minutes(7), auth=auth, credential=lambda: refused).action is Action.LAUNCH
    assert pause_lines(host) == [("start", "claude_auth"), ("lift", "claude_auth")]


# -- GITHUB_AUTH


def app_gate(tmp_path: Path, folder: str, repo: str, host: Path, api: ReachApi) -> tuple[Gate, dict[str, Any]]:
    found = Gate(checkout_of(tmp_path, folder, repo), repo, host, app_id=APP_ID)
    home = tmp_path / folder / "home"
    home.mkdir()
    seams = {
        "app": app_check(repo, key_file(home), home, FakeSigner(), api),
        "app_env": Prepared(found.git, gh_path(tmp_path)),
    }
    return found, seams


def test_a_github_outage_asks_github_at_most_once_per_5_minutes_across_two_gates(tmp_path: Path, host: Path) -> None:
    api = ReachApi(app=Answer(502, "<html>Bad Gateway</html>"))
    first, first_seams = app_gate(tmp_path, "demo", "romamo/demo", host, api)
    second, second_seams = app_gate(tmp_path, "other", "romamo/other", host, api)

    def asked() -> int:
        return api.events.count("GET /app")

    refused = first.tick(NOW, **first_seams)
    assert refused.action is Action.GITHUB_AUTH and asked() == 1
    record = json.loads((host / "github_auth" / f"app-{APP_ID}-romamo.json").read_text(encoding="utf-8"))
    assert record["checked"] == NOW.isoformat()
    first.reads = Reads()  # what it reads from here on

    for gate_, seams, at in ((second, second_seams, 1), (first, first_seams, 4)):
        paused = gate_.tick(minutes(at), **seams)
        assert paused.action is Action.PAUSED and asked() == 1  # within 5 minutes of the refusal: no ask
        assert paused.reason.startswith("github_auth: GitHub is unavailable (GET /app answered 502)")
        assert f"next at {minutes(5).isoformat(timespec='minutes')}" in paused.reason
    assert second.tick(minutes(6), **second_seams).action is Action.PAUSED and asked() == 2  # asked, still out
    assert first.tick(minutes(9), **first_seams).action is Action.PAUSED and asked() == 2  # the other gate asked at 6
    assert not first.reads.walked and not second.reads.walked

    api.app = None  # GitHub answers again
    lifted = first.tick(minutes(12), **first_seams)
    assert lifted.action is not Action.PAUSED and first.reads.seen
    assert pause_lines(host) == [("start", "github_auth"), ("lift", "github_auth")]


def test_an_app_refused_on_one_repo_pauses_only_that_gate(tmp_path: Path, host: Path) -> None:
    refused_api = ReachApi(found=Answer(404, '{"message": "Not Found"}'))
    first, first_seams = app_gate(tmp_path, "demo", "romamo/demo", host, refused_api)
    second, second_seams = app_gate(tmp_path, "demo-2", "romamo/demo", host, ReachApi())
    assert first.tick(NOW, **first_seams).action is Action.GITHUB_AUTH
    assert not (host / "github_auth").exists()
    assert second.tick(minutes(1), **second_seams).action is Action.LAUNCH
    again = first.tick(minutes(2), **first_seams)  # its own refusal, read again by its own next walk
    assert again.action is Action.GITHUB_AUTH and first.reads.walked


@pytest.mark.parametrize(
    ("code", "stderr", "outage"),
    [(1, "gh: Bad Gateway (HTTP 502)", True), (1, "gh: Not Found (HTTP 404)", False), (1, "", False)],
)
def test_the_host_logins_repo_read_is_an_outage_on_a_5xx_or_a_timeout_alone(
    tmp_path: Path, code: int, stderr: str, outage: bool
) -> None:
    def answered(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, code, "", stderr)

    def hangs(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd, 60)

    assert host_reach("romamo/demo", tmp_path, answered).outage is outage
    assert host_reach("romamo/demo", tmp_path, hangs).outage


def test_the_host_logins_repo_read_that_gh_call_runs_past_its_timeout_is_an_outage(tmp_path: Path) -> None:
    """Spec 155: gh_call.run's budget ends a run its timeout killed with TIMED_OUT rather than
    raising TimeoutExpired, and that is still an outage, not a login to fix"""
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "gh").write_text("#!/bin/sh\nsleep 5\n", encoding="utf-8")
    (folder / "gh").chmod(0o700)
    env = {"PATH": f"{folder}:/usr/bin:/bin", "HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path / "state")}

    def slow(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        return gh_call.run(cmd, cwd, env, timeout=0.3, pause=lambda _: None, ledger=tmp_path / "ledger")

    assert host_reach("romamo/demo", tmp_path, slow).outage


def test_a_dry_run_writes_no_pause(tmp_path: Path, host: Path) -> None:
    first = Gate(checkout_of(tmp_path, "demo", "romamo/demo"), "romamo/demo", host)
    plugin = plugin_host(FakeRunner(first.git.root, version=None, user="0.32.2"))
    assert first.tick(NOW, plugin=plugin, hooks=lambda: FAILING, dry_run=True).action is Action.HOOKS_FAILED
    assert not host.exists()
