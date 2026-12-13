"""Spec 094: `shipmill queue`, one record per open item from one read of the repo's facts, by
the same code as `status --item --json`, with finer holders, a schema version, and a fleet
form over this host's gate jobs read one at a time"""

import json
import os
import plistlib
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill.agents import Login, Team
from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.item_records import items
from shipmill.launchd import label
from shipmill.model import Condition, Holder, Item, ItemRef, Who, own_holder
from shipmill.model import Holder as SummaryHolder
from shipmill.state import triage
from shipmill.status import Facts, Issue, Pull, Row, parse_issues
from shipmill.status_summary import split
from tests import items as bodies
from tests import verdicts
from tests.test_status_item import NONE
from tests.test_status_picture import REPO, facts, host, repo_with_release
from tests.test_status_summary import SummaryFake, configured
from tests.test_triage_off_milestone import FAKE_GH
from tests.test_triage_off_milestone import SCRIPT as TRIAGE_STATE
from tests.test_triage_state import first_page, open_issue
from tests.triage_out import answer_triage_out

OTHER = "other/lib"
TS = triage  # triage_state.py's logic, whose held_by computes S-094-4 (#2485)


def records(found: Facts) -> dict[int, Item]:
    return items(found, lambda _: NONE, None)


class LinkedFake(SummaryFake):
    """SummaryFake's picture, plus an open issue #2 whose pull request is #9"""

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[1].endswith("triage_state.py"):
            self.seen.append(cmd)
            lines = [
                {"number": 2, "state": "IN_PROGRESS", "title": "t", "note": "#9:open", "verdict": None},
                {"number": 4, "state": "TRIAGED", "title": "t", "note": "", "verdict": "opportunity", "proposal": True},
            ]
            return subprocess.CompletedProcess(cmd, 0, "".join(json.dumps(line) + "\n" for line in lines), "")
        if cmd[:3] == ["gh", "api", "repos/acme/web/issues/2"]:
            self.seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "open\n", "")
        return super().__call__(cmd)


def test_s094_2_own_conditions_or_the_item_it_counts_with_give_why_and_clears() -> None:
    found = facts(
        issues=[Issue(2, "IN_PROGRESS", note="#9:open"), Issue(3, "NEEDS_DECISION")],
        pulls=[Pull(9, False, "DIRTY", "main")],
    )
    got = records(found)
    assert got[9].via is None and got[9].holder is Holder.AGENT
    assert (got[9].why, got[9].clears) == ("conflicts with main", "a session rebases it")
    assert got[2].via == 9 and got[2].holder is Holder.AGENT
    assert (got[2].why, got[2].clears) == (got[9].why, got[9].clears)
    assert got[3].via is None and got[3].why == "waits on the answer to its needs-decision question"


def test_s094_3_waits_on_names_the_open_targets() -> None:
    note = f"waits on {REPO}#11:open, {REPO}#12:closed, {OTHER}#2:open, {OTHER}#3:merged"
    found = facts(
        issues=[
            Issue(3, "BLOCKED", note=note),
            Issue(11, "NEEDS_PR"),
            Issue(2, "IN_PROGRESS", note="#9:open #10:merged"),
        ]
    )
    got = records(found)
    assert got[3].facts.waits_on == (ItemRef(REPO, 11), ItemRef(OTHER, 2))
    assert got[2].facts.waits_on == (ItemRef(REPO, 9),)
    assert got[11].facts.waits_on == ()


@pytest.mark.parametrize(
    ("issue", "holder"),
    [
        (Issue(5, "WITH_PERSON", assignees=("amy",)), Holder.PEOPLE),
        (Issue(5, "TRIAGED", verdict="clarify"), Holder.PEOPLE),
        (Issue(5, "BLOCKED", note=f"waits on {OTHER}#2:open"), Holder.ELSEWHERE),
        (Issue(5, "UPSTREAM"), Holder.ELSEWHERE),
        (Issue(5, "TRIAGED", verdict="upstream"), Holder.ELSEWHERE),
        (Issue(5, "BLOCKED", note="labelled blocked"), Holder.ELSEWHERE),
        (Issue(5, "POSTPONED"), Holder.POSTPONED),
        (Issue(5, "TRIAGED", verdict="postponed"), Holder.POSTPONED),
        (Issue(5, "BLOCKED", note=f"children 0/1 closed waits on {REPO}#6:open"), Holder.POSTPONED),
        (Issue(5, "BLOCKED", note=f"children 0/1 closed waits on {OTHER}#6:open"), Holder.POSTPONED),
        (Issue(5, "BLOCKED", note="veto window of #8 until 2026-11-26T10:00:00Z"), Holder.NOBODY),
    ],
)
def test_s094_4_each_condition_has_its_finer_holder(issue: Issue, holder: Holder) -> None:
    assert records(facts(issues=[issue]))[5].holder is holder


MAINTAINER = (Login("octocat"), Team.parse("@acme/core"))


@pytest.mark.parametrize(
    ("assignees", "teams", "holder"),
    [
        (("octocat",), (), Holder.MAINTAINER),
        (("amy", "OctoCat"), (), Holder.MAINTAINER),  # theirs too, logins compared case-blind
        ((), ("@ACME/core",), Holder.MAINTAINER),
        (("amy",), (), Holder.PEOPLE),
        (("amy",), ("@acme/legal",), Holder.PEOPLE),
    ],
)
def test_s094_4_an_item_assigned_to_the_maintainer_waits_on_them(
    assignees: tuple[str, ...], teams: tuple[str, ...], holder: Holder
) -> None:
    # #2485: triage_state.py reads S-094-4 into the line's holder; held_by is its rule
    line = {"state": "WITH_PERSON", "assignees": list(assignees), "teams": list(teams)}
    read = TS.held_by(line, {"maintainer": (("octocat",), ("@acme/core",))})
    issue = Issue(5, "WITH_PERSON", assignees=assignees, teams=teams, holder=Holder(read))
    got = records(facts(issues=[issue], maintainer=MAINTAINER))[5]
    assert got.holder is holder
    assert got.why.startswith("assigned to you: ") is (holder is Holder.MAINTAINER)
    assert [c.who for c in got.conditions] == [Who.MAINTAINER if holder is Holder.MAINTAINER else Who.PERSON]


class PersonFake(SummaryFake):
    """SummaryFake's picture, plus a person's item #2 assigned to the host's login, the
    maintainer with no [agents.roles], and #3 assigned to someone else"""

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[1].endswith("triage_state.py"):
            self.seen.append(cmd)
            lines = [
                {"number": 2, "state": "WITH_PERSON", "note": "with @octocat", "assignees": ["octocat"]},
                {"number": 3, "state": "WITH_PERSON", "note": "with @amy", "assignees": ["amy"]},
            ]
            # #2485: each line's holder as the script reads it from the --role flags status passes
            given = [cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--role"]
            roles = TS.parse_roles(given) if given else None
            lines = [{**line, "holder": TS.held_by(line, roles)} for line in lines]
            return subprocess.CompletedProcess(cmd, 0, "".join(json.dumps(line) + "\n" for line in lines), "")
        if cmd[:2] == ["gh", "api"] and cmd[2] in ("repos/acme/web/issues/2", "repos/acme/web/issues/3"):
            self.seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "open\n", "")
        return super().__call__(cmd)


# proves: S-094-8, S-094-13
def test_s094_4_summary_and_item_put_the_maintainers_item_on_waits_on_you(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    main(["--repo", str(root), "status", "--item", "2", "--json"], state=PersonFake(), login=host)
    item = json.loads(capsys.readouterr().out)
    assert (
        item["holder"] == "maintainer" and "via" not in item and "why" not in item and "clears" not in item
    )  # S-141-11
    main(["--repo", str(root), "status", "--item", "3", "--json"], state=PersonFake(), login=host)
    assert json.loads(capsys.readouterr().out)["holder"] == "people"
    main(["--repo", str(root), "status", "--summary", "--json"], state=PersonFake(), login=host)
    summary = json.loads(capsys.readouterr().out)
    assert 2 in summary["split"]["maintainer"]["issues"] and 3 in summary["split"]["nobody"]["issues"]


def test_s094_4_a_wait_on_an_item_of_this_repo_is_nobody_and_counts_with_it() -> None:
    found = facts(issues=[Issue(5, "BLOCKED", note=f"waits on {REPO}#6:open"), Issue(6, "POSTPONED")])
    got = records(found)
    assert next(c for c in got[5].conditions).holder is Holder.NOBODY
    assert got[5].holder is Holder.POSTPONED and got[5].via == 6


@pytest.mark.parametrize(
    ("holders", "first"),
    [
        ((Holder.NOBODY, Holder.POSTPONED, Holder.ELSEWHERE, Holder.PEOPLE), Holder.PEOPLE),
        ((Holder.NOBODY, Holder.POSTPONED, Holder.ELSEWHERE), Holder.ELSEWHERE),
        ((Holder.NOBODY, Holder.POSTPONED), Holder.POSTPONED),
        ((Holder.POSTPONED, Holder.AGENT), Holder.AGENT),
    ],
)
def test_s094_5_the_first_holder_in_order(holders: tuple[Holder, ...], first: Holder) -> None:
    assert own_holder([Condition(str(i), Who.EVENT, "c", where=h) for i, h in enumerate(holders)]) is first


def test_s094_5_a_parent_moving_through_its_children_counts_by_its_own_conditions() -> None:
    parent = Issue(5, "BLOCKED", note=f"children 0/1 closed waits on {REPO}#6:open")
    got = records(facts(Row("ISSUES", REPO, "NEEDS_PR #6", True), issues=[parent, Issue(6, "NEEDS_PR")]))
    assert got[6].holder is Holder.AGENT
    assert got[5].holder is Holder.POSTPONED and got[5].via is None


def test_s094_6_opportunities_and_plans_are_marked_to_accept() -> None:
    issues = [
        Issue(1, "TRIAGED", verdict="opportunity", proposal=True),
        Issue(2, "TRIAGED", verdict="plan"),
        Issue(3, "TRIAGED", verdict="feature"),
        Issue(4, "NEEDS_DECISION"),
    ]
    got = records(facts(issues=issues))
    assert [(got[n].accept, got[n].holder) for n in (1, 2)] == [
        ("opportunity", Holder.MAINTAINER),
        ("plan", Holder.MAINTAINER),
    ]
    assert got[3].accept is None and got[4].accept is None


# proves: S-094-9
def test_s094_8_item_json_carries_its_record(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    for number in (2, 4, 9):
        main(["--repo", str(root), "status", "--item", str(number), "--json"], state=LinkedFake(), login=host)
        item = json.loads(capsys.readouterr().out)
        assert next(iter(item)) == "schema" and item["schema"] == 2  # S-094-9, S-141-11
        assert "via" not in item and "why" not in item and "clears" not in item  # S-141-11


class RetryFake(LinkedFake):
    """LinkedFake's picture with a GATE_RETRY row naming #9 alone, which watch_state.py --item
    keeps only for #9, as its item_row does"""

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        answer_triage_out(self, cmd)
        if cmd[1].endswith("watch_state.py") and "--host" not in cmd:
            proc = super().__call__(cmd)
            retry = {
                "state": "GATE_RETRY",
                "subject": "PRS_OPEN #9",
                "detail": "after 2026-11-25T12:15:00+00:00",
                "agent": False,
            }
            rows = [json.loads(line) for line in proc.stdout.splitlines()] + [retry]
            if "--item" in cmd:
                shown = cmd[cmd.index("--item") + 1]
                rows = [
                    r
                    for r in rows
                    if r["state"] == "SHIPMILL_VERSION" or f"#{shown}" in f"{r['subject']} {r['detail']}"
                ]
            return subprocess.CompletedProcess(cmd, 0, "".join(json.dumps(r) + "\n" for r in rows), "")
        return super().__call__(cmd)


def test_s094_8_item_json_reads_the_rows_of_the_items_it_counts_with(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    fake = RetryFake()
    main(["--repo", str(root), "status", "--item", "2", "--json"], state=fake, login=host)
    item = json.loads(capsys.readouterr().out)
    assert (
        item["holder"] == "attention" and "via" not in item and "why" not in item and "clears" not in item
    )  # S-141-11
    # without --json, --item keeps reading only the rows that can name it (#1469)
    main(["--repo", str(root), "status", "--item", "2"], state=(text := RetryFake()), login=host)
    capsys.readouterr()
    assert any("--item" in c for c in text.seen if c[1].endswith("watch_state.py"))
    assert not any("--item" in c for c in fake.seen if c[1].endswith("watch_state.py"))


def gate_job(home: Path, repo: str, checkout: Path) -> None:
    """A gate job's plist as shipmill launchd writes it"""
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    args = ["/u/bin/uvx", "--from", "shipmill@latest", "shipmill", "--repo", str(checkout), "gate", repo]
    job = {"Label": label(repo), "ProgramArguments": args, "WorkingDirectory": str(checkout), "StartInterval": 1800}
    (agents / f"{label(repo)}.plist").write_bytes(plistlib.dumps(job))


class LimitedFake(SummaryFake):
    """SummaryFake's picture, whose reads of one repo GitHub refuses for its rate limit"""

    def __init__(self, limited: str) -> None:
        super().__init__()
        self.limited = limited

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "gh" and self.limited in cmd:
            self.seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 1, "", "GraphQL: API rate limit already exceeded for user ID 1.\n")
        return super().__call__(cmd)


class StateLimitedFake(SummaryFake):
    """SummaryFake's picture, whose watch_state.py run for one repo fails on GitHub's rate limit"""

    def __init__(self, limited: str) -> None:
        super().__init__()
        self.limited = limited

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        answer_triage_out(self, cmd)
        if cmd[1].endswith("watch_state.py") and self.limited in cmd:
            self.seen.append(cmd)
            said = f"error: gh repo view {self.limited}: GraphQL: API rate limit already exceeded for user ID 1.\n"
            return subprocess.CompletedProcess(cmd, 2, "", said)
        return super().__call__(cmd)


def test_s094_13_the_summary_keeps_its_four_lines_and_folds_the_finer_holders() -> None:
    issues = [Issue(1, "WITH_PERSON", assignees=("amy",)), Issue(2, "UPSTREAM"), Issue(3, "POSTPONED")]
    found = facts(issues=issues)
    assert {records(found)[n].holder for n in (1, 2, 3)} == {Holder.PEOPLE, Holder.ELSEWHERE, Holder.POSTPONED}
    assert split(found, lambda _: NONE, None).issues == {SummaryHolder.NOBODY: (1, 2, 3)}


def test_s094_13_the_summary_counts_the_maintainers_assigned_item_as_waiting_on_you() -> None:
    issues = [
        Issue(1, "WITH_PERSON", assignees=("octocat",), holder=Holder.MAINTAINER),  # as triage_state.py reads it
        Issue(2, "WITH_PERSON", assignees=("amy",), holder=Holder.PEOPLE),
    ]
    found = facts(issues=issues, maintainer=MAINTAINER)
    assert split(found, lambda _: NONE, None).issues == {SummaryHolder.MAINTAINER: (1,), SummaryHolder.NOBODY: (2,)}


class ChainFake(SummaryFake):
    """SummaryFake's picture, whose triage_state.py gives each repo the lines in lines; acme/web's
    #4 has #5 waiting on it, #6 on #5, and its umbrella #7"""

    def __init__(self, lines: dict[str, list[dict[str, object]]] | None = None) -> None:
        super().__init__()
        self.lines = lines if lines is not None else {REPO: WEB}

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[1].endswith("triage_state.py") and cmd[2] in self.lines:
            self.seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "".join(json.dumps(r) + "\n" for r in self.lines[cmd[2]]), "")
        return super().__call__(cmd)


WEB: list[dict[str, object]] = [
    {"number": 4, "state": "TRIAGED", "title": "t", "note": "", "verdict": "opportunity", "parent": f"{REPO}#7"},
    {"number": 5, "state": "BLOCKED", "title": "t", "note": f"waits on {REPO}#4:open"},
    {"number": 6, "state": "BLOCKED", "title": "t", "note": f"waits on {REPO}#5:open, {OTHER}#2:open"},
    {"number": 7, "state": "BLOCKED", "title": "t", "note": f"children 0/1 closed waits on {REPO}#4:open(child)"},
]


def test_s094_14_blocks_and_parent_come_from_the_facts() -> None:
    found = facts(
        issues=[
            Issue(4, "NEEDS_PR", parent=ItemRef(OTHER, 7)),
            Issue(5, "BLOCKED", note=f"waits on {REPO}#4:open"),
            Issue(6, "BLOCKED", note=f"waits on {REPO}#5:open, {REPO}#4:closed"),
            Issue(8, "NEEDS_PR"),
        ]
    )
    got = records(found)
    assert [(str(w.ref), w.waits_on) for w in got[4].blocks] == [
        (f"{REPO}#5", (ItemRef(REPO, 4),)),  # nearest first, as --item's walk lists them
        (f"{REPO}#6", (ItemRef(REPO, 5),)),  # a closed hold holds nothing
    ]
    assert got[4].facts.parent == ItemRef(OTHER, 7) and got[5].facts.parent is None
    assert got[8].blocks == () and got[6].blocks == ()
    assert got[4].record()["blocks"] == [
        {"ref": f"{REPO}#5", "bucket": "parked", "waits_on": [f"{REPO}#4"], "title": None},
        {"ref": f"{REPO}#6", "bucket": "parked", "waits_on": [f"{REPO}#5"], "title": None},
    ]


def test_s094_14_triage_states_parent_is_strict() -> None:
    line = {"number": 4, "state": "NEW", "title": "t", "note": "", "parent": "acme/web#7"}
    assert parse_issues(json.dumps(line))[0].parent == ItemRef("acme/web", 7)
    assert parse_issues(json.dumps({k: v for k, v in line.items() if k != "parent"}))[0].parent is None
    for bad in ("#7", "acme/web", 7, "acme/web#0"):
        with pytest.raises(ReleaseError, match="parent"):
            parse_issues(json.dumps(line | {"parent": bad}))


@pytest.mark.parametrize(("state", "shown"), [("OPEN", "Acme/Home#3"), ("CLOSED", None)])
def test_s094_14_triage_state_prints_an_open_parent(tmp_path: Path, state: str, shown: str | None) -> None:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    gh = fakes / "gh"
    gh.write_text(FAKE_GH.format(python=sys.executable), encoding="utf-8")
    gh.chmod(0o700)
    item = open_issue(7, [])
    item["parent"] = {"number": 3, "state": state, "repository": {"nameWithOwner": "Acme/Home"}, "milestone": None}
    data = tmp_path / "gh.json"
    data.write_text(json.dumps({"data": {"repository": first_page([item])}}), encoding="utf-8")
    env = {
        "XDG_STATE_HOME": os.environ["XDG_STATE_HOME"],
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "FAKE_GH_DATA": str(data),
    }
    # a checkout without docs/product.md: spec 111's reads stay off
    proc = subprocess.run(
        [sys.executable, str(TRIAGE_STATE), "o/r", "--json"],
        capture_output=True,
        text=True,
        check=False,
        env=env,
        cwd=tmp_path,
    )
    line = json.loads(proc.stdout.splitlines()[0])
    assert line["number"] == 7, proc.stderr
    assert line.get("parent") == shown


def test_s094_16_item_json_carries_its_parent_and_blocks(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    main(["--repo", str(root), "status", "--item", "4", "--json"], state=ChainFake(), login=host)
    item = json.loads(capsys.readouterr().out)
    assert item["schema"] == 2 and item["parent"] == f"{REPO}#7" and len(item["blocks"]) == 3


# #1643: #1 an opportunity issue (labelled opportunity), #2 a request handed to intake that no
# opportunity names yet, #3 a request #1's body names, #5 a plan issue (labelled goal-plan)
INTAKE = "triaged as opportunity: waits for product intake to group it"
GROUPED = "triaged as opportunity: grouped into #1, which waits on the maintainer's answer"


# proves: S-094-6
def test_s094_6_a_request_waits_on_intake_or_its_opportunity_not_on_the_maintainer() -> None:
    issues = [
        Issue(1, "TRIAGED", verdict="opportunity", proposal=True),
        Issue(2, "TRIAGED", verdict="opportunity"),
        Issue(3, "TRIAGED", verdict="opportunity", grouped=(1,)),
        Issue(5, "TRIAGED", verdict="plan", proposal=True),
    ]
    got = records(facts(issues=issues))
    assert [(got[n].accept, got[n].holder) for n in (1, 5)] == [
        ("opportunity", Holder.MAINTAINER),
        ("plan", Holder.MAINTAINER),
    ]
    assert (got[2].accept, got[2].holder, got[2].via, got[2].facts.waits_on) == (None, Holder.AGENT, None, ())
    assert (got[2].why, got[2].clears) == (INTAKE, "a product intake pass groups it")
    assert (got[3].accept, got[3].holder, got[3].via) == (None, Holder.NOBODY, None)  # counted once, through #1
    assert got[3].facts.waits_on == (ItemRef(REPO, 1),) and got[3].why == GROUPED
    assert got[3].clears.startswith("#1 accepted or declined; ")
    assert split(facts(issues=issues), lambda _: NONE, None).issues[SummaryHolder.MAINTAINER] == (1, 5)


class IntakeFake(SummaryFake):
    """SummaryFake's picture with #4 an opportunity issue, #2 a request no opportunity names,
    and #3 one #4 names"""

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[1].endswith("triage_state.py"):
            self.seen.append(cmd)
            triaged = {"state": "TRIAGED", "title": "t", "note": "", "verdict": "opportunity"}
            lines = [
                {"number": 2, **triaged},
                {"number": 3, **triaged, "grouped": [4]},
                {"number": 4, **triaged, "proposal": True},
            ]
            return subprocess.CompletedProcess(cmd, 0, "".join(json.dumps(line) + "\n" for line in lines), "")
        if cmd[:2] == ["gh", "api"] and cmd[2] in ("repos/acme/web/issues/2", "repos/acme/web/issues/3"):
            self.seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "open\n", "")
        return super().__call__(cmd)


# proves: S-094-6, S-094-8, S-094-13
def test_s094_6_item_and_summary_agree_on_a_request_handed_to_intake(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    found = {}
    for number in (2, 3, 4):
        main(["--repo", str(root), "status", "--item", str(number), "--json"], state=IntakeFake(), login=host)
        found[number] = json.loads(capsys.readouterr().out)
    assert [found[n]["holder"] for n in (2, 3, 4)] == ["agent", "nobody", "maintainer"]
    assert [found[n]["accept"] for n in (2, 3, 4)] == [None, None, "opportunity"]
    assert found[3]["waits_on"] == [f"{REPO}#4"] and "via" not in found[3]  # S-141-11
    main(["--repo", str(root), "status", "--summary", "--json"], state=IntakeFake(), login=host)
    summary = json.loads(capsys.readouterr().out)
    assert summary["split"]["maintainer"]["issues"] == [4]
    assert 2 in summary["split"]["agent"]["issues"] and 3 in summary["split"]["nobody"]["issues"]


def test_s094_6_a_proposal_or_grouped_triage_state_doesnt_write_is_refused() -> None:
    line: dict[str, object] = {"number": 4, "state": "TRIAGED", "title": "t", "note": "", "verdict": "opportunity"}
    assert parse_issues(json.dumps(line | {"proposal": True}))[0].proposal is True
    assert parse_issues(json.dumps(line | {"grouped": [7, 9]}))[0].grouped == (7, 9)
    assert parse_issues(json.dumps(line | {"verdict": "plan", "proposal": True}))[0].proposal is True
    plain = parse_issues(json.dumps(line))[0]
    assert (plain.proposal, plain.grouped) == (False, ())
    malformed: tuple[dict[str, object], ...] = (
        {"proposal": False},
        {"proposal": "yes"},
        {"verdict": "feature", "proposal": True},
        {"grouped": []},
        {"grouped": [0]},
        {"grouped": ["#7"]},
        {"grouped": [True]},
        {"grouped": 7},
        {"verdict": "plan", "grouped": [7]},
        {"proposal": True, "grouped": [7]},
    )
    for bad in malformed:
        with pytest.raises(ReleaseError, match="proposal|grouped"):
            parse_issues(json.dumps(line | bad))


# proves: S-094-6
def test_s094_6_triage_state_marks_proposals_and_the_requests_an_opportunity_names(tmp_path: Path) -> None:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    gh = fakes / "gh"
    gh.write_text(FAKE_GH.format(python=sys.executable), encoding="utf-8")
    gh.chmod(0o700)
    said = [{"body": verdicts.verdict("opportunity", ". A new capability."), "createdAt": "2026-11-01T10:00:00Z"}]
    opportunity = open_issue(10, said, labels=("opportunity",))
    # only the item pair's evidence groups, as intake_state.py reads members (spec 160): #15 in Problem
    # and Notes doesn't, nor does another repo's or the opportunity itself
    opportunity["body"] = bodies.body(
        "## Problem\n\nUnlike #15.\n\n## Evidence\n\n- #11\n- O/R#12\n- https://github.com/o/r/issues/13\n"
        "- other/x#14\n- #10\n\n## Notes\n\nRelated: #15",
        evidence=["#11", "O/R#12", "#13", "other/x#14", "#10"],
    )
    opportunity["createdAt"] = "2026-11-01T09:00:00Z"  # as the read asks: the body's facts hold its item pair
    plan = open_issue(
        16, [{"body": verdicts.verdict("plan", "."), "createdAt": "2026-11-01T10:00:00Z"}], labels=("goal-plan",)
    )
    requests = [open_issue(n, said) for n in (11, 12, 13, 14, 15)]
    data = tmp_path / "gh.json"
    data.write_text(json.dumps({"data": {"repository": first_page([opportunity, plan, *requests])}}), encoding="utf-8")
    env = {
        "XDG_STATE_HOME": os.environ["XDG_STATE_HOME"],
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "FAKE_GH_DATA": str(data),
    }
    # a checkout without docs/product.md: spec 111's reads stay off
    proc = subprocess.run(
        [sys.executable, str(TRIAGE_STATE), "o/r", "--json"],
        capture_output=True,
        text=True,
        check=False,
        env=env,
        cwd=tmp_path,
    )
    lines = {r["number"]: r for r in map(json.loads, proc.stdout.splitlines()) if r.get("state") == "TRIAGED"}
    assert sorted(lines) == [10, 11, 12, 13, 14, 15, 16], proc.stderr
    assert lines[10].get("proposal") is True and "grouped" not in lines[10]  # never grouped into itself
    assert lines[16].get("proposal") is True and lines[16]["verdict"] == "plan"
    assert [lines[n].get("grouped") for n in (11, 12, 13)] == [[10], [10], [10]]
    assert "grouped" not in lines[14] and "grouped" not in lines[15]  # another repo's #14 is not o/r#14
    assert not any("proposal" in lines[n] for n in (11, 12, 13, 14, 15))
