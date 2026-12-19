"""Spec 094's rules that outlive `shipmill queue`'s records (dropped in #3048, see D-205): what an
issue waits on (item_records.waits_on, which the gate's walk reads), triage_state.py's holder of
an item assigned to the maintainer, the first holder in order, which verdicts are the
maintainer's to accept (item_status.accepts), and triage_state.py's parent, proposal and grouped
fields"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill.errors import ReleaseError
from shipmill.item_records import waits_on
from shipmill.item_status import accepts
from shipmill.model import Condition, Holder, ItemRef, Who, own_holder
from shipmill.state import triage
from shipmill.status import Issue, parse_issues
from tests import items as bodies
from tests import verdicts
from tests.test_status_picture import REPO, facts
from tests.test_triage_off_milestone import FAKE_GH
from tests.test_triage_off_milestone import SCRIPT as TRIAGE_STATE
from tests.test_triage_state import first_page, open_issue

OTHER = "other/lib"
TS = triage  # triage_state.py's logic, whose held_by computes S-094-4 (#2485)


def test_s094_3_waits_on_names_the_open_targets() -> None:
    note = f"waits on {REPO}#11:open, {REPO}#12:closed, {OTHER}#2:open, {OTHER}#3:merged"
    found = facts(
        issues=[
            Issue(3, "BLOCKED", note=note),
            Issue(11, "NEEDS_PR"),
            Issue(2, "IN_PROGRESS", note="#9:open #10:merged"),
        ]
    )
    got = {i.number: waits_on(REPO, i) for i in found.issues}
    assert got[3] == (ItemRef(REPO, 11), ItemRef(OTHER, 2))
    assert got[2] == (ItemRef(REPO, 9),)
    assert got[11] == ()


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
    assert Holder(read) is holder
    assert TS.held_by(line, None) == "people"  # no --role flags: no maintainer is resolved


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


def test_s094_6_opportunities_and_plans_are_marked_to_accept() -> None:
    issues = [
        Issue(1, "TRIAGED", verdict="opportunity", proposal=True),
        Issue(2, "TRIAGED", verdict="plan"),
        Issue(3, "TRIAGED", verdict="feature"),
        Issue(4, "NEEDS_DECISION"),
    ]
    found = facts(issues=issues)
    assert [accepts(found, i) for i in issues] == ["opportunity", "plan", None, None]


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
        "XDG_STATE_HOME": str(tmp_path / "host-state"),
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


# proves: S-094-6
def test_s094_6_a_request_waits_on_its_opportunity_and_accepts_nothing() -> None:
    issues = [
        Issue(1, "TRIAGED", verdict="opportunity", proposal=True),
        Issue(2, "TRIAGED", verdict="opportunity"),
        Issue(3, "TRIAGED", verdict="opportunity", grouped=(1,)),
        Issue(5, "TRIAGED", verdict="plan", proposal=True),
    ]
    found = facts(issues=issues)
    assert [accepts(found, i) for i in issues] == ["opportunity", None, None, "plan"]  # a request accepts nothing
    assert waits_on(REPO, issues[1]) == ()  # no opportunity names it yet: product intake groups it
    assert waits_on(REPO, issues[2]) == (ItemRef(REPO, 1),)  # it waits on the opportunity it is grouped into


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
        "XDG_STATE_HOME": str(tmp_path / "host-state"),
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
