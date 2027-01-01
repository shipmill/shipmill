"""Spec 127: triage_state.py's one state table, STATES: one row per state it reads, `--states`
to print it, the four fields of its row on each --json issue line, and a test per row that
builds the row's fact and reads its state"""

import dataclasses
import json
import subprocess
from collections.abc import Callable, Container, Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.items import closed_rules, item_rules, triage_rows, triage_text
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.step import Step
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import marked
from shipmill.forge import gh_call as forge_gh_call
from tests import test_4027_issue_origin as origins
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

from . import threads, triage_rules, verdicts
from .given import some
from .in_process import GhFailed, gh_answering, triage_run
from .moved_commands import Ran, help_of, ran

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
SPEC = ROOT / "docs" / "specs" / "127-state-table.md"
COLUMNS = ("name", "tier", "place", "row", "holder", "step", "refined", "fact", "writer")
WRITERS = ("session", "person", "event", "clock")
ROWS = ("ISSUES", "VETOED", "AGENT_DRAFT", None)
TIERS = (3, 4, 6, None)
REFINED = frozenset({"BLOCKED", "TRIAGED", "WITH_PERSON"})  # the spec's only refined rows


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


def returned() -> list[str]:
    """The states the command can return: it sorts every row by ORDER.index, so a state outside ORDER
    fails the run; its help's state list and its action and in-flight sets are states it returns too"""
    listed = help_of("state", "triage").split("they are handed: ", 1)[1].split(";", 1)[0]
    extra = (set(listed.split()) | set(triage_rows.ACTION) | set(triage_rows.IN_FLIGHT)) - set(triage_rows.ORDER)
    assert not extra, f"states the script returns that ORDER doesn't sort: {sorted(extra)}"
    return list(triage_rows.ORDER)


def test_s127_1_every_state_the_script_returns_has_one_row_in_order() -> None:
    assert [r.name for r in item_rules.STATES] == returned()
    assert faults(item_rules.STATES, returned(), triage_rows.ACTION) == []
    assert all(dataclasses.is_dataclass(r) for r in item_rules.STATES)
    assert all(tuple(f.name for f in dataclasses.fields(r)) == COLUMNS for r in item_rules.STATES)
    with pytest.raises(dataclasses.FrozenInstanceError):
        item_rules.STATES[0].tier = 1  # type: ignore[misc]


def test_s127_1_the_rows_are_the_specs_table() -> None:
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
    assert [dataclasses.astuple(r) for r in item_rules.STATES] == expected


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
def test_s127_1_a_broken_table_is_refused(broken: Any, fault: str) -> None:
    found = faults(broken(list(item_rules.STATES)), returned(), triage_rows.ACTION)
    assert any(fault in f for f in found), found


# -- S-127-2: --states and the --json issue lines -------------------------------------------


def failing_gh(tmp_path: Path) -> Callable[[list[str]], subprocess.CompletedProcess[str]]:
    """An execute whose only gh logs its call to tmp_path/gh.log and fails"""

    def answer(args: list[str]) -> str:
        with (tmp_path / "gh.log").open("a", encoding="utf-8") as log:
            log.write(" ".join(args) + "\n")
        raise GhFailed("")

    return gh_answering(answer)


def states(tmp_path: Path, *flags: str) -> Ran:
    """`shipmill state triage --states` in this process (#3141), its gh logging and failing"""
    with forge_gh_call.executing(failing_gh(tmp_path)):
        return ran("state", "triage", "--repo", str(tmp_path), "--states", *flags)


def test_s127_2_states_prints_every_row_with_no_repo_and_no_github_read(tmp_path: Path) -> None:
    done = states(tmp_path, "--text")
    assert done.code == 0, done.err
    for r in item_rules.STATES:
        assert any(r.name in line and r.fact in line for line in done.out.splitlines()), r.name
    assert not (tmp_path / "gh.log").exists()


def test_s127_2_states_json_prints_one_object_per_row_with_every_column(tmp_path: Path) -> None:
    done = states(tmp_path, "--json")
    assert done.code == 0, done.err
    found = json.loads(done.out)["rows"]
    assert found == [dataclasses.asdict(r) for r in item_rules.STATES]
    assert all(sorted(f) == sorted(COLUMNS) for f in found)
    assert not (tmp_path / "gh.log").exists()


def test_s127_2_states_takes_no_repo_and_a_read_needs_one(tmp_path: Path) -> None:
    assert states(tmp_path, "o/r").code == 2
    proc = triage_run(tmp_path, failing_gh(tmp_path), "--json")
    assert proc.returncode == 2
    assert "required" in proc.stderr
    assert not (tmp_path / "gh.log").exists()


def test_s127_2_each_json_issue_line_carries_its_states_row(tmp_path: Path) -> None:
    forge = Forge(tmp_path, backlog())
    for run in (forge.run(), forge.run()):  # a full read, then a patched one from what it kept
        lines = [json.loads(line) for line in run.stdout.splitlines()]
        assert {r["state"] for r in lines} == {"BLOCKED", "NEEDS_PR", "NEW"}
        for line in lines:
            row = item_rules.STATE_ROWS[line["state"]]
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


def read_open(item: dict[str, Any], bot: str | None = None, **kw: Any) -> tuple[str, str]:
    """An open issue as main reads it: the gate first, then classify_open"""
    found: tuple[str, str] = triage_text.gated(item, bot, False) or triage_rules.classify_open(
        item, "Triage:", "postponed", kw.pop("states", {}), kw.pop("stable", None), kw.pop("repo", base.REPO), bot, **kw
    )
    return found


def test_s127_12_every_row_has_a_test_named_with_its_state() -> None:
    named = {n.removeprefix(PER_ROW).upper() for n in globals() if n.startswith(PER_ROW)}
    assert [r.name for r in item_rules.STATES if r.name not in named] == []
    assert named <= set(item_rules.STATE_ROWS), named - set(item_rules.STATE_ROWS)


def test_s127_12_state_marker_malformed() -> None:
    # a marker line of shipmill's own that breaks the grammar (spec 160, S-160-14)
    broken = unread.agent(threads.waits_on("o/r#12", "x", repo="o/r").replace("item=#12", "item=#12 item=#13"), 32)
    assert unread.read(unread.triaged(broken)).state == "MARKER_MALFORMED"


def test_s127_12_state_unread() -> None:
    # a trusted person's text with no reading bound to it (spec 160, S-160-13)
    said = unread.comment("Cover the CLI too.", "amy", "OWNER", 31, 5)
    assert unread.read(unread.triaged(said)).state == "UNREAD"


def test_s127_12_state_legacy() -> None:
    # a text of shipmill's own under the bare agent line, before the cutoff (D-199, S-160-29)
    old = unread.agent("Triage: **implement**.\n\n<!-- shipmill:agent -->", 30, 5)
    assert unread.read(unread.triaged(old)).state == "LEGACY"


def test_s127_12_state_proposed() -> None:
    # the release workflow's own proposal: the Bot, the label and the opening pair (#4027)
    made = origins.Written(origins.PROPOSAL, ("shipmill-proposal",))
    assert some(triage_text.gated(origins.node(made), base.BOT, True))[0] == "PROPOSED"


def test_s127_12_state_incident() -> None:
    # an incident operate opened, as an unattended read leaves it to the watch (#4027)
    made = origins.Written(origins.INCIDENT, ("incident",))
    assert some(triage_text.gated(origins.node(made), base.BOT, True))[0] == "INCIDENT"
    assert triage_text.gated(origins.node(made), base.BOT, False) is None


def test_s127_12_state_author_unknown() -> None:
    # an App's issue on a host that doesn't know the config's App by its login (#4027)
    made = origins.node(origins.BUG, origins.APP)
    assert some(triage_text.gated(made, None, True, app_unread=True))[0] == "AUTHOR_UNKNOWN"


def test_s127_12_state_suspect_close() -> None:
    # closed as completed with no merged closer
    assert some(closed_rules.classify_closed(base.hand_closed("bug"), "release-blocker"))[0] == "SUSPECT_CLOSE"


def test_s127_12_state_verify_closed() -> None:
    # a person's item closed, its ## Check not run
    item = human.closed_by_hand([human.said(human.VERIFIED, "2026-09-06T10:00:00Z")])
    assert some(closed_rules.classify_closed(item, "release-blocker", "incident", human.BOT))[0] == "VERIFY_CLOSED"


def test_s127_12_state_done_not_closed() -> None:
    # a merged pull request that fixes it, the issue still open
    pr = {"number": 8, "state": "MERGED", "title": "a change", "body": "Why.\n\nFixes #12"}
    item = base.issue((AT, verdicts.verdict("implement")))
    item["number"] = 12
    item["timelineItems"] = {"nodes": [{"willCloseTarget": True, "isCrossRepository": False, "source": pr}]}
    assert read_open(item)[0] == "DONE_NOT_CLOSED"


def test_s127_12_state_decided() -> None:
    # a trusted answer to its needs-decision question
    c = needs_decision.comment
    item = needs_decision.issue(c(verdicts.verdict("implement")), c(needs_decision.QUESTION), c("1"))
    assert read_open(item)[0] == "DECIDED"


def test_s127_12_state_relay_refused() -> None:
    # a relay its marker refuses (refused=, spec 160 section 2) with the label off
    c, bot = needs_decision.comment, WATCH_BOT
    refused = question_family.relay_pair("o/r", by="romamo", option=1, refused="format")
    relay = c(marked(f"{refused}\n\nRelayed by Claude Code."), bot, "NONE")
    item = needs_decision.issue(relayed.VERDICT, c(needs_decision.QUESTION, bot, "NONE"), relay, labels=())
    assert read_open(item, bot)[0] == "RELAY_REFUSED"


def test_s127_12_state_vetoed() -> None:
    # a trusted veto of a decision taken at notify
    item = vetoed.issue(vetoed.decided(), vetoed.comment(vetoed.VETO))
    assert read_open(item, vetoed.BOT)[0] == "VETOED"


def test_s127_12_state_off_milestone() -> None:
    # a build issue outside its feature's milestone
    assert read_open(off_milestone.build(None, "1.5.0"))[0] == "OFF_MILESTONE"


def test_s127_12_state_verify_due() -> None:
    # done reported on a person's item
    item = human.person([human.handoff(), human.said("done", "2026-09-06T10:00:00Z", **human.by("ana"))])
    assert read_open(item, human.BOT, closes={})[0] == "VERIFY_DUE"


def test_s127_12_state_check_failed() -> None:
    # a failed ## Check on a parent
    failed = human.said(f"{parent_check.FAILED}\nThe check returned no `colour`.", "2026-09-05T10:00:00Z")
    item = parent_check.parent(parent_check.both_closed(), [failed])
    assert read_open(item, parent_check.BOT, closes={})[0] == "CHECK_FAILED"


def test_s127_12_state_assign_due() -> None:
    # a role: item not assigned to its role's users
    roles = {"maintainer": (("a",), ()), "infra": (("a", "b"), ())}
    item = human.person(people=(), labels=("role:infra",))
    assert read_open(item, human.BOT, closes={}, roles=roles)[0] == "ASSIGN_DUE"


def test_s127_12_state_handoff_due() -> None:
    # a person's item whose waits closed, with no hand-off yet
    assert read_open(human.person(), human.BOT, closes={})[0] == "HANDOFF_DUE"


def test_s127_12_state_stale_handoff() -> None:
    # a person's item whose parent closed after the hand-off
    item = stale_handoff.under(human.person([human.handoff("2026-11-15T10:00:00Z")], labels=("human",)))
    assert read_open(item, human.BOT, closes={})[0] == "STALE_HANDOFF"


def test_s127_12_state_no_assignee() -> None:
    # a person's item with no assignee and no role
    assert read_open(human.person(people=()), human.BOT, closes={})[0] == "NO_ASSIGNEE"


def build_issue(wait: str) -> tuple[str, str]:
    item = base.issue((AT, verdicts.verdict("implement", ", a build issue of S-007")))
    closed = "2026-12-01T09:00:00Z" if wait == "CLOSED" else None  # after the verdict
    item["blockedBy"] = base.forward([human.node("o/r#3", wait, closed)])  # spec 160: the relation, no line
    return read_open(item)


def test_s127_12_state_unblocked() -> None:
    # an implement verdict whose every wait closed
    assert build_issue("CLOSED")[0] == "UNBLOCKED"


def test_s127_12_state_hold_unlinked() -> None:
    # an agent's hold that nothing records: no comment gives one since the comment is the record (S-169-18)
    held = readers.issue(readers.by_bot(verdicts.verdict("implement"), readers.day(1)))
    spoken = item_rules.Holds([], {("o", "r", 13): 0}, {}, [("o", "r", 13)])
    states = readers.HOLDS
    found = read_open(held, readers.BOT, states=states, issues=frozenset(states), held_by=spoken)
    assert found[0] == "HOLD_UNLINKED"


def test_s127_12_state_cycle() -> None:
    # a cycle of the repo's open waits with no breaker
    three, five = cycle_states.issue(3, blocked_by=("o/r#5",)), cycle_states.issue(5, blocked_by=("o/r#3",))
    loops = triage_rules.cycles([three, five], base.REPO, set(), human.BOT)
    assert read_open(three, cycle=(loops[3], None))[0] == "CYCLE"


def test_s127_12_state_spec_refused() -> None:
    # a feature verdict whose spec pull request closed unmerged
    item = base.issue(base.FEATURE, base.FEATURE_HOLD, ("2026-09-03T10:00:00Z", "The spec PR was closed: wrong layer"))
    assert read_open(item, states=base.REFUSED_SPEC)[0] == "SPEC_REFUSED"


def test_s127_12_state_revisit() -> None:
    # a postponed issue whose release changed
    item = base.issue((AT, verdicts.verdict("postponed")), labels=("postponed",))
    stable = triage_rules.latest_stable([base.tag("v1.2.0", "2026-09-10T10:00:00Z")])
    assert read_open(item, stable=stable)[0] == "REVISIT"


def test_s127_12_state_parked_due() -> None:
    # triaged with nothing new for [agents] parked_days
    item = parked.triaged(parked.ago(7))
    found = read_open(item)
    assert found[0] == "TRIAGED"
    assert item_rules.parked_due(item, found, "Triage:", 7, parked.NOW)[0] == "PARKED_DUE"


def test_s127_12_state_decline_recheck() -> None:
    # a closed won't fix whose non-goal the direction no longer lists
    direction = triage_rules.direction_ids(direction_ids.Reader(direction_ids.direction_text()))
    closed = direction_ids.declined(11, direction_ids.said(direction_ids.wont_fix("N-4")))
    found = triage_rules.declined_rows("o/r", direction_ids.BOT, direction, direction_ids.Search([closed]))
    assert [r["state"] for r in found] == ["DECLINE_RECHECK"]


def test_s127_12_state_opportunity_closed() -> None:
    # a request grouped into an opportunity that closed
    item = opportunity.request(7, opportunity.grouped(8))
    into = some(triage_text.grouped_opportunity(item, "Triage:", None, base.REPO))
    found = read_open(item)
    assert (
        some(item_rules.opportunity_closed(found, into, {into: "CLOSED"}, frozenset({into})))[0] == "OPPORTUNITY_CLOSED"
    )


def test_s127_12_state_new() -> None:
    # an open issue with no triage verdict
    assert read_open(base.issue(body="Depends on #48.\n"), states={("o", "r", 48): "OPEN"})[0] == "NEW"


def test_s127_12_state_needs_pr() -> None:
    # an implement verdict with no linked pull request
    item = base.issue(
        ("2026-09-01T10:00:00Z", verdicts.verdict("clarify", ", which flag?")),
        ("2026-09-02T10:00:00Z", verdicts.verdict("implement")),
    )
    assert read_open(item)[0] == "NEEDS_PR"


def test_s127_12_state_agent_draft() -> None:
    # the App's own draft that closes it, nothing it waits on open
    assert read_open(base.drafted(base.linked(20)), base.BOT)[0] == "AGENT_DRAFT"


def test_s127_12_state_in_progress() -> None:
    # an open pull request that closes it
    item = base.issue()
    item["blockedBy"] = base.forward([human.node("o/r#3")])
    item["timelineItems"] = {"nodes": [{"willCloseTarget": True, "source": {"number": 8, "state": "OPEN"}}]}
    assert read_open(item)[0] == "IN_PROGRESS"


def test_s127_12_state_agent_draft_held() -> None:
    # the App's own draft that closes it, with a wait still open
    item = base.drafted(base.linked(20, labels=("needs-decision",)))
    assert read_open(item, base.BOT)[0] == "AGENT_DRAFT_HELD"


def test_s127_12_state_with_person() -> None:
    # a person's item handed off
    item = human.person([human.handoff("2020-01-01T00:00:00Z")])
    assert read_open(item, human.BOT, closes={})[0] == "WITH_PERSON"


def test_s127_12_state_blocked() -> None:
    # an open wait: a blocked-by relation on an open issue
    assert build_issue("OPEN")[0] == "BLOCKED"


def test_s127_12_state_triaged() -> None:
    # a triage verdict with nothing pending
    item = base.issue(
        (AT, verdicts.verdict("implement")),
        ("2026-09-02T10:00:00Z", verdicts.verdict("clarify", ", the repro fails on main")),
    )
    assert read_open(item)[0] == "TRIAGED"


def test_s127_12_state_postponed() -> None:
    # a postponed verdict, decided again after the newest release
    item = base.issue(
        (AT, verdicts.verdict("postponed")),
        ("2026-09-20T10:00:00Z", verdicts.verdict("postponed", " again")),
        labels=("postponed",),
    )
    stable = triage_rules.latest_stable([base.tag("v1.2.0", "2026-09-10T10:00:00Z")])
    assert read_open(item, stable=stable)[0] == "POSTPONED"


def test_s127_12_state_upstream_unowned() -> None:
    # an upstream report nobody linked or took
    item = base.upstream_report()
    assert (
        some(triage_text.owned_upstream(triage_text.gated(item, base.BOT, False), item, base.REPO, None, base.BOT))[0]
        == "UPSTREAM_UNOWNED"
    )


def test_s127_12_state_upstream() -> None:
    # an upstream report, read before any other state
    assert read_open(upstream.report(), upstream.BOT)[0] == "UPSTREAM"


def test_s127_12_state_needs_decision() -> None:
    # the needs-decision label
    c = needs_decision.comment
    item = needs_decision.issue(c(verdicts.verdict("implement")), c(needs_decision.QUESTION))
    assert read_open(item)[0] == "NEEDS_DECISION"


def test_s127_12_state_untrusted() -> None:
    # an issue opened by an author D-16 doesn't trust, with --trusted-only
    item = needs_decision.issue(labels=(), by="eve", association="NONE")
    assert some(triage_text.gated(item, None, True))[0] == "UNTRUSTED"
