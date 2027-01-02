"""Spec 036, #640: the resolved roles reach the state scripts through the gate, the watch, and
`shipmill status`, and a team-only person's item reads without error"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.item_status import parse_issues
from shipmill.domain.gate.status_report import On, OthersWait, TakenBy, Work, WorkKind
from shipmill.domain.reference import ItemRef
from shipmill.host.skills import skills_dir
from shipmill.ops.status_report import Issue, report
from shipmill.policy.agents import RolesConfig
from shipmill.policy.requires import running
from shipmill.policy.roles import resolve

from . import watch_out
from .prompt_text import headless_prompt, interactive_prompt, role_line
from .test_gate import DAY, ISSUES, NOW
from .test_gate import checkout as checkout  # the fixture
from .test_s169_status import NEEDED, shipmill
from .test_s169_status import Reads as StatusReads
from .test_s169_status import checkout as status_checkout
from .test_s169_status import host as status_host
from .test_status_picture import REPO as STATUS_REPO
from .test_status_picture import facts
from .test_triage_human import handoff, person, run_script
from .test_triage_state import first_page
from .tick_parts import decide
from .watch_lines import parse_findings

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

WATCH = skills_dir() / "github-ship-watch" / "scripts" / "watch_state.py"
TRIAGE = skills_dir() / "github-issue-triage" / "scripts" / "triage_state.py"
HOST = "amy"
TABLE = {"infra": ["ann", "bo"], "legal": ["@acme/legal"], "accounting": []}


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


class Logins:
    """The host's gh login, counting each read; unreadable raises as host_login does"""

    def __init__(self, unreadable: bool = False) -> None:
        self.reads = 0
        self.unreadable = unreadable

    def __call__(self) -> str:
        self.reads += 1
        if self.unreadable:
            raise ShipmillError("gh api user failed: HTTP 401")
        return HOST


# -- S-036-5: the gate ---------------------------------------------------------------------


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
    found = report(facts(issues=[Issue(7, "ASSIGN_DUE", "assign @ann (role:infra)")]))
    assert found.next.items == (Work(ItemRef(STATUS_REPO, 7), None, WorkKind.TRIAGE, TakenBy.GATE),)


def test_s036_13_status_reads_a_team_only_with_person_line(tmp_path: Path, ws: ModuleType) -> None:
    # triage_state.py's own line for a team-only role's item, read by the watch and by status
    waiting = person([handoff()], people=(), labels=("role:legal",))
    proc = run_script(
        tmp_path, first_page([waiting]), "--role", "maintainer=maria", "--role", "legal=@example-org/legal"
    )
    assert proc.returncode == 0, proc.stderr
    printed = "\n".join(entry for entry in proc.stdout.splitlines() if '"number"' in entry)
    (issue,) = parse_issues(printed + "\n")
    assert (issue.state, issue.assignees, issue.teams) == ("WITH_PERSON", (), ("@example-org/legal",))
    found = report(facts(issues=[issue]))
    assert found.waits_on_others.items == (
        OthersWait(ItemRef(STATUS_REPO, 7), issue.title, On.PERSON, "@example-org/legal"),
    )
    assert (found.waits_on_you.total, found.next.total, found.unplaced.total) == (0, 0, 0)
    (row,) = ws.intake("o/r", 0, printed, [], no_comments)
    assert row.detail == "WITH_PERSON #7 (@example-org/legal)"
