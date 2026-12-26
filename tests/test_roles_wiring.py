"""Spec 036, #640: the resolved roles reach the state scripts through the gate, the watch, and
`shipmill status`, and a team-only person's item reads without error"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.agents import AgentsConfig, RolesConfig
from shipmill.autonomy import Autonomy, AutonomyPolicy, Hold
from shipmill.bundle import skills_dir
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.errors import ReleaseError
from shipmill.host.git import Git
from shipmill.reconcile.state_read import StateRead, watch_words
from shipmill.requires import running
from shipmill.roles import resolve
from shipmill.state import triage as triage_state
from shipmill.status import TEAM, Issue, parse_issues, report

from . import watch_out
from .old_tick import decide
from .prompt_text import headless_prompt, interactive_prompt, role_line
from .test_gate import DAY, ISSUES, NO_PRUNE, NOW, QUIET_ROWS, FakeClaude, bg
from .test_gate import checkout as checkout  # the fixture
from .test_s169_status import NEEDED, shipmill
from .test_s169_status import Reads as StatusReads
from .test_s169_status import checkout as status_checkout
from .test_s169_status import host as status_host
from .test_status_picture import URL, facts, lines
from .test_triage_human import handoff, person, run_script
from .test_triage_state import first_page
from .tick_cases import gate
from .watch_lines import parse_findings

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

WATCH = skills_dir() / "github-ship-watch" / "scripts" / "watch_state.py"
TRIAGE = skills_dir() / "github-issue-triage" / "scripts" / "triage_state.py"
HOST = "amy"
TABLE = {"infra": ["ann", "bo"], "legal": ["@acme/legal"], "accounting": []}
FLAGS = [
    "--role",
    f"maintainer={HOST}",
    "--role",
    "infra=ann,bo",
    "--role",
    "legal=@acme/legal",
    "--role",
    f"accounting={HOST}",
]


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return triage_state


class Logins:
    """The host's gh login, counting each read; unreadable raises as host_login does"""

    def __init__(self, unreadable: bool = False) -> None:
        self.reads = 0
        self.unreadable = unreadable

    def __call__(self) -> str:
        self.reads += 1
        if self.unreadable:
            raise ReleaseError("gh api user failed: HTTP 401")
        return HOST


def agents(table: dict[str, list[str]] | None = None) -> AgentsConfig:
    roles = RolesConfig() if table is None else RolesConfig.parse(table)
    # land observe: QUIET_ROWS' open pull request is no work (S-040-9)
    observe = AutonomyPolicy(land=Autonomy.OBSERVE)
    return AgentsConfig(prompt="/triage {repo}", prs=None, retry_hours=24, roles=roles, autonomy=observe)


def tick(
    git: Git,
    config: AgentsConfig,
    login: Logins,
    rows: list[Finding],
    claude: FakeClaude | None = None,
) -> tuple[Action, list[StateRead], FakeClaude]:
    reads: list[StateRead] = []

    def findings(read: StateRead) -> list[Finding]:
        reads.append(read)
        return rows

    session = claude if claude is not None else FakeClaude()
    decision, _, _, _ = gate(
        git,
        "romamo/demo",
        lambda: config,
        session,
        findings,
        NOW,
        Hold,
        NO_PRUNE,
        login=login,
        roles=resolve,
    )
    return decision.action, reads, session


# -- S-036-5: the gate ---------------------------------------------------------------------


def test_s036_5_the_gate_passes_one_role_flag_per_resolved_role_to_watch_state(checkout: Git) -> None:
    login = Logins()
    action, reads, claude = tick(checkout, agents(TABLE), login, [ISSUES], FakeClaude([bg("old", "idle", "done")]))
    assert action is Action.LAUNCH
    (read,) = reads
    assert read.flags() == FLAGS
    command = watch_words("romamo/demo", checkout.root, read)
    assert command[-len(FLAGS) :] == FLAGS  # each flag and value its own argv item, never a shell string
    assert login.reads == 1  # once a tick: for the roles and the prompt both
    _, text = claude.launched[0]
    assert role_line(read.roles) in text


def test_s036_5_a_gate_that_never_set_roles_passes_the_maintainer_only_and_ticks_as_before(checkout: Git) -> None:
    login = Logins()
    action, reads, claude = tick(checkout, agents(), login, QUIET_ROWS)
    assert action is Action.QUIET and claude.launched == []
    assert reads[0].flags() == ["--role", f"maintainer={HOST}"]
    assert login.reads == 1


def test_s036_5_an_unreadable_login_for_the_maintainer_reads_no_state_and_exits_2(checkout: Git) -> None:
    # S-036-4's rule for the gate: the maintainer lists nobody and the login can't be read
    with pytest.raises(ReleaseError, match=r"\[agents\.roles\] maintainer lists nobody.*HTTP 401"):
        tick(checkout, agents(TABLE), Logins(unreadable=True), [ISSUES])


def test_s036_5_a_listed_maintainer_reads_no_login_on_a_quiet_tick(checkout: Git) -> None:
    login = Logins(unreadable=True)
    action, reads, _ = tick(checkout, agents({"maintainer": ["maria", "@acme/ops"]}), login, QUIET_ROWS)
    assert action is Action.QUIET
    assert reads[0].flags() == ["--role", "maintainer=maria,@acme/ops"]
    assert login.reads == 0


def test_s036_5_the_session_prompt_carries_the_role_line_in_both_modes() -> None:
    roles = resolve(RolesConfig.parse(TABLE), lambda: HOST)
    line = (
        f"Pass the same role flags to uvx shipmill=={running()} state triage and uvx shipmill=={running()} state"
        " watch when you read the state again:"
        f" --role maintainer={HOST} --role infra=ann,bo --role legal=@acme/legal --role accounting={HOST}"
    )
    assert role_line(roles) == line
    for build in (headless_prompt, interactive_prompt):
        text = build("/t {repo}", "romamo/demo", [ISSUES], NOW, HOST, None, roles)
        assert f"\n\n{line}\n\n" in text
        assert role_line(roles) not in build("/t {repo}", "romamo/demo", [ISSUES], NOW, HOST)


# -- S-036-5: watch_state.py ---------------------------------------------------------------


def test_s036_5_the_watch_has_triage_read_by_its_role_flags(ws: ModuleType) -> None:
    parser = ws.arguments()
    words = ["o/r", "--role", "maintainer=amy", "--role", "legal=@acme/legal"]
    w = watch_out.watch(role=ws.asked_of(parser, parser.parse_args(words)).role)
    asked = ws.triage_asked(w)
    assert asked.roles == ("maintainer=amy", "legal=@acme/legal")
    assert asked.setup.roles == w.asked.roles and asked.maintainers == {"amy"}
    assert ws.triage_asked(watch_out.watch()).roles == ()  # no flags, as an older gate passes


@pytest.mark.parametrize("flags", [["--role", "infra=ann"], ["--role", "maintainer="], ["--role", "Bad=ann"]])
def test_s036_5_watch_state_refuses_role_flags_triage_state_would_refuse(flags: list[str], tmp_path: Path) -> None:
    proc = watch_out.watched(
        subprocess.run(
            [sys.executable, str(WATCH), "o/r", *flags],
            capture_output=True,
            text=True,
            check=False,
            env={"XDG_STATE_HOME": str(tmp_path / "host-state"), "PATH": ""},
        )
    )
    assert proc.returncode == 2
    assert "--role" in proc.stderr and proc.stdout == ""


# -- S-036-5: shipmill status --------------------------------------------------------------


def status_repo(tmp_path: Path, roles: str = "") -> Path:
    """A checkout whose config at origin/HEAD sets [agents], and roles"""
    return status_checkout(tmp_path / "repo", f'{NEEDED}[agents]\nprompt = "/t"\n{roles}')


def test_s036_5_status_passes_the_role_flags_to_both_reads(tmp_path: Path) -> None:
    root = status_repo(tmp_path, '[agents.roles]\ninfra = ["ann"]\n')
    reads = StatusReads()
    ran = shipmill(status_host(tmp_path, reads, login=lambda: HOST), "--repo", str(root), "status", "--json")
    assert ran.code in (0, 1)
    report_read, *sections = reads.asked
    assert report_read.role == (f"maintainer={HOST}", "infra=ann")
    assert [s.role for s in sections] == [(), ()]  # the host sections (#745) read no issue, so no role flags
    (triaged,) = reads.triaged
    assert triaged.roles == (f"maintainer={HOST}", "infra=ann")


def test_s036_5_status_passes_the_roles_and_the_bot_login_to_the_triage_read(tmp_path: Path) -> None:
    root = status_repo(tmp_path)
    reads = StatusReads()
    shipmill(status_host(tmp_path, reads, login=lambda: HOST), "--repo", str(root), "status", "--json")
    (triaged,) = reads.triaged
    assert triaged.roles == (f"maintainer={HOST}",) and triaged.setup.roles is not None
    assert triaged.setup.bot_login is None  # no App: no bot login


def test_s036_5_status_with_an_unreadable_login_exits_2_before_any_read(tmp_path: Path) -> None:
    root = status_repo(tmp_path)
    reads = StatusReads()
    ran = shipmill(status_host(tmp_path, reads, login=Logins(unreadable=True)), "--repo", str(root), "status", "--rows")
    assert ran.code == 2 and "maintainer lists nobody" in ran.out
    assert reads.asked == [] and reads.gh == []


# -- S-036-13: the watch and status read ASSIGN_DUE and teams ------------------------------


def line(number: int, state: str, **extra: object) -> str:
    return json.dumps({"number": number, "state": state, "title": "t", "note": "", **extra})


def no_comments(number: int) -> list[tuple[str, str, str]]:
    raise AssertionError(f"read the comments of #{number}")


def test_s036_13_the_watch_counts_assign_due_as_a_triage_action(ws: ModuleType) -> None:
    assert "ASSIGN_DUE" in ws.TRIAGE_ACTION
    (row,) = ws.intake("o/r", 1, line(7, "ASSIGN_DUE", assign=["ann"]), [], no_comments)
    assert (row.state, row.detail, row.json()["agent"]) == ("ISSUES", "ASSIGN_DUE #7", True)
    assert decide(parse_findings(json.dumps(row.json())), [], None, NOW, DAY).action is Action.LAUNCH


def test_s036_13_the_watch_lists_a_with_person_items_teams(ws: ModuleType) -> None:
    out = "\n".join(
        [
            line(7, "WITH_PERSON", assignees=["ann"], teams=["@acme/legal"]),
            line(9, "WITH_PERSON", assignees=[], teams=["@acme/legal", "@acme/ops"]),
            line(5, "WITH_PERSON", assignees=["cy"]),  # read without --role flags: no teams key
        ]
    )
    (row,) = ws.intake("o/r", 0, out, [], no_comments)
    assert (row.state, row.detail) == (
        "ISSUES_OPEN",
        "WITH_PERSON #7 (@ann @acme/legal) #9 (@acme/legal @acme/ops) #5 (@cy)",
    )


def test_s036_13_status_lists_assign_due_to_triage() -> None:
    found = facts(issues=[Issue(7, "ASSIGN_DUE", "assign @ann (role:infra)")])
    assert f"  to triage      #7 {URL}/issues/7" in lines(found)


def test_s036_13_status_reads_a_team_only_with_person_line(ts: ModuleType, tmp_path: Path, ws: ModuleType) -> None:
    # triage_state.py's own line for a team-only role's item, read by the watch and by status
    waiting = person([handoff()], people=(), labels=("role:legal",))
    proc = run_script(
        tmp_path, first_page([waiting]), "--role", "maintainer=maria", "--role", "legal=@example-org/legal"
    )
    assert proc.returncode == 0, proc.stderr
    printed = "\n".join(entry for entry in proc.stdout.splitlines() if '"number"' in entry)
    (issue,) = parse_issues(printed + "\n")
    assert (issue.state, issue.assignees, issue.teams) == ("WITH_PERSON", (), ("@example-org/legal",))
    text = lines(facts(issues=[issue]))
    assert f"  parked         #7 {URL}/issues/7 (@example-org/legal)" in text
    assert report(facts(issues=[issue])).reasons == []
    (row,) = ws.intake("o/r", 0, printed, [], no_comments)
    assert row.detail == "WITH_PERSON #7 (@example-org/legal)"
    assert TEAM.pattern == ts.TEAM.pattern  # status reads teams by triage_state.py's rule
