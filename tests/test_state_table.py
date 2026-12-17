"""Spec 127: triage_state.py's one state table, STATES: one row per state it reads, `--states`
to print it, the four fields of its row on each --json issue line, and a test per row that
builds the row's fact and reads its state"""

import dataclasses
import importlib.util
import inspect
import json
import os
import re
import subprocess
import sys
from collections.abc import Container, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import question_family
from shipmill.agent_marker import marked
from shipmill.model import Holder, Step
from tests import test_chain_integrity as chain_integrity
from tests import test_cycle_states as cycle_states
from tests import test_direction_ids_revisit as direction_ids
from tests import test_needs_decision as needs_decision
from tests import test_opportunity_closed as opportunity
from tests import test_parent_check as parent_check
from tests import test_parked_due as parked
from tests import test_relayed_answer as relayed
from tests import test_s160_unread_wired as unread
from tests import test_stale_handoff as stale_handoff
from tests import test_status_comment_readers as readers
from tests import test_triage_human as human
from tests import test_triage_off_milestone as off_milestone
from tests import test_triage_state as base
from tests import test_triage_upstream as upstream
from tests import test_vetoed as vetoed
from tests.test_ship_watch import BOT as WATCH_BOT
from tests.test_triage_patch import Forge, backlog

from . import threads, verdicts

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
SPEC = ROOT / "docs" / "specs" / "127-state-table.md"
COLUMNS = ("name", "tier", "place", "row", "holder", "step", "refined", "fact", "writer")
WRITERS = ("session", "person", "event", "clock")
ROWS = ("ISSUES", "VETOED", "AGENT_DRAFT", None)
TIERS = (3, 4, 6, None)
REFINED = frozenset({"BLOCKED", "TRIAGED", "WITH_PERSON"})  # the spec's only refined rows


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    spec = importlib.util.spec_from_file_location("triage_state_127", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


# -- S-127-1: the table ---------------------------------------------------------------------


def faults(rows: Sequence[Any], returned: Sequence[str], action: Container[str]) -> list[str]:
    """What is wrong with a table of rows for a script that returns the states ``returned`` and
    acts on ``action``: a state with no row, a row of no state, a holder or step outside
    Holder and Step, an action row with no tier, two rows of one tier at one place, a column
    out of its values"""
    found: list[str] = []
    names = [r.name for r in rows]
    found += [f"no row for {s}" for s in returned if s not in names]
    found += [f"a row for {n}, which the script never returns" for n in names if n not in returned]
    found += [f"two rows for {n}" for n in sorted({n for n in names if names.count(n) > 1})]
    places: dict[tuple[int, int], str] = {}
    for r in rows:
        if r.holder not in {h.value for h in Holder}:
            found.append(f"{r.name}'s holder {r.holder!r} is no Holder")
        if r.step is not None and r.step not in {s.value for s in Step}:
            found.append(f"{r.name}'s step {r.step!r} is no Step")
        if r.name in action and r.tier is None:
            found.append(f"{r.name} is an action state with no tier")
        if r.tier is not None and r.place is not None:
            other = places.setdefault((r.tier, r.place), r.name)
            if other != r.name:
                found.append(f"{other} and {r.name} share tier {r.tier}'s place {r.place}")
        if r.tier not in TIERS or r.row not in ROWS or r.writer not in WRITERS:
            found.append(f"{r.name} has a tier, row or writer outside its values")
        if not isinstance(r.refined, bool) or not isinstance(r.fact, str) or not r.fact:
            found.append(f"{r.name} has no refined flag or no fact")
    return found


def returned(ts: ModuleType) -> list[str]:
    """The states the script can return: main sorts every line it prints by ORDER.index, so a
    state outside ORDER fails the run; its help's state list and its action and in-flight sets
    are states it returns too"""
    source = Path(inspect.getfile(ts.main)).read_text(encoding="utf-8")  # the package's, since S-148-5
    epilog = source.split('"States: ', 1)[1].split("The module docstring", 1)[0]
    named = {w for w in re.findall(r"\b[A-Z][A-Z_]{2,}\b", epilog)}
    extra = (named | set(ts.ACTION) | set(ts.IN_FLIGHT)) - set(ts.ORDER)
    assert not extra, f"states the script returns that ORDER doesn't sort: {sorted(extra)}"
    return list(ts.ORDER)


def test_s127_1_every_state_the_script_returns_has_one_row_in_order(ts: ModuleType) -> None:
    assert [r.name for r in ts.STATES] == returned(ts)
    assert faults(ts.STATES, returned(ts), ts.ACTION) == []
    assert all(dataclasses.is_dataclass(r) for r in ts.STATES)
    assert all(tuple(f.name for f in dataclasses.fields(r)) == COLUMNS for r in ts.STATES)
    with pytest.raises(dataclasses.FrozenInstanceError):
        ts.STATES[0].tier = 1


def test_s127_1_the_rows_are_the_specs_table(ts: ModuleType) -> None:
    """Every row equals its line of spec 127's table, refined only on BLOCKED, TRIAGED and
    WITH_PERSON, as the spec says below it"""
    text = SPEC.read_text(encoding="utf-8")
    table = text.split("| State | Tier | Place | Row | Holder | Step | Fact | Writer |\n", 1)[1].split("\n\n", 1)[0]

    def value(cell: str) -> str | None:
        return None if cell == "none" else cell

    def number(cell: str) -> int | None:
        return None if cell == "none" else int(cell)

    expected = []
    for line in table.splitlines()[1:]:
        name, tier, place, row, holder, step, fact, writer = (c.strip() for c in line.strip("|").split(" | "))
        expected.append(
            (name, number(tier), number(place), value(row), holder, value(step), name in REFINED, fact, writer)
        )
    assert [dataclasses.astuple(r) for r in ts.STATES] == expected


@pytest.mark.parametrize(
    ("broken", "fault"),
    [
        (lambda rows: rows[1:], "no row for MARKER_MALFORMED"),
        (lambda rows: [*rows, dataclasses.replace(rows[0], name="GONE")], "a row for GONE"),
        (lambda rows: [dataclasses.replace(rows[0], holder="someone"), *rows[1:]], "holder 'someone' is no Holder"),
        (lambda rows: [dataclasses.replace(rows[0], step="review"), *rows[1:]], "step 'review' is no Step"),
        (lambda rows: [dataclasses.replace(rows[0], tier=None), *rows[1:]], "MARKER_MALFORMED is an action state"),
        (lambda rows: [dataclasses.replace(rows[0], place=5), *rows[1:]], "share tier 6's place 5"),
    ],
)
def test_s127_1_a_broken_table_is_refused(ts: ModuleType, broken: Any, fault: str) -> None:
    found = faults(broken(list(ts.STATES)), returned(ts), ts.ACTION)
    assert any(fault in f for f in found), found


# -- S-127-2: --states and the --json issue lines -------------------------------------------


def no_gh(tmp_path: Path) -> dict[str, str]:
    """An environment whose only gh logs its call to tmp_path/gh.log and fails"""
    fakes = tmp_path / "fakes"
    fakes.mkdir(exist_ok=True)
    gh = fakes / "gh"
    gh.write_text(f'#!/bin/sh\necho "$@" >> {tmp_path / "gh.log"}\nexit 1\n', encoding="utf-8")
    gh.chmod(0o700)
    return {"PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"])}


def states(tmp_path: Path, *flags: str) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, str(SCRIPT), "--states", *flags]
    return subprocess.run(cmd, capture_output=True, text=True, check=False, env=no_gh(tmp_path), cwd=tmp_path)


def test_s127_2_states_prints_every_row_with_no_repo_and_no_github_read(ts: ModuleType, tmp_path: Path) -> None:
    proc = states(tmp_path)
    assert proc.returncode == 0, proc.stderr
    header, *lines = proc.stdout.splitlines()
    assert header.split()[:2] == ["STATE", "TIER"]
    assert [line.split()[0] for line in lines] == [r.name for r in ts.STATES]
    assert all(line.endswith(" " + r.fact) for line, r in zip(lines, ts.STATES, strict=True))
    assert not (tmp_path / "gh.log").exists()


def test_s127_2_states_json_prints_one_object_per_row_with_every_column(ts: ModuleType, tmp_path: Path) -> None:
    proc = states(tmp_path, "--json")
    assert proc.returncode == 0, proc.stderr
    found = [json.loads(line) for line in proc.stdout.splitlines()]
    assert found == [dataclasses.asdict(r) for r in ts.STATES]
    assert all(sorted(f) == sorted(COLUMNS) for f in found)
    assert not (tmp_path / "gh.log").exists()


def test_s127_2_states_takes_no_repo_and_a_read_needs_one(tmp_path: Path) -> None:
    assert states(tmp_path, "o/r").returncode == 2
    cmd = [sys.executable, str(SCRIPT), "--json"]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env=no_gh(tmp_path), cwd=tmp_path)
    assert proc.returncode == 2
    assert "required" in proc.stderr
    assert not (tmp_path / "gh.log").exists()


def test_s127_2_each_json_issue_line_carries_its_states_row(ts: ModuleType, tmp_path: Path) -> None:
    forge = Forge(tmp_path, backlog())
    for run in (forge.run(), forge.run()):  # a full read, then a patched one from what it kept
        lines = [json.loads(line) for line in run.stdout.splitlines()]
        assert {r["state"] for r in lines} == {"BLOCKED", "NEEDS_PR", "NEW"}
        for line in lines:
            row = ts.STATE_ROWS[line["state"]]
            assert (line["tier"], line["place"], line["holder"], line["step"]) == (
                row.tier,
                row.place,
                row.holder,
                row.step,
            )
    kept = forge.stored()["triage"]
    assert all("tier" not in r for r in kept.values())  # the snapshot keeps the readings as they were


# -- S-127-12: a test per row, named with its state, that builds its fact and reads it -------

PER_ROW = "test_s127_12_state_"
AT = "2026-09-01T10:00:00Z"


def read_open(ts: ModuleType, item: dict[str, Any], bot: str | None = None, **kw: Any) -> tuple[str, str]:
    """An open issue as main reads it: the gate first, then classify_open"""
    found: tuple[str, str] = ts.gated(item, bot, False) or ts.classify_open(
        item, "Triage:", "postponed", kw.pop("states", {}), kw.pop("stable", None), kw.pop("repo", base.REPO), bot, **kw
    )
    return found


def test_s127_12_every_row_has_a_test_named_with_its_state(ts: ModuleType) -> None:
    named = {n.removeprefix(PER_ROW).upper() for n in globals() if n.startswith(PER_ROW)}
    assert [r.name for r in ts.STATES if r.name not in named] == []
    assert named <= set(ts.STATE_ROWS), named - set(ts.STATE_ROWS)


def test_s127_12_state_marker_malformed() -> None:
    # a marker line of shipmill's own that breaks the grammar (spec 160, S-160-14)
    broken = unread.agent(threads.waits_on("o/r#12", "x", repo="o/r").replace("item=#12", "item=#12 item=#13"), 32)
    assert unread.read(unread.triaged(broken)).state == "MARKER_MALFORMED"


def test_s127_12_state_unread() -> None:
    # a trusted person's text with no reading bound to it (spec 160, S-160-13)
    said = unread.comment("Cover the CLI too.", "amy", "OWNER", 31, 5)
    assert unread.read(unread.triaged(said)).state == "UNREAD"


def test_s127_12_state_suspect_close(ts: ModuleType) -> None:
    # closed as completed with no merged closer
    assert ts.classify_closed(base.hand_closed("bug"), "release-blocker")[0] == "SUSPECT_CLOSE"


def test_s127_12_state_verify_closed(ts: ModuleType) -> None:
    # a person's item closed, its ## Check not run
    item = human.closed_by_hand([human.said(human.VERIFIED, "2026-09-06T10:00:00Z")])
    assert ts.classify_closed(item, "release-blocker", "incident", human.BOT)[0] == "VERIFY_CLOSED"


def test_s127_12_state_done_not_closed(ts: ModuleType) -> None:
    # a merged pull request that fixes it, the issue still open
    pr = {"number": 8, "state": "MERGED", "title": "a change", "body": "Why.\n\nFixes #12"}
    item = base.issue((AT, verdicts.verdict("implement")))
    item["number"] = 12
    item["timelineItems"] = {"nodes": [{"willCloseTarget": True, "isCrossRepository": False, "source": pr}]}
    assert read_open(ts, item)[0] == "DONE_NOT_CLOSED"


def test_s127_12_state_decided(ts: ModuleType) -> None:
    # a trusted answer to its needs-decision question
    c = needs_decision.comment
    item = needs_decision.issue(c(verdicts.verdict("implement")), c(needs_decision.QUESTION), c("1"))
    assert read_open(ts, item)[0] == "DECIDED"


def test_s127_12_state_relay_refused(ts: ModuleType) -> None:
    # a relay its marker refuses (refused=, spec 160 section 2) with the label off
    c, bot = needs_decision.comment, WATCH_BOT
    refused = question_family.relay_pair("o/r", by="romamo", option=1, refused="format")
    relay = c(marked(f"{refused}\n\nRelayed by Claude Code."), bot, "NONE")
    item = needs_decision.issue(relayed.VERDICT, c(needs_decision.QUESTION, bot, "NONE"), relay, labels=())
    assert read_open(ts, item, bot)[0] == "RELAY_REFUSED"


def test_s127_12_state_vetoed(ts: ModuleType) -> None:
    # a trusted veto of a decision taken at notify
    item = vetoed.issue(vetoed.decided(), vetoed.comment(vetoed.VETO))
    assert read_open(ts, item, vetoed.BOT)[0] == "VETOED"


def test_s127_12_state_off_milestone(ts: ModuleType) -> None:
    # a build issue outside its feature's milestone
    assert read_open(ts, off_milestone.build(None, "1.5.0"))[0] == "OFF_MILESTONE"


def test_s127_12_state_verify_due(ts: ModuleType) -> None:
    # done reported on a person's item
    item = human.person([human.handoff(), human.said("done", "2026-09-06T10:00:00Z", **human.by("ana"))])
    assert read_open(ts, item, human.BOT, closes={})[0] == "VERIFY_DUE"


def test_s127_12_state_check_failed(ts: ModuleType) -> None:
    # a failed ## Check on a parent
    failed = human.said(f"{parent_check.FAILED}\nThe check returned no `colour`.", "2026-09-05T10:00:00Z")
    item = parent_check.parent(parent_check.both_closed(), [failed])
    assert read_open(ts, item, parent_check.BOT, closes={})[0] == "CHECK_FAILED"


def test_s127_12_state_assign_due(ts: ModuleType) -> None:
    # a role: item not assigned to its role's users
    roles = {"maintainer": (("a",), ()), "infra": (("a", "b"), ())}
    item = human.person(people=(), labels=("role:infra",))
    assert read_open(ts, item, human.BOT, closes={}, roles=roles)[0] == "ASSIGN_DUE"


def test_s127_12_state_handoff_due(ts: ModuleType) -> None:
    # a person's item whose waits closed, with no hand-off yet
    assert read_open(ts, human.person(), human.BOT, closes={})[0] == "HANDOFF_DUE"


def test_s127_12_state_stale_handoff(ts: ModuleType) -> None:
    # a person's item whose parent closed after the hand-off
    item = stale_handoff.under(human.person([human.handoff("2026-11-15T10:00:00Z")], labels=("human",)))
    assert read_open(ts, item, human.BOT, closes={})[0] == "STALE_HANDOFF"


def test_s127_12_state_no_assignee(ts: ModuleType) -> None:
    # a person's item with no assignee and no role
    assert read_open(ts, human.person(people=()), human.BOT, closes={})[0] == "NO_ASSIGNEE"


def build_issue(ts: ModuleType, wait: str) -> tuple[str, str]:
    item = base.issue((AT, verdicts.verdict("implement", ", a build issue of S-007")))
    closed = "2026-12-01T09:00:00Z" if wait == "CLOSED" else None  # after the verdict
    item["blockedBy"] = base.forward([human.node("o/r#3", wait, closed)])  # spec 160: the relation, no line
    return read_open(ts, item)


def test_s127_12_state_unblocked(ts: ModuleType) -> None:
    # an implement verdict whose every wait closed
    assert build_issue(ts, "CLOSED")[0] == "UNBLOCKED"


def test_s127_12_state_unfilled(ts: ModuleType) -> None:
    # no source since spec 160 (#2960): a Depends on line with a placeholder is prose, and a reading's
    # depends= names none; the row goes with DependsLines (spec 160 part 3)
    item = base.issue((AT, verdicts.verdict("implement", ", a build issue of S-007")), body="- Depends on: #{B1}\n")
    assert read_open(ts, item)[0] != "UNFILLED"


def test_s127_12_state_malformed_depends(ts: ModuleType) -> None:
    # no source since spec 160 (#2960): a Depends on line outside the strict shape is prose, and a
    # reading's refs are typed by the grammar; the row goes with DependsLines (spec 160 part 3)
    line = "Depends on: the classifier deployed and decision D4 on #32"
    item = chain_integrity.triaged(f"Build the reader.\n\n{line}\n")
    assert read_open(ts, item, repo=chain_integrity.REPO)[0] != "MALFORMED_DEPENDS"


def test_s127_12_state_hold_unlinked(ts: ModuleType) -> None:
    # an agent's hold comment that no link records
    held = readers.issue(
        readers.by_bot(verdicts.verdict("implement"), readers.day(1)),
        readers.by_bot(threads.waits_on("o/r#13", "it lands first", repo="o/r", signed=False), readers.day(2)),
    )
    found = read_open(ts, held, readers.BOT, states=readers.HOLDS, issues=frozenset(readers.HOLDS))
    assert found[0] == "HOLD_UNLINKED"


def test_s127_12_state_cycle(ts: ModuleType) -> None:
    # a cycle of the repo's open waits with no breaker
    three, five = cycle_states.issue(3, blocked_by=("o/r#5",)), cycle_states.issue(5, blocked_by=("o/r#3",))
    loops = ts.cycles([three, five], base.REPO, "Triage:", set(), None)
    assert read_open(ts, three, cycle=(loops[3], None))[0] == "CYCLE"


def test_s127_12_state_spec_refused(ts: ModuleType) -> None:
    # a feature verdict whose spec pull request closed unmerged
    item = base.issue(base.FEATURE, base.FEATURE_HOLD, ("2026-09-03T10:00:00Z", "The spec PR was closed: wrong layer"))
    assert read_open(ts, item, states=base.REFUSED_SPEC)[0] == "SPEC_REFUSED"


def test_s127_12_state_revisit(ts: ModuleType) -> None:
    # a postponed issue whose release changed
    item = base.issue((AT, verdicts.verdict("postponed")), labels=("postponed",))
    stable = ts.latest_stable([base.tag("v1.2.0", "2026-09-10T10:00:00Z")])
    assert read_open(ts, item, stable=stable)[0] == "REVISIT"


def test_s127_12_state_parked_due(ts: ModuleType) -> None:
    # triaged with nothing new for [agents] parked_days
    item = parked.triaged(parked.ago(7))
    found = read_open(ts, item)
    assert found[0] == "TRIAGED"
    assert ts.parked_due(item, found, "Triage:", 7, parked.NOW)[0] == "PARKED_DUE"


def test_s127_12_state_decline_recheck(ts: ModuleType) -> None:
    # a closed won't fix whose non-goal the direction no longer lists
    direction = ts.DirectionIds(direction_ids.Reader(direction_ids.direction_text()))
    closed = direction_ids.declined(11, direction_ids.said(direction_ids.wont_fix("N-4")))
    found = ts.declined_rows("o/r", "Triage:", direction_ids.BOT, direction, run=direction_ids.Search([closed]))
    assert [r["state"] for r in found] == ["DECLINE_RECHECK"]


def test_s127_12_state_opportunity_closed(ts: ModuleType) -> None:
    # a request grouped into an opportunity that closed
    item = opportunity.request(7, opportunity.grouped(8))
    into = ts.grouped_opportunity(item, "Triage:", None, base.REPO)
    found = read_open(ts, item)
    assert ts.opportunity_closed(found, into, {into: "CLOSED"}, frozenset({into}))[0] == "OPPORTUNITY_CLOSED"


def test_s127_12_state_new(ts: ModuleType) -> None:
    # an open issue with no triage verdict
    assert read_open(ts, base.issue(body="Depends on #48.\n"), states={("o", "r", 48): "OPEN"})[0] == "NEW"


def test_s127_12_state_needs_pr(ts: ModuleType) -> None:
    # an implement verdict with no linked pull request
    item = base.issue(
        ("2026-09-01T10:00:00Z", verdicts.verdict("clarify", ", which flag?")),
        ("2026-09-02T10:00:00Z", verdicts.verdict("implement")),
    )
    assert read_open(ts, item)[0] == "NEEDS_PR"


def test_s127_12_state_agent_draft(ts: ModuleType) -> None:
    # the App's own draft that closes it, nothing it waits on open
    assert read_open(ts, base.drafted(base.linked(20)), base.BOT)[0] == "AGENT_DRAFT"


def test_s127_12_state_in_progress(ts: ModuleType) -> None:
    # an open pull request that closes it
    item = base.issue()
    item["blockedBy"] = base.forward([human.node("o/r#3")])
    item["timelineItems"] = {"nodes": [{"willCloseTarget": True, "source": {"number": 8, "state": "OPEN"}}]}
    assert read_open(ts, item)[0] == "IN_PROGRESS"


def test_s127_12_state_agent_draft_held(ts: ModuleType) -> None:
    # the App's own draft that closes it, with a wait still open
    item = base.drafted(base.linked(20, labels=("needs-decision",)))
    assert read_open(ts, item, base.BOT)[0] == "AGENT_DRAFT_HELD"


def test_s127_12_state_with_person(ts: ModuleType) -> None:
    # a person's item handed off
    item = human.person([human.handoff("2020-01-01T00:00:00Z")])
    assert read_open(ts, item, human.BOT, closes={})[0] == "WITH_PERSON"


def test_s127_12_state_blocked(ts: ModuleType) -> None:
    # an open wait: a blocked-by relation on an open issue
    assert build_issue(ts, "OPEN")[0] == "BLOCKED"


def test_s127_12_state_triaged(ts: ModuleType) -> None:
    # a triage verdict with nothing pending
    item = base.issue(
        (AT, verdicts.verdict("implement")),
        ("2026-09-02T10:00:00Z", verdicts.verdict("clarify", ", the repro fails on main")),
    )
    assert read_open(ts, item)[0] == "TRIAGED"


def test_s127_12_state_postponed(ts: ModuleType) -> None:
    # a postponed verdict, decided again after the newest release
    item = base.issue(
        (AT, verdicts.verdict("postponed")),
        ("2026-09-20T10:00:00Z", verdicts.verdict("postponed", " again")),
        labels=("postponed",),
    )
    stable = ts.latest_stable([base.tag("v1.2.0", "2026-09-10T10:00:00Z")])
    assert read_open(ts, item, stable=stable)[0] == "POSTPONED"


def test_s127_12_state_upstream_unowned(ts: ModuleType) -> None:
    # an upstream report nobody linked or took
    item = base.upstream_report()
    assert ts.owned_upstream(ts.gated(item, base.BOT, False), item, base.REPO, None, base.BOT)[0] == "UPSTREAM_UNOWNED"


def test_s127_12_state_upstream(ts: ModuleType) -> None:
    # an upstream report, read before any other state
    assert read_open(ts, upstream.report(), upstream.BOT)[0] == "UPSTREAM"


def test_s127_12_state_needs_decision(ts: ModuleType) -> None:
    # the needs-decision label
    c = needs_decision.comment
    item = needs_decision.issue(c(verdicts.verdict("implement")), c(needs_decision.QUESTION))
    assert read_open(ts, item)[0] == "NEEDS_DECISION"


def test_s127_12_state_untrusted(ts: ModuleType) -> None:
    # an issue opened by an author D-16 doesn't trust, with --trusted-only
    item = needs_decision.issue(labels=(), by="eve", association="NONE")
    assert ts.gated(item, None, True)[0] == "UNTRUSTED"
