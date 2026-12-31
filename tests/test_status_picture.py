"""Spec 009: `shipmill status` says whether the factory works or is stuck, as a short linked
summary"""

import dataclasses
import datetime as dt
import json
import plistlib
import subprocess
from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest

from shipmill.commands.factory import config_of
from shipmill.commands.status import (
    CLOSED_STATES,
    NOT_RECORDED,
    Described,
    Facts,
    Host,
    Issue,
    LoginOf,
    Pull,
    Report,
    Row,
    host_checks,
    report,
)
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import Identity, default_key
from shipmill.domain.gate.checkout import Main
from shipmill.domain.gate.item_status import parse_issues
from shipmill.domain.gate.launchd_job import label
from shipmill.domain.items import triage_rows
from shipmill.domain.items.item import MergeState
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.items.triage_states import ISSUE_BUCKETS, issue_bucket
from shipmill.domain.items.triage_states import states as table
from shipmill.host.claude import HOST, TokenFs, inspect
from shipmill.ops.host_checks import Verdict
from shipmill.policy.agents import AgentsConfig, Mode
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy
from shipmill.policy.gate_job import Gate, Job, JobFiles
from shipmill.store.gate_job import Runner, gate_of, parse_job, parse_waketime
from shipmill.store.gates import app_login
from tests import test_app
from tests.test_s169_status import Reads, checkout, shipmill
from tests.test_s169_status import host as new_host
from tests.triage_out import answering

from . import watch_out

REPO = "acme/web"
NOW = dt.datetime(2026, 10, 7, 12, 0, tzinfo=dt.UTC)
SHA = "a" * 40
VERSION = Row(  # #3818: with what its detail says, as the watch makes it
    "SHIPMILL_VERSION",
    "shipmill",
    "latest v0.26.0; plugin: user 0.26.0, local 0.26.0 (/x)",
    False,
    latest="v0.26.0",
    plugin="user 0.26.0, local 0.26.0",
    versions=("0.26.0", "0.26.0"),
)
AGENTS = AgentsConfig(prompt="/triage {repo}", retry_hours=24, app_id=7, mode=Mode.HEADLESS)
APP = Identity(7, "acme-bot", 99, Path("/k.pem"))
FILES = JobFiles(Path("/u/Library/LaunchAgents/web.plist"), Path("/u/gate.log"), 501)
JOB = Job(dt.timedelta(minutes=15), True, False, "0", NOW - dt.timedelta(minutes=4), "QUIET: nothing", False, FILES)
GATE = Gate(AGENTS, True, True, JOB, None, APP, None, None)
NO_PRS = dataclasses.replace(AGENTS)
CHECKOUT = Path("/src/web")
# spec 040: the autonomy line, every stage at its default (S-040-10); after the work lines (#3943)
AUTONOMY = (
    "  autonomy       triage act · fix act · land propose · release act · rollback act · intake propose"
    " · upgrade propose · revert observe"
)
OBSERVE = AutonomyPolicy(land=Autonomy.OBSERVE)


def texts(found: Report) -> list[str]:
    return [r.text for r in found.reasons]


def facts(*rows: Row, **changes: object) -> Facts:
    base = Facts(
        repo=REPO,
        rows=[*rows, VERSION],
        issues=[],
        pulls=[],
        main=Main("main", SHA, SHA, 0, 0, True),
        version=Described("v0.26.0", 0),
        gate=GATE,
        cli="0.26.0",
        now=NOW,
        checkout=CHECKOUT,
        command="shipmill",
    )
    return dataclasses.replace(base, **changes)  # type: ignore[arg-type]


def gate(**changes: object) -> Gate:
    return dataclasses.replace(GATE, **changes)  # type: ignore[arg-type]


def job(**changes: object) -> Job:
    return dataclasses.replace(JOB, **changes)  # type: ignore[arg-type]


def lines(found: Facts) -> list[str]:
    return report(found).text(REPO).splitlines()


def checked(found: Facts) -> list[str]:
    """The lines `shipmill factory` prints for the checks status reads from the same facts
    (spec 044): the gate, github app, and shipmill lines spec 009 defines moved there"""
    return [line for c in host_checks(found) for line in c.lines()]


def shipmill_line(found: Facts) -> str:
    (line,) = [line for line in checked(found) if line.startswith("  shipmill ")]
    return line


@pytest.mark.parametrize(
    "state",
    ["BOT_FAILED", "BOT_STALLED", "WORK_BRANCH_STALE", "NOT_PUBLISHED", "OPERATE_FAILED", "UNHEALTHY", "INCIDENT_OPEN"],
)
def test_s009_2_a_broken_pipeline_row_is_stuck(state: str) -> None:
    assert report(facts(Row(state, "x", "y", False))).verdict is Verdict.STUCK


@pytest.mark.parametrize(
    ("changed", "reason"),
    [
        (gate(job=job(last_run=NOW - dt.timedelta(hours=1))), "the gate last ran 1 h ago, every 15 min"),
        (gate(job=job(last_exit="2")), "the gate's last run exited 2"),
        (gate(job=job(last="shipmill: the gate needs a clean checkout", failed=True)), "last tick failed"),
        (gate(job=job(last="UNCHANGED: same findings; retried after 2026-10-08T09:00")), "retried after"),
    ],
)
def test_s009_3_a_gate_that_isnt_ticking_is_stuck(changed: Gate, reason: str) -> None:
    found = report(facts(gate=changed))
    assert found.verdict is Verdict.STUCK
    assert any(reason in r for r in texts(found))


def test_an_unloaded_gate_is_off_not_stuck_and_still_says_not_loaded() -> None:
    # #2592, the maintainer's answer (option 1): unloading the gate is the maintainer's choice
    found = facts(gate=gate(job=job(loaded=False)))
    assert report(found).verdict is Verdict.IDLE
    assert not report(found).reasons
    assert "  factory        OK" in lines(found)  # no problem to count on status's factory line
    assert "  gate           not loaded, launchd every 15 min" in checked(found)  # factory's gate line says it
    assert not any("launchctl bootstrap" in line for line in [*lines(found), *checked(found)])


def test_s009_3_a_gate_after_sleep_or_before_its_first_run_isnt_stuck() -> None:
    slept = gate(job=job(last_run=NOW - dt.timedelta(hours=8)), woke=NOW - dt.timedelta(minutes=2))
    assert report(facts(gate=slept)).verdict is Verdict.IDLE
    assert report(facts(gate=gate(job=job(last_exit="(never exited)")))).verdict is Verdict.IDLE
    assert report(facts(gate=gate(job=job(last_run=NOW - dt.timedelta(hours=8), running=True)))).verdict is Verdict.IDLE
    off_mac = gate(launchd=False, job=None)
    assert report(facts(gate=off_mac)).verdict is Verdict.IDLE
    assert "  gate           can't check here: no launchd" in checked(facts(gate=off_mac))


def test_s009_3_no_job_on_this_host_waits_on_you_rather_than_stuck() -> None:
    found = report(facts(gate=gate(job=None)))
    assert found.verdict is Verdict.WAITS
    assert texts(found) == [f"no launchd job runs the gate on this host: shipmill launchd {REPO}"]


def test_s009_3_the_log_failure_after_a_decision_is_its_last_line() -> None:
    log = "QUIET: nothing needs an agent\n  pruned x\nInstalled 1 package in 1ms\nshipmill: watch_state.py failed\n"
    plist: dict[str, object] = {"StartInterval": 900}
    found = parse_job(plist, "\tstate = not running\n\tlast exit code = 2\n", log, NOW, FILES)
    assert (found.last, found.failed, found.last_exit, found.loaded, found.running) == (
        "shipmill: watch_state.py failed",
        True,
        "2",
        True,
        False,
    )
    assert parse_job(plist, None, None, None, FILES).loaded is False
    assert parse_waketime("{ sec = 1791314716, usec = 461743 } Tue Oct  6 22:25:16 2026") == dt.datetime(
        2026, 10, 6, 19, 25, 16, tzinfo=dt.UTC
    )
    assert parse_waketime("{ sec = 0, usec = 0 }") is None


def test_s009_3_a_traceback_shows_its_error_and_a_named_exit_code_is_still_a_number() -> None:
    log = "QUIET: nothing\nTraceback (most recent call last):\n  File \"x\", line 1, in <module>\nKeyError: 'agent'\n"
    printed = "\tstate = not running\n\tlast exit code = 78: EX_CONFIG\n"
    found = parse_job({"StartInterval": 900}, printed, log, NOW, FILES)
    assert (found.last, found.failed, found.last_exit) == ("KeyError: 'agent'", True, "78: EX_CONFIG")
    reasons = texts(report(facts(gate=gate(job=found))))
    assert "the gate's last run exited 78: EX_CONFIG" in reasons
    assert "the gate's last tick failed: KeyError: 'agent'" in reasons
    later = parse_job({}, None, log + "QUIET: nothing needs an agent\n", NOW, FILES)
    assert (later.last, later.failed) == ("QUIET: nothing needs an agent", False)


def test_s009_4_a_failed_app_check_is_stuck_and_shown() -> None:
    found = facts(gate=gate(app=None, app_error="the App isn't installed on acme/web"))
    assert report(found).verdict is Verdict.STUCK
    assert "  github app     not connected: the App isn't installed on acme/web" in checked(found)
    assert "  github app     active" in checked(facts())


def gate_at(
    repo: str,
    root: Path,
    home: Path,
    platform: str,
    run: Runner,
    app: Callable[[int, Path], Identity] | None,
    uid: int,
    fs: TokenFs = HOST,
) -> Gate:
    """The gate as factory reads it, by the config in root's working tree"""
    config = config_of(root)
    return gate_of(
        repo, config.agents, config.mode_set, home, platform, run, app, uid, partial(inspect, fs=fs, uid=uid)
    )


def test_s009_4_an_app_key_missing_on_this_host_is_not_a_failure(tmp_path: Path) -> None:
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "shipmill.toml").write_text(
        'name = "web"\nmode = "off"\n[agents]\nprompt = "/t"\napp_id = 7\n', encoding="utf-8"
    )

    def app(app_id: int, key: Path) -> Identity:
        raise AssertionError("no key: the check isn't run")

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise AssertionError(cmd)

    found = gate_at(REPO, tmp_path, tmp_path / "home", "linux", run, app, 501)
    assert (found.app, found.app_error, found.mode_set) == (None, None, False)
    assert found.app_key is not None
    text = lines(facts(gate=found))
    assert f"  github app     can't check here: no key at {found.app_key}" in checked(facts(gate=found))
    assert "  mode           interactive (not set)" in text
    assert report(facts(gate=found)).verdict is Verdict.IDLE


@pytest.mark.parametrize(
    "found",
    [
        facts(issues=[Issue(6, "NEEDS_DECISION")]),
        facts(Row("NEEDS_DECISION", REPO, "#9", False, named=(9,)), pulls=[Pull(9, False, MergeState.CLEAN, "main")]),
        facts(gate=gate(job=job(last="WAITING: session s waits on you: claude attach s"))),
        *(facts(Row(s, "x", "y", False)) for s in ("HOLD", "PROMOTION_DUE", "POSTMORTEM_DUE", "UNTRUSTED")),
        facts(
            Row(
                "SHIPMILL_OUTDATED",
                "plugin user",
                "0.25.0, latest v0.26.0; claude plugin update x",
                False,
                fix="claude plugin update x",
            )
        ),
        facts(Row("BRANCH_DELETE_OFF", REPO, "turn it on", False)),
        facts(cli="0.25.0"),
        facts(gate=gate(agents=dataclasses.replace(AGENTS, app_id=None), app=None)),
        facts(Row("PRS_OPEN", REPO, "#8", False, named=(8,)), autonomy=OBSERVE),
        facts(Row("PRS_OPEN", REPO, "#8", False, named=(8,)), gate=gate(agents=None)),
    ],
)
def test_s009_5_what_a_person_owes_waits_on_you(found: Facts) -> None:
    assert report(found).verdict is Verdict.WAITS


def test_s009_6_agent_work_or_a_gate_session_or_a_run_is_working() -> None:
    assert report(facts(Row("ISSUES", REPO, "NEW #4", True))).verdict is Verdict.WORKING
    assert (
        report(facts(Row("RUNS_ACTIVE", "CI", "in_progress 1 min: push on main, u", False))).verdict is Verdict.WORKING
    )
    session = Row(
        "AGENT_SESSION", "s1", "gate busy, started 1 min ago: shipmill acme/web", False, who="gate", doing="busy"
    )
    assert report(facts(session)).verdict is Verdict.WORKING
    headless = gate(job=job(last="RUNNING: session s is still working: tail -f x"))
    assert report(facts(gate=headless)).verdict is Verdict.WORKING
    assert report(facts(Row("PRS_OPEN", REPO, "#8", False, named=(8,)))).verdict is Verdict.WORKING
    mine = Row("AGENT_SESSION", "s2", "interactive busy, started 1 min ago: me", False, who="interactive", doing="busy")
    assert report(facts(mine)).verdict is Verdict.IDLE


def test_s009_13_a_row_the_report_doesnt_place_is_printed_under_other() -> None:
    text = lines(facts(Row("WORKTREE_STALE", "/w", "kept 9 days", False)))
    assert "  other          WORKTREE_STALE /w kept 9 days" in text


def test_a_tag_cut_before_the_first_pypi_upload_is_no_problem_and_not_under_other() -> None:
    # #228: a release older than the repo's publish workflow has nothing to repair
    found = facts(Row("PREDATES_PUBLISH", "v0.25.0", "x 0.25.0 tagged before the first PyPI upload", False))
    text = lines(found)
    assert text[1] == "  repo           in sync at v0.26.0, release ok"
    assert not any(line.startswith("  other") for line in text)
    assert report(found).verdict is Verdict.IDLE


def test_s009_13_a_row_the_sessions_line_shows_is_not_under_other_too() -> None:
    text = lines(facts(Row("HOST_UNKNOWN", "claude", "not on PATH", False)))
    assert "  sessions       not read: not on PATH" in text
    assert not any(line.startswith("  other") for line in text)


VERSION_JSON = {"state": VERSION.state, "subject": VERSION.subject, "detail": VERSION.detail, "agent": False}


class Fake:
    """watch_state.py, triage_state.py, and gh as the picture reads them"""

    def __init__(self, code: int) -> None:
        self.code = code
        self.seen: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.seen.append(cmd)
        if cmd[1].endswith("watch_state.py") and "--host" in cmd:  # #745: the picture's host sections, read alone
            return watch_out.answering(subprocess.CompletedProcess(cmd, 0, "", ""))
        if cmd[1].endswith("watch_state.py"):
            rows = [{"state": "BOT_FAILED", "subject": REPO, "detail": "failed", "agent": True}, VERSION_JSON]
            out = "".join(json.dumps(r) + "\n" for r in rows) if "--json" in cmd else "BOT_FAILED table\n"
            done = subprocess.CompletedProcess(cmd, self.code, out, "")
            return watch_out.answering(done) if "--json" in cmd else done
        if cmd[1].endswith("triage_state.py"):
            line = '{"number": 4, "state": "NEW", "title": "t", "note": ""}\n'
            return answering(subprocess.CompletedProcess(cmd, 0, line, ""))
        answers = {
            ("gh", "pr"): "[]",
            ("gh", "repo"): "main\n",
            ("gh", "release"): '{"tagName": "v1.0.0", "publishedAt": "2026-10-06T12:00:00Z"}',
            ("gh", "api"): '{"data": {"search": {"nodes": []}}}',  # spec 012's AGENT_AS_PERSON search
            ("gh", "issue"): "[]",  # spec 014's shipmill-upgrade issues
        }
        return subprocess.CompletedProcess(cmd, 0, answers[(cmd[0], cmd[1])], "")


def host() -> str:
    """The host's gh login, the maintainer of a config without [agents.roles] (spec 036)"""
    return "octocat"


def repo_with_release(root: Path, repo: str = REPO) -> Path:
    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

    root.mkdir()
    git("init", "-q", "-b", "main")
    git("remote", "add", "origin", f"git@github.com:{repo}.git")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "one")
    git("tag", "v1.0.0")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    return root.resolve()


FAILED = {"state": "BOT_FAILED", "subject": REPO, "detail": "failed", "agent": True, "fix": "rerun it"}
PASSED = Row("PRS_OPEN", REPO, "#8", False, named=(8,))  # #3818: the watch's row, the pull request it lists
VERSION_ROW = VERSION  # as the watch's result holds it: its row, with what its detail says (#3818)
NEW = TriageRow(4, "NEW", "t", "", 2, 1, "agent", "triage")


@pytest.mark.parametrize("code", [0, 1])
def test_s009_14_rows_json_and_the_exit_code_stay_spec_008s(tmp_path: Path, code: int) -> None:
    """S-169-31: the picture, --rows and --json exit 1 exactly when a row needs action, whatever the verdict"""
    root = checkout(tmp_path / "repo")
    rows = (FAILED if code else PASSED, VERSION_ROW)
    picture = shipmill(new_host(tmp_path, Reads(rows, issues=(NEW,))), "--repo", str(root), "status", "--text")
    assert picture.code == code
    heading = "STUCK" if code else "WAITS ON YOU"  # a pull request no gate lands: yours, no action row
    first, second, *_, facts_line = picture.out.splitlines()  # #3943: the facts line comes last
    assert first == f"{REPO} (https://github.com/{REPO}): {heading}"
    assert second.startswith("  repo           in sync at v1.0.0")
    assert facts_line.startswith("  facts          ")
    assert f"  to triage      #4 https://github.com/{REPO}/issues/4" in picture.out
    listed = Reads(rows)
    shown = shipmill(new_host(tmp_path, listed), "--repo", str(root), "status", "--rows", "--text")
    assert shown.code == code and shown.out.split()[0] == str(rows[0]["state"])
    assert len(listed.asked) == 1 and listed.triaged == []  # the watch alone
    read = shipmill(new_host(tmp_path, Reads(rows, issues=(NEW,))), "--repo", str(root), "status", "--json")
    assert read.code == code and read.answer["rows"][0]["state"] == rows[0]["state"]


def app_checkout(tmp_path: Path, app_id: bool = True, key: bool = True) -> tuple[Path, Path]:
    """A checkout of the App's repo whose config at origin/HEAD names its app_id, and a home with its key"""
    config = 'name = "demo"\nmode = "off"\n\n[agents]\nprompt = "/t"\nmode = "headless"\n'
    root = checkout(tmp_path / "repo", config + (f"app_id = {test_app.APP_ID}\n" if app_id else ""), repo=test_app.REPO)
    home = tmp_path / "home"
    if key:
        path = default_key(test_app.APP_ID, home)
        path.parent.mkdir(parents=True)
        path.write_text("not a real key\n", encoding="utf-8")
        path.chmod(0o600)
    return root, home


def app_host(tmp_path: Path, home: Path, reads: Reads, check: Check, login: LoginOf) -> Host:
    def apps(repo: str, state: Path | None, given: Path) -> tuple[Check, LoginOf]:
        assert given == home
        return check, login

    return new_host(tmp_path, reads, home=home, apps=apps)


type Check = Callable[[int, Path], Identity]


def no_login(app_id: int, key: Path) -> str | None:
    raise AssertionError("the App check gave the login")


def identity(app_id: int, key: Path) -> Identity:
    return Identity(app_id, test_app.BOT.removesuffix("[bot]"), 99, key)


def test_s009_15_with_the_app_the_reads_pass_its_bot_login(tmp_path: Path) -> None:
    root, home = app_checkout(tmp_path)
    reads = Reads((PASSED, VERSION_ROW))
    ran = shipmill(app_host(tmp_path, home, reads, identity, no_login), "--repo", str(root), "status", "--text")
    assert ran.code == 0
    report_read, *sections = reads.asked
    assert report_read.bot_login == test_app.BOT and not report_read.trusted_only
    assert [s.bot_login for s in sections] == [None, None]  # the host sections read no issue (#745)
    assert reads.triaged[0].setup.bot_login == test_app.BOT
    assert "  factory        can't check here: no launchd" in ran.out.splitlines()


@pytest.mark.parametrize("job_key", [True, False])
def test_s009_27_the_login_reads_with_the_key_the_app_check_would_use(tmp_path: Path, job_key: bool) -> None:
    # the launchd job's --app-key, else the default key: gate_of's choice
    root, home = app_repo(tmp_path)
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    passed = tmp_path / "job.pem"
    passed.write_text("not a real key\n", encoding="utf-8")
    args = ["shipmill", "gate", test_app.REPO, *(["--app-key", str(passed)] if job_key else []), "--repo-dir", "/x"]
    with (agents / f"{label(test_app.REPO)}.plist").open("wb") as handle:
        plistlib.dump({"ProgramArguments": args}, handle)
    seen: list[Path] = []

    def login(app_id: int, key: Path) -> str:
        seen.append(key)
        return test_app.BOT

    assert app_login(test_app.REPO, test_app.APP_ID, home, "darwin", login) == test_app.BOT
    assert seen == [passed if job_key else default_key(test_app.APP_ID, home)]


def app_repo(tmp_path: Path, app_id: bool = True, key: bool = True) -> tuple[Path, Path]:
    """The App's repo with its config in the working tree, as factory reads it, and a home with its key"""
    root = repo_with_release(tmp_path / "repo", test_app.REPO)
    (root / ".github").mkdir()
    config = 'name = "demo"\nmode = "off"\n[agents]\nprompt = "/t"\nmode = "headless"\n'
    config += f"app_id = {test_app.APP_ID}\n" if app_id else ""
    (root / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    home = tmp_path / "home"
    if key:
        path = default_key(test_app.APP_ID, home)
        path.parent.mkdir(parents=True)
        path.write_text("not a real key\n", encoding="utf-8")
        path.chmod(0o600)
    return root, home


def no_check(app_id: int, key: Path) -> Identity:
    raise AssertionError("--rows reads no App check")


def test_s009_27_rows_reads_with_the_apps_bot_login(tmp_path: Path) -> None:
    """#311: --rows reads no App check, and still passes the bot's login, read with the App's key, so its
    questions read answered; the picture and --json take it from the App check"""
    root, home = app_checkout(tmp_path)
    reads = Reads()
    seen: list[Path] = []

    def login(app_id: int, key: Path) -> str:
        seen.append(key)
        return test_app.BOT

    host = app_host(tmp_path, home, reads, no_check, login)
    assert shipmill(host, "--repo", str(root), "status", "--rows").code == 1
    assert [a.bot_login for a in reads.asked] == [test_app.BOT]
    assert seen == [default_key(test_app.APP_ID, home)]


@pytest.mark.parametrize("flag", ["--rows", "--json"])
@pytest.mark.parametrize(("app_id", "key"), [(False, True), (True, False)])
def test_s009_27_without_an_app_id_or_its_key_rows_and_json_read_as_before(
    tmp_path: Path, flag: str, app_id: bool, key: bool
) -> None:
    root, home = app_checkout(tmp_path, app_id=app_id, key=key)
    reads = Reads()

    def login(app_id: int, key: Path) -> str:
        raise AssertionError("no login read without an app_id or its key")

    host = app_host(tmp_path, home, reads, no_check, login)
    assert shipmill(host, "--repo", str(root), "status", flag).code == 1
    assert reads.asked[0].bot_login is None


def test_s009_27_a_refused_login_read_says_so_and_reads_as_before(tmp_path: Path) -> None:
    root, home = app_checkout(tmp_path)
    reads = Reads()

    def login(app_id: int, key: Path) -> str:
        raise ShipmillError("GitHub refused the JWT: Bad credentials")

    ran = shipmill(app_host(tmp_path, home, reads, no_check, login), "--repo", str(root), "status", "--rows")
    assert ran.code == 1
    assert reads.asked[0].bot_login is None
    (note,) = ran.answer["notes"]
    assert note.startswith("the App's bot login is unknown, so its questions read unanswered: ")
    assert "GitHub refused the JWT" in note


def test_s009_27_a_failed_app_check_still_reads_with_the_bot_login(tmp_path: Path) -> None:
    """The App isn't installed: the picture shows the failure, and its questions still read answered"""
    root, home = app_checkout(tmp_path)
    reads = Reads((PASSED, VERSION_ROW))

    def check(app_id: int, key: Path) -> Identity:
        raise ShipmillError(f"app demo-agent is not installed on {test_app.REPO}")

    host = app_host(tmp_path, home, reads, check, lambda app_id, key: test_app.BOT)
    ran = shipmill(host, "--repo", str(root), "status", "--text")
    assert ran.code == 0
    assert reads.asked[0].bot_login == test_app.BOT and reads.triaged[0].setup.bot_login == test_app.BOT
    assert [s.bot_login for s in reads.asked[1:]] == [None, None]  # the host sections read no issue (#745)
    factory = "  factory        1 problem(s): github app not connected: app demo-agent is not installed on romamo/demo"
    assert factory in ran.out
    assert "needs decision" not in ran.out


URL = f"https://github.com/{REPO}"


def test_s009_16_the_heading_is_the_repo_its_link_and_the_verdict_with_no_reasons_list() -> None:
    found = facts(
        Row("BOT_FAILED", "stable", f"failure: {URL}/actions/runs/1", True, run=f"{URL}/actions/runs/1"),
        Row("HOLD", "#3", "freeze", False),
    )
    text = lines(found)
    assert text[0] == f"{REPO} ({URL}): STUCK"
    assert not any(line.startswith("  - ") for line in text)
    assert text[1] == f"  repo           in sync at v0.26.0, BOT_FAILED {URL}/actions/runs/1"
    assert f"  hold           #3 {URL}/issues/3" in text
    assert lines(facts())[0] == f"{REPO} ({URL}): IDLE"


def test_s009_16_the_whole_summary_reads_as_the_spec_shows_it() -> None:
    found = facts(
        Row("NEEDS_DECISION", REPO, "#206", False, named=(206,)),
        issues=[Issue(206, "NEEDS_DECISION"), Issue(26, "POSTPONED")],
        gate=gate(agents=dataclasses.replace(AGENTS, mode=Mode.INTERACTIVE)),
    )
    assert report(found).text(REPO) == "\n".join(
        [
            f"{REPO} ({URL}): WAITS ON YOU",
            "  repo           in sync at v0.26.0, release ok",
            f"  needs decision #206 {URL}/issues/206",
            "                 fix: answer the needs-decision question on each item named",
            f"  parked         #26 {URL}/issues/26 postponed",
            f"  open issues    2 {URL}/issues",
            "  pull requests  none",
            f"  now            {NOT_RECORDED}",  # #3943: what runs and landed, after the work
            f"  last           {NOT_RECORDED}",
            AUTONOMY,
            "  mode           interactive",
            "  landing        propose: the gate reviews and labels shipmill-ready, a person merges",
            "  factory        OK",
            "",
        ]
    )


@pytest.mark.parametrize(
    ("row", "shown"),
    [
        (Row("HOLD", "#3", "freeze; opened by @a", False), f"  hold           #3 {URL}/issues/3"),
        (Row("INCIDENT_OPEN", "#4", "down; open 1 h", True), f"  incident       #4 {URL}/issues/4"),
        (Row("POSTMORTEM_DUE", "#5", "down; closed 1 h ago", False), f"  postmortem     #5 {URL}/issues/5"),
        (
            Row("PROMOTION_DUE", "prod", "#8 v1.2.0: gh workflow run x", False, named=(8,)),
            f"  promotion      prod #8 {URL}/issues/8",
        ),
        (
            Row("OPERATE_FAILED", "operate.yml", f"failure: {URL}/actions/runs/2", True),
            "  operate        operate.yml failure: ",
        ),
        (Row("UNHEALTHY", "prod", "v1.2.0: failing, since 1 h ago", False), "  operate        prod v1.2.0: failing"),
        (Row("UNTRUSTED", REPO, "#9", False, named=(9,)), f"  untrusted      #9 {URL}/issues/9"),
        (Row("BRANCH_DELETE_OFF", REPO, "turn it on: gh api x", False), "  branches       merged branches kept"),
        (
            Row(
                "SHIPMILL_OUTDATED",
                "plugin user",
                "0.25.0, latest v0.26.0; claude plugin update x",
                False,
                fix="claude plugin update x",
            ),
            "  factory        1 problem(s): shipmill 0.26.0, update available: claude plugin update x",
        ),
    ],
)
def test_s009_16_each_reason_is_a_line_of_the_summary(row: Row, shown: str) -> None:
    found = facts(row)
    assert report(found).verdict in (Verdict.STUCK, Verdict.WAITS)
    assert any(line.startswith(shown) for line in lines(found))


def test_s009_16_the_gate_reasons_are_lines_too() -> None:
    no_job = facts(gate=gate(job=None))
    assert report(no_job).verdict is Verdict.WAITS
    assert "  factory        1 problem(s): gate no launchd job on this Mac; shipmill factory" in lines(no_job)
    no_app = facts(gate=gate(agents=dataclasses.replace(AGENTS, app_id=None), app=None))
    assert report(no_app).verdict is Verdict.WAITS
    assert "  factory        1 problem(s): github app not active; shipmill factory" in lines(no_app)
    old_cli = facts(cli="0.25.0")
    assert report(old_cli).verdict is Verdict.WAITS
    assert shipmill_line(old_cli) == (
        "  shipmill       0.25.0, plugin user 0.26.0, local 0.26.0, update available: uv tool upgrade shipmill"
    )


@pytest.mark.parametrize(
    ("main_", "shown"),
    [
        (Main("main", SHA, SHA, 0, 0, True), "in sync"),
        (Main("main", SHA, "b" * 40, 0, 2, True), f"2 behind: git -C {CHECKOUT} pull --ff-only"),  # S-011-16
        (Main("main", SHA, "b" * 40, 0, 2, False), f"2 behind: git -C {CHECKOUT} fetch origin main:main"),
        (Main("main", SHA, "b" * 40, 1, 0, True), "1 ahead"),
        (Main("main", SHA, "b" * 40, 1, 2, True), "diverged (1 ahead, 2 behind)"),
        (Main("main", None, SHA, 0, 0, False), "no local main"),
    ],
)
def test_s009_17_the_repo_line_compares_local_with_github(main_: Main, shown: str) -> None:
    assert lines(facts(main=main_))[1] == f"  repo           {shown} at v0.26.0, release ok"


def test_s009_17_the_repo_line_names_the_version_and_the_release_problem() -> None:
    assert lines(facts(version=Described("v0.26.0", 3)))[1] == "  repo           in sync at v0.26.0 +3, release ok"
    assert lines(facts(version=Described(None, 5)))[1] == "  repo           in sync, no release yet, release ok"
    rows = (
        Row("BOT_STALLED", "nightly", "due and not running: 02:00", True),
        Row("WORK_BRANCH_STALE", "stable", "at abc, and no run", True),
        Row("NOT_PUBLISHED", "v0.26.0", "x 0.26.0 missing from PyPI", True),
        Row("BOT_OK", "rc", "", False),
        Row("PUBLISHED", "v0.24.0", "on PyPI", False),
    )
    assert lines(facts(*rows))[1] == (
        "  repo           in sync at v0.26.0, BOT_STALLED nightly; WORK_BRANCH_STALE stable; NOT_PUBLISHED v0.26.0"
    )


def test_a_failing_plan_is_stuck_and_named_on_the_repo_line() -> None:
    # #276: watch_state.py reports a failing `shipmill plan` as BOT_PLAN_FAILED and reads on
    fix = "on an up-to-date main: uvx --from t shipmill --repo /work/r plan --event schedule --dry-run"
    found = facts(Row("BOT_PLAN_FAILED", "release.yml", "shipmill plan failed: shipmill: bad line", False, fix=fix))
    assert report(found).verdict is Verdict.STUCK
    assert lines(found)[1] == "  repo           in sync at v0.26.0, BOT_PLAN_FAILED release.yml"
    assert lines(found)[2].strip() == f"fix: {fix}"


def test_s009_17_a_repo_without_a_release_workflow_says_so_and_is_no_reason() -> None:
    found = facts(Row("BOT_NONE", REPO, 'no release policy: releases by "tag X"', False))
    assert lines(found)[1] == "  repo           in sync at v0.26.0, no release workflow"
    assert report(found).verdict is Verdict.IDLE


def test_s009_18_each_item_has_its_own_link_never_a_search() -> None:
    rows = (Row("NEEDS_DECISION", REPO, "#6 #9", False, named=(6, 9)), Row("PRS_OPEN", REPO, "#8", False, named=(8,)))
    issues = [
        Issue(6, "NEEDS_DECISION"),
        Issue(5, "NEW"),
        Issue(4, "NEEDS_PR"),
        Issue(3, "IN_PROGRESS"),
        Issue(2, "TRIAGED"),
        Issue(11, "BLOCKED"),
        Issue(1, "SUSPECT_CLOSE"),
    ]
    pulls = [
        Pull(9, False, MergeState.CLEAN, "main"),
        Pull(8, False, MergeState.UNKNOWN, "main"),
        Pull(7, True, MergeState.DRAFT, "main"),
    ]
    found = facts(*rows, issues=issues, pulls=pulls)
    text = lines(found)
    assert text[1:13] == [  # #3943: the autonomy line follows the work
        "  repo           in sync at v0.26.0, release ok",
        f"  needs decision #6 {URL}/issues/6",
        f"                 #9 {URL}/pull/9",
        "                 fix: answer the needs-decision question on each item named",
        f"  suspect close  #1 {URL}/issues/1",
        f"  to triage      #5 {URL}/issues/5",
        f"  to build       #4 {URL}/issues/4",
        f"  in progress    #3 {URL}/issues/3",
        f"  to land        #8 {URL}/pull/8",
        f"  parked         #11 {URL}/issues/11",
        f"                 #2 {URL}/issues/2 triaged",
        f"  drafts         #7 {URL}/pull/7: gh pr ready 7 -R {REPO} once it is ready",
    ]
    assert not any("?q=" in line for line in text)
    assert texts(report(found)) == ["issue #6 waits on your decision", "pull request #9 waits on your decision"]


def test_s009_18_an_untrusted_pull_request_links_to_the_pull() -> None:
    found = facts(Row("UNTRUSTED", REPO, "#9", False, named=(9,)), pulls=[Pull(9, False, MergeState.CLEAN, "main")])
    assert f"  untrusted      #9 {URL}/pull/9" in lines(found)


def test_s009_19_open_issues_and_pull_requests_are_counted_with_the_list_link() -> None:
    found = facts(
        issues=[Issue(5, "NEW"), Issue(4, "TRIAGED"), Issue(1, "SUSPECT_CLOSE")],
        pulls=[Pull(9, False, MergeState.CLEAN, "main")],
    )
    text = lines(found)
    assert f"  open issues    2 {URL}/issues" in text
    assert f"  pull requests  1 {URL}/pulls" in text
    assert {"  open issues    none", "  pull requests  none"} <= set(lines(facts()))


@pytest.mark.parametrize(
    ("changed", "shown"),
    [
        (gate(), "OK, launchd every 15 min"),
        (gate(job=job(loaded=False)), "not loaded, launchd every 15 min"),
        (gate(job=job(last_run=NOW - dt.timedelta(hours=1))), "stale: last run 1 h ago, launchd every 15 min"),
        (gate(job=job(last_exit="2")), "failed: exit 2, launchd every 15 min"),
        (
            gate(job=job(last="shipmill: the gate needs a clean checkout", failed=True)),
            "failed: shipmill: the gate needs a clean checkout, launchd every 15 min",
        ),
        (
            gate(job=job(last="UNCHANGED: same findings as session s; retried after 2026-10-08T09:00+00:00")),
            "cooldown: same findings, retry 2026-10-08T09:00+00:00, launchd every 15 min",
        ),
        (
            gate(job=job(last="WAITING: session s1 waits on you: claude attach s1")),
            "waiting on you: claude attach s1, launchd every 15 min",
        ),
        (
            gate(job=job(last="HELD: held by shipmill-hold #3, #4: no session starts")),
            f"held by #3 {URL}/issues/3, #4 {URL}/issues/4, launchd every 15 min",
        ),
        (gate(launchd=False, job=None), "can't check here: no launchd"),
        (gate(job=None), "no launchd job on this Mac"),
        (gate(agents=None), "none: no [agents] in the config"),
    ],
)
def test_s009_20_the_gate_line_reads_ok_or_the_problem(changed: Gate, shown: str) -> None:
    assert f"  gate           {shown}" in checked(facts(gate=changed))


def test_s009_21_the_mode_and_github_app_lines() -> None:
    assert "  mode           headless" in lines(facts())
    assert "  mode           interactive (not set)" in lines(facts(gate=gate(mode_set=False)))
    assert "  github app     active" in checked(facts())
    no_app = gate(agents=dataclasses.replace(AGENTS, app_id=None), app=None)
    assert "  github app     not active" in checked(facts(gate=no_app))
    failed = gate(app=None, app_error="the App isn't installed")
    assert "  github app     not connected: the App isn't installed" in checked(facts(gate=failed))


def test_s009_22_the_shipmill_line_shows_the_version_and_the_updates() -> None:
    assert shipmill_line(facts()) == "  shipmill       0.26.0, up to date"
    update = "claude plugin update shipmill@shipmill"
    old = Row("SHIPMILL_OUTDATED", "plugin user", f"0.25.0, latest v0.26.0; {update}", False, fix=update)
    plugin = Row(  # #3818: with what its detail says, as the watch makes it
        "SHIPMILL_VERSION",
        "shipmill",
        "latest v0.26.0; plugin: user 0.25.0 (/x)",
        False,
        latest="v0.26.0",
        plugin="user 0.25.0",
        versions=("0.25.0",),
    )
    found = dataclasses.replace(facts(cli="0.25.0"), rows=[old, plugin])
    assert shipmill_line(found) == (
        "  shipmill       0.25.0, update available: claude plugin update shipmill@shipmill; uv tool upgrade shipmill"
    )


def test_s009_23_empty_lines_are_dropped_and_the_fixed_ones_always_shown() -> None:
    labels = [line[2:16].strip() for line in lines(facts())[1:]]
    assert labels == [  # #3943: now and last after the work, then the settings
        "repo",
        "open issues",
        "pull requests",
        "now",
        "last",
        "autonomy",
        "mode",
        "landing",
        "factory",
    ]
    bare = [line[2:16].strip() for line in lines(facts(gate=gate(agents=None)))[1:]]
    assert bare == ["repo", "open issues", "pull requests", "now", "last", "autonomy", "factory"]


def test_s009_23_gate_sessions_and_runs_are_counted_with_their_links() -> None:
    rows = (  # #3818: with what their detail says, as the watch makes them
        Row("AGENT_SESSION", "s1", "gate busy, started 1 min ago: shipmill acme/web", False, who="gate", doing="busy"),
        Row("AGENT_SESSION", "s2", "interactive busy, started 1 min ago: me", False, who="interactive", doing="busy"),
        Row(
            "RUNS_ACTIVE",
            "CI",
            f"in_progress 1 min: push on main, {URL}/actions/runs/3",
            False,
            run=f"{URL}/actions/runs/3",
        ),
    )
    text = lines(facts(*rows))
    assert "  sessions       1: gate busy (s1)" in text
    assert f"  runs           1: CI {URL}/actions/runs/3" in text
    # #1014: what the run's jobs do follows its link, past a "; "
    noted = Row(
        "RUNS_ACTIVE",
        "CI",
        f"in_progress 1 min: push on main, {URL}/actions/runs/4; running: a since 11:00 UTC, b since 11:01 UTC",
        False,
        run=f"{URL}/actions/runs/4",
    )
    assert f"  runs           1: CI {URL}/actions/runs/4" in lines(facts(noted))
    headless = gate(job=job(last="RUNNING: session s is still working: claude attach s"))
    found = facts(gate=headless)
    assert report(found).verdict is Verdict.WORKING
    assert "  sessions       1: gate log RUNNING: session s is still working: claude attach s" in lines(found)


def test_s009_24_open_pull_requests_are_listed_to_land_newest_first() -> None:
    row = Row("PRS_OPEN", REPO, "#408 #409", False, named=(408, 409))
    found = facts(row, issues=[Issue(3, "IN_PROGRESS"), Issue(2, "TRIAGED")])
    text = lines(found)
    assert text[2:6] == [  # #3943: no autonomy line before them
        f"  in progress    #3 {URL}/issues/3",
        f"  to land        #409 {URL}/pull/409",
        f"                 #408 {URL}/pull/408",
        f"  parked         #2 {URL}/issues/2 triaged",
    ]
    assert not any(line.startswith("  other") for line in text)
    assert not any(line.startswith("  to land") for line in lines(facts()))


def test_3818_the_pull_requests_to_land_are_the_rows_named_never_its_detail() -> None:
    # #3818: a detail in another form no longer stops the report, nor changes what it lists
    found = report(facts(Row("PRS_OPEN", REPO, "#408, #409", False, named=(408, 409)), gate=gate(agents=NO_PRS)))
    assert found.working == ["pull request #409 #408 to land"]


@pytest.mark.parametrize(
    ("autonomy", "shown"),
    [
        (AutonomyPolicy(land=Autonomy.ACT), "act: the gate merges pull requests on green CI"),
        (AutonomyPolicy(), "propose: the gate reviews and labels shipmill-ready, a person merges"),
        (OBSERVE, "observe: the gate reviews in its session only and lands nothing"),
    ],
)
def test_s009_25_the_landing_line_says_whether_the_gate_lands_pull_requests(
    autonomy: AutonomyPolicy, shown: str
) -> None:
    # spec 040: the landing line reads [autonomy] land, never [agents] prs
    for agents in (AGENTS, NO_PRS):
        text = lines(facts(gate=gate(agents=agents), autonomy=autonomy))
        assert text[text.index("  mode           headless") + 1] == f"  landing        {shown}"
    assert not any(line.startswith("  landing") for line in lines(facts(gate=gate(agents=None))))


def test_s009_26_pull_requests_no_gate_lands_wait_on_you() -> None:
    row = Row("PRS_OPEN", REPO, "#408 #409", False, named=(408, 409))
    off = report(facts(row, autonomy=OBSERVE))
    assert off.verdict is Verdict.WAITS
    assert texts(off) == ["pull request #409 #408 wait to land: [autonomy] land is observe, so no session lands them"]
    bare = report(facts(Row("PRS_OPEN", REPO, "#7", False, named=(7,)), gate=gate(agents=None)))
    assert bare.verdict is Verdict.WAITS
    assert texts(bare) == ["pull request #7 wait to land: no gate lands pull requests (no [agents] in the config)"]


def test_s009_26_pull_requests_the_gate_lands_are_work_not_waiting() -> None:
    found = report(facts(Row("PRS_OPEN", REPO, "#408 #409", False, named=(408, 409)), gate=gate(agents=NO_PRS)))
    assert found.verdict is Verdict.WORKING
    assert (found.reasons, found.working) == ([], ["pull request #409 #408 to land"])
    assert report(facts(autonomy=OBSERVE)).verdict is Verdict.IDLE


@pytest.mark.parametrize("state", ["HANDOFF_DUE", "VERIFY_DUE", "NO_ASSIGNEE"])
def test_a_person_items_session_work_is_listed_to_triage(state: str) -> None:
    # spec 017: a hand-off to post, a done report to check, an assignee to ask for: a session's to do
    found = facts(issues=[Issue(7, state, "labelled human")])
    assert f"  to triage      #7 {URL}/issues/7" in lines(found)
    assert f"  open issues    1 {URL}/issues" in lines(found)
    assert report(found).verdict is Verdict.IDLE


@pytest.mark.parametrize("state", ["VERIFY_DUE", "CHECK_FAILED"])
def test_s042_8_a_parent_whose_check_is_due_or_failed_is_listed_to_triage(state: str) -> None:
    # spec 042: running a parent's ## Check, or filing the fix once it failed, is a session's to do
    found = facts(issues=[Issue(12, state, "check failed 2026-10-21T10:00:00Z children 2/2 closed")])
    assert f"  to triage      #12 {URL}/issues/12" in lines(found)
    assert f"  open issues    1 {URL}/issues" in lines(found)
    assert report(found).verdict is Verdict.IDLE


def test_a_person_item_with_its_person_is_parked_with_the_logins_it_waits_on() -> None:
    issue = Issue(7, "WITH_PERSON", "with @ann since 2026-10-09T10:00:00Z", ("ann", "bo-b"))
    found = facts(issues=[issue, Issue(4, "TRIAGED")])
    text = lines(found)
    assert text[1:4] == [  # #3943: the autonomy line follows the work
        "  repo           in sync at v0.26.0, release ok",
        f"  parked         #7 {URL}/issues/7 (@ann @bo-b)",
        f"                 #4 {URL}/issues/4 triaged",
    ]
    assert f"  open issues    2 {URL}/issues" in text
    assert report(found).verdict is Verdict.IDLE  # never an action, never waits on you


def test_853_a_persons_pull_request_is_parked_with_whom_it_waits_on_not_to_land() -> None:
    # a pull request the maintainer holds for their own merge: labelled role:maintainer and assigned
    people = ((158, ("@ann", "@bo-b")), (160, ("@romamo",)))
    held = Row("PRS_PARKED", REPO, "WITH_PERSON #158 (@ann @bo-b) #160 (@romamo)", False, people=people)
    found = facts(held, Row("PRS_OPEN", REPO, "#161", False, named=(161,)), issues=[Issue(4, "TRIAGED")])
    text = lines(found)
    assert text[2:6] == [  # #3943: no autonomy line before them
        f"  to land        #161 {URL}/pull/161",
        f"  parked         #4 {URL}/issues/4 triaged",
        f"                 #160 {URL}/pull/160 (@romamo)",
        f"                 #158 {URL}/pull/158 (@ann @bo-b)",
    ]
    assert not any("160" in line for line in text if "to land" in line) and "PRS_PARKED" not in "\n".join(text)
    # #3818: the row's people, never its detail: one in another form no longer stops the report
    other = dataclasses.replace(held, detail="#160 (@romamo) trailing")
    assert lines(facts(other, Row("PRS_OPEN", REPO, "#161", False, named=(161,)), issues=[Issue(4, "TRIAGED")])) == text


def test_a_person_items_close_to_check_is_listed_with_suspect_close_and_not_open() -> None:
    issues = [Issue(9, "VERIFY_CLOSED", "closed by @ann: run its ## Check"), Issue(1, "SUSPECT_CLOSE"), Issue(5, "NEW")]
    text = lines(facts(issues=issues))
    assert text[1:5] == [  # #3943: the autonomy line follows the work
        "  repo           in sync at v0.26.0, release ok",
        f"  suspect close  #1 {URL}/issues/1",
        f"  verify close   #9 {URL}/issues/9: run its ## Check",
        f"  to triage      #5 {URL}/issues/5",
    ]
    assert f"  open issues    1 {URL}/issues" in text


def test_a_chain_item_without_a_gate_waits_on_you_with_its_fix() -> None:
    detail = "ready in o/x, whose .github/shipmill.toml has no [agents] table: no gate takes it up, so its chain stalls"
    fix = "set up a gate on o/x (/shipmill:shipmill-setup o/x), or do o/x#3 by hand"
    found = facts(Row("CHAIN_NO_GATE", "o/x#3", detail, False, fix=fix))
    assert report(found).verdict is Verdict.WAITS
    assert texts(report(found)) == [f"CHAIN_NO_GATE o/x#3: {detail}"]
    text = lines(found)
    assert text[2:4] == [  # #3943: no autonomy line before them
        f"  chain          CHAIN_NO_GATE o/x#3 https://github.com/o/x/issues/3: {detail}",
        f"                 fix: {fix}",
    ]
    assert not any(line.startswith("  other") for line in text)


def test_a_chain_walk_that_fails_waits_on_you_with_its_fix() -> None:
    fix = f"see why: uv run --no-project python chains.py show --trusted-only {REPO}#4"
    found = facts(Row("CHAIN_UNREADABLE", REPO, "error: gh api graphql failed", False, fix=fix))
    assert report(found).verdict is Verdict.WAITS
    text = lines(found)
    assert text[2:4] == [  # #3943: no autonomy line before them
        f"  chain          CHAIN_UNREADABLE {REPO}: error: gh api graphql failed",
        f"                 fix: {fix}",
    ]
    assert not any(line.startswith("  other") for line in text)


def test_status_reads_a_with_person_lines_assignees_and_refuses_one_without() -> None:
    line = {"number": 7, "state": "WITH_PERSON", "title": "@evil text", "note": "with @ann", "assignees": ["ann"]}
    assert parse_issues(json.dumps(line) + "\n") == [Issue(7, "WITH_PERSON", "with @ann", ("ann",))]
    other = {"number": 4, "state": "NEW", "title": "t", "note": ""}
    assert parse_issues(json.dumps(other) + "\n") == [Issue(4, "NEW", "", ())]
    malformed: list[dict[str, object]] = [{}, {"assignees": []}, {"assignees": ["ann", "a b"]}, {"assignees": "ann"}]
    for bad in malformed:
        raw = {"number": 7, "state": "WITH_PERSON", "title": "t", "note": "", **bad}
        with pytest.raises(ShipmillError, match="WITH_PERSON line without its assignees"):
            parse_issues(json.dumps(raw) + "\n")


def test_s030_15_a_closed_vetoed_issue_says_closed_and_is_not_counted_open() -> None:
    vetoed = {"number": 9, "state": "VETOED", "title": "t", "note": "closed, vetoed by @amy", "closed": True}
    new = {"number": 5, "state": "NEW", "title": "t", "note": ""}
    issues = parse_issues(json.dumps(vetoed) + "\n" + json.dumps(new) + "\n")
    text = lines(facts(issues=issues))
    assert f"  to triage      #9 {URL}/issues/9 (closed)" in text
    assert f"  open issues    1 {URL}/issues" in text


def test_status_places_every_state_triage_state_acts_on() -> None:
    placed = {s for s in table() if issue_bucket(s) in ISSUE_BUCKETS} | CLOSED_STATES
    assert placed >= triage_rows.ACTION
    assert "WITH_PERSON" in placed
