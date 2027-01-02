"""#3967, spec 009 (S-009-37 and after): `status` answers as one object. Every open item is in one place, whatever the
limit; the verdict follows the groups; the schema describes every form; a section reads what it needs alone"""

import dataclasses
import datetime as dt
import json
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

import jsonschema
import pytest

from shipmill.commands import status
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import status_schema
from shipmill.domain.gate.gate_records import Running
from shipmill.domain.gate.status_report import (
    CommitChecks,
    DefaultBranch,
    Gap,
    GapPart,
    Goal,
    GoalState,
    LastLanded,
    LiveRun,
    Machinery,
    NextWork,
    On,
    OpenWork,
    OthersWait,
    Problem,
    ProblemKind,
    PullHealth,
    Releases,
    Report,
    RunKind,
    Section,
    StatusVerdict,
    StepAction,
    TakenBy,
    UnplacedItems,
    WaitsOnOthers,
    WaitsOnYou,
    Work,
    WorkKind,
    YourStep,
    freed,
)
from shipmill.domain.gate.watch_plans import GoalReading, IntakeShown, goal_readings, goals_row
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.intake_shown import GoalReportShown, GoalStateShown
from shipmill.domain.items.item import MergeState
from shipmill.domain.items.item_rules import SELF_FOUND_NOTE
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.triage_rows import row_fields
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.reference import ItemRef
from shipmill.ops.status_report import GoalSeen, Issue, Pull, Row, report
from shipmill.policy.agents import Login
from shipmill.policy.gate_job import Gate
from shipmill.policy.upgrade_issue import Offer
from tests.status_said import SCHEMA, lines, notices, steps, valid
from tests.test_s169_status import FAILED, NEEDED, OPEN, VERSION, Reads, checkout, git, host, shipmill
from tests.test_status_picture import NOW, REPO, facts, gate, job
from tests.test_upgrade_proposals import OTHER

URL = f"https://github.com/{REPO}"
SELF_FOUND = "self-found, held until the maintainer accepts it"
AMY = Login("amy")


def ref(number: int, repo: str = REPO) -> ItemRef:
    return ItemRef(repo, number)


def pull(number: int, **changes: object) -> Pull:
    found = Pull(number, False, MergeState.CLEAN, "main")
    return dataclasses.replace(found, **changes)  # type: ignore[arg-type]


def where(found: Report) -> dict[int, str]:
    """Each open item's group and what it says of the item"""
    placed: dict[int, str] = {}
    for step in found.waits_on_you.items:
        if step.ref is not None:
            assert step.ref.number not in placed
            placed[step.ref.number] = f"you {step.action.value}"
    for wait in found.waits_on_others.items:
        assert wait.ref.number not in placed
        placed[wait.ref.number] = f"{wait.on.value} {wait.waits_for}"
    for work in found.next.items:
        if work.ref is not None:
            assert work.ref.number not in placed
            placed[work.ref.number] = f"next {work.kind.value}"
    return placed


# -- one place for each item (S-009-37) ------------------------------------------------------


@pytest.mark.parametrize(
    ("issue", "placed"),
    [
        (Issue(5, "NEEDS_DECISION"), "you answer"),
        (Issue(5, "BLOCKED", SELF_FOUND), "you accept"),
        (Issue(5, "UNTRUSTED"), "you do"),
        (Issue(5, "UPSTREAM_UNOWNED"), "you do"),
        (Issue(5, "WITH_PERSON", "with @amy", ("amy",), holder=Holder.MAINTAINER), "you do"),
        (Issue(5, "WITH_PERSON", "with @bo", ("bo",), holder=Holder.ELSEWHERE), "person @bo"),
        (Issue(5, "TRIAGED", "goal proposal: waits on the maintainer"), "you accept"),
        (Issue(5, "TRIAGED", proposal=True), "you accept"),
        (Issue(5, "TRIAGED"), "person_takes_up None"),
        (Issue(5, "TRIAGED", parked=dt.date(2026, 11, 1)), "time 2026-11-01"),
        (Issue(5, "TRIAGED", grouped=(7,)), f"item {REPO}#7"),
        (Issue(5, "POSTPONED", "waits on src/a.py, src/b.py"), "change src/a.py, src/b.py"),
        (Issue(5, "POSTPONED"), "time the next stable release"),
        (Issue(5, "BLOCKED", "project #7 held"), f"project {REPO}#7"),
        (Issue(5, "BLOCKED", blocked_by=(ref(7),)), f"item {REPO}#7"),
        (Issue(5, "BLOCKED", blocked_by=(ref(7, "o/x"),)), "upstream o/x#7"),
        (Issue(5, "BLOCKED", f"{REPO}#7:open; {SELF_FOUND}", blocked_by=(ref(7),)), f"item {REPO}#7"),
        (Issue(5, "BLOCKED", "labelled blocked"), "person_takes_up None"),
        (Issue(5, "NEW"), "next triage"),
        (Issue(5, "VERIFY_DUE"), "next verify"),
        (Issue(5, "NEEDS_PR"), "next build"),
        (Issue(5, "UNBLOCKED"), "next build"),
    ],
)
def test_s009_37_an_open_issue_goes_where_its_step_is_now(issue: Issue, placed: str) -> None:
    found = report(facts(issues=[issue]))
    assert where(found) == {5: placed}
    assert found.folded == found.unplaced.total == 0


def test_s009_37_an_accepted_opportunity_waits_on_no_accept() -> None:
    issue = Issue(5, "TRIAGED", proposal=True)
    assert where(report(facts(issues=[issue], planned=frozenset({5})))) == {5: "person_takes_up None"}


def test_s009_37_an_issue_its_open_pull_request_closes_is_folded_into_it() -> None:
    issues = [Issue(5, "IN_PROGRESS", "#8:open"), Issue(6, "IN_PROGRESS", "#9:open")]
    row = Row("PRS_OPEN", REPO, "#8", False, named=(8,))
    found = report(facts(row, issues=issues, pulls=[pull(8)]))
    assert where(found) == {8: "next land", 6: f"item {REPO}#9"}  # #9 isn't in the list, so #6 stays counted
    assert found.folded == 1


def test_s009_37_an_item_no_read_placed_is_counted_as_such_and_the_answer_is_not_complete() -> None:
    found = report(facts(unplaced={5: Kind.ISSUE}))
    assert (found.unplaced.total, found.complete, found.verdict) == (1, False, StatusVerdict.UNKNOWN)
    assert found.summary == "nothing to do in what was read; not read: 1 open items not placed"


def triage_row(number: int, state: str, title: str = "t", note: str = "") -> TriageRow:
    return TriageRow.of({"number": number, "state": state, "title": title, "note": note, **row_fields(state)})


def crowd(count: int) -> tuple[list[Issue], list[Pull], list[Row]]:
    """count open items of every sort, a fifth of them pull requests"""
    kinds = [
        ("NEW", ""),
        ("BLOCKED", SELF_FOUND),
        ("BLOCKED", f"{REPO}#1:open(native)"),
        ("POSTPONED", "waits on src/shipmill/a.py"),
        ("NEEDS_PR", ""),
        ("NEEDS_DECISION", ""),
        ("IN_PROGRESS", ""),
        ("TRIAGED", ""),
    ]
    issues, pulls = [], []
    title = "a title as long as the ones a maintainer writes for a real issue, about eighty characters"
    for n in range(1, count + 1):
        if n % 5 == 0:
            pulls.append(pull(n, title=title))
            continue
        state, note = kinds[n % len(kinds)]
        note = f"#{n + 5 - n % 5}:open" if state == "IN_PROGRESS" else note
        issues.append(Issue(n, state, note, title=title))
    numbers = tuple(p.number for p in pulls)
    return issues, pulls, [Row("PRS_OPEN", REPO, " ".join(f"#{n}" for n in numbers), False, named=numbers)]


@pytest.mark.parametrize("limit", [0, 1, 5, None])
def test_s009_38_each_open_item_is_counted_once_at_every_limit(limit: int | None) -> None:
    issues, pulls, rows = crowd(250)
    whole = report(facts(*rows, issues=issues, pulls=pulls))
    cut = whole.cut(limit)
    counted = cut.waits_on_you.total + cut.waits_on_others.total + cut.next.total + cut.folded + cut.unplaced.total
    assert counted == 250
    assert len(where(whole)) == 250 - whole.folded
    for group, by in (
        (cut.waits_on_you, cut.waits_on_you.by_action),
        (cut.waits_on_others, cut.waits_on_others.by_on),
        (cut.next, cut.next.by_kind),
    ):
        assert sum(by.values()) == group.total
        assert len(group.items) == (group.total if limit is None else min(limit, group.total))
    assert (cut.verdict, cut.summary) == (whole.verdict, whole.summary)


def test_s009_38_the_default_answer_on_250_open_items_is_under_10_kb(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo")
    issues, pulls, rows = crowd(250)
    triaged = [triage_row(i.number, i.state, i.title or "", i.note) for i in issues]
    listed = json.dumps(
        [
            {
                "number": p.number,
                "title": p.title,
                "isDraft": False,
                "mergeStateStatus": "CLEAN",
                "baseRefName": "main",
                "labels": [],
                "headRefName": f"b{p.number}",
                "isCrossRepository": False,
            }
            for p in pulls
        ]
    )
    reads = Reads([*rows, VERSION], issues=triaged)

    def gh(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, listed, "") if cmd[1] == "pr" else reads.answer(cmd)

    ran = shipmill(host(tmp_path, reads, gh=gh), "--repo", str(root), "status", "--json")
    answer = ran.answer
    assert len(ran.out.encode()) < 10_000
    counted = sum(answer[group]["total"] for group in ("waits_on_you", "waits_on_others", "next"))
    without_item = sum(1 for s in shown(tmp_path, reads, gh, root, "waits_on_you") if s["ref"] is None)
    assert counted - without_item + answer["folded"] + answer["unplaced"]["total"] == 250


def shown(tmp_path: Path, reads: Reads, gh: object, root: Path, section: str) -> list[dict[str, object]]:
    argv = ("--repo", str(root), "status", "--json", "--section", section, "--limit", "all")
    found: list[dict[str, object]] = shipmill(host(tmp_path, reads, gh=gh), *argv).answer[section]["items"]
    return found


# -- the verdict (S-009-39) ------------------------------------------------------------------


def made(**changes: object) -> Report:
    base = Report(
        REPO,
        (),
        WaitsOnYou.of([]),
        WaitsOnOthers.of([]),
        NextWork.of([]),
        (),
        None,
        Releases.OK,
        Machinery.of([], []),
        (),
        0,
        UnplacedItems.of(()),
        DefaultBranch("main", CommitChecks.GREEN),
        oldest_fact_at=NOW,
    )
    return dataclasses.replace(base, **changes)  # type: ignore[arg-type]


STEP = YourStep(ref(5), "t", StepAction.ANSWER, "answer it")
WORK = Work(ref(6), "t", WorkKind.BUILD, TakenBy.GATE)
RUN = LiveRun(RunKind.SESSION, "gate session 1234", (ref(6),), NOW)


def test_s009_39_the_verdict_is_the_first_that_holds() -> None:
    holding: dict[str, object] = {
        "machinery": Machinery.of([Problem(ProblemKind.RELEASE, "the release run failed")], []),
        "waits_on_you": WaitsOnYou.of([STEP]),
        "running": (RUN,),
        "next": NextWork.of([WORK]),
    }
    for verdict in (StatusVerdict.STUCK, StatusVerdict.WAITS_ON_YOU, StatusVerdict.WORKING, StatusVerdict.READY):
        found = made(**holding)
        assert found.verdict is verdict
        assert found.action is (verdict is not StatusVerdict.WORKING or "next" in holding)
        holding.pop(next(iter(holding)))
    assert made().verdict is StatusVerdict.IDLE and not made().action
    assert made(unread=(Gap.of(GapPart.GOALS_REPORT),)).verdict is StatusVerdict.UNKNOWN
    assert not made(running=(RUN,)).action


def test_s009_39_a_pull_request_parked_for_the_maintainer_waits_on_them_and_nothing_is_working() -> None:
    row = Row("PRS_PARKED", REPO, "WITH_PERSON #8 (@amy)", False, people=((8, ("@amy",)),))
    plan = Row("PLANS", REPO, "PLAN_DUE G-1", True)
    found = report(facts(row, plan, pulls=[pull(8, maintainer=True)], maintainer=(AMY,)))
    assert found.verdict is StatusVerdict.WAITS_ON_YOU and found.summary == "1 to merge"
    assert steps(found) == [("merge", f"{REPO}#8", "merge it once you have read it")]
    assert found.running == ()
    (work,) = found.next.items
    assert (work.ref, work.title, work.taken_by) == (None, "G-1 has no plan of work", TakenBy.NOBODY)
    other = report(facts(row, pulls=[pull(8, maintainer=True)], maintainer=(Login("bo"),)))
    assert where(other) == {8: "person @amy"}


def test_s009_39_a_newer_release_is_a_notice_and_gives_no_verdict() -> None:
    old = Row("SHIPMILL_OUTDATED", "plugin user", "0.25.0, latest v0.26.0; update it", False, fix="update it")
    found = report(facts(old, cli="0.25.0"))
    assert found.verdict is StatusVerdict.IDLE and found.machinery.ok
    assert any("0.25.0" in notice for notice in notices(found))


def test_3965_goals_never_read_are_named_and_no_verdict_says_there_is_nothing_to_do() -> None:
    unread = facts(unread=(Gap.of(GapPart.GOALS_REPORT), Gap.of(GapPart.WATCH_REST)))
    found = report(unread)
    assert (found.verdict, found.complete) == (StatusVerdict.UNKNOWN, False)
    text = "\n".join(lines(unread))
    unread_parts = "goals and plans; stalled chains, environments, milestones and the rest"
    assert f"never read here: {unread_parts}" in text and f"status {REPO} --fresh" in text
    assert "  nothing to do" not in lines(unread)
    assert "  nothing to do" in lines(facts())


def test_s009_39_a_step_frees_every_item_behind_it_and_an_accept_comes_after_every_other() -> None:
    issues = [
        Issue(1, "BLOCKED", SELF_FOUND),
        Issue(2, "BLOCKED", SELF_FOUND),
        Issue(3, "BLOCKED", blocked_by=(ref(2),)),
        Issue(4, "BLOCKED", blocked_by=(ref(3),)),
        Issue(5, "NEEDS_DECISION"),
    ]
    found = report(facts(issues=issues))
    assert [(str(s.ref), s.frees) for s in found.waits_on_you.items] == [
        (f"{REPO}#5", 0),
        (f"{REPO}#2", 2),
        (f"{REPO}#1", 0),
    ]
    loop = {ref(1): (ref(2),), ref(2): (ref(1), ref(2))}
    assert freed(loop) == {ref(2): 1, ref(1): 1}


# -- what runs, the goals and the releases ----------------------------------------------------


def test_s009_41_only_what_runs_is_running_and_its_item_is_taken_by_the_session() -> None:
    launched = (Running("0123456789ab", "ISSUES acme/web: NEEDS_PR #6", 5, None),)
    found = report(facts(issues=[Issue(6, "NEEDS_PR"), Issue(7, "NEEDS_PR")], launched=launched))
    (run,) = found.running
    assert (run.what, run.refs, run.since) == (RunKind.SESSION, (ref(6),), NOW - dt.timedelta(minutes=5))
    assert found.verdict is StatusVerdict.WORKING
    assert [(str(w.ref), w.taken_by) for w in found.next.items] == [
        (f"{REPO}#6", TakenBy.SESSION),
        (f"{REPO}#7", TakenBy.GATE),
    ]
    waiting = report(facts(issues=[Issue(6, "NEEDS_PR")]))
    assert waiting.running == () and waiting.verdict is StatusVerdict.READY
    ungated = report(facts(issues=[Issue(6, "NEEDS_PR")], gate=gate(agents=None)))
    assert [w.taken_by for w in ungated.next.items] == [TakenBy.NOBODY]


def test_s009_41_a_stale_gates_last_sessions_are_not_said_to_run() -> None:
    stale: Gate = gate(job=job(last_run=NOW - dt.timedelta(hours=5)))
    found = report(facts(gate=stale, launched=(Running("0123456789ab", None, 5, None),)))
    assert found.running == () and found.verdict is StatusVerdict.STUCK


def test_s009_42_the_goals_row_reads_back_as_it_was_written() -> None:
    reports = (
        GoalReportShown("G-1", "goal", "no measure", None, 0, True, 3, None),
        GoalReportShown("G-2", "measure", "not met", "p90 9.6 d (n=4)", 0, False, 0, None),
        GoalReportShown("G-3", "measure", "met", "1%", 4, False, 0, None),
    )
    states = (GoalStateShown("G-1", None, "GOAL_OVERDUE", "t", "", None, None),)
    (row,) = goals_row(IntakeShown(goals=states, reports=reports), REPO)
    assert goal_readings([row]) == {
        "G-1": GoalReading("no measure", None, "overdue"),
        "G-2": GoalReading("not met", "p90 9.6 d (n=4)"),
        "G-3": GoalReading("met", "1%"),
    }


def test_s009_42_each_open_goal_has_its_state_and_the_open_items_that_serve_it() -> None:
    row = Row("GOALS", REPO, "G-1 no measure, planned; G-2 not met (3 d); G-3 no measure", False)
    seen = (
        GoalSeen("G-1", "an outcome " * 40, "2027-03-31"),
        GoalSeen("G-2", "held", measure=True),
        GoalSeen("G-3", "held", measure=True),
        GoalSeen("G-4", "new", "v2.0.0"),
    )
    issues = [Issue(5, "NEW"), Issue(6, "NEW"), Issue(7, "SUSPECT_CLOSE")]
    serves = {5: ("G-1",), 6: ("G-1", "G-2"), 7: ("G-1",)}
    found = report(facts(row, issues=issues, goals=seen, serves=serves)).goals
    assert [(g.id, g.state, g.reading, g.by) for g in found] == [
        ("G-1", GoalState.PLANNED, None, "2027-03-31"),
        ("G-2", GoalState.NOT_MET, "3 d", None),
        ("G-3", GoalState.UNMEASURED, None, None),
        ("G-4", GoalState.UNREAD, None, "v2.0.0"),
    ]
    assert found[0].open_work == OpenWork(2, (ref(6), ref(5)))  # a closed issue is no open work
    assert len(found[0].title) <= 160 and found[0].title.endswith("…")
    assert report(facts(row, issues=issues, goals=seen)).goals[0].open_work is None


@pytest.mark.parametrize(
    ("rows", "changes", "said"),
    [
        ((), {}, Releases.OK),
        ((), {"released": False}, Releases.UNREAD),
        ((Row("BOT_NONE", REPO, "no release policy", False),), {}, Releases.NONE),
        ((Row("BOT_NONE", REPO, "no release policy", False),), {"releases_off": True}, Releases.OFF),
        ((), {"releases_off": True, "released": False}, Releases.OFF),  # #3954: a kept read says it too
        ((Row("BOT_FAILED", "stable", "failed", True),), {"releases_off": True}, Releases.PROBLEM),
    ],
)
def test_3954_releases_off_by_choice_are_said_to_be_off_by_every_read(
    rows: Sequence[Row], changes: Mapping[str, object], said: Releases
) -> None:
    assert report(facts(*rows, **changes)).releases is said


# -- the command (S-009-40, S-009-43) ---------------------------------------------------------


def test_s009_40_schema_prints_a_valid_json_schema_and_reads_nothing(tmp_path: Path) -> None:
    reads = Reads()
    for flags in ((), ("--json",), ("--text",)):
        ran = shipmill(host(tmp_path, reads), "--repo", str(tmp_path / "none"), "status", "--schema", *flags)
        assert ran.code == 0 and json.loads(ran.out) == SCHEMA
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    assert reads.asked == [] and reads.gh == []


def described(node: object, at: str = "") -> list[str]:
    """Each property of the schema without a description, its $ref's included"""
    if isinstance(node, list):
        return [name for i, one in enumerate(node) for name in described(one, f"{at}[{i}]")]
    if not isinstance(node, dict):
        return []
    left = []
    for name, value in node.get("properties", {}).items():
        said = status_schema.DEFS[value["$ref"].rsplit("/", 1)[1]] | value if "$ref" in value else value
        left += [] if "description" in said else [f"{at}.{name}"]
    return left + [name for key, value in node.items() for name in described(value, f"{at}.{key}")]


def test_s009_40_the_schema_has_each_field_of_each_object_and_describes_it() -> None:
    models = {
        "run": LiveRun, "step": YourStep, "wait": OthersWait, "work": Work, "goal": Goal, "open_work": OpenWork,
        "landed": LastLanded, "problem": Problem,
        "pull_request": PullHealth, "default_branch": DefaultBranch,
        "waits_on_you": WaitsOnYou, "waits_on_others": WaitsOnOthers,
        "next": NextWork, "machinery": Machinery,
    }  # fmt: skip
    for name, model in models.items():
        properties = status_schema.DEFS[name]["properties"]
        assert isinstance(properties, dict)
        assert list(properties) == [f.name for f in dataclasses.fields(model)], name
    assert described(SCHEMA) == []
    with pytest.raises(jsonschema.ValidationError):
        valid({"ok": True, "command": "status", "repo": REPO, "verdict": "IDLE"})


@pytest.mark.parametrize("section", list(Section))
def test_s009_43_a_section_prints_its_part_of_the_whole_answer_and_no_verdict(tmp_path: Path, section: Section) -> None:
    root = checkout(tmp_path / "repo")
    issues = (TriageRow(4, "NEW", "t", "", 2, 1, "agent", "triage"), triage_row(5, "NEEDS_DECISION"))

    def ran(*argv: str) -> dict[str, object]:
        given = host(tmp_path, Reads((FAILED, OPEN, VERSION), issues=issues))
        done = shipmill(given, "--repo", str(root), "status", "--json", *argv)
        assert done.code == (0 if argv else 1)
        return done.answer

    part, whole = ran("--section", section.value), ran()
    assert set(part) == {"ok", "command", "repo", section.value, "complete", "unread", "skipped", "oldest_fact_at"}
    assert part[section.value] == whole[section.value]


@pytest.mark.parametrize(
    ("section", "sections", "triaged", "app"),
    [
        (None, ["sessions", "shipmill"], 1, 1),
        (Section.RUNNING, ["sessions"], 0, 0),
        (Section.WAITS_ON_YOU, ["sessions", "plugin"], 1, 0),
        (Section.WAITS_ON_OTHERS, [], 1, 0),
        (Section.NEXT, ["sessions"], 1, 0),
        (Section.GOALS, [], 1, 0),
        (Section.RELEASES, [], 0, 0),
        (Section.MACHINERY, ["sessions", "shipmill"], 0, 1),
        (Section.LAST_LANDED, [], 0, 0),
        (Section.DEFAULT_BRANCH, [], 0, 0),
    ],
)
def test_s009_43_a_section_makes_only_the_reads_it_needs(
    tmp_path: Path, section: Section | None, sections: list[str], triaged: int, app: int
) -> None:
    from shipmill.domain.gate.app_identity import Identity
    from tests.test_status_picture import app_checkout, app_host, identity

    root, home = app_checkout(tmp_path)
    reads, checked = Reads((OPEN, VERSION)), []

    def check(app_id: int, key: Path) -> Identity:
        checked.append(app_id)
        return identity(app_id, key)

    given = app_host(tmp_path, home, reads, check, lambda app_id, key: "demo-agent[bot]")
    argv = [] if section is None else ["--section", section.value]
    shipmill(given, "--repo", str(root), "status", "--json", *argv)
    assert [a.host for a in reads.asked if a.host is not None] == sections
    assert (len(reads.triaged), len(checked)) == (triaged, app)
    assert sum(1 for a in reads.asked if a.host is None) == (
        0 if section in (Section.LAST_LANDED, Section.DEFAULT_BRANCH) else 1
    )


@pytest.mark.parametrize(
    ("argv", "said"),
    [
        (("--limit", "-1"), "--limit"),
        (("--limit", "many"), "a number, or 'all' for every item, not 'many'"),
        (("--section", "verdict"), "--section"),
        (("--schema", "--section", "next"), "--schema goes alone"),
        (("--rows", "--limit", "all"), "--rows goes without --limit"),
    ],
)
def test_s009_43_a_flag_that_cant_be_read_is_refused_before_any_read(
    tmp_path: Path, argv: tuple[str, ...], said: str
) -> None:
    reads = Reads()
    ran = shipmill(host(tmp_path, reads), "status", *argv)
    assert ran.code == 2 and said in json.dumps(ran.answer)
    assert reads.asked == [] and reads.gh == []


def test_s009_44_the_text_ends_a_cut_list_with_the_command_that_prints_the_rest(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo")
    issues = [TriageRow(n, "NEW", "their title", "", 2, 1, "agent", "triage") for n in range(1, 8)]

    def text(*argv: str) -> list[str]:
        given = host(tmp_path, Reads((OPEN, VERSION), issues=issues))
        return shipmill(given, "--repo", str(root), "status", "--text", *argv).out.splitlines()

    whole = text()
    (cut,) = [line for line in whole if " more: " in line]
    assert cut.startswith("    2 more: ") and cut.endswith(f" status {REPO} --section next --limit all")
    assert sum("/issues/" in line for line in whole) == 5
    every = text("--section", "next", "--limit", "all")
    assert sum("/issues/" in line for line in every) == 7 and not any(" more: " in line for line in every)
    assert not any("their title" in line for line in [*whole, *every])  # D-16


def test_s009_42_the_goals_come_from_the_direction_at_origin_and_a_broken_one_is_unread(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", config=NEEDED)
    (root / "docs").mkdir()
    (root / "docs" / "product.md").write_text("# nothing of spec 024's grammar\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "direction")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    answer = shipmill(host(tmp_path, Reads((OPEN, VERSION))), "--repo", str(root), "status", "--json").answer
    assert answer["goals"] == [] and answer["complete"] is False
    assert [gap["part"] for gap in answer["unread"]] == ["direction"]
    assert any("product check" in notice["what"] for notice in answer["machinery"]["notices"])
    assert answer["releases"] == "off"  # #3954: NEEDED's mode = "off"


def test_s009_45_a_check_that_fails_is_the_machinerys_problem_and_the_rest_still_answers(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo")
    reads = Reads((OPEN, VERSION), {"sessions": ShipmillError("claude agents failed")})
    answer = shipmill(host(tmp_path, reads), "--repo", str(root), "status", "--json").answer
    assert answer["verdict"] == "STUCK" and "claude agents failed" in answer["machinery"]["problems"][0]["what"]


def test_s009_37_a_wait_names_what_it_waits_on() -> None:
    row = Row("PRS_PARKED", REPO, "", False, waits=((8, (f"{REPO}#5",)), (9, ("o/x#3",))))
    found = report(facts(row, issues=[Issue(5, "NEW")], pulls=[pull(8), pull(9)]))
    assert {(w.ref.number, w.on, w.waits_for) for w in found.waits_on_others.items} == {
        (8, On.ITEM, f"{REPO}#5"),
        (9, On.UPSTREAM, "o/x#3"),
    }


# -- found in review --------------------------------------------------------------------------


def test_s009_37_a_closed_issue_whose_question_still_waits_is_the_maintainers_to_answer() -> None:
    found = report(facts(issues=[Issue(5, "NEEDS_DECISION", closed=True), Issue(6, "VETOED", closed=True)]))
    assert where(found) == {5: "you answer", 6: "next triage"}  # #2455
    assert found.verdict is StatusVerdict.WAITS_ON_YOU


def test_s009_42_a_goal_an_older_read_called_dropped_is_unread() -> None:
    reports = (GoalReportShown("G-2", "goal", "no measure", None, 0, False, 0, None),)
    states = (GoalStateShown("G-2", None, "GOAL_DROPPED", "t", "", None, None),)
    (row,) = goals_row(IntakeShown(goals=states, reports=reports), REPO)
    assert "dropped" in row.detail
    (goal,) = report(facts(row, goals=(GoalSeen("G-2", "open again"),))).goals
    assert goal.state is GoalState.UNREAD


@pytest.mark.parametrize("state", ["INCIDENT_OPEN", "POSTMORTEM_DUE"])
def test_s009_44_an_incidents_title_is_in_no_line(state: str) -> None:
    text = "\n".join(lines(facts(Row(state, "#5", "EVIL TITLE; open 2 h, no PR links it", True, fix="fix it"))))
    assert "EVIL" not in text and ": #5" in text and "fix it" in text


def test_s009_37_a_missing_direction_is_a_step_only_once_the_maintainer_can_take_it() -> None:
    missing = Row("DIRECTION_MISSING", "docs/product.md", "no docs/product.md on origin/main; asked", False, fix="ask")
    due = Row("DIRECTION_PENDING", "docs/product.md", "open the direction question", True, fix="ask")
    assert [s.action for s in report(facts(missing)).waits_on_you.items] == [StepAction.DO]
    unasked = report(facts(missing, due))
    assert unasked.waits_on_you.total == 0
    assert [(w.title, w.kind) for w in unasked.next.items] == [("ask for the product's direction", WorkKind.PLAN)]
    answered = report(facts(missing, dataclasses.replace(due, subject="#5"), issues=[Issue(5, "DECIDED")]))
    assert answered.waits_on_you.total == 0 and where(answered) == {5: "next triage"}


def test_s009_37_a_red_default_branch_is_work_only_when_an_agent_can_take_it() -> None:
    red = Row("BASE_RED", "main@abc1234", "rerun running", False, fix="wait for the rerun")
    found = report(facts(red))
    assert (found.next.total, found.verdict) == (0, StatusVerdict.IDLE)
    (notice,) = found.machinery.notices
    assert notice == Problem(
        ProblemKind.DEFAULT_BRANCH, "the default branch is red: main@abc1234 rerun running", "wait for the rerun"
    )
    (work,) = report(facts(dataclasses.replace(red, agent=True))).next.items
    assert (work.kind, work.taken_by) == (WorkKind.BUILD, TakenBy.GATE)


def test_s009_37_no_gate_takes_work_under_a_hold_or_from_an_idle_hand_or_unloaded() -> None:
    def takers(*rows: Row, **changes: object) -> list[TakenBy]:
        return [
            w.taken_by for w in report(facts(*rows, issues=[Issue(5, "NEW"), Issue(6, "NEW")], **changes)).next.items
        ]

    assert takers() == [TakenBy.GATE, TakenBy.GATE]
    assert takers(Row("GATE_IDLE", "ISSUES NEW #5", "idle since yesterday", False)) == [TakenBy.NOBODY, TakenBy.GATE]
    assert takers(Row("HOLD", "#3", "freeze", False, fix="close it")) == [TakenBy.NOBODY, TakenBy.NOBODY]
    assert takers(gate=gate(job=job(loaded=False))) == [TakenBy.NOBODY, TakenBy.NOBODY]


def test_s009_45_a_hidden_skill_is_said_beside_a_newer_release() -> None:
    hidden = Row("SKILL_SHADOWED", "github-pr-triage", "/p is a copy: it loads; rm /p", False, fix="rm /p")
    found = report(facts(hidden, cli="0.25.0"))
    assert ("a skill of your own hides the plugin's: github-pr-triage /p is a copy: it loads", "rm /p") in [
        (n.what, n.fix) for n in found.machinery.notices
    ]
    assert any("older than" in n for n in notices(found)) and found.verdict is StatusVerdict.IDLE


@pytest.mark.parametrize("section", [Section.WAITS_ON_YOU, Section.WAITS_ON_OTHERS, Section.NEXT])
def test_s009_43_each_group_of_items_reads_all_that_places_an_item(section: Section) -> None:
    # an issue of an offered upgrade is nobody's step, which only the offers say
    needs, whole = status.Needs(section), status.Needs()
    assert (needs.items, needs.maintainer or section is Section.NEXT, needs.upgrades) == (
        whole.items,
        whole.maintainer,
        whole.upgrades,
    )
    offered = report(facts(upgrades=[Offer(OTHER, 42)], issues=[Issue(42, "BLOCKED", SELF_FOUND_NOTE)]))
    assert offered.waits_on_you.total == 0 and where(offered) == {42: "person_takes_up None"}


@pytest.mark.parametrize(
    ("key", "idle"),
    [
        ("PRS_OPEN #5", True),
        ("AGENT_DRAFT #5", True),
        ("VETOED #5", True),
        ("ISSUES NEW #5", True),
        ("ISSUES VERIFY_DUE #5", True),
        ("3f0c9a1be2d47788", False),  # a whole item's fingerprint, such as a goal's or a plan's row: it names no item
    ],
)
def test_3997_every_form_of_an_idle_hands_key_is_read(key: str, idle: bool) -> None:
    """The gate keys a hand in handed.json by item_identity.subject_key or item_key, which is the row's subject"""
    row = Row("GATE_IDLE", key, "idle since yesterday", False)
    (work,) = report(facts(row, issues=[Issue(5, "NEW")])).next.items
    assert work.taken_by is (TakenBy.NOBODY if idle else TakenBy.GATE)
